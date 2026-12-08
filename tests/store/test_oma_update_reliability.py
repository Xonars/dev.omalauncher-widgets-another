import pathlib
import tempfile
import unittest
from unittest.mock import patch
import subprocess
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
def load(path, name):
    code = path.read_text().split('let ' + name + ' = """\n', 1)[1].split('"""', 1)[0]
    ns = {"__name__": "offline"}
    exec(compile(code, str(path), "exec"), ns)
    return ns

class Reliability(unittest.TestCase):
    def test_snapshot_survives_error_and_is_ref_specific(self):
        ns = load(ROOT / "archive/apps/xonars/oma-update/app.owl", "repoHelper")
        with tempfile.TemporaryDirectory() as tmp:
            cache = pathlib.Path(tmp)
            with patch.dict(ns, CACHE=cache, SYNC=cache/"sync.json",
                            dashboard=lambda ref: dict(ref=ref, error="", ahead=283)):
                first = ns["cached_dashboard"]("origin/main")
                self.assertEqual(first["ahead"], 283)
                with patch.dict(ns, dashboard=lambda ref: (_ for _ in ()).throw(RuntimeError("Git failed"))):
                    (cache/"sync.json").write_text('{"attempted":' + str(int(time.time())+1) + '}')
                    stale = ns["cached_dashboard"]("origin/main")
                    self.assertEqual(stale["ahead"], 283)
                    self.assertTrue(stale["stale"])
                    self.assertEqual(stale["error"], "")
                    other = ns["cached_dashboard"]("other")
                    self.assertNotIn("ahead", other)
                    self.assertEqual(other["error"], "Git failed")

    def test_producer_consumer_contract(self):
        producer = load(ROOT / "archive/apps/xonars/oma-release/app.owl", "metadataHelper")
        consumer = load(ROOT / "archive/apps/xonars/oma-update/app.owl", "releaseHelper")
        import hashlib
        import zipfile
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp)/"OMA-Another-1.12.0.apk"
            with zipfile.ZipFile(path, "w") as z:
                for name in producer["LIBRARIES"]:
                    z.writestr("lib/arm64-v8a/"+name, b"\x7fELF\x02\x01"+bytes(12)+(183).to_bytes(2,"little"))
            def output(args, **kw):
                if args[0].endswith("aapt2"):
                    return "package: name='dev.omalauncher.another' versionCode='74' versionName='1.12.0'"
                return "Signer #1 certificate SHA-256 digest: "+producer["CERTIFICATE"]
            with patch("subprocess.check_output", side_effect=output):
                data = producer["make_metadata"](path, "1.12.0", 74, pathlib.Path(tmp))
            selected = dict(name=path.name, size=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertEqual(consumer["metadata_code"](data, selected), 74)
