"""update.sh (한 줄 업데이트) 시험 — 인터넷도 진짜 docker 도 쓰지 않음: 이 안에서 가짜 깃허브(받는 곳)와 가짜 docker 를 만들어 돌림.
저장소 폴더에서:  python3 app/test_update.py            (기본 sh)
                 python3 app/test_update.py sh dash bash 'busybox sh'   (셸마다 같은 경우를 돌림)
필요한 것: curl · tar (update.sh 가 쓰는 것 그대로). 임시 폴더에 가짜 설치를 만들어 그 안에서만 바꿈.
보는 것: 최신으로 올리기('curl … | sh' 꼴) · 내 자료(config · downloads · .env)가 그대로인지 · 예전 파일을 남기는지 ·
        빌드가 안 되면 되돌리는지 · 없는 버전 · 치튜브가 아닌 묶음 · 이상한 버전 이름 · 릴리스 없음 · 예전 버전으로 ·
        녹화 중이면 묻는지(-y 는 안 물음) · git 폴더 · 치튜브가 아닌 폴더 · 도움말"""
import hashlib, http.server, io, os, re, shutil, subprocess, sys, tarfile, tempfile, threading

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHELLS = sys.argv[1:] or ["sh"]
SKIP = {".git", ".update-backup", "__pycache__", ".DS_Store", ".env"}  # 내 설정 파일(.env)은 읽지 않음
NEW = re.search(r'^APP_VERSION = "([^"]+)"', open(os.path.join(REPO, "app", "main.py"), encoding="utf-8").read(), re.M).group(1)
OLD = "0.0.9"  # 가짜 설치의 버전 (지금 저장소에서 번호만 바꾼 것)
base = tempfile.mkdtemp()
ok = fail = 0


def tree(dst, version=None, mutate=None):
    """저장소의 프로그램 파일을 dst 에 (내 자료 폴더의 내용은 빼고). version = 그 번호로 바꿔 적음"""
    os.makedirs(dst)
    for name in os.listdir(REPO):
        if name in SKIP:
            continue
        s, d = os.path.join(REPO, name), os.path.join(dst, name)
        if name in ("config", "downloads"):
            os.makedirs(d)
        elif os.path.isdir(s):
            shutil.copytree(s, d, ignore=shutil.ignore_patterns(*SKIP))
        else:
            shutil.copy2(s, d)
    if version:
        p = os.path.join(dst, "app", "main.py")
        text = open(p, encoding="utf-8").read()
        open(p, "w", encoding="utf-8").write(re.sub(r'^APP_VERSION = "[^"]+"', f'APP_VERSION = "{version}"', text, flags=re.M))
    if mutate:
        mutate(dst)
    return dst


def tarball(version, mutate=None):
    """깃허브가 태그마다 주는 소스 묶음과 같은 꼴: 맨 위 폴더 chitube-<버전>/"""
    d = tree(os.path.join(tempfile.mkdtemp(dir=base), f"chitube-{version}"), version, mutate)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        t.add(d, arcname=f"chitube-{version}")
    return buf.getvalue()


def no_build(d):
    open(os.path.join(d, "Dockerfile"), "a").write("# FAILBUILD\n")


TARS = {"8.8.8": tarball(NEW), NEW: tarball(NEW), OLD: tarball(OLD), "9.9.9": tarball("9.9.9", no_build), "0.0.1": tarball("0.0.1", lambda d: os.remove(os.path.join(d, "app", "main.py")))}
latest = [NEW]  # 가짜 깃허브의 '가장 새 릴리스' ('' = 릴리스 없음)


class GitHub(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        m = re.fullmatch(r"/archive/refs/tags/([\w.-]+)\.tar\.gz", self.path)
        if self.path == "/releases/latest":
            self.send_response(302)
            self.send_header("Location", f"/releases/tag/{latest[0]}" if latest[0] else "/releases")
            data = b""
        elif m and m.group(1) in TARS:
            self.send_response(200)
            data = TARS[m.group(1)]
        else:
            self.send_response(200 if self.path.startswith("/releases") else 404)
            data = b""
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command == "GET":
            self.wfile.write(data)


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), GitHub)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BIN = os.path.join(base, "bin")
os.makedirs(BIN)
with open(os.path.join(BIN, "docker"), "w") as f:  # 가짜 docker: 부른 명령을 적고, 녹화 수 · 빌드 실패는 시험이 정한 대로
    f.write('#!/bin/sh\necho "$*" >> "$STUB_LOG"\ncase "$*" in\n  "compose version") exit 0 ;;\n  "compose exec -T chitube python -c"*) [ -f "$STUB_REC" ] && cat "$STUB_REC" || exit 1 ;;\n'
            '  "compose build") if grep -q FAILBUILD Dockerfile; then echo "build failed" >&2; exit 1; fi ;;\nesac\nexit 0\n')
os.chmod(os.path.join(BIN, "docker"), 0o755)
MINE = ("config/app.db", "config/auth.key", "downloads/YouTube/내 영상.mp4", ".env")
sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
mine = lambda d: {p: sha(os.path.join(d, p)) for p in MINE}
ver = lambda d: re.search(r'^APP_VERSION = "([^"]+)"', open(os.path.join(d, "app", "main.py"), encoding="utf-8").read(), re.M).group(1)
read = lambda *p: open(os.path.join(*p), encoding="utf-8").read()


def install(with_script=True):
    """예전 버전이 깔린 폴더: 내 자료 · 손으로 고친 compose 포함 (update.sh 는 예전 버전에 없던 파일)"""
    d = tree(os.path.join(tempfile.mkdtemp(dir=base), "chitube"), OLD)
    os.makedirs(os.path.join(d, "downloads", "YouTube"))
    for p, text in zip(MINE, ("내 목록", "열쇠", "영상" * 1000, "PORT=9999\nDOWNLOAD_DIR=./downloads\n")):
        open(os.path.join(d, p), "w", encoding="utf-8").write(text)
    open(os.path.join(d, "docker-compose.yml"), "a", encoding="utf-8").write("# 내가 고친 줄\n")
    if not with_script:
        os.remove(os.path.join(d, "update.sh"))
    return d


def run(sh, d, *args, newest=NEW, rec=None, cwd=None, piped=False):
    latest[0] = newest
    log, recf = os.path.join(os.path.dirname(d), "docker.log"), os.path.join(os.path.dirname(d), "rec")
    open(log, "w").close()
    if rec is None:
        if os.path.exists(recf):
            os.remove(recf)
    else:
        open(recf, "w").write(str(rec))
    env = dict(os.environ, PATH=BIN + os.pathsep + os.environ["PATH"], STUB_LOG=log, STUB_REC=recf, CHITUBE_UPDATE_BASE=f"http://127.0.0.1:{srv.server_address[1]}")
    cmd = sh.split() + (["-s", "--"] if piped else [os.path.join(d, "update.sh")]) + list(args)
    r = subprocess.run(cmd, cwd=cwd or d, env=env, capture_output=True, text=True, start_new_session=True,  # 새 세션 = 답할 터미널 없음
                       stdin=open(os.path.join(REPO, "update.sh")) if piped else subprocess.DEVNULL)
    return r.returncode, (r.stdout + r.stderr).strip(), open(log).read().splitlines()


def check(name, cond, detail=""):
    global ok, fail
    try:
        good = cond()
    except Exception as e:  # 있어야 할 파일이 없는 것도 실패로 적고 다음으로
        good, detail = False, f"{type(e).__name__}: {e} · {detail}"
    if good:
        ok += 1
    else:
        fail += 1
        print(f"  실패: {name}\n      {str(detail)[:700]}")


for sh in SHELLS:
    print(f"== {sh}")
    d = install(with_script=False)
    m, b = mine(d), os.path.join(d, ".update-backup")
    rc, out, dk = run(sh, d, piped=True)
    check("최신으로 올라감 ('curl … | sh' 꼴)", lambda: rc == 0 and ver(d) == NEW and "끝:" in out and dk[-2:] == ["compose build", "compose up -d"], (rc, out, dk))
    check("내 자료 그대로 · update.sh 가 생김", lambda: mine(d) == m and os.path.isfile(os.path.join(d, "update.sh")))
    check("예전 파일을 남김 (내 자료는 백업에 넣지 않음)", lambda: read(b, "VERSION").strip() == OLD and "내가 고친 줄" in read(b, "docker-compose.yml") and f'APP_VERSION = "{OLD}"' in read(b, "app", "main.py")
          and not any(os.path.exists(os.path.join(b, x)) for x in ("config", "downloads", ".env")), os.listdir(d))
    check("compose 는 새 것으로 · 빌드에서 백업 폴더를 뺌", lambda: "내가 고친 줄" not in read(d, "docker-compose.yml") and ".update-backup" in read(d, ".dockerignore"))
    rc, out, dk = run(sh, d)
    check("이미 최신이면 아무것도 안 함", lambda: rc == 0 and "이미" in out and "compose build" not in dk and ver(d) == NEW, (rc, out, dk))
    rc, out, dk = run(sh, d, "9.9.9")
    check("빌드가 안 되면 되돌리고 다시 켜지 않음", lambda: rc == 1 and ver(d) == NEW and "FAILBUILD" not in read(d, "Dockerfile") and "compose up -d" not in dk and "되돌렸습니다" in out and mine(d) == m, (rc, out, dk))
    for arg, word, kw in (("7.7.7", "받지 못했습니다", {}), ("0.0.1", "치튜브가 아닙니다", {}), ("../../etc", "버전 이름이 이상합니다", {}), (None, "릴리스를 찾지 못했습니다", {"newest": ""}), ("8.8.8", "요청한 버전(8.8.8)과 다릅니다", {})):  # 마지막: 태그가 다른 커밋에 붙은 묶음
        before = ver(d)
        rc, out, dk = run(sh, d, *([arg] if arg else []), **kw)
        check(f"거절: {word}", lambda: rc == 1 and word in out and ver(d) == before and "compose build" not in dk and mine(d) == m, (rc, out, dk))
    rc, out, dk = run(sh, d, OLD)
    check("적은 버전으로 (예전 버전으로 되돌리기)", lambda: rc == 0 and ver(d) == OLD and mine(d) == m and read(b, "VERSION").strip() == NEW, (rc, out, dk))
    d = install()
    m = mine(d)
    rc, out, dk = run(sh, d, rec=2)
    check("녹화 중이면 묻고, 답이 없으면 그만둠", lambda: rc == 0 and "녹화하고 있습니다" in out and "그만둡니다" in out and ver(d) == OLD and "compose build" not in dk and not os.path.exists(os.path.join(d, ".update-backup")), (rc, out, dk))
    rc, out, dk = run(sh, d, "-y", rec=2, cwd=base)
    check("-y 면 묻지 않음 · 다른 폴더에서 불러도 제 폴더에서", lambda: rc == 0 and ver(d) == NEW and mine(d) == m and "녹화하고" not in out and not os.path.exists(os.path.join(base, ".update-backup")), (rc, out, dk))
    d = install()
    os.mkdir(os.path.join(d, ".git"))
    rc, out, dk = run(sh, d)
    check("git 으로 받은 폴더는 거절", lambda: rc == 1 and "git pull" in out and ver(d) == OLD and dk == [], (rc, out, dk))
    e = os.path.join(tempfile.mkdtemp(dir=base), "chitube")
    os.makedirs(e)
    shutil.copy(os.path.join(REPO, "update.sh"), e)
    open(os.path.join(e, "사진.jpg"), "w").write("x")
    rc, out, dk = run(sh, e)
    check("치튜브 폴더가 아니면 거절 (아무것도 안 바꿈)", lambda: rc == 1 and "치튜브 폴더가 아닙니다" in out and sorted(os.listdir(e)) == ["update.sh", "사진.jpg"], (rc, out, os.listdir(e)))
    rc, out, dk = run(sh, install(), "--help")
    check("도움말", lambda: rc == 0 and "sh update.sh" in out and "config/" in out, (rc, out))
srv.shutdown()
shutil.rmtree(base, ignore_errors=True)  # 이 시험이 만든 임시 폴더만
print(f"통과 {ok} · 실패 {fail}")
assert not fail
print("update.sh 시험 통과")
