import base64, collections, difflib, glob, gzip, hashlib, hmac, http.cookiejar, json, os, random, re, shutil, sqlite3, subprocess, sys, tempfile, threading, time, traceback, urllib.parse, urllib.request
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import yt_dlp
import xml.etree.ElementTree as ET
from yt_dlp.cookies import YoutubeDLCookieJar
from yt_dlp.postprocessor import FFmpegMetadataPP, FFmpegSubtitlesConvertorPP, ModifyChaptersPP, SponsorBlockPP
from yt_dlp.postprocessor.metadataparser import MetadataParserPP
import asyncio
from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

def _chzzk_vod_formats(self, mpd_url, video_id, *args, query=None, **kwargs):
    """yt-dlp 치지직 다시보기 추출 오류 대체 처리 (2026.08.19 기준): 네이버 재생 정보를 MPD(XML)로 해석하다
    sourceURL 없는 Initialization 에서 KeyError 로 실패함. 같은 주소가 JSON 으로도 오고, 그 안의
    video/mp4 세트가 영상+소리가 합쳐진 화질별 mp4 라 그대로 포맷으로 씀. 안 되면 원래 방식으로."""
    try:
        data = self._download_json(mpd_url, video_id, query=query, headers={"Accept": "application/json"},
                                   note="치지직 재생 정보 받는 중")
        formats = []
        for s in data["period"][0]["adaptationSet"]:
            if s.get("mimeType") != "video/mp4":
                continue
            for r in s.get("representation") or []:
                url = ((r.get("baseURL") or [{}])[0]).get("value")
                vc, _, ac = (r.get("codecs") or "").partition(",")
                if url:
                    formats.append({"url": url, "format_id": r.get("id"), "ext": "mp4", "width": r.get("width"),
                                    "height": r.get("height"), "tbr": (r.get("bandwidth") or 0) / 1000,
                                    "vcodec": vc or None, "acodec": ac or None})
        if formats:
            return formats, {}
    except Exception:  # 응답 형식이 바뀌었으면 yt-dlp 원래 방식에 맡김
        pass
    return _CHZZK_MPD(self, mpd_url, video_id, *args, query=query, **kwargs)


try:  # yt-dlp 가 고쳐지거나 구조가 바뀌어 클래스가 없으면 패치 없이 동작
    from yt_dlp.extractor.chzzk import CHZZKVideoIE
    _CHZZK_MPD = CHZZKVideoIE._extract_mpd_formats_and_subtitles
    CHZZKVideoIE._extract_mpd_formats_and_subtitles = _chzzk_vod_formats
except (ImportError, AttributeError):
    pass

CONFIG = os.environ.get("CONFIG_DIR", "/config")
OUT = os.environ.get("DOWNLOAD_DIR", "/downloads")
LOG_DIR = os.path.join(CONFIG, "logs")
DB = os.path.join(CONFIG, "app.db")
COOKIES = os.path.join(CONFIG, "cookies.txt")  # 예전 공용 쿠키 (플랫폼별 파일이 없을 때 사용)
# 플랫폼별 로그인 쿠키 (Netscape cookies.txt) → 멤버십 전용·성인 인증 영상
COOKIE_FILES = {"youtube": os.path.join(CONFIG, "cookies_youtube.txt"), "chzzk": os.path.join(CONFIG, "cookies_chzzk.txt")}
HOST = os.environ.get("HOST_ROOT", "/host")  # compose 에서 서버의 / 를 여기에 연결 → 서버 어느 경로에나 저장
EXTRA = os.path.join(CONFIG, "extra")  # 채팅 · 댓글 · 예전 썸네일 ("영상ID.종류"). 영상 폴더에 두면 Plex · Jellyfin 폴더가 어지러워짐

DEFAULTS = {
    "max_height": "1080",       # 최대 해상도(짧은 변 기준이라 세로 숏츠도 정상), 0 = 최고
    "folder": "YouTube",        # 저장 폴더 (/downloads 기준 상대경로). 루트에 바로 두면 유튜버별 폴더가 Plex 에서 쇼로 잡힘
    "concurrency": "1",         # 유튜브 동시 다운로드 개수 (1~MAX_PARALLEL)
    "chzzk_concurrency": "2",   # 치지직 동시 다운로드 개수 (1~MAX_PARALLEL, 봇 차단 없음)
    "live_concurrency": "2",    # 유튜브 생방송 동시 녹화 개수 (1~MAX_PARALLEL)
    "chzzk_live_concurrency": "5",  # 치지직 생방송 동시 녹화 개수 (1~MAX_PARALLEL)
    "gap_fill": "1",            # 1 = 녹화가 끊겼던 치지직 방송은 다시보기도 받아 빈 곳을 메움
    "gap_keep_rec": "1",        # 1 = 다시보기를 받은 뒤에도 끊긴 녹화본 그대로 둠 | 0 = 녹화본은 지움 (다시보기만 남김)
    "stall_sec": "45",          # 생방송 녹화가 이만큼(초) 안 커지면 멈춘 것으로 보고 저장 → 새 파일로 이어서 녹화
    "daily_limit": "100",       # 24시간 동안 최대 다운로드 개수
    "bot_cooldown_min": "60",   # 차단 신호 감지 시 전체 일시정지 시간
    "sleep_min": "15",          # 영상 사이 대기(초) - 요청 속도를 낮춰 차단 예방
    "sleep_max": "45",
    "sleep_requests": "1",      # 요청 사이 대기(초)
    "rate_limit": "",           # 예: 10M (비우면 무제한)
    "min_free_gb": "20",        # 저장 위치 남은 공간이 이보다 적으면 새 다운로드·녹화 시작 안 함 (0 = 끔)
    "login_refresh_days": "14",  # 로그인한 지 이 날짜가 지나면 화면에 "다시 로그인" 안내 (0 = 끔)
    "check_interval_min": "360",  # 구독 채널 확인 주기(분), 최소 MIN_INTERVAL
    "sub_fetch_limit": "15",    # 확인 시 탭마다 최신 N개만 조회
    "audit_hours": "4,16",      # 다운로드 점검 시각(시, 쉼표 구분). 비우면 끔
    "subtitles": "all",         # all(직접 만든 자막 전부, 없으면 자동 생성 원어) | manual(직접 만든 자막만) | off
    "video_folder": "1",        # 1 = 영상마다 폴더 (영상·썸네일·자막·nfo 를 한 폴더에) | 0 = 시즌 폴더에 바로
    "auto_merge": "1",          # 1 = 방송이 끝나면 끊겨서 나뉜 녹화 조각을 자동으로 한 파일로 (형식이 같을 때만, 다시 압축하지 않음)
    "hold": "0",                # 1 = 새 받기 멈춤 (화면의 '받기 멈춤' 단추). 받는 중인 영상 · 생방송 녹화는 계속
    "sponsorblock": "0",        # 1 = 유튜브 영상의 광고·협찬 구간을 SponsorBlock(사용자 제보 공개 DB)에서 찾아 챕터로 표시만 (잘라내지 않음)
    "chat": "live",             # live = 생방송을 녹화할 때 채팅도 저장 | all = 지난 방송(다시보기)의 채팅도 | off
    "comments": "0",            # 유튜브 인기 댓글 몇 개를 같이 저장할지 (0 = 안 함). 요청이 늘어 기본은 끔
    "upgrade": "1",             # 1 = 점검 때 최근 받은 유튜브 영상이 고른 화질보다 낮게 받혔으면, 더 높은 화질이 생겼는지 보고 다시 받음
    # 플랫폼별 기본값 - 비우면 위의 공통 설정. 저장 경로는 '/' 로 시작하면 서버 절대 경로
    "youtube_max_height": "", "youtube_folder": "YouTube",
    "chzzk_max_height": "", "chzzk_folder": "Chzzk",
}
PLATFORMS = ("youtube", "chzzk")
OVERRIDES = ("max_height", "folder")  # 채널별/영상별로 덮어쓸 수 있는 항목
KINDS = ("videos", "shorts", "streams")          # 동영상 / 숏츠 / 라이브 탭
# 플랫폼별 동시 다운로드·생방송 녹화 상한 (유튜브는 2개 이상부터 봇 차단 위험 → 화면에서 경고)
# ponytail: 상한만큼 작업 스레드를 미리 띄워 둠(다운로드 40 + 녹화 40, 쉴 땐 5초마다 대기열 확인). 더 늘리면 대기열 알림 방식으로
MAX_PARALLEL = 20
CHZZK_CONNS = 8     # 치지직 다시보기 한 개를 몇 갈래로 나눠 받을지 (네이버 CDN 이 연결당 속도를 제한 → 8갈래 실측 약 20배)
MIN_INTERVAL = 30   # 구독 확인 최소 간격(분)
CHZZK_LIVE_SEC = 10  # 치지직 구독 채널 방송 시작 확인 간격(초)
AUDIT_DEPTH = 30    # 점검 시 탭마다 유튜브 최신 N개와 비교
MAX_RETRIES = 6     # 자동 재시도 한도: 일시적 오류 바로 다시(3번, RETRY_DELAY) + 점검 때 다시(나머지)
ADULT_RE = re.compile(r"HTTP Error 401|Unauthorized")  # 치지직 성인 영상을 로그인(성인 인증) 없이 받을 때
ADULT_MSG = "성인 인증 필요 — 치지직 로그인(성인 인증된 계정) 후 '다시 받기' (자동 재시도 안 함)"

# 유튜브 차단 신호. 목록을 한국어(lang=ko)로 받아 차단 문구도 한국어로 올 수 있음 — 예전엔 영어 문구만 알아봐서 한국어 차단 문구엔 쉬지 않고 계속 요청했음
BOT_RE = re.compile(r"not a bot|Sign in to confirm you|HTTP Error 429|Too Many Requests|try again later|rate.?limit|봇이 아님", re.I)
UPCOMING_RE = re.compile(r"will begin|Premieres in|live event will", re.I)
NOT_LIVE_RE = re.compile(r"not currently live", re.I)  # 치지직 API 가 막 시작한 방송을 잠깐 '종료'로 알려 줄 때 yt-dlp 오류
WATCHDOG_SEC = {"live": 180, "download": 1200, "save": 1800}  # 다운로드: 받은 뒤 합치기(긴 4K 영상 · 느린 NAS) 동안도 진행이 안 바뀜  # 전체 감시자: 이만큼 진행이 전혀 없으면 멈춘 것으로 보고 정리
# 일시적인 오류(네트워크 · 서버) → 점검을 기다리지 않고 1분 → 5분 → 15분 뒤 다시 (유튜브 봇 차단은 BOT_RE 로 따로 쉼)
TRANSIENT_RE = re.compile(r"timed? ?out|Connection (reset|refused|aborted)|Remote end closed|HTTP Error 5\d\d|Temporary failure|"
                          r"Network is unreachable|IncompleteRead|EOF occurred|Name or service not known|멈춰서 정리함|받은 파일 검사 실패", re.I)
RETRY_DELAY = (60, 300, 900)
LOG_DAYS = 7  # 로그 파일 보관 일수
CHANNEL_RE = re.compile(r"^(https?://(?:www\.|m\.)?youtube\.com/(?:@[^/?#]+|channel/[^/?#]+|c/[^/?#]+))"
                        r"(?:/(?:videos|shorts|streams|featured|live))?/?$")

# Plex TV 쇼 규칙: 채널/Season 2024/[영상이름/]채널 - s2024e031501 - 2024-03-15 - 제목 [id].ext (+ .jpg .srt .nfo)
# 날짜만 쓰면 같은 날 올라온 영상들을 Plex 가 한 에피소드로 합쳐버려서 시즌=연도, 에피소드=월일+순번 사용
# 채널·제목은 바이트 수 제한 (한글은 글자당 3바이트 → 긴 제목이면 파일 이름 한도 255바이트를 넘음)
SHOW_TMPL = "%(fname_channel).60B"
NAME_TMPL = SHOW_TMPL + " - {ep} - %(upload_date>%Y-%m-%d)s - %(fname_title).100B [%(id)s]"
# 이모지는 파일 이름에서만 뺌: 시놀로지 암호화 공유 폴더(이름 143바이트 제한)·일부 SMB/NTFS 에서 저장 실패 원인
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿‍︎️⃣\U000E0020-\U000E007F]")


def plain_name(s):
    return re.sub(r"\s{2,}", " ", EMOJI_RE.sub("", s or "")).strip() or "제목 없음"


CHZZK_CH_RE = re.compile(r"^https?://chzzk\.naver\.com/(?:live/)?([0-9a-f]{32})(?:/(?:videos|live))?/?(?:\?.*)?$")


def outtmpl(ep, per_video, chzzk=False):
    """per_video 면 영상마다 '영상이름/' 폴더를 만들어 영상·썸네일·자막·nfo 를 함께 넣음
    치지직은 Plex 규칙 없이 스트리머/날짜 - 제목/ (파일 이름 끝 [ID] 는 녹화 중지·조각 정리·같은 제목 구분에 필요)"""
    if chzzk:
        name = "%(upload_date>%Y-%m-%d)s - %(fname_title).100B"
        return f"{SHOW_TMPL}/" + (name + "/" if per_video else "") + name + " [%(id)s].%(ext)s"
    name = NAME_TMPL.replace("{ep}", ep)
    return f"{SHOW_TMPL}/Season %(upload_date>%Y)s/" + (name + "/" if per_video else "") + name + ".%(ext)s"

LIVE = {}   # job_id -> 실시간 진행 상태 (DB에 매번 쓰지 않음)
CANCEL = set()  # 취소 요청된 job_id
STATE = {"next_at": 0, "paused_until": 0, "pause_reason": ""}
WAKE = threading.Event()  # "지금 확인" · "지금 점검" → 구독 확인 스레드를 바로 깨움 (예전엔 최대 1분 기다렸다 시작)
LOG = collections.deque(maxlen=200)  # ponytail: 활동 기록은 메모리에만 (재시작 시 초기화)
THREADS = {}
STARTED = time.time()
VERSIONS = {}
APP_VERSION = "2.0.1"       # 수정할 때마다 올리고 CHANGELOG.md 에 릴리스 노트 추가
UPDATE_CHECK_SEC = 12 * 3600  # yt-dlp/deno 최신 버전 확인 주기


def q(sql, args=()):
    c = sqlite3.connect(DB, timeout=30)
    c.row_factory = sqlite3.Row
    try:
        with c:
            return [dict(r) for r in c.execute(sql, args)]
    finally:
        c.close()


def init_db():
    c = sqlite3.connect(DB)
    if host_env()[0] != "windows":  # 윈도우 Docker Desktop 폴더 연결은 WAL 공유 메모리를 못 씀
        # 읽기와 쓰기가 서로 막지 않음 → 받기 · 녹화가 많이 동시에 돌 때 'database is locked' 가 크게 줄어듦
        try:
            c.execute("PRAGMA journal_mode=WAL")
        except sqlite3.OperationalError:
            pass
    c.executescript("""
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE IF NOT EXISTS subs(id INTEGER PRIMARY KEY, url TEXT UNIQUE, name TEXT,
        enabled INTEGER DEFAULT 1, last_checked REAL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, video_id TEXT UNIQUE, url TEXT, title TEXT,
        sub_id INTEGER, status TEXT DEFAULT 'queued', progress REAL DEFAULT 0, filepath TEXT,
        error TEXT, created REAL);
    CREATE TABLE IF NOT EXISTS audits(id INTEGER PRIMARY KEY, started REAL, finished REAL, result TEXT);
    CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, video_id TEXT, t REAL, kind TEXT, old TEXT, new TEXT);  -- 올린 사람이 바꾼 제목 · 썸네일
    CREATE INDEX IF NOT EXISTS history_vid ON history(video_id);
    CREATE TABLE IF NOT EXISTS removed(video_id TEXT PRIMARY KEY, t REAL);  -- 사용자가 목록에서 지운 영상 → 구독 확인 · 점검이 다시 받지 않음
    """)
    for t, col in (("jobs", "thumb TEXT"), ("jobs", "retries INTEGER DEFAULT 0"), ("jobs", "meta TEXT"), ("jobs", "opts TEXT"), ("jobs", "kind TEXT"), ("jobs", "live INTEGER DEFAULT 0"), ("jobs", "pri INTEGER DEFAULT 0"),
                   ("jobs", "started REAL"), ("jobs", "cut REAL"),  # 받기(녹화) 시작 시각, 생방송 녹화가 끊긴 시각
                   ("jobs", "finished REAL"), ("jobs", "live_open TEXT"), ("jobs", "retry_at REAL"), ("removed", "sub_id INTEGER"), ("jobs", "err_seen INTEGER DEFAULT 0"),  # err_seen: 오류를 확인함(목록·상태에서 숨김)
                   ("subs", "avatar TEXT"), ("subs", "quality TEXT"),
                   ("subs", "max_height TEXT"), ("subs", "folder TEXT"), ("subs", "kinds TEXT"),
                   ("subs", "interval_min TEXT"), ("subs", "last_error TEXT"), ("subs", "last_found INTEGER"),
                   ("subs", "title_inc TEXT"), ("subs", "title_exc TEXT"), ("subs", "min_min TEXT"),
                   ("jobs", "list_title TEXT")):  # list_title: 채널 목록에서 본 제목 (제목 바뀜 기록용)
        try:  # 기존 DB 업그레이드
            c.execute(f"ALTER TABLE {t} ADD COLUMN {col}")
        except sqlite3.OperationalError:
            pass
    # 2.0.0 에서 압축 기능을 없앰. 예전 '원본 그대로' 화질은 해상도 제한 없이 받았음 → 최대 해상도 '최고(0)'로 옮기고 화질 설정은 지움 (한 번만)
    old = dict(c.execute("SELECT key, value FROM settings WHERE key IN ('quality','youtube_quality','chzzk_quality')"))
    if old or c.execute("SELECT 1 FROM subs WHERE quality IS NOT NULL").fetchone():
        orig = {p: (old.get(f"{p}_quality") or old.get("quality")) == "original" for p in PLATFORMS}
        for k in ["max_height"] * (old.get("quality") == "original") + [f"{p}_max_height" for p in PLATFORMS if orig[p]]:
            c.execute("INSERT OR REPLACE INTO settings VALUES(?, '0')", (k,))
        for sid, url, qu in c.execute("SELECT id, url, quality FROM subs").fetchall():
            if qu == "original" or (not qu and orig[platform_of(url)]):
                c.execute("UPDATE subs SET max_height='0' WHERE id=?", (sid,))
        c.execute("UPDATE subs SET quality=NULL")
        c.execute("DELETE FROM settings WHERE key IN ('quality','youtube_quality','chzzk_quality')")
        c.commit()
    # 자주 찾는 칸 색인 (영상이 수천 개일 때 목록 · 대기열 · 점검이 빨라짐)
    c.executescript("""CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status); CREATE INDEX IF NOT EXISTS jobs_sub ON jobs(sub_id);
                       CREATE INDEX IF NOT EXISTS jobs_url ON jobs(url); CREATE INDEX IF NOT EXISTS jobs_live_open ON jobs(live_open);""")
    mark = os.path.join(CONFIG, ".db_version")  # 버전이 바뀐 첫 시작에 한 번 DB 정리 (지운 기록 자리 회수 · 통계 갱신)
    if (open(mark).read().strip() if os.path.exists(mark) else "") != APP_VERSION:
        try:
            c.execute("VACUUM")
            c.execute("ANALYZE")
            with open(mark, "w") as f:
                f.write(APP_VERSION)
        except (sqlite3.Error, OSError):
            pass
    c.close()
    # 예전 버그(v0.22.0 이전: 점검이 끝난 생방송을 다시 녹화)로 녹화 파일이 있는데 '오류'가 되고 시작 시각이 덮어써진 기록 바로잡기
    for r in q("SELECT id, filepath, created, started, cut FROM jobs WHERE COALESCE(live,0)=1 AND status='error' AND filepath IS NOT NULL"):
        if os.path.isfile(r["filepath"]):
            q("UPDATE jobs SET status='done', error=NULL, started=? WHERE id=?",
              (r["created"] if r["cut"] and r["started"] and r["cut"] < r["started"] else r["started"], r["id"]))


def settings():
    s = dict(DEFAULTS)
    s.update({r["key"]: r["value"] for r in q("SELECT * FROM settings")})
    return s


def log(msg):
    LOG.appendleft({"t": time.time(), "msg": msg})
    line = time.strftime("%m-%d %H:%M:%S") + " " + msg
    print(line, flush=True)
    try:  # 화면엔 최근 200줄만 → 원인을 나중에 찾을 수 있게 날짜별 파일로도 (LOG_DAYS 일치)
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(os.path.join(LOG_DIR, time.strftime("chitube-%Y-%m-%d.log")), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def thread_died(a):
    """작업 스레드가 예상 못 한 오류로 죽으면 기록에 남김 (예전엔 컨테이너 출력에만 나와, 이어서 녹화가 안 된 이유 등을 화면 · 진단 파일에서 알 수 없었음)"""
    log(f"스레드 오류 ({a.thread.name if a.thread else '?'}): {a.exc_type.__name__}: {str(a.exc_value)[:200]}")


threading.excepthook = thread_died


def digits(v):
    """0~9 로만 된 글자인지. str.isdigit() 은 '²' · '٣' 같은 글자도 숫자로 보는데 int() 는 '²' 에서 오류"""
    return isinstance(v, str) and v.isascii() and v.isdigit()


def prune_logs():
    for f in glob.glob(os.path.join(LOG_DIR, "*.log")):  # chitube-* (일반) · stall-* (멈춤 순간 기록)
        if os.path.getmtime(f) < time.time() - LOG_DAYS * 86400:
            os.remove(f)


def paused():
    return STATE["paused_until"] > time.time()


def cooldown(reason):
    mins = int(settings()["bot_cooldown_min"])
    STATE["paused_until"] = time.time() + mins * 60
    STATE["pause_reason"] = reason[:300]
    log(f"유튜브 차단 신호 감지 → {mins}분간 다운로드/확인 일시정지")


def done_today():  # 유튜브만 (하루 한도는 유튜브 봇 차단용 — 치지직은 세지 않음)
    return q("SELECT COUNT(*) n FROM jobs WHERE status='done' AND finished > ? AND url NOT LIKE '%chzzk.naver.com%'",
             (time.time() - 86400,))[0]["n"]


def resolve(s, *layers):
    """기본 설정 위에 채널별 → 영상별 설정(해상도 · 저장 폴더)을 덮어씀. 빈 값은 건너뜀"""
    s = dict(s)
    for layer in layers:
        s.update({k: v for k, v in layer.items() if k in OVERRIDES and v not in (None, "")})
    return s


def job_settings(job):
    """공통 설정 → 플랫폼 기본값 → 채널(구독)별 → 영상별 순으로 덮어씀"""
    s, p = settings(), platform_of(job["url"])
    subs = q("SELECT max_height, folder FROM subs WHERE id=?", (job["sub_id"],)) if job["sub_id"] else []
    return resolve(s, {k: s[f"{p}_{k}"] for k in OVERRIDES}, *subs, json.loads(job["opts"] or "{}"))


def platform_of(url):
    return "chzzk" if "chzzk.naver.com" in (url or "") else "youtube"


def safe_dir(rel):
    """'/' 로 시작하면 서버 절대 경로 (/volume1/video → 컨테이너의 /host/volume1/video), 아니면 다운로드 폴더 아래"""
    rel = (rel or "").strip()
    base = os.path.normpath(HOST if rel.startswith("/") else OUT)  # DOWNLOAD_DIR=/downloads/ 처럼 끝에 / 가 있어도 (예전엔 모든 경로가 '잘못된 경로')
    if rel.startswith("/") and not os.path.isdir(HOST):
        raise ValueError("절대 경로를 쓰려면 docker-compose.yml 에 서버 루트 연결(- /:/host)이 필요합니다")
    p = os.path.normpath(os.path.join(base, rel.lstrip("/")))
    if os.path.commonpath([p, base]) != base:  # ../ 로 빠져나가기 방지
        raise ValueError("잘못된 경로입니다")
    return p


def cookie_file(url):
    """그 플랫폼의 로그인 쿠키 파일 (없으면 예전 공용 cookies.txt)"""
    return next((f for f in (COOKIE_FILES[platform_of(url)], COOKIES) if os.path.exists(f)), None)


def clean_opts(body):
    o = {k: str(getattr(body, k) or "").strip() for k in OVERRIDES}
    if o["max_height"] and (why := bad_setting("max_height", o["max_height"])):  # 예전엔 글자가 들어가면 그 영상 · 그 채널의 모든 영상이 받을 때 오류
        raise HTTPException(400, f"해상도: {why}")
    try:
        safe_dir(o["folder"])
    except ValueError as e:
        raise HTTPException(400, str(e))
    return o


def clean_sub(body):
    kinds = ",".join(k for k in KINDS if k in body.kinds.split(",")) or "videos"
    iv = body.interval_min.strip()
    if iv and (not digits(iv) or int(iv) < MIN_INTERVAL):
        raise HTTPException(400, f"확인 주기는 {MIN_INTERVAL}분 이상이어야 합니다")
    mm = body.min_min.strip()
    if mm and not digits(mm):
        raise HTTPException(400, "최소 길이는 분 단위 숫자로 적어 주세요")
    return kinds, iv, (body.title_inc.strip(), body.title_exc.strip(), mm)


def sub_match(f, e):
    """구독 필터: 제목에 포함 단어(쉼표 구분, 하나라도) 있고, 제외 단어는 없고, 길이가 최소 길이(분) 이상인 영상만.
    길이를 모르는 영상(생방송 등)은 길이 조건 통과"""
    t = (e.get("title") or "").lower()
    words = lambda k: [w.strip().lower() for w in (f[k] or "").split(",") if w.strip()]
    inc, exc = words("title_inc"), words("title_exc")
    return ((not inc or any(w in t for w in inc)) and not any(w in t for w in exc)
            and not (f["min_min"] and e.get("duration") and e["duration"] < int(f["min_min"]) * 60))


def base_opts(s, url=""):
    o = {"quiet": True, "no_warnings": True, "noprogress": True, "sleep_interval_requests": float(s["sleep_requests"]),
         # ? : * | " < > 와 끝의 점·공백을 안전한 글자로 → NAS 공유 폴더(SMB)·exFAT·NTFS 에 저장해도 "Invalid argument" 안 남
         "windowsfilenames": True}
    if cf := cookie_file(url):  # 로그인 쿠키 → 멤버십·성인 영상
        # yt-dlp 는 끝날 때 갖고 있던 쿠키를 그 파일에 다시 씀 → 진행 중이던 작업이 다시 로그인한 새 쿠키를
        # 옛 쿠키로 덮어쓰고, 여러 작업이 동시에 쓰면 파일이 꼬임. 스레드마다 복사본을 주고 원본은 로그인할 때만 바뀜
        tmp = f"/tmp/cookies-{threading.get_ident()}.txt"
        with open(cf, "rb") as src, open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as dst:  # 복사본도 처음부터 소유자만
            shutil.copyfileobj(src, dst)
        o["cookiefile"] = tmp
    if s["rate_limit"]:
        o["ratelimit"] = yt_dlp.utils.parse_bytes(s["rate_limit"])
    return o


def channel_base(url):
    m = CHANNEL_RE.match(url.strip())
    return m.group(1) if m else None


def normalize(url):
    url = url.strip()
    # 채널 기본 URL은 탭(동영상/Shorts/라이브)이 중첩 목록으로 나오므로 '동영상' 탭으로 고정
    if re.match(r"^https?://(www\.|m\.)?youtube\.com/(@[^/?]+|channel/[^/?]+|c/[^/?]+)/?$", url):
        url = url.rstrip("/") + "/videos"
    return url


def sub_urls(sub):
    m = CHZZK_CH_RE.match(sub["url"].strip())
    if m:  # 치지직: 다시보기(videos) / 생방송(streams). 숏츠 없음
        return [f"https://chzzk.naver.com/{m.group(1)}" + ("/live" if k == "streams" else "")
                for k in (sub["kinds"] or "videos").split(",") if k != "shorts"]
    b = channel_base(sub["url"])
    return [f"{b}/{k}" for k in (sub["kinds"] or "videos").split(",")] if b else [sub["url"]]


def next_check(sub, s):
    return sub["last_checked"] + max(MIN_INTERVAL, int(sub["interval_min"] or s["check_interval_min"])) * 60


def list_entries(url, limit=None):
    """URL(채널 탭/재생목록/영상) → (최신순 영상 목록, 이름, 종류). 예정된 라이브는 시작 후 다음 확인 때."""
    if CHZZK_CH_RE.match(url.strip()):  # 치지직 채널/생방송 주소는 yt-dlp 가 목록을 못 만들어 공개 API 로
        entries, name, kind = chzzk_entries(url, limit)
        note_titles(entries)
        return entries, name, kind
    # noplaylist: "watch?v=영상&list=재생목록" 은 영상 하나만 (믹스 재생목록이면 수백 개가 들어감). 재생목록 주소는 그대로 목록
    # lang=ko: yt-dlp 기본은 영어(hl=en)로 요청해서 목록 제목이 영어 번역으로 옴 (받은 파일은 원래 제목).
    # 목록에만 적용 — 영상 받기에 쓰면 날짜 등 일부 정보 추출이 틀릴 수 있다고 yt-dlp 가 경고함
    o = base_opts(settings(), url) | {"extract_flat": "in_playlist", "noplaylist": True,
                                      "extractor_args": {"youtube": {"lang": ["ko"]}}}
    if limit:
        o["playlistend"] = limit
    url = normalize(url)
    kind = "shorts" if "/shorts" in url else "streams" if re.search(r"/(streams|live)\b", url) else "videos"
    with yt_dlp.YoutubeDL(o) as y:
        info = y.extract_info(url, download=False)
    # 목록(재생목록 · 채널 탭)이면 그 항목들, 영상 하나면 그 영상. 빈 목록을 '영상 하나'로 보면 안 됨
    # (예전엔 영상이 0개인 재생목록 · 탭이면 목록 자체가 영상 한 개로 들어가, 받을 때 그 목록 전체를 한 작업으로 받으려 했음)
    found = info["entries"] if info.get("entries") is not None else [info]
    entries = [e for e in found if e and e.get("id") and e.get("live_status") != "is_upcoming"]
    note_titles(entries)
    return entries, info.get("channel") or info.get("uploader") or info.get("title"), kind


def note_titles(entries):
    """목록에서 본 제목이 지난번 목록과 다르면 기록 (올린 사람이 제목을 바꿈). 목록 제목끼리만 견줌 — 받은 영상의 제목은 원래 언어,
    목록은 한국어 번역(lang=ko)일 수 있어 둘을 견주면 안 바뀌었는데도 바뀐 것으로 보임. 처음 본 제목은 기준으로만 저장"""
    try:
        titled = {e["id"]: e["title"] for e in entries if isinstance(e.get("title"), str) and e["title"].strip()}
        ids, now = list(titled), time.time()
        for i in range(0, len(ids), 500):
            part = ids[i:i + 500]
            for r in q(f"SELECT video_id, list_title FROM jobs WHERE video_id IN ({','.join('?' * len(part))})", part):
                new = titled[r["video_id"]]
                if r["list_title"] == new:
                    continue
                if r["list_title"] is not None:
                    q("INSERT INTO history(video_id, t, kind, old, new) VALUES(?,?,?,?,?)", (r["video_id"], now, "title", r["list_title"], new))
                q("UPDATE jobs SET list_title=? WHERE video_id=?", (new, r["video_id"]))
    except Exception as e:  # 기록은 덤 — 실패해도 구독 확인은 그대로
        log(f"제목 바뀜 기록 실패: {str(e)[:100]}")


def add_entries(entries, kind, sub_id=None, opts=None, filt=True, skip_removed=True):
    """skip_removed: 사용자가 지운 영상은 건너뜀 — 자동 확인(정기 구독 확인 · 점검)에만. 사용자가 직접 누른 '기존 영상 전부 받기'
    · 새 구독 첫 확인 · '지금 확인'은 False (예전 1.7.1~1.7.2 는 이때도 건너뛰어, 한 번 받았다 지운 채널은 다시 받을 수 없었음)"""
    added = 0
    if sub_id and skip_removed:  # 사용자가 지운 영상은 자동 확인으로 다시 받지 않음 (예전엔 채널 최신 목록에 있으면 지워도 또 받았음)
        gone = {r["video_id"] for r in q(f"SELECT video_id FROM removed WHERE video_id IN ({','.join('?' * len(entries)) or 'NULL'})",
                                         [e["id"] for e in entries])}
        entries = [e for e in entries if e["id"] not in gone]
    else:  # 주소를 넣어 직접 받거나 사용자가 직접 '받기'를 누르면 그 영상은 다시 받는 것으로
        for e in entries:
            q("DELETE FROM removed WHERE video_id=?", (e["id"],))
            if not sub_id:  # 취소했거나 실패한 영상의 주소를 다시 넣음 → 다시 받기 (예전엔 '이미 목록에 있음'이라며 아무 일도 안 했음)
                added += len(q("UPDATE jobs SET status='queued', progress=0, error=NULL, retry_at=NULL, retries=0, opts=? "
                               "WHERE video_id=? AND status IN ('error','cancelled') RETURNING id", (json.dumps(opts or {}), e["id"])))
    if f := filt and sub_id and q("SELECT title_inc, title_exc, min_min FROM subs WHERE id=?", (sub_id,)):
        entries = [e for e in entries if sub_match(f[0], e)]
    now = time.time()
    for e in entries:
        # 이미 수동으로 받은 영상이면 구독에 연결만. 새로 넣은 것만 셈 (created 가 지금인 것)
        # — 예전엔 연결만 한 것도 '새 영상'으로 세어, 구독을 다시 만들면 이미 녹화한 방송인데 "방송 시작 → 녹화"라고 기록됐음
        added += sum(r["created"] == now for r in q(
            """INSERT INTO jobs(video_id,url,title,sub_id,opts,kind,live,thumb,created,live_open,list_title) VALUES(?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(video_id) DO UPDATE SET sub_id=excluded.sub_id, kind=excluded.kind
               WHERE jobs.sub_id IS NULL AND excluded.sub_id IS NOT NULL RETURNING created""",
            (e["id"], e.get("webpage_url") or e.get("url"), e.get("title"), sub_id, json.dumps(opts or {}),
             kind, int(e.get("live_status") == "is_live"), thumb_of(e), now, e.get("open_date"), e.get("title"))))
    return added


def thumb_of(e):
    """영상 정보 → 썸네일 주소. 채널 · 재생목록에서 온 항목은 'thumbnail' 없이 'thumbnails' 목록만 있음 (뒤쪽이 큰 그림)
    (예전엔 'thumbnail' 만 봐서 구독 · 목록으로 넣은 영상은 받는 동안 썸네일이 비어 보였음)"""
    url = e.get("thumbnail") or next((t["url"] for t in reversed(e.get("thumbnails") or []) if t.get("url")), None)
    return url if isinstance(url, str) and url.startswith("http") else None


def enqueue(url, sub_id=None, limit=None, opts=None, skip_removed=True):
    entries, name, kind = list_entries(url, limit)
    return add_entries(entries, kind, sub_id, opts, skip_removed=skip_removed), name


def load_jar(path):
    jar = YoutubeDLCookieJar(path)  # yt-dlp 와 같은 방식으로 읽음 (#HttpOnly_ 줄 등)
    jar.load(ignore_discard=True, ignore_expires=True)
    return jar


def chzzk_api(path):
    """치지직 API (채널 목록·생방송 상태는 yt-dlp 가 지원하지 않아 직접 조회). 로그인 쿠키가 있으면 같이 보냄 (성인 방송 등)"""
    headers = {"User-Agent": "Mozilla/5.0"}
    if cf := cookie_file("chzzk.naver.com"):
        headers["Cookie"] = "; ".join(f"{c.name}={c.value}" for c in load_jar(cf) if c.domain.lstrip(".").endswith("naver.com"))
    url = path if path.startswith("http") else "https://api.chzzk.naver.com/service" + path
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=15) as r:
        return json.load(r)["content"]


def chzzk_channel(cid):
    """채널 정보. 없는 채널이면 치지직은 오류 대신 이름이 '(알 수 없음)'이고 번호가 빈 응답을 줌 → 오류로
    (예전엔 없는 채널 주소로도 '(알 수 없음)' 구독이 만들어졌고, 받기에 넣으면 '이미 목록에 있는 영상'이라고 했음)"""
    ch = chzzk_api(f"/v1/channels/{cid}") or {}
    if not ch.get("channelId"):
        raise yt_dlp.utils.DownloadError("치지직 채널을 찾지 못했습니다 (주소를 확인해 주세요)")
    return ch


def chzzk_live(cid):
    """지금 방송 중이면 [방송] 아니면 []. 생방송은 yt-dlp ID 가 채널 ID 라 방송마다 같음 → 방송 ID 로 구분해야 다음 방송도 녹화됨"""
    live = chzzk_api(f"/v3/channels/{cid}/live-detail") or {}
    if live.get("status") != "OPEN":
        return []
    return [{"id": f"chzzk-live-{live['liveId']}", "url": f"https://chzzk.naver.com/live/{cid}",
             "title": live.get("liveTitle"), "live_status": "is_live", "open_date": live.get("openDate"),
             "thumbnail": (live.get("liveImageUrl") or "").replace("{type}", "480") or None}]


def chzzk_entries(url, limit=None):
    """치지직 채널 주소 → (영상 목록, 채널명, 종류). 주소에 '/live' 가 있으면 지금 방송, 없으면 최신 다시보기."""
    cid = CHZZK_CH_RE.match(url.strip()).group(1)
    name = chzzk_channel(cid)["channelName"]
    if "/live" in url:
        # 정기 확인 · 점검(limit 있음): 이미 녹화 중이면 새 녹화를 만들지 않음 (10초 감시와 같은 규칙).
        # 예전엔 방송 중 방송 ID 가 바뀐 뒤 정기 확인 · 점검이 돌면 같은 방송을 하나 더 녹화했음
        entries = [] if limit is not None and recording(cid) else chzzk_live(cid)
        if not entries and limit is None:  # 바로 다운로드에서 넣은 경우만 알려줌 (구독 확인 땐 조용히 넘어감)
            raise yt_dlp.utils.DownloadError(f"치지직 {name}: 지금 방송 중이 아닙니다")
        return entries, name, "streams"
    vods, page, pages = [], 0, 1  # 한 번에 최대 50개 → limit 없으면(기존 영상 전부) 마지막 페이지까지
    while page < pages and (limit is None or len(vods) < limit):
        c = chzzk_api(f"/v1/channels/{cid}/videos?sortType=LATEST&pagingType=PAGE&page={page}&size={min(limit or 50, 50)}")
        vods, page, pages = vods + c["data"], page + 1, c.get("totalPages") or 1
    vods = [v for v in vods[:limit] if not recorded_replay(cid, v)]
    return [{"id": str(v["videoNo"]), "url": f"https://chzzk.naver.com/video/{v['videoNo']}",
             "title": v.get("videoTitle"), "thumbnail": v.get("thumbnailImageUrl"), "duration": v.get("duration"),
             "open_date": GAP_OPEN.get(str(v["videoNo"]))} for v in vods], name, "videos"


# 녹화가 끊겼던 방송: 끊긴 시각이 있거나, 이어서 녹화한 조각(-p2…)이 있거나, 조각을 합친 녹화
CUT_SQL = "(cut IS NOT NULL OR video_id LIKE 'chzzk-live-%-p%' OR COALESCE(json_extract(meta, '$.merged'), 1) > 1)"
GAP_OPEN = {}  # 빈 곳을 메우려고 받는 다시보기 번호 → 그 방송 시작 시각 (다시보기 작업의 live_open 으로 저장)
OPEN_OF = {}  # 다시보기 번호 → 그 방송 시작 시각 (바뀌지 않는 값이라 기억 → 확인할 때마다 API 를 부르지 않음)
REPLAY_SEEN = {}  # 다시보기 번호 → 마지막으로 알린 판단 (같은 안내를 확인 때마다 로그에 또 남기지 않게)


def replay_open(no):
    if no not in OPEN_OF:
        OPEN_OF[no] = chzzk_api(f"/v3/videos/{no}").get("liveOpenDate")
    return OPEN_OF[no]


def replay_note(no, skip, msg):
    if REPLAY_SEEN.get(no) != skip:
        REPLAY_SEEN[no] = skip
        log(msg)


def recorded_replay(cid, v):
    """생방송 녹화로 이미 받은 방송의 다시보기면 True. 다시보기 상세의 liveOpenDate == 녹화 때 저장한 방송 시작 시각(openDate).
    판단은 매번 지금 기록으로 (예전엔 '건너뜀'을 기억해서, 그 뒤 녹화를 지워도 재시작 전까지 다시보기를 계속 건너뛰었음)"""
    no = str(v["videoNo"])
    if v.get("videoType") != "REPLAY" or q("SELECT 1 FROM jobs WHERE video_id=?", (no,)):
        return False
    live_url = f"https://chzzk.naver.com/live/{cid}"
    if not q("SELECT 1 FROM jobs WHERE url=? AND live_open IS NOT NULL LIMIT 1", (live_url,)):
        return False  # 이 채널 녹화가 없으면 상세 조회 안 함
    try:
        opened = replay_open(no)
    except Exception:
        return False
    rec = q(f"SELECT filepath, meta, status, {CUT_SQL} AS cut FROM jobs WHERE url=? AND live_open=? AND status IN ('done','queued','downloading')", (live_url, opened))
    if any(r["status"] != "done" for r in rec):  # 녹화 · 저장이 아직 안 끝남 → 이번엔 받지 않고 다음 확인 때 다시 판단
        return True
    if not rec:
        return False
    if any(r["cut"] for r in rec) and settings()["gap_fill"] == "1":  # 녹화가 끊겼던 방송 → 다시보기로 빈 곳 메움
        GAP_OPEN[no] = opened
        replay_note(no, False, f"녹화가 끊겼던 방송이라 다시보기도 받아 빈 곳을 메움: {v.get('videoTitle')}")
        return False
    # 녹화가 방송 전체를 담았을 때만 건너뜀. 늦게 발견했거나 끊겨서 빠진 구간이 있으면(다시보기의 90% 미만) 다시보기도 받음
    got = sum(json.loads(r["meta"] or "{}").get("duration") or (probe_duration(r["filepath"]) if r["filepath"] and os.path.isfile(r["filepath"]) else 0)
              for r in rec)
    skip = not v.get("duration") or got >= v["duration"] * 0.9
    replay_note(no, skip, f"생방송 녹화로 받은 방송이라 다시보기는 건너뜀: {v.get('videoTitle')}" if skip else
                f"녹화가 방송 일부만 담고 있어 다시보기도 받음 ({int(got // 60)}분 / {v['duration'] // 60}분): {v.get('videoTitle')}")
    return skip


def show_dir(video_path):
    """영상 파일 → 채널(쇼) 폴더 = 포스터·tvshow.nfo 위치. 영상별 폴더를 쓰면 한 단계 더 위."""
    d = os.path.dirname(video_path)
    if not os.path.basename(d).startswith("Season "):
        d = os.path.dirname(d)
    return os.path.dirname(d)


def host_env(proc="/proc/version"):
    """실행 환경 → (종류, 화면에 보일 이름). 컨테이너 안에서 서버 전체(/host)와 커널 정보로 구분
    (윈도우 Docker Desktop 은 WSL2 커널, 맥은 리눅스 가상 머신 안에 맥의 /Users 가 보임, 시놀로지는 전용 설정 파일)"""
    try:
        kernel = open(proc).read().lower()
    except OSError:
        kernel = ""
    if "microsoft" in kernel:
        return "windows", "윈도우 (Docker Desktop)"
    if os.path.isdir(os.path.join(HOST, "Users")):
        return "mac", "맥 (Docker 가상 머신)"
    if any(os.path.exists(os.path.join(HOST, f)) for f in ("etc/synoinfo.conf", "etc.defaults/VERSION")):
        return "synology", "시놀로지 DSM"
    try:
        name = re.search(r'PRETTY_NAME="?([^"\n]+)', open(os.path.join(HOST, "etc/os-release")).read()).group(1)
    except (OSError, AttributeError):
        name = ""
    return "linux", f"리눅스 · {name}" if name else "리눅스"


def tune_defaults():
    """작은 NAS(메모리 4GB 미만 · 코어 2개 이하)는 치지직 동시 받기 · 녹화 기본값을 줄임 (메모리 · CPU 부족으로 녹화가 끊기지 않게).
    기본값(DEFAULTS)만 바꿔서, 설정 화면에서 직접 저장한 값이 있으면 그 값이 우선"""
    try:
        with open("/proc/meminfo") as f:
            mem = int(f.readline().split()[1]) / 2**20  # MemTotal (GB)
    except (OSError, ValueError, IndexError):
        mem = 8
    if mem < 4 or (os.cpu_count() or 1) <= 2:
        DEFAULTS.update(chzzk_concurrency="1", chzzk_live_concurrency="3")
        log("작은 서버 → 기본 설정: 치지직 동시 받기 1개 · 동시 녹화 3개 (직접 저장한 설정이 우선)")


def episode_code(season_dir, upload_date, vid):
    """s{연도}e{월일}{순번 01~99}. 같은 영상을 다시 받으면 기존 번호 유지, 아니면 그날 비어 있는 첫 순번.
    ponytail: 같은 채널·같은 날 영상을 동시에 받으면 순번이 겹칠 수 있음 (동시 다운로드 1개 권장이라 둠)"""
    prefix = f"s{upload_date[:4]}e{upload_date[4:]}"
    used = set()
    for f in glob.glob(os.path.join(glob.escape(season_dir), f"* - {prefix}?? - *")):
        m = re.search(rf"{prefix}\d\d", os.path.basename(f))
        if not m:  # ?? 에 숫자 아닌 글자가 들어간 다른 파일
            continue
        if f"[{vid}]" in f:
            return m.group()
        used.add(m.group())
    return next(c for c in (f"{prefix}{i:02d}" for i in range(1, 100)) if c not in used)


def ensure_poster(video_path, info, sub_id):
    """Plex 쇼 포스터: 채널 폴더(채널/Season/영상)에 poster.jpg 가 없으면 채널 프로필 사진 저장 (채널당 한 번)"""
    poster = os.path.join(show_dir(video_path), "poster.jpg")
    if os.path.exists(poster):
        return
    url = next(iter(q("SELECT avatar FROM subs WHERE id=?", (sub_id,))), {}).get("avatar") if sub_id else None
    if not url and "chzzk" in (info.get("extractor_key") or "").lower() and info.get("channel_id"):
        url = chzzk_api(f"/v1/channels/{info['channel_id']}").get("channelImageUrl")
    elif not url and info.get("channel_url"):  # 수동 다운로드: 채널 정보를 한 번 조회
        with yt_dlp.YoutubeDL(base_opts(settings(), info["channel_url"]) | {"extract_flat": "in_playlist", "playlistend": 1}) as y:
            url = avatar_of(y.extract_info(info["channel_url"] + "/videos", download=False))
    if url and url.startswith("https://"):  # (주소는 밖에서 온 값 · 백업 파일로도 들어옴 → 서버 안 파일 경로 등은 ffmpeg 에 넘기지 않음) webp 등으로 올 수 있어 ffmpeg 로 jpg 변환. "=s0"(원본 크기)는 너무 커서 ffmpeg 가 죽음 → 1000px 로 요청
        url = re.sub(r"=s\d+[^/]*$", "=s1000", url)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-protocol_whitelist", "https,tls,tcp,crypto", "-i", url, "-frames:v", "1", poster],  # https 로만 (주소가 다른 방식으로 넘겨도 안 따라감)
                       timeout=60, check=True, capture_output=True)


def subtitle_langs(raw, mode):
    """받을 자막 언어. 직접 올린 자막은 전부, 자동 생성은 원래 언어 하나만
    (자동 번역까지 받으면 영상 하나에 100개 넘는 파일·요청 → 봇 차단 위험)."""
    if mode == "off":
        return []
    langs = [k for k in raw.get("subtitles") or {} if k != "live_chat"]
    auto = raw.get("automatic_captions") or {}
    if mode == "all":  # 자동 생성 원어 자막도 (직접 만든 자막과 같은 언어면 생략)
        orig = [k for k in auto if k.endswith("-orig")] or ([raw["language"]] if raw.get("language") in auto else [])
        langs += [k for k in orig if k.removesuffix("-orig") not in langs]
    return langs


def write_nfo(video_path, meta, title, vid):
    """Jellyfin/Kodi/Emby 용 메타데이터 (Plex 는 .nfo 를 안 읽고 mp4 안의 태그를 읽음).
    영상마다 "영상이름.nfo", 채널 폴더에 tvshow.nfo"""
    base = os.path.splitext(video_path)[0]
    # 파일명은 s{연도}e{월일}{순번} (예: s2015e071501). Plex 가 파일명에서 읽는 번호(int(071501)=71501)와
    # 맞춰야 Jellyfin/Plex 가 같은 에피소드로 인식하고, 같은 연도 다른 날끼리 번호가 안 겹친다
    name = os.path.basename(base)
    m = re.search(r" - s(\d{4})e(\d{6}) - ", name)
    if m:
        season, episode = int(m.group(1)), int(m.group(2))
    else:  # 구버전 파일명(시즌/에피소드 없음) → 날짜로 역산. 그날 영상 목록에서 몇 번째인지 순번으로 쓴다
        d = re.search(r"(\d{4})-(\d{2})-(\d{2})", name)
        if d:
            season = int(d.group(1))
            day = "-".join(d.groups())
            # 영상 파일만 센다 (.nfo/.jpg 를 세면 재실행할 때마다 번호가 달라진다)
            vids = sorted(f for f in os.listdir(os.path.dirname(video_path))
                          if day in f and f.rsplit(".", 1)[-1].lower() in ("mp4", "mkv", "webm", "mov"))
            episode = (vids.index(os.path.basename(video_path)) + 1) if os.path.basename(video_path) in vids else 1
        else:
            season = episode = None
    ud = meta.get("upload_date") or ""
    aired = f"{ud[:4]}-{ud[4:6]}-{ud[6:]}" if len(ud) == 8 else None
    channel = meta.get("channel") or meta.get("uploader")

    def save(root, fields, path):
        for k, v in fields:
            if v:
                ET.SubElement(root, k).text = str(v)
        ET.SubElement(root, "uniqueid", type="youtube", default="true").text = vid if root.tag != "tvshow" else channel
        ET.indent(root)
        ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)

    save(ET.Element("episodedetails"),
         (("title", title), ("showtitle", channel), ("season", season), ("episode", episode),
          ("aired", aired), ("premiered", aired), ("plot", meta.get("description")),
          ("runtime", meta.get("duration") and round(meta["duration"] / 60)), ("studio", "YouTube"),
          ("thumb", os.path.basename(base) + ".jpg")), base + ".nfo")
    show = os.path.join(show_dir(video_path), "tvshow.nfo")
    if channel and not os.path.exists(show):
        save(ET.Element("tvshow"), (("title", channel), ("studio", "YouTube"), ("thumb", "poster.jpg")), show)


def backfill_nfo():
    """이전 버전에서 받은 영상에도 nfo 생성 (DB 정보만 사용, 유튜브 요청 없음)"""
    n = 0
    for j in q("SELECT video_id, url, title, filepath, meta FROM jobs WHERE status='done'"):
        if platform_of(j["url"]) == "youtube" and j["filepath"] and os.path.exists(j["filepath"]) and not os.path.exists(os.path.splitext(j["filepath"])[0] + ".nfo"):
            try:
                write_nfo(j["filepath"], json.loads(j["meta"] or "{}"), j["title"], j["video_id"])
                n += 1
            except (OSError, ValueError) as e:  # 기록 하나가 깨져 있어도 나머지 영상은 계속
                log(f"nfo 생성 실패: {j['title']} — {e}")
    if n:
        log(f"기존 영상 nfo {n}개 생성 (Jellyfin/Kodi 용)")


def avatar_of(info):
    thumbs = info.get("thumbnails") or []
    return next((t["url"] for t in thumbs if "avatar" in (t.get("id") or "")), thumbs[-1]["url"] if thumbs else None)


def run_ffmpeg(cmd, duration, jid):
    """진행률을 LIVE 에 표시하며 실행. 성공이면 None, 실패면 오류 메시지"""
    # 오류 출력은 파일로: 파이프로 받으면 깨진 녹화본처럼 오류가 많을 때 파이프가 꽉 차 ffmpeg 와 서로 기다리며 영원히 멈췄음
    with tempfile.TemporaryFile() as ef:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=ef, text=True)
        # 취소는 따로 감시 (예전엔 출력 줄이 올 때만 봐서, ffmpeg 가 멈춰 출력이 없으면 취소가 안 먹고 그대로 멈춰 있었음)
        threading.Thread(target=kill_on_cancel, args=(p, jid), daemon=True).start()
        for line in p.stdout:
            if line.startswith("out_time_us=") and duration:
                v = line.split("=", 1)[1].strip()
                if v.isdigit():
                    LIVE[jid] = {"status": "saving", "progress": min(int(v) / 1e6 / duration * 100, 100)}
        if p.wait() == 0:
            return None
        ef.seek(0)
        return ef.read().decode(errors="replace")[-3000:]


def kill_on_cancel(p, jid):
    while p.poll() is None:
        if jid in CANCEL:
            p.kill()
        time.sleep(0.5)


def remux(src, duration, jid, tags=None):
    """녹화 파일(MPEG-TS) → 재생 잘 되는 mp4 로 옮겨 담기만 (영상 · 소리는 그대로 복사, 다시 압축하지 않음) → 결과 경로.
    tags = 파일에 넣을 제목 · 날짜 등 (녹화본에는 태그가 없음)"""
    base = os.path.splitext(src)[0]
    tmp, dst = base + ".saving.mp4", base + ".mp4"
    LIVE[jid] = {"status": "saving", "progress": 0}
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", src, "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy",
           *(["-tag:v", "hvc1"] if video_codec(src) == "hevc" else []),  # Apple/Plex 다이렉트 재생용
           "-map_metadata", "0", *[a for k, v in (tags or {}).items() if v for a in ("-metadata", f"{k}={v}")],
           "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", tmp]
    err = run_ffmpeg(cmd, duration, jid)
    if err is not None:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise RuntimeError("mp4 로 저장 실패 (녹화 파일은 그대로): " + err[-300:])
    os.replace(tmp, dst)
    if src != dst:
        os.remove(src)
    return dst


def rate(hist, now, got, window=6):
    """최근 window 초 동안의 평균 속도(바이트/초). hist = (시각, 그때까지 받은 양) 기록, 1초가 안 쌓였으면 None.
    yt-dlp 가 알려 주는 속도는 '그 파일을 받기 시작한 뒤 평균'이라, 중간에 느려지거나 빨라져도 숫자가 거의 안 바뀜"""
    hist.append((now, got))
    while len(hist) > 2 and now - hist[1][0] >= window:
        hist.popleft()
    dt = now - hist[0][0]
    return max(got - hist[0][1], 0) / dt if dt >= 1 else None


def nearest_height(h, formats):
    """고른 최대 해상도 h 에 맞는 화질이 그 절반도 안 되면(또는 없으면) 바로 위 화질의 높이, 아니면 h 그대로.
    높이 = 짧은 변 (세로 영상도 같은 기준)"""
    hs = sorted({min(f["width"], f["height"]) for f in formats or [] if f.get("width") and f.get("height") and f.get("vcodec") != "none"})
    below, above = [x for x in hs if x <= h], [x for x in hs if x > h]
    return above[0] if above and (not below or below[-1] * 2 < h) else h


REC_END = {}  # 생방송 주소 → 마지막으로 녹화가 끝난 시각 (이어서 녹화할 참인지 판단용)
PP_NAME = {"Merger": "영상 · 소리 합치는 중", "Metadata": "제목 · 챕터 넣는 중", "FixupM3u8": "파일 고치는 중",
           "FixupStretched": "파일 고치는 중", "FixupDuplicateMoov": "파일 고치는 중"}  # 다 받은 뒤 오래 걸리는 정리 (큰 파일은 몇 분 ~ 몇십 분)


def run_job(job, s, dl=None):
    jid = job["id"]
    ACTIVE.add(jid)
    CANCEL.discard(jid)  # 예전 취소 요청이 남아 있으면 다시 받기가 바로 취소됐음
    KILLED.discard(jid)  # 지난번 감시자 표시도
    st = "recording" if job["live"] else "downloading"
    LIVE[jid] = {"status": st, "progress": 0, "step": "영상 정보 확인 중"}
    finished = []
    # 진행 표시: plan = 받을 파일(영상 · 소리)마다 크기, got_by = 파일마다 받은 양 → 영상 + 소리를 합친 전체 기준 한 줄로
    # (예전엔 지금 받는 파일 기준이라 영상을 다 받으면 소리에서 0% 부터 다시 올라갔고, 자막 파일의 크기 · 속도가 영상 것처럼 보였음)
    plan, got_by, last, hist, run = {}, {}, {}, collections.deque(), {"n": 0, "speed": None}

    def hook(d):
        if jid in CANCEL or finished:  # 작업 끝난 뒤 남은 다운로드 스레드도 확실히 중단
            raise yt_dlp.utils.DownloadCancelled("사용자가 취소함")
        fid = (d.get("info_dict") or {}).get("format_id")
        if d["status"] == "finished" and fid in plan:  # 이어받기에서 이미 다 받아 둔 파일은 '받는 중' 없이 바로 끝남 → 받은 양에 넣음
            got_by[fid] = plan[fid] = d.get("total_bytes") or d.get("downloaded_bytes") or plan[fid]
        if d["status"] != "downloading":
            return
        if fid is None:  # 자막 파일 (영상 · 소리에는 늘 포맷 ID 가 있음) → 숫자 대신 무엇을 하는지만
            if not got_by:
                LIVE[jid] = {"status": st, "progress": 0, "step": "자막 받는 중"}
            return
        cur, key, now = d.get("downloaded_bytes") or 0, d.get("filename") or fid, time.time()
        if key in last:  # 이번에 받은 만큼만 셈 (이어받기로 이미 있던 양은 속도에 안 넣음)
            run["n"] += max(cur - last[key], 0)
        last[key] = cur
        if not hist or now - hist[-1][0] >= 0.5:  # 콜백은 초당 수십 번 옴 → 0.5초마다만 표본
            run["speed"] = rate(hist, now, run["n"])
        got_by[fid] = cur
        if tot := d.get("total_bytes") or d.get("total_bytes_estimate"):
            plan[fid] = tot  # 미리 알던 크기(어림값일 수 있음)를 실제 크기로
        if fid in plan and all(plan.values()):
            got, total = sum(got_by.get(k, 0) for k in plan), sum(plan.values())
        else:  # 크기를 모르는 파일이 있으면 지금 받는 파일 기준
            got, total = cur, plan.get(fid)
        got, speed = (min(got, total) if total else got), run["speed"]
        LIVE[jid] = {"status": st, "speed": speed, "bytes": got, "total": total or None,
                     "eta": int((total - got) / speed) if total and speed else None,
                     "progress": got / total * 100 if total else 0}

    def pp_hook(d):  # 다 받은 뒤 정리는 진행률이 없음 → 무엇을 하는 중인지 표시 (예전엔 큰 파일이 몇십 분 '다운로드 중'에 아무 표시 없이 멈춰 보였음)
        if d["status"] != "started" or job["live"]:
            return
        inf = d.get("info_dict") or {}
        if d.get("postprocessor") == "FFmpegThumbnailsConvertor" and not plan:  # 받기 직전 단계 (포맷이 정해진 뒤) → 받을 파일 크기
            # 크기를 안 알려 주는 포맷은 비트레이트 × 길이로 어림 (받기 시작하면 실제 크기로 바뀜)
            plan.update({f["format_id"]: f.get("filesize") or f.get("filesize_approx") or int((f.get("tbr") or 0) * (inf.get("duration") or 0) * 125)
                         for f in inf.get("requested_formats") or [inf] if f.get("format_id")})
            if not got_by:
                LIVE[jid] = {"status": st, "progress": 0, "step": "받기 시작하는 중"}
        if what := PP_NAME.get(d.get("postprocessor")):
            LIVE[jid] = {"status": st, "progress": 100, "post": what, "bytes": sum(got_by.values()) or None}

    def fetch(fmt, cookies):
        """fmt = 받을 포맷 고르는 규칙, cookies = 로그인 쿠키 쓸지 (화질이 막혔을 때 다시 시도용)"""
        nonlocal st
        stop = []  # 이번 시도의 진행률 표시 스레드 종료 신호
        for x in (plan, got_by, last, hist):  # 다시 시도면 진행 표시도 처음부터
            x.clear()
        run.update(n=0, speed=None)
        h = int(s["max_height"] or 0)
        cz = platform_of(job["url"]) == "chzzk"
        o = base_opts(s, job["url"]) | {
            "format": fmt,
            "format_sort": [f"res:{h}"] if h else [],  # res = 짧은 변 기준 → 세로 숏츠도 1080 유지
            "merge_output_format": "mp4",  # Plex 는 mp4 안의 제목/설명만 읽음 (mkv 는 "Episode 날짜"로 나옴)
            # 라이브는 발견한 시점부터 녹화. live_from_start 는 24시간 방송이면 수주치를 받으려 해서 사용 안 함
            "paths": {"home": safe_dir(s["folder"])},
            "outtmpl": outtmpl("EP", False, cz),  # 시즌(치지직은 스트리머) 폴더 경로 계산용, 아래에서 최종 이름으로 바꿈
            "writethumbnail": True,
            "postprocessors": [
                {"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"},
                # Plex 는 date 태그를 YYYY-MM-DD 형식일 때만 방송 날짜로 읽음 (yt-dlp 기본은 YYYYMMDD)
                {"key": "MetadataParser", "when": "pre_process",
                 "actions": [(MetadataParserPP.Actions.INTERPRET, "%(upload_date>%Y-%m-%d)s", "%(meta_date)s")]},
            ],
            "progress_hooks": [hook],
            "postprocessor_hooks": [pp_hook],
        }
        if not cookies:
            o.pop("cookiefile", None)
        if (nc := int(s.get("comments") or 0)) and not cz:  # 인기 댓글 N개 (답글 빼고)
            o |= {"getcomments": True, "extractor_args": {"youtube": {"max_comments": [str(nc), str(nc), "0", "0"], "comment_sort": ["top"]}}}
        with yt_dlp.YoutubeDL(o) as y:
            raw = y.extract_info(job["url"], download=False, process=False)
            if raw.get("_type") in ("playlist", "multi_video"):  # 채널 탭 · 재생목록 주소가 영상 한 개로 들어온 것 → 통째로 받지 않음
                raise RuntimeError("영상 하나의 주소가 아닙니다 (채널 · 재생목록은 주소창에 그 주소를 넣어 목록으로 받으세요)")
            if not job.get("thumb") and (th := thumb_of(raw)):  # 예전 버전에서 썸네일 없이 들어간 대기 영상 → 받는 동안에도 보이게
                q("UPDATE jobs SET thumb=? WHERE id=? AND thumb IS NULL", (th, jid))
            if h and (h2 := nearest_height(h, raw.get("formats"))) != h:
                # 고른 해상도 근처 화질이 없는 영상 (치지직 다시보기는 1080 · 720 · 144p 만 있는 경우가 많음 → 360p 를 고르면 144p 로 받아졌음)
                y.params["format_sort"] = [f"res:{h2}"]
                log(f"{h}p 근처 화질이 없어 가장 가까운 {h2}p 로 받음: {job['title']}")
            raw["id"] = job["video_id"]  # 치지직 생방송은 id 가 채널 ID 라 방송마다 같음 → 작업 ID 로 고정 (유튜브는 원래 같음)
            if not raw.get("upload_date"):  # 치지직은 업로드일이 없음 → yt-dlp 가 처리 후 채우는 방식과 똑같이 timestamp 의 UTC 날짜
                ts = raw.get("timestamp")    # (치지직 시각은 한국시간이 UTC 로 해석돼 있어 UTC 날짜 = 실제 한국 날짜)
                raw["upload_date"] = (datetime.fromtimestamp(ts, timezone.utc) if ts else datetime.now()).strftime("%Y%m%d")
            is_live = raw.get("is_live") or raw.get("live_status") == "is_live"
            if cz:  # 치지직 생방송 조각(.m4v)은 실제 형식(fMP4)과 확장자가 달라 ffmpeg 가 거부함
                # 다시보기: 네이버 CDN 이 연결 하나당 속도를 제한(실측 1~2.5MB/s) → mp4 는 aria2c 로, 조각(HLS)은 동시에 여러 갈래로
                y.params.update(external_downloader={"http": "aria2c"}, concurrent_fragment_downloads=CHZZK_CONNS,
                                external_downloader_args={"ffmpeg_i": ["-extension_picky", "0"],
                                                          "aria2c": [f"-x{CHZZK_CONNS}", f"-s{CHZZK_CONNS}", "-k1M",
                                                                     "--file-allocation=none",
                                                                     "--auto-save-interval=1"]})  # 진행 기록(.aria2) 1초마다 → 화면 속도 표시용
            # 파일·폴더 이름용 제목/채널명 (이모지 제거). 실제 제목(메타데이터·nfo·화면)은 이모지 그대로.
            # 생방송은 yt-dlp 처럼 녹화 시작 시각을 붙여 방송마다 이름이 겹치지 않게
            raw["fname_title"] = plain_name(raw.get("title")) + (datetime.now().strftime(" %Y-%m-%d %H_%M") if is_live else "")
            raw["fname_channel"] = plain_name(raw.get("channel") or raw.get("uploader"))
            base_vid, part = part_of(job["video_id"])
            if is_live and cz and part > 1:  # 이어서 녹화한 파일은 1번째 파일과 같은 폴더 · 같은 이름 (방송 중 제목이 바뀌어도)
                first = (q("SELECT filepath FROM jobs WHERE video_id=?", (base_vid,)) or [{}])[0].get("filepath") or next(
                    (f for f in glob.glob(os.path.join(glob.escape(safe_dir(s["folder"])), "**", f"*{glob.escape(f'[{base_vid}]')}*"), recursive=True)
                     if os.path.isfile(f)), None)  # 1번째 조각을 아직 저장 중일 수 있음 → 녹화 파일로
                if m := re.match(r"(\d{4})-(\d\d)-(\d\d) - (.+) \[", os.path.basename(first or "")):
                    raw["upload_date"], raw["fname_title"] = "".join(m.groups()[:3]), m.group(4)
            season_dir = os.path.dirname(y.prepare_filename(raw))  # 치지직은 스트리머 폴더
            ep = "" if cz else episode_code(season_dir, raw["upload_date"], job["video_id"])
            y.params["outtmpl"]["default"] = outtmpl(ep, s["video_folder"] == "1", cz)
            langs = [] if is_live else subtitle_langs(raw, s["subtitles"])
            if langs:  # 형식(vtt 등) 상관없이 받아서 Plex/Jellyfin 이 읽는 srt 로 변환 → "영상이름.ko.srt"
                y.params.update(writesubtitles=True, writeautomaticsub=True, subtitleslangs=langs,
                                subtitlesformat="srt/vtt/ass/best",
                                sleep_interval_subtitles=int(float(s["sleep_requests"])) + 1)  # 자막 요청 사이 대기
                y.add_post_processor(FFmpegSubtitlesConvertorPP(y, format="srt"), when="before_dl")
            if is_live:
                st = "recording"
                raw.pop("__post_extractor", None)  # 생방송엔 댓글이 없음 (댓글 받기를 켜 뒀어도 묻지 않음)
                q("UPDATE jobs SET started=? WHERE id=?", (time.time(), jid))  # 실제 녹화 시작 (끊김 기록의 '빠진 시간' · 채팅 위치 계산용)
                job["started"] = time.time()
                log(f"라이브 녹화 시작: {job['title']}")
                if s.get("chat", "live") != "off":  # 채팅도 같이 저장 (녹화가 끝나면 stop 으로 같이 멈춤)
                    threading.Thread(target=chzzk_chat_live if cz else yt_chat_live, args=(job, s, stop), daemon=True).start()
            else:  # 녹화본(MPEG-TS, 마지막 프레임 잘림)은 메타데이터 단계에서 실패하므로 일반 영상만
                if s["sponsorblock"] == "1" and not cz:  # 광고·협찬 구간을 챕터로 표시만 (remove 없음 → 영상은 그대로)
                    y.add_post_processor(SponsorBlockPP(y), when="after_filter")
                    y.add_post_processor(ModifyChaptersPP(y), when="post_process")
                # 챕터: 유튜브 설명란의 타임스탬프 → 플레이어(Plex·VLC 등)에서 구간 이동
                y.add_post_processor(FFmpegMetadataPP(y, add_metadata=True, add_chapters=True), when="post_process")
            if is_live or cz:
                name = os.path.basename(y.prepare_filename(raw)).split(f" [{raw['id']}]")[0]
                threading.Thread(target=watch_size, args=(jid, season_dir, name, stop, is_live), daemon=True).start()
            try:
                return raw, y.process_ie_result(raw, download=True), is_live, cz
            finally:
                stop.append(True)
                if is_live:
                    REC_END[job["url"]] = time.time()

    orig = info = meta = None
    try:
        # "Requested format is not available": 최대한 원본 화질로
        # ① 같은 최고 화질을 로그인 없이 (로그인 쿠키를 보내면 유튜브가 일부 포맷을 숨기는 경우가 있음)
        # ② 받을 수 있는 것 중 최고 영상+소리 (예전엔 여기서 'b' = 영상·소리 합쳐진 360p 를 먼저 골라 화질이 떨어졌음) → ③ 로그인 없이 ②
        fmt_best, fmt_any = "bv*+ba/b", "bv*+ba/bv*+ba*/bv*/b*/ba*"
        ck = bool(cookie_file(job["url"]))
        steps = [(fmt_best, True)] + ([(fmt_best, False)] if ck else []) + [(fmt_any, True)] + ([(fmt_any, False)] if ck else [])
        for i, (fmt, ck_) in enumerate(steps):
            try:
                raw, info, is_live, cz = fetch(fmt, ck_)
                break
            except yt_dlp.utils.DownloadError as e:
                # 화질 오류면 다음 단계로. 그 밖의 오류라도 로그인한 채로 실패했으면 같은 화질을 로그인 없이 한 번 더
                # (쿠키를 보내면 403·'볼 수 없음' 등으로 실패하고 로그인 없이는 받아지는 영상이 있음)
                fmt_err = "Requested format is not available" in str(e)
                # 생방송이 녹화되다 끊긴 거면 다른 방법으로 처음부터 하지 않음 → 녹화분 보존하고 새 파일로 이어서 녹화 (아래 except)
                # (예전엔 멈춰서 강제로 끝낸 녹화를 '로그인한 채로 실패'로 보고 같은 작업을 처음부터 다시 녹화했음)
                if jid in CANCEL or jid in KILLED or i == len(steps) - 1 or not (fmt_err or (ck_ and ck)) or (job["live"] and keep_partial(job["video_id"], s, dry=True)):  # ck: 쿠키 파일이 실제로 있을 때만
                    raise
                nxt = steps[i + 1]
                log(f"{'요청한 화질을 못 받음' if fmt_err else '로그인한 채로 실패'} → {'받을 수 있는 최고 화질로' if nxt[0] == fmt_any else '같은 화질을'}"
                    f"{' 로그인 없이' if not nxt[1] else ''} 다시: {job['title']} — {str(e)[:80]}")
        orig = path = info["requested_downloads"][0]["filepath"]
        meta = {k: info.get(k) for k in ("channel", "uploader", "upload_date", "duration", "view_count", "like_count",
                                         "description", "resolution", "fps", "vcodec", "acodec", "webpage_url")}
        if is_live:  # 녹화 파일 경로부터 기록: 저장 중 재시작으로 끊기거나 아래 검사가 실패해도 녹화본을 찾을 수 있게 (lifespan · init_db)
            q("UPDATE jobs SET filepath=? WHERE id=?", (orig, jid))
        try:
            dur = info.get("duration") or (probe_duration(orig) if is_live else 0)  # 생방송은 길이 정보가 없어 녹화 파일에서 읽음
        except subprocess.SubprocessError:  # 느린 NAS 의 시간 초과 (예전엔 몇 시간 녹화가 '오류'가 되고 파일은 목록과 끊긴 채 남았음)
            dur = 0
        if is_live and dur and not meta["duration"]:
            meta["duration"] = dur  # 녹화본 길이 (예전엔 비어 있어 카드에 길이가 안 나오고, 다시보기와 견줄 때마다 파일을 다시 읽었음)
        if is_live:  # 녹화 파일(MPEG-TS) → 재생 잘 되는 mp4 로 (화질 그대로 옮겨 담기만)
            ud = meta["upload_date"] or raw["upload_date"]
            try:
                path = remux(orig, dur, jid, {"title": info.get("title"), "artist": meta["channel"], "date": f"{ud[:4]}-{ud[4:6]}-{ud[6:]}",
                                              "synopsis": meta["description"], "description": meta["description"]})
            except RuntimeError as e:  # 저장만 실패 → 녹화 파일 그대로 완료 (대부분 플레이어에서 재생됨)
                if jid in CANCEL:
                    raise
                log(f"{info.get('title')} — {str(e)[-150:]}")
        meta["size"] = os.path.getsize(path)
        bad, broken = check_file(path, None if is_live else info.get("duration"))
        if bad and broken and not is_live:  # 열리지 않는 파일은 지우고(남겨 두면 다음에 '이미 받은 파일'로 건너뜀) 조금 뒤 다시
            os.remove(path)
            raise RuntimeError(f"받은 파일 검사 실패: {bad}")
        if bad:  # 끝난 방송은 다시 녹화할 수 없고, 길이 차이는 깨짐이 아님 → 파일은 그대로 두고 알림만
            log(f"받은 파일 검사: {bad} — {info.get('title')}")
            meta["check_warn"] = bad
        base = os.path.splitext(path)[0]
        for f in glob.glob(glob.escape(base) + ".*-orig.srt"):  # "영상.en-orig.srt" 는 Plex/Jellyfin 이 언어를 못 읽음
            if not os.path.exists(f.replace("-orig.srt", ".srt")):
                os.replace(f, f.replace("-orig.srt", ".srt"))
        meta["subtitles"] = sorted(f[len(base) + 1:-4] for f in glob.glob(glob.escape(base) + ".*.srt"))
        if is_live:
            frame_thumb(path, dur)
        for what, step in () if cz else (("포스터", lambda: ensure_poster(path, info, job["sub_id"])),
                                         ("nfo", lambda: write_nfo(path, meta, info.get("title"), job["video_id"]))):
            try:  # 부가 기능 - 실패해도 다운로드는 성공 (포스터가 실패해도 nfo 는 만듦)
                step()
            except Exception as e:
                log(f"{what} 저장 실패: {str(e)[:80]}")
        if info.get("comments"):
            try:
                meta["comments"] = save_comments(job["video_id"], info)
            except Exception as e:
                log(f"댓글 저장 실패 (영상은 그대로): {str(e)[:80]}")
        for f in keep_files(job["filepath"]):  # 다시 받기 성공 → 비켜 둔 예전 파일 정리
            rm(f)  # 못 지워도 새로 받은 건 성공 (예전엔 여기서 실패하면 '다시 받기 실패'로 보고 예전 파일을 새 파일 위에 되돌렸음)
        q("UPDATE jobs SET status='done', progress=100, filepath=?, title=?, meta=?, finished=? WHERE id=?",
          (path, info.get("title"), json.dumps(meta, ensure_ascii=False), time.time(), jid))
        log(f"완료: {info.get('title')}")
        if s.get("chat") == "all" and not is_live and (cz or info.get("live_status") == "was_live"):  # 지난 방송의 채팅 (설정)
            threading.Thread(target=chat_replay, args=(job, s, cz), daemon=True).start()
        if cz and not job["live"] and job.get("live_open") and settings()["gap_keep_rec"] == "0":
            try:
                drop_recordings(job["live_open"], job["sub_id"])  # 다시보기로 빈 곳을 메움 → 끊긴 녹화본은 지움 (설정)
            except Exception as e:  # 이미 '완료'한 다시보기가 정리 실패 때문에 '오류'로 바뀌지 않게
                log(f"끊긴 녹화본 정리 실패: {job['title']} — {str(e)[:100]}")
    except Exception as e:
        msg = str(e)
        if job["live"] and jid in CANCEL and keep_partial(job["video_id"], s, dry=True):
            CANCEL.discard(jid)  # 녹화 중 취소 → 지우지 않고 중지와 같게 저장 (아래 '끊긴 녹화 보존')
            STOPPED.add(jid)
        if jid in KILLED:  # 감시자가 멈춰서 정리함 → 일시적 오류로 (조금 뒤 다시)
            KILLED.discard(jid)
            msg = "진행이 멈춰서 정리함: " + msg
        # 다시 받기가 실패·취소됨(원본 삭제·비공개 등) → 비켜 둔 기존 파일로 되돌리고 '완료' 유지 (봇 차단은 나중에 다시 시도하므로 그대로)
        old = keep_files(job["filepath"]) and (jid in CANCEL or not (BOT_RE.search(msg) and platform_of(job["url"]) == "youtube"))
        if old:
            cleanup_partial(job["video_id"], s)
            old = restore_keep(job["filepath"])
        if old:
            # finished 는 그대로: 새로 받은 게 아니라 하루 한도(done_today)에 세지 않음 (예전엔 원본이 사라진 영상을 여럿 '다시 받기'하면 한도가 찼음)
            q("UPDATE jobs SET status='done', progress=100, filepath=?, error=? WHERE id=?",
              (old, None if jid in CANCEL else f"다시 받기 실패 → 기존 파일 그대로 보존: {msg}"[:500], jid))
            log(f"다시 받기 {'취소' if jid in CANCEL else '실패'} → 기존 파일 그대로 보존: {job['title']}")
        elif jid in CANCEL and info and orig and os.path.isfile(orig):
            # 녹화를 mp4 로 저장하던 중 취소 → 저장만 멈추고 녹화 파일 그대로 완료 (녹화는 끝났으니 버리지 않음)
            for f in keep_files(job["filepath"]):
                os.remove(f)
            q("UPDATE jobs SET status='done', progress=100, filepath=?, title=?, meta=?, error=NULL, finished=? WHERE id=?",
              (orig, info.get("title"), json.dumps(meta | {"size": os.path.getsize(orig)}, ensure_ascii=False), time.time(), jid))
            log(f"저장 취소 → 녹화 파일 그대로 둠: {job['title']}")
        elif jid in CANCEL:
            q("UPDATE jobs SET status='cancelled', error=NULL WHERE id=?", (jid,))
            cleanup_partial(job["video_id"], s)
            log(f"취소: {job['title']}")
        elif BOT_RE.search(msg) and platform_of(job["url"]) == "youtube":
            # 유튜브에만: 치지직은 쉬는 시간이 없어, 예전엔 치지직이 429 를 주면 '대기 → 바로 다시'를 쉬지 않고 되풀이했고 유튜브까지 멈췄음
            q("UPDATE jobs SET status='queued', progress=0 WHERE id=?", (jid,))  # 쉬었다가 다시 시도
            cooldown(msg)
        elif UPCOMING_RE.search(msg):
            q("DELETE FROM jobs WHERE id=?", (jid,))  # 아직 시작 안 한 라이브 → 다음 확인 때 다시 등록
            log(f"예정된 라이브, 시작 후 다시 확인: {job['title']}")
        elif (job["live"] and NOT_LIVE_RE.search(msg) and (job["retries"] or 0) < 6
              and not keep_partial(job["video_id"], s, dry=True) and live_now(job)):
            # 방송 시작 직후 치지직 API 가 잠깐 '종료'로 알려 줘 녹화가 바로 실패함 (예전엔 오류 카드 + 새 파일로 이어서 녹화 = 한 번 튐)
            # → 아직 녹화한 게 없고 방송이 켜져 있으면 같은 작업을 10초 뒤 다시 (최대 6번 = 1분)
            RETRY_LIVE.add(jid)
            # 10초 뒤로 예약 (예전엔 대기로 돌려놓고 이 스레드가 10초 잤는데, 그사이 다른 녹화 스레드가 5초 안에 가져가 두 실행이 겹쳤음)
            q("UPDATE jobs SET status='queued', progress=0, error=NULL, retries=COALESCE(retries,0)+1, retry_at=? WHERE id=?", (time.time() + 10, jid))
            log(f"방송 시작 직후라 아직 준비 안 됨 → 10초 뒤 다시 녹화: {job['title']}")
        elif job["live"] and NOT_LIVE_RE.search(msg) and (job["retries"] or 0) < 6 and not keep_partial(job["video_id"], s, dry=True):
            # 위에서 방송이 꺼진 걸 확인함: 방송이 끝났는데 치지직 API 가 몇 초 늦게 '방송 중'으로 알려 줘 만든 이어 녹화 조각 · 끝난 뒤 시작한 녹화
            # → 녹화한 게 없으니 오류 카드 대신 목록에서 빼고, 앞 조각을 방송 끝으로 (끊김 표시 지우고 자동 합치기)
            # (예전엔 오류 카드가 남고, 조각 자동 합치기도 안 됐음)
            q("DELETE FROM jobs WHERE id=?", (jid,))
            base, n = part_of(job["video_id"])
            if n > 1 and (prev := q("SELECT * FROM jobs WHERE video_id=?", (base if n == 2 else f"{base}-p{n - 1}",))):
                q("UPDATE jobs SET cut=NULL WHERE id=?", (prev[0]["id"],))
                threading.Thread(target=live_ended, args=(prev[0],), daemon=True).start()
            log(f"방송이 이미 끝나 녹화할 게 없음 → 목록에서 뺌: {job['title']}")
        elif not job["live"] and TRANSIENT_RE.search(msg) and (job["retries"] or 0) < len(RETRY_DELAY):
            wait = RETRY_DELAY[job["retries"] or 0]
            cleanup_partial(job["video_id"], s) if "받은 파일 검사 실패" in msg else None
            q("UPDATE jobs SET status='queued', progress=0, error=?, err_seen=1, retries=COALESCE(retries,0)+1, retry_at=? WHERE id=?",
              (msg[:500], time.time() + wait, jid))
            log(f"일시적 오류 → {wait // 60}분 뒤 다시 받기: {job['title']} — {msg[:100]}")
        elif "chzzk.naver.com" in job["url"] and ADULT_RE.search(msg):
            # 성인 인증이 필요한 영상은 다시 시도해도 같은 실패 → 자동 재시도 안 함 (retries 를 한도로), 로그인 후 '다시 받기'
            q("UPDATE jobs SET status='error', error=?, retries=?, finished=? WHERE id=?", (ADULT_MSG, MAX_RETRIES, time.time(), jid))
            log(f"오류: {job['title']} — {ADULT_MSG}")
        else:
            # 생방송이 끊기면 그때까지 녹화분은 지우지 않고 보존 (몇 시간 녹화를 날리지 않게). 이어서 녹화는 continue_live
            # 보존했으면 '완료'로 (오류로 두면 점검이 다시 받기로 같은 방송을 처음부터 또 녹화함). 끊긴 표시는 cut 으로
            kept = keep_partial(job["video_id"], s) if job["live"] else None
            ended = kept and not live_now(job)
            if kept:  # 방송이 끝나서 끊긴 것(정상 종료) · 방송 중에 끊긴 조각 둘 다 mp4 로 정리 (썸네일도)
                # (예전엔 방송 중에 끊긴 조각은 MPEG-TS 원본 그대로 남아, 마지막 조각과 형식이 달라 자동 합치기도 안 됐음)
                kept = finish_kept(job, kept)
            # 보존한 녹화의 오류 문구는 영상 정보 창에만 (확인한 오류로 → 카드·상태 화면에 빨간 오류로 안 뜸). 방송이 이어지면 새 파일로 이어서 녹화
            q("UPDATE jobs SET status=?, error=?, err_seen=?, filepath=COALESCE(?, filepath), finished=? WHERE id=?",
              ("done" if kept else "error", None if ended else msg[:500], int(bool(kept)), kept, time.time(), jid))
            log(f"방송 종료 → 녹화 저장: {job['title']}" if ended else
                f"녹화 끊김 (녹화분 보존): {job['title']} — {msg[:100]}" if kept else f"오류: {job['title']} — {msg[:100]}")
    finally:
        finished.append(True)
        ACTIVE.discard(jid)
        LIVE.pop(jid, None)
        CANCEL.discard(jid)


def watch_size(jid, d, name, stop, live=True):
    """라이브(ffmpeg)·치지직 다시보기(aria2c)는 yt-dlp 진행률 콜백이 없음 → 받는 중인 파일을 3초마다 보고 표시
    파일 이름은 'name + 녹화 시작 시각' 이라 앞부분으로 찾음 (영상별 폴더 안까지).
    aria2c 는 파일을 전체 크기로 먼저 만들어서 파일 크기·디스크 사용량으로는 못 봄 (NAS·exFAT 은 시작하자마자 '다 받음'으로 보임)
    → aria2c 가 기록하는 완료 조각 목록(.aria2)으로 계산"""
    pat = os.path.join(glob.escape(d), "**", glob.escape(name) + "*.part")
    status = "recording" if live else "downloading"
    every = 3 if live else 1  # 다시보기는 1초마다 (예전엔 3초마다라 속도가 6초 뒤에야 처음 보였고, 짧은 영상은 속도를 못 보고 끝났음)
    st, hist = {}, collections.deque(maxlen=6 if live else 10)  # hist: 최근 (시각, 받은 양) — 속도는 약 10~15초 평균 (aria2c 는 조각이 끝날 때만 늘어 짧게 보면 0 ↔ 2MB/s 로 튐)
    while not stop:
        try:
            parts = glob.glob(pat, recursive=True)  # 같은 제목의 예전 녹화 조각이 남아 있을 수 있어 가장 최근 파일만
            f = max(parts, key=os.path.getmtime) if parts else None
            if live and jid in CANCEL:
                # 녹화 프로그램(ffmpeg)이 뜨기 전에 누른 취소는 끝낼 프로그램이 없어 신호만 남음 → 여기서 끝냄
                # (예전엔 녹화가 그대로 이어지다가, 나중에 '중지'를 누르면 남아 있던 취소 신호 때문에 녹화본까지 지워졌음)
                stop_recording(job_col(jid, "video_id") or "", now=True)
            if live:
                got, total = (os.path.getsize(f) if f else 0), None
            elif f and os.path.exists(f + ".aria2"):
                got, total = aria2_done(f + ".aria2")
            else:  # aria2c 가 아니면(HLS 등) yt-dlp 가 진행률을 알려줌
                time.sleep(3)
                continue
            hist.append((time.time(), got))  # 이어받기면 처음 받은 양이 커서 첫 측정만으로는 속도를 안 셈
            speed = max(got - hist[0][1], 0) / (hist[-1][0] - hist[0][0]) if len(hist) > 1 and hist[-1][0] > hist[0][0] else None
            if stop:  # 녹화가 끝나 저장이 시작됐으면 '녹화 중'으로 덮어쓰지 않음 (예전엔 완료까지 '녹화 중'으로 멈춰 보였음)
                break
            LIVE[jid] = {"status": status, "bytes": got, "speed": speed, "total": total,
                         "eta": int((total - got) / speed) if total and speed else None,
                         "progress": got / total * 100 if total else 0}
            if live:
                stall_check(jid, got, st)
        except OSError:
            pass
        except Exception as e:  # DB 잠김 등으로 스레드가 죽으면 진행 표시 · 멈춤 감시가 같이 멈춤
            log(f"진행 확인 오류 (계속 확인): {str(e)[:100]}")
        time.sleep(every)


def probe_duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True, timeout=120)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0


def stall_check(jid, size, st):
    """생방송 녹화가 멈췄는지(파일이 설정 stall_sec 동안 안 커짐) 보고, 멈췄으면 ffmpeg 를 끝내 지금까지 녹화분을 저장하고
    새 파일로 이어서 녹화되게 (continue_live). 예: 녹화 중인 파일을 복사 · 이동하면(OS · Docker 폴더 연결 방식에 따라) ffmpeg 가 멈춤.
    먼저 'q'(정상 종료), 그래도 10초 안에 안 끝나면 강제 종료 (stop_recording)"""
    now = time.time()
    if size > st.get("size", -1) or "t" not in st:
        st.update(size=size, t=now, acted=0)
        return
    idle, acted = now - st["t"], st.get("acted", 0)
    if idle < 20:  # 설정 최솟값 — 그 전엔 설정을 읽지 않음 (3초마다 불림)
        return
    limit = int(settings()["stall_sec"])
    if idle < limit or acted:
        return
    j = q("SELECT video_id, title FROM jobs WHERE id=?", (jid,))
    if not j:
        return
    log(f"녹화가 {limit}초째 멈춤 → 지금까지 녹화분 저장하고 새 파일로 이어서 녹화: {j[0]['title']}")
    stop_recording(j[0]["video_id"])
    st["acted"] = 1


def aria2_bits(path):
    """aria2c 제어 파일 → (조각 크기, 전체 바이트, 조각마다 받았는지 목록). 형식(aria2 문서 'Control File Format' v1, 빅엔디언):
    버전2 · 확장4 · 해시길이4 · 해시 · 조각크기4 · 전체8 · 업로드8 · 비트맵길이4 · 완료 조각 비트맵(앞 조각이 높은 비트)"""
    with open(path, "rb") as fh:
        b = fh.read()
    i = 10 + int.from_bytes(b[6:10], "big")
    piece, total = int.from_bytes(b[i:i + 4], "big"), int.from_bytes(b[i + 4:i + 12], "big")
    n = int.from_bytes(b[i + 20:i + 24], "big")
    bits = [x >> (7 - k) & 1 for x in b[i + 24:i + 24 + n] for k in range(8)]
    return piece, total, bits[:-(-total // piece)] if piece else []


def aria2_done(path):
    """→ (받은 바이트, 전체 바이트). ponytail: 받는 중인 조각은 안 셈 → 실제보다 조각 몇 개(수 MB)만큼 적게 보임"""
    piece, total, bits = aria2_bits(path)
    return min(sum(bits) * piece, total), total


def aria2_seek(path, duration, sec=12):
    """aria2c 는 파일 여러 곳을 동시에 받아 '파일 끝'은 아직 빈칸 → 받아 둔 구간 중 가장 뒤쪽에서 sec 초를 담을 만큼 이어진 곳의
    시작 시각(초). 못 찾으면 None. 시각은 바이트 위치 비율로 어림 (비트레이트가 일정하다고 봄)"""
    piece, total, bits = aria2_bits(path)
    need = sec * total / duration / piece if duration and piece else 0
    end = len(bits)
    while end > 0:
        while end > 0 and not bits[end - 1]:
            end -= 1
        start = end
        while start > 0 and bits[start - 1]:
            start -= 1
        if end > start and end - start >= need:
            return max(start * piece / total * duration, end * piece / total * duration - sec - 3)
        end = start
    return None


def stop_recording(vid, now=False):
    """녹화 중인 ffmpeg 에 'q' 를 보내 정상 종료 → yt-dlp 가 녹화분을 저장·후처리함. 10초 안에 안 끝나면 강제 종료
    (실제 사례: ffmpeg 가 'q' 를 받고 쓰기만 멈춘 채 안 끝남 → 녹화 중으로 남아 한 번 더 눌러야 했음).
    녹화 파일은 MPEG-TS 라 강제로 끝내도 그때까지 녹화분은 그대로 → 끊긴 녹화처럼 보존. now = 바로 강제 종료"""
    for pid, cmd in procs(b"ffmpeg", vid):
        if b"pipe:1" not in cmd:  # -progress pipe:1 은 녹화가 끝난 뒤 mp4 로 저장하는 ffmpeg (녹화 중인 것만 멈춤)
            try:
                if now:
                    os.kill(pid, 9)
                    return True
                with open(f"/proc/{pid}/fd/0", "wb") as f:
                    f.write(b"q")
                t = threading.Timer(10, kill_same, (pid, cmd))
                t.daemon = True
                t.start()
                return True
            except OSError:
                pass
    return False


def kill(pid):
    try:
        os.kill(pid, 9)
    except OSError:  # 찾은 직후 스스로 끝남
        pass


def kill_same(pid, cmd):
    """pid 가 아직 같은 프로세스면 강제 종료 (그사이 끝나고 다른 프로세스가 같은 번호를 받았으면 그대로)"""
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            if f.read().split(b"\0") == cmd:
                os.kill(pid, 9)
    except OSError:
        pass


def procs(exe, vid):
    """'[영상ID]' 파일을 다루는 실행 중인 exe 프로세스들 (pid, 명령줄)"""
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                cmd = f.read().split(b"\0")
        except OSError:
            continue
        if exe in cmd[0] and any(f"[{vid}]".encode() in a for a in cmd):
            yield int(pid), cmd


# 임시파일은 이름이 '….saving.mp4' · '….compressing.mp4' · '….mp4.merging.mp4' 로 끝남 (받은 영상은 늘 '[영상ID].확장자' 로 끝나 겹치지 않음)
TEMP_RE = re.compile(r"\.(saving|compressing)\.[^./]+$|\.[^./]+\.merging\.[^./]+$")


def sweep_temp():
    """강제 종료/정전으로 남은 임시파일을 지운다: mp4 로 저장하던 것(.saving.*) · 조각 합치던 것(.merging.*) · 예전 버전의 압축 임시파일(.compressing.*).
    cleanup_partial 은 video_id 가 있는 작업만 다루므로, 시작할 때 폴더 전체를 한 번 훑는다."""
    s, roots = settings(), {OUT}  # 다운로드 폴더 + 절대 경로로 정한 저장 위치(/volume1/… 등)도
    for f in {s["folder"], s["youtube_folder"], s["chzzk_folder"]} | {r["folder"] or "" for r in q("SELECT folder FROM subs")}:
        try:
            roots.add(safe_dir(f))
        except ValueError:
            pass
    n = 0
    for f in {f for root in roots for pat in ("*.saving.*", "*.compressing.*", "*.merging.*")
                          for f in glob.glob(os.path.join(glob.escape(root), "**", pat), recursive=True)}:
        if not TEMP_RE.search(f):  # 제목에 '.saving.' 같은 글자가 든 멀쩡한 영상 (예전엔 시작할 때마다 지워졌음)
            continue
        try:
            os.remove(f)
            n += 1
        except OSError as e:
            log(f"임시파일 삭제 실패 {f}: {e}")
    if n:
        log(f"임시파일 {n}개 정리")
    for f in glob.glob("/tmp/cookies-*.txt") + glob.glob("/tmp/progress-*.txt"):  # 지난번 실행의 쿠키 복사본(계정 정보)·진행 기록
        rm(f)


def rm(f):
    """파일 지우기. 못 지우면(NAS 잠금 · 권한) 기록만 하고 계속 → 지우기 실패 하나 때문에 작업 상태가 꼬이지 않게"""
    try:
        os.remove(f)
        return True
    except FileNotFoundError:
        return True
    except OSError as e:
        log(f"파일을 지우지 못함: {f} — {e}")
        return False


def cleanup_partial(vid, s):
    """취소된 다운로드/녹화의 조각 파일(.part/.ytdl) 정리. 완성된 영상이 없으면 딸린 파일(썸네일·자막·nfo)도 삭제."""
    files = [f for f in glob.glob(os.path.join(glob.escape(safe_dir(s["folder"])), "**", f"*{glob.escape(f'[{vid}]')}*"),
                                  recursive=True) if os.path.isfile(f) and not f.endswith(".keep")]  # 영상별 폴더 이름에도 [ID] 가 있어 폴더는 제외, 다시 받기로 비켜 둔 파일 제외
    partial = [f for f in files if ".part" in f or ".saving." in f or f.endswith(".ytdl")]
    if not any(f.endswith((".mkv", ".mp4", ".webm")) for f in files if f not in partial):
        partial = files
    for f in partial:
        rm(f)
    for d in {os.path.dirname(f) for f in partial}:  # 비게 된 영상별 폴더도 정리 (비어 있을 때만 지워짐)
        try:
            os.rmdir(d)
        except OSError:
            pass


def keep_partial(vid, s, dry=False):
    """끊긴 생방송 녹화 조각(…mp4.part)을 완성 파일 이름으로 바꿔 보존 → 그 경로 (MPEG-TS 내용이라 대부분 플레이어에서 재생됨).
    dry = 바꾸지 않고 보존할 만한 녹화분이 있는지만"""
    for f in glob.glob(os.path.join(glob.escape(safe_dir(s["folder"])), "**", f"*{glob.escape(f'[{vid}]')}*.part"), recursive=True):
        if os.path.getsize(f) > 1e6:  # 1MB 이하는 녹화된 게 거의 없음
            if dry:
                return f[:-5]
            for _ in range(5):  # 윈도우에서 탐색기가 파일을 복사 중이면 잠겨 이름을 못 바꿈 → 잠깐씩 기다렸다 다시
                try:
                    os.replace(f, f[:-5])
                    return f[:-5]
                except OSError:
                    time.sleep(3)
            log(f"녹화 파일 이름을 바꾸지 못해 .part 이름 그대로 보존: {os.path.basename(f)}")
            return f
    return None


STOPPED = set()  # 사용자가 "녹화 중지"한 job → 이어서 녹화 안 함
MERGE_AFTER = set()  # 방송이 끝났는데 마지막 조각을 아직 저장 중 → 저장이 끝나면 자동 합치기
RETRY_LIVE = set()  # 방송 시작 직후라 같은 작업을 다시 녹화하기로 한 job → 이어서 녹화(새 파일) 안 함


def part_of(vid):
    """이어서 녹화한 파일 ID → (원래 방송 ID, 몇 번째 파일). 예) chzzk-live-123-p2 → (chzzk-live-123, 2)
    유튜브 영상 ID 는 정확히 11자라, ID 자체가 '…-p12' 로 끝나도 이어서 녹화 파일로 오해하지 않음"""
    m = re.fullmatch(r"(chzzk-live-\d+|[\w-]{11})-p(\d+)", vid)
    return (m.group(1), int(m.group(2))) if m else (vid, 1)


def live_now(job):
    """이 녹화 작업의 방송이 아직 켜져 있는지 (치지직: 같은 방송 ID, 유튜브: is_live)"""
    for i in range(3):  # 확인 자체가 잠깐 실패하면(네트워크 · API 오류) 다시 — 예전엔 바로 '방송 끝'으로 봐서 이어서 녹화를 안 했음
        try:
            if "chzzk.naver.com" in job["url"]:  # 채널이 방송 중이면 같은 방송으로 봄 (제목 등을 바꾸면 방송 ID 가 바뀔 수 있음)
                cid = re.search(r"/live/([0-9a-f]{32})", job["url"]).group(1)
                return bool(chzzk_live(cid))
            with yt_dlp.YoutubeDL(base_opts(settings(), job["url"])) as y:
                return y.extract_info(job["url"], download=False, process=False).get("live_status") == "is_live"
        except Exception as e:
            if i == 2:
                log(f"방송 상태 확인 실패 → 끝난 것으로 봄: {job['title']} — {str(e)[:100]}")
                return False
            time.sleep(5)


def live_ended(job):
    """방송 끝 + 여러 조각 → 한 파일로 (이 조각을 저장 중이면 끝난 뒤에)"""
    if part_of(job["video_id"])[1] > 1 and settings()["auto_merge"] == "1":
        if job_col(job["id"], "status") == "downloading" or job["id"] in SAVING:  # 재시작 뒤 mp4 로 저장 중인 조각도
            MERGE_AFTER.add(job["id"])
        else:
            auto_merge(job)


def continue_live(job):
    """녹화가 끝났는데(끊김·오류) 방송이 아직 이어지면 바로 이어서 녹화 → 새 파일 '…[ID-p2]'. 다음 녹화 스레드가 5초 안에 시작.
    사용자가 중지·취소했거나 방송이 끝났으면 안 함. ponytail: 같은 방송 최대 50번까지 (계속 실패하는 방송에서 무한 반복 방지)"""
    if (st := job_col(job["id"], "status")) is None:  # 목록에서 빠진 작업 (방송이 이미 끝나 녹화할 게 없던 조각 등)
        return
    if job["id"] in STOPPED or st == "cancelled":
        STOPPED.discard(job["id"])
        if st == "done":  # 직접 멈춘 녹화도 앞 조각이 있으면 한 파일로 (예전엔 방송이 끝나서 멈춘 때만 합쳤음)
            live_ended(job)
        return
    if job_col(job["id"], "error") == ADULT_MSG:
        return  # 성인 인증 실패는 이어서 녹화해도 또 실패
    if job["id"] in RETRY_LIVE:  # 같은 작업을 다시 녹화하기로 함 (방송 시작 직후 재시도) → 새 파일로 이어 가지 않음
        RETRY_LIVE.discard(job["id"])
        return
    if st not in ("done", "error"):
        return  # 대기열로 돌아감(유튜브 차단으로 쉼 등) → 그 작업이 다시 녹화함. 예전엔 여기서 새 조각(-p2)도 만들어 같은 방송을 둘이 녹화했음
    base, n = part_of(job["video_id"])
    if n >= 50:
        return
    if st == "error":  # 녹화한 것 없이 실패 → 조금씩 더 쉬었다 다시 (예전엔 쉬지 않고 50번을 연달아 시도해 1분 만에 오류 카드 50장이 쌓였음)
        time.sleep(min(n * 5, 60))
    if not live_now(job):
        live_ended(job)
        return
    q("UPDATE jobs SET cut=? WHERE id=?", (time.time(), job["id"]))  # 방송 중에 녹화가 끝남 = 끊김 → 영상 정보에 표시
    if add_entries([{"id": f"{base}-p{n + 1}", "url": job["url"], "title": job["title"], "live_status": "is_live",
                     "thumbnail": job["thumb"], "open_date": job.get("live_open")}], "streams", job["sub_id"], json.loads(job["opts"] or "{}"),
                   filt=False):  # 이어 녹화는 필터 없이 (방송 중 제목이 제외 단어로 바뀌어도 나머지 방송까지)
        log(f"녹화 끊김 → 이어서 녹화 ({n + 1}번째 파일): {job['title']}")


def check_file(path, want=None):
    """받은 직후 파일 검사 → (문제 이유 또는 None, 깨졌는지). 깨짐 = 길이를 아예 못 읽음 (열리지 않음).
    길이 차이는 깨짐이 아님 — 유튜브가 알려 주는 길이가 실제와 다른 영상(라이브 다시보기 등)이 있어,
    예전엔 멀쩡한 파일을 지우고 다시 받기를 반복하다 영상을 잃을 수 있었음. 느린 NAS 에서 시간 초과면 검사를 건너뜀"""
    try:
        got = probe_duration(path)
        if got <= 0:  # 한 번 더: 검사 프로그램이 잠깐 실패한 것(디스크 · 메모리)을 '손상'으로 보고 멀쩡한 파일을 지우지 않게
            time.sleep(2)
            got = probe_duration(path)
    except subprocess.SubprocessError:
        return None, False
    if got <= 0:
        return "재생 불가 (손상)", True
    if want and abs(got - want) > max(3, want * 0.03):
        return f"길이가 원본과 다름 ({got:.0f}초 / 원본 {want:.0f}초)", False
    return None, False


def job_col(jid, col):
    """작업 하나의 한 칸 값 (작업이 없으면 None). col 은 코드에 적힌 칸 이름만"""
    return (q(f"SELECT {col} FROM jobs WHERE id=?", (jid,)) or [{}])[0].get(col)


def video_codec(path):
    try:
        return next((c for t, c, *_ in probe_streams(path)[0] if t == "video"), None)
    except (OSError, subprocess.SubprocessError, ValueError):  # 느린 NAS 의 시간 초과 등 → 코덱을 몰라도 저장은 계속
        return None


def finish_kept(job, path):
    """끊긴 녹화(보존한 MPEG-TS) → 정상 종료와 같게 정리: mp4 로 옮겨 담기 · 썸네일 · 크기/길이 기록. 실패하면 보존한 파일 그대로 → 그 경로"""
    if path.endswith(".part"):  # 이름을 못 바꾼 채 보존한 파일(잠김)은 건드리지 않음
        return path
    try:
        dur = probe_duration(path)
        out = remux(path, dur, job["id"], {"title": job["title"]})
        meta = json.loads(job_col(job["id"], "meta") or "{}")
        q("UPDATE jobs SET meta=? WHERE id=?", (json.dumps(meta | {"size": os.path.getsize(out), "duration": dur}, ensure_ascii=False), job["id"]))
        frame_thumb(out, dur)
        return out
    except Exception as e:
        log(f"끝난 녹화 정리 실패 (녹화 파일은 그대로): {job['title']} — {str(e)[-120:]}")
        return path


SAVING = set()  # 재시작 뒤 mp4 로 저장 중인 '완료' 녹화 (화면에 진행률 표시 · 그동안 삭제 막기)


def finish_resumed(jid):
    """재시작으로 끊긴 녹화를 mp4 로 정리. 그동안 화면엔 '저장 중'"""
    j = q("SELECT * FROM jobs WHERE id=?", (jid,))
    if not j or not j[0]["filepath"]:
        return
    SAVING.add(jid)
    try:
        out = finish_kept(j[0], j[0]["filepath"])
        q("UPDATE jobs SET filepath=? WHERE id=?", (out, jid))
    finally:
        SAVING.discard(jid)
        LIVE.pop(jid, None)
        CANCEL.discard(jid)
    if jid in MERGE_AFTER:  # 저장하는 사이 방송이 끝난 걸 확인함 → 이제 조각 합치기
        MERGE_AFTER.discard(jid)
        auto_merge(j[0])


def auto_merge(job):
    try:
        merge_parts(job["id"])
    except Exception as e:  # 형식이 다른 조각·오류 조각이 있으면 그대로 두고 알림
        log(f"방송 끝 → 녹화 조각 자동 합치기 안 함: {job['title']} — {getattr(e, 'detail', e)}")


def frame_thumb(path, dur=None):
    """녹화 파일 옆에 '영상이름.jpg' 가 없으면(치지직 생방송 썸네일 주소 만료 등) 녹화 10% 지점 장면으로 만듦. 실패해도 무시
    (예전엔 큰 파일에서 시간 초과가 나면 다 받은 녹화가 '오류'가 됐음). dur 없으면 파일에서 읽음"""
    jpg = os.path.splitext(path.removesuffix(".part"))[0] + ".jpg"
    if os.path.exists(jpg):
        return
    try:
        dur = probe_duration(path) if dur is None else dur
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(int(dur * 0.1)), "-i", path, "-frames:v", "1",
                        "-vf", "scale=-2:720", jpg], timeout=120, capture_output=True)
    except (OSError, subprocess.SubprocessError) as e:
        log(f"녹화 썸네일 만들기 실패 (영상은 그대로): {os.path.basename(path)} — {e}")


THUMB_EXT = (".jpg", ".webp", ".png")


def fix_thumb(j):
    """받은 영상 옆에 썸네일 파일이 없으면 다시 만듦 → 만들었으면 True (다운로드 점검 때).
    원래 썸네일 주소 → 유튜브는 영상 ID 로 만든 주소 → 그래도 없으면(주소 만료 · 원본 삭제) 영상의 한 장면"""
    p = j["filepath"]
    base = os.path.splitext(p.removesuffix(".part"))[0]
    if not os.path.isfile(p) or any(os.path.exists(base + e) for e in THUMB_EXT):
        return False
    urls = [j["thumb"]]
    if "youtu" in (j["url"] or "") and re.fullmatch(r"[\w-]{11}", j["video_id"] or ""):
        urls += [f"https://i.ytimg.com/vi/{j['video_id']}/{n}.jpg" for n in ("maxresdefault", "hqdefault")]
    for u in urls:
        if not (u and u.startswith("https://")):
            continue
        try:  # webp 등으로 올 수 있어 ffmpeg 로 jpg 로 (https 로만)
            r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-protocol_whitelist", "https,tls,tcp,crypto", "-i", u, "-frames:v", "1", base + ".jpg"],
                               timeout=60, capture_output=True)
        except subprocess.SubprocessError:
            continue
        if r.returncode == 0 and os.path.exists(base + ".jpg") and os.path.getsize(base + ".jpg") > 0:
            return True
        rm(base + ".jpg") if os.path.exists(base + ".jpg") else None
    frame_thumb(p)
    return os.path.exists(base + ".jpg")


def extra(vid, kind):
    """설정 폴더에 두는 영상별 덤 파일 (채팅 · 댓글 · 예전 썸네일): extra/영상ID.종류"""
    return os.path.join(EXTRA, re.sub(r"[^\w-]", "_", vid or "") + "." + kind)


def drop_extra(vid):
    """목록에서 지운 영상의 덤 파일 · 바뀐 기록 지우기"""
    for f in glob.glob(glob.escape(extra(vid, "")) + "*"):
        rm(f)
    q("DELETE FROM history WHERE video_id=?", (vid,))


CHAT_FILES = ("chat.jsonl", "live_chat.json", "live_chat.json.part")  # 우리 형식 · yt-dlp 유튜브 채팅(받는 중이면 .part)


def cz_chat(c):
    """치지직 채팅 한 줄 → (이름, 글, 후원 금액). 생방송(msg)과 다시보기(content)의 칸 이름이 다름"""
    loads = lambda v: (json.loads(v) if isinstance(v, str) and v.startswith("{") else None) or {}
    ex = loads(c.get("extras"))
    return loads(c.get("profile")).get("nickname") or "?", c.get("msg") or c.get("content") or "", ex.get("payAmount")


def chat_write(f, **kw):
    f.write(json.dumps({k: v for k, v in kw.items() if v not in (None, "")}, ensure_ascii=False) + "\n")


def chzzk_chat_live(job, s, stop):
    """치지직 생방송 채팅을 녹화하는 동안 같이 저장 (채팅 서버에 읽기 전용으로 접속, 끊기면 다시 붙음). 시각(t)은 실제 시각 →
    화면에서 녹화 시작 시각을 빼서 영상 위치로"""
    from websockets.sync.client import connect
    cid = re.search(r"chzzk\.naver\.com/(?:live/)?([0-9a-f]{32})", job["url"]).group(1)
    os.makedirs(EXTRA, exist_ok=True)
    fails = 0
    with open(extra(job["video_id"], "chat.jsonl"), "a", encoding="utf-8") as f:
        while not stop:
            try:
                ch = chzzk_api(f"/v3/channels/{cid}/live-detail")["chatChannelId"]
                tok = chzzk_api(f"https://comm-api.game.naver.com/nng_main/v1/chats/access-token?channelId={ch}&chatType=STREAMING")["accessToken"]
                with connect("wss://kr-ss1.chat.naver.com/chat", open_timeout=15, close_timeout=2) as ws:
                    ws.send(json.dumps({"ver": "3", "cmd": 100, "svcid": "game", "cid": ch, "tid": 1,
                                        "bdy": {"uid": None, "devType": 2001, "accTkn": tok, "auth": "READ"}}))
                    ping = time.time()
                    while not stop:
                        if time.time() - ping > 20:  # 오래 조용하면 서버가 끊음
                            ws.send('{"ver":"3","cmd":0}')
                            ping = time.time()
                        try:
                            m = json.loads(ws.recv(timeout=2))
                        except TimeoutError:
                            continue
                        if m.get("cmd") == 0:  # 서버의 확인 → 답해야 안 끊김
                            ws.send('{"ver":"3","cmd":10000}')
                        elif m.get("cmd") in (93101, 93102):  # 채팅 · 후원
                            for c in m.get("bdy") or []:
                                if c.get("msgStatusType") != "HIDDEN":
                                    a, text, paid = cz_chat(c)
                                    chat_write(f, t=(c.get("msgTime") or time.time() * 1000) / 1000, a=a, m=text, d=paid)
                            f.flush()
                            fails = 0
            except Exception as e:
                if stop:
                    break
                fails += 1
                if fails == 3:
                    log(f"채팅 저장이 자꾸 끊김 (영상은 그대로 녹화): {job['title']} — {str(e)[:100]}")
                for _ in range(min(5 * fails, 60)):  # 조금씩 더 쉬었다 다시
                    if stop:
                        break
                    time.sleep(1)


def yt_chat_live(job, s, stop):
    """유튜브 생방송 채팅: yt-dlp 의 채팅 받기를 녹화와 따로 돌림 (방송이 끝나면 스스로 끝, 녹화를 멈추면 같이 멈춤)"""
    def hook(d):
        if stop:
            raise yt_dlp.utils.DownloadCancelled("녹화 끝")
    os.makedirs(EXTRA, exist_ok=True)
    o = base_opts(s, job["url"]) | {"skip_download": True, "writesubtitles": True, "subtitleslangs": ["live_chat"],
                                    "outtmpl": {"default": extra(job["video_id"], "%(ext)s")}, "progress_hooks": [hook]}
    try:
        with yt_dlp.YoutubeDL(o) as y:
            y.download([job["url"]])
    except Exception as e:
        if not stop:
            log(f"유튜브 채팅 저장 멈춤 (영상은 그대로 녹화): {job['title']} — {str(e)[:100]}")
    finally:  # 멈추면 yt-dlp 가 쓰던 조각 임시 파일이 남음 (받은 채팅은 .part 에 있음)
        for f in glob.glob(glob.escape(extra(job["video_id"], "live_chat.json.part-Frag")) + "*"):
            rm(f)


CHAT_REPLAY = threading.Semaphore(1)  # 지난 방송 채팅은 요청이 많음 → 한 번에 하나씩


def chat_replay(job, s, cz):
    """지난 방송(다시보기)의 채팅 저장 — 설정 '다시보기 채팅도'. 영상을 다 받은 뒤 따로 (받기를 늦추지 않게)"""
    with CHAT_REPLAY:
        try:
            os.makedirs(EXTRA, exist_ok=True)
            if not cz:  # 유튜브: yt-dlp 의 채팅 다시보기 받기
                o = base_opts(s, job["url"]) | {"skip_download": True, "writesubtitles": True, "subtitleslangs": ["live_chat"],
                                                "outtmpl": {"default": extra(job["video_id"], "%(ext)s")}}
                with yt_dlp.YoutubeDL(o) as y:
                    y.download([job["url"]])
                return
            out, t, n, got = extra(job["video_id"], "chat.jsonl"), 0, 0, 0
            with open(out + ".tmp", "w", encoding="utf-8") as f:
                while t is not None and n < 5000:  # 한 번에 약 200개 (10초 남짓) → 5000번이면 열 시간 넘는 방송도
                    c = chzzk_api(f"/v1/videos/{job['video_id']}/chats?playerMessageTime={t}") or {}
                    for x in c.get("videoChats") or []:
                        if x.get("messageStatusType") != "HIDDEN":
                            a, text, paid = cz_chat(x)
                            chat_write(f, o=(x.get("playerMessageTime") or 0) / 1000, a=a, m=text, d=paid)
                            got += 1
                    nxt, n = c.get("nextPlayerMessageTime"), n + 1
                    t = nxt if isinstance(nxt, int) and nxt > t else None
                    time.sleep(0.15)
            if got:  # 채팅이 없는 영상(직접 올린 영상 등)은 파일을 남기지 않음
                os.replace(out + ".tmp", out)
            else:
                rm(out + ".tmp")
        except Exception as e:
            log(f"다시보기 채팅 저장 실패 (영상은 그대로): {job['title']} — {str(e)[:100]}")


def yt_chat(path, started):
    """yt-dlp 가 저장한 유튜브 채팅(한 줄에 하나) → [위치, 이름, 글, 후원]. 생방송은 실제 시각, 다시보기는 영상 위치가 적혀 있음"""
    out = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:  # 받는 중 끊긴 마지막 줄
                continue
            for a in (d.get("replayChatItemAction") or {}).get("actions") or []:
                item = (a.get("addChatItemAction") or {}).get("item") or {}
                r = item.get("liveChatTextMessageRenderer") or item.get("liveChatPaidMessageRenderer")
                if not r:
                    continue
                text = "".join(x.get("text") or ((x.get("emoji") or {}).get("shortcuts") or [""])[0] for x in (r.get("message") or {}).get("runs") or [])
                pos = int(r.get("timestampUsec") or 0) / 1e6 - (started or 0) if d.get("isLive") else int(d.get("videoOffsetTimeMsec") or 0) / 1000
                out.append([pos, (r.get("authorName") or {}).get("simpleText") or "?", text, (r.get("purchaseAmountText") or {}).get("simpleText")])
    return out


def load_chat(row):
    """저장한 채팅 → [[영상 위치(초), 이름, 글, 후원], …] 위치 순. 생방송 녹화는 실제 시각에서 녹화 시작 시각을 뺌"""
    out = []
    p = extra(row["video_id"], "chat.jsonl")
    if os.path.isfile(p):
        with open(p, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    c = json.loads(line)
                except ValueError:
                    continue
                out.append([c["o"] if "o" in c else c.get("t", 0) - (row["started"] or 0), c.get("a"), c.get("m"), c.get("d")])
    for k in CHAT_FILES[1:]:
        if os.path.isfile(extra(row["video_id"], k)):
            out += yt_chat(extra(row["video_id"], k), row["started"])
    return sorted(([round(x[0], 1), *x[1:]] for x in out if x[0] >= 0), key=lambda x: x[0])  # 녹화 시작 전 채팅은 뺌


def merge_chat(rows, durs):
    """녹화 조각을 합칠 때 채팅도 한 파일로 (뒤 조각은 앞 조각 길이만큼 미룸)"""
    out, off = [], 0
    for r, d in zip(rows, durs):
        out += [[x[0] + off, *x[1:]] for x in load_chat(r) if x[0] <= d + 1]
        off += d
    if not out:
        return
    first = extra(rows[0]["video_id"], "chat.jsonl")
    with open(first + ".tmp", "w", encoding="utf-8") as f:
        for x in out:
            chat_write(f, o=x[0], a=x[1], m=x[2], d=x[3])
    for r in rows:
        for k in CHAT_FILES:
            if os.path.exists(extra(r["video_id"], k)):
                rm(extra(r["video_id"], k))
    os.replace(first + ".tmp", first)


def save_comments(vid, info):
    """유튜브 댓글(위쪽 것만) → extra/영상ID.comments.json, 개수"""
    cm = [{"a": c.get("author"), "x": c.get("text"), "l": c.get("like_count"), "t": c.get("timestamp"),
           "p": bool(c.get("is_pinned")), "o": bool(c.get("author_is_uploader"))}
          for c in info.get("comments") or [] if c.get("parent") in (None, "root")]
    if cm:
        os.makedirs(EXTRA, exist_ok=True)
        with open(extra(vid, "comments.json.tmp"), "w", encoding="utf-8") as f:
            json.dump(cm, f, ensure_ascii=False)
        os.replace(extra(vid, "comments.json.tmp"), extra(vid, "comments.json"))
    return len(cm)


def short_side(res):
    """'1920x1080' → 1080 (해상도 설정과 같은 짧은 변 기준)"""
    m = re.fullmatch(r"(\d+)x(\d+)", res or "")
    return min(map(int, m.groups())) if m else 0


def best_height(j, want):
    """지금 받을 수 있는 가장 높은 화질(짧은 변). want 가 있으면 그 이하에서"""
    with yt_dlp.YoutubeDL(base_opts(settings(), j["url"])) as y:
        raw = y.extract_info(j["url"], download=False, process=False)
    hs = [min(f["width"], f["height"]) if f.get("width") else f["height"] for f in raw.get("formats") or []
          if isinstance(f.get("height"), int) and f.get("vcodec") != "none"]
    return max((h for h in hs if not want or h <= want), default=0)


def check_thumb(j, meta):
    """유튜브 썸네일이 바뀌었으면 예전 것은 extra/ 에 남기고 영상 옆 썸네일을 새것으로 → 바뀌었으면 True.
    처음엔 지금 썸네일의 지문만 기록 (받은 썸네일 파일은 jpg 로 바꿔 저장해 지문을 바로 견줄 수 없음)"""
    src = meta.get("thumb_src") or "maxresdefault"
    try:
        data = urllib.request.urlopen(f"https://i.ytimg.com/vi/{j['video_id']}/{src}.jpg", timeout=15).read()
    except urllib.error.HTTPError as e:
        if e.code != 404 or src != "maxresdefault":
            raise
        src = "hqdefault"  # 큰 썸네일이 없는 영상
        data = urllib.request.urlopen(f"https://i.ytimg.com/vi/{j['video_id']}/{src}.jpg", timeout=15).read()
    h, old = hashlib.md5(data).hexdigest(), meta.get("thumb_md5")
    meta.update(thumb_md5=h, thumb_src=src)
    if not old or old == h:
        return False
    base = os.path.splitext(j["filepath"])[0]
    cur = next((base + e for e in THUMB_EXT if os.path.exists(base + e)), None)
    keep = extra(j["video_id"], f"thumb-{datetime.now():%Y%m%d-%H%M}{os.path.splitext(cur)[1] if cur else '.jpg'}")
    if cur:
        os.makedirs(EXTRA, exist_ok=True)
        shutil.copyfile(cur, keep)
    with open(base + ".jpg.tmp", "wb") as f:
        f.write(data)
    os.replace(base + ".jpg.tmp", base + ".jpg")
    if cur and cur != base + ".jpg":
        rm(cur)
    q("INSERT INTO history(video_id, t, kind, old) VALUES(?,?,?,?)", (j["video_id"], time.time(), "thumb", os.path.basename(keep) if cur else None))
    return True


def claim(live, yt, cz):
    """대기 중인 작업 하나 가져오기. yt/cz = 유튜브/치지직 각각 동시에 돌릴 수 있는 최대 개수 (0 이면 그 플랫폼은 안 가져옴)
    개수 확인과 가져오기가 한 문장이라 여러 스레드가 동시에 불러도 한도를 넘지 않음"""
    cz_sql = "url LIKE '%chzzk.naver.com%'"
    running = "(SELECT COUNT(*) FROM jobs WHERE status='downloading' AND COALESCE(live,0)=? AND {})"
    r = q(f"""UPDATE jobs SET status='downloading', error=NULL, err_seen=0, started={time.time()}, cut=NULL WHERE id=(
             SELECT id FROM jobs WHERE status='queued' AND COALESCE(live,0)=? AND COALESCE(retry_at,0) <= {time.time()}
               AND (({cz_sql} AND {running.format(cz_sql)} < ?) OR (NOT {cz_sql} AND {running.format('NOT ' + cz_sql)} < ?))
             ORDER BY COALESCE(pri,0) DESC, id LIMIT 1) RETURNING *""", (live, live, cz, live, yt))  # "맨 앞으로" 한 것 먼저
    return r[0] if r else None


def forever(name, step):
    """작업 스레드는 예상 못 한 오류(DB 잠김 등)가 나도 죽지 않고 기록 후 계속."""
    while True:
        try:
            step()
        except Exception as e:
            log(f"{name} 오류 (30초 후 계속): {str(e)[:150]}")
            time.sleep(30)


def free_space(path):
    while not os.path.exists(path):  # 아직 안 만든 폴더면 있는 상위 폴더 기준
        path = os.path.dirname(path)
    return path, shutil.disk_usage(path).free


def low_disk(s):
    """이 작업의 저장 위치 남은 공간이 설정값(min_free_gb)보다 적으면 True. 처음 걸릴 때만 기록.
    ponytail: 한 디스크가 차면 그 대기열 맨 앞 영상이 막혀 다른 디스크 영상도 기다림 — 디스크별로 나눌 필요가 생기면 claim 에서 거르기"""
    path, free = free_space(safe_dir(s["folder"]))
    low = free < float(s["min_free_gb"]) * 1e9
    if low and STATE.get("disk_low") != path:
        log(f"디스크 공간 부족 → 새 다운로드 멈춤: {path.replace(HOST, '') or '/'} 남은 {free / 1e9:.1f}GB (설정 {s['min_free_gb']}GB)")
    STATE["disk_low"] = path if low else None
    return low


CLAIM_LOCK = threading.Lock()


def worker(slot, live=0):
    forever(f"{'라이브 녹화' if live else '다운로드'} {slot + 1}", lambda: worker_step(slot, live))


def job_thread(job, s, dl):
    try:
        run_job(job, s, dl)
        if job["id"] in MERGE_AFTER:
            MERGE_AFTER.discard(job["id"])
            auto_merge(job)
    except Exception as e:  # 예상 못 한 오류로 이 영상이 '다운로드 중'으로 멈춰 있지 않게
        q("UPDATE jobs SET status='error', error=?, finished=? WHERE id=? AND status='downloading'",
          (f"내부 오류: {e}"[:500], time.time(), job["id"]))
        log(f"내부 오류: {job['title']} — {str(e)[:150]}")
    finally:
        dl.set()
        try:  # 이 스레드가 쓴 로그인 쿠키 복사본 정리 (작업마다 새 스레드라 안 지우면 계정 정보 복사본이 계속 쌓임)
            os.remove(f"/tmp/cookies-{threading.get_ident()}.txt")
        except OSError:
            pass


def worker_step(slot, live):
    while True:
        s = settings()
        # 유튜브 차단 일시정지·하루 한도는 유튜브에만 (치지직은 무관)
        yt_ok = not paused() and (live or done_today() < int(s["daily_limit"]))
        if live:
            yt, cz = min(int(s["live_concurrency"]), MAX_PARALLEL), min(int(s["chzzk_live_concurrency"]), MAX_PARALLEL)
        else:
            yt, cz = min(int(s["concurrency"]), MAX_PARALLEL), min(int(s["chzzk_concurrency"]), MAX_PARALLEL)
        # 영상 사이 쉬기(next_at)가 안 끝났으면 유튜브는 안 가져옴. 예전엔 방금 받은 스레드만 쉬고 나머지 스레드가 5초 안에
        # 다음 영상을 가져가서, 설정한 쉬는 시간(15~45초)이 지켜지지 않았음 (유튜브 차단 위험)
        if not live and s["hold"] == "1":  # '받기 멈춤': 새 영상을 시작하지 않음 (녹화는 놓치면 다시 못 받으니 계속)
            yt = cz = 0
        with CLAIM_LOCK:  # 쉬는 시간 확인 → 가져오기 → 다음 쉬는 시간 정하기를 한 번에 (스레드 여럿이 같은 순간에 통과해 한꺼번에 시작하지 않게)
            yt = yt if yt_ok and (live or time.time() >= STATE["next_at"]) else 0
            job = claim(live, yt, cz)
            if job and not live and platform_of(job["url"]) == "youtube":
                # 유튜브 영상을 시작할 때도 쉬는 시간만큼 간격을 둠 → 동시 받기가 2개 이상이어도 한꺼번에가 아니라 하나씩 시차를 두고 시작
                STATE["next_at"] = time.time() + random.uniform(float(s["sleep_min"]), float(s["sleep_max"]))
        if not job:
            time.sleep(5)
            continue
        try:
            s = job_settings(job)
            if low_disk(s):  # 꽉 찬 디스크에 받으면 반쯤 받다 깨짐 → 대기열로 돌려놓고 1분 뒤 다시 확인
                q("UPDATE jobs SET status='queued' WHERE id=?", (job["id"],))
                time.sleep(60)
                continue
            # 받기는 따로 스레드에서 (진단 파일에 작업마다 스레드가 보임). 끝나면 dl 신호 → 이 스레드는 다음 영상을 받으러 감
            dl = threading.Event()
            threading.Thread(target=job_thread, args=(job, s, dl), daemon=True, name=f"작업 #{job['id']}").start()  # 진단 파일에서 어느 영상인지
            dl.wait()
            if live:  # 녹화가 끝남 → 방송이 이어지면 바로 이어서 녹화
                continue_live(job)
        except Exception as e:  # 예상 못 한 오류로 스레드가 다시 시작돼도 이 영상이 '다운로드 중'으로 멈춰 있지 않게
            q("UPDATE jobs SET status='error', error=?, finished=? WHERE id=? AND status='downloading'",
              (f"내부 오류: {e}"[:500], time.time(), job["id"]))
            raise
        if not live and platform_of(job["url"]) == "youtube":  # 영상 사이 쉬기는 유튜브 봇 감지용
            STATE["next_at"] = time.time() + random.uniform(float(s["sleep_min"]), float(s["sleep_max"]))  # 쉬는 동안에도 이 스레드는 치지직을 받을 수 있음


def gap_replays(sub):
    """생방송만 구독(다시보기는 안 받음)한 치지직 채널: 최근 3일 안에 녹화가 끊겼던 방송이 있으면 그 방송의 다시보기만 찾아 받음 → 받은 개수"""
    cid = CHZZK_CH_RE.match(sub["url"].strip()).group(1)
    live_url = f"https://chzzk.naver.com/live/{cid}"
    opens = {r["live_open"] for r in q(f"""SELECT DISTINCT live_open FROM jobs WHERE url=? AND live=1 AND status='done' AND live_open IS NOT NULL
                                          AND finished > ? AND {CUT_SQL}""", (live_url, time.time() - 3 * 86400))}
    opens -= {r["live_open"] for r in q("SELECT live_open FROM jobs WHERE url LIKE 'https://chzzk.naver.com/video/%' AND live_open IS NOT NULL")}
    if not opens:
        return 0
    added = 0
    for v in chzzk_api(f"/v1/channels/{cid}/videos?sortType=LATEST&pagingType=PAGE&page=0&size=10")["data"]:
        no = str(v["videoNo"])
        if v.get("videoType") != "REPLAY" or q("SELECT 1 FROM jobs WHERE video_id=?", (no,)):
            continue
        opened = replay_open(no)  # 방송 시작 시각은 기억 (예전엔 한 번 확인한 다시보기는 다시 안 봐서, 나중에 끊긴 녹화가 생겨도 못 메웠음)
        if opened in opens:
            added += add_entries([{"id": no, "url": f"https://chzzk.naver.com/video/{no}", "title": v.get("videoTitle"),
                                   "thumbnail": v.get("thumbnailImageUrl"), "duration": v.get("duration"), "open_date": opened}],
                                 "videos", sub["id"], filt=False)
            log(f"녹화가 끊겼던 방송 → 다시보기로 빈 곳 메움: {v.get('videoTitle')}")
    return added


def drop_recordings(opened, sub_id=None):
    """다시보기로 빈 곳을 메운 방송의 끊긴 녹화본(조각 전부) 지우기 — 설정 gap_keep_rec=0 일 때.
    같은 구독(채널)의 녹화만: 방송 시작 시각이 초까지 같은 다른 채널 녹화를 지우지 않게"""
    for r in q("SELECT id, filepath, title FROM jobs WHERE live=1 AND status='done' AND live_open=? AND (? IS NULL OR sub_id=?)", (opened, sub_id, sub_id)):
        for f in glob.glob(glob.escape(os.path.splitext(r["filepath"])[0]) + ".*") if r["filepath"] else []:
            rm(f)
        q("DELETE FROM jobs WHERE id=?", (r["id"],))
        log(f"다시보기로 메웠으니 끊긴 녹화본 삭제: {r['title']}")


def check_sub(sub, s):
    found, err = 0, None
    if s["gap_fill"] == "1" and CHZZK_CH_RE.match(sub["url"].strip()) and "streams" in (sub["kinds"] or "") and "videos" not in (sub["kinds"] or ""):
        try:
            found += gap_replays(sub)
        except Exception as e:
            log(f"다시보기로 빈 곳 메우기 확인 실패: {sub['name']} — {str(e)[:100]}")
    for u in sub_urls(sub):
        try:
            # 재생목록은 보통 오래된 순이라 새 영상이 끝에 붙음 → 전체를 봄 (이미 있는 건 건너뜀). ponytail: 아주 긴 재생목록은 확인이 느림
            # 새 구독 첫 확인(last_checked=0)은 사용자가 직접 한 것 → 지운 영상도 받음. '지금 확인'은 1 이라 지운 영상은 그대로 건너뜀
            found += enqueue(u, sub["id"], None if "list=" in u else int(s["sub_fetch_limit"]), skip_removed=bool(sub["last_checked"]))[0]
        except Exception as e:
            if "does not have a" in str(e):  # 숏츠/라이브 탭이 없는 채널 → 정상
                continue
            err = str(e)[:300]
            if BOT_RE.search(err) and platform_of(sub["url"]) == "youtube":  # 치지직 오류로 유튜브를 쉬게 하지 않음
                cooldown(err)
                break
        time.sleep(random.uniform(3, 8))  # 탭(동영상/숏츠/라이브) 사이 대기
    q("UPDATE subs SET last_checked=?, last_error=?, last_found=? WHERE id=?", (time.time(), err, found, sub["id"]))
    log(f"구독 확인: {sub['name']} — 새 영상 {found}개" + (f" (오류: {err[:80]})" if err else ""))


def find_missing(ids, known, limit):
    """유튜브 최신순 id 중 놓친 영상 = 이미 기록된 것 중 가장 오래된 것보다 새로운데 기록이 없는 것.
    그보다 오래된 건 구독 전 영상이라 제외. 기록이 하나도 없으면 최신 limit 개 기준."""
    idx = [i for i, v in enumerate(ids) if v in known]
    return [v for v in ids[:idx[-1] if idx else limit] if v not in known]


def file_issue(job):
    try:
        return file_issue_(job)
    except (OSError, subprocess.SubprocessError, ValueError):  # 느린 NAS 의 검사 시간 초과 · 검사 도중 파일이 사라짐 → 이 파일은 이번엔 건너뜀
        return None


def file_issue_(job):
    p = job["filepath"]
    if not p or not os.path.exists(p):
        return "파일 없음 (삭제/이동됨)"
    if os.path.getsize(p) == 0:
        return "빈 파일"
    meta = json.loads(job["meta"] or "{}")
    if meta.get("size") and os.path.getsize(p) != meta["size"]:  # 길이는 헤더 값이라 잘린 파일도 정상으로 나옴 → 크기로 확인
        return f"파일 크기 변경됨 ({os.path.getsize(p) / 1e6:.1f}MB / 완료 당시 {meta['size'] / 1e6:.1f}MB) - 손상 가능"
    if (got := probe_duration(p)) <= 0:
        return "재생 불가 (손상)"
    want = meta.get("duration")
    if want and not job["live"] and abs(got - want) > max(3, want * 0.03):
        return f"길이 불일치 ({got:.0f}초 / 원본 {want}초) - 일부만 받아졌을 수 있음"
    return None


def audit_hours(s):
    return sorted({int(h) for h in s["audit_hours"].split(",") if digits(h.strip()) and int(h) < 24})


def audit_due(hours, last, now=None):
    now = now or datetime.now()
    return any(last < t.timestamp() <= now.timestamp()
               for t in (now.replace(hour=h, minute=0, second=0, microsecond=0) for h in hours))


def next_audit(hours, now=None):
    now = now or datetime.now()
    ts = [now.replace(hour=h, minute=0, second=0, microsecond=0) for h in hours]
    return min(t if t > now else t + timedelta(days=1) for t in ts).timestamp() if ts else None


def mark_source_gone(sub_id, kind, listed):
    """점검 때 이미 받아 온 채널 목록(최신 N개)으로 '원본이 사라진' 받은 영상 표시 → [{id, title}] (새로 요청하지 않음).
    목록에 있는 받은 영상 중 가장 오래된 업로드 날짜보다 새로운데 목록에 없으면 삭제 · 비공개 등으로 사라진 것.
    다시 목록에 나오면 표시를 지움. 표시만 할 뿐 파일은 그대로 (치지직 생방송 녹화는 목록에 없으므로 제외)"""
    rows = [r | {"m": json.loads(r["meta"] or "{}")} for r in q(
        "SELECT id, title, video_id, meta FROM jobs WHERE sub_id=? AND kind=? AND status='done' AND video_id NOT LIKE 'chzzk-live-%'", (sub_id, kind))]
    dates = [r["m"]["upload_date"] for r in rows if r["video_id"] in listed and r["m"].get("upload_date")]
    if not dates:
        return []
    floor, gone = min(dates), []
    for r in rows:
        m = r["m"]
        if r["video_id"] in listed:
            if m.pop("source_gone", None):
                q("UPDATE jobs SET meta=? WHERE id=?", (json.dumps(m, ensure_ascii=False), r["id"]))
        elif (m.get("upload_date") or "") > floor:
            if not m.get("source_gone"):
                m["source_gone"] = time.time()
                q("UPDATE jobs SET meta=? WHERE id=?", (json.dumps(m, ensure_ascii=False), r["id"]))
                log(f"원본이 채널에서 사라짐 (받은 파일은 그대로): {r['title']}")
            gone.append({"id": r["id"], "title": r["title"]})
    return gone


def run_audit(s):
    """유튜브 ↔ 다운로드 기록 비교, 파일 상태 확인, 실패 재시도. 구독 확인 스레드에서 차례로 실행."""
    STATE["auditing"] = True
    started, res = time.time(), {"subs": [], "missing_added": 0, "gone": []}
    log("다운로드 점검 시작")
    try:
        removed = {r["video_id"] for r in q("SELECT video_id FROM removed")}
        known = {r["video_id"] for r in q("SELECT video_id FROM jobs")} | removed  # 지운 영상은 '놓친 영상' 아님 (몇 개 건너뛰었는지는 표시)
        for sub in q("SELECT * FROM subs WHERE enabled=1 ORDER BY name"):
            plat = platform_of(sub["url"])
            if paused() and plat == "youtube":  # 유튜브 차단 중엔 유튜브만 건너뜀 (예전엔 여기서 멈춰 치지직 비교도 안 했음)
                res["aborted"] = "유튜브 차단 신호로 유튜브 비교는 건너뜀 (치지직은 계속)"
                continue
            r = {"name": sub["name"], "platform": plat, "listed": 0, "missing": 0, "removed": 0, "error": None}
            for u in sub_urls(sub):
                try:
                    entries, _, kind = list_entries(u, AUDIT_DEPTH)
                except Exception as e:
                    if "does not have a" not in str(e):  # 숏츠/라이브 탭 없는 채널은 정상
                        r["error"] = str(e)[:200]
                        if BOT_RE.search(r["error"]) and plat == "youtube":
                            cooldown(r["error"])
                            break
                    continue
                miss = set(find_missing([e["id"] for e in entries], known, int(s["sub_fetch_limit"])))
                r["listed"] += len(entries)
                r["removed"] += sum(e["id"] in removed for e in entries)
                r["missing"] += add_entries([e for e in entries if e["id"] in miss], kind, sub["id"])
                if "list=" not in u:  # 재생목록은 보통 오래된 순이고 앞 N개만 본 것 → 그 뒤 영상을 '사라짐'으로 잘못 표시했음
                    res["gone"] += mark_source_gone(sub["id"], kind, {e["id"] for e in entries})
                time.sleep(random.uniform(3, 8))  # 탭 사이 대기
            res["subs"].append(r)
            res["missing_added"] += r["missing"]
            time.sleep(random.uniform(5, 15))  # 채널 사이 대기

        # ponytail: 완료 파일 전체를 매번 ffprobe - 수만 개가 되면 최근 N일치만 검사하도록 바꾸면 됨
        done = q("SELECT id, title, filepath, meta, live, url, thumb, video_id, finished, sub_id, opts FROM jobs WHERE status='done'")
        res["files_checked"] = len(done)
        res["files_by"] = collections.Counter(platform_of(j["url"]) for j in done)  # 화면에서 플랫폼별로 볼 때
        res["file_issues"] = [{"id": j["id"], "title": j["title"], "issue": i} for j in done if (i := file_issue(j))]
        # 썸네일 파일이 없는 받은 영상은 다시 받아 둠 (예전 버전에서 빠졌거나 지워진 것). ponytail: 한 번 점검에 500개까지 — 남으면 다음 점검에 이어서
        fixed = 0
        for j in done:
            try:
                fixed += bool(j["filepath"]) and fixed < 500 and fix_thumb(j)
            except Exception as e:
                log(f"썸네일 다시 받기 실패: {j['title']} — {str(e)[:80]}")
        res["thumbs_fixed"] = fixed
        res |= recheck_recent(s, done)

        # 생방송은 제외: 나중에 다시 받으면 그때 하고 있는 방송을 녹화하게 됨 (끊긴 녹화는 continue_live 가 바로 이어 받음)
        retry = q("UPDATE jobs SET status='queued', progress=0, error=NULL, retries=COALESCE(retries,0)+1 "
                  "WHERE status='error' AND COALESCE(live,0)=0 AND COALESCE(retries,0) < ? RETURNING id, url", (MAX_RETRIES,))
        res["retried"] = len(retry)
        res["retried_by"] = collections.Counter(platform_of(j["url"]) for j in retry)
        res["gave_up"] = q("SELECT id, title, error FROM jobs WHERE status='error'")
    except Exception as e:
        # 점검이 중간에 실패해도 기록은 남김. 안 남기면 '점검할 시각이 지났는데 점검 기록이 없음'이 그날 내내 참이라
        # 30초마다 점검을 처음부터 다시 돌렸음 (그때마다 모든 구독 채널을 유튜브에 다시 물어봄 → 차단 위험)
        res["aborted"] = f"점검이 중간에 멈춤: {str(e)[:200]}"
        log(f"다운로드 점검 오류: {str(e)[:150]}")
    finally:
        STATE["auditing"] = False
    for k in ("file_issues", "gave_up"):
        res.setdefault(k, [])
    res.setdefault("retried", 0)
    q("INSERT INTO audits(started, finished, result) VALUES(?,?,?)", (started, time.time(), json.dumps(res, ensure_ascii=False)))
    q("DELETE FROM audits WHERE id NOT IN (SELECT id FROM audits ORDER BY id DESC LIMIT 30)")
    log(f"다운로드 점검 완료: 놓친 영상 {res['missing_added']}개 추가, 파일 문제 {len(res['file_issues'])}개, "
        f"실패 재시도 {res['retried']}개, 포기 {len(res['gave_up'])}개" + (f", 썸네일 다시 받음 {res['thumbs_fixed']}개" if res.get("thumbs_fixed") else "")
        + (f", 더 높은 화질로 다시 받음 {res['upgraded']}개" if res.get("upgraded") else "") + (f", 썸네일 바뀜 {res['thumbs_changed']}개" if res.get("thumbs_changed") else ""))


def recheck_recent(s, done, now=None):
    """최근 받은 유튜브 영상 다시 보기 (다운로드 점검 때):
    · 썸네일: 30일 안에 받은 것 300개까지 — 올린 사람이 바꿨으면 예전 것을 남기고 새것으로 (i.ytimg 그림만 받음, 유튜브 페이지는 안 열음)
    · 화질 (설정 '화질 올려 받기'): 7일 안에 받았는데 고른 화질보다 낮게 받힌 것 — 막 올라온 영상은 고화질 처리가 늦어 낮은 화질만 있을 때가 있음.
      더 높은 화질이 생겼으면 다시 받음. 영상마다 하루 한 번 · 세 번까지, 한 점검에 10개까지 (유튜브에 묻는 요청이라 적게)"""
    now = now or time.time()
    yt = [j for j in done if platform_of(j["url"]) == "youtube" and not j["live"] and j["filepath"] and re.fullmatch(r"[\w-]{11}", j["video_id"] or "")
          and (j["finished"] or 0) > now - 30 * 86400]
    changed = checked = upgraded = 0
    for j in sorted(yt, key=lambda j: -(j["finished"] or 0))[:300]:
        m = json.loads(j["meta"] or "{}")
        before = dict(m)
        try:
            changed += check_thumb(j, m)
        except Exception as e:
            log(f"썸네일 바뀜 확인 실패: {j['title']} — {str(e)[:80]}")
        up = s.get("upgrade") == "1" and (j["finished"] or 0) > now - 7 * 86400 and checked < 10 and not paused()
        cur, want = short_side(m.get("resolution")), int(job_settings(j)["max_height"] or 0) if up else 0
        if up and cur and cur < 2160 and not (want and cur >= want) and m.get("up_n", 0) < 3 and now - m.get("up_at", 0) > 20 * 3600:
            checked += 1
            m.update(up_n=m.get("up_n", 0) + 1, up_at=now)
            try:
                best = best_height(j, want)
                if best > cur:
                    q("UPDATE jobs SET meta=? WHERE id=?", (json.dumps(m, ensure_ascii=False), j["id"]))
                    redownload(j["id"])
                    upgraded += 1
                    log(f"더 높은 화질이 생겨 다시 받음 ({cur}p → {best}p): {j['title']}")
                    continue
            except HTTPException:
                pass
            except Exception as e:
                if BOT_RE.search(str(e)):
                    cooldown(str(e))
                    checked = 10  # 이번 점검의 화질 확인은 그만
                log(f"화질 확인 실패: {j['title']} — {str(e)[:80]}")
            time.sleep(random.uniform(3, 8))
        if m != before:
            q("UPDATE jobs SET meta=? WHERE id=? AND status='done'", (json.dumps(m, ensure_ascii=False), j["id"]))
        time.sleep(0.2)
    return {"thumbs_changed": changed, "upgraded": upgraded}


def scheduler():
    forever("구독 확인", scheduler_step)


def recording(cid):
    """이 채널을 녹화 중(대기 포함)이거나 방금(1분 안) 녹화가 끝나 이어서 녹화할 참이면 True → 새 녹화를 또 만들지 않음.
    예전엔 방송 중 제목을 바꾸는 등으로 방송 ID 가 바뀌면 같은 방송을 새 녹화(새 폴더)로 또 받았음"""
    url = f"https://chzzk.naver.com/live/{cid}"
    return REC_END.get(url, 0) > time.time() - 60 or bool(q(
        "SELECT 1 FROM jobs WHERE url=? AND live=1 AND status IN ('queued','downloading') LIMIT 1", (url,)))


KILLED = set()  # 감시자가 멈춰서 정리한 작업 → 오류를 일시적 오류로 (조금 뒤 다시 · 녹화는 이어서)
WD = {}  # 감시자: job → (마지막으로 본 진행 상태, 그 상태가 처음 보인 시각)
ACTIVE = set()  # 지금 실제로 돌고 있는 run_job (스레드가 사라진 '받는 중' 작업 찾기용)


WD_TICKS = {}  # 감시자: 작업별 ffmpeg 가 쓴 CPU 시간 (직전 1분)


def cpu_ticks(vid):
    """'[영상ID]' ffmpeg 들이 지금까지 쓴 CPU 시간 합 (클럭 틱, 보통 1초 = 100)"""
    n = 0
    for pid, _ in procs(b"ffmpeg", vid):
        try:
            with open(f"/proc/{pid}/stat") as f:
                n += sum(map(int, f.read().rsplit(")", 1)[1].split()[11:13]))  # utime · stime (이름에 공백 · 괄호가 있어도 안전)
        except (OSError, ValueError):
            pass
    return n


def thread_stacks(depth=None):
    """스레드마다 지금 실행 중인 코드 줄 (depth = 안쪽 몇 줄만)"""
    names = {t.ident: t.name for t in threading.enumerate()}
    return "\n".join(f"--- {names.get(i, i)}\n" + "".join(traceback.format_stack(f)[-depth if depth else 0:])
                     for i, f in sys._current_frames().items())


def snapshot(why):
    """멈춤으로 정리하기 직전의 프로세스 · 스레드 상태를 stall-날짜.log 에 (진단 파일에 들어감). 지나간 멈춤도 원인을 볼 수 있게"""
    try:
        with open(os.path.join(LOG_DIR, time.strftime("stall-%Y-%m-%d.log")), "a", encoding="utf-8") as f:
            f.write(f"===== {time.strftime('%m-%d %H:%M:%S')} {why}\n[프로세스]\n{diag_procs()}\n[스레드]\n{thread_stacks(4)}\n")
    except OSError:
        pass


def watchdog_step():
    """1분마다 '받는 중' 작업 전부 확인: 진행(받은 양 · 저장 %)이 정해진 시간 동안 전혀 안 바뀌면 그 작업의 ffmpeg · aria2c 를 끝냄
    → 생방송은 녹화분 보존 + 이어서 녹화, 다운로드는 조금 뒤 다시 받기 (작업별 감시가 어떤 이유로든 죽어도 살아남)
    스레드가 사라진 채 '받는 중'으로 남은 작업은 대기열로 되돌림"""
    prune_logs()  # 오래 켜 두면 로그가 LOG_DAYS 넘게 쌓였음 (예전엔 시작할 때만 정리)
    if STATE.get("restart_after") and not live_recording():
        log("녹화가 모두 끝나 업데이트(재시작)합니다")
        threading.Timer(1, os._exit, (0,)).start()
    now = time.time()
    rows = q("SELECT id, video_id, title, live FROM jobs WHERE status='downloading'")
    for r in rows:
        jid, st = r["id"], LIVE.get(r["id"], {})
        if jid in MERGING:
            WD.pop(jid, None)
            continue
        sig = (st.get("status"), st.get("bytes"), round(st.get("progress") or 0, 1), jid in ACTIVE)
        kind = "save" if st.get("status") == "saving" else "live" if r["live"] else "download"
        if kind != "live":  # 다 받은 뒤 후처리(큰 파일 mp4 정리 · 자막 넣기 등)는 진행 표시가 없음 → ffmpeg 가 CPU 를 쓰고 있으면 진행 중
            # (예전엔 30GB 넘는 영상의 mp4 정리가 20분을 넘겨 '멈춤'으로 강제 종료 → 처음부터 다시 받기를 반복했음)
            t, t0 = cpu_ticks(r["video_id"]), WD_TICKS.get(jid)
            WD_TICKS[jid] = t
            if t0 is not None and t - t0 > 100:  # 1분에 CPU 1초 넘게 = 일하는 중
                WD[jid] = (sig, now)
                continue
        if WD.get(jid, (None,))[0] != sig:
            WD[jid] = (sig, now)
            continue
        idle = now - WD[jid][1]
        if jid not in ACTIVE and idle >= 120:  # 받기 스레드가 없음 (예상 못 한 오류로 사라짐)
            if r["live"]:
                keep_partial(r["video_id"], job_settings(q("SELECT * FROM jobs WHERE id=?", (jid,))[0]))
            q("UPDATE jobs SET status='queued' WHERE id=? AND status='downloading'", (jid,))
            log(f"받기 스레드가 사라진 작업 → 대기열로 되돌림: {r['title']}")
            WD.pop(jid, None)
            continue
        if idle >= WATCHDOG_SEC[kind]:
            snapshot(f"감시자: {int(idle)}초 진행 없음 ({kind}) #{jid} {r['title']} — 진행 상태 {st}")
            killed = [pid for exe in (b"ffmpeg", b"aria2c") for pid, _ in procs(exe, r["video_id"])]
            if killed:
                KILLED.add(jid)
            for pid in killed:
                kill(pid)
            log(f"{int(idle // 60)}분째 진행 없음 → 멈춰서 정리함 ({'녹화분 보존 · 이어서 녹화' if r['live'] else '조금 뒤 다시'}): {r['title']}"
                + ("" if killed else " (정리할 프로그램 없음)"))
            WD[jid] = (sig, now)  # 다음 판단은 다시 처음부터
    for jid in (set(WD) | set(WD_TICKS)) - {r["id"] for r in rows}:
        WD.pop(jid, None)
        WD_TICKS.pop(jid, None)
    time.sleep(60)


WATCH_ERR = set()  # 방송 확인이 실패하고 있는 치지직 구독


def chzzk_watch_step():
    """구독한 치지직 채널(생방송 체크)의 방송 시작을 10초마다 확인 → 바로 녹화.
    방송 상태 API 하나만 부르는 가벼운 요청이라 유튜브 같은 차단 걱정 없음"""
    for sub in q("SELECT id, url, name FROM subs WHERE enabled=1 AND url LIKE '%chzzk.naver.com%' AND kinds LIKE '%streams%'"):
        try:  # 채널 하나의 확인이 실패해도(없어진 채널 404 · 잠깐 끊긴 네트워크) 나머지 채널은 계속 감시
            # (예전엔 여기서 멈추고 30초 뒤 처음부터 다시 → 목록에서 그 채널 뒤에 있는 채널은 방송을 시작해도 녹화가 안 됐음)
            if (m := CHZZK_CH_RE.match(sub["url"].strip())) and not recording(m.group(1)) and add_entries(chzzk_live(m.group(1)), "streams", sub["id"]):
                log(f"치지직 방송 시작 → 녹화: {sub['name']}")
            WATCH_ERR.discard(sub["id"])
        except Exception as e:
            if sub["id"] not in WATCH_ERR:  # 같은 문구를 10초마다 남기지 않게 처음 한 번만
                log(f"치지직 방송 확인 실패 (다른 채널은 계속 감시): {sub['name']} — {str(e)[:100]}")
            WATCH_ERR.add(sub["id"])
    time.sleep(CHZZK_LIVE_SEC)


def scheduler_step():
    while True:
        if time.time() - STATE.get("updates", {}).get("checked", 0) > UPDATE_CHECK_SEC:
            check_updates()
        s = settings()
        last = q("SELECT COALESCE(MAX(started), 0) t FROM audits")[0]["t"]
        # 유튜브 차단 중에도 점검은 함 (유튜브 비교만 건너뜀) — 예전엔 차단 중이면 점검 자체를 안 해서 치지직도 점검되지 않았음
        if STATE.pop("audit_now", False) or audit_due(audit_hours(s), last):
            run_audit(s)
        for sub in q("SELECT * FROM subs WHERE enabled=1 ORDER BY last_checked"):
            if paused() and platform_of(sub["url"]) == "youtube":  # 유튜브 차단 중엔 유튜브 구독만 쉼 (예전엔 치지직 구독 확인도 같이 멈췄음)
                continue
            if time.time() >= next_check(sub, s):
                check_sub(sub, s)
                time.sleep(random.uniform(5, 15))  # 채널 사이 대기
        WAKE.wait(60)
        WAKE.clear()


def versions():
    v = {"yt-dlp": yt_dlp.version.__version__}
    for name, cmd in (("ffmpeg", ["ffmpeg", "-version"]), ("deno", ["deno", "--version"])):
        try:
            v[name] = subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.split("\n")[0][:60]
        except Exception:
            v[name] = None
    return v


GITHUB_REPO = "aodrha03/chitube"  # 새 버전 알림에 쓰는 저장소


def ver(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3])  # "2026.08.19" / "deno 2.9.7 (...)" → 숫자 3개


def check_updates():
    """설치된 버전과 최신 버전 비교. yt-dlp·deno 는 컨테이너 재시작 때 자동 갱신, ffmpeg 는 이미지 재빌드 때 갱신."""
    def latest(url, pick):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "chitube"})
            with urllib.request.urlopen(req, timeout=15) as r:
                return pick(json.load(r))
        except Exception:
            return None

    items = [
        {"name": "yt-dlp", "current": VERSIONS.get("yt-dlp"), "how": "restart",
         "latest": latest("https://pypi.org/pypi/yt-dlp/json", lambda d: d["info"]["version"])},
        {"name": "deno", "current": VERSIONS.get("deno"), "how": "restart",
         "latest": latest("https://api.github.com/repos/denoland/deno/releases/latest", lambda d: d["tag_name"])},
        {"name": "ffmpeg", "current": VERSIONS.get("ffmpeg"), "how": "rebuild", "latest": None},
        # 치튜브 자체: GitHub 의 최신 릴리스 (새 버전은 릴리스 페이지에서 받아 덮어쓰고 다시 빌드)
        {"name": "치튜브", "current": APP_VERSION, "how": "release", "url": f"https://github.com/{GITHUB_REPO}/releases/latest",
         "latest": latest(f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest", lambda d: d["tag_name"])},
    ]
    for i in items:
        i["outdated"] = bool(i["current"] and i["latest"]) and ver(i["latest"]) > ver(i["current"])
        if i["outdated"] and not any(x["name"] == i["name"] and x.get("outdated") for x in STATE.get("updates", {}).get("items", [])):
            log(f"업데이트 있음: {i['name']} {i['latest'].lstrip('v')} (설치됨 {'.'.join(map(str, ver(i['current'])))})")
    STATE["updates"] = {"checked": time.time(), "items": items}


def start(name, f, *args):
    THREADS[name] = threading.Thread(target=f, args=args, daemon=True, name=name)
    THREADS[name].start()


def kept_or_none(j):
    """시작할 때 끊긴 녹화분 보존. 저장 폴더를 못 쓰면(서버 루트 연결을 뺌 등) 프로그램이 아예 안 켜지는 대신 그 녹화만 건너뜀"""
    try:
        return keep_partial(j["video_id"], job_settings(j))
    except (ValueError, OSError) as e:
        log(f"끊긴 녹화분을 찾지 못함: {j['title']} — {e}")
        return None


@asynccontextmanager
async def lifespan(app):
    os.makedirs(CONFIG, exist_ok=True)
    init_db()
    tidy = []  # 녹화는 끝나고 mp4 로 저장하던 중 재시작됨 → 다시 저장
    resume_live = []  # 재시작으로 끊긴 녹화 → 이어서 녹화할 것
    for j in q("SELECT * FROM jobs WHERE status='downloading' AND live=1"):
        if j["filepath"] and os.path.isfile(j["filepath"]):  # 녹화는 끝남 → 녹화본으로 완료, mp4 저장만 다시
            q("UPDATE jobs SET status='done', finished=? WHERE id=?", (time.time(), j["id"]))
            tidy.append(j["id"])
            log(f"재시작으로 끊긴 녹화 저장 → 다시 저장: {j['title']}")
        elif kept := kept_or_none(j):
            # 재시작으로 끊긴 녹화: 그때까지 녹화분은 그 작업의 '완료' 파일로 (끊김 표시), 방송이 이어지면 새 조각(-p2…)으로 이어서 녹화
            # (예전엔 같은 작업이 처음부터 다시 녹화해서, 재시작 전 녹화분이 목록에서 빠진 채 폴더에만 남았음 → 합치기 · 삭제에서도 빠짐)
            q("UPDATE jobs SET status='done', filepath=?, cut=?, finished=?, error=NULL WHERE id=?", (kept, time.time(), time.time(), j["id"]))
            resume_live.append(j)
            log(f"재시작으로 끊긴 녹화 → 녹화분 보존, 이어서 녹화: {j['title']}")
    q("UPDATE jobs SET status='queued' WHERE status='downloading'")  # 재시작 시 중단된 작업 복구
    sweep_temp()  # 강제 종료/취소로 남은 임시파일 정리
    VERSIONS.update(versions())
    tune_defaults()
    for i in range(MAX_PARALLEL * 2):  # 스레드는 공용, 플랫폼별 개수는 claim 에서 제한
        start(f"다운로드 {i + 1}", worker, i)
    for i in range(MAX_PARALLEL * 2):  # 유튜브·치지직 최대치만큼. 실제 개수는 claim 에서 설정값으로 제한
        start(f"라이브 녹화 {i + 1}", worker, i, 1)
    start("구독 확인", scheduler)
    start("치지직 방송 감시", forever, "치지직 방송 감시", chzzk_watch_step)
    start("작업 감시", forever, "작업 감시", watchdog_step)
    prune_logs()
    for jid in tidy:
        threading.Thread(target=finish_resumed, args=(jid,), daemon=True).start()
    for j in resume_live:  # 방송이 아직이면 새 조각으로 (방송 확인이 느릴 수 있어 뒤에서) + 끊긴 조각은 mp4 로 정리
        threading.Thread(target=continue_live, args=(j,), daemon=True).start()
        threading.Thread(target=finish_resumed, args=(j["id"],), daemon=True).start()
    threading.Thread(target=backfill_nfo, daemon=True).start()
    log("시작됨")
    yield
    # 종료(컨테이너 중지 · 서버 재부팅): 녹화 중인 ffmpeg 를 정상 종료('q') → 녹화분이 깔끔하게 저장되고 빨리 끝남
    # (다음 시작 때 녹화분 보존 → 방송이 이어지면 새 조각으로). 예전엔 Docker 가 강제로 끝낼 때까지 기다렸음
    for r in q("SELECT video_id FROM jobs WHERE status='downloading' AND live=1"):
        stop_recording(r["video_id"])
    log("종료")


app = FastAPI(lifespan=lifespan)


@app.exception_handler(Exception)
async def oops(request, e):
    """예상 못 한 오류도 이유를 화면에 (예전엔 화면에 '500' 숫자만 떴음) + 기록에 남김"""
    if isinstance(e, (OverflowError, RecursionError, UnicodeError)):  # 말이 안 되는 입력 (너무 큰 숫자 · 수천 겹 중첩 · 깨진 글자) → 서버 오류가 아니라 잘못된 요청
        return JSONResponse({"detail": "잘못된 요청입니다"}, 400)
    log(f"요청 처리 오류 {request.method} {request.url.path}: {type(e).__name__}: {str(e)[:200]}")
    return JSONResponse({"detail": f"서버 오류 ({type(e).__name__}): {str(e)[:200]}"}, 500)


# ── 문지기: 치튜브는 로그인 쿠키를 갖고 있고 서버 어느 폴더에나 저장할 수 있어, 화면을 여는 사람 = 그 권한을 가진 사람
PASSWORD = os.environ.get("CHITUBE_PASSWORD", "")  # 비우면 비밀번호 없이 (집 안 네트워크에서만 쓸 때). 밖에서 접속하게 열어 둔다면 꼭 설정
ALLOW_ORIGINS = {o.strip().lower() for o in os.environ.get("ALLOW_ORIGINS", "").split(",") if o.strip()}  # 주소를 바꿔 넘기는 리버스 프록시용 (예: tube.example.com). * = 검사 끔
AUTH_COOKIE = "chitube=" + hmac.new(PASSWORD.encode(), b"chitube", hashlib.sha256).hexdigest()


def cross_site(method, h, ws=False):
    """다른 사이트가 내 브라우저를 시켜 보낸 요청이면 True (그 사이트를 열기만 해도 로그인 초기화 · 재시작 · 취소를 시키거나,
    로그인용 브라우저 화면(웹소켓)에 붙어 로그인된 계정을 조작할 수 있었음). 읽기(GET)는 다른 사이트가 결과를 볼 수 없어 그대로.
    브라우저가 아닌 호출(curl · 스크립트)은 Origin 이 없어 그대로 통과"""
    if (method in ("GET", "HEAD", "OPTIONS") and not ws) or "*" in ALLOW_ORIGINS:
        return False
    if site := h.get("sec-fetch-site"):  # 브라우저가 직접 붙이는 값 (https · localhost 에서만 옴, 페이지가 못 바꿈)
        return site not in ("same-origin", "none")
    if (origin := h.get("origin")) is None:
        return False
    mine = {h.get("host", "").lower(), h.get("x-forwarded-host", "").split(",")[0].strip().lower()} | ALLOW_ORIGINS
    return urllib.parse.urlsplit(origin).netloc.lower() not in mine - {""}


LOCAL_HOST_RE = re.compile(r"[\d.]+|\[[0-9a-f:.]+\]|[^.]*|.+\.(local|lan|home|internal|home\.arpa|localdomain|ts\.net)")


def strange_host(h):
    """비밀번호 없이 쓰는데 접속 주소(Host)가 집 안 주소(IP · localhost · 점 없는 이름 · .local 등)도, ALLOW_ORIGINS 에 적은 주소도 아니면 True.
    'DNS 바꿔치기' 막기: 나쁜 사이트가 자기 도메인을 내 서버의 집 안 IP 로 돌리면 브라우저는 '같은 사이트'로 보고 그 사이트가
    치튜브를 마음대로 부릴 수 있음 (Origin 과 Host 가 둘 다 그 도메인이라 cross_site 검사는 통과). 비밀번호가 있으면 그 사이트는 비밀번호를 모르니 괜찮음"""
    if PASSWORD or "*" in ALLOW_ORIGINS:
        return False
    host = h.get("host", "").strip().lower()
    name = host if host.endswith("]") else host.rsplit(":", 1)[0] if ":" in host else host  # 포트 떼기 ([::1]:8945 · 이름:8945)
    return not (LOCAL_HOST_RE.fullmatch(name) or host in ALLOW_ORIGINS or name in ALLOW_ORIGINS)


AUTH_SLOW = asyncio.Lock()  # 틀린 비밀번호는 한 번에 하나씩만 기다렸다 답함 (여러 개를 동시에 넣어 보지 못하게)


def authed(h):
    """비밀번호를 정했으면(CHITUBE_PASSWORD) 맞는 비밀번호(브라우저 기본 로그인 창, 아이디는 아무거나)나 그 뒤에 받은 쿠키가 있어야"""
    if not PASSWORD:
        return True
    same = lambda a, b: hmac.compare_digest(a.encode(), b.encode())
    if any(same(c.strip(), AUTH_COOKIE) for c in h.get("cookie", "").split(";")):
        return True
    try:
        return same(base64.b64decode(h.get("authorization", "").removeprefix("Basic ")).decode().partition(":")[2], PASSWORD)
    except ValueError:
        return False


class Guard:
    """모든 요청(화면 · API · 로그인용 브라우저 웹소켓) 앞에서: 비밀번호 확인 → 다른 사이트가 시킨 요청 막기 → 보안 헤더 붙이기"""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        h = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
        ws = scope["type"] == "websocket"
        deny = None
        if not authed(h):
            deny = (401, "비밀번호가 필요합니다")
            if h.get("authorization"):
                async with AUTH_SLOW:
                    await asyncio.sleep(1)  # 틀린 비밀번호를 빠르게 계속 넣어 보지 못하게
        elif strange_host(h):
            deny = (403, "이 주소로는 비밀번호 없이 접속할 수 없습니다. .env 에 CHITUBE_PASSWORD(권장) 를 정하거나 ALLOW_ORIGINS 에 이 접속 주소를 적어 주세요 "
                         "(집 안 IP · localhost · .local 주소는 그대로 됩니다)")
        elif cross_site(scope.get("method", "GET"), h, ws):
            deny = (403, "다른 사이트에서 보낸 요청이라 막았습니다 (리버스 프록시를 쓴다면 Host 헤더를 그대로 넘기거나 ALLOW_ORIGINS 에 접속 주소를 적어 주세요)")
            log(f"다른 사이트에서 보낸 요청을 막음: {h.get('origin')} → {scope.get('path')}")
        if deny and ws:
            await receive()
            return await send({"type": "websocket.close", "code": 1008})
        if deny:
            body = json.dumps({"detail": deny[1]}, ensure_ascii=False).encode()
            await send({"type": "http.response.start", "status": deny[0], "headers": [
                (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                *([(b"www-authenticate", b'Basic realm="ChiTube", charset="UTF-8"')] if deny[0] == 401 else [])]})
            return await send({"type": "http.response.body", "body": body})

        async def out(m):
            if m["type"] == "http.response.start":
                m["headers"] = [*m.get("headers", []), (b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"SAMEORIGIN"),
                                (b"referrer-policy", b"same-origin"),  # 썸네일을 받아 올 때 내 서버 주소가 밖으로 안 나가게
                                *([(b"set-cookie", (AUTH_COOKIE + "; Path=/; HttpOnly; SameSite=Strict; Max-Age=31536000").encode())] if PASSWORD else [])]
            await send(m)
        await self.app(scope, receive, send if ws else out)


app.add_middleware(Guard)
# 화면: 내 서버 것만 실행 · 연결 (혹시 제목 등에 섞인 코드가 실행돼도 밖으로 못 내보내게). 썸네일만 밖(https)에서
CSP = ("default-src 'self'; img-src 'self' data: https:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; "
       "script-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'")


class Opts(BaseModel):
    max_height: str = ""
    folder: str = ""
    kinds: str = ""
    interval_min: str = ""
    title_inc: str = ""  # 구독 필터 (쉼표 구분)
    title_exc: str = ""
    min_min: str = ""    # 최소 길이(분)


class Url(Opts):
    url: str
    backfill: bool = False  # 구독할 때 기존 영상 전부 (처음 영상부터)
    force: bool = False     # 유튜브 봇 감지로 쉬는 중이어도 불이익을 확인하고 받기 (일시정지도 풀림)


@app.get("/")
def index():
    # no-cache: 업데이트 후에도 브라우저가 예전 화면을 보여 주지 않게 (매번 바뀌었는지 확인)
    return FileResponse(os.path.join(os.path.dirname(__file__), "index.html"), headers={"Cache-Control": "no-cache", "Content-Security-Policy": CSP})


JOB_FILTERS = {"active": "status='downloading'", "queued": "status='queued'", "done": "status='done'",
               "error": "status IN ('error','cancelled')"}  # 화면 상태 필터 (진행 중 / 대기 / 완료 / 오류·취소)


SORTS = {"new": "id DESC", "old": "id", "title": "title COLLATE NOCASE, id DESC",
         "size": "json_extract(meta, '$.size') DESC, id DESC", "duration": "json_extract(meta, '$.duration') DESC, id DESC",
         "upload": "json_extract(meta, '$.upload_date') DESC, id DESC", "channel": "json_extract(meta, '$.channel') COLLATE NOCASE, id DESC"}


@app.get("/api/jobs")
def jobs(sub: int | None = None, platform: str | None = None, status: str | None = None, search: str | None = None,
         page: int = 1, per: int = 300, sort: str = "new"):
    """page/per: 화면 아래 1,2,3… 페이지. 대기 목록은 받을 순서(오래된 것부터), 나머지는 최근 것부터"""
    cols = "id, video_id, url, title, sub_id, status, progress, error, err_seen, kind, live, thumb, cut, json_extract(meta, '$.source_gone') AS gone, json_extract(meta, '$.channel') AS channel, json_extract(meta, '$.duration') AS duration"  # meta(설명 등)는 상세에서만
    where, args = [], []
    if sub:
        where, args = ["sub_id=?"], [sub]
    if platform == "chzzk":
        where.append("url LIKE '%chzzk.naver.com%'")
    elif platform == "youtube":
        where.append("url NOT LIKE '%chzzk.naver.com%'")
    if search:
        where.append("(title LIKE ? OR json_extract(meta, '$.channel') LIKE ?)")  # 제목 또는 채널명
        args += [f"%{search}%"] * 2
    base = " AND ".join(where) or "1"
    counts = {r["status"]: r["n"] for r in q(f"SELECT status, COUNT(*) n FROM jobs WHERE {base} GROUP BY status", args)}
    if status in JOB_FILTERS:
        base += " AND " + JOB_FILTERS[status]
    per = max(1, min(per, 300))
    total = q(f"SELECT COUNT(*) n FROM jobs WHERE {base}", args)[0]["n"]
    order = "COALESCE(pri,0) DESC, id" if status == "queued" else SORTS.get(sort, "id DESC")  # 대기 목록 = claim 이 가져가는 순서
    rows = q(f"SELECT {cols} FROM jobs WHERE {base} ORDER BY {order} LIMIT ? OFFSET ?", args + [per, (max(page, 1) - 1) * per])
    for r in rows:
        r.update(live_state(r))
    s = settings()
    return {"jobs": rows, "counts": counts, "total": total, "wait": max(0, int(STATE["next_at"] - time.time())),
            # 대기열이 왜 안 움직이는지 화면이 알려 줄 수 있게: 받기 멈춤 · 남은 공간 부족 · 유튜브 하루 한도
            "hold": s["hold"] == "1", "disk_low": bool(STATE.get("disk_low")), "today": done_today(), "daily_limit": int(s["daily_limit"]),
            # 2초마다 오는 목록 응답에 실어 봇 감지 경고가 바로 뜨게
            "paused_until": STATE["paused_until"] if paused() else 0, "pause_reason": STATE["pause_reason"]}


class Bulk(BaseModel):
    ids: list[int]
    action: str  # cancel | retry | delete | delete_files | top


@app.post("/api/jobs/bulk")
def bulk(body: Bulk):
    """여러 영상 한 번에: 취소(녹화는 저장) / 다시 받기(오류·취소된 것만 — 완료된 건 파일을 지우므로 제외) / 목록에서 삭제"""
    done, ids = 0, list(dict.fromkeys(body.ids))
    parts = [ids[i:i + 500] for i in range(0, len(ids), 500)]
    marks = lambda part: ",".join("?" * len(part))
    # 흔한 경우는 한 번에: 파일이 없는 대기 영상 취소 · 파일이 없는 영상 지우기 (예전엔 하나씩 처리해 대기 1만 개 '모두 취소'에 40초 넘게 걸렸음)
    for part in parts if body.action == "cancel" else ():
        done += len(q(f"UPDATE jobs SET status='cancelled', error=NULL WHERE status='queued' AND filepath IS NULL AND id IN ({marks(part)}) RETURNING id", part))
    for part in parts if body.action == "delete" else ():
        cond = f"status IN ('queued','error','cancelled') AND filepath IS NULL AND id IN ({marks(part)})"
        q(f"INSERT OR REPLACE INTO removed(video_id, t, sub_id) SELECT video_id, ?, sub_id FROM jobs WHERE {cond}", [time.time(), *part])
        done += len(q(f"DELETE FROM jobs WHERE {cond} RETURNING id", part))
    now = {r["id"]: r["status"] for part in parts for r in q(f"SELECT id, status FROM jobs WHERE id IN ({marks(part)})", part)}  # 남은 것만 하나씩
    for jid in reversed(ids) if body.action == "top" else ids:  # 맨 앞으로: 뒤에서부터 올려 고른 순서 유지
        st = now.get(jid)
        if body.action == "top" and st == "queued":
            to_top(jid)
        elif body.action == "cancel" and st in ("queued", "downloading"):
            cancel(jid)
        elif body.action == "retry" and st in ("error", "cancelled"):
            try:
                redownload(jid)
            except HTTPException:  # 녹화 파일이 있는 생방송은 건너뜀
                continue
        elif body.action in ("delete", "delete_files") and st and st != "downloading" and jid not in SAVING and jid not in MERGING:  # 저장 중 · 합치는 중은 건너뜀
            delete_job(jid, files=body.action == "delete_files")
        else:
            continue
        done += 1
    return {"done": done}


@app.get("/api/jobs/{jid}")
def job(jid: int):
    r = q("SELECT * FROM jobs WHERE id=?", (jid,))
    if not r:
        raise HTTPException(404)
    r[0]["meta"] = json.loads(r[0]["meta"] or "{}")
    r[0]["file_ok"] = bool(r[0]["filepath"] and os.path.isfile(r[0]["filepath"]))  # 완료인데 파일이 지워졌으면 화면에 '파일 없음'
    vid = r[0]["video_id"]
    r[0]["extra"] = {"chat": any(os.path.isfile(extra(vid, k)) for k in CHAT_FILES), "comments": os.path.isfile(extra(vid, "comments.json")),
                     "history": q("SELECT id, t, kind, old, new FROM history WHERE video_id=? ORDER BY t", (vid,))}
    if r[0]["live"]:  # 끊겨서 여러 파일로 나뉜 녹화: 같은 방송의 파일들 (시작·끊긴 시각 → 화면에서 끊긴 지점·누락 시간 표시)
        base = part_of(r[0]["video_id"])[0]
        r[0]["parts"] = [p for p in q("SELECT id, video_id, status, started, cut FROM jobs WHERE video_id=? OR video_id LIKE ? ORDER BY id",
                                      (base, base + "-p%")) if part_of(p["video_id"])[0] == base]
    return r[0] | live_state(r[0])


def live_state(row):
    """화면에 덮어 보일 실시간 상태. 받는 중(또는 재시작 뒤 저장 중)인 것만 — 예전엔 끝난 작업에 진행 표시 스레드가 늦게 남긴
    '녹화 중' 상태가 그대로 보여, 오류 항목이 녹화 중으로 보이고 취소 · 목록에서 삭제가 안 됐음"""
    if row["id"] in SAVING:
        return LIVE.get(row["id"], {})
    return LIVE.get(row["id"], {}) | ({"stopping": True} if row["id"] in STOPPED else {}) if row["status"] == "downloading" else {}


def done_file(jid):
    j = q("SELECT filepath FROM jobs WHERE id=? AND status='done'", (jid,))
    if not j or not j[0]["filepath"] or not os.path.isfile(j[0]["filepath"]):
        raise HTTPException(404, "파일이 없습니다 (삭제·이동됨)")
    return j[0]["filepath"]


@app.get("/api/jobs/{jid}/file")
def job_file(jid: int, download: bool = False):
    """받은 영상 재생(브라우저에서 바로, 구간 이동 가능) / download=1 이면 내 컴퓨터로 저장"""
    p = done_file(jid)
    media = p.lower().endswith((".mp4", ".mkv", ".webm", ".mov", ".m4v", ".ts", ".m4a", ".mp3", ".opus", ".ogg", ".flac", ".wav"))
    # 영상 · 소리가 아닌 파일(아무 사이트 주소로 받으면 html · svg 일 수도)은 화면에서 열지 않고 내려받기로만 + 열려도 스크립트는 못 돌게
    return FileResponse(p, filename=os.path.basename(p), content_disposition_type="attachment" if download or not media else "inline",
                        headers={"Content-Security-Policy": "sandbox"})


@app.get("/api/jobs/{jid}/thumb")
def job_thumb(jid: int):
    """영상 옆에 저장한 썸네일. 치지직 생방송 썸네일 주소는 방송이 끝나면 만료(404)돼서 화면이 이걸로 대신 보여줌"""
    j = q("SELECT * FROM jobs WHERE id=?", (jid,))
    p = j and j[0]["filepath"]
    files = glob.glob(glob.escape(os.path.splitext(p)[0]) + ".*") if p else []
    if j and not files and j[0]["status"] == "downloading":
        # 받는 중엔 아직 파일 경로가 없음 → 저장 폴더에서 '[영상ID]' 썸네일을 찾음 (썸네일은 영상보다 먼저 저장됨).
        # 예전엔 받는 동안 썸네일 파일이 있어도 화면에 안 나왔음
        try:
            d = safe_dir(job_settings(j[0])["folder"])
            files = [] if d == os.path.normpath(HOST) else glob.glob(os.path.join(glob.escape(d), "**", f"*{glob.escape('[' + j[0]['video_id'] + ']')}.*"), recursive=True)  # 서버 전체(/)는 안 훑음
        except ValueError:
            files = []
    for f in files:
        if f.endswith(THUMB_EXT):
            return FileResponse(f, headers={"Cache-Control": "no-cache"})
    raise HTTPException(404, "썸네일 파일 없음")


@app.get("/api/jobs/{jid}/preview")
def job_preview(jid: int):
    """받는 중·녹화 중인 영상 확인용: 받고 있는 파일의 마지막 10초(안 되면 처음 10초)를 그대로 잘라 줌
    → 저장되는 영상과 같은 화질 (재생 가능 여부도 완료 후 재생과 같음, H.265 는 브라우저에 따라 다름).
    녹화 조각(.part, MPEG-TS)·webm·분할 mp4 는 되고, 끝까지 받아야 열리는 일반 mp4 조각은 못 열 수 있음"""
    j = q("SELECT * FROM jobs WHERE id=? AND status='downloading'", (jid,))
    if not j:
        raise HTTPException(404, "받는 중인 영상이 아닙니다")
    if not PREVIEWS.acquire(blocking=False):  # 미리보기 하나가 ffmpeg 를 길게는 몇 분 돌림 → 여러 개가 쌓이면 화면 전체가 굼떠짐
        raise HTTPException(429, "다른 미리보기를 만드는 중입니다. 잠시 뒤 다시 눌러 주세요")
    try:
        return make_preview(j)
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        raise HTTPException(404, f"아직 미리보기를 만들 수 없습니다 ({type(e).__name__})")
    finally:
        PREVIEWS.release()


PREVIEWS = threading.Semaphore(2)


def make_preview(j):
    files = [f for f in glob.glob(os.path.join(glob.escape(safe_dir(job_settings(j[0])["folder"])), "**", f"*{glob.escape('[' + j[0]['video_id'] + ']')}*"),
                                  recursive=True) if os.path.isfile(f) and not f.endswith((".ytdl", ".aria2", ".jpg", ".webp", ".png", ".vtt", ".srt", ".nfo"))]
    for f in sorted(files, key=os.path.getmtime, reverse=True)[:3]:
        seeks = [["-sseof", "-15"], []]  # 끝에서 15초 전부터(쓰는 중인 마지막 몇 초는 덜 기록됐을 수 있음) → 안 되면 처음부터
        if os.path.exists(f + ".aria2"):  # 치지직 다시보기: 끝은 빈칸이라 받아 둔 가장 뒤쪽 구간에서
            try:
                t = aria2_seek(f + ".aria2", probe_streams(f)[1])
            except (OSError, ValueError):
                t = None
            seeks = ([["-ss", f"{t:.1f}"]] if t is not None else []) + [[]]
        for seek in seeks:
            st = probe_streams(f)[0]
            hevc = any(c == "hevc" for _, c, *_ in st)  # 사파리 등은 hvc1 태그가 있어야 H.265 재생
            aac = any(t == "audio" and c == "aac" for t, c, *_ in st)
            r = subprocess.run(["ffmpeg", "-v", "error", *seek, "-i", f, "-t", "10", "-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy",
                                *(["-tag:v", "hvc1"] if hevc else []),
                                # 녹화 파일(MPEG-TS)의 AAC 소리는 mp4 에 그대로 못 넣음 → 변환 (예전엔 녹화 중 미리보기가 늘 실패했음)
                                *(["-bsf:a", "aac_adtstoasc"] if aac else []),
                                "-movflags", "frag_keyframe+empty_moov", "-f", "mp4", "pipe:1"], capture_output=True, timeout=60)
            if r.returncode == 0 and len(r.stdout) > 10_000:
                return Response(r.stdout, media_type="video/mp4", headers={"Cache-Control": "no-store"})
    raise HTTPException(404, "아직 미리보기를 만들 수 없습니다 (받기 시작 직후이거나, 끝까지 받아야 열리는 형식)")


def probe_streams(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name,width,height:format=duration",
                        "-of", "json", p], capture_output=True, text=True, timeout=120)
    d = json.loads(r.stdout or "{}")
    return [(x.get("codec_type"), x.get("codec_name"), x.get("width"), x.get("height")) for x in d.get("streams", [])], float(d.get("format", {}).get("duration") or 0)


MERGING = set()  # 합치는 중인 녹화 (1번째 조각 id) → 두 번 누르기 방지
MERGE_LOCK = threading.Lock()


@app.post("/api/jobs/{jid}/merge")
def merge_parts(jid: int):
    """끊겨서 -p2, -p3… 로 나뉜 녹화를 한 파일로 이어 붙임 (다시 압축하지 않음). 1번째 파일 자리에 저장, 나머지 파일·목록은 정리.
    조각마다 형식(코덱·해상도)이 다르면 그대로 붙이면 깨짐 → 409 로 알리고 조각은 그대로 둠"""
    parts = job(jid).get("parts") or []
    rows = [q("SELECT * FROM jobs WHERE id=?", (p["id"],))[0] for p in parts]
    if len(rows) < 2:
        raise HTTPException(400, "합칠 조각이 없습니다")
    if any(r["status"] != "done" or not r["filepath"] or not os.path.isfile(r["filepath"]) or r["id"] in SAVING for r in rows):
        raise HTTPException(400, "모든 조각이 '완료'이고 파일이 있어야 합칠 수 있습니다 (녹화 중·저장 중·오류·파일 없음)")
    with MERGE_LOCK:  # 확인과 표시를 한 번에 (예전엔 조각 형식 검사(몇 초) 뒤에 표시해서, 그사이 한 번 더 누르면 같은 조각을 동시에 합쳤음)
        if rows[0]["id"] in MERGING:
            raise HTTPException(409, "이미 합치는 중입니다")
        MERGING.add(rows[0]["id"])
    first = rows[0]["filepath"]
    out, lst = first + ".merging" + os.path.splitext(first)[1], f"/tmp/merge-{rows[0]['id']}.txt"
    try:
        probes = [probe_streams(r["filepath"]) for r in rows]
        if len({tuple(p[0]) for p in probes}) != 1:
            raise HTTPException(409, "조각마다 영상 형식(코덱·해상도)이 달라 이어 붙일 수 없습니다 (조각은 그대로 둠)")
        with open(lst, "w") as f:
            f.writelines("file '" + r["filepath"].replace("'", "'\\''") + "'\n" for r in rows)
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-map", "0", "-c", "copy",
                            "-movflags", "+faststart", out], capture_output=True, text=True, timeout=3600)
        got = probe_streams(out)[1] if r.returncode == 0 else 0
        if got < sum(p[1] for p in probes) * 0.95:  # 길이가 모자라면 실패로 보고 원본 조각은 그대로 둠
            raise HTTPException(500, "합치기 실패: " + (r.stderr.strip().splitlines() or ["길이가 맞지 않음"])[-1][:200])
        os.replace(out, first)
    finally:
        for f in (out, lst):
            if os.path.exists(f):
                os.remove(f)
        MERGING.discard(rows[0]["id"])
    try:
        merge_chat(rows, [p[1] for p in probes])
    except Exception as e:  # 채팅은 덤 — 영상 합치기는 그대로
        log(f"녹화 채팅 합치기 실패: {rows[0]['title']} — {str(e)[:100]}")
    for r in rows[1:]:  # 나머지 조각 영상과 딸린 파일(썸네일·nfo) 삭제, 비면 영상별 폴더도
        for f in glob.glob(glob.escape(os.path.splitext(r["filepath"])[0]) + "*"):
            rm(f)  # 못 지운 파일이 있어도 목록은 정리 (남기면 다시 합칠 때 이미 합친 파일 뒤에 또 붙음)
        try:
            os.rmdir(os.path.dirname(r["filepath"]))
        except OSError:
            pass
        q("DELETE FROM jobs WHERE id=?", (r["id"],))
        drop_extra(r["video_id"])
    meta = json.loads(rows[0]["meta"] or "{}") | {"size": os.path.getsize(first), "duration": got, "merged": len(rows)}
    meta.pop("qc", None)  # 예전 버전의 품질 검사 결과 (1번째 조각만 본 것)
    q("UPDATE jobs SET meta=?, cut=NULL WHERE id=?", (json.dumps(meta, ensure_ascii=False), rows[0]["id"]))
    log(f"녹화 조각 {len(rows)}개 합침: {rows[0]['title']}")
    return {"merged": len(rows)}


@app.get("/api/jobs/{jid}/sub/{lang}.vtt")
def job_sub(jid: int, lang: str):
    """저장된 .srt 자막 → 브라우저 재생기용 WebVTT (시간 표기 쉼표 → 점)"""
    srt = os.path.splitext(done_file(jid))[0] + f".{lang}.srt"
    if "/" in lang or not os.path.isfile(srt):
        raise HTTPException(404)
    with open(srt, encoding="utf-8", errors="replace") as f:
        text = f.read()
    return Response("WEBVTT\n\n" + re.sub(r"(\d\d:\d\d:\d\d),(\d\d\d)", r"\1.\2", text), media_type="text/vtt")


def job_row(jid):
    r = q("SELECT * FROM jobs WHERE id=?", (jid,))
    if not r:
        raise HTTPException(404)
    return r[0]


@app.get("/api/jobs/{jid}/chat")
def job_chat(jid: int, request: Request = None):
    """저장한 채팅 [[위치(초), 이름, 글, 후원], …] — 몇만 줄이 될 수 있어 받는 쪽이 되면 압축해서 보냄"""
    body = json.dumps(load_chat(job_row(jid)), ensure_ascii=False, separators=(",", ":")).encode()
    if request is None or "gzip" not in request.headers.get("accept-encoding", ""):  # 압축을 못 푸는 프로그램엔 그대로
        return Response(body, media_type="application/json", headers={"Cache-Control": "no-store"})
    return Response(gzip.compress(body, 5), media_type="application/json", headers={"Content-Encoding": "gzip", "Cache-Control": "no-store", "Vary": "Accept-Encoding"})


@app.get("/api/jobs/{jid}/comments")
def job_comments(jid: int):
    p = extra(job_row(jid)["video_id"], "comments.json")
    if not os.path.isfile(p):
        raise HTTPException(404, "저장한 댓글이 없습니다")
    return FileResponse(p, media_type="application/json", headers={"Cache-Control": "no-store"})


@app.get("/api/jobs/{jid}/history/{hid}")
def job_old_thumb(jid: int, hid: int):
    """바뀌기 전 썸네일"""
    h = q("SELECT old FROM history WHERE id=? AND kind='thumb' AND video_id=?", (hid, job_row(jid)["video_id"]))
    p = h and h[0]["old"] and os.path.join(EXTRA, os.path.basename(h[0]["old"]))
    if not p or not os.path.isfile(p):
        raise HTTPException(404)
    return FileResponse(p)


def norm_title(t):
    """같은 영상 찾기용 제목: 소문자, 이모지 · 기호 · [태그] · 날짜 빼고 띄어쓰기 하나로"""
    t = EMOJI_RE.sub("", (t or "").lower())
    t = re.sub(r"\[[^\]]*\]|\([^)]*\)|【[^】]*】|\d{4}[-./]\d{1,2}[-./]\d{1,2}", " ", t)
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", t)).strip()


@app.get("/api/dupes")
def dupes():
    """같은 영상으로 보이는 받은 영상 묶음 (다시 올린 영상 · 다른 주소로 두 번 받은 영상 · 같은 방송의 녹화와 다시보기).
    길이 차이 1% (최소 5초) 안 + 제목이 80% 넘게 같으면. 녹화 조각(-p2…)끼리는 빼고, 지울지는 사람이 (화면에서)"""
    rows = q("""SELECT id, video_id, title, url, live, finished, json_extract(meta, '$.duration') d, json_extract(meta, '$.channel') ch,
                       json_extract(meta, '$.size') b FROM jobs WHERE status='done'""")
    by_d, cz_by = collections.defaultdict(list), collections.defaultdict(list)
    for r in rows:
        r["n"] = norm_title(r["title"])
        if r["n"] and isinstance(r["d"], (int, float)) and r["d"] > 0:
            by_d[int(r["d"]) // 10].append(r)
        if r["n"] and platform_of(r["url"]) == "chzzk":
            cz_by[(r["ch"], r["n"])].append(r)
    parent, why = {}, {}

    def find(x):
        while parent.setdefault(x, x) != x:
            x = parent[x]
        return x

    def join(a, b, reason):
        if part_of(a["video_id"])[0] != part_of(b["video_id"])[0]:  # 같은 녹화의 조각끼리는 아님
            parent[find(b["id"])] = find(a["id"])
            why.setdefault(a["id"], reason)
            why.setdefault(b["id"], reason)
    for k, group in by_d.items():
        near = group + by_d.get(k + 1, [])
        for a in group:
            for b in near:
                if b["id"] <= a["id"] or abs(a["d"] - b["d"]) > max(5, max(a["d"], b["d"]) * 0.01):
                    continue
                if a["n"] != b["n"] and re.findall(r"\d+", a["n"]) != re.findall(r"\d+", b["n"]):
                    continue  # "1화" · "2화" 처럼 숫자만 다른 연재물은 다른 영상 (길이가 비슷해도)
                m = difflib.SequenceMatcher(None, a["n"], b["n"])
                if a["n"] == b["n"] or (m.real_quick_ratio() >= 0.8 and m.quick_ratio() >= 0.8 and m.ratio() >= 0.8):
                    join(a, b, "제목 · 길이가 거의 같음")
    for group in cz_by.values():  # 치지직: 같은 채널 같은 제목의 녹화와 다시보기 (녹화는 늦게 시작해 더 짧을 수 있음)
        for a in (r for r in group if r["live"]):
            for b in (r for r in group if not r["live"]):
                join(a, b, "같은 방송의 녹화와 다시보기")
    groups = collections.defaultdict(list)
    for r in rows:
        if r["id"] in parent:
            groups[find(r["id"])].append(r)
    out = [{"why": next(why[r["id"]] for r in g if r["id"] in why),
            "items": [{x: r[x] for x in ("id", "title", "url", "live", "finished", "d", "ch", "b")} for r in sorted(g, key=lambda r: r["id"])]}
           for g in groups.values() if len(g) > 1]
    return {"groups": sorted(out, key=lambda g: -max(i["finished"] or 0 for i in g["items"]))[:300]}


def lookup_error(e, url=""):
    msg = str(e).replace("ERROR: ", "")
    cz = platform_of(url) == "chzzk"
    if BOT_RE.search(msg) and not cz:
        cooldown(msg)
    return HTTPException(400, ("" if msg.startswith("치지직") else "치지직 조회 실패: " if cz else "유튜브 조회 실패: ") + msg[:200])


def web_url(url):
    url = url.strip()
    if not re.match(r"https?://[^\s/]+", url):
        raise HTTPException(400, "http:// 또는 https:// 로 시작하는 주소를 넣어 주세요")
    return url


@app.post("/api/download")
def download(body: Url):
    if paused() and platform_of(body.url) == "youtube" and re.match(r"\s*https?://", body.url):  # 봇 감지로 쉬는 중엔 어차피 실패 → 막고, 확인하면 재개 후 받기
        if not body.force:
            raise HTTPException(409, "유튜브 봇 감지로 쉬는 중")
        resume()
    url, opts = web_url(body.url), clean_opts(body)
    try:
        added, name = enqueue(url, opts=opts)
    except yt_dlp.utils.DownloadError as e:
        raise lookup_error(e, url)
    except Exception as e:  # 치지직 API 가 잠깐 안 되거나 없는 채널 등 (예전엔 화면에 '500' 만 떴음)
        raise HTTPException(400, f"주소를 확인하지 못했습니다: {str(e)[:200]}")
    return {"added": added, "name": name}


@app.post("/api/jobs/{jid}/top")
def to_top(jid: int):  # 대기열 맨 앞으로 (다음에 받을 영상)
    q("UPDATE jobs SET pri=(SELECT COALESCE(MAX(pri),0)+1 FROM jobs) WHERE id=? AND status='queued'", (jid,))


@app.post("/api/jobs/{jid}/cancel")
def cancel(jid: int):  # 라이브 녹화는 중지 후 저장, 다운로드 중이면 중단, 대기 중이면 대기열에서 제외
    j = q("SELECT video_id, title, status FROM jobs WHERE id=?", (jid,))
    if j and j[0]["status"] != "downloading" and jid not in SAVING:  # 끝난 작업: 대기 중이면 빼기만 (남은 진행 상태로 취소 신호가 남지 않게)
        if unqueue(jid) or job_col(jid, "status") != "downloading":
            return
        # 읽은 뒤 바꾸기 전에 받기가 시작됨 → 아래에서 받는 중 취소로 (예전엔 취소가 그냥 사라졌음)
    # 녹화는 취소 = 중지 후 저장. 이미 중지했는데 아직 안 끝났으면 바로 끝냄 (예전엔 두 번째 누름이 '취소'가 돼 녹화본까지 지워졌음)
    if j and (jid in STOPPED or LIVE.get(jid, {}).get("status") == "recording"):
        again = jid in STOPPED
        if stop_recording(j[0]["video_id"], now=again) or again:
            STOPPED.add(jid)  # 직접 멈춘 녹화는 이어서 녹화하지 않음
            if not again:
                log(f"녹화 중지 → 저장: {j[0]['title']}")
            return {"saved": True}
    if jid in LIVE:
        CANCEL.add(jid)
        # aria2c·ffmpeg 는 yt-dlp 진행률 콜백이 없어 직접 종료. 바로 끝내는 신호(9)로: 15 는 '마무리 후 종료'라
        # ffmpeg 는 쓰던 것을 마무리하고 aria2c 는 연결을 정리하느라 몇 분씩 걸려, 한 번 더 눌러야(두 번째 15 = 즉시 종료) 취소됐음.
        # 취소는 받던 조각을 지우니 마무리가 필요 없음 (녹화는 위에서 '중지 후 저장'으로 따로)
        for exe in (b"aria2c", b"ffmpeg"):
            for pid, _ in procs(exe, j[0]["video_id"]) if j else ():
                kill(pid)


def unqueue(jid):
    """대기 중인 영상을 대기열에서 뺌 → 뺐으면 True. '다시 받기'로 기다리던 영상이면 비켜 둔 기존 파일을 되돌리고 '완료'로
    (예전엔 '취소됨'이 되고 파일은 .keep 이름으로 남아, 멀쩡히 받아 둔 영상이 Plex 등에서 사라졌음)"""
    j = q("UPDATE jobs SET status='cancelled', error=NULL WHERE id=? AND status='queued' RETURNING filepath", (jid,))
    if j and (old := restore_keep(j[0]["filepath"])):
        q("UPDATE jobs SET status='done', progress=100, filepath=? WHERE id=?", (old, jid))
    return bool(j)


def remove_files(path):
    """영상 파일과 딸린 파일(썸네일 · 자막 · nfo · 다시 받기로 비켜 둔 .keep) 지우기, 비면 영상별 폴더도 → 지운 파일 수.
    파일 이름 끝이 '[영상ID]' 라 다른 영상 파일과 겹치지 않음. 채널 포스터 · tvshow.nfo 는 그대로"""
    if not path:
        return 0
    n = 0
    for f in glob.glob(glob.escape(os.path.splitext(path)[0]) + ".*"):
        if os.path.isfile(f) and rm(f):
            n += 1
    try:
        os.rmdir(os.path.dirname(path))  # 비어 있을 때만 지워짐
    except OSError:
        pass
    return n


@app.delete("/api/jobs/{jid}")
def delete_job(jid: int, files: bool = False):  # 목록에서 제거. files=1 이면 영상 파일과 딸린 파일까지 삭제
    if jid in SAVING:
        raise HTTPException(409, "녹화를 mp4 로 저장하는 중입니다 (끝난 뒤에)")
    if files and jid in MERGING:
        raise HTTPException(409, "녹화 조각을 합치는 중입니다 (끝난 뒤에)")
    if files:
        j = q("SELECT filepath, title FROM jobs WHERE id=? AND status!='downloading'", (jid,))
        if j:
            n = remove_files(j[0]["filepath"])
            forget(jid)
            log(f"목록과 파일 삭제: {j[0]['title']} (파일 {n}개)")
        return
    j = q("SELECT filepath FROM jobs WHERE id=? AND status!='downloading'", (jid,))
    if j:
        restore_keep(j[0]["filepath"])  # 다시 받기 대기 중이던 영상이면 비켜 둔 파일을 되돌린 뒤 목록에서만 뺌
        forget(jid)


def forget(jid):
    """목록에서 지우고 '지운 영상'으로 기억 (구독 확인 · 점검이 다시 받지 않게)"""
    q("INSERT OR REPLACE INTO removed(video_id, t, sub_id) SELECT video_id, ?, sub_id FROM jobs WHERE id=?", (time.time(), jid))
    for r in q("DELETE FROM jobs WHERE id=? AND status!='downloading' RETURNING video_id", (jid,)):
        drop_extra(r["video_id"])  # 채팅 · 댓글 · 예전 썸네일


@app.post("/api/removed/clear")
def clear_removed():
    """지운 영상 기록 초기화 → 구독 확인 · 점검이 지웠던 영상도 다시 받음"""
    n = len(q("DELETE FROM removed RETURNING video_id"))
    log(f"지운 영상 기록 초기화: {n}개")
    return {"cleared": n}


@app.get("/api/subs")
def subs(platform: str | None = None):
    s = settings()
    rows = q("""SELECT s.*, COUNT(j.id) AS total, COALESCE(SUM(j.status='done'), 0) AS done
                FROM subs s LEFT JOIN jobs j ON j.sub_id = s.id GROUP BY s.id ORDER BY s.name""")
    if platform:
        rows = [r for r in rows if platform_of(r["url"]) == platform]
    for r in rows:
        r["next_check"] = next_check(r, s)
    return rows


@app.post("/api/subs")
def add_sub(body: Url):
    o, (kinds, iv, flt) = clean_opts(body), clean_sub(body)
    url, m = web_url(body.url), CHZZK_CH_RE.match(body.url.strip())
    if not m and not re.search(r"[?&]list=", url) and re.search(r"youtu\.be/|[?&]v=|/(shorts|live)/[\w-]{11}|chzzk\.naver\.com/(video|clips)/", url):
        # 예전엔 영상 주소로도 '구독'이 만들어져, 그 영상 하나만 받고 아무것도 확인하지 않는 구독이 남았음
        raise HTTPException(400, "영상 하나의 주소입니다. 구독은 채널 · 재생목록 주소로 해 주세요 (영상 하나는 '받기')")
    if m:  # 치지직 채널
        try:
            ch = chzzk_channel(m.group(1))
            name, avatar, url = ch["channelName"], ch.get("channelImageUrl"), f"https://chzzk.naver.com/{m.group(1)}"
        except yt_dlp.utils.DownloadError as e:
            raise HTTPException(400, str(e))
        except Exception as e:  # 네이버가 잠깐 안 됨 등 (예전엔 화면에 '500' 만 떴음)
            raise HTTPException(400, f"치지직 채널 조회 실패: {e}")
    else:
        yo = base_opts(settings(), url) | {"extract_flat": "in_playlist", "playlistend": 1, "extractor_args": {"youtube": {"lang": ["ko"]}}}
        try:
            with yt_dlp.YoutubeDL(yo) as y:
                info = y.extract_info(normalize(url), download=False)
        except yt_dlp.utils.DownloadError as e:
            raise lookup_error(e, url)
        name, avatar = info.get("channel") or info.get("uploader") or info.get("title"), avatar_of(info)
        if pl := re.search(r"[?&]list=([\w-]+)", url):  # 재생목록: 주소를 재생목록으로 고정 (watch?v=…&list=… 도), 이름은 재생목록 제목
            url, name = f"https://www.youtube.com/playlist?list={pl.group(1)}", f"{info.get('title')} (재생목록)"
        else:  # 같은 채널을 '…/@이름' · '…/@이름/videos' · '…/@이름/' 로 넣어도 구독 하나로 (예전엔 따로따로 생겨 같은 채널을 여러 번 확인했음)
            url = channel_base(url) or url
    if not q("INSERT OR IGNORE INTO subs(url,name,avatar,max_height,folder,kinds,interval_min,title_inc,title_exc,min_min) VALUES(?,?,?,?,?,?,?,?,?,?) RETURNING id",
             (url, name, avatar, o["max_height"], o["folder"], kinds, iv, *flt)):  # 스케줄러가 1분 내 확인
        raise HTTPException(409, f"이미 구독 중입니다: {name}")  # 예전엔 아무 일도 안 하고 '구독했습니다'라고 했음
    log(f"구독 추가: {name}")
    if body.backfill:
        start_backfill(q("SELECT * FROM subs WHERE url=?", (url,))[0])
    return {"name": name}


def backfill(sub):
    """구독 채널의 기존 영상 전부를 오래된 것부터 대기열에 추가 (평소 확인은 최신 몇 개만 봄).
    유튜브는 하루 최대 개수 한도대로 며칠에 걸쳐 받음. 치지직 생방송 주소는 목록이 아니라 제외"""
    total = 0
    for u in sub_urls(sub):
        if CHZZK_CH_RE.match(u) and "/live" in u:
            continue
        try:
            entries, _, kind = list_entries(u)
            total += add_entries(entries[::-1], kind, sub["id"], skip_removed=False)  # 오래된 영상부터 · 사용자가 누른 것이라 지운 영상도
        except Exception as e:
            if "does not have a" not in str(e):  # 숏츠/라이브 탭이 없는 채널은 정상
                log(f"기존 영상 가져오기 실패: {sub['name']} — {str(e)[:120]}")
    log(f"기존 영상 가져오기: {sub['name']} — {total}개 추가 (오래된 영상부터)")


def start_backfill(sub):
    threading.Thread(target=backfill, args=(sub,), daemon=True).start()


@app.post("/api/subs/{sid}/backfill")
def backfill_sub(sid: int):
    sub = q("SELECT * FROM subs WHERE id=?", (sid,))
    if not sub:
        raise HTTPException(404)
    start_backfill(sub[0])
    log(f"기존 영상 가져오는 중: {sub[0]['name']}")


@app.put("/api/subs/{sid}")
def update_sub(sid: int, body: Opts):  # 이후 다운로드부터 적용 (대기 중인 영상 포함)
    o, (kinds, iv, flt) = clean_opts(body), clean_sub(body)
    q("UPDATE subs SET max_height=?, folder=?, kinds=?, interval_min=?, title_inc=?, title_exc=?, min_min=? WHERE id=?",
      (o["max_height"], o["folder"], kinds, iv, *flt, sid))


@app.post("/api/subs/{sid}/check")
def check_now(sid: int):
    q("UPDATE subs SET last_checked=1 WHERE id=? AND last_checked > 0", (sid,))  # 1 = 바로 확인할 차례 (0 = 새 구독 첫 확인 — 지운 영상도 받음)
    WAKE.set()


@app.post("/api/subs/{sid}/toggle")
def toggle_sub(sid: int):
    q("UPDATE subs SET enabled=1-enabled WHERE id=?", (sid,))


@app.delete("/api/subs/{sid}")
def delete_sub(sid: int):
    """구독 삭제 + 그 채널의 아직 안 받은 대기 영상도 대기열에서 뺌 (받은 파일 · 받는 중인 영상은 그대로).
    예전엔 '기존 영상 전부 받기'로 수백 개를 넣은 뒤 구독을 지워도 며칠 동안 계속 받았음"""
    for r in q("SELECT id, filepath FROM jobs WHERE sub_id=? AND status='queued'", (sid,)):
        if keep_files(r["filepath"]):  # '다시 받기'로 기다리던 받은 영상 → 지우지 않고 기존 파일로 되돌림
            unqueue(r["id"])
    n = len(q("DELETE FROM jobs WHERE sub_id=? AND status='queued' RETURNING id", (sid,)))
    # 남는 영상(받은 것 · 받는 중)은 구독 연결을 끊음. 구독 번호는 다시 쓰이므로, 안 끊으면 다음에 추가한 다른 채널의
    # 영상으로 잡혀 그 채널 목록에 섞이고 · 그 채널의 저장 폴더 설정을 따르고 · 점검이 '원본 사라짐'으로 잘못 표시했음
    q("UPDATE jobs SET sub_id=NULL WHERE sub_id=?", (sid,))
    q("DELETE FROM subs WHERE id=?", (sid,))
    q("DELETE FROM removed WHERE sub_id=?", (sid,))  # 그 채널의 '지운 영상' 기억도 (다시 구독하면 처음처럼)
    if n:
        log(f"구독 삭제 → 대기 중이던 영상 {n}개도 대기열에서 뺌")


NEW_ERR = "error IS NOT NULL AND status IN ('error', 'done') AND COALESCE(err_seen, 0)=0"


class Ids(BaseModel):
    ids: list[int] | None = None  # 없으면 전부


@app.post("/api/errors/seen")
def errors_seen(body: Ids):
    """오류 확인 → 목록 카드·상태 화면의 오류 개수·최근 오류에서 숨김 (영상 정보에는 그대로). 다시 받으면 새 오류는 다시 보임"""
    ids = body.ids
    if ids == []:  # '고른 것 없음' 은 '전부' 가 아님
        return {"hidden": 0}
    n = len(q(f"UPDATE jobs SET err_seen=1 WHERE {NEW_ERR}" + (f" AND id IN ({','.join('?' * len(ids))})" if ids else "") + " RETURNING id", tuple(ids or ())))
    return {"hidden": n}


def setting_warnings(s, disks):
    """화면에 보일 '위험한 설정' 안내"""
    w = []
    if int(s["concurrency"]) >= 2:
        w.append(f"유튜브 동시 다운로드 {s['concurrency']}개: 2개 이상은 유튜브 차단(봇 감지) 위험이 큽니다")
    if float(s["min_free_gb"]) == 0:
        w.append("최소 여유 공간이 0 (끔): 디스크가 가득 차면 받던 영상 · 녹화가 깨집니다")
    # 녹화 분량 안내는 생방송을 녹화하는 사람에게만 (예전엔 녹화를 안 써도 남은 공간이 170GB 아래면 늘 떠 있었음)
    rec = live_recording() or q("SELECT 1 FROM subs WHERE enabled=1 AND kinds LIKE '%streams%' LIMIT 1")
    for d in disks if rec else ():
        if (hours := d["free"] / 3.6e9) < 48:  # 녹화 약 8Mbps = 시간당 3.6GB 기준
            w.append(f"{d['path'].replace(HOST, '') or '/'} 남은 공간 {d['free'] / 1e9:.0f}GB ≈ 녹화 약 {hours:.0f}시간 분량")
    if int(s["stall_sec"]) > 120:
        w.append(f"녹화 멈춤 판단 {s['stall_sec']}초: 길수록 멈췄을 때 빠지는 구간이 깁니다 (기본 45초)")
    return w


@app.get("/api/status")
def status():
    s, disks, seen = settings(), [], set()
    for f in {"", s["folder"], s["youtube_folder"], s["chzzk_folder"]} | {r["folder"] or "" for r in q("SELECT folder FROM subs")}:
        try:
            p, free = free_space(safe_dir(f))
        except (ValueError, OSError):  # 절대 경로를 쓰다가 서버 루트 연결(/host)을 뺀 경우 등 (예전엔 상태 응답이 통째로 실패 → 화면이 '연결 끊김'에서 안 돌아옴)
            continue
        if os.stat(p).st_dev not in seen:  # 같은 디스크는 한 번만
            seen.add(os.stat(p).st_dev)
            disks.append({"path": p, "total": shutil.disk_usage(p).total, "free": free,
                          "low": free < float(s["min_free_gb"]) * 1e9})  # 새 다운로드 멈추는 기준 아래
    return {
        "started": STARTED,
        "threads": {n: t.is_alive() for n, t in THREADS.items()},
        "paused_until": STATE["paused_until"] if paused() else 0,
        "pause_reason": STATE["pause_reason"],
        "counts": {r["status"]: r["n"] for r in q("SELECT status, COUNT(*) n FROM jobs GROUP BY status")},
        "active": [{"title": r["title"], **st} for r in q("SELECT id, title FROM jobs WHERE status='downloading'") if (st := LIVE.get(r["id"]))],
        "today": done_today(), "daily_limit": int(s["daily_limit"]),
        "concurrency": min(int(s["concurrency"]), MAX_PARALLEL),
        "chzzk_concurrency": min(int(s["chzzk_concurrency"]), MAX_PARALLEL),
        "live_concurrency": min(int(s["live_concurrency"]), MAX_PARALLEL),
        "chzzk_live_concurrency": min(int(s["chzzk_live_concurrency"]), MAX_PARALLEL),
        "disks": disks, "versions": VERSIONS, "cookies": {p: os.path.exists(f) for p, f in COOKIE_FILES.items()},
        "app_version": APP_VERSION, "updates": STATE.get("updates"),
        "env": STATE.setdefault("env", host_env())[1],  # 실행 환경 (윈도우 · 맥 · 시놀로지 · 리눅스)
        # 확인(숨기기)하지 않은 오류만. '다시 받기 실패 → 기존 파일 보존' 처럼 완료인데 남은 안내도 포함
        "errors": q(f"SELECT id, title, error FROM jobs WHERE {NEW_ERR} ORDER BY id DESC LIMIT 10"),
        "errors_new": q(f"SELECT COUNT(*) n FROM jobs WHERE {NEW_ERR}")[0]["n"],
        "warnings": setting_warnings(s, disks),
        "log": list(LOG)[:100],
    }


@app.get("/api/stats")
def stats(days: int = 30):
    """통계: 받은 영상 수 · 용량 (전체, 최근 N일 날짜별, 채널별). 설정 화면을 열 때만 부름"""
    days = max(1, min(days, 365))
    start = (datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)).timestamp()  # 서버 시간대의 날짜로 나눔
    plat = "CASE WHEN url LIKE '%chzzk.naver.com%' THEN 'chzzk' ELSE 'youtube' END"
    size = "COALESCE(SUM(json_extract(meta, '$.size')), 0)"
    done = "status='done' AND finished IS NOT NULL"
    daily = {}
    for r in q(f"SELECT date(finished, 'unixepoch', 'localtime') d, {plat} p, COUNT(*) n, {size} b FROM jobs WHERE {done} AND finished >= ? GROUP BY d, p", (start,)):
        daily.setdefault(r["d"], {})[r["p"]] = {"n": r["n"], "b": r["b"]}
    days_list = [(datetime.fromtimestamp(start) + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days)]
    return {
        "days": [{"d": d, **{p: daily.get(d, {}).get(p, {"n": 0, "b": 0}) for p in PLATFORMS}} for d in days_list],
        "total": {r["p"]: {"n": r["n"], "b": r["b"]} for r in q(f"SELECT {plat} p, COUNT(*) n, {size} b FROM jobs WHERE {done} GROUP BY p")},
        "channels": q(f"""SELECT COALESCE(json_extract(meta, '$.channel'), '?') name, {plat} p, COUNT(*) n, {size} b FROM jobs WHERE {done}
                          GROUP BY name, p ORDER BY b DESC, n DESC LIMIT 10"""),
    }


@app.get("/api/audit")
def audit(platform: str | None = None):
    """마지막 점검 결과. 화면이 상태 탭에서 2초마다 부름 → 최근 1개만, 고쳐진 것 빼기는 15초마다만 다시 계산
    (예전엔 최근 7개를 통째로 보내고 매번 문제 파일을 하나씩 확인해, 영상이 많으면 응답에 3초 넘게 걸려 상태 화면이 굼떴음)"""
    head = {"next": next_audit(audit_hours(settings())), "running": STATE.get("auditing", False)}
    last = q("SELECT id FROM audits ORDER BY id DESC LIMIT 1")
    key = (last[0]["id"] if last else None, platform)
    if (c := STATE.get("audit_cache")) and c[0] == key and time.time() - c[1] < 15:
        return head | {"history": c[2]}
    rows = q("SELECT * FROM audits ORDER BY id DESC LIMIT 1")
    for r in rows:
        r["result"] = json.loads(r["result"])
    if rows:  # 마지막 점검 뒤에 고쳐진 것(다시 받음·완료로 바뀜·목록에서 삭제)은 빼고 보여줌 (예전엔 다음 점검까지 그대로 남았음)
        res = rows[0]["result"]
        ids = {i["id"] for k in ("file_issues", "gave_up", "gone") for i in res.get(k) or []}
        now = {j["id"]: j for j in q(f"SELECT id, status, filepath, url FROM jobs WHERE id IN ({','.join(map(str, ids)) or 0})")}
        res["file_issues"] = [i for i in res.get("file_issues", []) if (j := now.get(i["id"])) and j["status"] == "done"
                              and not (i["issue"].startswith("파일 없음") and j["filepath"] and os.path.isfile(j["filepath"]))]
        res["gave_up"] = [g for g in res.get("gave_up", []) if (now.get(g["id"]) or {}).get("status") == "error"]
        gone_now = {r["id"] for r in q("SELECT id FROM jobs WHERE json_extract(meta, '$.source_gone') IS NOT NULL")}
        res["gone"] = [g for g in res.get("gone", []) if g["id"] in gone_now]
        if platform in PLATFORMS:  # 유튜브 · 치지직 따로 보기 (같이 보면 어디 문제인지 찾기 어려움)
            for k in ("file_issues", "gave_up", "gone"):
                res[k] = [i for i in res[k] if platform_of((now.get(i["id"]) or {}).get("url")) == platform]
            res["subs"] = [x for x in res["subs"] if x.get("platform") == platform]
            res["missing_added"] = sum(x["missing"] for x in res["subs"])
            res["files_checked"] = (res.get("files_by") or {}).get(platform, 0 if "files_by" in res else res.get("files_checked", 0))
            res["retried"] = (res.get("retried_by") or {}).get(platform, 0 if "retried_by" in res else res.get("retried", 0))
            if platform == "chzzk":
                res.pop("aborted", None)  # 유튜브 차단으로 건너뛴 안내는 유튜브에서만
        for k in ("file_issues", "gave_up", "gone"):  # 화면엔 300개까지만 (개수는 따로) — 수천 개를 2초마다 보내고 그리면 화면이 굼뜸
            res[k + "_n"], res[k] = len(res.get(k) or []), (res.get(k) or [])[:300]
    STATE["audit_cache"] = (key, time.time(), rows)
    return head | {"history": rows}


@app.post("/api/audit/run")
def audit_now():  # 구독 확인 스레드가 바로 실행
    STATE["audit_now"] = True
    STATE.pop("audit_cache", None)
    WAKE.set()


@app.post("/api/jobs/{jid}/redownload")
def redownload(jid: int):  # 기존 파일과 딸린 파일(썸네일·자막·nfo) 지우고 다시 받기
    if jid in SAVING or jid in MERGING:
        raise HTTPException(409, "녹화를 저장하거나 합치는 중입니다 (끝난 뒤에)")
    j = q("SELECT filepath, live FROM jobs WHERE id=? AND status!='downloading'", (jid,))
    if j and j[0]["live"] and j[0]["filepath"] and os.path.isfile(j[0]["filepath"]):
        # 끝난 방송은 다시 녹화할 수 없음 → 지우면 녹화본만 사라짐 (예전엔 지운 뒤 '방송 중이 아님' 오류로 녹화를 잃었음)
        raise HTTPException(400, "생방송 녹화는 다시 받을 수 없습니다 (끝난 방송은 다시 녹화 안 됨 · 녹화 파일만 지워짐). 치지직 '다시보기' 주소로 받으세요")
    if j and j[0]["filepath"]:  # 이름 끝이 "[영상ID]" 라 다른 영상 파일과 겹치지 않음
        # 지우지 않고 비켜 둠: 스트리머가 원본을 지웠으면 다시 받기가 실패하는데, 먼저 지우면 영상을 영영 잃음
        try:
            for f in glob.glob(glob.escape(os.path.splitext(j[0]["filepath"])[0]) + ".*"):
                if not f.endswith(".keep"):
                    os.replace(f, f + ".keep")
        except OSError as e:  # 파일이 잠김 등 → 반쯤 비켜 둔 채 두지 않고 되돌림
            restore_keep(j[0]["filepath"])
            raise HTTPException(409, f"기존 파일을 옮기지 못해 다시 받기를 시작하지 않았습니다: {e}")
    # retries=0: 직접 누른 다시 받기는 자동 재시도 횟수도 처음부터 (예전엔 한도를 다 쓴 영상은 다시 받다 잠깐 끊겨도 자동으로 다시 받지 않았음)
    q("UPDATE jobs SET status='queued', progress=0, error=NULL, cut=NULL, retry_at=NULL, retries=0 WHERE id=? AND status!='downloading'", (jid,))


def keep_files(path):
    return glob.glob(glob.escape(os.path.splitext(path)[0]) + ".*.keep") if path else []


def restore_keep(path):
    """다시 받기가 실패·취소되면 비켜 둔 기존 파일을 되돌림 → 되돌린 영상 경로 (없으면 None)"""
    for f in keep_files(path):
        os.replace(f, f[:-5])
    return path if path and os.path.isfile(path) else None


LOGIN_COOKIES = {  # (쿠키 도메인, 로그인 상태를 뜻하는 쿠키 이름)
    "youtube": (("youtube.com", "google.com"), ("SID", "__Secure-3PSID", "LOGIN_INFO")),
    "chzzk": (("naver.com",), ("NID_AUT", "NID_SES")),
}


def login_info(p):
    f = COOKIE_FILES[p]
    if not os.path.exists(f):
        return {"saved": False}
    doms, keys = LOGIN_COOKIES[p]
    mine = [c for c in load_jar(f) if c.domain.lstrip(".").endswith(doms)]
    exp = [c.expires for c in mine if c.name in keys and c.expires]
    return {"saved": True, "count": len(mine), "login_cookie": any(c.name in keys for c in mine),
            "expires": min(exp) if exp else None, "updated": os.path.getmtime(f)}


class CookieText(BaseModel):
    text: str


@app.get("/api/login")
def login_status():
    return {p: login_info(p) for p in PLATFORMS}


@app.put("/api/login/{p}")
def save_login(p: str, body: CookieText):
    """브라우저에서 내보낸 cookies.txt 내용 저장 → 멤버십 전용·성인 인증 영상 다운로드"""
    if p not in PLATFORMS:
        raise HTTPException(404)
    text = body.text.strip()
    if not re.match(r"#( Netscape)? HTTP Cookie File", text):
        text = "# Netscape HTTP Cookie File\n" + text
    tmp = COOKIE_FILES[p] + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as fh:  # 계정 로그인 정보 → 쓰는 동안에도 소유자만
        fh.write(text + "\n")
    try:
        doms = LOGIN_COOKIES[p][0]
        if not any(c.domain.lstrip(".").endswith(doms) for c in load_jar(tmp)):
            raise ValueError(f"{' / '.join(doms)} 쿠키가 없습니다 (그 사이트에서 내보낸 파일인지 확인)")
    except Exception as e:
        os.remove(tmp)
        raise HTTPException(400, f"쿠키를 읽을 수 없습니다: {e}")
    os.replace(tmp, COOKIE_FILES[p])
    os.chmod(COOKIE_FILES[p], 0o600)  # 계정 로그인 정보라 소유자만 읽기
    log(f"{'유튜브' if p == 'youtube' else '치지직'} 로그인 쿠키 저장")
    return login_info(p)


@app.delete("/api/login/{p}")
def delete_login(p: str):
    if p not in PLATFORMS:
        raise HTTPException(404)
    # 예전 공용 cookies.txt 도 지움 — 남아 있으면 로그아웃해도 그 옛 쿠키로 계속 받아서 로그인 상태가 꼬임
    for f in (COOKIE_FILES[p], COOKIES, *glob.glob("/tmp/cookies-*.txt")):  # 작업 스레드가 쓰던 복사본도 (받는 중인 작업은 이미 읽어 둔 걸로 계속)
        rm(f)
    log(f"{'유튜브' if p == 'youtube' else '치지직'} 로그아웃 (저장된 쿠키 삭제)")


@app.post("/api/login/reset")
def reset_login():
    """로그인 완전 초기화: 두 사이트 쿠키 + 로그인용 브라우저 기록(구글·네이버 로그인 상태)까지 전부 삭제"""
    browser_stop()
    for f in (*COOKIE_FILES.values(), COOKIES, *glob.glob("/tmp/cookies-*.txt")):
        rm(f)
    shutil.rmtree(PROFILE, ignore_errors=True)
    log("로그인 완전 초기화 (쿠키·브라우저 기록 삭제)")


@app.post("/api/login/{p}/check")
def check_login(p: str):
    """실제로 로그인된 상태인지 확인 (치지직: 닉네임, 유튜브: 구독 피드를 열 수 있는지)"""
    if p == "chzzk":
        try:
            c = chzzk_api("https://comm-api.game.naver.com/nng_main/v1/user/getUserStatus") or {}
        except Exception as e:  # 예전엔 네이버가 잠깐 안 되면 화면에 '500' 만 떴음
            return {"ok": False, "error": str(e)[:200]}
        return {"ok": bool(c.get("loggedIn")), "name": c.get("nickname")}
    if not cookie_file("youtube.com"):
        return {"ok": False, "error": "저장된 쿠키가 없습니다"}
    try:
        with yt_dlp.YoutubeDL(base_opts(settings(), "youtube.com") | {"extract_flat": "in_playlist", "playlistend": 1}) as y:
            y.extract_info("https://www.youtube.com/feed/subscriptions", download=False)
        return {"ok": True}
    except yt_dlp.utils.DownloadError as e:
        return {"ok": False, "error": str(e).replace("ERROR: ", "")[:200]}


# ── 브라우저로 로그인: 컨테이너 안 크롬(가상 화면)을 noVNC 로 웹에서 조작 → 닫을 때 쿠키를 꺼내 저장 ──
PROFILE = os.path.join(CONFIG, "browser")
LOGIN_URL = {"youtube": "https://accounts.google.com/ServiceLogin?continue=https://www.youtube.com/",
             "chzzk": "https://nid.naver.com/nidlogin.login?url=https://chzzk.naver.com/"}
BROWSER = []  # 실행 중인 Xvfb, x11vnc, chromium


def browser_stop():
    for pr in reversed(BROWSER):  # 크롬 먼저 정상 종료해야 쿠키가 디스크에 기록됨
        pr.terminate()
        try:
            pr.wait(15)
        except subprocess.TimeoutExpired:
            pr.kill()
    BROWSER.clear()


@app.post("/api/login/{p}/browser")
def browser_open(p: str):
    if p not in PLATFORMS:
        raise HTTPException(404)
    if not shutil.which("chromium"):
        raise HTTPException(400, "이미지에 브라우저가 없습니다. 새 버전으로 다시 빌드하세요")
    browser_stop()
    for f in glob.glob(os.path.join(PROFILE, "Singleton*")):  # 컨테이너 재생성 때 남은 잠금 (호스트명이 바뀌어 크롬이 거부)
        os.remove(f)
    env = os.environ | {"DISPLAY": ":99"}
    BROWSER.append(subprocess.Popen(["Xvfb", ":99", "-screen", "0", "1280x800x24", "-nolisten", "tcp"]))
    time.sleep(1)
    BROWSER.append(subprocess.Popen(["x11vnc", "-display", ":99", "-localhost", "-nopw", "-forever", "-shared",
                                     "-quiet", "-rfbport", "5999"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    BROWSER.append(subprocess.Popen(["chromium", "--no-sandbox", "--disable-dev-shm-usage", "--password-store=basic",
                                     f"--user-data-dir={PROFILE}", "--no-first-run", "--no-default-browser-check",
                                     "--test-type", "--hide-crash-restore-bubble",  # 경고·복원 안내 숨김
                                     "--remote-debugging-port=9222",  # 쿠키 읽기용 (컨테이너 안 127.0.0.1 만)
                                     "--window-position=0,0", "--window-size=1280,800", "--lang=ko", LOGIN_URL[p]],
                                    env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    return {"url": "novnc/vnc.html?path=browser/ws&autoconnect=1&resize=scale&reconnect=1"}


async def cdp_cookies():
    """크롬 개발자 도구 프로토콜로 모든 쿠키 가져오기"""
    import websockets
    ver = json.load(urllib.request.urlopen("http://127.0.0.1:9222/json/version", timeout=5))
    async with websockets.connect(ver["webSocketDebuggerUrl"], max_size=None) as ws:
        await ws.send(json.dumps({"id": 1, "method": "Storage.getCookies"}))
        return json.loads(await ws.recv())["result"]["cookies"]


@app.post("/api/login/{p}/browser/done")
def browser_done(p: str):
    """브라우저를 닫고 그 사이트 로그인 쿠키만 골라 저장 (브라우저를 닫아 둬야 유튜브가 쿠키를 바꾸지 않음)"""
    if p not in PLATFORMS:
        raise HTTPException(404)
    try:  # 켜진 브라우저에서 직접 읽기 → 디스크에 안 남는 세션 쿠키(네이버 '로그인 유지' 안 함)까지 포함
        cookies = asyncio.run(cdp_cookies())
    except Exception as e:
        raise HTTPException(400, f"브라우저가 열려 있지 않습니다. '브라우저 열기'부터 해주세요 ({e})")
    finally:
        browser_stop()
    doms, keys = LOGIN_COOKIES[p]
    mine = [c for c in cookies if c["domain"].lstrip(".").endswith(doms)]
    if not any(c["name"] in keys for c in mine):
        raise HTTPException(400, "로그인이 안 된 상태입니다. 브라우저에서 로그인을 끝낸 뒤 눌러주세요")
    out = YoutubeDLCookieJar(COOKIE_FILES[p] + ".tmp")  # 다 쓴 뒤 한 번에 바꿈 (읽는 중인 작업이 반쯤 쓴 파일을 보지 않게)
    for c in mine:
        out.set_cookie(http.cookiejar.Cookie(
            0, c["name"], c["value"], None, False, c["domain"], True, c["domain"].startswith("."), c["path"], True,
            c["secure"], int(c["expires"]) if c["expires"] > 0 else None, c["expires"] <= 0, None, None, {}))
    out.save(ignore_discard=True, ignore_expires=True)
    os.chmod(out.filename, 0o600)
    os.replace(out.filename, COOKIE_FILES[p])
    log(f"{'유튜브' if p == 'youtube' else '치지직'} 브라우저 로그인 → 쿠키 저장")
    return login_info(p)


@app.websocket("/novnc/browser/ws")  # noVNC 가 vnc.html 기준 상대 경로로 접속
async def browser_ws(ws: WebSocket):  # noVNC ↔ x11vnc 중계 (포트를 따로 열지 않으려고)
    await ws.accept(subprotocol="binary" if "binary" in ws.scope.get("subprotocols", []) else None)
    try:
        r, w = await asyncio.open_connection("127.0.0.1", 5999)
    except OSError:
        return await ws.close()

    async def up():
        while True:
            w.write(await ws.receive_bytes())
            await w.drain()

    async def down():
        while data := await r.read(65536):
            await ws.send_bytes(data)

    tasks = [asyncio.create_task(up()), asyncio.create_task(down())]
    await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    for t in tasks:
        t.cancel()
    w.close()


if os.path.isdir("/usr/share/novnc"):
    app.mount("/novnc", StaticFiles(directory="/usr/share/novnc"), name="novnc")


def hide_secret(a):
    """명령줄 인자에서 쿠키 · 인증 헤더 값과 주소의 토큰(? 뒤)을 가림 → 진단 파일을 남에게 보여 줘도 계정이 안 새게"""
    a = re.sub(r"(?i)(cookie|authorization)\s*[:=][^\r\n]*", r"\1: ***", a)
    return re.sub(r"(https?://[^\s?]+)\?\S*", r"\1?***", a)


def diag_procs():
    """실행 중인 ffmpeg · aria2c 등: 상태(R 실행 · S 기다림 · D 디스크 대기 · Z 끝났는데 안 거둬짐) · 커널에서 기다리는 곳 ·
    CPU 시간 · 메모리 · 실행한 지 얼마나 · 명령줄. 멈춤이 '일하는 중'인지 '네트워크 · 디스크를 기다리는 중'인지 가릴 수 있음"""
    hz = os.sysconf("SC_CLK_TCK")
    with open("/proc/uptime") as f:
        up = float(f.read().split()[0])
    out = []
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                cmd = [x.decode(errors="replace") for x in f.read().split(b"\0") if x]
            if not cmd or os.path.basename(cmd[0]) not in ("ffmpeg", "ffprobe", "aria2c", "nice", "deno", "chrome", "chromium"):
                continue
            with open(f"/proc/{pid}/stat") as f:
                st = f.read().rsplit(")", 1)[1].split()
            with open(f"/proc/{pid}/wchan") as f:
                wchan = f.read()
            with open(f"/proc/{pid}/status") as f:
                rss = next((l.split()[1] for l in f if l.startswith("VmRSS")), "0")
        except OSError:
            continue
        out.append(f"pid {pid} 상태 {st[0]} 대기 {wchan or '-'} CPU {(int(st[11]) + int(st[12])) / hz:.0f}초 "
                   f"메모리 {int(rss) // 1024}MB 실행 {(up - int(st[19]) / hz) / 60:.0f}분\n  " + " ".join(hide_secret(a) for a in cmd))
    return "\n".join(out) or "(없음)"


@app.get("/api/diag")
def diag():
    """문제 원인 찾기용 한 파일: 로그 · 상태(디스크 · 진행 중 · 최근 오류) · 설정 · 진행 중인 작업 (로그인 정보 · 쿠키는 넣지 않음)"""
    import io, zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("logs.txt", "\n".join(hide_secret(l) for l in logs_file().body.decode(errors="replace").split("\n")))  # 남에게 보여 주는 파일 → 오류 문구에 섞인 주소의 토큰 가림
        z.writestr("status.json", json.dumps(status(), ensure_ascii=False, indent=1, default=str))
        z.writestr("settings.json", json.dumps(settings(), ensure_ascii=False, indent=1))
        z.writestr("processes.txt", diag_procs())
        for f in sorted(glob.glob(os.path.join(LOG_DIR, "stall-*.log"))):  # 멈춤으로 정리한 순간들의 기록
            z.write(f, os.path.basename(f))
        # 스레드마다 지금 실행 중인 코드 줄 → 멈춘 작업이 어디서(ffmpeg 기다림 · DB 등) 기다리는지 바로 보임
        z.writestr("threads.txt", thread_stacks())
        now = time.time()
        z.writestr("state.json", json.dumps({  # 프로그램 안 상태 (작업 id 기준)
            "live": LIVE, "active": ACTIVE, "cancel": CANCEL, "stopped": STOPPED, "killed": KILLED, "saving": SAVING, "merging": MERGING,
            "watchdog_idle_sec": {j: round(now - t) for j, (_, t) in WD.copy().items()}},
            ensure_ascii=False, indent=1, default=lambda o: sorted(o) if isinstance(o, set) else str(o)))
        jobs = q("SELECT id, video_id, title, status, live, started, finished, cut, retries, retry_at, error, filepath, meta FROM jobs "
                 "WHERE status IN ('downloading','queued') OR finished > ?", (time.time() - 86400,))
        for j in jobs:  # 영상 설명 등은 빼고 원인 찾는 데 필요한 것만 (파일 검사 경고 · 크기)
            m = json.loads(j.pop("meta") or "{}")
            j["meta"] = {k: m[k] for k in ("check_warn", "size", "duration", "resolution", "vcodec") if k in m}
        z.writestr("jobs_active.json", json.dumps(jobs, ensure_ascii=False, indent=1))
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f"attachment; filename=chitube-diag-{time.strftime('%Y%m%d-%H%M')}.zip"})


@app.get("/api/logs")
def logs_file():
    """최근 LOG_DAYS 일치 로그 파일을 하나로 (문제 원인 찾기용)"""
    text = "".join(open(f, encoding="utf-8", errors="replace").read() for f in sorted(glob.glob(os.path.join(LOG_DIR, "chitube-*.log"))))
    return Response(text, media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename=chitube-log-{time.strftime('%Y%m%d')}.txt"})


@app.post("/api/updates/check")
def updates_check():
    check_updates()
    return STATE["updates"]


def live_recording():
    """지금 녹화 중인 생방송 수"""
    return q("SELECT COUNT(*) n FROM jobs WHERE status='downloading' AND live=1")[0]["n"]


@app.post("/api/updates/apply")
def updates_apply(after: bool = False, now: bool = False):
    """컨테이너 재시작 → 시작 스크립트가 yt-dlp/deno 를 최신으로 설치. compose 의 restart: unless-stopped 필요.
    진행 중이던 다운로드는 재시작 후 이어받음. 녹화 중이면 409 (재시작하면 녹화가 끊김) → after=1: 녹화가 모두 끝나면 자동으로 · now=1: 바로"""
    if (n := live_recording()) and not now:
        if not after:
            raise HTTPException(409, f"생방송 {n}개를 녹화 중입니다")
        STATE["restart_after"] = True
        log(f"생방송 녹화 {n}개가 모두 끝나면 업데이트(재시작)합니다")
        return {"after": True}
    log("업데이트를 위해 재시작합니다")
    threading.Timer(1, os._exit, (0,)).start()


@app.post("/api/resume")
def resume():
    STATE["paused_until"] = 0
    log("일시정지 수동 해제")


@app.get("/api/settings")
def get_settings():
    return settings()


NUMERIC = {"max_height": (0, 4320), "concurrency": (1, MAX_PARALLEL), "chzzk_concurrency": (1, MAX_PARALLEL),
           "live_concurrency": (1, MAX_PARALLEL), "chzzk_live_concurrency": (1, MAX_PARALLEL), "stall_sec": (20, 600),
           "daily_limit": (1, 10000), "bot_cooldown_min": (1, 1440), "sleep_min": (0, 3600), "sleep_max": (0, 3600),
           "sleep_requests": (0, 60), "min_free_gb": (0, 100000), "login_refresh_days": (0, 365), "check_interval_min": (MIN_INTERVAL, 10080), "sub_fetch_limit": (1, 200)}
CHOICES = {"subtitles": {"all", "manual", "off"}, "video_folder": {"0", "1"}, "auto_merge": {"0", "1"}, "gap_fill": {"0", "1"},
           "gap_keep_rec": {"0", "1"}, "sponsorblock": {"0", "1"}, "hold": {"0", "1"},
           "chat": {"off", "live", "all"}, "comments": {"0", "20", "100", "500"}, "upgrade": {"0", "1"}}


def bad_setting(k, v):
    """잘못된 값이면 이유, 정상이면 None. 숫자 칸이 비거나 글자가 들어가면 작업 스레드가 int() 에서 멈췄음."""
    if k in NUMERIC:
        lo, hi = NUMERIC[k]
        try:  # 소수를 쓰는 건 대기 시간 · 여유 공간뿐, 나머지는 정수만 (예전엔 '1.5' 가 통과돼 int() 에서 멈췄음)
            ok = lo <= float(v) <= hi and (k in ("sleep_min", "sleep_max", "sleep_requests", "min_free_gb") or digits(v))
        except ValueError:
            ok = False
        return None if ok else f"{lo}~{hi} 사이 숫자"
    if k in CHOICES and v not in CHOICES[k]:
        return "선택지에 없는 값"
    if k == "rate_limit" and v and yt_dlp.utils.parse_bytes(v) is None:
        return "예: 10M (비우면 무제한)"
    if k == "audit_hours" and v and not re.fullmatch(r"\d{1,2}(,\d{1,2})*", v):
        return "예: 4,16"
    if k == "folder":
        try:
            safe_dir(v)
        except ValueError as e:
            return str(e)
    p, _, base = k.partition("_")
    if p in PLATFORMS and base in OVERRIDES:  # 탭별 기본값: 비우면 공통 설정, 아니면 공통 항목과 같은 규칙
        return bad_setting(base, v) if v else None
    return None


SUB_COLS = ("url", "name", "avatar", "enabled", "max_height", "folder", "kinds", "interval_min", "title_inc", "title_exc", "min_min")


@app.get("/api/backup")
def backup():
    """설정·구독 목록을 파일로 (로그인 정보는 비밀번호와 같아서 넣지 않음, 받은 영상 목록도 제외)"""
    data = {"app": "chitube", "version": APP_VERSION, "settings": settings(),
            "subs": q(f"SELECT {','.join(SUB_COLS)} FROM subs ORDER BY id")}
    return Response(json.dumps(data, ensure_ascii=False, indent=1), media_type="application/json",
                    headers={"Content-Disposition": f"attachment; filename=chitube-backup-{time.strftime('%Y%m%d')}.json"})


def restore_sub(sub):
    """백업 파일의 구독 한 개 → 저장할 값 (잘못된 칸은 비우고, 채널 주소가 아니면 None). 백업 파일은 손으로 고칠 수 있어 그대로 믿지 않음
    (예전엔 목록 같은 값이 들어 있으면 서버 오류가 나고 그 앞의 이상한 구독이 반쯤 저장됐음)"""
    if not isinstance(sub, dict) or not isinstance(url := sub.get("url"), str):
        return None
    url = url.strip()
    if not (CHZZK_CH_RE.match(url) or re.match(r"https?://(www\.|m\.)?youtube\.com/", url)):
        return None
    txt = lambda v: v.strip() if isinstance(v, str) else ""
    o = {k: txt(sub.get(k)) for k in OVERRIDES}
    o = {k: (v if v and not bad_setting(k, v) else None) for k, v in o.items()}
    iv = txt(sub.get("interval_min"))
    return (url, txt(sub.get("name")) or url, txt(sub.get("avatar")) if txt(sub.get("avatar")).startswith("https://") else None, 0 if sub.get("enabled") in (0, "0", False) else 1,
            o["max_height"], o["folder"], ",".join(k for k in KINDS if k in txt(sub.get("kinds")).split(",")) or "videos",
            iv if digits(iv) and int(iv) >= MIN_INTERVAL else None,
            txt(sub.get("title_inc")), txt(sub.get("title_exc")), txt(sub.get("min_min")) if digits(txt(sub.get("min_min"))) else "")


@app.post("/api/restore")
def restore(body: dict):
    """백업 파일 불러오기: 설정은 덮어쓰고(잘못된 값은 건너뜀), 구독은 없는 채널만 추가"""
    if body.get("app") not in ("chitube", "docker_youtube"):  # docker_youtube = 예전 이름일 때의 백업
        raise HTTPException(400, "이 프로그램의 백업 파일이 아닙니다")
    raw = body.get("settings")
    sets = {k: str(v) for k, v in (raw if isinstance(raw, dict) else {}).items()
            if k in DEFAULTS and isinstance(v, (str, int, float)) and not isinstance(v, bool) and not bad_setting(k, str(v))}
    for k, v in sets.items():
        q("INSERT OR REPLACE INTO settings VALUES(?,?)", (k, v))
    added = 0
    for sub in body.get("subs") if isinstance(body.get("subs"), list) else []:
        if row := restore_sub(sub):
            added += len(q(f"INSERT OR IGNORE INTO subs({','.join(SUB_COLS)}) VALUES({','.join('?' * len(SUB_COLS))}) RETURNING id", row))
    log(f"백업 불러옴: 설정 {len(sets)}개, 구독 {added}개 추가")
    return {"settings": len(sets), "subs": added}


@app.put("/api/settings")
def put_settings(body: dict):
    plain = lambda v: isinstance(v, (str, int, float)) and not isinstance(v, bool)
    body = {k: v for k, v in body.items() if k in DEFAULTS}
    if odd := [k for k, v in body.items() if not plain(v)]:  # 예전엔 목록 · 묶음도 글자로 바꿔 저장해 "{'a': 1}" 같은 저장 폴더가 생겼음
        raise HTTPException(400, "잘못된 설정: " + ", ".join(odd) + " (글자나 숫자로)")
    body = {k: str(v).strip() for k, v in body.items()}
    errors = {k: why for k, v in body.items() if (why := bad_setting(k, v))}
    if errors:
        raise HTTPException(400, "잘못된 설정: " + ", ".join(f"{k} ({why})" for k, why in errors.items()))
    for k, v in body.items():
        if k in DEFAULTS:
            q("INSERT OR REPLACE INTO settings VALUES(?,?)", (k, str(v).strip()))
    return settings()
