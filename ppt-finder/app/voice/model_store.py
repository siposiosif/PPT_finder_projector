"""Resolve speech model IDs and Hub links to usable local Transformers files."""

import json
from pathlib import Path
from urllib.parse import urlparse

from huggingface_hub import hf_hub_download, model_info, snapshot_download, try_to_load_from_cache
from huggingface_hub.utils import validate_repo_id
from transformers.models.auto.modeling_auto import MODEL_FOR_CTC_MAPPING_NAMES


def model_reference(value: str) -> str:
    value = value.strip().strip('"').strip()
    if not value or any(c in value for c in "\r\n\t\0"):
        raise ValueError("Model invalid.")
    if value.startswith(("huggingface.co/", "hf.co/")):
        value = "https://" + value
    if "://" in value:
        url = urlparse(value)
        parts = url.path.strip("/").split("/")
        main_link = len(parts) >= 4 and parts[2] in {"tree", "blob", "resolve"} and parts[3] == "main"
        if (url.scheme not in {"https", "http"}
                or url.hostname not in {"huggingface.co", "www.huggingface.co", "hf.co"}
                or parts[0] in {"datasets", "spaces"}
                or (len(parts) != 2 and not main_link)):
            raise ValueError("Folosește linkul paginii modelului Hugging Face sau un ID de forma autor/model.")
        value = "/".join(parts[:2])
    elif Path(value).is_dir():
        return str(Path(value).resolve())
    try:
        validate_repo_id(value)
    except ValueError as exc:
        raise ValueError("Introdu un ID Hugging Face de forma autor/model sau un folder local existent.") from exc
    return value


def _check_model_type(model_type: str) -> None:
    if model_type not in {"whisper", "parakeet_tdt"} and model_type not in MODEL_FOR_CTC_MAPPING_NAMES:
        raise ValueError("Model incompatibil. Alege un model Transformers Whisper, Parakeet TDT sau CTC.")


def _check_metadata(files: set[str]) -> None:
    if "config.json" not in files or not {"processor_config.json", "preprocessor_config.json"} & files:
        raise ValueError("Lipsește configurația modelului vocal sau a procesorului audio.")
    if not {"tokenizer.json", "vocab.json", "vocab.txt", "tokenizer.model", "spiece.model",
            "sentencepiece.bpe.model", "sentencepiece.model"} & files:
        raise ValueError("Lipsesc fișierele de tokenizare ale modelului vocal.")


def _checkpoint(files: set[str], *, folder: Path | None = None, repo_id: str | None = None) -> list[str]:
    # Prefer one safetensors checkpoint. For sharded models use the manifest
    # rather than guessing filenames or fetching every available weight format.
    for weights in ("model.safetensors", "pytorch_model.bin"):
        if weights in files:
            return [weights]
        index = weights + ".index.json"
        if index in files:
            path = folder / index if folder else Path(hf_hub_download(repo_id, index))
            manifest = json.loads(path.read_text(encoding="utf-8"))
            shards = set(manifest.get("weight_map", {}).values())
            if shards and shards <= files:
                return [index, *sorted(shards)]
    raise ValueError("Lipsesc fișierele de ponderi ale modelului Transformers.")


def _check_snapshot(folder: Path) -> None:
    files = {f.name for f in folder.iterdir() if f.is_file() and f.stat().st_size}
    _check_metadata(files)
    config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    _check_model_type(config.get("model_type"))
    _checkpoint(files, folder=folder)


def resolve_model(model_id: str) -> str:
    """Prefer a complete local copy, including models cached by older releases."""
    folder = Path(model_id)
    if folder.is_dir():
        _check_snapshot(folder)
        return str(folder.resolve())

    cached = try_to_load_from_cache(model_id, "config.json")
    if isinstance(cached, str):
        folder = Path(cached).parent
        try:
            _check_snapshot(folder)
        except (OSError, ValueError):
            pass  # A previous download may have stopped before all files arrived.
        else:
            return str(folder)

    info = model_info(model_id)
    model_type = (info.config or {}).get("model_type")
    if model_type:
        _check_model_type(model_type)
    files = {item.rfilename for item in info.siblings or [] if "/" not in item.rfilename}
    _check_metadata(files)
    weights = _checkpoint(files, repo_id=model_id)
    metadata = [name for name in files if name.endswith((".json", ".txt", ".model"))
                and not name.endswith(".index.json")]
    folder = Path(snapshot_download(repo_id=model_id, allow_patterns=metadata + weights, max_workers=4))
    _check_snapshot(folder)
    return str(folder)
