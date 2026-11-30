import base64
import json
import re
import subprocess
import sys

REPO = "Xonars/dev.omalauncher-another"
API = "repos/" + REPO

def gh(*args):
    p = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=12)
    if p.returncode:
        raise RuntimeError("GitHub недоступен. Проверьте gh auth status и сеть.")
    return json.loads(p.stdout)

def api(path):
    return gh("api", API + path)

def source_version(text):
    codes = re.findall(r"^\s*versionCode\s*=\s*(\d+)\s*$", text, re.M)
    names = re.findall(r'^\s*versionName\s*=\s*"([0-9]+\.[0-9]+\.[0-9]+)"\s*$', text, re.M)
    if len(codes) != 1 or len(names) != 1 or int(codes[0]) < 1:
        raise RuntimeError("Не удалось определить версию Gradle.")
    return names[0], int(codes[0])

def published_build(rows):
    builds = []
    for row in rows:
        if row["isDraft"] or row["isPrerelease"]:
            continue
        m = re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+-build([0-9]+)", row["tagName"])
        if not m:
            tag = row["tagName"]
            if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
                raise RuntimeError("Неизвестный формат стабильного релиза.")
            sha = api("/commits/" + tag)["sha"]
            if not re.fullmatch(r"[0-9a-f]{40}", sha):
                raise RuntimeError("Некорректный коммит релиза.")
            raw = api("/contents/app/build.gradle.kts?ref=" + sha)
            _, code = source_version(base64.b64decode(raw["content"]).decode())
            builds.append(code)
        else:
            builds.append(int(m[1]))
    return max(builds, default=0)

def inspect():
    sha = api("/branches/main")["commit"]["sha"]
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise RuntimeError("Некорректный HEAD main.")
    raw = api("/contents/app/build.gradle.kts?ref=" + sha)
    version, code = source_version(base64.b64decode(raw["content"]).decode())
    rows = gh("release", "list", "-R", REPO, "--limit", "100", "--json", "tagName,isDraft,isPrerelease")
    if len(rows) >= 100:
        raise RuntimeError("История релизов требует ручной проверки.")
    latest = published_build(rows)
    result = dict(sha=sha, version=version, code=code, latest=latest, tag=f"v{version}")
    if code <= latest:
        return dict(result, phase="current", message="Этот Build уже выпущен или устарел.")
    # A version is released only once. Historical build-suffixed tags remain readable.
    aliases = [row for row in rows if row["tagName"] == result["tag"] or
               re.fullmatch(re.escape(result["tag"]) + r"-build[0-9]+", row["tagName"])]
    if any(row["tagName"] != result["tag"] or not row["isDraft"] or row["isPrerelease"]
           for row in aliases):
        return dict(result, phase="blocked", message="Для этой версии уже есть релиз или старый черновик. Проверьте GitHub; новый выпуск требует новой версии.")
    runs = api("/actions/workflows/ci.yml/runs?branch=main&event=push&per_page=20")["workflow_runs"]
    matching = [x for x in runs if x.get("head_sha") == sha and x.get("head_branch") == "main"
                and x.get("event") == "push" and x.get("path") == ".github/workflows/ci.yml"
                and x.get("head_repository", {}).get("full_name") == REPO
                and x.get("repository", {}).get("full_name") == REPO]
    if not matching or matching[0]["status"] != "completed" or matching[0]["conclusion"] != "success":
        return dict(result, phase="waiting", message="Для текущего main ещё нет успешного CI.")
    run = matching[0]["id"]
    assets = api(f"/actions/runs/{run}/artifacts?per_page=100")["artifacts"]
    choices = [a for a in assets if a["name"] == "oma-another-ci-apk" and not a["expired"]]
    if len(choices) != 1:
        return dict(result, phase="waiting", run=str(run), message="Нет единственного доступного артефакта APK.")
    a = choices[0]
    digest = a.get("digest") or ""
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest) or not 0 < a["size_in_bytes"] <= 512*1024*1024:
        raise RuntimeError("Некорректные метаданные CI-артефакта.")
    return dict(result, phase="available", run=str(run), artifact=str(a["id"]),
                digest=digest[7:], size=a["size_in_bytes"],
                message="CI пройден. APK готов к ручному выпуску.")

