"""Offline regression checks for the embedded OMA Update release helper."""
import hashlib
import json
import pathlib
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[2]
OWL = ROOT / "archive/apps/xonars/oma-update/app.owl"
SOURCE = ROOT / "local/phone-widgets/76-oma-update-app.owl"

def helper(path):
    return path.read_text().split('let releaseHelper = """\n', 1)[1].split('"""', 1)[0]

ns = {"__name__": "release_test"}
exec(compile(helper(OWL), str(OWL), "exec"), ns)

class Releases(unittest.TestCase):
    def asset(self, **kw):
        return dict(id=42, name="OMA-Another-70.apk", state="uploaded", size=123,
                    digest="sha256:" + "a"*64, **{}) | kw

    def release(self, *assets, **kw):
        return dict(tag_name="v70", assets=list(assets), published_at="2026-11-26", **kw)

    def test_source_matches_store(self):
        self.assertEqual(helper(OWL), helper(SOURCE))

    def test_selection(self):
        chosen = ns["select_release"](self.release(self.asset(), self.asset(name="OMA-Another-ci.apk")))
        self.assertEqual(chosen["id"], 42)
        self.assertEqual(chosen["sha256"], "a"*64)
        self.assertIsNone(ns["select_release"](self.release(self.asset(name="other.apk"))))
        self.assertEqual(ns["select_release"](self.release(self.asset(name="app-foss-debug.apk")))["id"], 42)

    def test_invalid_metadata(self):
        for release in (self.release(self.asset(digest=None)), self.release(self.asset(size=0)),
                        self.release(self.asset(), self.asset(id=43)), self.release(self.asset(), prerelease=True)):
            with self.assertRaises(RuntimeError):
                ns["select_release"](release)

    def test_no_release_vs_no_access(self):
        error = ns["HttpFailure"]
        with patch.dict(ns, api=lambda *a: (_ for _ in ()).throw(error(404)) if a[0] else {}):
            self.assertIsNone(ns["latest"]("token"))
        with patch.dict(ns, api=lambda *a: (_ for _ in ()).throw(error(404))):
            with self.assertRaisesRegex(RuntimeError, "Нет доступа"):
                ns["latest"]("token")

    def test_package_and_signature(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / "a.apk"
            import zipfile
            header = b"\x7fELF\x02\x01" + bytes(12) + (183).to_bytes(2,"little")
            with zipfile.ZipFile(path, "w") as z:
                for name in ns["LIBRARIES"]:
                    z.writestr("lib/arm64-v8a/" + name, header)
            asset = dict(size=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            for pkg, cert, ok in ((ns["APP"], ns["CERT"], True), ("wrong", ns["CERT"], False),
                                  (ns["APP"], "0"*64, False)):
                def output(args, **kw):
                    return ("package: name='%s' versionCode='70'" % pkg if args[0].endswith("aapt2")
                            else "Signer #1 certificate SHA-256 digest: " + cert)
                with patch.dict(ns, tools=lambda: pathlib.Path(folder)), patch("subprocess.check_output", side_effect=output):
                    if ok:
                        self.assertEqual(ns["verify"](path, asset), 70)
                    else:
                        with self.assertRaises(RuntimeError):
                            ns["verify"](path, asset)
            with self.assertRaisesRegex(RuntimeError, "SHA-256"):
                ns["verify"](path, dict(asset, sha256="0"*64))

    def test_redirect_does_not_forward_credentials(self):
        import io
        import urllib.error
        from unittest.mock import Mock
        redirect = urllib.error.HTTPError(
            ns["API"] + "/releases/assets/42", 302, "Found",
            {"Location": "https://release-assets.githubusercontent.com/download?sig=example"}, io.BytesIO())
        opener = Mock()
        opener.open.side_effect = [redirect, io.BytesIO(b"apk")]
        with patch("urllib.request.build_opener", return_value=opener):
            with ns["open_url"](ns["API"] + "/releases/assets/42", "test-token", True) as response:
                self.assertEqual(response.read(), b"apk")
        first, second = [call.args[0] for call in opener.open.call_args_list]
        self.assertEqual(first.get_header("Authorization"), "Bearer test-token")
        self.assertIsNone(second.get_header("Authorization"))

    def test_install_rejects_same_version_and_downgrade(self):
        import tempfile
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as folder:
            cache = pathlib.Path(folder)
            for installed in (70, 71):
                selected = self.release(self.asset())
                state = {"phase": "ready", "selected": ns["select_release"](selected)}
                saved = Mock()
                with patch.dict(ns, CACHE=cache / "releases", read=lambda: state, save=saved,
                                verify=lambda *a: 70, installed=lambda: installed), patch("subprocess.run") as run:
                    ns["worker"]("install")
                    run.assert_not_called()
                    self.assertEqual(saved.call_args.kwargs["phase"], "current")

    def test_recheck_reuses_verified_version(self):
        from unittest.mock import Mock
        selected = ns["select_release"](self.release(self.asset()))
        for version, phase in ((75, "current"), (74, "current"), (73, "available")):
            old = dict(selected=selected, code=74, phase="current")
            saved = Mock()
            with patch.dict(ns, read=lambda: old, save=saved, installed=lambda: version,
                            latest=lambda _, **kw: dict(selected, notes="changed"), token=lambda: "",
                            local_candidate=lambda _: False), patch.dict(ns, verify=Mock()) as patched:
                ns["perform"]("check")
                patched["verify"].assert_not_called()
            self.assertEqual(saved.call_args.kwargs["code"], 74)
            self.assertEqual(saved.call_args.kwargs["phase"], phase)

    def test_asset_identity_and_missing_local_file(self):
        selected = ns["select_release"](self.release(self.asset()))
        old = dict(verified=dict(key=ns["asset_key"](selected), code=74))
        self.assertEqual(ns["known_code"](old, dict(selected, notes="new")), 74)
        self.assertIsNone(ns["known_code"](old, dict(selected, sha256="b"*64)))
        self.assertIsNone(ns["known_code"](old, dict(selected, id=43)))
        self.assertIsNone(ns["known_code"](old, dict(selected, size=124)))
        self.assertEqual(ns["checked_state"](selected, 73, 74, False)["phase"], "available")
        self.assertEqual(ns["checked_state"](selected, 75, 74, False)["phase"], "current")

    def test_recover_version_from_old_local_apk(self):
        from unittest.mock import Mock
        selected = ns["select_release"](self.release(self.asset()))
        saved = Mock()
        with patch.dict(ns, read=lambda: {}, save=saved, installed=lambda: 75,
                        latest=lambda _, **kw: selected, token=lambda: "", local_candidate=lambda _: True,
                        verify=Mock(return_value=74)) as patched:
            ns["perform"]("check")
            patched["verify"].assert_called_once()
        self.assertEqual(saved.call_args.kwargs["code"], 74)
        self.assertEqual(saved.call_args.kwargs["phase"], "current")

    def test_download_skips_known_older_asset(self):
        from unittest.mock import Mock
        selected = ns["select_release"](self.release(self.asset()))
        saved = Mock()
        old = dict(selected=selected, phase="current", code=74)
        with patch.dict(ns, read=lambda: old, save=saved, installed=lambda: 75, download=Mock()) as patched:
            ns["perform"]("download")
            patched["download"].assert_not_called()
        self.assertEqual(saved.call_args.kwargs["phase"], "current")

    def test_notes_plain_text_and_trusted_pr(self):
        items = ns["notes_items"]("## What's Changed\n* Fix UI by @Xonars in https://github.com/Xonars/dev.omalauncher-another/pull/7\n* Other https://example.org/pull/8")
        self.assertEqual(items[0]["kind"], "heading")
        self.assertEqual(items[1], dict(kind="item", text="Fix UI", pr="7"))
        self.assertEqual(items[2]["pr"], "")

    def test_metadata_matches_asset(self):
        selected = ns["select_release"](self.release(self.asset()))
        data = dict(schema=1, applicationId=ns["APP"], versionName="1.12.0", versionCode=74,
                    apk=selected["name"], size=selected["size"], sha256=selected["sha256"])
        self.assertEqual(ns["metadata_code"](data, selected), 74)
        for patch_data in (dict(size=0), dict(sha256="b"*64), dict(versionCode=True), dict(apk="wrong.apk")):
            with self.assertRaises(ValueError):
                ns["metadata_code"](data | patch_data, selected)

    def test_old_notes_are_migrated_without_network(self):
        old = dict(selected=dict(notes="## Changes\n* Fix UI"), code=74, phase="current")
        new = ns["migrate_notes"](old)
        self.assertEqual(new["selected"]["notes_items"][1]["text"], "Fix UI")
        self.assertEqual(new["code"], 74)
        self.assertNotIn("notes_items", old["selected"])
        self.assertEqual(ns["migrate_notes"](new), new)

    def test_legacy_tag_hint_not_verified(self):
        import base64
        selected = ns["select_release"](self.release(self.asset(),))
        selected["tag"] = "v1.12.0"
        def api(path, secret):
            if path.startswith("/commits/"):
                return dict(sha="a"*40)
            return dict(content=base64.b64encode(b"versionCode = 74\n").decode())
        with patch.dict(ns, api=api):
            self.assertEqual(ns["release_hint"]({}, selected, ""), dict(hint_code=74, hint_source="tag"))
        self.assertIsNone(ns["known_code"]({}, selected))

    def test_manifest_digest_and_asset_binding(self):
        import io
        selected = ns["select_release"](self.release(self.asset()))
        data = dict(schema=1, applicationId=ns["APP"], versionName="1.12.0", versionCode=74,
                    apk=selected["name"], size=selected["size"], sha256=selected["sha256"])
        raw = json.dumps(data).encode()
        asset = dict(name="release.json", id=51, size=len(raw), state="uploaded",
                     digest="sha256:" + hashlib.sha256(raw).hexdigest())
        with patch.dict(ns, open_url=lambda *a: io.BytesIO(raw)):
            self.assertEqual(ns["release_hint"](dict(assets=[asset]), selected, ""),
                             dict(hint_code=74, hint_source="manifest"))
            bad = dict(asset, digest="sha256:"+"0"*64)
            self.assertIn("hint_warning", ns["release_hint"](dict(assets=[bad]), selected, ""))
        self.assertIsNone(ns["known_code"]({}, dict(selected, hint_code=74)))

if __name__ == "__main__":
    unittest.main()
