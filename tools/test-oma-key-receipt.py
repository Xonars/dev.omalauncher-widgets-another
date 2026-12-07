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
                pkg = "dev.oma.store"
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


class SignOnlyTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.build=self.root/"OMA-Build"
        self.build.mkdir()
        self.output=self.root/"OMA-Key"
        self.output.mkdir()
        self.jobs=self.root/"jobs"
        self.pkg="dev.oma.store"
        self.code=8
        self.job="00000000-0000-4000-8000-000000000002"
        self.build_job="20261204T074827Z-5deb85f2"
        self.commit="a"*40
        self.name=f"{self.pkg}-{self.code}-{self.commit[:8]}-{self.build_job}.apk"
        self.source=self.build/self.name
        self.source.write_bytes(b"source")
        self.sha=hashlib.sha256(b"source").hexdigest()
        self.cert="c"*64
        self.signed=self.output/(self.pkg+"-8-12345678.apk")
        self.signed.write_bytes(b"signed")
        self.signed_sha=hashlib.sha256(b"signed").hexdigest()
        self.pin=self.root/"signing.p12"
        self.pin.write_bytes(b"fixture")
        self.result=dict(ok=True,package=self.pkg,code=8,source_sha=self.sha,
            source=str(self.source),output=str(self.signed),sha=self.signed_sha,
            signer=self.cert,message="fixture",operation="fixture")
        self.args=(self.job,self.name,self.sha,self.commit,self.build_job)
        self.receipt=self.jobs/(self.job+".json")
        patches=patch.multiple(key,BUILD=self.build,OUTPUT=self.output,JOBS=self.jobs,
                               STATE=self.root/"status.json",LOCK=self.root/"operation.lock")
        patches.start()
        self.addCleanup(patches.stop)
        for attr,value in [("tools",self.root),("inspect_apk",dict(package=self.pkg,code=8)),
                           ("identity",(self.root,self.pin,self.root/"identity.json",self.cert))]:
            p=patch.object(key,attr,return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def test_signed_receipt_and_no_install(self):
        with patch.object(key,"sign_recorded",return_value=self.result) as sign, \
             patch.object(key,"run_install") as install:
            key.locked_studio_sign(*self.args)
            sign.assert_called_once_with(str(self.source),self.sha)
            install.assert_not_called()
        row=json.loads(self.receipt.read_text())
        self.assertEqual(row["state"],"signed")
        self.assertEqual(row["mode"],"sign-only")
        self.assertEqual(row["sha256"],self.sha)
        self.assertEqual(row["commit"],self.commit)
        self.assertEqual(row["buildJob"],self.build_job)
        self.assertEqual(row["sourceFilename"],self.name)
        self.assertEqual(row["signedSha256"],self.signed_sha)
        self.assertEqual(row["certificateSha256"],self.cert)
        self.assertEqual(row["signedFilename"],self.signed.name)
        with patch.object(key,"sign_recorded") as sign, self.assertRaises(ValueError):
            key.locked_studio_sign(*self.args)
        sign.assert_not_called()

    def test_terminal_typed_requests_and_foreign_package_denial(self):
        package="dev.oma.terminal"
        name=f"{package}-{self.code}-{self.commit[:8]}-{self.build_job}.apk"
        request=key.studio_sign_request(self.job,name,self.sha,self.commit,self.build_job)
        self.assertEqual(request["package"],package)
        self.assertEqual(request["mode"],"sign-only")
        staged=f"{package}-{self.code}-{self.commit[:8]}-{self.job}.apk"
        self.assertEqual(key.studio_job(self.job,staged,self.sha)[1],package)
        with self.assertRaises(ValueError):
            key.studio_job(self.job,staged.replace(package,"dev.oma.unknown"),self.sha)
        with self.assertRaises(ValueError):
            key.studio_sign_request(self.job,name.replace(package,"dev.oma.unknown"),self.sha,self.commit,self.build_job)

    def test_input_typed_requests_and_foreign_package_denial(self):
        package="dev.oma.input"
        name=f"{package}-{self.code}-{self.commit[:8]}-{self.build_job}.apk"
        request=key.studio_sign_request(self.job,name,self.sha,self.commit,self.build_job)
        self.assertEqual(request["package"],package)
        self.assertEqual(request["mode"],"sign-only")
        staged=f"{package}-{self.code}-{self.commit[:8]}-{self.job}.apk"
        self.assertEqual(key.studio_job(self.job,staged,self.sha)[1],package)
        with self.assertRaises(ValueError):
            key.studio_job(self.job,staged.replace(package,"dev.oma.unknown"),self.sha)
        with self.assertRaises(ValueError):
            key.studio_sign_request(self.job,name.replace(package,"dev.oma.unknown"),self.sha,self.commit,self.build_job)

    def test_invalid_requests(self):
        for i,value in [(0,"bad"),(1,"../"+self.name),(1,self.name.replace("store","other")),
                        (1,self.name.replace("-8-","-999999999999-")),(2,"bad"),
                        (3,"b"*40),(4,"20261204T074827Z-aaaaaaaa")]:
            args=list(self.args)
            args[i]=value
            with self.subTest(i=i,value=value),self.assertRaises(ValueError):
                key.studio_sign_request(*args)
        self.assertFalse(self.receipt.exists())

    def test_tampered_source_and_unpinned_key(self):
        self.source.write_bytes(b"changed")
        with patch.object(key,"sign_recorded") as sign, self.assertRaises(ValueError):
            key.locked_studio_sign(*self.args)
        sign.assert_not_called()
        self.assertEqual(json.loads(self.receipt.read_text())["state"],"sign_failed")
        self.receipt.unlink()
        self.source.write_bytes(b"source")
        with patch.object(key,"identity",return_value=(self.root,self.pin,self.root/"identity.json","")), \
             patch.object(key,"sign_recorded") as sign, self.assertRaises(ValueError):
            key.locked_studio_sign(*self.args)
        sign.assert_not_called()
        self.assertEqual(json.loads(self.receipt.read_text())["state"],"sign_failed")

    def test_tampered_result_and_sign_failure(self):
        self.signed.write_bytes(b"tampered")
        with patch.object(key,"sign_recorded",return_value=self.result), \
             patch.object(key,"run_install") as install, self.assertRaises(ValueError):
            key.locked_studio_sign(*self.args)
        install.assert_not_called()
        row=json.loads(self.receipt.read_text())
        self.assertEqual(row["state"],"sign_failed")
        self.assertNotIn("signedSha256",row)
        self.receipt.unlink()
        with patch.object(key,"sign_recorded",side_effect=ValueError("cancelled")), \
             patch.object(key,"run_install") as install, self.assertRaises(ValueError):
            key.locked_studio_sign(*self.args)
        install.assert_not_called()
        self.assertEqual(json.loads(self.receipt.read_text())["state"],"sign_failed")

    def test_busy_lock_does_not_sign(self):
        with key.LOCK.open("a") as lock:
            key.fcntl.flock(lock,key.fcntl.LOCK_EX|key.fcntl.LOCK_NB)
            with patch.object(key,"sign_recorded") as sign, self.assertRaises(ValueError):
                key.locked_studio_sign(*self.args)
            sign.assert_not_called()
        self.assertEqual(json.loads(self.receipt.read_text())["state"],"busy")


if __name__ == "__main__":
    unittest.main()
