"""Windows-only smoke checks. No registration, user app launches or system installs."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import build


@unittest.skipUnless(sys.platform == "win32", "Setup runs on Windows")
class SetupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=build.HERE)
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()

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
