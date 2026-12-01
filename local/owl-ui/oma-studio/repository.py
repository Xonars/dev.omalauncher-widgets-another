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
import re
from datetime import datetime
from collections import deque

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

def classify(subject):
    s = subject.lower()
    for category, words in (
        ('Релизы', ('release ', 'versioncode')),
        ('OWL и виджеты', ('owl', 'widget', 'canvas')),
        ('Терминал и Linux', ('terminal', 'linux', 'fastfetch', 'x11', 'wayland')),
        ('Интерфейс', ('keyboard', 'window', 'screen', 'panel', 'ui ')),
    ):
        if any(word in s for word in words):
            return category
    return 'Прочее'

def history_rows():
    path = Path.home() / '.cache/oma-studio/history.jsonl'
    try:
        with path.open() as stream:
            lines = deque(stream, maxlen=40)
    except OSError:
        lines = []
    rows = []
    for line in reversed(lines):
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                continue
            row['date'] = datetime.fromtimestamp(row['at']).strftime('%d.%m %H:%M')
            row['duration_text'] = str(row['duration']) + ' с' if isinstance(row.get('duration'), int) else '—'
            rows.append(row)
        except (ValueError, KeyError, TypeError, OSError, OverflowError):
            continue
    return {'rows': rows, 'count': len(rows), 'build_count': sum(x.get('action') in ('ci', 'local', 'import') for x in rows), 'error_count': sum(x.get('error') is True for x in rows)}

def ci_preview(ref):
    # Display only; worker independently repeats authoritative checks.
    result = {'ref': ref, 'status': 'unknown', 'label': 'CI не проверен'}
    try:
        allowed = git('for-each-ref', '--format=%(refname:short)', 'refs/heads', 'refs/remotes/origin').splitlines()
        if ref not in allowed or ref == 'origin/HEAD':
            return result
        sha = git('rev-parse', '--verify', ref + '^{commit}')
        if not re.fullmatch(r'[0-9a-f]{40}', sha):
            return result
        result['sha'] = sha
        api = 'repos/Xonars/dev.omalauncher-another'
        def gh(path):
            p = subprocess.run(['gh', 'api', api + path], capture_output=True, text=True, timeout=8)
            if p.returncode:
                raise RuntimeError('GitHub недоступен')
            return json.loads(p.stdout)
        runs = gh('/actions/workflows/ci.yml/runs?head_sha=' + sha + '&per_page=50')['workflow_runs']
        matching = [x for x in runs if x.get('head_sha') == sha and x.get('event') in ('push', 'pull_request')
                    and x.get('path') == '.github/workflows/ci.yml'
                    and x.get('head_repository', {}).get('full_name') == 'Xonars/dev.omalauncher-another'
                    and x.get('repository', {}).get('full_name') == 'Xonars/dev.omalauncher-another']
        if not matching:
            return dict(result, status='missing', label='Нет CI для коммита')
        run = matching[0]
        result['run'] = str(run['id'])
        if run.get('status') != 'completed':
            return dict(result, status='running', label='CI выполняется / в очереди')
        if run.get('conclusion') != 'success':
            return dict(result, status='failed', label='CI завершён без успеха')
        assets = gh('/actions/runs/' + result['run'] + '/artifacts?per_page=100')['artifacts']
        choices = [a for a in assets if a.get('name') == 'oma-another-ci-apk' and not a.get('expired')]
        if len(choices) != 1:
            return dict(result, status='no_artifact', label='CI успешен, APK недоступен')
        asset = choices[0]
        if not re.fullmatch(r'sha256:[0-9a-f]{64}', asset.get('digest') or '') or not 0 < asset.get('size_in_bytes', 0) <= 512*1024*1024:
            return dict(result, status='no_artifact', label='Метаданные APK не прошли проверку')
        return dict(result, status='available', label='CI успешен · APK доступен')
    except (RuntimeError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return dict(result, status='unknown', label='Не удалось получить CI: сеть или gh')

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
                  dirty=git('status', '--porcelain'), head_hash=git('rev-parse', '--short', 'HEAD'), hash=git('rev-parse', '--short', ref),
                  upstream=git('rev-parse', '--short', base), fork=git('rev-parse', '--short', 'origin/main'),
                  fork_url='https://github.com/Xonars/dev.omalauncher-another', branches=[])
    result.update(counts(base, 'origin/main'))
    result['selected'] = counts('origin/main', ref)
    result['full_hash'] = git('rev-parse', '--verify', ref + '^{commit}')
    result['published'] = counts('origin/main', 'HEAD')
    result['own'] = commits(f'{base}..{ref}')
    result['incoming'] = commits(f'origin/main..{base}')
    for row in result['incoming']:
        row['category'] = classify(row['subject'])
    result['recent'] = commits(ref)
    result['summary'] = git('diff', '--shortstat', base, ref)
    result['files'] = []
    for row in git('diff', '--numstat', base, ref).splitlines()[:60]:
        added, removed, path = row.split('\t', 2)
        result['files'].append(dict(path=path, added=added, removed=removed))
    result['patches'] = sum(row.startswith('+') for row in git('cherry', base, ref).splitlines())
    merged = set(git('for-each-ref', '--merged=origin/main', '--format=%(refname:short)', 'refs/heads', 'refs/remotes/origin').splitlines())
    visible = [row for row in refs if not row[0].startswith('upstream/')]
    visible.sort(key=lambda row: (row[0] not in ('main', 'origin/main'), row[0] in merged, row[0]))
    for name, sha, date, subject in visible:
        result['branches'].append(dict(name=name, hash=sha, date=date, subject=subject, merged=name in merged))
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
    path = CACHE / ("studio-v12-snapshot-" + key + ".json")
    with (CACHE / ("studio-v12-snapshot-" + key + ".lock")).open("w") as lock:
        old = read_snapshot(path)
        snapshot = old.get("data") or {}
        def response(warning="", refreshing=False):
            sync = sync_state()
            at = sync.get('origin', 0)
            label = 'GitHub: ' + datetime.fromtimestamp(at).strftime('%d.%m %H:%M') if at else 'GitHub ещё не обновлялся'
            if snapshot.get("ref") == ref:
                return dict(snapshot, sync=sync, sync_label=label, stale=bool(warning or refreshing),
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
    parser.add_argument('--ci', action='store_true')
    parser.add_argument('--history', action='store_true')
    args = parser.parse_args()
    try:
        if args.history:
            print(json.dumps(history_rows(), ensure_ascii=False))
        elif args.ci:
            print(json.dumps(ci_preview(args.ref), ensure_ascii=False))
        elif args.fetch:
            fetch()
            print(json.dumps(sync_state(), ensure_ascii=False))
        else:
            print(json.dumps(cached_dashboard(args.ref), ensure_ascii=False))
    except Exception as exc:
        print(json.dumps(dict(error=str(exc), sync=sync_state()), ensure_ascii=False))

if __name__ == '__main__':
    main()
