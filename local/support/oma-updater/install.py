#!/usr/bin/env python3
"""Install the verified local artifact through Android's approval-gated bridge."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from apk_verify import CERTIFICATE, validate_badging, validate_certificate, validate_libraries

CACHE = Path.home() / ".cache/oma-updater"
STATE = CACHE / "installation.json"
TOOLS = Path.home() / "android-sdk/build-tools/37.0.0"
os.umask(0o077)

def read():
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}

def save(phase, message):
    with tempfile.NamedTemporaryFile(dir=CACHE, mode="w", delete=False) as f:
        json.dump(dict(phase=phase, message=message, updated=time.time()), f, ensure_ascii=False)
    os.replace(f.name, STATE)

def install():
    job = json.loads((CACHE / "status.json").read_text())
    path = Path(job["apk"]).resolve()
    if path.parent != (Path.home() / "APK").resolve() or path.suffix != ".apk":
        raise ValueError("Неверный путь локального APK")
    meta = json.loads(path.with_suffix(".apk.json").read_text())
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != meta["sha256"]:
            raise ValueError("SHA-256 локального APK не совпадает")
    badging = subprocess.check_output([str(TOOLS/"aapt2"),"dump","badging",str(path)], text=True, timeout=40)
    match = re.search(r"^package: name='([^']+)' versionCode='([0-9]+)'",badging,re.M)
    if not match:
        raise ValueError("Некорректный APK")
    code = int(match[2])
    validate_badging(badging, int(meta.get("version_code", code)))
    certs = subprocess.check_output([str(TOOLS/"apksigner"),"verify","--print-certs",str(path)], text=True, timeout=60)
    validate_certificate(certs,CERTIFICATE)
    validate_libraries(path)
    installed = json.loads(subprocess.check_output(["omalauncher","version"],text=True,timeout=10))
    if code < int(installed["versionCode"]):
        raise ValueError("Понижение версии запрещено")
    save("waiting","Подтвердите установку в Android")
    subprocess.run(["omalauncher-install",str(path),"OMA Another local build"],check=True,timeout=680)
    save("done","Android подтвердил установку")

def worker():
    with (CACHE/"installation.lock").open("w") as lock, (CACHE/"maintenance.lock").open("w") as common:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return
        try:
            fcntl.flock(common,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            save("error","Другая операция обслуживания выполняется")
            return
        try:
            save("waiting","Проверяем локальный APK")
            install()
        except (OSError,ValueError,KeyError,RuntimeError,subprocess.SubprocessError) as exc:
            save("error",str(exc) if type(exc) is ValueError else "Установка не завершена. Проверьте версию OMA и APK.")

def main():
    CACHE.mkdir(parents=True,exist_ok=True)
    if len(sys.argv)>1 and sys.argv[1]=="status":
        with (CACHE/"installation.lock").open("w") as lock:
            try:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                if read().get("phase")=="waiting":
                    save("error","Операция прервана. Проверьте установленную версию.")
            except BlockingIOError:
                pass
        print(json.dumps(read(),ensure_ascii=False))
    elif len(sys.argv)>1 and sys.argv[1]=="worker":
        worker()
    else:
        subprocess.Popen([sys.executable,__file__,"worker"],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        print("ok")

if __name__=="__main__":
    main()
