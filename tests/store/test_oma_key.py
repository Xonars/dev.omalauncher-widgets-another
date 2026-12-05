import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    value=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value
key=module("oma_key",ROOT/"local/owl-ui/oma-key/backend.py")
pack=module("oma_key_pack",ROOT/"tools/repack-oma-key.py")
class KeyTest(unittest.TestCase):
    def test_package(self):
        for path in pack.TARGETS:
            self.assertEqual(path.read_text(),pack.render())
    def test_signer(self):
        a="a"*64
        b="b"*64
        self.assertEqual(key.certificate("Signer #1 certificate SHA-256 digest: "+a+"\nSource Stamp Signer certificate SHA-256 digest: "+b),a)
        self.assertEqual(key.certificate("V3.0 Signer: certificate SHA-256 digest: "+a),a)
        with self.assertRaises(ValueError):
            key.certificate("Signer #1 certificate SHA-256 digest: "+a+"\nSigner #2 certificate SHA-256 digest: "+b)
    def test_package_guard_and_lost_key(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(key,"KEYS",Path(tmp)):
            for name in ("../escape","dev.omalauncher.another","dev.omalauncher"):
                with self.assertRaises(ValueError):
                    key.identity(name)
            folder,path,pin,_=key.identity("dev.oma.browser")
            folder.mkdir()
            key.atomic_json(pin,dict(package="dev.oma.browser",certificate="a"*64))
            with self.assertRaises(ValueError):
                key.identity("dev.oma.browser")
            path.write_bytes(b"fixture")
            self.assertEqual(key.identity("dev.oma.browser")[-1],"a"*64)
    def test_identity_validation(self):
        before=dict(package="dev.oma.browser",code=3,version="0.3.0",signer="b"*64)
        after=dict(before,signer="a"*64)
        key.verify_same(before,after,"a"*64)
        with self.assertRaises(ValueError):
            key.verify_same(before,after,"b"*64)
        with self.assertRaises(ValueError):
            key.verify_same(before,dict(after,code=4),"a"*64)
    def test_password_not_in_argv(self):
        source=(ROOT/"local/owl-ui/oma-key/backend.py").read_text()
        self.assertNotIn("--ks-pass",source)
        self.assertNotIn("--key-pass",source)
        self.assertNotIn("-storepass",source)
        self.assertNotIn("shell=True",source)

    def test_installer_reports_real_result_and_preserves_signed_apk(self):
        current=dict(ok=True,operation="op",output="/tmp/signed.apk",sha="a"*64)
        with tempfile.TemporaryDirectory() as tmp, patch.object(key,"STATE",Path(tmp)/"status.json"):
            key.atomic_json(key.STATE,current)
            with patch.object(key,"install",side_effect=ValueError("Android: INSTALL_FAILED_UPDATE_INCOMPATIBLE")):
                with self.assertRaises(ValueError):
                    key.run_install("op")
            data=key.read_json(key.STATE,{})
            self.assertTrue(data["ok"])
            self.assertEqual(data["output"],current["output"])
            self.assertEqual(data["install_state"],"failed")
            self.assertIn("UPDATE_INCOMPATIBLE",data["install_message"])
            with patch.object(key,"install",return_value="Android confirmed"):
                key.run_install("op")
            self.assertEqual(key.read_json(key.STATE,{})["install_state"],"done")
    def test_installer_diagnostics(self):
        self.assertIn("Подпись",key.installer_error("error: INSTALL_FAILED_UPDATE_INCOMPATIBLE"))
        self.assertIn("более новая",key.installer_error("error: INSTALL_FAILED_VERSION_DOWNGRADE"))
        self.assertIn("неизвестен",key.installer_error("Timed out waiting for Android"))
        self.assertIn("rejected by user",key.installer_error("error: rejected by user"))

    def test_publish_survives_temporary_cleanup_without_hardlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in ("signing.p12","signed.apk"):
                target=root/name
                with tempfile.TemporaryDirectory(dir=root) as work:
                    source=Path(work)/name
                    source.write_bytes(b"fixture")
                    with patch.object(key.os,"link",side_effect=AssertionError("hardlinks forbidden")):
                        key.publish_regular(source,target)
                    self.assertFalse(source.exists())
                self.assertTrue(target.is_file())
                self.assertFalse(target.is_symlink())
                self.assertEqual(target.read_bytes(),b"fixture")
                other=root/"other"
                other.write_bytes(b"other")
                with self.assertRaises(ValueError):
                    key.publish_regular(other,target)
                self.assertEqual(target.read_bytes(),b"fixture")

    def test_missing_result_never_claims_file_available(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(key,"OUTPUT",Path(tmp)):
            missing=Path(tmp)/"missing.apk"
            info=dict(ok=True,output=str(missing),version="0.3.0",code=3)
            state=key.output_status(info)
            self.assertFalse(state["output_available"])
            self.assertIn("устарел",state["output_problem"])
            missing.write_bytes(b"fixture")
            self.assertTrue(key.output_status(info)["output_available"])
            self.assertFalse(key.output_status(dict(info,output_size=99))["output_available"])
    def test_verified_copy_does_not_replace_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            source=root/"source.apk"
            source.write_bytes(b"fixture")
            target=root/"candidate.apk"
            digest=key.file_digest(source)
            key.copy_regular(source,target,digest)
            self.assertEqual(target.read_bytes(),b"fixture")
            self.assertFalse(target.is_symlink())
            with self.assertRaises(FileExistsError):
                key.copy_regular(source,target,digest)
            self.assertEqual(target.read_bytes(),b"fixture")
            failed=root/"failed.apk"
            with self.assertRaises(ValueError):
                key.copy_regular(source,failed,"0"*64)
            self.assertFalse(failed.exists())

    def test_sign_recorded_preserves_result_before_install(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(key,"STATE",Path(tmp)/"status.json"):
            result=dict(ok=True,busy=False,operation="new-op",output="/tmp/signed.apk",sha="a"*64)
            with patch.object(key,"sign",return_value=result):
                self.assertEqual(key.sign_recorded("source.apk","b"*64),result)
            self.assertEqual(key.read_json(key.STATE,{}),result)
            with patch.object(key,"install",side_effect=ValueError("rejected by user")):
                with self.assertRaises(ValueError):
                    key.run_install(result["operation"])
            current=key.read_json(key.STATE,{})
            self.assertTrue(current["ok"])
            self.assertEqual(current["install_state"],"failed")
            self.assertEqual(current["operation"],"new-op")

    def test_sign_failure_has_no_installable_result(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(key,"STATE",Path(tmp)/"status.json"):
            with patch.object(key,"sign",side_effect=ValueError("wrong password")):
                with self.assertRaises(ValueError):
                    key.sign_recorded("source.apk","a"*64)
            self.assertFalse(key.read_json(key.STATE,{})["ok"])
            self.assertFalse(key.read_json(key.STATE,{})["busy"])
            with patch.object(key,"install") as installer:
                with self.assertRaises(ValueError):
                    key.run_install("old-op")
                installer.assert_not_called()

    def test_android_import_uses_picker_and_private_inbox(self):
        import json
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp, patch.object(key,"INBOX",Path(tmp)/"inbox"):
            def pick(args,**kwargs):
                self.assertEqual(args[:2],["/bin/omalauncher","pick"])
                self.assertEqual(Path(args[2]).parent,key.INBOX)
                selected=Path(args[2])/"from-studio.apk"
                selected.write_bytes(b"fixture")
                return SimpleNamespace(returncode=0,stdout=json.dumps([str(selected)]))
            with patch.object(key.shutil,"which",return_value="/bin/omalauncher"), patch.object(key.subprocess,"run",side_effect=pick):
                paths=key.import_android()
            self.assertEqual(len(paths),1)
            self.assertEqual(Path(paths[0]).parent,key.INBOX)
            self.assertEqual(Path(paths[0]).read_bytes(),b"fixture")
            self.assertEqual(list(key.INBOX.iterdir()),[Path(paths[0])])

    def test_android_import_rejects_outside_and_cancel(self):
        import json
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp, patch.object(key,"INBOX",Path(tmp)/"inbox"):
            outside=Path(tmp)/"outside.apk"
            outside.write_bytes(b"fixture")
            for reply in (SimpleNamespace(returncode=0,stdout=json.dumps([str(outside)])),
                          SimpleNamespace(returncode=1,stdout="")):
                with patch.object(key.shutil,"which",return_value="/bin/omalauncher"), patch.object(key.subprocess,"run",return_value=reply):
                    with self.assertRaises(ValueError):
                        key.import_android()
            self.assertEqual(list(key.INBOX.iterdir()),[])
            self.assertEqual(outside.read_bytes(),b"fixture")

    def test_devkit_activation_keeps_keys(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(key,"ROOT",Path(tmp)), patch.object(key,"DEVKIT",Path(tmp)/"devkit.py"):
            marker=Path(tmp)/"signing.p12"
            marker.write_bytes(b"existing")
            key.enable_devkit("print('ok')")
            self.assertEqual(key.DEVKIT.read_text(),"print('ok')")
            self.assertEqual(marker.read_bytes(),b"existing")

    def test_store_studio_candidate_allowlist(self):
        job="12345678-1234-1234-1234-123456789abc"
        name="dev.oma.store-2-aaaaaaaa-"+job+".apk"
        self.assertEqual(key.studio_job(job,name,"a"*64)[1],"dev.oma.store")
        files_name="dev.oma.files-1-aaaaaaaa-"+job+".apk"
        self.assertEqual(key.studio_job(job,files_name,"a"*64)[1],"dev.oma.files")
        for pkg in ("dev.oma.other","dev.oma.storefake","dev.oma.filesfake","dev.omalauncher.another"):
            with self.assertRaises(ValueError):
                key.studio_job(job,pkg+"-2-aaaaaaaa-"+job+".apk","a"*64)

    def test_studio_deploy_rejects_bad_candidate(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(key,"JOBS",Path(tmp)/"jobs"):
            for name in ("../file.apk","dev.omalauncher.another-1-aaaaaaaa-12345678-1234-1234-1234-123456789abc.apk"):
                with self.assertRaises(ValueError):
                    key.studio_deploy("12345678-1234-1234-1234-123456789abc",name,"a"*64)
            self.assertFalse(key.JOBS.exists())

    def test_studio_deploy_uses_pinned_key_and_reports_real_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            inbox=root/"inbox"
            inbox.mkdir()
            job="12345678-1234-1234-1234-123456789abc"
            pkg="dev.oma.notes"
            candidate=inbox/(pkg+"-1-aaaaaaaa-"+job+".apk")
            candidate.write_bytes(b"fixture")
            sha=key.file_digest(candidate)
            signing=root/"signing.p12"
            signing.write_bytes(b"existing")
            with patch.object(key,"INBOX",inbox), patch.object(key,"JOBS",root/"jobs"), patch.object(key,"tools"), patch.object(key,"inspect_apk",return_value=dict(package=pkg,code=1)), patch.object(key,"identity",return_value=(root,signing,root/"identity.json","a"*64)), patch.object(key,"sign_recorded",return_value=dict(message="signed",operation="op",sha="b"*64,signer="a"*64,output=str(root/(pkg+"-1-12345678.apk")))) as sign, patch.object(key,"run_install",return_value="installed") as install:
                key.studio_deploy(job,candidate.name,sha)
                sign.assert_called_once_with(str(candidate.resolve()),sha)
                install.assert_called_once_with("op")
                receipt=key.read_json(key.JOBS/(job+".json"),{})
                self.assertEqual(receipt["state"],"installed")
                self.assertEqual(receipt["sha256"],sha)
                self.assertEqual(receipt["signedSha256"],"b"*64)
                self.assertEqual(receipt["certificateSha256"],"a"*64)
                self.assertEqual(receipt["signedFilename"],pkg+"-1-12345678.apk")
                with self.assertRaises(ValueError):
                    key.studio_deploy(job,candidate.name,sha)
                self.assertEqual(install.call_count,1)
    def test_studio_busy_has_its_own_status(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(key,"JOBS",Path(tmp)/"jobs"), patch.object(key,"LOCK",Path(tmp)/"lock"):
            job="12345678-1234-1234-1234-123456789abc"
            name="dev.oma.notes-1-aaaaaaaa-"+job+".apk"
            with patch.object(key.fcntl,"flock",side_effect=BlockingIOError):
                with self.assertRaises(ValueError):
                    key.locked_studio_deploy(job,name,"a"*64)
            self.assertEqual(key.read_json(key.JOBS/(job+".json"),{})["state"],"busy")
