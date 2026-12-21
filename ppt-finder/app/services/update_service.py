"""Check the two official release mirrors, without running downloaded files."""

from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import re
import tempfile
import threading

from app.core.config import APP_DIR, RESOURCE_DIR

VERSION = Path(RESOURCE_DIR, 'VERSION').read_text(encoding='ascii').strip()
MIRRORS = ('www.pptfinder.ro', 'www.pptfinder.eu')
RELEASES = 'https://github.com/siposiosif/PPT_finder_projector/releases/download'
INSTALLER = 'PPT-Finder-Setup.exe'
MAX_MANIFEST = 4096
# The final date-numbered development build preceded 2.1.0. A stale copy
# on either mirror must never outrank a public release.
RETIRED_BUILD = (2026, 12, 21, 2)


def version_key(text):
    """Compare stable numeric Git tags component by component."""
    if not isinstance(text, str) or not re.fullmatch(r'v?\d{1,5}(?:\.\d{1,5}){2,3}', text, re.ASCII):
        raise ValueError('Invalid release version')
    parts = tuple(map(int, text.removeprefix('v').split('.')))
    if max(parts) > 65535:
        raise ValueError('Version component exceeds the Windows limit')
    return parts + (0,) * (4 - len(parts))


def fetch_release(host):
    # Read only release numbers from the mirrors. The verified numeric tag
    # selects a fixed asset in this project's public GitHub repository.
    client = HTTPSConnection(host, timeout=3)
    try:
        client.request('GET', '/version.json', headers={'Accept': 'application/json',
                                                        'User-Agent': 'PPTFinder-UpdateCheck'})
        with client.getresponse() as response:
            if response.status != 200:
                return None
            data = response.read(MAX_MANIFEST + 1)
            if len(data) > MAX_MANIFEST:
                return None
        manifest = json.loads(data.decode('utf-8-sig'))
        if not isinstance(manifest, dict):
            return None
        tag = manifest.get('version')
        number = version_key(tag)
        if 'tag' in manifest and version_key(manifest['tag']) != number:
            return None
        version = tag.removeprefix('v')
        return number, version, f'{RELEASES}/{version}/{INSTALLER}'
    except (OSError, HTTPException, ValueError, RecursionError):
        return None
    finally:
        client.close()


class UpdateService:
    def __init__(self, directory=APP_DIR, version=VERSION):
        self.preferences = Path(directory, 'update-settings.json')
        self.current = version
        self._number = version_key(version)
        self._lock = threading.Lock()
        self._check_lock = threading.Lock()
        self._checked = False
        self._latest = None
        self._ignored = None
        try:
            data = json.loads(self.preferences.read_text(encoding='utf-8'))
            self.enabled = isinstance(data, dict) and data.get('enabled') is True
        except FileNotFoundError:
            self.enabled = True
        except (ValueError, OSError):
            self.enabled = False

    def _state(self, *, manual=False):
        result = dict(current=self.current, enabled=self.enabled, available=False)
        if not self.enabled:
            return dict(result, status='disabled')
        if not self._latest:
            return dict(result, status='unavailable')
        number, latest, url = self._latest
        if number <= self._number:
            return dict(result, status='current', latest=latest)
        if not manual and self._ignored == latest:
            return dict(result, status='ignored', latest=latest)
        return dict(result, status='available', available=True, latest=latest, url=url)

    def check(self, manual=False):
        # A browser refresh or a second local operator tab should share the
        # startup check. Network work runs in the request, off the UI thread.
        with self._check_lock:
            with self._lock:
                if not self.enabled or (self._checked and not manual):
                    return self._state()
            with ThreadPoolExecutor(max_workers=2) as pool:
                valid = (item for item in pool.map(fetch_release, MIRRORS)
                         if item and item[0] != RETIRED_BUILD)
                latest = max(valid, key=lambda release: release[0], default=None)
            with self._lock:
                if self.enabled:
                    self._latest = latest
                    self._checked = True
                return self._state(manual=manual)

    def ignore(self, version):
        with self._lock:
            if not self._latest or version != self._latest[1]:
                raise ValueError('Unknown release')
            self._ignored = version
            return self._state()

    def set_enabled(self, enabled):
        if type(enabled) is not bool:
            raise ValueError('Expected a boolean')
        with self._lock:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.preferences.parent,
                                             delete=False) as handle:
                json.dump({'enabled': enabled}, handle)
            try:
                os.replace(handle.name, self.preferences)
            finally:
                Path(handle.name).unlink(missing_ok=True)
            self.enabled = enabled
            self._checked = False
            self._latest = self._ignored = None
            return self._state()


update_service = UpdateService()
