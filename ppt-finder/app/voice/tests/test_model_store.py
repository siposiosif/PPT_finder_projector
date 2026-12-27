"""Verify cache reuse and download selection without contacting the Hub."""

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from app.voice import model_store as store


class ModelStoreTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.cache = self.enterContext(patch.object(store, "try_to_load_from_cache", return_value=None))
        self.info = self.enterContext(patch.object(store, "model_info"))
        self.download = self.enterContext(patch.object(store, "snapshot_download", return_value=str(self.folder)))

    def files(self, *names):
        for name in names:
            (self.folder / name).write_text("{}", encoding="utf-8")
        (self.folder / "config.json").write_text('{"model_type":"whisper"}', encoding="utf-8")

    def test_links_ids_and_local_folders(self):
        for value in ("openai/whisper-tiny", "https://huggingface.co/openai/whisper-tiny/",
                      "hf.co/openai/whisper-tiny/tree/main", "https://huggingface.co/openai/whisper-tiny?x=1",
                      "https://huggingface.co/openai/whisper-tiny/blob/main/config.json"):
            self.assertEqual(store.model_reference(value), "openai/whisper-tiny")
        for value in ("", "https://example.net/a/b", "https://huggingface.co/datasets/org/data",
                      "owner/model/main", "https://huggingface.co/org/model/tree/other"):
            with self.assertRaises(ValueError):
                store.model_reference(value)
        self.files("processor_config.json", "vocab.json", "pytorch_model.bin")
        model = store.model_reference(f'"{self.folder}"')
        self.assertEqual(store.resolve_model(model), str(self.folder))
        self.cache.assert_not_called()
        self.info.assert_not_called()

    def test_prefer_one_checkpoint_and_reuse_without_network(self):
        self.files("preprocessor_config.json", "tokenizer.json", "model.safetensors")
        filenames = [f.name for f in self.folder.iterdir()]
        repo = filenames + ["tf_model.h5", "pytorch_model.bin", "test/data.json", "weights.gguf"]
        self.info.return_value = SimpleNamespace(
            config={"model_type": "whisper"}, siblings=[SimpleNamespace(rfilename=f) for f in repo]
        )
        self.assertEqual(store.resolve_model("org/model"), str(self.folder))
        self.assertCountEqual(self.download.call_args.kwargs["allow_patterns"], filenames)
        self.cache.return_value = str(self.folder / "config.json")
        self.assertEqual(store.resolve_model("org/model"), str(self.folder))
        self.info.assert_called_once()
        self.download.assert_called_once()

    def test_missing_shards_must_be_repaired_before_success(self):
        self.files("processor_config.json", "tokenizer.json", "part1.safetensors")
        index = "model.safetensors.index.json"
        manifest = {"weight_map": {"a": "part1.safetensors", "b": "part2.safetensors"}}
        (self.folder / index).write_text(json.dumps(manifest), encoding="utf-8")
        self.cache.return_value = str(self.folder / "config.json")
        names = [f.name for f in self.folder.iterdir()] + ["part2.safetensors"]
        self.info.return_value = SimpleNamespace(config={}, siblings=[SimpleNamespace(rfilename=f) for f in names])
        with patch.object(store, "hf_hub_download", return_value=self.folder / index), self.assertRaises(ValueError):
            store.resolve_model("org/model")
        self.download.assert_called_once()
        self.assertCountEqual(self.download.call_args.kwargs["allow_patterns"], names)
        self.files("part2.safetensors")
        self.assertEqual(store.resolve_model("org/model"), str(self.folder))
        self.download.assert_called_once()

    def test_incompatible_and_incomplete_models(self):
        with self.assertRaises(ValueError):
            store.resolve_model(str(self.folder))
        self.info.return_value = SimpleNamespace(config={"model_type": "llama"})
        with self.assertRaisesRegex(ValueError, "incompatibil"):
            store.resolve_model("org/model")
        self.download.assert_not_called()
