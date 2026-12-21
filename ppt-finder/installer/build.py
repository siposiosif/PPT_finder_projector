"""Build a standalone, per-user Windows setup from allowlisted files."""

import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
ROOT = PROJECT.parent
SETUP = "PPT-Finder-Setup.exe"
# The installer and its small uninstall copy share this fixed-size header.
# Payload offsets are 64-bit, so an offline build can include the speech library.
PREFIX = 256 * 1024
FILES = ("PPT_Finder.exe", "README_RO.txt", "Ghid_PPT_Finder_RO.docx", "LICENSE")


def compiler():
    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    if not csc.is_file():
        raise FileNotFoundError("Building Setup requires the Windows .NET Framework 4.x x64 compiler.")
    return csc


def build(release, output, version, *, verify_version=True):
    """Never traverse release/, which also contains user indexes and model caches."""
    if not re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){2,3}", version) or any(
        int(component) > 65534 for component in version.split(".")
    ):
        raise ValueError(f"Invalid Windows version {version!r}")
    fixed_version = version + ".0" if version.count(".") == 2 else version
    files = {name: release / name for name in FILES[:-1]}
    if not files["Ghid_PPT_Finder_RO.docx"].exists():
        del files["Ghid_PPT_Finder_RO.docx"]
    files["LICENSE"] = ROOT / "LICENSE"
    files["Open-Bibles-Notices.md"] = PROJECT / "open-bibles-master" / "README.md"
    for path in files.values():
        if not path.is_file() or path.is_symlink() or not path.stat().st_size:
            raise ValueError(f"Missing, empty or linked installer input: {path}")
    if verify_version:
        import win32api
        meta = win32api.GetFileVersionInfo(str(files["PPT_Finder.exe"]), "\\")
        ms, ls = meta["ProductVersionMS"], meta["ProductVersionLS"]
        actual = f"{ms >> 16}.{ms & 65535}.{ls >> 16}.{ls & 65535}"
        if actual != fixed_version:
            raise ValueError(f"Rebuild PPT_Finder.exe first. Its product version is {actual}, expected {version}.")
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        work = Path(temp)
        destination = work / SETUP
        entries = []
        with destination.open("wb") as target:
            target.seek(PREFIX)
            for name, path in files.items():
                print(f"Bundling {name}", flush=True)
                start = target.tell()
                digest = hashlib.sha256()
                with path.open("rb") as source:
                    while data := source.read(4 * 1024 * 1024):
                        digest.update(data)
                        target.write(data)
                size = target.tell() - start
                entries.append(f'new Entry("{name}", {size}L, "{digest.hexdigest()}")')
        generated = work / "Payload.cs"
        generated.write_text(
            "using System.Reflection;\n"
            '[assembly: AssemblyTitle("PPT Finder Setup")]\n'
            '[assembly: AssemblyProduct("PPT Finder")]\n'
            f'[assembly: AssemblyFileVersion("{version}")]\n'
            f'[assembly: AssemblyInformationalVersion("{version}")]\n'
            f'[assembly: AssemblyVersion("{fixed_version}")]\n'
            "static class Payload {\n"
            f'    internal const string Version = "{version}";\n'
            f"    internal const int Prefix = {PREFIX};\n"
            "    internal static readonly Entry[] Files = {\n"
            + ",\n".join("        " + row for row in entries)
            + "\n    };\n}\n",
            encoding="utf-8",
        )
        stub = work / "Installer.exe"
        subprocess.run([
            str(compiler()), "/nologo", "/target:winexe", "/platform:x64", "/optimize+",
            "/codepage:65001", "/reference:System.Windows.Forms.dll", "/reference:System.Drawing.dll",
            f"/win32icon:{PROJECT / 'static/ppt-finder.ico'}",
            f"/win32manifest:{HERE / 'Setup.manifest'}", f"/out:{stub}",
            str(HERE / "Setup.cs"), str(generated),
        ], check=True)
        if stub.stat().st_size > PREFIX:
            raise ValueError("Installer code exceeded the reserved header")
        with destination.open("r+b") as target, stub.open("rb") as source:
            shutil.copyfileobj(source, target)
        print("Verifying all embedded files with the finished installer", flush=True)
        subprocess.run([str(destination), "--verify"], check=True)
        final = output / SETUP
        destination.replace(final)
    print(f"Built {final} ({final.stat().st_size:,} bytes)", flush=True)
    return final


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, default=ROOT / "release")
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    build(args.release.resolve(), args.output.resolve(), (PROJECT / "VERSION").read_text("utf-8").strip())
