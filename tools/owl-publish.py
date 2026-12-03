#!/usr/bin/env python3
"""Build a reviewed OWL store locally; publish only through an explicit command."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MAIN = "refs/remotes/origin/main"
PAGES = "refs/heads/gh-pages"
SITE_ITEMS = ("index.json", "faces.json", "apps.json", "widgets", "faces", "apps",
              "w", "resources", "store-collection.json")
COMMIT = re.compile(r"[0-9a-f]{40}")
CONTROL = None


class Cancelled(RuntimeError):
    pass


def progress(stage, final=False):
    """Cancellation and irreversible completion compete for a single atomic directory."""
    if CONTROL is None:
        return
    gate = CONTROL/"decision"
    if final:
        try:
            gate.mkdir()
        except FileExistsError as exc:
            raise Cancelled("Cancelled before irreversible step") from exc
    elif gate.exists():
        raise Cancelled("Cancelled at stage boundary")
    with tempfile.NamedTemporaryFile(mode="w", dir=CONTROL, delete=False) as handle:
        temp = Path(handle.name)
        try:
            json.dump(dict(stage=stage), handle)
            handle.flush()
            os.replace(temp, CONTROL/"progress.json")
        finally:
            temp.unlink(missing_ok=True)



def run(args, cwd=ROOT, capture=False, env=None):
    return subprocess.run([str(x) for x in args], cwd=cwd, env=env, check=True,
                          text=True, stdout=subprocess.PIPE if capture else None).stdout


def git(*args, cwd=ROOT, env=None):
    return run(["git", *args], cwd=cwd, capture=True, env=env).strip()


def resolve(ref):
    sha = git("rev-parse", "--verify", ref+"^{commit}")
    if not COMMIT.fullmatch(sha):
        raise ValueError("Invalid source commit")
    return sha


def remote_ref(ref):
    text = git("ls-remote", "--refs", "origin", ref)
    if not text:
        return None
    parts = text.split()
    if len(parts) != 2 or parts[1] != ref or not COMMIT.fullmatch(parts[0]):
        raise ValueError("Unexpected remote ref response")
    return parts[0]


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def regular_tree(root):
    for path in root.rglob("*"):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError(f"Unexpected special file: {path}")
        if path.is_file():
            yield path


def verify_previews(work):
    counts = {}
    for filename, kind in (("index.json", "widgets"), ("apps.json", "apps"), ("faces.json", "faces")):
        rows = json.loads((work/filename).read_text())[kind]
        counts[kind] = len(rows)
        for row in rows:
            def check_file(value, limit):
                if not isinstance(value, str):
                    raise ValueError("Invalid preview path")
                path = work/value
                if Path(value).is_absolute() or ".." in Path(value).parts or not path.is_file() or path.is_symlink():
                    raise ValueError(f"Missing preview: {row['id']}")
                if path.stat().st_size > limit:
                    raise ValueError(f"Preview too large: {value}")
            check_file(row.get("preview"), 300*1024)
            for image in row.get("themes", {}).values():
                check_file(image, 100*1024)
    return counts


def build_site(commit, output):
    progress("checkout")
    if output.exists() or output.is_symlink():
        raise ValueError("Output already exists; choose a fresh directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".owl-build-", dir=output.parent) as tmp:
        temp = Path(tmp)
        work, site = temp/"source", temp/"site"
        run(["git", "worktree", "add", "--detach", work, commit])
        try:
            py = sys.executable
            progress("resources")
            run([py, "tools/repack-ghost-letters.py"], cwd=work)
            progress("tests")
            run([py, "-m", "unittest", "discover", "-s", "tests/store", "-v"], cwd=work)
            run([py, "tools/test-oma-key-receipt.py"], cwd=work)
            run([py, "tools/verify-local-store.py"], cwd=work)
            progress("compile")
            for flags in ([], ["--faces"], ["--apps"]):
                progress("compile")
                run(["java", "-jar", "tools/owl.jar", "index", ".", *flags], cwd=work)
            progress("verify")
            run([py, "tools/verify-local-store.py", "--catalogs"], cwd=work)
            counts = verify_previews(work)
            (work/"faces").mkdir(exist_ok=True)
            progress("export")
            site.mkdir()
            for item in SITE_ITEMS:
                source = work/item
                if source.is_symlink():
                    raise ValueError("Unexpected symlink in publication")
                if source.is_dir():
                    list(regular_tree(source))
                    shutil.copytree(source, site/item)
                else:
                    shutil.copyfile(source, site/item)
            (site/".nojekyll").touch()
            manifest = dict(schema=1, sourceCommit=commit, counts=counts,
                            files={str(p.relative_to(site)):sha256(p)
                                   for p in sorted(regular_tree(site))})
            (site/"oma-publication.json").write_text(json.dumps(manifest, indent=2)+"\n")
            if output.exists() or output.is_symlink():
                raise ValueError("Output appeared while building")
            progress("export")
            site.rename(output)
            return manifest
        finally:
            run(["git", "worktree", "remove", "--force", work])


def publish(commit, site, manifest):
    progress("prepare_push")
    # Rebuild is performed by this invocation, and only the generated site enters the index.
    if remote_ref("refs/heads/main") != commit:
        raise ValueError("Remote main changed; fetch and rebuild")
    parent = remote_ref(PAGES)
    if parent:
        run(["git", "fetch", "--no-tags", "origin", PAGES])
        if resolve("FETCH_HEAD") != parent:
            raise ValueError("Publication branch changed; retry")
    gitdir = git("rev-parse", "--absolute-git-dir")
    with tempfile.TemporaryDirectory(prefix="oma-owl-index-") as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp)/"index"))
        def staged(*args):
            return git("--git-dir="+gitdir, "--work-tree="+str(site), *args, cwd=site, env=env)
        staged("read-tree", "--empty")
        staged("add", "-f", "--", ".")
        tree = staged("write-tree")
        # Confirm actual staged file list. No repository sources, credentials or .git are added.
        entries = staged("ls-files", "--stage", "-z").split("\0")
        expected = dict(manifest["files"])
        expected["oma-publication.json"] = sha256(site/"oma-publication.json")
        seen = set()
        for entry in filter(None, entries):
            info, path = entry.split("\t", 1)
            mode, blob, stage = info.split()
            if mode not in ("100644", "100755") or stage != "0" or path not in expected or path in seen:
                raise ValueError("Unexpected publication index entry")
            with subprocess.Popen(["git", "--git-dir="+gitdir, "cat-file", "blob", blob], stdout=subprocess.PIPE) as process:
                digest = hashlib.file_digest(process.stdout, "sha256").hexdigest()
                if process.wait() != 0 or digest != expected[path]:
                    raise ValueError("Staged content differs from verified site: "+path)
            seen.add(path)
        if seen != set(expected):
            raise ValueError("Unexpected publication files")
        args = ["commit-tree", tree, "-m", "OWL store from "+commit]
        if parent:
            args.extend(["-p", parent])
        revision = staged(*args)
        if remote_ref("refs/heads/main") != commit or remote_ref(PAGES) != parent:
            raise ValueError("Remote refs changed; retry")
        progress("push", final=True)
        run(["git", "push", "origin", revision+":"+PAGES])
        print("Published static site branch:", revision)


def main():
    global CONTROL
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("build","publish"))
    parser.add_argument("--ref", default=MAIN, help="Local Git ref (build only)")
    parser.add_argument("--output", required=True, type=Path, help="New directory for static site")
    parser.add_argument("--confirm", action="store_true", help="Explicit consent to push gh-pages")
    parser.add_argument("--expected-commit", help="Require the exact approved source commit")
    parser.add_argument("--control-dir", type=Path, help="Existing private Studio operation directory")
    args = parser.parse_args()
    CONTROL = args.control_dir
    if CONTROL is not None:
        if not CONTROL.is_absolute() or CONTROL.resolve() != CONTROL or not CONTROL.is_dir():
            parser.error("Invalid Studio control directory")
    progress("preflight")
    output = args.output.expanduser().absolute()
    if ROOT == output or ROOT in output.parents or output.resolve() != output:
        parser.error("Output must be outside the source checkout, without symlink components")
    if args.action == "publish":
        if not args.confirm or args.ref != MAIN:
            parser.error("Publish requires --confirm and the default fetched origin/main")
    elif args.confirm:
        parser.error("--confirm applies only to publish")
    if git("rev-parse", "--is-shallow-repository") != "false":
        raise ValueError("Full Git history required; run git fetch --unshallow origin")
    commit = resolve(args.ref)
    if args.expected_commit is not None and (not COMMIT.fullmatch(args.expected_commit) or args.expected_commit != commit):
        raise ValueError("Selected source commit changed; refresh and confirm again")
    if args.action == "publish" and remote_ref("refs/heads/main") != commit:
        raise ValueError("Fetch current origin/main before publishing")
    manifest = build_site(commit, output)
    print(json.dumps({"sourceCommit":commit, "counts":manifest["counts"], "site":str(output)}, indent=2))
    if args.action == "publish":
        publish(commit, output, manifest)
    else:
        progress("finish", final=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Cancelled as exc:
        print("OMA OWL Publish:", exc, file=sys.stderr)
        sys.exit(130)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print("OMA OWL Publish:", exc, file=sys.stderr)
        sys.exit(1)
