#!/usr/bin/env python3
# Read-only repository dashboard. Fetch updates refs, never checks out or merges.
import argparse
import hashlib
import tempfile
import fcntl
import json
import os
from pathlib import Path
import subprocess
import time

REPO = Path.home() / "dev.omalauncher-another"
CACHE = Path.home() / ".cache/oma-updater"
CACHE.mkdir(parents=True, exist_ok=True)
SYNC = CACHE / 'repository-sync.json'
DEADLINE = None
os.umask(0o077)

def git(*args):
    timeout = 20 if DEADLINE is None else min(20, DEADLINE - time.monotonic())
    if timeout <= 0:
        raise RuntimeError("Лимит времени чтения Git")
    p = subprocess.run(['git', '--no-pager', *args], cwd=REPO, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    if p.returncode:
        raise RuntimeError(p.stderr.strip()[-1200:] or 'Ошибка Git')
    return p.stdout.strip()

def sync_state():
    try:
        return json.loads(SYNC.read_text())
    except (OSError, ValueError):
        return {}

def fetch():
    with (CACHE / 'repository-fetch.lock').open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        state = sync_state()
        errors = []
        for remote in ('origin', 'upstream'):
            try:
                p = subprocess.run(['git', 'fetch', '--no-tags', remote], cwd=REPO,
                                   text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   timeout=120, env={**os.environ, 'GIT_TERMINAL_PROMPT': '0'})
                if p.returncode:
                    raise RuntimeError(p.stderr.strip()[-900:])
                state[remote] = int(time.time())
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
                errors.append(f'{remote}: {exc}')
        state.update(error='\n'.join(errors), attempted=int(time.time()))
        tmp = SYNC.with_suffix('.tmp')
        tmp.write_text(json.dumps(state))
        tmp.replace(SYNC)

def commits(revision):
    rows = git('log', '-n', '30', '--format=%h%x09%cs%x09%s', revision)
    return [dict(zip(('hash', 'date', 'subject'), row.split('\t', 2))) for row in rows.splitlines()]

def counts(base, ref):
    behind, ahead = map(int, git('rev-list', '--left-right', '--count', f'{base}...{ref}').split())
    return dict(ahead=ahead, behind=behind)

def dashboard(ref):
    branches = git('for-each-ref', '--format=%(refname:short)%09%(objectname:short)%09%(committerdate:short)%09%(symref)%09%(subject)', 'refs/heads', 'refs/remotes/origin', 'refs/remotes/upstream').splitlines()
    refs = []
    for row in branches:
        name, sha, date, symref, subject = row.split('\t', 4)
        if not symref:
            refs.append((name, sha, date, subject))
    allowed = {row[0] for row in refs}
    if ref not in allowed:
        raise RuntimeError('Ветка не найдена. Выберите существующую ветку.')
    base = 'upstream/main'
    result = dict(ref=ref, sync=sync_state(), head=git('branch', '--show-current'),
                  dirty=git('status', '--porcelain'), hash=git('rev-parse', '--short', ref),
                  upstream=git('rev-parse', '--short', base), fork=git('rev-parse', '--short', 'origin/main'),
                  fork_url='https://github.com/Xonars/dev.omalauncher-another', branches=[])
    result.update(counts(base, ref))
    result['published'] = counts('origin/main', 'HEAD')
    result['own'] = commits(f'{base}..{ref}')
    result['incoming'] = commits(f'{ref}..{base}')
    result['recent'] = commits(ref)
    result['summary'] = git('diff', '--shortstat', base, ref)
    result['files'] = []
    for row in git('diff', '--numstat', base, ref).splitlines()[:60]:
        added, removed, path = row.split('\t', 2)
        result['files'].append(dict(path=path, added=added, removed=removed))
    result['patches'] = sum(row.startswith('+') for row in git('cherry', base, ref).splitlines())
    # Core snapshot first. Branch divergence is optional and bounded; deduplicate identical commits.
    by_sha = {}
    for name, sha, date, subject in refs[:60]:
        row = dict(name=name, hash=sha, date=date, subject=subject)
        try:
            if sha not in by_sha:
                by_sha[sha] = counts(base, name)
            row.update(by_sha[sha])
        except (RuntimeError, subprocess.TimeoutExpired):
            row.update(ahead=None, behind=None)
        result['branches'].append(row)
    result['error'] = ''
    return result

def read_snapshot(path):
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}

def write_snapshot(path, data):
    with tempfile.NamedTemporaryFile(dir=CACHE, mode="w", delete=False) as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(f.name, path)

def cached_dashboard(ref):
    global DEADLINE
    key = hashlib.sha256(ref.encode()).hexdigest()
    path = CACHE / ("repo-snapshot-" + key + ".json")
    with (CACHE / ("repo-snapshot-" + key + ".lock")).open("w") as lock:
        old = read_snapshot(path)
        snapshot = old.get("data") or {}
        def response(warning="", refreshing=False):
            if snapshot.get("ref") == ref:
                return dict(snapshot, sync=sync_state(), stale=bool(warning or refreshing),
                            refresh_error=warning, refreshing=refreshing,
                            snapshot_at=old.get("success", 0))
            return dict(ref=ref, error=warning or "Читаем репозиторий…", sync=sync_state(), refreshing=refreshing)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return response(refreshing=True)
        old = read_snapshot(path)
        snapshot = old.get("data") or {}
        now = int(time.time())
        sync = sync_state()
        fetched = max(sync.get("origin", 0), sync.get("upstream", 0), sync.get("attempted", 0))
        attempted = old.get("attempted", 0)
        if now - attempted < (60 if old.get("warning") else 300) and fetched <= attempted:
            return response(old.get("warning", ""))
        DEADLINE = time.monotonic() + 30
        try:
            data = dashboard(ref)
            old = dict(data=data, success=int(time.time()), attempted=now, warning="")
        except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
            old.update(attempted=now, warning=str(exc)[:500] or "Ошибка чтения Git")
        finally:
            DEADLINE = None
        try:
            write_snapshot(path, old)
        except OSError:
            pass
        snapshot = old.get("data") or {}
        return response(old.get("warning", ""))

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--ref', default='origin/main')
    parser.add_argument('--fetch', action='store_true')
    args = parser.parse_args()
    try:
        if args.fetch:
            fetch()
            print(json.dumps(sync_state(), ensure_ascii=False))
        else:
            print(json.dumps(cached_dashboard(args.ref), ensure_ascii=False))
    except Exception as exc:
        print(json.dumps(dict(error=str(exc), sync=sync_state()), ensure_ascii=False))

if __name__ == '__main__':
    main()
