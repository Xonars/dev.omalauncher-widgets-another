import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
APP=ROOT/"apps/xonars/oma-studio/app.owl"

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
        rows=json.loads((ROOT/"store-collection.json").read_text())
        self.assertEqual(sum(row["path"]=="apps/xonars/oma-studio/app.owl" for row in rows),1)

    def test_test_candidate_never_publishes(self):
        ns=load()
        with patch.dict(ns,read_state=lambda:{"candidate":{"kind":"test"}}):
            for action in ("draft","publish"):
                with self.assertRaisesRegex(RuntimeError,"Тестовые"):
                    ns["perform"](action,[])

    def test_exact_main_guard(self):
        ns=load()
        candidate=dict(sha="a"*40,version="1.12.2",code=77,artifact="4",digest="b"*64)
        with patch.dict(ns,inspect=lambda:dict(candidate,phase="available")):
            self.assertEqual(ns["exact_release"](candidate)["sha"],candidate["sha"])
        with patch.dict(ns,inspect=lambda:dict(candidate,phase="available",sha="c"*40)):
            with self.assertRaises(RuntimeError):
                ns["exact_release"](candidate)

    def test_branch_move_is_rejected(self):
        ns=load()
        def git(*args):
            return "origin/test" if args[0]=="for-each-ref" else "b"*40
        with patch.dict(ns,git=git):
            with self.assertRaises(RuntimeError):
                ns["resolve_ref"]("origin/test","aaaaaaa")

    def test_release_draft_cannot_skip_acceptance(self):
        ns=load()
        candidate=dict(kind="release",sha="a"*40,tested_sha=None)
        with patch.dict(ns,read_state=lambda:{"candidate":candidate},exact_release=lambda c:None,check_tag=lambda c:None,signed=lambda c:(Path("test.apk"),{"sha256":"b"*64})):
            for action in ("draft","publish"):
                with self.assertRaisesRegex(RuntimeError,"подтвердите"):
                    ns["perform"](action,[])

    def test_no_install_and_no_password_args_for_owner(self):
        source=APP.read_text()
        self.assertNotIn("omalauncher-install",source)
        self.assertIn('"--ks-key-alias","androiddebugkey","--out"',source)
        self.assertIn('if candidate.get("tested_sha")!=data["sha256"]',source)

if __name__=="__main__":
    unittest.main()
