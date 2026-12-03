"""Synthetic signing/install fixture: no SDK, keys, device or actual APK required."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / "local/owl-ui/oma-key/backend.py"
old_mask = os.umask(0o077)
try:
    spec = importlib.util.spec_from_file_location("oma_key_backend", SOURCE)
    key = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(key)
finally:
    os.umask(old_mask)


class ReceiptTest(unittest.TestCase):
    def test_receipt_is_bound_to_job_and_preserved_on_install_failure(self):
        for fail in (False, True):
            with self.subTest(fail=fail), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                inbox = root / "inbox"
                inbox.mkdir()
                jobs = root / "jobs"
                pinned = root / "signing.p12"
                pinned.write_bytes(b"fixture")
                pkg = "dev.oma.notes"
                job = "00000000-0000-4000-8000-000000000001"
                name = pkg + "-1-aaaaaaaa-" + job + ".apk"
                (inbox / name).write_bytes(b"source")
                sha = hashlib.sha256(b"source").hexdigest()
                signed = dict(message="fixture", sha="b"*64, signer="c"*64,
                              output=str(root / (pkg+"-1-12345678.apk")), operation="fixture")
                with patch.multiple(key, INBOX=inbox, JOBS=jobs, STATE=root/"status.json"), \
                     patch.object(key, "tools", return_value=root), \
                     patch.object(key, "inspect_apk", return_value=dict(package=pkg, code=1)), \
                     patch.object(key, "identity", return_value=(root,pinned,root/"identity.json","c"*64)), \
                     patch.object(key, "sign_recorded", return_value=signed), \
                     patch.object(key, "run_install", side_effect=ValueError("failed") if fail else None):
                    if fail:
                        with self.assertRaises(ValueError):
                            key.studio_deploy(job,name,sha)
                    else:
                        key.studio_deploy(job,name,sha)
                row = json.loads((jobs / (job+".json")).read_text())
                self.assertEqual(row["sha256"],sha)
                self.assertEqual(row["signedSha256"],"b"*64)
                self.assertEqual(row["certificateSha256"],"c"*64)
                self.assertEqual(row["state"],"install_failed" if fail else "installed")
                self.assertEqual(row["signedFilename"],pkg+"-1-12345678.apk")


if __name__ == "__main__":
    unittest.main()
