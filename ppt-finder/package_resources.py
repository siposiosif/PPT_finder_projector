"""Prepare read-on-demand archives for the Windows one-file build."""
from pathlib import Path
import os
import sys
import sysconfig
import zipfile

from restore_bibles import verified_files


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / ".build"


def add_file(archive, path, name):
    # Compress large libraries and translations with LZMA to fit a single
    # GitHub release asset. Use faster Deflate for the many small source files.
    method = zipfile.ZIP_LZMA if path.stat().st_size > 200_000 else zipfile.ZIP_DEFLATED
    archive.write(path, name, compress_type=method)


def add_tree(archive, directory, prefix, exclude=()):
    for root, dirs, names in os.walk(directory):
        relative = Path(root).relative_to(directory)
        dirs[:] = sorted(d for d in dirs if d != "__pycache__" and not d.startswith("~")
                         and (relative.parts or d.lower() not in exclude))
        if relative.parts == ("torch",) and "include" in dirs:
            dirs.remove("include")
        for name in sorted(names):
            path = Path(root) / name
            if path.suffix.lower() not in {".pyc", ".pyo", ".whl", ".exe", ".pth"}:
                add_file(archive, path, prefix / relative / name)


def package():
    try:
        bibles = verified_files()
    except (OSError, ValueError) as exc:
        raise SystemExit(f'Cannot package Open Bibles: {exc}') from exc
    OUTPUT.mkdir(exist_ok=True)
    voice_env = Path(os.environ.get("VOICE_ENV", ROOT / ".venv"))
    packages = voice_env / "Lib" / "site-packages"
    if not packages.is_dir():
        raise SystemExit("Set VOICE_ENV to the Windows environment with the voice dependencies.")
    if f"version = {sys.version_info.major}.{sys.version_info.minor}." not in (voice_env / "pyvenv.cfg").read_text():
        raise SystemExit("Use the same Python major and minor version for the app and voice libraries.")
    for package in ("torch", "transformers", "fastapi", "numpy", "uvicorn", "av", "yt_dlp", "scipy"):
        if not (packages / package).is_dir():
            raise SystemExit(f"Missing voice dependency: {package}")
    with zipfile.ZipFile(OUTPUT / "bibles.tmp", "w", zipfile.ZIP_DEFLATED) as archive:
        for path in bibles:
            add_file(archive, path, path.name)
    os.replace(OUTPUT / "bibles.tmp", OUTPUT / "bibles.zip")
    print("Bundling voice dependencies...", flush=True)
    # Keep real module sources for torch introspection and dynamic Transformers imports.
    # The standard library supplements the subset frozen by PyInstaller.
    with zipfile.ZipFile(OUTPUT / "voice.tmp", "w", zipfile.ZIP_DEFLATED) as archive:
        add_tree(archive, Path(sysconfig.get_path("stdlib")), Path("Lib"),
                 {"site-packages", "test", "idlelib", "ensurepip", "tkinter", "turtledemo"})
        add_tree(archive, Path(sys.base_prefix) / "DLLs", Path("DLLs"))
        add_tree(archive, packages, Path("packages"),
                 {"pip", "pyinstaller", "_pyinstaller_hooks_contrib", "pytest"})
    os.replace(OUTPUT / "voice.tmp", OUTPUT / "voice.zip")
    print("Resources ready.", flush=True)


if __name__ == "__main__":
    package()
