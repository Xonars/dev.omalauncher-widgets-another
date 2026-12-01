# Studio operation worker. Never installs APKs or switches the working checkout.
import fcntl, shutil, time, uuid, shlex
from urllib.parse import quote
CACHE = Path.home() / ".cache/oma-studio"
CACHE.mkdir(parents=True, exist_ok=True, mode=0o700)
OUTPUT = Path.home() / "APK" / "OMA-Studio"
PROJECT = Path.home() / "dev.omalauncher-another"
STATE = CACHE / "status.json"
LOCK = CACHE / "operation.lock"
COMMON = Path.home() / ".cache/oma-updater/maintenance.lock"
os.umask(0o077)

def read_state():
    try:
        value = json.loads(STATE.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}

def save(**fields):
    state = dict(read_state(), **fields, updated=time.time())
    with tempfile.NamedTemporaryFile(dir=CACHE, mode="w", delete=False) as f:
        json.dump(state, f, ensure_ascii=False)
        name = f.name
    os.replace(name, STATE)
    return state

def status():
    with LOCK.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return read_state()
        if read_state().get("busy"):
            return save(busy=False, download_active=False, download_token=None, message="Операция прервана. Проверьте результаты.", error=True)
        return read_state()

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def command(args, cwd=None, timeout=120, log=False, env=None):
    if log:
        stage = Path(str(args[1] if args[0] == "bash" and len(args) > 1 else args[0])).name
        with (CACHE / "build.log").open("a") as f:
            f.write("\n--- " + stage + " ---\n")
            f.flush()
            try:
                p = subprocess.run(list(map(str,args)), cwd=cwd, stdout=f, stderr=subprocess.STDOUT,
                                   timeout=timeout, env=env, stdin=subprocess.DEVNULL)
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError(f"{stage}: превышен лимит {timeout} с. См. журнал.") from exc
            except OSError as exc:
                raise RuntimeError(f"{stage}: не удалось запустить команду ({exc.strerror}).") from exc
            if p.returncode:
                f.write(f"\n{stage}: exit {p.returncode}\n")
                raise RuntimeError(f"{stage}: код выхода {p.returncode}. Подробности в журнале сборки.")
        return ""
    p = subprocess.run(list(map(str,args)), cwd=cwd, capture_output=True, text=True,
                       timeout=timeout, env=env, stdin=subprocess.DEVNULL)
    if p.returncode:
        raise RuntimeError("Не выполнена команда " + Path(str(args[0])).name + ". Проверьте доступ и окружение.")
    return p.stdout.strip()

def git(*args):
    return command(["git", "--no-pager", *args], cwd=PROJECT, env={**os.environ, "GIT_TERMINAL_PROMPT":"0"})

def resolve_ref(ref, short):
    refs = git("for-each-ref", "--format=%(refname:short)", "refs/heads", "refs/remotes/origin").splitlines()
    if ref not in refs or ref == "origin/HEAD":
        raise RuntimeError("Выберите локальную ветку или ветку origin.")
    sha = git("rev-parse", "--verify", ref + "^{commit}")
    if not re.fullmatch(r"[0-9a-f]{40}", sha) or not re.fullmatch(r"[0-9a-f]{7,40}", short) or not sha.startswith(short):
        raise RuntimeError("Ветка изменилась. Обновите сведения и повторите.")
    version, code = source_version(git("show", sha + ":app/build.gradle.kts"))
    return dict(sha=sha, version=version, code=code, ref=ref, kind="test")

def select_ci(candidate):
    sha = candidate["sha"]
    runs = api("/actions/workflows/ci.yml/runs?head_sha=" + sha + "&per_page=50")["workflow_runs"]
    matching = [x for x in runs if x.get("head_sha")==sha and x.get("event") in ("push","pull_request")
                and x.get("path")==".github/workflows/ci.yml"
                and x.get("head_repository",{}).get("full_name")==REPO
                and x.get("repository",{}).get("full_name")==REPO]
    if not matching or matching[0].get("status")!="completed" or matching[0].get("conclusion")!="success":
        raise RuntimeError("Нет успешного CI для точного коммита выбранной ветки.")
    run = matching[0]["id"]
    assets = api(f"/actions/runs/{run}/artifacts?per_page=100")["artifacts"]
    choices = [a for a in assets if a.get("name")=="oma-another-ci-apk" and not a.get("expired")]
    if len(choices)!=1:
        raise RuntimeError("Нет единственного доступного артефакта CI.")
    a=choices[0]
    value=a.get("digest") or ""
    if not re.fullmatch(r"sha256:[0-9a-f]{64}",value) or not 0 < a["size_in_bytes"] <= 512*1024*1024:
        raise RuntimeError("Некорректные метаданные артефакта.")
    return dict(candidate,run=str(run),artifact=str(a["id"]),digest=value[7:],size=a["size_in_bytes"],source="ci")

def sdk_tools():
    return Path(os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or str(Path.home()/"android-sdk"))/"build-tools/37.0.0"

def verify_raw(path, candidate):
    tools=sdk_tools()
    badging=command([tools/"aapt2","dump","badging",path],timeout=60)
    validate_badging(badging,candidate["code"])
    match=re.search(r"^package:.*\bversionName='([^']*)'",badging,re.M)
    if not match or match[1]!=candidate["version"]:
        raise RuntimeError("Версия APK не соответствует исходникам.")
    command([tools/"apksigner","verify",path],timeout=60)
    validate_libraries(path)

def new_folder(candidate):
    folder=OUTPUT/(candidate["kind"]+"-"+candidate["sha"][:12]+"-"+uuid.uuid4().hex[:8])
    folder.mkdir(parents=True,exist_ok=False)
    return folder

MAX_APK = 512*1024*1024

def extract_ci_apk(archive, raw):
    with zipfile.ZipFile(archive) as z:
        entries=z.infolist()
        if len(entries)!=1 or entries[0].filename!="app-foss-debug.apk" or not 0<entries[0].file_size<=MAX_APK:
            raise RuntimeError("В ZIP должен быть только app-foss-debug.apk.")
        with z.open(entries[0]) as inp, raw.open("xb") as out:
            shutil.copyfileobj(inp,out)

def copy_import(source, target):
    import stat
    fd=os.open(source,os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd,"rb") as inp:
        st=os.fstat(inp.fileno())
        if not stat.S_ISREG(st.st_mode) or not 0<st.st_size<=MAX_APK:
            raise RuntimeError("Нужен обычный APK или ZIP до 512 МиБ.")
        total=0
        with target.open("xb") as out:
            while chunk:=inp.read(1024*1024):
                total+=len(chunk)
                if total>MAX_APK: raise RuntimeError("Файл слишком большой.")
                out.write(chunk)
        if total!=st.st_size: raise RuntimeError("Файл изменился при копировании.")

def import_apk(path):
    source=Path(path).expanduser()
    if source.suffix.lower() not in (".apk",".zip"):
        raise RuntimeError("Введите путь к APK или ZIP.")
    folder=OUTPUT/("import-"+uuid.uuid4().hex)
    folder.mkdir(parents=True,exist_ok=False)
    raw=folder/"app-foss-debug.apk"
    try:
        if source.suffix.lower()==".zip":
            archive=folder/"import.zip"
            copy_import(source,archive)
            extract_ci_apk(archive,raw)
        else:
            copy_import(source,raw)
        badging=command([sdk_tools()/"aapt2","dump","badging",raw],timeout=60)
        m=re.search(r"^package: name='([^']+)' versionCode='([0-9]+)' versionName='([^']+)'",badging,re.M)
        if not m or m[1]!=APP_ID or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+",m[3]) or not 0<int(m[2])<=2147483647:
            raise RuntimeError("Нужен полный APK OMA Another с корректной версией.")
        candidate=dict(kind="test",source="import",version=m[3],code=int(m[2]),folder=str(folder),raw=str(raw))
        verify_raw(raw,candidate)
        return dict(candidate,raw_sha=digest(raw))
    except Exception:
        shutil.rmtree(folder,ignore_errors=True)
        raise

def cancel_download(token):
    state=read_state()
    if re.fullmatch(r"[0-9a-f]{32}",token) and state.get("busy") and state.get("download_active") and state.get("download_token")==token:
        (CACHE/("cancel-"+token)).touch(mode=0o600)
        return "ok"
    return "Загрузка уже завершилась или изменилась."

def download_archive(candidate, archive):
    token=uuid.uuid4().hex
    marker=CACHE/("cancel-"+token)
    started=last_change=last_sample=time.monotonic()
    previous=last_bytes=0
    size=candidate["size"]
    save(download_active=True,download_token=token,download_bytes=0,download_total=size,download_speed=0,download_eta=None,download_percent=0)
    try:
        with archive.open("xb") as out, (CACHE/"build.log").open("a") as log:
            log.write("\n--- CI download artifact "+candidate["artifact"]+" ---\n");log.flush()
            # Do not log raw stderr: signed redirect URLs may contain credentials.
            p=subprocess.Popen(["gh","api",API+"/actions/artifacts/"+candidate["artifact"]+"/zip"],
                stdout=out,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL)
            try:
                while True:
                    now=time.monotonic()
                    count=archive.stat().st_size
                    if marker.exists(): raise RuntimeError("Загрузка отменена.")
                    if count>size: raise RuntimeError("Размер архива превышает метаданные GitHub.")
                    if count!=last_bytes:
                        last_change=now;last_bytes=count
                    if now-last_change>=60: raise RuntimeError("Нет данных CI 60 с. Повторите загрузку или импортируйте ZIP.")
                    if now-started>=900: raise RuntimeError("Превышено время загрузки CI (900 с).")
                    code=p.poll()
                    if now-last_sample>=1 or code is not None:
                        speed=int((count-previous)/max(.001,now-last_sample))
                        save(download_bytes=count,download_total=size,download_speed=speed,
                            download_eta=int((size-count)/speed) if speed>0 else None,
                            download_percent=min(100,int(count*100/size)))
                        last_sample=now;previous=count
                    if code is not None:
                        log.write(f"gh exit {code}, bytes {count}/{size}\n");log.flush()
                        if code: raise RuntimeError(f"GitHub CLI завершился с кодом {code}. Проверьте сеть и gh auth status.")
                        break
                    time.sleep(.25)
            finally:
                if p.poll() is None:
                    p.terminate()
                    try: p.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        p.kill();p.wait()
    except Exception:
        archive.unlink(missing_ok=True)
        raise
    finally:
        marker.unlink(missing_ok=True)
        save(download_active=False,download_token=None)

def fetch_apk(candidate):
    folder=new_folder(candidate)
    raw=folder/"app-foss-debug.apk"
    archive=folder/"ci.zip"
    save(message="Получаем артефакт CI",folder=str(folder))
    download_archive(candidate,archive)
    if archive.stat().st_size!=candidate["size"] or digest(archive)!=candidate["digest"]:
        raise RuntimeError("Архив CI не совпадает с размером или SHA-256 GitHub.")
    save(message="Проверяем SHA-256 и распаковываем APK")
    extract_ci_apk(archive,raw)
    verify_raw(raw,candidate)
    return dict(candidate,folder=str(folder),raw=str(raw),raw_sha=digest(raw))

def build_environment(folder, environ=None):
    # Only the child build environment is changed; never edit selected Git sources.
    env = dict(os.environ if environ is None else environ)
    env.update(GIT_TERMINAL_PROMPT="0", HOST="0")
    paths = [p for p in env.get("PATH", os.defpath).split(os.pathsep) if p and os.path.isabs(p)]
    for p in ("/usr/bin", "/bin", "/usr/bin/core_perl", "/usr/bin/vendor_perl", "/usr/bin/site_perl"):
        if p not in paths:
            paths.append(p)
    env["JAVA_HOME"] = env.get("JAVA_HOME") or "/usr/lib/jvm/java-25-openjdk"
    env["ANDROID_HOME"] = env.get("ANDROID_HOME") or env.get("ANDROID_SDK_ROOT") or str(Path.home() / "android-sdk")
    env["PATH"] = os.pathsep.join([str(Path(env["JAVA_HOME"]) / "bin"), *paths])
    if not shutil.which("shasum", path=env["PATH"]):
        # Compatibility for the two exact SHA-256 usages in the pinned native scripts.
        # GNU sha256sum implements the same check and fails on any digest mismatch.
        sha = shutil.which("sha256sum", path=env["PATH"])
        if not sha:
            raise RuntimeError("Нет shasum и sha256sum. Требуются perl или coreutils.")
        bindir = folder / "build-tools"
        bindir.mkdir(mode=0o700)
        shim = bindir / "shasum"
        shim.write_text("#!/bin/sh\n"
                        "if [ \"$#\" -lt 2 ] || [ \"$1\" != -a ] || [ \"$2\" != 256 ]; then\n"
                        "  echo 'Studio shasum: only -a 256 is supported' >&2; exit 2\n"
                        "fi\nshift 2\nexec " + shlex.quote(sha) + ' "$@"\n')
        shim.chmod(0o700)
        env["PATH"] = str(bindir) + os.pathsep + env["PATH"]
    return env

def preflight(work, folder, env):
    path = env["PATH"]
    required = ("bash", "git", "curl", "bsdtar", "make", "perl", "patch", "sed",
                "awk", "grep", "cut", "find", "xargs", "tar", "xz", "shasum", "keytool")
    missing = [name for name in required if not shutil.which(name, path=path)]
    errors = ["Нет инструментов: " + ", ".join(missing)] if missing else []
    java = Path(env["JAVA_HOME"])
    sdk = Path(env["ANDROID_HOME"])
    if not os.access(java / "bin/java", os.X_OK) or not os.access(java / "bin/keytool", os.X_OK):
        errors.append("JDK не найден: " + str(java))
    elif "keytool" not in missing:
        try:
            p = subprocess.run([str(java / "bin/java"), "-version"], env=env, capture_output=True, timeout=15)
            if p.returncode:
                errors.append("JDK не запускается: " + str(java))
        except (OSError, subprocess.SubprocessError):
            errors.append("JDK не запускается: " + str(java))
    if not sdk.is_dir():
        errors.append("SDK не найден: " + str(sdk))
    for tool in (sdk / "build-tools/37.0.0/aapt2", sdk / "build-tools/37.0.0/apksigner"):
        if not os.access(tool, os.X_OK):
            errors.append("Нет инструмента SDK: " + str(tool))
    proot = work / "scripts/fetch-proot.sh"
    if not proot.is_file():
        errors.append("В выбранной ветке нет scripts/fetch-proot.sh")
    else:
        match = re.search(r"^NDK_VERSION=([0-9.]+)$", proot.read_text(), re.M)
        if match:
            tc = sdk / "ndk" / match[1] / "toolchains/llvm/prebuilt" / ("linux-" + os.uname().machine) / "bin"
            for name in ("aarch64-linux-android29-clang", "llvm-strip", "llvm-readelf"):
                if not os.access(tc / name, os.X_OK):
                    errors.append("Нет инструмента NDK: " + str(tc / name))
        else:
            errors.append("Не удалось определить NDK_VERSION выбранной ветки.")
    free = shutil.disk_usage(folder).free
    temp_free = shutil.disk_usage(tempfile.gettempdir()).free
    if min(free, temp_free) < 1024**3:
        errors.append("Меньше 1 ГиБ свободного места для сборки или временных файлов.")
    # Test the actual resolved executable with valid AND invalid digests; fail closed.
    if "shasum" not in missing:
        try:
            sample = folder / "sha256-preflight.txt"
            sample.write_bytes(b"OMA Studio SHA256 preflight")
            try:
                good = hashlib.sha256(sample.read_bytes()).hexdigest()
                def check(value):
                    return subprocess.run(["shasum", "-a", "256", "-c", "--status"],
                                          input=f"{value}  {sample}\n", text=True, env=env,
                                          capture_output=True, timeout=15).returncode
                printed = subprocess.run(["shasum", "-a", "256", str(sample)], env=env,
                                         text=True, capture_output=True, timeout=15)
                if check(good) != 0 or check("0" * 64) == 0 or printed.returncode or not printed.stdout.startswith(good):
                    errors.append("shasum не прошёл самопроверку SHA-256.")
            finally:
                sample.unlink(missing_ok=True)
        except (OSError, subprocess.SubprocessError):
            errors.append("Не удалось запустить shasum для проверки SHA-256.")
    with (CACHE / "build.log").open("a") as log:
        log.write(f"\n--- Проверка окружения ---\nJDK: {java}\nSDK: {sdk}\n"
                  f"shasum: {shutil.which('shasum', path=path)}\n"
                  f"Свободно: {free / 1024**3:.1f} ГиБ; tmp: {temp_free / 1024**3:.1f} ГиБ\n")
        log.write("\n".join(errors) + "\n" if errors else "Проверка окружения пройдена.\n")
    if errors:
        raise RuntimeError("; ".join(errors))

def local_build(candidate):
    folder=new_folder(candidate)
    work=folder/"source"
    save(message="Готовим отдельный Git worktree",folder=str(folder))
    git("worktree","add","--detach",str(work),candidate["sha"])
    save(message="Проверяем инструменты, JDK, SDK, NDK и место",worktree=str(work))
    env=build_environment(folder)
    preflight(work,folder,env)
    if (PROJECT/"local.properties").is_file():
        shutil.copy2(PROJECT/"local.properties",work/"local.properties")
    save(message="Готовим нативные библиотеки",worktree=str(work))
    command(["bash","scripts/fetch-proot.sh"],cwd=work,timeout=1800,log=True,env=env)
    if (work/"scripts/fetch-ghostty-vt.sh").is_file():
        command(["bash","scripts/fetch-ghostty-vt.sh"],cwd=work,timeout=3600,log=True,env=env)
    # Use a disposable build key, not the owner's distribution key.
    key=folder/"temporary-build.p12"
    command([str(Path(env["JAVA_HOME"])/"bin/keytool"),"-genkeypair","-keystore",key,"-storetype","PKCS12","-storepass","android",
             "-keypass","android","-alias","androiddebugkey","-keyalg","RSA","-keysize","2048",
             "-validity","30","-dname","CN=OMA Studio temporary build"],timeout=120,env=env)
    save(message="Собираем APK. Тесты и lint не выполняются.")
    try:
        command(["bash","build-local.sh",":app:assembleFossDebug","-Poma.ciDebugKeystore="+str(key)],
                cwd=work,timeout=7200,log=True,env=env)
        raw=folder/"app-foss-debug.apk"
        shutil.copy2(work/"app/build/outputs/apk/foss/debug/app-foss-debug.apk",raw)
        verify_raw(raw,candidate)
    finally:
        key.unlink(missing_ok=True)
    return dict(candidate,folder=str(folder),raw=str(raw),raw_sha=digest(raw),source="local")

def exact_release(candidate):
    live=inspect()
    if live.get("phase")!="available" or any(live.get(k)!=candidate.get(k) for k in ("sha","version","code","artifact","digest","tag")):
        raise RuntimeError("main, CI или тег изменились. Заново проверьте выпуск.")
    return live

def check_tag(candidate):
    tag=candidate["tag"]
    refs=api("/git/matching-refs/tags/"+quote(tag,safe=""))
    exact=[x for x in refs if x.get("ref")=="refs/tags/"+tag]
    if exact and (len(exact)!=1 or exact[0].get("object",{}).get("type")!="commit"
                  or exact[0]["object"].get("sha")!=candidate["sha"]):
        raise RuntimeError("Тег уже указывает на другой объект.")

def signed(candidate):
    path=Path(candidate["folder"])/("OMA-Another-"+candidate["version"]+".apk")
    data=make_metadata(path,candidate["version"],candidate["code"],sdk_tools())
    if candidate.get("signed_sha") and candidate["signed_sha"]!=data["sha256"]:
        raise RuntimeError("Подписанный APK изменился.")
    return path,data

def write_metadata(path,data):
    with tempfile.NamedTemporaryFile(dir=path.parent,mode="w",delete=False) as f:
        json.dump(data,f,indent=2)
        f.write("\n")
        name=f.name
    os.replace(name,path.parent/"release.json")

def sign(candidate):
    if candidate.get("kind")=="release":
        exact_release(candidate)
    raw=Path(candidate["raw"])
    if digest(raw)!=candidate["raw_sha"]:
        raise RuntimeError("Исходный APK изменился.")
    verify_raw(raw,candidate)
    output=raw.parent/("OMA-Another-"+candidate["version"]+".apk")
    partial=raw.parent/"signing.part.apk"
    partial.unlink(missing_ok=True)
    # Only the interactive terminal sees the password; never pass it as argv or log it.
    p=subprocess.run([str(sdk_tools()/"apksigner"),"sign","--ks",str(Path.home()/".android/debug.keystore"),
                      "--ks-key-alias","androiddebugkey","--out",str(partial),str(raw)],timeout=600)
    if p.returncode:
        raise RuntimeError("Подпись отменена или не выполнена.")
    with tempfile.TemporaryDirectory(dir=raw.parent) as stage:
        checked=Path(stage)/output.name
        os.replace(partial,checked)
        data=make_metadata(checked,candidate["version"],candidate["code"],sdk_tools())
        promoted=raw.parent/"verified.part.apk"
        try:
            shutil.copyfile(checked,promoted)
            if digest(promoted)!=data["sha256"]: raise RuntimeError("Подписанный APK изменился при копировании.")
            os.replace(promoted,output)
        finally:
            promoted.unlink(missing_ok=True)
    write_metadata(output,data)
    return dict(candidate,signed=str(output),signed_sha=data["sha256"],tested_sha=None,draft_id=None)

def release_row(candidate):
    rows=api("/releases?per_page=100")
    matches=[x for x in rows if x.get("tag_name")==candidate["tag"]]
    if len(matches)!=1:
        raise RuntimeError("Не найден единственный черновик релиза.")
    return matches[0]

def verify_draft(candidate):
    path,data=signed(candidate)
    metadata=path.parent/"release.json"
    if json.loads(metadata.read_text())!=data:
        raise RuntimeError("release.json не соответствует APK.")
    row=release_row(candidate)
    if not row.get("draft") or row.get("prerelease") or row.get("target_commitish")!=candidate["sha"]:
        raise RuntimeError("Черновик не соответствует выбранному коммиту.")
    if candidate.get("draft_id") and str(row.get("id"))!=candidate["draft_id"]:
        raise RuntimeError("Черновик изменился.")
    expected={path.name:(path.stat().st_size,"sha256:"+digest(path)),
              metadata.name:(metadata.stat().st_size,"sha256:"+digest(metadata))}
    actual={x["name"]:(x["size"],x.get("digest")) for x in row.get("assets",[])}
    if len(row.get("assets",[]))!=2 or actual!=expected:
        raise RuntimeError("Размер или SHA-256 загруженных файлов не совпадает.")
    return row

def perform(action,args):
    old=read_state()
    if action=="check":
        candidate=old.get("release_candidate") or {}
        live=inspect()
        if (candidate.get("draft_id") and not candidate.get("published") and
                candidate.get("tag") != live.get("tag") and candidate.get("sha") == live.get("sha")):
            raise RuntimeError("Старый черновик требует ручной проверки на GitHub.")
        same=all(live.get(k)==candidate.get(k) for k in ("sha","version","code","artifact","digest"))
        published=candidate.get("published") and live.get("sha")==candidate.get("sha") and live.get("code")==candidate.get("code")
        if published:
            save(message="Выпуск и артефакт не изменились.")
        elif candidate.get("raw") and same and live.get("phase") == "available":
            if candidate.get("tag") != live.get("tag"):
                if candidate.get("draft_id"):
                    raise RuntimeError("Старый черновик требует ручной проверки на GitHub.")
                # Only the release tag changes; the verified raw/signed APK and acceptance are unchanged.
                save(release_candidate=dict(candidate, tag=live["tag"], latest=live["latest"]),
                     message="Тег обновлён. Проверенный APK сохранён.")
            else:
                save(message="Выпуск и артефакт не изменились.")
        else:
            save(release_candidate=dict(live,kind="release",source="ci"),message=live["message"],phase="checked")
        return
    if action=="import":
        if len(args)!=1 or not args[0].strip(): raise RuntimeError("Введите путь к файлу.")
        save(phase="preparing",message="Копируем и проверяем APK")
        result=import_apk(args[0].strip())
        save(test_candidate=result,phase="raw",message="Импортирован тестовый APK. Связь с CI не подтверждена.")
        return
    if action in ("ci","local"):
        candidate=resolve_ref(*args)
        save(operation_sha=candidate["sha"])
        if action=="ci":
            candidate=select_ci(candidate)
        save(phase="preparing",message="Подготовка тестовой сборки")
        result=fetch_apk(candidate) if action=="ci" else local_build(candidate)
        save(test_candidate=result,phase="raw",message="Тестовый APK подготовлен. Не устанавливается на текущий телефон.")
        return
    if len(args)<2 or args[0] not in ("release","test"):
        raise RuntimeError("Сначала выберите сборку.")
    kind=args[0]
    if action!="sign" and kind!="release":
        raise RuntimeError("Тестовые сборки нельзя публиковать.")
    key=kind+"_candidate"
    candidate=old.get(key) or {}
    if candidate.get("kind")!=kind or candidate.get("published"):
        raise RuntimeError("Сборка отсутствует или уже опубликована.")
    def record(result,phase,message):
        save(**{key:result},phase=phase,message=message)
    if action=="download":
        if candidate.get("raw") or len(args)!=3 or candidate.get("sha")!=args[1] or candidate.get("artifact")!=args[2]:
            raise RuntimeError("Выбранный выпуск изменился или уже скачан.")
        exact_release(candidate)
        result=fetch_apk(candidate)
        record(result,"raw","Артефакт CI проверен. Подпишите локально.")
    elif action=="sign":
        if not candidate.get("raw") or candidate.get("raw_sha")!=args[1] or candidate.get("signed_sha"):
            raise RuntimeError("Исходный APK изменился или уже подписан.")
        result=sign(candidate)
        record(result,"signed","Подпись проверена, release.json готов.")
    elif action in ("tested","draft","publish"):
        if not candidate.get("signed_sha") or candidate["signed_sha"]!=args[1]:
            raise RuntimeError("Подписанный APK изменился. Проверьте выбранный выпуск.")
        if action=="tested":
            path,data=signed(candidate)
            record(dict(candidate,tested_sha=data["sha256"]),"tested","Ручная приёмка именно этого APK отмечена.")
            return
        exact_release(candidate)
        check_tag(candidate)
        path,data=signed(candidate)
        if candidate.get("tested_sha")!=data["sha256"]:
            raise RuntimeError("Сначала подтвердите проверку подписанного APK на отдельном устройстве.")
        if action=="draft":
            if json.loads((path.parent/"release.json").read_text())!=data:
                raise RuntimeError("release.json изменился.")
            notes=args[2].strip() if len(args)==3 else ""
            if not notes or len(notes)>4000:
                raise RuntimeError("Введите описание изменений (до 4000 символов).")
            existing=[x for x in api("/releases?per_page=100") if x.get("tag_name")==candidate["tag"]]
            if not existing:
                command(["gh","release","create",candidate["tag"],path,path.parent/"release.json","-R",REPO,
                         "--draft","--target",candidate["sha"],"--title","OMA Another "+candidate["version"],
                         "--notes="+notes],timeout=900)
            row=verify_draft(candidate)
            record(dict(candidate,draft_id=str(row["id"])),"draft","Черновик создан, оба файла сверены. Публикация отдельно.")
        else:
            if not candidate.get("draft_id"):
                raise RuntimeError("Сначала подготовьте и проверьте черновик.")
            verify_draft(candidate)
            command(["gh","release","edit",candidate["tag"],"-R",REPO,"--draft=false","--latest"],timeout=120)
            row=release_row(candidate)
            if row.get("draft") or row.get("prerelease") or str(row.get("id"))!=candidate["draft_id"]:
                raise RuntimeError("Статус публикации не подтверждён. Проверьте GitHub.")
            record(dict(candidate,published=True),"published","GitHub подтвердил публикацию. Обновление через OMA Update.")
    else:
        raise RuntimeError("Неизвестная операция.")

def worker(action,args):
    with LOCK.open("a") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return
        COMMON.parent.mkdir(parents=True,exist_ok=True)
        with COMMON.open("a") as common:
            try:
                fcntl.flock(common,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                save(busy=False,error=True,message="Другая операция OMA уже выполняется.")
                return
            started=time.monotonic()
            save(busy=True,error=False,action=action,operation_sha=None,started_at=int(time.time()),message="Операция: "+action,download_active=False,download_token=None)
            try:
                perform(action,args)
                save(busy=False,error=False)
            except Exception as exc:
                save(busy=False,error=True,message=str(exc)[:800] if type(exc) is RuntimeError else "Операция не завершена. Проверьте журнал, SDK и сеть.")
            finally:
                state=read_state()
                with (CACHE/"history.jsonl").open("a") as log:
                    log.write(json.dumps(dict(at=int(time.time()),duration=int(time.monotonic()-started),action=action,phase=state.get("phase"),error=state.get("error"),
                        sha=state.get("operation_sha") if action in ("ci","local","import") else (state.get(("test" if action=="sign" and args[:1]==["test"] else "release")+"_candidate") or {}).get("sha"),message=state.get("message")),ensure_ascii=False)+"\n")

if __name__=="__main__":
    action=sys.argv[1]
    if action=="status":
        print(json.dumps(status(),ensure_ascii=False))
    elif action=="cancel-download":
        print(cancel_download(sys.argv[2] if len(sys.argv)==3 else ""))
    elif action=="sign":
        worker(action,sys.argv[2:])
        print(read_state().get("message",""))
    else:
        worker(action,sys.argv[2:])
