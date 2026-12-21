"""Restore the pinned Open Bibles translations and attribution notice for a clean build."""
import argparse
import hashlib
from pathlib import Path
import re
import tempfile
from urllib.request import urlopen
import zipfile


ROOT = Path(__file__).resolve().parent
DESTINATION = ROOT / 'open-bibles-master'
REVISION = 'f257a3559025c3f873b48a75019f53a9354ed7de'
SOURCE = f'https://codeload.github.com/seven1m/open-bibles/zip/{REVISION}'


def manifest():
    files = {}
    for line in (ROOT / 'bibles.sha256').read_text(encoding='ascii').splitlines():
        match = re.fullmatch(r'([a-f0-9]{64})  (README\.md|[a-z0-9-]+\.(?:usfx|osis|zefania)\.xml)', line)
        if not match or match[2] in files:
            raise ValueError(f'Invalid entry in bibles.sha256: {line}')
        files[match[2]] = match[1]
    if len(files) != 47 or not {'README.md', 'ron-rccv.usfx.xml'} <= files.keys():
        raise ValueError('Expected the attribution notice and all 46 translations in bibles.sha256.')
    return files


def verify(path, expected):
    with path.open('rb') as source:
        actual = hashlib.file_digest(source, 'sha256').hexdigest()
    if actual != expected:
        raise ValueError(f'Checksum mismatch for {path.name}. Keep local edits separately before restoring.')


def download(path):
    print(f'Downloading Open Bibles from {SOURCE} ...', flush=True)
    with urlopen(SOURCE, timeout=60) as response, path.open('xb') as out:
        while chunk := response.read(1024 * 1024):
            if out.tell() + len(chunk) > 128 * 1024 * 1024:
                raise ValueError('Unexpected Open Bibles archive size.')
            out.write(chunk)


def verified_files(*, restore=False):
    """Only listed, verified assets can enter a release. Never replace local edits."""
    expected = manifest()
    missing = []
    for name, digest in expected.items():
        path = DESTINATION / name
        if path.is_file():
            verify(path, digest)
        else:
            missing.append(name)
    if missing and not restore:
        raise ValueError(f'Missing {len(missing)} Open Bibles files. Run python restore_bibles.py first.')
    if missing:
        DESTINATION.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=DESTINATION) as staging:
            archive = Path(staging) / 'source.zip'
            download(archive)
            with zipfile.ZipFile(archive) as source:
                for name in missing:
                    entry = source.getinfo(f'open-bibles-{REVISION}/{name}')
                    if entry.file_size > 32 * 1024 * 1024:
                        raise ValueError(f'Unexpected file size for {name}.')
                    path = Path(staging) / name
                    path.write_bytes(source.read(entry))
                    verify(path, expected[name])
            # Validate the entire download before installing any of its files.
            for name in missing:
                (Path(staging) / name).rename(DESTINATION / name)
    return [DESTINATION / name for name in expected]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Verify existing files offline without downloading.')
    args = parser.parse_args()
    try:
        files = verified_files(restore=not args.check)
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as exc:
        raise SystemExit(f'Open Bibles restore failed: {exc}') from exc
    print(f'Verified {len(files) - 1} translations and the Open Bibles attribution notice.')


if __name__ == '__main__':
    main()
