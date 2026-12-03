#!/usr/bin/env python3
"""Local Git fixture for the publication path; no network or GitHub credentials."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().with_name("owl-publish.py")
spec = importlib.util.spec_from_file_location("owl_publish", SOURCE)
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)


class PublishTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.repo = root/"repo"
        self.repo.mkdir()
        self.remote = root/"remote.git"
        subprocess.run(["git","init","--bare",str(self.remote)],check=True,capture_output=True)
        self.git("init","-b","main")
        self.git("config","user.name","OWL fixture")
        self.git("config","user.email","fixture@example.invalid")
        (self.repo/"README.md").write_text("source, not public")
        self.git("add","README.md")
        self.git("commit","-m","fixture")
        self.git("remote","add","origin",str(self.remote))
        self.git("push","-u","origin","main")
        self.commit = self.git("rev-parse","HEAD")
        self.site = root/"site"
        self.site.mkdir()
        (self.site/"apps.json").write_text('{"apps":[]}')
        (self.site/".nojekyll").touch()
        self.manifest = dict(schema=1,sourceCommit=self.commit,counts={"apps":0},
                             files={p.name:publisher.sha256(p) for p in self.site.iterdir()})
        (self.site/"oma-publication.json").write_text(json.dumps(self.manifest))

    def git(self,*args):
        return subprocess.check_output(["git","-C",str(self.repo),*args],text=True).strip()

    def invoke(self):
        # The module's default cwd arguments were bound at import time; override
        # only their cwd, while retaining the real Git and subprocess behavior.
        original_run = publisher.run
        original_git = publisher.git
        def run(args,cwd=self.repo,**kwargs):
            return original_run(args,cwd=cwd,**kwargs)
        def git(*args,cwd=self.repo,**kwargs):
            return original_git(*args,cwd=cwd,**kwargs)
        with patch.object(publisher,"run",run), patch.object(publisher,"git",git):
            publisher.publish(self.commit,self.site,self.manifest)

    def test_static_only_and_fast_forward_history(self):
        self.invoke()
        self.git("fetch","origin","gh-pages")
        first = self.git("rev-parse","FETCH_HEAD")
        self.assertEqual(set(self.git("ls-tree","-r","--name-only",first).splitlines()),
                         {"apps.json",".nojekyll","oma-publication.json"})
        self.invoke()
        self.git("fetch","origin","gh-pages")
        self.assertEqual(self.git("rev-parse","FETCH_HEAD^"),first)
        self.assertEqual(self.git("rev-parse","HEAD"),self.commit)
        self.assertEqual(self.git("status","--porcelain"),"")

    def test_modified_bytes_block_publication(self):
        (self.site/"apps.json").write_text("changed")
        with self.assertRaises(ValueError):
            self.invoke()
        self.assertEqual(self.git("ls-remote","--refs","origin","refs/heads/gh-pages"),"")

    def test_unexpected_file_blocks_publication(self):
        (self.site/"unexpected.txt").write_text("not reviewed")
        with self.assertRaises(ValueError):
            self.invoke()
        self.assertEqual(self.git("ls-remote","--refs","origin","refs/heads/gh-pages"),"")

    def test_explicit_expected_commit_is_checked_before_build_or_push(self):
        import sys
        args = ["owl-publish.py", "publish", "--confirm", "--output", str(self.site/"new"),
                "--expected-commit", "a"*40]
        with patch.object(sys, "argv", args), patch.object(publisher, "git", return_value="false"), \
             patch.object(publisher, "resolve", return_value=self.commit), \
             patch.object(publisher, "build_site") as build, patch.object(publisher, "publish") as publish:
            with self.assertRaisesRegex(ValueError, "Selected source commit changed"):
                publisher.main()
            build.assert_not_called()
            publish.assert_not_called()

    def test_stage_reporting_and_cancellation_gate(self):
        control = self.site/"control"
        control.mkdir()
        with patch.object(publisher,"CONTROL",control):
            publisher.progress("tests")
            self.assertEqual(json.loads((control/"progress.json").read_text())["stage"],"tests")
            (control/"decision").mkdir()
            with self.assertRaises(publisher.Cancelled):
                publisher.progress("compile")
            with self.assertRaises(publisher.Cancelled):
                publisher.progress("push",final=True)
        self.assertEqual(self.git("ls-remote","--refs","origin","refs/heads/gh-pages"),"")

    def test_push_boundary_closes_cancellation(self):
        control = self.site/"control"
        control.mkdir()
        with patch.object(publisher,"CONTROL",control):
            publisher.progress("prepare_push")
            publisher.progress("push",final=True)
            self.assertEqual(json.loads((control/"progress.json").read_text())["stage"],"push")
            with self.assertRaises(FileExistsError):
                (control/"decision").mkdir()

    def test_cancelled_publication_never_pushes(self):
        # The publication function checks the decision before starting remote work.
        control = self.site/"control"
        control.mkdir()
        (control/"decision").mkdir()
        with patch.object(publisher,"CONTROL",control):
            with self.assertRaises(publisher.Cancelled):
                self.invoke()
        self.assertEqual(self.git("ls-remote","--refs","origin","refs/heads/gh-pages"),"")

    def test_remote_main_changed_blocks_publication(self):
        (self.repo/"README.md").write_text("new main")
        self.git("commit","-am","main advanced")
        self.git("push","origin","main")
        with self.assertRaises(ValueError):
            self.invoke()

if __name__=="__main__":
    unittest.main()
