import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
APP=ROOT/"archive/apps/xonars/oma-studio/app.owl"

def load():
    text=APP.read_text().split('  let studioHelper = """\n',1)[1].split('\n"""',1)[0]
    ns={"__name__":"offline"}
    exec(compile(text,str(APP),"exec"),ns)
    return ns

class StudioTest(unittest.TestCase):
    def test_generated_app(self):
        spec=importlib.util.spec_from_file_location("studio_pack",ROOT/"tools/repack-oma-studio.py")
        m=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self.assertEqual(m.render(),APP.read_text())
        rows=json.loads((ROOT/"archive/store-collection.json").read_text())
        self.assertEqual(sum(row["path"]=="archive/apps/xonars/oma-studio/app.owl" for row in rows),1)

    def test_dashboard_and_workflow(self):
        source=APP.read_text()
        ns={"__name__":"offline"}
        code=source.split('  let repoHelper = """\n',1)[1].split('\n"""',1)[0]
        exec(compile(code,str(APP),"exec"),ns)
        self.assertEqual(ns["classify"]("OWL widgets improve"),"OWL и виджеты")
        self.assertEqual(ns["classify"]("Release 1.13.0"),"Релизы")
        self.assertIn("origin/main..{base}",code)
        self.assertIn("repo.full_hash",source)
        self.assertIn("showMerged",source)
        self.assertIn("HistoryRows",source)

    def test_build_environment_recovers_arch_perl_path(self):
        ns=load()
        with tempfile.TemporaryDirectory() as tmp:
            env=ns["build_environment"](Path(tmp), {"PATH":"/usr/bin", "JAVA_HOME":"/test/jdk", "ANDROID_HOME":"/test/sdk"})
            self.assertIn("/usr/bin/core_perl",env["PATH"].split(":"))
            self.assertEqual(env["HOST"],"0")
            self.assertEqual(env["ANDROID_HOME"],"/test/sdk")

    def test_shasum_fallback_checks_digest_and_rejects_wrong_algorithm(self):
        import hashlib, shutil, subprocess
        ns=load()
        sha=shutil.which("sha256sum")
        self.assertIsNotNone(sha)
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            with patch.object(ns["shutil"],"which",side_effect=lambda name, **kw: sha if name=="sha256sum" else None):
                env=ns["build_environment"](folder, {"PATH":"/usr/bin"})
            tool=folder/"build-tools/shasum"
            sample=folder/"sample"
            sample.write_bytes(b"OMA Studio")
            good=hashlib.sha256(sample.read_bytes()).hexdigest()
            def check(value):
                return subprocess.run([str(tool),"-a","256","-c","--status"],input=f"{value}  {sample}\n",text=True,env=env).returncode
            self.assertEqual(check(good),0)
            self.assertNotEqual(check("0"*64),0)
            self.assertNotEqual(subprocess.run([str(tool),"-a","1",str(sample)],env=env).returncode,0)
            printed=subprocess.check_output([str(tool),"-a","256",str(sample)],env=env,text=True)
            self.assertTrue(printed.startswith(good))

    def test_failed_build_keeps_previous_candidate(self):
        ns=load()
        from unittest.mock import Mock
        old={"kind":"test","sha":"a"*40,"signed_sha":"b"*64}
        save=Mock()
        new={"kind":"test","sha":"c"*40}
        with patch.dict(ns,read_state=lambda:{"test_candidate":old},resolve_ref=lambda *a:new,local_build=Mock(side_effect=RuntimeError("preflight")),save=save):
            with self.assertRaisesRegex(RuntimeError,"preflight"):
                ns["perform"]("local",["origin/main","c"*40])
        self.assertTrue(all("test_candidate" not in call.kwargs for call in save.call_args_list))
        self.assertIn({"operation_sha":"c"*40},[call.kwargs for call in save.call_args_list])

    def test_guided_workflow_layout(self):
        source=APP.read_text()
        self.assertIn("version: \"1.3.0\"",source)
        self.assertIn("Grid { columns: 6; gap: 2",source)
        self.assertIn("currentReady && !newBuild && !testFailed",source)
        self.assertIn("Подготовить другую сборку",source)
        self.assertIn("started_at=int(time.time())",source)
        self.assertIn("repo.published.behind",source)
        self.assertIn("Проверка на тестовом устройстве",source)

    def test_import_never_becomes_release(self):
        ns=load()
        from unittest.mock import Mock
        save=Mock()
        candidate=dict(kind="test",source="import",version="1.15.0",code=79,raw_sha="b"*64)
        with patch.dict(ns,read_state=lambda:{},import_apk=lambda path:candidate,save=save):
            ns["perform"]("import",["/tmp/test.apk"])
        self.assertIn(candidate,[call.kwargs.get("test_candidate") for call in save.call_args_list])
        self.assertTrue(all("release_candidate" not in call.kwargs for call in save.call_args_list))

    def test_import_archive_exact_entry(self):
        import zipfile
        ns=load()
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp); archive=folder/"ci.zip"; raw=folder/"raw.apk"
            with zipfile.ZipFile(archive,"w") as z: z.writestr("app-foss-debug.apk",b"apk")
            ns["extract_ci_apk"](archive,raw)
            self.assertEqual(raw.read_bytes(),b"apk")
            with zipfile.ZipFile(archive,"w") as z: z.writestr("../app-foss-debug.apk",b"bad")
            with self.assertRaises(RuntimeError): ns["extract_ci_apk"](archive,folder/"other.apk")

    def test_download_progress_and_timeout(self):
        from unittest.mock import Mock
        ns=load()
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp); archive=folder/"ci.zip"; save=Mock()
            process=Mock()
            def start(args, **kw):
                kw["stdout"].write(b"abc");kw["stdout"].flush()
                process.poll.return_value=0
                return process
            with patch.dict(ns,CACHE=folder,save=save),patch.object(ns["subprocess"],"Popen",side_effect=start):
                ns["download_archive"](dict(artifact="1",size=3),archive)
            self.assertEqual(archive.read_bytes(),b"abc")
            self.assertTrue(any(c.kwargs.get("download_percent")==100 for c in save.call_args_list))
            self.assertFalse(save.call_args.kwargs["download_active"])
            archive.unlink()
            process.poll.return_value=None
            with patch.dict(ns,CACHE=folder,save=save),patch.object(ns["subprocess"],"Popen",return_value=process),patch.object(ns["time"],"monotonic",side_effect=[0,61]):
                with self.assertRaisesRegex(RuntimeError,"60 с"):
                    ns["download_archive"](dict(artifact="1",size=3),archive)
            process.terminate.assert_called_once()
            self.assertFalse(archive.exists())

    def test_cancel_is_bound_to_current_download(self):
        ns=load()
        with tempfile.TemporaryDirectory() as tmp:
            token="a"*32
            with patch.dict(ns,CACHE=Path(tmp),read_state=lambda:dict(busy=True,download_active=True,download_token=token)):
                self.assertNotEqual(ns["cancel_download"]("b"*32),"ok")
                self.assertEqual(ns["cancel_download"](token),"ok")
                self.assertTrue((Path(tmp)/("cancel-"+token)).exists())

    def test_test_candidate_never_publishes(self):
        ns=load()
        with patch.dict(ns,read_state=lambda:{"test_candidate":{"kind":"test"}}):
            for action in ("draft","publish"):
                with self.assertRaisesRegex(RuntimeError,"Тестовые"):
                    ns["perform"](action,["test","b"*64])

    def test_exact_main_guard(self):
        ns=load()
        candidate=dict(sha="a"*40,version="1.12.2",code=77,artifact="4",digest="b"*64,tag="v1.12.2")
        with patch.dict(ns,inspect=lambda:dict(candidate,phase="available")):
            self.assertEqual(ns["exact_release"](candidate)["sha"],candidate["sha"])
        with patch.dict(ns,inspect=lambda:dict(candidate,phase="available",sha="c"*40)):
            with self.assertRaises(RuntimeError):
                ns["exact_release"](candidate)

    def test_canonical_tag_and_legacy_history(self):
        import base64
        ns=load()
        sha="a"*40
        gradle=lambda name,code: {"content":base64.b64encode(
            f'versionCode = {code}\nversionName = "{name}"\n'.encode()).decode()}
        rows=[dict(tagName="v1.14.0-build78",isDraft=False,isPrerelease=False),
              dict(tagName="v1.12.0",isDraft=False,isPrerelease=False)]
        def api(path):
            if path=="/branches/main": return {"commit":{"sha":sha}}
            if path=="/commits/v1.12.0": return {"sha":"c"*40}
            if path.endswith("c"*40): return gradle("1.12.0",74)
            if path.endswith(sha): return gradle("1.15.0",79)
            if path.startswith("/actions/"): return {"workflow_runs":[]}
            raise AssertionError(path)
        with patch.dict(ns,api=api,gh=lambda *a:rows):
            result=ns["inspect"]()
            self.assertEqual(result["tag"],"v1.15.0")
            self.assertEqual(result["latest"],78)
            rows.append(dict(tagName="v1.15.0-build79",isDraft=True,isPrerelease=False))
            self.assertEqual(ns["inspect"]()["phase"],"blocked")

    def test_cached_candidate_migrates_without_losing_signed_apk(self):
        from unittest.mock import Mock
        ns=load()
        old=dict(kind="release",sha="a"*40,version="1.15.0",code=79,
                 artifact="4",digest="b"*64,tag="v1.15.0-build79",raw="raw.apk",
                 signed="signed.apk",signed_sha="c"*64,tested_sha="c"*64)
        live=dict(old,tag="v1.15.0",phase="available",latest=78)
        save=Mock()
        with patch.dict(ns,read_state=lambda:{"release_candidate":old},inspect=lambda:live,save=save):
            ns["perform"]("check",[])
            self.assertEqual(save.call_args.kwargs["release_candidate"],dict(old,tag="v1.15.0",latest=78))
            with self.assertRaises(RuntimeError):
                ns["exact_release"](old)
            old["draft_id"]="9"
            with self.assertRaisesRegex(RuntimeError,"черновик"):
                ns["perform"]("check",[])
        self.assertIn('"--title","OMA Another "+candidate["version"],',APP.read_text())

    def test_branch_move_is_rejected(self):
        ns=load()
        def git(*args):
            return "origin/test" if args[0]=="for-each-ref" else "b"*40
        with patch.dict(ns,git=git):
            with self.assertRaises(RuntimeError):
                ns["resolve_ref"]("origin/test","aaaaaaa")

    def test_release_draft_cannot_skip_acceptance(self):
        ns=load()
        candidate=dict(kind="release",sha="a"*40,tested_sha=None,signed_sha="b"*64)
        with patch.dict(ns,read_state=lambda:{"release_candidate":candidate},exact_release=lambda c:None,check_tag=lambda c:None,signed=lambda c:(Path("test.apk"),{"sha256":"b"*64})):
            for action in ("draft","publish"):
                with self.assertRaisesRegex(RuntimeError,"подтвердите"):
                    ns["perform"](action,["release","b"*64])

    def test_test_build_preserves_release_candidate(self):
        ns=load()
        from unittest.mock import Mock
        save=Mock()
        candidate=dict(kind="test",sha="a"*40)
        with patch.dict(ns,read_state=lambda:{"release_candidate":{"draft_id":"9"}},resolve_ref=lambda *a:candidate,select_ci=lambda c:c,fetch_apk=lambda c:c,save=save):
            ns["perform"]("ci",["origin/test","aaaaaaa"])
        self.assertEqual(save.call_args.kwargs["test_candidate"],candidate)
        self.assertTrue(all("release_candidate" not in call.kwargs for call in save.call_args_list))

    def test_stale_sign_request_rejected(self):
        ns=load()
        with patch.dict(ns,read_state=lambda:{"test_candidate":{"kind":"test","raw":"x","raw_sha":"a"*64}}):
            with self.assertRaises(RuntimeError):
                ns["perform"]("sign",["test","b"*64])

    def test_no_install_and_no_password_args_for_owner(self):
        source=APP.read_text()
        self.assertNotIn("omalauncher-install",source)
        self.assertIn('"--ks-key-alias","androiddebugkey","--out"',source)
        self.assertIn('if candidate.get("tested_sha")!=data["sha256"]',source)

if __name__=="__main__":
    unittest.main()
