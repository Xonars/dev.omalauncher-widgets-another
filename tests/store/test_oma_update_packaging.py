import pathlib
import subprocess
import sys
import unittest
import zipfile
import json

ROOT = pathlib.Path(__file__).resolve().parents[2]

class OmaUpdatePackaging(unittest.TestCase):
    def test_reproducible(self):
        subprocess.run([sys.executable, str(ROOT / "tools/repack-oma-update.py"), "--check"], check=True)

    def test_installer_is_bundled(self):
        row = next(r for r in json.loads((ROOT / "archive/store-collection.json").read_text())
                   if r["source"] == "76-oma-update-app.owl")
        with zipfile.ZipFile(ROOT / row["resources"]) as archive:
            for name in ("install.py", "apk_verify.py", "updater.py"):
                self.assertIn("support/oma-updater/" + name, archive.namelist())

    def test_shared_verification(self):
        code = (ROOT / "local/support/oma-updater/apk_verify.py").read_text()
        owl = (ROOT / "local/phone-widgets/76-oma-update-app.owl").read_text()
        self.assertIn(code[code.index("def validate_badging"):code.index("def main()")], owl)
