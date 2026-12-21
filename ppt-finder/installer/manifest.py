"""Write the two mirrors' single latest-release document from a finished build."""

import argparse
import hashlib
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[2]
INSTALLER = 'PPT-Finder-Setup.exe'


def create_manifest(directory):
    import win32api
    version = (ROOT / 'ppt-finder' / 'VERSION').read_text('ascii').strip()
    if not re.fullmatch(r'[0-9]{1,5}(?:\.[0-9]{1,5}){2,3}', version):
        raise ValueError('Expected a stable three- or four-part version in Git')
    fixed_version = version + '.0' if version.count('.') == 2 else version
    setup = directory / INSTALLER
    info = win32api.GetFileVersionInfo(str(setup), '\\')
    ms, ls = info['FileVersionMS'], info['FileVersionLS']
    if fixed_version != f'{ms >> 16}.{ms & 65535}.{ls >> 16}.{ls & 65535}':
        raise ValueError('Setup and the Git version differ. Rebuild the installer first.')
    with setup.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    metadata = {
        'version': version,
        'tag': version,
        'download': f'https://github.com/siposiosif/PPT_finder_projector/releases/download/{version}/{INSTALLER}',
        'bytes': setup.stat().st_size,
        'sha256': digest,
    }
    manifest = directory / 'version.json'
    manifest.write_text(json.dumps(metadata, indent=2) + '\n', encoding='utf-8')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'dist')
    print(create_manifest(parser.parse_args().output.resolve()))
