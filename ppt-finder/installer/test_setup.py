"""Windows-only smoke checks. No registration, user app launches or system installs."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import build
import manifest


@unittest.skipUnless(sys.platform == "win32", "Setup runs on Windows")
class SetupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=build.HERE)
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()

    def test_three_part_release_label_and_fixed_windows_fields(self):
        import win32api
        from unittest.mock import patch
        for name in build.FILES[:-1]:
            (self.folder / name).write_bytes(b"example")
        version = "2.1.0"
        setup = build.build(self.folder, self.folder / "out", version, verify_version=False)
        info = win32api.GetFileVersionInfo(str(setup), "\\")
        self.assertEqual((info["FileVersionMS"], info["FileVersionLS"]), (2 << 16 | 1, 0))
        lang, codepage = win32api.GetFileVersionInfo(str(setup), r"\VarFileInfo\Translation")[0]
        for field in ("FileVersion", "ProductVersion"):
            key = rf"\StringFileInfo\{lang:04x}{codepage:04x}\{field}"
            self.assertEqual(win32api.GetFileVersionInfo(str(setup), key), version)
        (self.folder / "ppt-finder").mkdir()
        (self.folder / "ppt-finder" / "VERSION").write_text(version)
        with patch.object(manifest, "ROOT", self.folder):
            data = json.loads(manifest.create_manifest(setup.parent).read_bytes())
        self.assertEqual(data["tag"], version)
        self.assertEqual(data["version"], version)
        self.assertEqual(data["download"],
                         "https://github.com/siposiosif/PPT_finder_projector/releases/download/2.1.0/PPT-Finder-Setup.exe")

    def test_artifact_is_allowlisted_and_checks_every_file(self):
        for name in build.FILES[:-1]:
            (self.folder / name).write_bytes(b"example")
        for name in ("config.txt", "ppt_index.json", "voice-models.json"):
            (self.folder / name).write_bytes(b"private-do-not-package")
        setup = build.build(self.folder, self.folder / "out", "2026.12.21.2", verify_version=False)
        data = setup.read_bytes()
        self.assertNotIn(b"private-do-not-package", data)
        self.assertIn((build.ROOT / "LICENSE").read_bytes(), data)
        self.assertIn((build.PROJECT / "open-bibles-master" / "README.md").read_bytes(), data)
        with setup.open("r+b") as output:
            output.seek(build.PREFIX + 2)
            output.write(b"!")
        self.assertEqual(subprocess.run([str(setup), "--verify"], timeout=20).returncode, 1)

    def test_install_upgrade_rollback_and_uninstall(self):
        test = self.folder / "Smoke.exe"
        subprocess.run([
            str(build.compiler()), "/nologo", "/target:exe", "/main:Smoke", "/platform:x64",
            "/codepage:65001", "/reference:System.Windows.Forms.dll", "/reference:System.Drawing.dll",
            f"/out:{test}", str(build.HERE / "Setup.cs"), str(build.HERE / "Smoke.cs"),
        ], check=True)
        subprocess.run([str(test)], cwd=self.folder, check=True, timeout=30)


if __name__ == "__main__":
    unittest.main()
