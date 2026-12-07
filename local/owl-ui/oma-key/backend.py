# OMA Key: local, interactive per-package APK signing. No network or password storage.
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid

HOME = Path.home()
ROOT = HOME / ".local/share/oma-key"
KEYS = ROOT / "keys"
OUTPUT = HOME / "APK/OMA-Key"
INBOX = HOME / "APK/OMA-Studio"
BUILD = HOME / "APK/OMA-Build"
STATE = ROOT / "status.json"
LOCK = ROOT / "operation.lock"
DEVKIT = ROOT / "devkit.py"
JOBS = ROOT / "studio-jobs"
STUDIO_PACKAGES = {"dev.oma.browser","dev.oma.phone","dev.oma.messages","dev.oma.assistant","dev.oma.themes","dev.oma.automation","dev.oma.notes","dev.oma.studio","dev.oma.store","dev.oma.files","dev.oma.terminal","dev.oma.input"}
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
MAX_APK = 512 * 1024 * 1024
PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+")
RESERVED = {"dev.omalauncher", "dev.omalauncher.another"}
DIGEST = re.compile(r"[0-9a-f]{64}")
os.umask(0o077)

def private_dir(path):
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    if path.is_symlink() or not path.is_dir() or path.stat().st_uid != os.getuid():
        raise ValueError("Недопустимый каталог ключей.")
    path.chmod(0o700)
    return path

def prepare():
    private_dir(ROOT)
    private_dir(KEYS)

def read_json(path, default):
    try:
        if path.is_symlink() or path.stat().st_size > 65536:
            return default
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else default
    except (OSError, ValueError):
        return default

def atomic_json(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as handle:
        name = Path(handle.name)
        try:
            json.dump(value, handle, ensure_ascii=False)
        except Exception:
            name.unlink(missing_ok=True)
            raise
    try:
        os.replace(name, path)
    finally:
        name.unlink(missing_ok=True)

def save(**fields):
    atomic_json(STATE, fields)

def file_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def source_apk(raw):
    path = Path(raw).expanduser().resolve(strict=True)
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or path.suffix.lower() != ".apk" or not 0 < info.st_size <= MAX_APK:
        raise ValueError("Выберите обычный APK размером до 512 МиБ.")
    return path

def tools():
    roots = [os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT"), str(HOME/"android-sdk")]
    for root in dict.fromkeys(x for x in roots if x):
        dirs = (Path(root)/"build-tools").glob("*")
        valid = [p for p in dirs if re.fullmatch(r"\d+(?:\.\d+)+",p.name)]
        for p in sorted(valid,key=lambda d: tuple(map(int,d.name.split("."))),reverse=True):
            if (p/"apksigner").is_file() and (p/"aapt2").is_file():
                return p
    raise ValueError("Android SDK Build Tools не найдены. Установите SDK через APK Maker/OMA Studio.")

def capture(args):
    result = subprocess.run(list(map(str,args)), stdin=subprocess.DEVNULL, capture_output=True,
                            text=True, timeout=120)
    if result.returncode:
        raise ValueError("Не выполнена проверка " + Path(str(args[0])).name + ".")
    return result.stdout

def certificate(text):
    # Exclude source stamps. All reported APK signing schemes must agree on one signer.
    values = set()
    for line in text.splitlines():
        if line.startswith("Source Stamp") or " certificate SHA-256 digest:" not in line:
            continue
        if not re.match(r"^(?:Signer(?: #\d+| \()|V[1-4](?:\.\d+)? Signer)",line):
            raise ValueError("Неизвестный формат сертификата.")
        match = re.search(r" certificate SHA-256 digest: ([0-9a-fA-F]{64})$",line)
        if not match:
            raise ValueError("Некорректный отпечаток сертификата.")
        values.add(match[1].lower())
    if len(values) != 1:
        raise ValueError("Требуется APK с одним проверенным подписантом.")
    return next(iter(values))

def inspect_apk(path, sdk):
    info = capture([sdk/"aapt2","dump","badging",path])
    line = re.search(r"^package: name='([^']+)' versionCode='([0-9]+)' versionName='([^']*)'",info,re.M)
    if not line or not PACKAGE.fullmatch(line[1]) or len(line[1]) > 200:
        raise ValueError("Не удалось определить package ID и версию APK.")
    if re.search(r"^package:.*\bsplit=",info,re.M):
        raise ValueError("Split APK не поддерживается.")
    signer = certificate(capture([sdk/"apksigner","verify","--print-certs",path]))
    return dict(package=line[1],code=int(line[2]),version=line[3][:200],signer=signer)

def identity(package):
    if not PACKAGE.fullmatch(package) or package in RESERVED or len(package)>200:
        raise ValueError("Для лаунчера используйте OMA Studio. Некорректный или зарезервированный package ID.")
    directory = KEYS/package
    if directory.is_symlink():
        raise ValueError("Недопустимый каталог ключа.")
    key = directory/"signing.p12"
    pin = directory/"identity.json"
    if key.is_symlink() or pin.is_symlink():
        raise ValueError("Недопустимая ссылка на ключ.")
    if pin.exists():
        data = read_json(pin,{})
        expected = data.get("certificate","")
        if data.get("package") != package or not DIGEST.fullmatch(expected) or not key.is_file():
            raise ValueError("Ключ или его отпечаток потерян. Восстановите резервную копию; новый ключ не создаётся.")
    else:
        expected = ""
    if key.exists() and not key.is_file():
        raise ValueError("Недопустимый файл ключа.")
    return directory,key,pin,expected

def interactive(args):
    # Inherit the terminal only. Do not pass passwords in argv, env, JSON or logs.
    if not sys.stdin.isatty():
        raise ValueError("Для ввода пароля нужен интерактивный терминал.")
    result = subprocess.run(list(map(str,args)),timeout=600)
    if result.returncode:
        raise ValueError("Операция отменена или пароль неверен.")

def keytool():
    java = os.environ.get("JAVA_HOME")
    candidate = Path(java)/"bin/keytool" if java else None
    if candidate and candidate.is_file():
        return candidate
    found = shutil.which("keytool")
    if found:
        return Path(found)
    for candidate in (Path("/usr/lib/jvm/java-25-openjdk/bin/keytool"),Path("/usr/lib/jvm/java-17-openjdk/bin/keytool")):
        if candidate.is_file():
            return candidate
    raise ValueError("Не найден keytool (JDK).")

def publish_regular(staged, destination):
    # Both files are on the same filesystem. The global operation lock serializes
    # our writers. Avoid PRoot link2symlink entirely; do not overwrite existing keys.
    if os.path.lexists(destination):
        raise ValueError("Файл назначения уже существует; перезапись запрещена.")
    if staged.is_symlink() or not staged.is_file():
        raise ValueError("Временный файл недоступен.")
    with staged.open("rb") as stream:
        os.fsync(stream.fileno())
    os.replace(staged,destination)
    if destination.is_symlink() or not destination.is_file():
        raise ValueError("Не удалось сохранить обычный файл.")

def copy_regular(source, destination, expected_sha):
    # Read actual guest bytes into a newly created regular file. In particular,
    # do not propagate legacy PRoot link2symlink links into Android-visible APKs.
    created = False
    try:
        with source.open("rb") as inp, destination.open("xb") as out:
            created = True
            shutil.copyfileobj(inp,out,1024*1024)
            out.flush()
            os.fsync(out.fileno())
        if destination.is_symlink() or not destination.is_file() or file_digest(destination) != expected_sha:
            raise ValueError("Копия APK не прошла проверку SHA-256.")
    except BaseException:
        if created:
            destination.unlink(missing_ok=True)
        raise

def create_key(directory,key,package):
    private_dir(directory)
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        staged = Path(tmp)/"new.p12"
        print("Создаётся постоянный ключ " + package + ". Запомните пароль и сохраните резервную копию.",flush=True)
        interactive([keytool(),"-genkeypair","-keystore",staged,"-storetype","PKCS12",
                     "-alias","oma","-keyalg","RSA","-keysize","3072","-validity","10000",
                     "-dname","CN="+package+", O=OMA Key"])
        staged.chmod(0o600)
        publish_regular(staged,key)
    if not key.is_file() or key.is_symlink():
        raise ValueError("Ключ не сохранился после очистки временного каталога.")

def verify_same(before,after,expected):
    if any(before[k] != after[k] for k in ("package","code","version")):
        raise ValueError("Package ID или версия изменились при подписи.")
    if expected and after["signer"] != expected:
        raise ValueError("Сертификат не соответствует сохранённому ключу. APK не опубликован.")

def sign(raw,sha):
    if not DIGEST.fullmatch(sha):
        raise ValueError("Сначала проверьте исходный APK.")
    original = source_apk(raw)
    sdk = tools()
    outdir = private_dir(OUTPUT)
    with tempfile.TemporaryDirectory(dir=outdir) as tmp:
        staged = Path(tmp)/"source.apk"
        shutil.copyfile(original,staged)
        if file_digest(staged) != sha:
            raise ValueError("Исходный APK изменился. Повторите проверку.")
        before = inspect_apk(staged,sdk)
        package = before["package"]
        directory,key,pin,expected = identity(package)
        if not key.exists():
            create_key(directory,key,package)
        else:
            print("Используется постоянный ключ " + package + ".",flush=True)
        private_dir(directory)
        key.chmod(0o600)
        signed = Path(tmp)/"signed.apk"
        interactive([sdk/"apksigner","sign","--ks",key,"--ks-type","PKCS12",
                     "--ks-key-alias","oma","--out",signed,staged])
        after = inspect_apk(signed,sdk)
        verify_same(before,after,expected)
        if not expected:
            atomic_json(pin,dict(package=package,certificate=after["signer"]))
        final = outdir/(package+"-"+str(before["code"])+"-"+uuid.uuid4().hex[:8]+".apk")
        sha_out = file_digest(signed)
        copy_regular(signed,final,sha_out)
    # Verify the durable pathname only AFTER TemporaryDirectory has cleaned up.
    if not final.is_file() or final.is_symlink() or file_digest(final) != sha_out:
        raise ValueError("Подписанный APK не сохранился после очистки временных файлов.")
    verify_same(before,inspect_apk(final,sdk),after["signer"])
    return dict(ok=True,busy=False,message="APK подписан и проверен.",source=str(original),source_sha=sha,
                output=str(final),output_size=final.stat().st_size,sha=sha_out,package=package,code=before["code"],version=before["version"],
                signer=after["signer"],key=str(key),operation=uuid.uuid4().hex)

def installer_error(detail):
    detail = " ".join(str(detail).split())[:500]
    upper = detail.upper()
    if "UPDATE_INCOMPATIBLE" in upper or "SIGNATURES DO NOT MATCH" in upper or "SIGNATURE MISMATCH" in upper or "SIGNATURES ARE INCONSISTENT" in upper:
        return "Подпись установленного приложения отличается. Сначала сохраните данные; для перехода на новый ключ может понадобиться однократное удаление старой версии. Android: "+detail
    if "VERSION_DOWNGRADE" in upper:
        return "Установлена более новая версия приложения. Android: "+detail
    if "TIMED OUT" in upper or "OUTCOME IS UNKNOWN" in upper:
        return "Результат установки неизвестен. Проверьте Android и уведомления перед повтором. "+detail
    return "Android: "+(detail or "Установщик завершился с ошибкой без сообщения.")

def install(operation):
    current = read_json(STATE,{})
    if not current.get("ok") or current.get("operation") != operation:
        raise ValueError("Результат подписи изменился.")
    try:
        path = source_apk(current["output"])
    except (OSError,ValueError) as exc:
        raise ValueError("Подписанный APK отсутствует или недоступен. Выберите исходный APK и подпишите существующим ключом.") from exc
    if path.parent != OUTPUT.resolve() or file_digest(path) != current["sha"]:
        raise ValueError("Подписанный APK изменился.")
    data = inspect_apk(path,tools())
    _,_,_,expected = identity(data["package"])
    verify_same(current,data,expected)
    if not expected:
        raise ValueError("Нет закреплённого сертификата.")
    # The bridge waits for the FINAL PackageInstaller result, including user approval.
    helper = shutil.which("omalauncher-install")
    if not helper:
        raise ValueError("Не найден omalauncher-install. Проверьте версию OMA Another и Linux-окружение.")
    # The previously successful device workaround was a fresh byte-for-byte copy.
    # Do that automatically, including for results signed by version 0.1.0.
    with tempfile.TemporaryDirectory(prefix="install-",dir=private_dir(OUTPUT)) as tmp:
        handoff=Path(tmp)/"candidate.apk"
        copy_regular(path,handoff,current["sha"])
        verify_same(current,inspect_apk(handoff,tools()),expected)
        try:
            result = subprocess.run([helper,str(handoff),"OMA Key"],timeout=690,capture_output=True,text=True)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Результат установки неизвестен. Проверьте Android перед повтором.") from exc
        if result.returncode:
            raise ValueError(installer_error(result.stderr.strip() or result.stdout.strip()))
    return "Android подтвердил успешную установку."

def run_install(operation):
    current = read_json(STATE,{})
    if not current.get("ok") or current.get("operation") != operation:
        raise ValueError("Результат подписи изменился.")
    # Keep the verified APK, digest and certificate available on errors.
    atomic_json(STATE,dict(current,install_state="waiting",install_message="Ожидается подтверждение Android. Проверьте уведомления."))
    try:
        message = install(operation)
    except (Exception,KeyboardInterrupt) as exc:
        atomic_json(STATE,dict(current,install_state="failed",install_message=str(exc)))
        raise
    atomic_json(STATE,dict(current,install_state="done",install_message=message))
    return message

def list_apks(raw):
    try:
        root = Path(raw).expanduser().resolve(strict=True)
        if not root.is_dir():
            raise ValueError("Не каталог.")
        rows = []
        for p in root.iterdir():
            try:
                if p.suffix.lower()==".apk" and p.is_file():
                    info=p.stat()
                    if 0 < info.st_size <= MAX_APK:
                        rows.append(dict(path=str(p.resolve()),name=p.name,size=round(info.st_size/1048576,1),time=info.st_mtime))
            except OSError:
                continue
        rows.sort(key=lambda x:x["time"],reverse=True)
        return dict(files=rows[:60],directory=str(root))
    except (OSError,ValueError):
        return dict(files=[],error="Каталог недоступен. Укажите путь к распакованному APK.")

def inspect(raw):
    if not raw:
        return {}
    path = source_apk(raw)
    data = inspect_apk(path,tools())
    _,key,_,expected = identity(data["package"])
    return dict(data,ok=True,request=raw,path=str(path),sha=file_digest(path),key_exists=key.is_file(),expected=expected,
                size=round(path.stat().st_size/1048576,1))

def output_status(data):
    data=dict(data)
    data["backend_version"]="0.2.6"
    data["output_available"]=False
    if not data.get("ok") or not data.get("output"):
        return data
    try:
        raw=Path(data["output"])
        path=source_apk(str(raw))
        if raw.parent.resolve()!=OUTPUT.resolve():
            raise ValueError("Путь вне каталога OMA-Key.")
        if data.get("output_size") is not None and path.stat().st_size!=data["output_size"]:
            raise ValueError("Размер APK изменился.")
        # Legacy PRoot links may be readable in Linux; installation always copies.
        data["output_available"]=True
        data["output_path"]=str(raw)
    except (OSError,ValueError) as exc:
        data["output_problem"]="Сохранённый результат устарел: файл APK отсутствует или недоступен. "+str(exc)
    return data

def status():
    with LOCK.open("a") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return output_status(read_json(STATE,{"busy":True}))
        data=read_json(STATE,{})
        if data.get("busy"):
            data=dict(busy=False,ok=False,message="Подпись прервана. Ключ не удалён.")
            atomic_json(STATE,data)
        elif data.get("install_state") == "waiting":
            data=dict(data,install_state="unknown",install_message="Операция прервана. Результат установки неизвестен; проверьте Android.")
            atomic_json(STATE,data)
        return output_status(data)

def keys_status():
    rows=[]
    for path in KEYS.iterdir():
        if path.is_symlink() or not path.is_dir() or not PACKAGE.fullmatch(path.name):
            continue
        try:
            _,key,_,expected=identity(path.name)
            rows.append(dict(package=path.name,certificate=expected,exists=key.is_file()))
        except ValueError:
            rows.append(dict(package=path.name,certificate="",exists=False))
    return dict(keys=sorted(rows,key=lambda x:x["package"]))

def sign_recorded(raw,sha):
    # Caller holds the operation lock through signing and optional installation.
    save(busy=True,ok=False,source=raw,source_sha=sha,message="Подпись в терминале…")
    try:
        data=sign(raw,sha)
        atomic_json(STATE,data)
        return data
    except (Exception,KeyboardInterrupt) as exc:
        save(ok=False,busy=False,source=raw,source_sha=sha,message="Подпись не завершена: "+str(exc))
        raise

def import_android():
    # The Android picker owns the SAF permission. Never treat /sdcard as a shared view.
    bridge = shutil.which("omalauncher")
    if not bridge:
        raise ValueError("Не найден omalauncher. Откройте Linux в OMA Another.")
    inbox = private_dir(INBOX)
    with tempfile.TemporaryDirectory(prefix="pick-",dir=inbox) as tmp:
        stage = Path(tmp).resolve()
        result = subprocess.run([bridge,"pick",str(stage)],stdin=subprocess.DEVNULL,
                                capture_output=True,text=True,timeout=140)
        if result.returncode:
            raise ValueError("Импорт отменён или не выполнен. Выберите APK в Android.")
        try:
            rows=json.loads(result.stdout)
        except ValueError as exc:
            raise ValueError("Непонятный ответ файлового моста.") from exc
        if not isinstance(rows,list) or not 1<=len(rows)<=16 or not all(isinstance(x,str) for x in rows):
            raise ValueError("Выберите от одного до 16 APK.")
        sources=[]
        for item in rows:
            raw=Path(item)
            if raw.is_symlink() or raw.parent.resolve()!=stage:
                raise ValueError("Недопустимый путь из файлового моста.")
            source=source_apk(str(raw))
            if source.parent!=stage or source in sources:
                raise ValueError("Недопустимый или повторный APK.")
            sources.append(source)
        # Import is not provenance verification, signing or installation.
        written=[]
        for source in sources:
            target=inbox/(source.stem[:100]+"-"+uuid.uuid4().hex[:8]+".apk")
            copy_regular(source,target,file_digest(source))
            written.append(str(target))
        return written

def enable_devkit(source):
    raw=source.encode("utf-8")
    if len(raw)>100000:
        raise ValueError("Недопустимый размер DevKit.")
    compile(source,"devkit.py","exec")
    if DEVKIT.is_symlink():
        raise ValueError("Недопустимая ссылка DevKit.")
    with tempfile.NamedTemporaryFile(dir=ROOT,delete=False) as handle:
        temp=Path(handle.name)
        try:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
            os.replace(temp,DEVKIT)
        finally:
            temp.unlink(missing_ok=True)
    DEVKIT.chmod(0o600)
    print("OMA DevKit включён. Ключи не изменены.",flush=True)

def studio_job(job,name,sha):
    if not UUID.fullmatch(job) or not DIGEST.fullmatch(sha):
        raise ValueError("Недопустимое задание Studio.")
    match=re.fullmatch(r"(dev\.oma\.[a-z]+)-([1-9][0-9]{0,18})-([a-f0-9]{8})-([0-9a-f-]{36})\.apk",name)
    if not match or match[1] not in STUDIO_PACKAGES or not UUID.fullmatch(match[4]):
        raise ValueError("Недопустимое имя кандидата.")
    return match

def studio_deploy(job,name,sha):
    match=studio_job(job,name,sha)
    directory=private_dir(JOBS)
    target=directory/(job+".json")
    if os.path.lexists(target):
        raise ValueError("Задание уже запускалось.")
    receipt = {}
    def report(state):
        atomic_json(target,dict(job=job,sha256=sha,package=match[1],code=int(match[2]),state=state, **receipt))
    report("signing")
    try:
        raw=INBOX/name
        if raw.is_symlink() or INBOX.is_symlink():
            raise ValueError("Недопустимая ссылка кандидата.")
        source=source_apk(str(raw))
        if source.parent!=INBOX.resolve() or file_digest(source)!=sha:
            raise ValueError("APK изменился.")
        data=inspect_apk(source,tools())
        if data["package"]!=match[1] or data["code"]!=int(match[2]):
            raise ValueError("Пакет или сборка изменились.")
        _,key,_,expected=identity(data["package"])
        if not key.is_file() or not expected:
            raise ValueError("Сначала подпишите приложение в OMA Key постоянным ключом.")
        signed=sign_recorded(str(source),sha)
        # sign() has checked the durable output bytes and the pinned certificate.
        receipt.update(signedSha256=signed["sha"],certificateSha256=signed["signer"],
                       signedFilename=Path(signed["output"]).name)
        print(signed["message"],flush=True)
        report("installing")
        try:
            print(run_install(signed["operation"]),flush=True)
        except (Exception,KeyboardInterrupt):
            report("unknown" if "неизвестен" in str(read_json(STATE,{}).get("install_message","")).lower() else "install_failed")
            raise
        report("installed")
    except (Exception,KeyboardInterrupt):
        if read_json(target,{}).get("state")=="signing":
            report("sign_failed")
        raise

def locked_studio_deploy(job,name,sha):
    match=studio_job(job,name,sha)
    with LOCK.open("a") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            target=private_dir(JOBS)/(job+".json")
            if not os.path.lexists(target):
                atomic_json(target,dict(job=job,sha256=sha,package=match[1],code=int(match[2]),state="busy"))
            raise ValueError("OMA Key занят другой операцией.")
        studio_deploy(job,name,sha)

def studio_sign_request(job,name,sha,commit,build_job):
    if (not UUID.fullmatch(job) or not DIGEST.fullmatch(sha) or
            not re.fullmatch(r"[a-f0-9]{40}",commit) or
            not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}",build_job)):
        raise ValueError("Недопустимое задание подписи Studio.")
    match=re.fullmatch(r"(dev\.oma\.[a-z]+)-([1-9][0-9]{0,18})-([a-f0-9]{8})-([0-9]{8}T[0-9]{6}Z-[a-f0-9]{8})\.apk",name)
    if (not match or match[1] not in STUDIO_PACKAGES or
            match[3]!=commit[:8] or match[4]!=build_job or int(match[2])>2100000000):
        raise ValueError("Недопустимый кандидат подписи Studio.")
    return dict(job=job,sha256=sha,package=match[1],code=int(match[2]),
                mode="sign-only",buildJob=build_job,commit=commit,sourceFilename=name)

def studio_sign(job,name,sha,commit,build_job):
    request=studio_sign_request(job,name,sha,commit,build_job)
    target=private_dir(JOBS)/(job+".json")
    if os.path.lexists(target):
        raise ValueError("Задание уже запускалось.")
    def report(state,**fields):
        atomic_json(target,dict(request,state=state,**fields))
    report("signing")
    try:
        raw=BUILD/name
        if raw.is_symlink() or BUILD.is_symlink():
            raise ValueError("Недопустимая ссылка кандидата.")
        source=source_apk(str(raw))
        if source.parent!=BUILD.resolve() or file_digest(source)!=sha:
            raise ValueError("APK изменился.")
        data=inspect_apk(source,tools())
        if data["package"]!=request["package"] or data["code"]!=request["code"]:
            raise ValueError("Пакет или сборка изменились.")
        _,key,_,expected=identity(request["package"])
        if not key.is_file() or not expected:
            raise ValueError("Сначала подпишите приложение в OMA Key постоянным ключом.")
        signed=sign_recorded(str(source),sha)
        filename=Path(signed["output"]).name
        if (signed.get("ok") is not True or signed.get("package")!=request["package"] or
                signed.get("code")!=request["code"] or signed.get("source_sha")!=sha or
                signed.get("source")!=str(source) or signed.get("signer")!=expected or
                not DIGEST.fullmatch(signed.get("sha","")) or
                not re.fullmatch(re.escape(request["package"])+"-"+str(request["code"])+r"-[a-f0-9]{8}\.apk",filename)):
            raise ValueError("Результат подписи не соответствует заданию.")
        output=OUTPUT/filename
        if (Path(signed["output"])!=output or output.is_symlink() or not output.is_file() or
                not 0<output.stat().st_size<=MAX_APK or file_digest(output)!=signed["sha"]):
            raise ValueError("Подписанный APK недоступен или изменён.")
        report("signed",signedSha256=signed["sha"],certificateSha256=expected,signedFilename=filename)
        print(signed["message"],flush=True)
    except (Exception,KeyboardInterrupt):
        if read_json(target,{}).get("state")=="signing":
            report("sign_failed")
        raise

def locked_studio_sign(job,name,sha,commit,build_job):
    request=studio_sign_request(job,name,sha,commit,build_job)
    with LOCK.open("a") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            target=private_dir(JOBS)/(job+".json")
            if not os.path.lexists(target):
                atomic_json(target,dict(request,state="busy"))
            raise ValueError("OMA Key занят другой операцией.")
        studio_sign(job,name,sha,commit,build_job)

def main():
    action = sys.argv[1]
    prepare()
    try:
        if action in ("list","inspect","status","keys","doctor"):
            if action=="list": data=list_apks(sys.argv[2])
            elif action=="inspect": data=inspect(sys.argv[2])
            elif action=="status": data=status()
            elif action=="keys": data=keys_status()
            else: data=dict(ok=True,sdk=str(tools()),keytool=str(keytool()))
            print(json.dumps(data,ensure_ascii=False))
            return
        if action=="devkit-capabilities":
            if len(sys.argv)!=2:
                raise ValueError("Недопустимый запрос возможностей.")
            print(json.dumps(dict(schema=1,studioSign=True),separators=(",",":")))
            return
        if action=="studio-sign":
            locked_studio_sign(*sys.argv[2:])
            return
        if action=="studio-deploy":
            locked_studio_deploy(*sys.argv[2:])
            return
        with LOCK.open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            if action=="enable-devkit":
                enable_devkit(sys.argv[2])
            elif action=="import-android":
                for path in import_android():
                    print("Импортирован: "+path,flush=True)
            elif action in ("sign","sign-install"):
                data=sign_recorded(sys.argv[2],sys.argv[3])
                print(data["message"])
                print(data["output"])
                if action=="sign-install":
                    print(run_install(data["operation"]))
            elif action=="install":
                print(run_install(sys.argv[2]))
            else:
                raise ValueError("Неизвестная операция.")
    except (Exception,KeyboardInterrupt) as exc:
        if action in ("list","inspect","status","keys","doctor"):
            print(json.dumps(dict(ok=False,error=str(exc)),ensure_ascii=False))
        else:
            print("Операция не выполнена: "+str(exc))
            sys.exit(1)

if __name__ == "__main__":
    main()
