import base64, collections, difflib, glob, gzip, hashlib, hmac, http.cookiejar, json, os, random, re, shutil, sqlite3, stat, subprocess, sys, tempfile, threading, time, traceback, urllib.parse, urllib.request, zlib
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

def selfcheck():
    """시작 스크립트가 부름: 지금 깔린 yt-dlp 로 치튜브가 쓰는 것들을 만들 수 있는지 (네트워크 · DB 를 쓰지 않음).
    안 되면 오류 → 스크립트가 yt-dlp 를 잘 됐던 버전으로 되돌림. 이 파일을 불러오는 것(import) 자체도 확인의 일부"""
    o = {"quiet": True, "no_warnings": True, "outtmpl": {"default": outtmpl("EP", True)}, "windowsfilenames": True,
         "postprocessors": [{"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"},
                            {"key": "MetadataParser", "when": "pre_process",
                             "actions": [(MetadataParserPP.Actions.INTERPRET, "%(upload_date>%Y-%m-%d)s", "%(meta_date)s")]}]}
    with yt_dlp.YoutubeDL(o) as y:
        for pp in (FFmpegMetadataPP(y, add_metadata=True, add_chapters=True), SponsorBlockPP(y), ModifyChaptersPP(y),
                   FFmpegSubtitlesConvertorPP(y, format="srt")):
            y.add_post_processor(pp, when="post_process")
        name = y.prepare_filename({"id": "abcdefghijk", "title": "t", "ext": "mp4", "upload_date": "20260101", "fname_channel": "채널", "fname_title": "제목"})
        assert name.endswith("[abcdefghijk].mp4") and "Season 2026" in name, name
    assert yt_dlp.utils.parse_bytes("10M") and issubclass(yt_dlp.utils.DownloadCancelled, Exception) and yt_dlp.utils.DownloadError
    assert YoutubeDLCookieJar and ver(yt_dlp.version.__version__)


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
    "speech": "off",            # 말한 내용 받아쓰기 (off · base = 빠르게 · small = 정확하게). CPU 를 오래 써서 기본은 끔
    "upgrade": "1",             # 1 = 점검 때 최근 받은 유튜브 영상이 고른 화질보다 낮게 받혔으면, 더 높은 화질이 생겼는지 보고 다시 받음
    # 플랫폼별 기본값 - 비우면 위의 공통 설정. 저장 경로는 '/' 로 시작하면 서버 절대 경로
    "youtube_max_height": "", "youtube_folder": "YouTube",
    "chzzk_max_height": "", "chzzk_folder": "Chzzk",
    "music_folder": "Music",    # 구독한 유튜버의 발표곡(노래)을 따로 모으는 폴더
}
PLATFORMS = ("youtube", "chzzk")
OVERRIDES = ("max_height", "folder")  # 채널별/영상별로 덮어쓸 수 있는 항목
KINDS = ("videos", "shorts", "streams", "music", "posts", "twin")  # posts = 게시글 (posts_check) · 동영상 / 숏츠 / 라이브 탭 / 발표곡 (탭이 아니라 따로 찾음 — music_check) / 예비 녹화 (치지직 생방송을 한 번 더)
TWIN = "?b"  # 예비 녹화 작업의 주소 끝 (치지직 · yt-dlp 는 주소 뒤에 붙은 것을 무시함). 영상 ID 는 '…-b'
NOT_TWIN = "url NOT LIKE '%?b'"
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
                          r"Network is unreachable|No route to host|IncompleteRead|EOF occurred|Name or service not known|멈춰서 정리함|받은 파일 검사 실패", re.I)
RETRY_DELAY = (60, 300, 900)
LOG_DAYS = 7  # 로그 파일 보관 일수
CHANNEL_RE = re.compile(r"^(https?://(?:www\.|m\.)?youtube\.com/(?:@[^/?#]+|channel/[^/?#]+|c/[^/?#]+))"
                        r"(?:/(?:videos|shorts|streams|featured|live|releases|posts|community))?/?$")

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
APP_VERSION = "2.6.1"       # 수정할 때마다 올리고 CHANGELOG.md 에 릴리스 노트 추가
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
    CREATE TABLE IF NOT EXISTS seen(key TEXT PRIMARY KEY, t REAL);  -- 한 번 본 것 (발표곡 탭의 앨범 등) → 확인할 때마다 다시 펼치지 않음
    CREATE TABLE IF NOT EXISTS watched(video_id TEXT PRIMARY KEY, pos REAL, dur REAL, t REAL, seen INTEGER DEFAULT 0);  -- 이어보기: 보던 곳 · 다 봤는지
    CREATE TABLE IF NOT EXISTS marks(id INTEGER PRIMARY KEY, video_id TEXT, pos REAL, note TEXT, t REAL);  -- 장면 책갈피
    CREATE TABLE IF NOT EXISTS lists(id INTEGER PRIMARY KEY, name TEXT, kind TEXT DEFAULT 'list', t REAL);  -- 재생목록(list) · 묶음(set: 콘서트 본방송 · 같이 보기 · 뒤풀이를 한곳에) · 플리(song: 노래 메뉴)
    CREATE TABLE IF NOT EXISTS list_items(id INTEGER PRIMARY KEY, list_id INTEGER, video_id TEXT, start REAL, stop REAL, label TEXT);  -- start~stop = 그 구간만 (곡 하나) · pos = 차례
    CREATE TABLE IF NOT EXISTS sums(path TEXT PRIMARY KEY, size INTEGER, mtime REAL, sum TEXT, t REAL, bad REAL, err TEXT);  -- 파일 지문 (bad = 문제를 알아챈 시각 · err = 읽지 못한 까닭, 없으면 내용이 바뀐 것)
    CREATE TABLE IF NOT EXISTS upcoming(video_id TEXT PRIMARY KEY, sub_id INTEGER, url TEXT, title TEXT, thumb TEXT, start REAL);  -- 다가오는 방송 (유튜브 예약 방송 · 공개 예정 영상)
    CREATE TABLE IF NOT EXISTS chans(id INTEGER PRIMARY KEY, ch TEXT, t REAL, data TEXT);  -- 채널의 배너 · 설명 · 링크. 바뀔 때마다 한 줄 (맨 뒤 = 지금 것, 앞의 것 = 전에 쓰던 것). 파일은 extra/channel-<id>.jpg · .mp4
    CREATE TABLE IF NOT EXISTS posts(id TEXT PRIMARY KEY, ch TEXT, ord REAL, t REAL, prec INTEGER, text TEXT, data TEXT, seen REAL, gone REAL);
        -- 게시글: ch = 구독 주소(구독을 지웠다 다시 해도 이어짐) · ord = 채널에 나온 차례(클수록 새 글) · t = 올린 때(어림) · prec = 0 날까지 앎 / 1 달쯤 / 2 해쯤 · gone = 원본이 사라진 것을 안 때
    CREATE INDEX IF NOT EXISTS posts_ch ON posts(ch, ord);
    CREATE TABLE IF NOT EXISTS plays(video_id TEXT, start REAL, n INTEGER, t REAL, PRIMARY KEY(video_id, start));  -- 노래를 들은 횟수 · 마지막으로 들은 때 (start = 방송 속 곡의 시작, 노래 하나짜리 영상은 -1)
    CREATE TABLE IF NOT EXISTS sub_groups(id INTEGER PRIMARY KEY, name TEXT, urls TEXT);  -- 구독 그룹: urls = 채널 주소들(JSON) — 구독 번호는 다시 쓰이므로 주소로 (구독을 지웠다 다시 해도 그룹에 남음)
    """)
    for t, col in (("jobs", "thumb TEXT"), ("jobs", "retries INTEGER DEFAULT 0"), ("jobs", "meta TEXT"), ("jobs", "opts TEXT"), ("jobs", "kind TEXT"), ("jobs", "live INTEGER DEFAULT 0"), ("jobs", "pri INTEGER DEFAULT 0"),
                   ("jobs", "started REAL"), ("jobs", "cut REAL"),  # 받기(녹화) 시작 시각, 생방송 녹화가 끊긴 시각
                   ("jobs", "finished REAL"), ("jobs", "live_open TEXT"), ("jobs", "retry_at REAL"), ("removed", "sub_id INTEGER"), ("jobs", "err_seen INTEGER DEFAULT 0"),  # err_seen: 오류를 확인함(목록·상태에서 숨김)
                   ("subs", "avatar TEXT"), ("subs", "quality TEXT"),
                   ("subs", "max_height TEXT"), ("subs", "folder TEXT"), ("subs", "kinds TEXT"),
                   ("subs", "interval_min TEXT"), ("subs", "last_error TEXT"), ("subs", "last_found INTEGER"),
                   ("subs", "title_inc TEXT"), ("subs", "title_exc TEXT"), ("subs", "min_min TEXT"),
                   ("subs", "whole INTEGER DEFAULT 0"),  # 채널 전체 받기: 켠 구독만 전체 점검에서 채널을 통째로 견줌 (끄면 구독한 뒤 올라온 영상만)
                   ("removed", "path TEXT"), ("removed", "size INTEGER"), ("removed", "kept INTEGER"),  # 지울 때 파일을 남겨 뒀는지 (kept=1) · 그 파일의 자리와 크기
                   ("subs", "music_names TEXT"), ("subs", "music_at REAL"), ("sums", "err TEXT"), ("subs", "posts_at REAL"), ("subs", "chan_at REAL"), ("subs", "posts_all INTEGER DEFAULT 0"), ("subs", "posts_full REAL"),  # 게시글을 마지막으로 읽은 때 · 옛 글까지 다 읽었는지 // 발표곡을 찾을 때 쓸 가수 이름(쉼표 · 비우면 채널 이름) · 마지막으로 찾은 때
                   ("list_items", "pos REAL"),  # 목록 안의 차례 (플리 고치기에서 바꿈)
                   ("jobs", "song TEXT"),  # 노래 폴더에 하나 더 둔 파일의 자리 ('' = 아직 두 곳에 있지 않음 · 없으면 노래가 아니거나 노래 폴더에만 두는 곡)
                   ("jobs", "issong INTEGER"),  # 사용자가 직접 정함: 1 = 노래(노래 방송) · 0 = 아님 (비어 있으면 제목으로 가림)
                   ("jobs", "list_title TEXT")):  # list_title: 채널 목록에서 본 제목 (제목 바뀜 기록용)
        try:  # 기존 DB 업그레이드
            c.execute(f"ALTER TABLE {t} ADD COLUMN {col}")
        except sqlite3.OperationalError:
            pass
    c.execute("UPDATE list_items SET pos=id WHERE pos IS NULL")  # 예전 목록은 담은 순서대로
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
    # 2.1.3: 2.1.2 의 전체 견주기가 대기에 넣어 둔 밀린 영상을 뒤 순서로 내림 — 그대로 두면 올린 뒤에도 새로 올라온 영상이 그 줄 뒤에 섬.
    # DB 마다 한 번만 (user_version): 버전이 바뀔 때마다 하면 나중에는 멀쩡한 새 영상을 밀린 것 뒤로 보내게 됨
    if c.execute("PRAGMA user_version").fetchone()[0] < 213:
        c.execute("UPDATE jobs SET pri=-1 WHERE status='queued' AND COALESCE(pri, 0)=0 AND COALESCE(live, 0)=0 AND sub_id IS NOT NULL")
        c.execute("PRAGMA user_version=213")
        c.commit()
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
    # 깨진 글자(UTF-8 이 아닌 파일 이름 등)는 ? 로 — 예전엔 기록 파일에 쓰다 오류가 나 폴더 읽기가 그 파일에서 멈췄고, 상태 화면 응답도 실패했음
    msg = str(msg).encode("utf-8", "replace").decode()
    LOG.appendleft({"t": time.time(), "msg": msg})
    write_log(msg)


def note(msg):
    """자세한 기록: 도커 로그와 기록 파일에만 (화면의 '최근 기록'은 굵직한 것만 — 안 그러면 200줄이 금방 밀려남)"""
    write_log("  " + str(msg).encode("utf-8", "replace").decode())


def write_log(msg):
    """도커 로그 · 기록 파일 한 줄: 시각 [어느 일꾼] 내용. 주소에 붙은 서명 · 토큰은 가림 (유튜브 영상 주소는 그대로)"""
    msg = re.sub(r"(https?://(?!(?:www\.|m\.)?youtube\.com/(?:watch|playlist))[^\s?'\"]+)\?[^\s'\"]+", r"\1?…", msg)
    who = threading.current_thread().name
    who = "화면" if who.startswith("AnyIO") else "치튜브" if who == "MainThread" else re.sub(r"^Thread-\d+ \((.+)\)$", r"\1", who)
    line = f"{time.strftime('%m-%d %H:%M:%S')} [{who}] {msg}"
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
    note("".join(traceback.format_exception(a.exc_type, a.exc_value, a.exc_traceback)))


class YtLog:
    """yt-dlp 가 하는 말을 도커 로그로: 경고 · 오류는 늘, 진행 단계는 영상을 받을 때만 (구독 확인 때마다 채널 목록을 읽는 줄까지 남기면 너무 많음)"""
    def debug(self, m):
        if threading.current_thread().name.startswith("작업 #") and m.strip():
            note("yt-dlp: " + m.strip()[:300])

    info = debug

    def warning(self, m):
        note("yt-dlp 경고: " + m.strip()[:600])

    def error(self, m):
        if "does not have a" not in m:  # 숏츠 · 라이브 탭이 없는 채널은 정상
            note("yt-dlp 오류: " + m.strip()[:1500])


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
    return q("SELECT COUNT(*) n FROM jobs WHERE status='done' AND finished > ? AND url NOT LIKE '%chzzk.naver.com%' "
             "AND json_extract(meta, '$.imported') IS NULL", (time.time() - 86400,))[0]["n"]  # 폴더에서 가져온 영상은 받은 게 아님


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
    out = resolve(s, {k: s[f"{p}_{k}"] for k in OVERRIDES}, *subs, json.loads(job["opts"] or "{}"))
    if job.get("kind") == "music":  # 발표곡은 채널 폴더가 아니라 노래 폴더에 따로 모음
        out["folder"] = s["music_folder"]
    return out


def platform_of(url):
    return "chzzk" if "chzzk.naver.com" in (url or "") else "youtube"


def safe_dir(rel):
    """'/' 로 시작하면 서버 절대 경로 (/volume1/video → 컨테이너의 /host/volume1/video), 아니면 다운로드 폴더 아래"""
    rel = (rel or "").strip()
    if "\0" in rel:  # 예전엔 백업 파일에 섞인 이런 값이 저장되면, 다음에 켤 때 폴더를 훑다 오류가 나 치튜브가 아예 켜지지 않았음
        raise ValueError("잘못된 경로입니다")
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
    picked = set(body.kinds.split(",")) | ({"streams"} if "twin" in body.kinds.split(",") else set())  # 예비 녹화는 생방송을 받을 때만 뜻이 있음 → 같이 켬
    kinds = ",".join(k for k in KINDS if k in picked) or "videos"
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
    o = {"quiet": True, "no_warnings": True, "noprogress": True, "logger": YtLog(), "sleep_interval_requests": float(s["sleep_requests"]),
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
                for k in (sub["kinds"] or "videos").split(",") if k in ("videos", "streams")]
    b = channel_base(sub["url"])
    return [f"{b}/{k}" for k in (sub["kinds"] or "videos").split(",") if k not in ("music", "posts", "twin")] if b else [sub["url"]]


def next_check(sub, s):
    return sub["last_checked"] + max(MIN_INTERVAL, int(sub["interval_min"] or s["check_interval_min"])) * 60


def list_entries(url, limit=None):
    t0 = time.time()
    entries, name, kind = list_entries_(url, limit)
    note(f"목록 읽음: {name or url} · {KIND_NAME.get(kind, kind)} {len(entries)}개 ({time.time() - t0:.1f}초) — {url}")
    return entries, name, kind


KIND_NAME = {"videos": "영상", "shorts": "숏츠", "streams": "생방송", "music": "노래"}


def list_entries_(url, limit=None):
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
    # 예정된 방송 · 공개 예정 영상도 그대로 돌려줌 → 구독 확인이면 add_entries 가 '다가오는 방송'에 적고 대기에는 넣지 않음
    # (예전엔 여기서 빼 버려서 add_entries 까지 가지 못했고, 달력의 예정된 방송이 실제로는 한 번도 적히지 않았음)
    entries = [e for e in found if e and e.get("id")]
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


def add_entries(entries, kind, sub_id=None, opts=None, filt=True, skip_removed=True, pri=0):
    """pri: 받는 순서 (-1 = 밀린 영상 — 전체 점검 · 기존 영상 전부 받기 · 없어진 파일 다시 받기. 새로 올라온 영상(0)이 늘 먼저 받아지게).
    skip_removed: 사용자가 지운 영상은 건너뜀 — 자동 확인(정기 구독 확인 · 점검)에만. 사용자가 직접 누른 '기존 영상 전부 받기'
    · 새 구독 첫 확인 · '지금 확인'은 False (예전 1.7.1~1.7.2 는 이때도 건너뛰어, 한 번 받았다 지운 채널은 다시 받을 수 없었음)"""
    added = 0
    if sub_id:
        # 아직 시작하지 않은 예약 방송 · 공개 예정 영상(유튜브): '다가오는 방송'으로 적어 두고 목록에는 넣지 않음 → 시작하면 다음 확인 때 평소처럼 들어옴.
        # 예전엔 확인할 때마다 넣고 → 받으려다 실패 → 빼기를 되풀이했음 (그때마다 유튜브에 요청 하나씩).
        # 주소를 직접 넣은 것(구독 아님)은 그대로 대기에 — 받아 보고 '예정된 방송'이라고 알려 줌
        soon = {e["id"] for e in entries if e.get("live_status") == "is_upcoming"}
        for e in entries:
            if e["id"] in soon and e.get("release_timestamp"):
                q("INSERT OR REPLACE INTO upcoming(video_id, sub_id, url, title, thumb, start) VALUES(?,?,?,?,?,?)",
                  (e["id"], sub_id, e.get("webpage_url") or e.get("url"), e.get("title"), thumb_of(e), e["release_timestamp"]))
        entries = [e for e in entries if e["id"] not in soon]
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
    # 노래인지 먼저 보고 거름: 거르기(낱말 · 길이)는 영상에만 — 예전엔 순서가 반대라, 거르기를 정한 구독은 새로 올라온 노래가 거르기에 걸려 빠졌음 (옛 노래는 받으면서)
    sub = (q("SELECT kinds, title_inc, title_exc, min_min FROM subs WHERE id=?", (sub_id,)) or [None])[0] if sub_id else None
    kinds = (sub and sub["kinds"] or "").split(",")
    if kind == "videos" and "music" in kinds:
        # 채널에 올라온 노래: 영상도 받는 구독이면 다른 영상처럼 채널 폴더에 + 노래 폴더에 하나 더 (_song). 영상을 안 받거나 거르기에 걸리면 노래 폴더에만
        entries = [e | ({"_song": 1} if "videos" in kinds and sub_match(sub, e) else {"_kind": "music"}) if is_song(e) else e for e in entries]
    if filt and sub:
        passed = [e for e in entries if e.get("_song") or e.get("_kind") == "music" or sub_match(sub, e)]
        if len(passed) < len(entries):
            note(f"구독의 거르기에 걸려 받지 않음: {len(entries) - len(passed)}개")
        entries = passed
    if sub:
        adopt(entries, kind, sub_id)
    now, new = time.time(), []
    for e in entries:
        # 이미 수동으로 받은 영상이면 구독에 연결만. 새로 넣은 것만 셈 (created 가 지금인 것)
        # — 예전엔 연결만 한 것도 '새 영상'으로 세어, 구독을 다시 만들면 이미 녹화한 방송인데 "방송 시작 → 녹화"라고 기록됐음
        fresh = sum(r["created"] == now for r in q(
            """INSERT INTO jobs(video_id,url,title,sub_id,opts,kind,live,thumb,created,live_open,list_title,pri,song) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(video_id) DO UPDATE SET sub_id=excluded.sub_id, kind=CASE WHEN jobs.issong=0 AND excluded.kind='music' THEN jobs.kind ELSE excluded.kind END,
                 song=CASE WHEN jobs.issong=0 THEN jobs.song ELSE COALESCE(jobs.song, excluded.song) END
               WHERE jobs.sub_id IS NULL AND excluded.sub_id IS NOT NULL RETURNING created""",
            (e["id"], e.get("webpage_url") or e.get("url"), e.get("title"), sub_id, json.dumps(opts or {}),
             e.get("_kind") or kind, int(e.get("live_status") == "is_live"), thumb_of(e), now, e.get("open_date"), e.get("title"), pri, "" if e.get("_song") else None)))
        if e.get("_song") and not fresh:  # 예전 버전에서 한 곳에만 둔 곡 → 두 곳에 두기로 (받은 것은 place_songs 가 파일만 채움 · 다시 받지 않음)
            q("""UPDATE jobs SET song='', sub_id=CASE WHEN kind='music' THEN ? ELSE sub_id END,
                 kind=CASE WHEN kind='music' AND filepath IS NULL AND status NOT IN ('done', 'downloading') THEN 'videos' ELSE kind END
                 WHERE video_id=? AND song IS NULL AND issong IS NOT 0 AND COALESCE(live, 0)=0 AND COALESCE(kind, 'videos') IN ('videos', 'music')""", (sub_id, e["id"]))
        added += fresh
        if fresh:
            new.append(e)
    for e in new[:20]:
        note(f"대기열에 넣음: {e.get('title') or e['id']} [{e['id']}] · {KIND_NAME['music'] if e.get('_song') else KIND_NAME.get(e.get('_kind') or kind, kind)}{' · 생방송 중' if e.get('live_status') == 'is_live' else ''}")
    if len(new) > 20:
        note(f"대기열에 넣음: 그 밖에 {len(new) - 20}개")
    return added


def thumb_of(e):
    """영상 정보 → 썸네일 주소. 채널 · 재생목록에서 온 항목은 'thumbnail' 없이 'thumbnails' 목록만 있음 (뒤쪽이 큰 그림)
    (예전엔 'thumbnail' 만 봐서 구독 · 목록으로 넣은 영상은 받는 동안 썸네일이 비어 보였음)"""
    url = e.get("thumbnail") or next((t["url"] for t in reversed(e.get("thumbnails") or []) if t.get("url")), None)
    return url if isinstance(url, str) and url.startswith("http") else None


def enqueue(url, sub_id=None, limit=None, opts=None, skip_removed=True, pri=0):
    entries, name, kind = list_entries(url, limit)
    return add_entries(entries, kind, sub_id, opts, skip_removed=skip_removed, pri=pri), name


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


def chzzk_thumb_size(live):
    """방송 중 썸네일의 가장 큰 크기 ('1080'). 방송 정보에 적힌 크기만 씀, 모르면 480"""
    try:
        return str(max(int(x) for x in json.loads(live["livePlaybackJson"])["thumbnail"]["types"]))
    except (KeyError, TypeError, ValueError):
        return "480"


def chzzk_live(cid):
    """지금 방송 중이면 [방송] 아니면 []. 생방송은 yt-dlp ID 가 채널 ID 라 방송마다 같음 → 방송 ID 로 구분해야 다음 방송도 녹화됨"""
    live = chzzk_api(f"/v3/channels/{cid}/live-detail") or {}
    if live.get("status") != "OPEN":
        return []
    return [{"id": f"chzzk-live-{live['liveId']}", "url": f"https://chzzk.naver.com/live/{cid}",
             "title": live.get("liveTitle"), "live_status": "is_live", "open_date": live.get("openDate"),
             "thumbnail": (live.get("liveImageUrl") or "").replace("{type}", chzzk_thumb_size(live)) or None}]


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


OPEN_FAIL = {}  # 다시보기 번호 → 방송 시작 시각을 연달아 못 물어본 횟수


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
        OPEN_FAIL.pop(no, None)
    except Exception:
        # 못 물어봄 → 이번엔 받지 않고 다음 확인 때 다시 판단 (예전엔 바로 '녹화하지 않은 방송'으로 보고 받아, 녹화한 방송의 다시보기까지 받았음).
        # 세 번 연달아 안 되면 받음 — 끝내 물어볼 수 없는 다시보기를 조용히 건너뛰는 것보다 받아 보는 쪽이 나음
        OPEN_FAIL[no] = OPEN_FAIL.get(no, 0) + 1
        if OPEN_FAIL[no] < 3:
            return True
        return False
    rec = q(f"SELECT filepath, meta, status, {CUT_SQL} AS cut FROM jobs WHERE url=? AND live_open=? AND status IN ('done','queued','downloading')", (live_url, opened))
    if any(r["status"] != "done" for r in rec):  # 녹화 · 저장이 아직 안 끝남 → 이번엔 받지 않고 다음 확인 때 다시 판단
        return True
    if not rec:
        return False
    # 한 파일 안에서 빠진 곳(녹화 성적표의 빈 곳)이 10초를 넘어도 끊겼던 녹화 — 예전엔 조각이 나뉘었는지만 봐서, 몇 분이 빠져도 '전체를 녹화함'이었음
    # 다만 다시보기가 녹화보다 길 때만: 스트리머 쪽이 끊겨 생긴 빈 곳은 다시보기에도 없음 → 받아 봐야 용량만 두 배
    metas = [json.loads(r["meta"] or "{}") for r in rec]
    lost = sum(h[1] for m in metas for h in (m.get("rec") or {}).get("holes") or [])
    kept = sum((m.get("rec") or {}).get("len") or m.get("duration") or 0 for m in metas)
    longer = not v.get("duration") or v["duration"] > kept + 10
    if (any(r["cut"] for r in rec) or (lost > 10 and longer)) and settings()["gap_fill"] == "1":  # 녹화가 끊겼던 방송 → 다시보기로 빈 곳 메움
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


def run_ffmpeg(cmd, duration, jid, stdin=None):
    """진행률을 LIVE 에 표시하며 실행. 성공이면 None, 실패면 오류 메시지. stdin = 표준 입력으로 넘길 파일 (없으면 빈 입력)"""
    # 오류 출력은 파일로: 파이프로 받으면 깨진 녹화본처럼 오류가 많을 때 파이프가 꽉 차 ffmpeg 와 서로 기다리며 영원히 멈췄음
    with tempfile.TemporaryFile() as ef:
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL if stdin is None else stdin, stdout=subprocess.PIPE, stderr=ef, text=True)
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


def hms(sec):
    """초 → '1:02:03' (기록 · 안내 문구용)"""
    sec = int(sec or 0)
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60}:{sec % 60:02d}"


TS_PKT = 188  # MPEG-TS 패킷 크기


def is_ts(path):
    """속이 MPEG-TS 인지 (188바이트마다 0x47). 생방송 녹화 파일은 이름이 .mp4 여도 속은 MPEG-TS"""
    try:
        with open(path, "rb") as f:
            b = f.read(TS_PKT * 3)
    except OSError:
        return False
    return len(b) == TS_PKT * 3 and b[0] == b[TS_PKT] == b[TS_PKT * 2] == 0x47


NO_SPACE = "남은 공간이 모자라 mp4 로 정리하지 못함"


def remux(src, duration, jid, tags=None, want=0, chapters=None):
    """녹화 파일(MPEG-TS) → 재생 잘 되는 mp4 로 옮겨 담기만 (영상 · 소리는 그대로 복사, 다시 압축하지 않음) → 결과 경로.
    tags = 파일에 넣을 제목 · 날짜 등 (녹화본에는 태그가 없음), want = 녹화하며 센 '담긴 길이(초)' (모르면 0).
    녹화 파일은 다 옮겨 담은 걸 확인한 뒤에만 지움 — 예전엔 옮겨 담는 프로그램이 일찍 끝나도(끝 코드는 정상) 그대로 바꿔서
    몇 시간 녹화가 앞부분만 남았음. 확인 셋: ① 녹화 파일을 끝까지 읽었는지(표준 입력으로 넘겨 읽은 위치를 봄 · 그러면 키 입력으로도 안 멈춤)
    ② 만든 파일이 열리는지 ③ 길이가 녹화한 만큼 되는지. 하나라도 어긋나면 녹화 파일 그대로 두고 오류"""
    base = os.path.splitext(src)[0]
    tmp, dst = base + ".saving.mp4", base + ".mp4"
    LIVE[jid] = {"status": "saving", "progress": 0}
    try:
        busy = os.path.exists(tmp) and time.time() - os.path.getmtime(tmp) < 120
        size, free = os.path.getsize(src), free_space(os.path.dirname(src))[1]
    except OSError as e:  # 파일이 사라짐 · 권한 · NAS 가 잠깐 끊김
        raise RuntimeError(f"mp4 로 저장 실패 (녹화 파일은 그대로): {e}")
    if busy:  # 저장 폴더를 같이 쓰는 다른 치튜브가 정리하는 중 (둘이 같은 임시 파일에 쓰면 깨짐)
        raise RuntimeError("다른 프로그램이 이 녹화를 정리하는 중 — 녹화 파일은 그대로")
    if free < size * 1.02 + 50e6:  # 옮겨 담는 동안 같은 크기의 파일이 하나 더 생김 → 모자라면 시작하지 않음 (반쯤 쓰다 디스크가 꽉 차지 않게)
        raise RuntimeError(f"{NO_SPACE} (녹화 {size / 1e9:.1f}GB · 남은 공간 {free / 1e9:.1f}GB) — 녹화 파일은 그대로")
    ts = is_ts(src)  # mp4 는 끝의 색인을 찾아 읽어야 해서 파일로 (다시 정리하는 경우)
    chap = base + ".saving.chapters" if chapters and len(chapters) > 1 else None  # 방송 제목 · 카테고리가 바뀐 곳 → 챕터
    if chap:
        try:
            with open(chap, "w", encoding="utf-8") as f:
                f.write(ffmeta(chapters, want or duration or 0))
        except OSError:  # 챕터는 덤 — 못 쓰면 챕터 없이 저장
            chap = None
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", "pipe:0" if ts else src, *(["-f", "ffmetadata", "-i", chap] if chap else []),
           "-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy",  # 영상 줄기도 '있으면' (소리만 있는 녹화는 예전엔 정리하지 못했음)
           *(["-tag:v", "hvc1"] if video_codec(src) == "hevc" else []),  # Apple/Plex 다이렉트 재생용
           "-map_metadata", "0", *(["-map_chapters", "1"] if chap else []), *[a for k, v in (tags or {}).items() if v for a in ("-metadata", f"{k}={v}")],
           "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", tmp]
    fd = None
    try:
        fd = os.open(src, os.O_RDONLY) if ts else None
        err = run_ffmpeg(cmd, duration, jid, fd)
        read = os.lseek(fd, 0, os.SEEK_CUR) if ts else size  # ffmpeg 와 같은 읽기 위치를 나눠 씀 → 어디까지 읽었는지
    except OSError as e:
        err, read = f"녹화 파일을 읽지 못함: {e}", size
    finally:
        if fd is not None:
            os.close(fd)
        if chap:
            rm(chap)
    if err is None and read < size:
        err = f"녹화 파일을 끝까지 옮겨 담지 못함 ({read / size:.0%} 에서 끝남)"
    if err is None:
        try:
            got = probe_duration(tmp)
        except subprocess.SubprocessError:
            got = -1
        if got <= 0:
            err = "만든 파일이 열리지 않음" if got == 0 else "만든 파일을 확인하지 못함 (시간 초과)"
        elif not ts and (was := duration or 0) and got < was - max(3, was * 0.01):
            err = f"만든 파일이 원래보다 짧음 ({hms(got)} / {hms(was)})"
        elif want and got < want - max(10, want * 0.02):
            err = f"만든 파일이 녹화한 길이보다 짧음 ({hms(got)} / 녹화 {hms(want)})"
    if err is not None:
        rm(tmp)
        raise RuntimeError("mp4 로 저장 실패 (녹화 파일은 그대로): " + err[-300:])
    try:
        os.replace(tmp, dst)
    except OSError as e:  # 못 바꿈(잠김 · 권한) → 만든 파일은 치우고 녹화 파일 그대로
        rm(tmp)
        raise RuntimeError(f"mp4 로 저장 실패 (녹화 파일은 그대로): {e}")
    if src != dst:
        rm(src)  # 못 지워도 저장은 끝난 것 (기록만 남김)
    return dst


def ffmeta(chapters, dur):
    """챕터 [{t: 초, title}] → ffmpeg 가 읽는 꼴 (각 챕터는 다음 챕터 앞까지, 마지막은 영상 끝까지)"""
    esc = lambda s: re.sub(r"([=;#\\\n])", r"\\\1", s)
    out = [";FFMETADATA1"]
    for c, nxt in zip(chapters, chapters[1:] + [{"t": dur}]):
        out += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(c['t'] * 1000)}", f"END={int(max(nxt['t'], c['t'] + 1) * 1000)}", "title=" + esc(c["title"])]
    return "\n".join(out) + "\n"


def wall_to_pos(w, holes):
    """녹화를 시작한 뒤 지난 시간 w(초) → 저장된 영상 위치. 녹화가 10초 넘게 빈 곳은 mp4 로 옮겨 담을 때 당겨 붙으므로 그만큼 뺌.
    holes = [[그때까지 담긴 길이, 빈 길이], …] (ts_follow)"""
    cut = wall = 0
    for pos, gap in holes:
        start = pos + wall  # 이 빈 곳이 시작한 때 (지난 시간 기준) = 담긴 길이 + 앞의 빈 곳들
        if start >= w:
            break
        wall += gap
        if gap > 10:
            cut += min(gap, w - start)
    return max(w - cut, 0)


def live_marks(job, stop):
    """치지직 생방송을 녹화하는 동안 1분마다 방송 제목 · 카테고리를 보고, 바뀐 때를 적어 둠 (extra/영상ID.marks.json) → 저장할 때 챕터로.
    긴 방송에서 '게임을 바꾼 곳'을 바로 찾을 수 있음. shortcut: 유튜브 생방송은 안 함 (방송 중 제목을 바꾸는 일이 드묾) — 필요하면 같은 방식으로"""
    cid = re.search(r"chzzk\.naver\.com/(?:live/)?([0-9a-f]{32})", job["url"]).group(1)
    path, marks = extra(job["video_id"], "marks.json"), []
    while not stop:
        try:
            d = chzzk_api(f"/v3/channels/{cid}/live-detail") or {}
            cur = {"cat": d.get("liveCategoryValue") or "", "title": d.get("liveTitle") or ""}
            if d.get("status") == "OPEN" and (cur["cat"] or cur["title"]) and (not marks or {k: marks[-1][k] for k in cur} != cur):
                marks.append({"t": time.time()} | cur)
                os.makedirs(EXTRA, exist_ok=True)
                with open(path + ".tmp", "w", encoding="utf-8") as f:
                    json.dump(marks, f, ensure_ascii=False)
                os.replace(path + ".tmp", path)
        except Exception:  # 제목 확인은 덤 — 잠깐 안 돼도 녹화는 그대로
            pass
        for _ in range(60):
            if stop:
                break
            time.sleep(1)


def chapters_of(job, holes):
    """녹화하며 적어 둔 제목 · 카테고리 바뀐 때 → 챕터 [{t: 영상 위치(초), title: '카테고리 · 제목'}] (첫 챕터는 0초). 적어 둔 게 없으면 []"""
    try:
        with open(extra(job["video_id"], "marks.json"), encoding="utf-8") as f:
            marks = json.load(f)
    except (OSError, ValueError):
        return []
    out, start = [], job.get("started") or (marks[0]["t"] if marks else 0)
    for m in marks:
        title = " · ".join(x for x in (m.get("cat"), m.get("title")) if x)
        if title and (not out or out[-1]["title"] != title):
            out.append({"t": round(wall_to_pos(max(m["t"] - start, 0), holes)) if out else 0, "title": title})
    return out


def chapter_meta(meta, chapters):
    """챕터를 영상 정보에: 바뀐 적이 있으면(둘 이상) chapters, 방송 제목은 live_title (조각을 합칠 때 조각마다의 제목으로 씀)"""
    meta.pop("chapters", None)
    if chapters:
        meta["live_title"] = chapters[0]["title"]
    if len(chapters) > 1:
        meta["chapters"] = chapters
    return meta


TS_HOLE = 2 * 90000  # 영상 시각이 이보다 크게 건너뛰면(2초) 빈 곳 (시각 단위 = 1/90000초)


def ts_follow(path, st, limit=64 << 20):
    """녹화 중인 MPEG-TS 에 새로 쓰인 부분만 읽어 영상 시각(DTS)을 따라감 → st 에 media(끊김 없이 담긴 길이) · holes([영상 위치(초), 빈 길이(초)]) ·
    off(읽은 곳) · t0/m0(처음 시각을 읽은 때 · 그때 담긴 길이). 파일 길이(끝 시각 - 처음 시각)로는 중간이 비어도 모름 → 조각마다 시각을 직접 봄.
    영상 줄기를 따라가고(없으면 소리), 시각이 2초 넘게 건너뛰면 빈 곳으로 적음. 3초마다 불려도 새 부분만 읽어 가벼움"""
    size = os.path.getsize(path) // TS_PKT * TS_PKT
    off = st.setdefault("off", 0)
    if st.get("nots") or size <= off:
        return
    if size - off > limit:  # 한참 못 봤으면(프로그램이 잠깐 멈췄다 돌아옴) 뒤쪽만 읽음. 패킷 경계에 맞춰야 함 — 어긋나면 그 뒤로 영원히 못 읽음
        off, st["skip"] = (size - limit) // TS_PKT * TS_PKT, True  # 건너뛴 곳은 녹화돼 있는 것 → 그 사이 시각 차이는 빈 곳이 아니라 담긴 길이로
    with open(path, "rb") as f:
        f.seek(off)
        data = f.read(size - off)
    st["off"] = off + len(data) // TS_PKT * TS_PKT
    if off == 0 and data[:1] != b"G":  # MPEG-TS 가 아닌 녹화 (다른 사이트) → 따라가지 않음
        st["nots"] = True
        return
    media, prev, pid, holes = st.get("media", 0), st.get("prev"), st.get("pid"), st.setdefault("holes", [])
    for i in range(0, len(data) - TS_PKT + 1, TS_PKT):
        b1, b3 = data[i + 1], data[i + 3]
        if not b1 & 0x40 or not b3 & 0x10 or data[i] != 0x47:  # 새 묶음(PES)이 시작하는 패킷만
            continue
        p = i + 4 + (data[i + 4] + 1 if b3 & 0x20 else 0)
        if p + 19 > i + TS_PKT or data[p] or data[p + 1] or data[p + 2] != 1:
            continue
        sid, fl = data[p + 3], data[p + 7]
        if not 0xC0 <= sid <= 0xEF or not fl & 0x80:  # 소리(C0~DF) · 영상(E0~EF) 묶음 중 시각이 적힌 것
            continue
        this = (b1 & 0x1F) << 8 | data[i + 2]
        if pid != this:
            if pid is not None and (sid < 0xE0 or st.get("video")):
                continue  # 따라가는 줄기가 아님
            pid, prev, st["video"] = this, None, sid >= 0xE0  # 처음 본 줄기 · 소리를 따라가다 영상이 나오면 영상으로
            st.pop("head", None)  # 프레임 지문도 새 줄기 것으로 (소리의 지문이 앞에 섞이면 겹친 곳을 못 찾음)
            st.pop("sig", None)
        e = p + 9 + data[p + 8]  # 묶음 머리 뒤 = 압축된 프레임의 첫 바이트
        mark = zlib.crc32(data[e:min(e + 128, i + TS_PKT)])  # 프레임 지문: 앞 128바이트 (같은 방송을 다시 받으면 같은 값 — 시각 · 패킷 번호는 받을 때마다 달라 넣지 않음)
        k = p + (14 if fl & 0x40 else 9)  # 디코딩 시각(DTS)이 있으면 그것 (순서대로 늘어남), 없으면 표시 시각
        t = (data[k] >> 1 & 7) << 30 | data[k + 1] << 22 | data[k + 2] >> 1 << 15 | data[k + 3] << 7 | data[k + 4] >> 1
        if prev is not None:
            d = (t - prev + (1 << 32)) % (1 << 33) - (1 << 32)  # 33비트 시각이 한 바퀴 돌아도 차이는 그대로
            n = st.get("n", 0)
            # 평소 간격의 8배(적어도 2초)를 넘게 건너뛰면 빈 곳. 화면이 거의 안 바뀌어 몇 초에 한 장만 오는 방송을 빈 곳투성이로 보지 않게
            # 평소 간격을 익혀 둠 (처음 다섯 장은 30초까지 그냥 받아들임)
            ok = max(TS_HOLE, 8 * st.get("dt", 0)) if n >= 5 else 30 * 90000
            if st.get("skip"):  # 건너뛰어 읽은 곳: 그 사이를 들여다보지 않았음 → '확인한 길이'(media)에 넣지 않고 따로 셈
                st["skipped"] = st.get("skipped", 0) + max(d, 0)
            elif 0 <= d <= ok:
                media += d
                st["dt"], st["n"] = (d if n == 0 else st["dt"] * 0.9 + d * 0.1), n + 1
            elif d > 0:
                st["lost"] = st.get("lost", 0) + d  # 합계는 끝없이 셈 (목록이 차서 안 세면 '뒤처짐'이 끝없이 커짐)
                if len(holes) < 500:
                    holes.append([round((media + st.get("skipped", 0)) / 90000, 1), round(d / 90000, 1)])
                st["hole_t"] = time.time()
            st.pop("skip", None)  # 건너뛴 뒤 첫 시각 차이까지만
        st.setdefault("sig", collections.deque(maxlen=3000)).append((media + st.get("skipped", 0), mark))  # 끝부분 (다음 조각의 앞과 견줌 · overlap)
        if len(head := st.setdefault("head", [])) < 3000:  # 앞 조각의 끝(3000장)과 통째로 견줄 만큼
            head.append(mark)
        prev = t
    st.update(media=media, prev=prev, pid=pid)
    if prev is not None:
        st.setdefault("t0", time.time())  # 영상 시각을 읽기 시작한 때 (= 녹화가 되고 있다는 표시)
        if "burst" not in st and time.time() - st["t0"] >= 20:  # 시작하자마자 한꺼번에 받은 지난 분량 (초): 20초 뒤 '담긴 길이 - 흐른 시간'
            st["burst"] = (media + st.get("skipped", 0) + st.get("lost", 0)) / 90000 - (time.time() - st["t0"])


BEHIND = {}  # 녹화 중인 job → (지금 실시간보다 뒤처진 초, 마지막으로 빈 곳이 생긴 시각)


def rec_now(jid, st, now=None):
    """녹화가 실시간을 따라가는지 → 화면에 보일 값 {rec: 담긴 길이, wall: 지난 시간, lost: 빈 곳 합계} (초). 아직 영상 시각을 못 읽었으면 {}.
    지난 시간 = 담긴 길이 + 빈 곳 + 지금 뒤처진 만큼. 뒤처짐은 최근 6분만 봄 (그동안 실제 시간이 흐른 만큼 방송 시각이 나아갔는지) —
    녹화 시작부터 벽시계와 견주면 방송 쪽 시계가 0.1% 만 느려도 열 시간에 36초가 벌어져, 빠진 게 없는데 '빠짐'으로 보였을 것"""
    if "t0" not in st:
        return {}
    now = now or time.time()
    rec, lost = (st["media"] + st.get("skipped", 0)) / 90000, st.get("lost", 0) / 90000
    past = st.setdefault("lagq", collections.deque(maxlen=120))  # 3초마다 불림 → 6분치 (그때 시각, 그때까지 나아간 방송 시각)
    past.append((now, rec + lost))
    t_old, pos_old = past[0]
    lag = max((now - t_old) - (rec + lost - pos_old), 0) if now - t_old >= 30 else 0
    BEHIND[jid] = (lag, st.get("hole_t", 0))
    return {"rec": round(rec), "wall": round(rec + lost + lag), "lost": round(lost)}


def yielding(now=None):
    """녹화가 실시간을 못 따라가고 있으면 True (20초 넘게 뒤처짐 · 방금 2분 안에 빈 곳이 생김) → 일반 받기가 양보:
    새로 시작하지 않고, 받던 것은 천천히. 녹화는 놓치면 다시 못 받지만 영상은 나중에 받아도 됨.
    10분을 양보해도 그대로면 받기 탓이 아님(방송 쪽이 끊기는 것) → 30분 동안은 양보하지 않음 (받기가 하염없이 서 있지 않게)"""
    now = now or time.time()
    need = any(lag > 20 or now - hole < 120 for lag, hole in list(BEHIND.values()))
    if not need or now < STATE.get("yield_rest", 0):
        if not need:
            STATE.pop("yield_since", None)
        return False
    if now - STATE.setdefault("yield_since", now) > 600:
        STATE["yield_rest"] = now + 1800
        STATE.pop("yield_since", None)
        log("녹화가 밀려 일반 받기를 10분 늦췄지만 그대로임 → 받기 탓이 아니라고 보고 30분 동안은 늦추지 않음")
        return False
    return True


YIELD_RATE = 256 << 10  # 양보하는 동안 받던 영상의 속도 (바이트/초)


def rec_report(meta, path, rec, dur=0):
    """녹화가 끝난 뒤 영상 정보에 남길 것: 저장을 마친 파일의 실제 길이 · 녹화 성적표 rec {len: 담긴 길이, wall: 지난 시간, holes: 빈 곳}.
    길이는 저장을 마친 파일에서 잼 — 예전엔 저장 전 녹화 파일의 길이를 적어, 저장하다 잘려도 '방송 전체를 녹화함'으로 보고 다시보기를 건너뛰었음"""
    try:
        real = probe_duration(path)
    except (OSError, subprocess.SubprocessError):
        real = 0
    meta["duration"] = real or dur or meta.get("duration")
    if rec and "t0" in rec:
        got, skipped = rec["media"] / 90000, rec.get("skipped", 0) / 90000  # got = 조각마다 확인한 길이, skipped = 건너뛰어 읽어 확인 못 한 길이
        meta["rec"] = {"len": round(got + skipped, 1), "wall": round(got + skipped + rec.get("lost", 0) / 90000, 1), "holes": rec["holes"][:200]}  # 지난 시간 = 담긴 길이 + 빈 곳
        if skipped:
            meta["rec"]["sure"] = round(got, 1)  # 다시 정리할 때 길이 확인에 쓸 값 (확인한 길이만)
        if rec.get("over"):
            meta["rec"] |= {"over": rec["over"], "over_of": rec.get("over_of")}  # 앞 조각(over_of)의 끝과 겹치는 길이 (합칠 때 그 조각의 끝을 이만큼 자름)
        if real and real < got - max(10, got * 0.02):
            meta["check_warn"] = f"저장된 파일이 녹화한 길이보다 짧습니다 (파일 {hms(real)} · 녹화 {hms(got)})"
    return meta


TAIL = {}  # 생방송 주소 → 방금 끝난 조각의 끝부분 {base, vid, sig, len, dt, end, clean} (이어서 녹화한 조각의 앞과 견줌 · 치튜브가 다시 켜지면 없음)
REWIND = ["-live_start_index", "-14"]  # 이어 녹화는 재생 목록의 맨 앞쪽부터 (치지직은 30초쯤 담김 · 평소엔 끝에서 세 조각 전부터). 가장 오래된 조각 하나는 받기 전에 사라질 수 있어 남김


def overlap(tail, head, need=30):
    """앞 조각의 끝부분 tail [(위치, 지문), …] 안에서 다음 조각의 앞부분 head [지문, …] 이 시작하는 곳 → tail 의 번호 (없거나 여러 곳이면 None).
    need 장(0.5~1초) 넘게 이어서 같아야 하고, 그런 곳이 딱 한 군데여야 함 — 멈춘 화면처럼 같은 프레임이 되풀이되면 어디가 맞는지 몰라 자르지 않음"""
    marks, hit = [m for _, m in tail], []
    for i in range(len(marks) - need + 1) if head else ():
        n = len(marks) - i  # 그 자리부터 앞 조각의 끝까지 전부가 새 조각의 앞과 같아야 함 — 새 조각이 그만큼을 정말 담고 있다는 뜻 (하나라도 빠졌으면 자르지 않음)
        if marks[i] == head[0] and len(head) >= n and marks[i:] == head[:n]:
            hit.append(i)
    return hit[0] if len(hit) == 1 else None


def can_rewind(job):
    """이어 녹화를 앞에서부터 받아도 되는지: 바로 앞 조각의 끝부분을 기억하고 있고(겹친 만큼 자를 수 있음) 그 조각이 40초는 넘을 때만.
    앞 조각이 더 짧으면 되감은 분량이 그 앞의 조각까지 닿아 겹친 채 남고, 치튜브가 다시 켜진 뒤(기억이 없음)에는 겹쳐도 자를 수 없음 → 그때는 평소처럼 받음"""
    base, n = part_of(job["video_id"])
    tl = TAIL.get(job["url"])
    return bool(n > 1 and tl and tl["base"] == base and tl["len"] >= 40)


def rewound(job, rec):
    """녹화가 끝난 조각 처리 (끝부분을 마저 읽은 뒤): ① 되감아 받은 조각이면 앞 조각 끝과 겹친 길이(rec.over)를 찾고, 녹화 시작 시각을 '영상 첫 장면이 방송된 때'로 당김
    — 채팅 · 챕터 위치와 조각 사이 빈 시간이 여기서 나옴. ② 이 조각의 끝부분을 다음 조각을 위해 기억.
    겹친 곳을 못 찾으면(30초 넘게 끊김 · 멈춘 화면) 처음에 한꺼번에 받은 분량만큼만 당김. 이 일이 실패해도 녹화 저장은 그대로"""
    try:
        if "t0" not in rec or not job.get("started"):
            TAIL.pop(job["url"], None)
            return
        url, base = job["url"], part_of(job["video_id"])[0]
        prev, sig = TAIL.pop(url, None), list(rec.get("sig") or [])  # 앞 조각의 기억은 한 번만 씀 (여기서 실패하면 다음 조각은 되감지 않음 — 낡은 기억과 견주지 않게)
        if rec.get("rewind"):
            at = overlap(prev["sig"], rec.get("head") or []) if prev and prev["base"] == base and prev["clean"] else None
            # 세 장만큼 덜 자름: 실제 방송으로 재 보니 딱 맞춰 자르면 이음매에서 한두 장이 빠졌음 (파일 길이는 소리 끝까지라 영상 끝과 조금 다름) → 빠지느니 한두 장 겹치게
            over = round(max((prev["sig"][-1][0] - prev["sig"][at][0]) / 90000 - 2 * prev["dt"], 0), 2) if at is not None else 0
            # 못 찾았으면 처음에 한꺼번에 받은 분량만큼만 (평소에도 6초쯤 = 세 조각은 한꺼번에 받음 → 그보다 더 받은 만큼)
            start = prev["end"] - over if at is not None else job["started"] - max(rec.get("burst", 0) - 7.5, 0)
            if not 0 <= job["started"] - start < 90:  # 되감는 것은 30초쯤 — 그 밖의 값은 어딘가 잘못 센 것 → 아무것도 하지 않음 (자르지도, 시각을 옮기지도)
                start, over = job["started"], 0
            if over:
                rec["over"], rec["over_of"] = over, prev["vid"]
            if job["started"] - start > 0.5:
                q("UPDATE jobs SET started=? WHERE id=?", (start, job["id"]))
                log(f"이어 녹화를 {job['started'] - start:.0f}초 앞에서부터 받음" + (f" (앞 조각과 {over:.1f}초 겹침 → 합칠 때 잘라 냄)" if over else "") + f": {job['title']}")
                job["started"] = start
        pos = (rec["media"] + rec.get("skipped", 0)) / 90000
        TAIL[url] = {"base": base, "vid": job["video_id"], "sig": sig, "len": pos, "dt": rec.get("dt", 0) / 90000, "end": job["started"] + pos + rec.get("lost", 0) / 90000,
                     "clean": not any(h[0] > pos - 40 for h in rec.get("holes") or [])}  # 끝 40초 안에 빈 곳이 있으면 끝에서부터 재는 위치가 어긋남 → 자르지 않음
    except Exception as e:
        log(f"이어 녹화 겹침 확인 실패 (녹화는 그대로): {str(e)[:100]}")


def rec_tail(path, rec):
    """녹화가 끝난 파일에서, 마지막으로 본 뒤에 쓰인 끝부분까지 마저 읽어 담긴 길이를 맞춤 (ts_follow 가 읽던 곳부터 이어서).
    녹화 중엔 3초마다 읽는데, 방송이 끝나는 순간 남은 조각이 한꺼번에 쓰이고 파일 이름이 바뀜 → 안 읽으면 성적표가 마지막 몇 초만큼 짧게 적혔음.
    지켜보던 스레드가 아직 안 끝났으면(busy) 손대지 않음 — 둘이 같이 읽으면 같은 곳을 두 번 셈"""
    if rec is None or rec.get("busy"):
        return
    try:
        ts_follow(path, rec)
    except Exception as e:  # 성적표용 숫자일 뿐 — 이것 때문에 녹화 저장이 실패하면 안 됨
        log(f"녹화 끝부분 확인 실패 (녹화는 그대로): {str(e)[:100]}")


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
# 녹화는 끝났고 mp4 로 저장하는 중인 job (상태는 아직 '받는 중'). 저장은 몇 시간 녹화면 몇 분이 걸림 → 그동안 녹화 자리 · '이 채널 녹화 중' 셈에서 빼서
# 방송이 이어지거나 다시 켜지면 저장을 기다리지 않고 바로 녹화 (예전엔 저장이 끝나야 이어서 녹화해, 그 몇 분을 녹화하지 못했음)
REC_OVER = set()
PP_NAME = {"Merger": "영상 · 소리 합치는 중", "Metadata": "제목 · 챕터 넣는 중", "FixupM3u8": "파일 고치는 중",
           "FixupStretched": "파일 고치는 중", "FixupDuplicateMoov": "파일 고치는 중"}  # 다 받은 뒤 오래 걸리는 정리 (큰 파일은 몇 분 ~ 몇십 분)


def run_job(job, s, dl=None):
    jid = job["id"]
    ACTIVE.add(jid)
    CANCEL.discard(jid)  # 예전 취소 요청이 남아 있으면 다시 받기가 바로 취소됐음
    KILLED.discard(jid)  # 지난번 감시자 표시도
    st = "recording" if job["live"] else "downloading"
    LIVE[jid] = {"status": st, "progress": 0, "step": "영상 정보 확인 중"}
    begun, finished = time.time(), []
    sub = job["sub_id"] and q("SELECT name FROM subs WHERE id=?", (job["sub_id"],))
    note(f"{'녹화 준비' if job['live'] else '받기 시작'}: {job['title'] or job['url']}")
    note(f"{job['url']} · {'구독 ' + sub[0]['name'] if sub else '직접 넣음'} · 최대 {s['max_height'] + 'p' if s['max_height'] not in ('', '0') else '최고 화질'}"
         f" · 로그인 {'있음' if cookie_file(job['url']) else '없음'} · 저장 폴더 {s['folder'] or '/'}" + (f" · {job['retries']}번째 다시 시도" if job.get("retries") else ""))
    # 진행 표시: plan = 받을 파일(영상 · 소리)마다 크기, got_by = 파일마다 받은 양 → 영상 + 소리를 합친 전체 기준 한 줄로
    # (예전엔 지금 받는 파일 기준이라 영상을 다 받으면 소리에서 0% 부터 다시 올라갔고, 자막 파일의 크기 · 속도가 영상 것처럼 보였음)
    plan, got_by, last, hist, run = {}, {}, {}, collections.deque(), {"n": 0, "speed": None}
    rec = {}  # 생방송: 녹화하며 센 것 (watch_size · ts_follow 가 채움 — 담긴 길이 · 빈 곳)
    music = job.get("kind") == "music"  # 발표곡: 치지직처럼 '가수/날짜 - 제목 [ID]' (시즌 · 에피소드 번호 없이), nfo · 포스터 없이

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
            if not job["live"] and yielding():  # 녹화가 밀리는 중 → 받던 영상은 천천히 (받은 만큼 쉬어 YIELD_RATE 에 맞춤)
                # shortcut: aria2c 로 받는 치지직 다시보기는 이 콜백이 없어 늦추지 못함(새로 시작만 안 함) — 문제가 되면 멈췄다 이어받게
                time.sleep(min(max(cur - last[key], 0) / YIELD_RATE, 2))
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
            note("고른 화질: " + " + ".join(f"{f.get('resolution') or f.get('format_note') or '?'} {f.get('vcodec') if f.get('vcodec') not in (None, 'none') else f.get('acodec')} "
                                       f"[{f.get('format_id')}] {(plan.get(f.get('format_id')) or 0) / 1e6:.1f}MB" for f in inf.get("requested_formats") or [inf]))
        if what := PP_NAME.get(d.get("postprocessor")):
            LIVE[jid] = {"status": st, "progress": 100, "post": what, "bytes": sum(got_by.values()) or None}

    def fetch(fmt, cookies):
        """fmt = 받을 포맷 고르는 규칙, cookies = 로그인 쿠키 쓸지 (화질이 막혔을 때 다시 시도용)"""
        nonlocal st
        stop = []  # 이번 시도의 진행률 표시 스레드 종료 신호
        for x in (plan, got_by, last, hist, rec):  # 다시 시도면 진행 표시도 처음부터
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
            "outtmpl": outtmpl("EP", False, cz or music),  # 시즌(치지직은 스트리머) 폴더 경로 계산용, 아래에서 최종 이름으로 바꿈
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
            if (jpgs := [t for t in raw.get("thumbnails") or [] if ".webp" not in (t.get("url") or "")]) and not cz:
                raw["thumbnails"] = jpgs  # 유튜브의 jpg 원본을 그대로 (webp 는 더 눌린 그림인 데다 jpg 로 바꾸며 한 번 더 깎였음)
            if music and json.loads(job["opts"] or "{}").get("check_music") and raw.get("categories") and "Music" not in raw["categories"]:
                raise NotSong(f"유튜브 분류가 음악이 아님 ({', '.join(map(str, raw['categories']))[:60]})")  # 이름으로 찾은 영상 → 노래가 아니면 받지 않음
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
            rewind = bool(is_live and cz and can_rewind(job))  # 이어 녹화를 앞에서부터 받을지
            if cz:  # 치지직 생방송 조각(.m4v)은 실제 형식(fMP4)과 확장자가 달라 ffmpeg 가 거부함
                # 다시보기: 네이버 CDN 이 연결 하나당 속도를 제한(실측 1~2.5MB/s) → mp4 는 aria2c 로, 조각(HLS)은 동시에 여러 갈래로
                y.params.update(external_downloader={"http": "aria2c"}, concurrent_fragment_downloads=CHZZK_CONNS,
                                external_downloader_args={"ffmpeg_i": ["-extension_picky", "0"] + (REWIND if rewind else []),
                                                          "aria2c": [f"-x{CHZZK_CONNS}", f"-s{CHZZK_CONNS}", "-k1M",
                                                                     "--file-allocation=none",
                                                                     "--auto-save-interval=1"]})  # 진행 기록(.aria2) 1초마다 → 화면 속도 표시용
            # 파일·폴더 이름용 제목/채널명 (이모지 제거). 실제 제목(메타데이터·nfo·화면)은 이모지 그대로.
            # 생방송은 yt-dlp 처럼 녹화 시작 시각을 붙여 방송마다 이름이 겹치지 않게
            raw["fname_title"] = plain_name(raw.get("title")) + (datetime.now().strftime(" %Y-%m-%d %H_%M") if is_live else "")
            raw["fname_channel"] = plain_name(raw.get("channel") or raw.get("uploader"))
            if music and job["sub_id"] and (sn := q("SELECT name FROM subs WHERE id=?", (job["sub_id"],))):
                raw["fname_channel"] = plain_name(sn[0]["name"])  # 발표곡은 올린 채널이 아니라 구독한 가수 이름의 폴더에 (참여곡 · 음원 채널의 곡도 한곳에)
            base_vid, part = part_of(job["video_id"])
            if is_live and cz and part > 1:  # 이어서 녹화한 파일은 1번째 파일과 같은 폴더 · 같은 이름 (방송 중 제목이 바뀌어도)
                first = (q("SELECT filepath FROM jobs WHERE video_id=?", (base_vid,)) or [{}])[0].get("filepath") or next(
                    (f for f in glob.glob(os.path.join(glob.escape(safe_dir(s["folder"])), "**", f"*{glob.escape(f'[{base_vid}]')}*"), recursive=True)
                     if os.path.isfile(f)), None)  # 1번째 조각을 아직 저장 중일 수 있음 → 녹화 파일로
                if m := re.match(r"(\d{4})-(\d\d)-(\d\d) - (.+) \[", os.path.basename(first or "")):
                    raw["upload_date"], raw["fname_title"] = "".join(m.groups()[:3]), m.group(4)
            season_dir = os.path.dirname(y.prepare_filename(raw))  # 치지직은 스트리머 폴더
            ep = "" if cz or music else episode_code(season_dir, raw["upload_date"], job["video_id"])
            y.params["outtmpl"]["default"] = outtmpl(ep, s["video_folder"] == "1" and not music, cz or music)
            langs = [] if is_live else subtitle_langs(raw, s["subtitles"])
            if langs:  # 형식(vtt 등) 상관없이 받아서 Plex/Jellyfin 이 읽는 srt 로 변환 → "영상이름.ko.srt"
                y.params.update(writesubtitles=True, writeautomaticsub=True, subtitleslangs=langs,
                                subtitlesformat="srt/vtt/ass/best",
                                sleep_interval_subtitles=int(float(s["sleep_requests"])) + 1)  # 자막 요청 사이 대기
                y.add_post_processor(FFmpegSubtitlesConvertorPP(y, format="srt"), when="before_dl")
            if is_live:
                st = "recording"
                rec["rewind"] = rewind
                # yt-dlp 의 'mp4 로 고치기'(FixupM3u8)는 끔: 바로 뒤 remux 가 같은 일을 함. 예전엔 그 단계가 실패하면
                # 다 녹화한 방송이 '오류'가 되고 파일은 목록과 끊긴 채 남았음 (큰 녹화는 파일을 두 번 통째로 다시 썼음)
                y.params["fixup"] = "never"
                raw.pop("__post_extractor", None)  # 생방송엔 댓글이 없음 (댓글 받기를 켜 뒀어도 묻지 않음)
                # 실제 녹화 시작 (끊김 기록의 '빠진 시간' · 채팅 위치 계산용) + 채널 이름 · 날짜를 먼저 적어 둠:
                # 예전엔 영상 정보를 녹화가 끝날 때만 적어서, 중간에 끊겨 보존된 녹화는 카드에 스트리머 이름 없이 '치지직'으로만 보였음
                first = {k: v for k, v in (("channel", raw.get("channel") or raw.get("uploader")), ("upload_date", raw.get("upload_date"))) if v}
                q("UPDATE jobs SET started=?, meta=json_patch(COALESCE(meta, '{}'), ?) WHERE id=?", (time.time(), json.dumps(first, ensure_ascii=False), jid))
                job["started"] = time.time()
                log(f"라이브 녹화 시작: {job['title']}")
                if s.get("chat", "live") != "off":  # 채팅도 같이 저장 (녹화가 끝나면 stop 으로 같이 멈춤)
                    threading.Thread(target=chzzk_chat_live if cz else yt_chat_live, args=(job, s, stop), daemon=True).start()
                if cz:  # 방송 제목 · 카테고리가 바뀐 때를 적어 둠 → 챕터
                    threading.Thread(target=live_marks, args=(job, stop), daemon=True).start()
            else:  # 녹화본(MPEG-TS, 마지막 프레임 잘림)은 메타데이터 단계에서 실패하므로 일반 영상만
                if s["sponsorblock"] == "1" and not cz:  # 광고·협찬 구간을 챕터로 표시만 (remove 없음 → 영상은 그대로)
                    y.add_post_processor(SponsorBlockPP(y), when="after_filter")
                    y.add_post_processor(ModifyChaptersPP(y), when="post_process")
                # 챕터: 유튜브 설명란의 타임스탬프 → 플레이어(Plex·VLC 등)에서 구간 이동
                y.add_post_processor(FFmpegMetadataPP(y, add_metadata=True, add_chapters=True), when="post_process")
            w = None
            if is_live or cz:
                name = watch_name(y.prepare_filename(raw), raw["id"])
                w = threading.Thread(target=watch_size, args=(jid, season_dir, name, stop, is_live, rec if is_live else None), daemon=True)
                w.start()
            try:
                return raw, y.process_ie_result(raw, download=True), is_live, cz
            finally:
                stop.append(True)
                if is_live:
                    REC_END[job["url"]] = time.time()
                    if w:  # 지켜보던 스레드가 끝나기를 잠깐 기다림 (3초마다 돌아 곧 끝남) → 그 뒤에 끝부분을 마저 읽고(rec_tail), 뒤처짐 값도 다시 안 생김
                        w.join(10)
                        if w.is_alive():
                            rec["busy"] = True
                BEHIND.pop(jid, None)  # 녹화가 끝남 → 마지막 '뒤처짐' 값이 저장하는 동안(길면 수십 분) 일반 받기를 계속 세워 두지 않게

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
        if not is_live and not cz and info.get("timestamp"):
            # 올라온 날(upload_date)은 세계 표준시 날짜라, 한국 새벽~아침에 올라온 영상이 달력에서 전날로 찍혔음 → 서버 시간대의 날을 따로 적음 (DAY 가 씀)
            # 치지직은 빼 둠: 거기 시각은 한국 시각이 세계 표준시로 읽힌 값이라 upload_date 가 이미 한국 날짜 (위 fetch 의 설명). 파일 이름 · nfo 의 날짜는 그대로
            try:
                day = time.strftime("%Y%m%d", time.localtime(info["timestamp"]))
            except (OverflowError, OSError, TypeError, ValueError):  # 이상한 시각 값 하나로 다 받은 영상을 오류로 만들지 않게
                day = None
            if day and day != meta["upload_date"]:
                meta["day"] = day
        if is_live:  # 녹화 파일 경로부터 기록: 저장 중 재시작으로 끊기거나 아래 검사가 실패해도 녹화본을 찾을 수 있게 (lifespan · init_db)
            q("UPDATE jobs SET filepath=? WHERE id=?", (orig, jid))
            rec_tail(orig, rec)
            rewound(job, rec)
            REC_OVER.add(jid)
            if dl:
                dl.set()  # 녹화는 끝남 → 녹화 스레드를 먼저 풀어 줌 (continue_live: 방송이 이어지면 저장을 기다리지 않고 바로 다음 조각 녹화)
        try:
            dur = info.get("duration") or (probe_duration(orig) if is_live else 0)  # 생방송은 길이 정보가 없어 녹화 파일에서 읽음
        except subprocess.SubprocessError:  # 느린 NAS 의 시간 초과 (예전엔 몇 시간 녹화가 '오류'가 되고 파일은 목록과 끊긴 채 남았음)
            dur = 0
        if is_live and dur and not meta["duration"]:
            meta["duration"] = dur  # 녹화본 길이 (예전엔 비어 있어 카드에 길이가 안 나오고, 다시보기와 견줄 때마다 파일을 다시 읽었음)
        if is_live:  # 녹화 파일(MPEG-TS) → 재생 잘 되는 mp4 로 (화질 그대로 옮겨 담기만)
            ud = meta["upload_date"] or raw["upload_date"]
            chap = chapters_of(job, rec.get("holes") or [])
            chapter_meta(meta, chap)
            try:
                path = remux(orig, dur, jid, {"title": info.get("title"), "artist": meta["channel"], "date": f"{ud[:4]}-{ud[4:6]}-{ud[6:]}",
                                              "synopsis": meta["description"], "description": meta["description"]}, rec.get("media", 0) / 90000, chap)
            except RuntimeError as e:  # 저장만 실패 → 녹화 파일 그대로 완료 (대부분 플레이어에서 재생됨). 나중에 다시 정리 (retry_unsaved)
                if jid in CANCEL:
                    raise
                meta["unsaved"] = str(e)[-200:]
                log(f"{info.get('title')} — {str(e)[-150:]}")
            rec_report(meta, path, rec, dur)
        meta["size"] = os.path.getsize(path)
        bad, broken = check_file(path, None if is_live else info.get("duration"))
        if bad and broken and not is_live:  # 열리지 않는 파일은 지우고(남겨 두면 다음에 '이미 받은 파일'로 건너뜀) 조금 뒤 다시
            os.remove(path)
            raise RuntimeError(f"받은 파일 검사 실패: {bad}")
        kept = job["filepath"] + ".keep" if job["filepath"] and not is_live else ""
        if kept and os.path.isfile(kept):
            # 다시 받기(직접 누름 · 화질 올려 받기): 새 파일을 확인하지 못했거나 기존 파일보다 짧으면 쓰지 않음 → 아래 except 가 비켜 둔 기존 파일을 되돌림.
            # 예전엔 그래도 기존 파일을 지워서, 덜 받힌 파일이나 올린 사람이 그사이 잘라 낸 영상으로 바뀌었음
            try:
                was, got = probe_duration(kept), probe_duration(path)
            except subprocess.SubprocessError:
                was = got = None
            worse = "새 파일을 확인하지 못함" if broken is None or got is None else was > 0 and got < was - max(3, min(was * 0.03, 10)) and f"기존 파일보다 짧음 (기존 {was:.0f}초 → 새 파일 {got:.0f}초)"
            if worse:
                os.remove(path)
                raise RuntimeError(f"새로 받은 파일을 쓰지 않음 — {worse}")
            event("refetch", f"다시 받음: {info.get('title') or job['title']} (기존 {was:.0f}초 → 새 파일 {got:.0f}초)")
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
        for what, step in () if cz or music else (("포스터", lambda: ensure_poster(path, info, job["sub_id"])),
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
          (path, twin_title(job, info.get("title")), json.dumps(meta, ensure_ascii=False), time.time(), jid))
        log(f"완료: {info.get('title')}")
        if job_col(jid, "song") is not None:
            try:
                place_song(jid)
            except Exception as e:  # 받은 것은 그대로 완료. 다음 차례(place_songs)에 다시
                q("UPDATE jobs SET song='' WHERE id=?", (jid,))
                log(f"노래를 두 곳에 두지 못함 (다음에 다시): {info.get('title')} — {str(e)[:100]}")
        took = max(time.time() - begun, 1)
        note(f"{meta['size'] / 1e6:,.1f}MB · 길이 {hms(meta.get('duration') or dur or 0)} · {meta.get('resolution') or '?'} · {meta.get('vcodec') or '?'}/{meta.get('acodec') or '?'}"
             f" · 걸린 시간 {hms(took)}" + ("" if is_live else f" (평균 {meta['size'] / 1e6 / took:.1f}MB/s · 준비와 정리 포함)") + (f" · 자막 {', '.join(meta['subtitles'])}" if meta["subtitles"] else "") + f" — {path.removeprefix(HOST)}")
        if s.get("chat") == "all" and not is_live and (cz or info.get("live_status") == "was_live"):  # 지난 방송의 채팅 (설정)
            threading.Thread(target=chat_replay, args=(job, s, cz), daemon=True).start()
        if cz and not job["live"] and job.get("live_open") and settings()["gap_keep_rec"] == "0" and not meta.get("check_warn") and broken is not None:  # 길이가 이상하거나 확인하지 못한 다시보기는 믿지 않음
            try:
                drop_recordings(job["live_open"], job["sub_id"], probe_duration(path))  # 원본이 알려 준 길이가 아니라 받은 파일을 잰 길이로  # 다시보기로 빈 곳을 메움 → 끊긴 녹화본은 지움 (설정)
            except Exception as e:  # 이미 '완료'한 다시보기가 정리 실패 때문에 '오류'로 바뀌지 않게
                log(f"끊긴 녹화본 정리 실패: {job['title']} — {str(e)[:100]}")
    except Exception as e:
        msg = str(e)
        if jid not in CANCEL:  # 화면 · 목록에는 앞부분만 남으므로 전문은 여기에. yt-dlp 오류가 아니면 어느 줄에서 났는지도
            note(f"멈춘 까닭 전문 ({type(e).__name__}): {msg[:3000]}" + ("" if isinstance(e, (yt_dlp.utils.YoutubeDLError, NotSong)) else "\n" + traceback.format_exc()))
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
              (orig, twin_title(job, info.get("title")), json.dumps(meta | {"size": os.path.getsize(orig)} | ({"unsaved": "저장을 멈춰 녹화 파일 그대로 둠 (나중에 다시 정리합니다)"} if is_live else {}),
                         ensure_ascii=False), time.time(), jid))  # unsaved: 예전엔 표시가 없어, 속이 MPEG-TS 인 채로 남고 다시 정리(retry_unsaved)도 안 했음
            log(f"저장 취소 → 녹화 파일 그대로 둠: {job['title']}")
        elif jid in CANCEL:
            q("UPDATE jobs SET status='cancelled', error=NULL WHERE id=?", (jid,))
            cleanup_partial(job["video_id"], s)
            log(f"취소: {job['title']}")
        elif isinstance(e, NotSong):  # 이름으로 찾은 영상이 노래가 아니었음 → 목록에서 빼고, 다음에 또 찾지 않게 기억
            q("INSERT OR REPLACE INTO removed(video_id, t, sub_id, kept) VALUES(?,?,?,0)", (job["video_id"], time.time(), job["sub_id"]))
            q("DELETE FROM jobs WHERE id=?", (jid,))
            log(f"발표곡으로 찾았지만 받지 않음: {job['title']} — {msg[:100]}")
        elif BOT_RE.search(msg) and platform_of(job["url"]) == "youtube":
            # 유튜브에만: 치지직은 쉬는 시간이 없어, 예전엔 치지직이 429 를 주면 '대기 → 바로 다시'를 쉬지 않고 되풀이했고 유튜브까지 멈췄음
            q("UPDATE jobs SET status='queued', progress=0 WHERE id=?", (jid,))  # 쉬었다가 다시 시도
            cooldown(msg)
        elif UPCOMING_RE.search(msg):
            q("DELETE FROM jobs WHERE id=?", (jid,))  # 아직 시작 안 한 라이브 → 다음 확인 때 다시 등록
            log(f"예정된 라이브, 시작 후 다시 확인: {job['title']}")
        elif (job["live"] and NOT_LIVE_RE.search(msg) and (job["retries"] or 0) < 6
              and not keep_partial(job["video_id"], s, dry=True) and live_now(job) is not False):  # 확인이 안 될 때(None)도 다시 — 끝났다고 단정하지 않음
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
            if kept:  # 이어 녹화를 먼저: 녹화 스레드를 풀어 준 뒤에 정리 (정리는 몇 시간 녹화면 몇 분 — 예전엔 그동안 방송을 녹화하지 못했음)
                # 경로부터 기록: 정리하는 도중 다시 켜져도 이 파일을 찾아 이어 감 (lifespan). 안 적으면 '처음부터 다시 녹화'로 돌아가
                # 보존한 앞부분은 목록에서 빠지고, 이미 이어 녹화 중인 다음 조각과 같은 방송을 둘이 녹화함
                q("UPDATE jobs SET filepath=? WHERE id=?", (kept, jid))
                rec_tail(kept, rec)
                rewound(job, rec)
                REC_OVER.add(jid)
                if dl:
                    dl.set()
            ended = kept and live_now(job) is False  # 확인이 안 되면(None) 끝난 걸로 적지 않음 — 인터넷이 끊겨 녹화가 끝난 것일 수 있음
            if kept:  # 방송이 끝나서 끊긴 것(정상 종료) · 방송 중에 끊긴 조각 둘 다 mp4 로 정리 (썸네일도)
                # (예전엔 방송 중에 끊긴 조각은 MPEG-TS 원본 그대로 남아, 마지막 조각과 형식이 달라 자동 합치기도 안 됐음)
                kept = finish_kept(job, kept, rec)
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
        BEHIND.pop(jid, None)
        REC_OVER.discard(jid)


def watch_name(path, vid):
    """받는 중인 파일을 찾을 이름: '… [영상ID]' 까지. ID 를 빼고 제목 · 시작 시각으로만 찾으면 같은 분에 시작한 본 녹화와 예비 녹화가 서로의 파일을 집음
    → 담긴 길이를 남의 파일에서 세어 저장이 거부되고, 한쪽이 멈춰도 다른 쪽이 자라는 것을 보고 멈춤을 알아채지 못함"""
    return os.path.basename(path).split(f" [{vid}]")[0] + f" [{vid}]"


def watch_size(jid, d, name, stop, live=True, st=None):
    """라이브(ffmpeg)·치지직 다시보기(aria2c)는 yt-dlp 진행률 콜백이 없음 → 받는 중인 파일을 3초마다 보고 표시
    파일 이름은 'name + 녹화 시작 시각' 이라 앞부분으로 찾음 (영상별 폴더 안까지).
    aria2c 는 파일을 전체 크기로 먼저 만들어서 파일 크기·디스크 사용량으로는 못 봄 (NAS·exFAT 은 시작하자마자 '다 받음'으로 보임)
    → aria2c 가 기록하는 완료 조각 목록(.aria2)으로 계산"""
    pat = os.path.join(glob.escape(d), "**", glob.escape(name) + "*.part")
    status = "recording" if live else "downloading"
    every = 3 if live else 1  # 다시보기는 1초마다 (예전엔 3초마다라 속도가 6초 뒤에야 처음 보였고, 짧은 영상은 속도를 못 보고 끝났음)
    st, hist = {} if st is None else st, collections.deque(maxlen=6 if live else 10)  # st: 멈춤 감시 · 녹화 시각 따라가기 (녹화가 끝나면 run_job 이 읽음) · hist: 최근 (시각, 받은 양) — 속도는 약 10~15초 평균 (aria2c 는 조각이 끝날 때만 늘어 짧게 보면 0 ↔ 2MB/s 로 튐)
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
            if live and f:  # 영상 시각을 따라가 실제로 담긴 길이 · 빈 곳을 셈 + 1분마다 끝난 뒤 mp4 로 옮겨 담을 공간(녹화 파일만큼 더)이 남았는지
                try:  # 이 확인이 실패해도 아래 멈춤 감시는 그대로 돌아야 함 (녹화를 지키는 쪽이 먼저)
                    ts_follow(f, st)
                    if time.time() - st.get("space_t", 0) > 60:
                        low = free_space(os.path.dirname(f))[1] < got * 1.02 + 50e6
                        if low and not st.get("nospace"):
                            log(f"녹화를 mp4 로 정리할 공간이 모자랄 수 있음 (그러면 녹화 파일 그대로 둠): {os.path.basename(f)[:80]}")
                        st.update(space_t=time.time(), nospace=low)
                except Exception as e:
                    if not st.get("follow_err"):
                        log(f"녹화 상태 확인 실패 (녹화는 그대로): {str(e)[:100]}")
                    st["follow_err"] = True
            LIVE[jid] = {"status": status, "bytes": got, "speed": speed, "total": total,
                         "eta": int((total - got) / speed) if total and speed else None,
                         "progress": got / total * 100 if total else 0, **(rec_now(jid, st) if live else {}),
                         **({"nospace": True} if st.get("nospace") else {})}
            if live and f:  # .part 가 없어짐 = 녹화가 끝나 저장 중 (멈춤 아님)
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
        # 녹화 중인 ffmpeg 만 (yt-dlp 가 '.part' 에 씀). 예전엔 녹화가 끝난 뒤 mp4 로 고치는 yt-dlp ffmpeg 까지 멈춰
        # 방송 끝 무렵 녹화본이 오류 없이 앞 20분쯤만 남거나, 큰 파일은 'Starting second pass' 오류로 끝났음
        if [a for a in cmd if a][-1].endswith(b".part"):  # 마지막 칸 = 쓰는 파일 (/proc 명령줄은 끝에 빈 칸이 붙음). 미리보기는 .part 를 읽기만 함
            try:
                if now:
                    os.kill(pid, 9)
                    return True
                if stat.S_ISFIFO(os.stat(f"/proc/{pid}/fd/0").st_mode):  # 표준 입력이 파이프일 때만 — 파일이면 쓰려고 여는 순간 그 파일이 비워짐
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
    roots, n = library_roots(), 0  # 다운로드 폴더 + 절대 경로로 정한 저장 위치(/volume1/… 등)도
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
    for d in glob.glob(os.path.join(glob.escape(EXTRA), "clip-*")):  # 구간 저장을 보내는 도중 꺼져 남은 임시 폴더 (한 시간짜리면 몇 GB)
        shutil.rmtree(d, ignore_errors=True)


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
    m = re.fullmatch(r"(chzzk-live-\d+(?:-b)?|[\w-]{11})-p(\d+)", vid)
    return (m.group(1), int(m.group(2))) if m else (vid, 1)


def live_now(job, patient=0):
    """이 녹화 작업의 방송이 아직 켜져 있는지 (치지직: 같은 방송 ID, 유튜브: is_live).
    확인 자체가 실패하면(인터넷 · API 가 잠깐 끊김) 세 번까지 다시 해 보고 None (= 모름 — 켜져 있다고도 끝났다고도 못 함).
    patient(초)를 주면 그동안은 포기하지 않고 계속 확인:
    녹화가 끝난 까닭이 바로 그 끊김일 때(집 인터넷이 잠깐 끊김 · 정전 뒤 서버가 공유기보다 먼저 켜짐), 예전엔 10초쯤 만에 '방송 끝'으로 보고
    그 방송의 나머지를 영영 녹화하지 않았음 (같은 방송은 이미 목록에 있어 방송 감시도 새 녹화를 만들지 않음)"""
    cz, t0, n = "chzzk.naver.com" in job["url"], time.time(), 0
    while True:
        try:
            if cz:  # 채널이 방송 중이면 같은 방송으로 봄 (제목 등을 바꾸면 방송 ID 가 바뀔 수 있음)
                on = bool(chzzk_live(re.search(r"/live/([0-9a-f]{32})", job["url"]).group(1)))
            else:
                with yt_dlp.YoutubeDL(base_opts(settings(), job["url"])) as y:
                    on = y.extract_info(job["url"], download=False, process=False).get("live_status") == "is_live"
            if n >= 3:
                log(f"방송 상태 확인됨 ({(time.time() - t0) / 60:.0f}분 만에 · {'방송 중' if on else '방송 끝'}): {job['title']}")
            return on
        except Exception as e:
            n += 1
            # 더 기다릴 만한 실패인지: 치지직 확인은 무엇이든 (묻는 것 하나뿐인 가벼운 요청), 유튜브는 닿지 않을 때 · 막는 중일 때
            # (막는 중에 계속 물으면 더 막힘 → 10분에 한 번씩만. 없는 영상 · 비공개 같은 확실한 답은 기다리지 않음)
            bot = not cz and bool(patient and BOT_RE.search(str(e)))
            unknown = cz or bot or bool(TRANSIENT_RE.search(str(e)))
            if n >= 3 and not (unknown and time.time() - t0 < patient):
                log(f"방송 상태 확인 실패: {job['title']} — {str(e)[:100]}")
                return None
            if n == 3:
                log(f"방송 상태를 확인하지 못함 → 될 때까지 다시 확인: {job['title']} — {str(e)[:100]}")
            if patient:
                REC_END[job["url"]] = time.time()  # 아직 이어서 녹화할 참 → 그동안 방송 감시가 같은 방송을 새 녹화로 또 만들지 않게 (recording)
            time.sleep(600 if bot else 5 if n < 3 else 15 if cz else 60)


def parts_of(vid):
    """같은 방송의 녹화 조각들 (끊겨서 -p2, -p3… 로 나뉜 것까지, 녹화한 순서)"""
    base = part_of(vid)[0]
    return [p for p in q("SELECT id, video_id, status, started, cut FROM jobs WHERE video_id=? OR video_id LIKE ? ORDER BY id", (base, base + "-p%"))
            if part_of(p["video_id"])[0] == base]


def merge_when_saved(job):
    """조각들을 한 파일로. 아직 저장 중인 조각이 있으면(이 조각이든 앞 조각이든) 그 저장이 끝난 뒤에 — 저장을 마친 쪽이 다시 부름.
    (앞 조각을 저장하는 동안 다음 조각을 녹화하므로, 다음 조각이 먼저 끝날 수 있음)"""
    busy = [p["id"] for p in parts_of(job["video_id"]) if p["status"] == "downloading" or p["id"] in SAVING]
    if busy:
        MERGE_AFTER.update(busy)
    else:
        auto_merge(job)


def live_ended(job):
    """방송 끝 + 여러 조각 → 한 파일로"""
    if part_of(job["video_id"])[1] > 1 and settings()["auto_merge"] == "1":
        merge_when_saved(job)


WAIT_LIVE = 3 * 3600  # 녹화가 끝난 뒤 방송 상태가 확인되지 않을 때 기다려 주는 시간 (초)


def waiting_live(skip=()):
    """이어서 녹화할지 확인하던 중에 꺼진 녹화 → 켤 때 다시 확인할 것 (continue_live).
    '끊김' 표시가 최근(기다려 주는 시간 안)이고, 그 방송 · 채널의 가장 새 녹화인 것만 — 더 새 녹화(다음 조각 · 새 방송)가 있으면 그쪽이 이어 감.
    skip = 재시작으로 끊겨 이미 이어 가기로 한 작업 id"""
    return [j for j in q("SELECT * FROM jobs WHERE status='done' AND live=1 AND cut > ?", (time.time() - WAIT_LIVE,))
            if j["id"] not in skip and not q("SELECT 1 FROM jobs WHERE url=? AND live=1 AND id>? LIMIT 1", (j["url"], j["id"]))]


def continue_live(job):
    """녹화가 끝났는데(끊김·오류) 방송이 아직 이어지면 바로 이어서 녹화 → 새 파일 '…[ID-p2]'. 다음 녹화 스레드가 5초 안에 시작.
    사용자가 중지·취소했거나 방송이 끝났으면 안 함. ponytail: 같은 방송 최대 50번까지 (계속 실패하는 방송에서 무한 반복 방지)"""
    if (st := job_col(job["id"], "status")) is None:  # 목록에서 빠진 작업 (방송이 이미 끝나 녹화할 게 없던 조각 등)
        return
    if job["id"] in STOPPED or st == "cancelled":
        STOPPED.discard(job["id"])
        if st in ("done", "downloading"):  # 직접 멈춘 녹화도 앞 조각이 있으면 한 파일로 (예전엔 방송이 끝나서 멈춘 때만 합쳤음)
            live_ended(job)
        return
    if job_col(job["id"], "error") == ADULT_MSG:
        return  # 성인 인증 실패는 이어서 녹화해도 또 실패
    if job["id"] in RETRY_LIVE:  # 같은 작업을 다시 녹화하기로 함 (방송 시작 직후 재시도) → 새 파일로 이어 가지 않음
        RETRY_LIVE.discard(job["id"])
        return
    # 'downloading' = 녹화는 끝났고 mp4 로 저장하는 중 (녹화 스레드는 녹화가 끝나거나 작업이 끝난 뒤에만 여기로 옴)
    if st not in ("done", "error", "downloading"):
        return  # 대기열로 돌아감(유튜브 차단으로 쉼 등) → 그 작업이 다시 녹화함. 예전엔 여기서 새 조각(-p2)도 만들어 같은 방송을 둘이 녹화했음
    base, n = part_of(job["video_id"])
    if n >= 50:
        return
    if st == "error":  # 녹화한 것 없이 실패 → 조금씩 더 쉬었다 다시 (예전엔 쉬지 않고 50번을 연달아 시도해 1분 만에 오류 카드 50장이 쌓였음)
        time.sleep(min(n * 5, 60))
    # '끊김' 표시를 먼저 적어 둠 (방송 중에 녹화가 끝남 → 영상 정보에 표시): 아래 확인을 기다리는 사이 다시 켜져도(정전 · 업데이트)
    # 켤 때 이어서 확인함 (waiting_live). 방송이 끝난 것으로 확인되면 지움
    mine = q("UPDATE jobs SET cut=? WHERE id=? AND cut IS NULL RETURNING id", (time.time(), job["id"]))
    on = live_now(job, patient=WAIT_LIVE)  # 확인이 안 되면(인터넷이 끊김) 세 시간까지는 될 때까지 — 그사이 방송이 이어지고 있을 수 있음
    if not on:
        if on is False and mine:
            q("UPDATE jobs SET cut=NULL WHERE id=?", (job["id"],))  # 방송이 끝나서 녹화가 끝난 것 → 끊긴 게 아님
        REC_END.pop(job["url"], None)  # 이어서 녹화할 게 없음 → 방송이 새로 켜지면 1분을 기다리지 않고 바로 녹화 (recording)
        live_ended(job)
        return
    if add_entries([{"id": f"{base}-p{n + 1}", "url": job["url"], "title": job["title"], "live_status": "is_live",
                     "thumbnail": job["thumb"], "open_date": job.get("live_open")}], "streams", job["sub_id"], json.loads(job["opts"] or "{}"),
                   filt=False):  # 이어 녹화는 필터 없이 (방송 중 제목이 제외 단어로 바뀌어도 나머지 방송까지)
        log(f"녹화 끊김 → 이어서 녹화 ({n + 1}번째 파일): {job['title']}")


def check_file(path, want=None):
    """받은 직후 파일 검사 → (문제 이유 또는 None, 깨졌는지). 깨짐 = 길이를 아예 못 읽음 (열리지 않음).
    길이 차이는 깨짐이 아님 — 유튜브가 알려 주는 길이가 실제와 다른 영상(라이브 다시보기 등)이 있어,
    예전엔 멀쩡한 파일을 지우고 다시 받기를 반복하다 영상을 잃을 수 있었음. 느린 NAS 에서 시간 초과면 검사를 건너뜀 → (None, None)"""
    try:
        got = probe_duration(path)
        if got <= 0:  # 한 번 더: 검사 프로그램이 잠깐 실패한 것(디스크 · 메모리)을 '손상'으로 보고 멀쩡한 파일을 지우지 않게
            time.sleep(2)
            got = probe_duration(path)
    except subprocess.SubprocessError:
        return None, None  # 검사하지 못함 (False = 검사했고 열림)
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


def finish_kept(job, path, rec=None):
    """끊긴 녹화(보존한 MPEG-TS) → 정상 종료와 같게 정리: mp4 로 옮겨 담기 · 썸네일 · 크기/길이 · 녹화 성적표 기록. 실패하면 보존한 파일 그대로 → 그 경로.
    rec = 녹화하며 센 것 (없으면 지난번에 적어 둔 길이로 확인)"""
    if path.endswith(".part"):  # 이름을 못 바꾼 채 보존한 파일(잠김)은 건드리지 않음
        return path
    load = lambda: json.loads(job_col(job["id"], "meta") or "{}")
    save = lambda m: q("UPDATE jobs SET meta=? WHERE id=?", (json.dumps(m, ensure_ascii=False), job["id"]))
    try:
        was = load().get("rec") or {}
        want = rec["media"] / 90000 if rec and rec.get("media") else was.get("sure", was.get("len")) or 0
        chap = chapters_of(job, (rec or was).get("holes") or [])
        dur = probe_duration(path)
        out = remux(path, dur, job["id"], {"title": job["title"]}, want, chap)
        meta = chapter_meta(load() | {"size": os.path.getsize(out)}, chap)
        meta.pop("unsaved", None)
        save(rec_report(meta, out, rec, dur))
        frame_thumb(out, dur)
        return out
    except Exception as e:
        log(f"끝난 녹화 정리 실패 (녹화 파일은 그대로): {job['title']} — {str(e)[-120:]}")
        try:  # '정리 못 함' 표시 → 영상 창에 알리고 나중에 다시 정리 (retry_unsaved)
            save(rec_report(load() | {"unsaved": str(e)[-200:]}, path, rec))
        except Exception:
            pass
        return path


def retry_unsaved():
    """mp4 로 정리하지 못해 녹화 파일(MPEG-TS) 그대로 둔 녹화를 다시 정리 (공간이 생겼거나 잠깐의 오류였을 때). 한 번에 하나씩 뒤에서,
    녹화마다 세 번까지 (공간이 아직 모자라면 세지 않고 다음에)"""
    with SAVE_LOCK:  # 확인과 표시를 한 번에 (한 시간마다 도는 것과 '폴더 다시 읽기'가 겹쳐도 하나만)
        if STATE.get("tidying"):
            return
        STATE["tidying"] = True
    todo = []
    try:
        for j in q("SELECT id, filepath, meta FROM jobs WHERE status='done' AND live=1 AND json_extract(meta, '$.unsaved') IS NOT NULL"):
            p = j["filepath"]
            if (json.loads(j["meta"]).get("unsaved_n", 0) < 3 and p and is_ts(p) and not p.endswith(".part") and j["id"] not in SAVING | MERGING
                    and time.time() - os.path.getmtime(p) > 600  # 10분 넘게 안 바뀐 파일만 (폴더에 복사해 넣는 중인 파일을 건드리지 않게)
                    and free_space(os.path.dirname(p))[1] >= os.path.getsize(p) * 1.02 + 50e6):
                todo.append(j["id"])
    except BaseException:  # 고르다 실패(NAS 가 잠깐 끊김 · DB 잠김) → '하는 중' 표시를 내림 (남으면 재시작 전까지 다시 정리를 안 함)
        STATE["tidying"] = False
        raise
    if not todo:
        STATE["tidying"] = False
        return

    def work():
        try:
            for jid in todo:
                q("UPDATE jobs SET meta=json_set(meta, '$.unsaved_n', COALESCE(json_extract(meta, '$.unsaved_n'), 0) + 1) WHERE id=?", (jid,))
                finish_resumed(jid)
        finally:
            STATE["tidying"] = False
    threading.Thread(target=work, daemon=True, name="녹화 다시 정리").start()


SAVING = set()  # 재시작 뒤 mp4 로 저장 중인 '완료' 녹화 (화면에 진행률 표시 · 그동안 삭제 막기)
SAVE_LOCK = threading.Lock()


def finish_resumed(jid):
    """재시작으로 끊긴 녹화를 mp4 로 정리. 그동안 화면엔 '저장 중'"""
    with SAVE_LOCK:  # 같은 녹화를 둘이 동시에 정리하지 않게 — 둘이 같은 임시 파일에 쓰면 깨진 파일이 하나뿐인 녹화 원본을 덮음
        if jid in SAVING or jid in MERGING:  # 합치는 중인 조각은 건드리지 않음 — 정리가 합치기보다 늦게 끝나면 합친 파일을 1번째 조각만으로 덮었음 (나머지 조각은 이미 지운 뒤)
            return
        SAVING.add(jid)
    j = []
    try:
        j = q("SELECT * FROM jobs WHERE id=?", (jid,))
        if not j or not j[0]["filepath"]:
            return
        out = finish_kept(j[0], j[0]["filepath"])
        q("UPDATE jobs SET filepath=? WHERE id=?", (out, jid))
    finally:
        SAVING.discard(jid)
        LIVE.pop(jid, None)
        CANCEL.discard(jid)
    if jid in MERGE_AFTER:  # 저장하는 사이 방송이 끝난 걸 확인함 → 이제 조각 합치기
        MERGE_AFTER.discard(jid)
        merge_when_saved(j[0])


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
                        "-vf", "scale=-2:'min(1080,ih)'", "-q:v", "2", jpg], timeout=120, capture_output=True)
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
        urls += [f"https://i.ytimg.com/vi/{j['video_id']}/{n}.jpg" for n in ("maxresdefault", "sddefault", "hqdefault")]
    for u in urls:
        if not (u and u.startswith("https://")):
            continue
        try:  # webp 등으로 올 수 있어 ffmpeg 로 jpg 로 (https 로만)
            r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-protocol_whitelist", "https,tls,tcp,crypto", "-i", u, "-frames:v", "1", "-q:v", "2", base + ".jpg"],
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
    for f in glob.glob(glob.escape(extra(vid, "")) + "*") + glob.glob(glob.escape(os.path.join(extra_side(), os.path.basename(extra(vid, "")))) + "*"):
        rm(f)
    for tb in ("history", "watched", "marks", "list_items", "plays"):
        q(f"DELETE FROM {tb} WHERE video_id=?", (vid,))


SPEECH_DIR = os.path.join(CONFIG, "speech")  # 받아쓰기 프로그램(lib) · 모델(models): 켠 사람만 내려받음 (이미지에 넣으면 모두가 400MB 넘게 더 받음)
SPEECH_PKG = "faster-whisper==1.2.1"  # 이 버전으로 재 봄 (맥북 CPU 4개: base 는 실시간의 22배 · small 은 6.6배)
SPEECH, SPEECH_BAD = {}, set()  # 지금 상태 {now, pct, err, done} (현황) · 이번에 켠 뒤로 실패한 영상 (다시 켜면 한 번 더 해 봄)


def speech_ready():
    """받아쓰기 프로그램이 있는 폴더. 없으면 내려받음 (처음 한 번 · 260MB쯤)"""
    lib = os.path.join(SPEECH_DIR, "lib")
    if not os.path.isdir(os.path.join(lib, "faster_whisper")):
        log("받아쓰기 프로그램을 내려받는 중 (처음 한 번 · 260MB쯤)")
        shutil.rmtree(lib + ".tmp", ignore_errors=True)
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "--disable-pip-version-check", "--root-user-action=ignore", "--target", lib + ".tmp", SPEECH_PKG],
                           capture_output=True, text=True, timeout=3600)
        if r.returncode:
            shutil.rmtree(lib + ".tmp", ignore_errors=True)
            raise RuntimeError("받아쓰기 프로그램을 내려받지 못함: " + (r.stderr.strip().splitlines() or ["?"])[-1][:150])
        shutil.rmtree(lib, ignore_errors=True)
        os.replace(lib + ".tmp", lib)
    return lib


def file_stamp(p):
    """파일이 그대로인지 견줄 값 (크기, 고친 때). 없으면 None"""
    try:
        st = os.stat(p)
        return st.st_size, int(st.st_mtime)
    except OSError:
        return None


def speech_next():
    """다음에 받아쓸 영상: 다 받은 지 30분 넘은 것 가운데 최근 것부터, 아직 안 한 것.
    녹화 조각은 그 방송의 녹화가 다 끝난 뒤에 (방송이 끝나면 조각이 합쳐져 처음부터 다시 받아써야 함 — 몇 시간치 CPU 를 버림). 저장 · 합치는 중인 것도 뺌"""
    old, busy = time.time() - 1800, SAVING | MERGING
    hot = {r["url"] for r in q("SELECT DISTINCT url FROM jobs WHERE live=1 AND (status IN ('queued','downloading') OR COALESCE(finished, 0) > ?)", (old,))}
    for j in q(f"SELECT id, video_id, title, filepath, meta, url, live FROM jobs WHERE status='done' AND filepath IS NOT NULL AND {NOT_TWIN} AND COALESCE(finished, 0) < ? ORDER BY COALESCE(finished, 0) DESC, id DESC",  # 예비 녹화본은 같은 방송이라 뺌
               (old,)):
        if (j["id"] not in busy and not (j["live"] and j["url"] in hot) and j["video_id"] not in SPEECH_BAD
                and not os.path.exists(extra(j["video_id"], "speech.jsonl")) and os.path.isfile(j["filepath"])):
            return j
    return None


SPEECH_FAILS = []  # 잇달아 실패한 영상들 (셋이 이어지면 영상 탓이 아니라고 봄)


def speech_step(wait=time.sleep):
    """말한 내용 받아쓰기: 설정을 켰으면 영상을 하나씩, 따로 띄운 프로그램으로 (CPU 를 오래 씀 → 녹화가 밀리면 멈췄다가 나중에 이어서 — 10분 토막마다 저장해 둠).
    결과는 extra/영상ID.speech.jsonl → 찾기(말) · 보는 화면의 자막. 실패해도 녹화 · 받기와는 따로"""
    s = settings()
    if s["speech"] == "off" or yielding():
        if s["speech"] == "off":  # 껐다 켜면 실패했던 영상도 다시 해 봄
            SPEECH_BAD.clear()
            SPEECH_FAILS.clear()
        SPEECH.pop("now", None)
        return wait(30)
    try:
        lib = speech_ready()
    except Exception as e:
        if SPEECH.get("err") != str(e)[:200]:
            log(str(e)[:200])
        SPEECH["err"] = str(e)[:200]
        return wait(3600)
    os.makedirs(EXTRA, exist_ok=True)
    SPEECH["done"] = sum(f.endswith(".speech.jsonl") for f in os.listdir(EXTRA))
    j = speech_next()
    if not j:
        SPEECH.pop("now", None)
        return wait(300)
    out, dur, sig = extra(j["video_id"], "speech.jsonl"), json.loads(j["meta"] or "{}").get("duration") or 0, file_stamp(j["filepath"])
    SPEECH.update(now=j["title"], pct=0)
    stopped = False
    with tempfile.TemporaryFile() as errf:
        # 우선순위 낮추기 · '치튜브가 꺼지면 같이 꺼지기'는 speech.py 가 스스로 함 (스레드가 많은 프로그램에서 preexec_fn 을 쓰면 드물게 멈춤)
        p = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "speech.py"), j["filepath"], out, s["speech"], lib,
                              os.path.join(SPEECH_DIR, "models")], stdout=subprocess.DEVNULL, stderr=errf)
        try:
            while p.poll() is None:
                wait(5)
                # 끔 · 녹화가 밀림 · 영상이 지워짐 · 저장/합치는 중 · 파일이 바뀜 → 멈춤 (하던 토막은 다음에 다시)
                if (settings()["speech"] == "off" or yielding() or job_col(j["id"], "status") != "done" or j["id"] in SAVING | MERGING
                        or file_stamp(j["filepath"]) != sig):
                    stopped = True
                    break
                try:  # 진행: 끝낸 토막 수
                    with open(out + ".part", "rb") as f:
                        f.seek(max(os.path.getsize(out + ".part") - 400, 0))
                        k = re.findall(rb'"c": (\d+)', f.read())
                    SPEECH["pct"] = round(min((int(k[-1]) + 1) * 600 / dur, 1) * 100) if k and dur else 0
                except OSError:
                    pass
        finally:  # 무슨 일이 있어도(DB 잠김으로 이 고리가 죽어도) 받아쓰기 프로그램을 남기지 않음 — 남으면 다음 바퀴가 띄운 것과 같은 파일을 둘이 써서 결과가 망가짐
            if p.poll() is None:
                p.kill()
            p.wait()
            SPEECH.pop("now", None)
        errf.seek(0)
        err = errf.read().decode("utf-8", "replace").strip().splitlines()
    status = job_col(j["id"], "status")
    if status is None or p.returncode == 3 or file_stamp(j["filepath"]) != sig:
        # 목록에서 지운 영상 · 받아쓰는 사이 파일이 바뀜(조각을 합침 · 다시 받음) → 쓰던 것을 지우고 나중에 처음부터. 받아쓰기 파일만 지움 (채팅 · 책갈피는 건드리지 않음)
        for f in (out, out + ".part", out + ".tmp"):
            if os.path.exists(f):
                rm(f)
        return wait(30)
    if stopped or status != "done":
        return wait(30)
    if p.returncode == 0 and os.path.exists(out):
        SPEECH.pop("err", None)
        SPEECH_FAILS.clear()
        log(f"받아쓰기 끝: {j['title']}")
        return
    SPEECH_BAD.add(j["video_id"])
    SPEECH_FAILS.append(j["video_id"])
    SPEECH["err"] = f"{j['title']} — {(err or ['?'])[-1][:150]}"
    log(f"받아쓰기 실패 (이 영상은 건너뜀): {SPEECH['err']}")
    if len(SPEECH_FAILS) >= 3:  # 셋이 잇달아 실패 = 영상 탓이 아님 (모델을 못 받음 · 공간이 없음 · 메모리가 모자람) → 그 셋은 다시 해 볼 수 있게 풀고 한 시간 쉼.
        # 안 쉬면 영상 6천 개를 차례로 다 실패시키고(그때마다 프로그램을 띄움) 기록을 실패 줄로 채웠을 것
        SPEECH_BAD.difference_update(SPEECH_FAILS)
        SPEECH_FAILS.clear()
        log("받아쓰기가 잇달아 실패해 한 시간 쉼")
        return wait(3600)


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
                if not isinstance(c, dict):  # 줄이 묶음 꼴이 아님 (깨진 파일) → 그 줄만 건너뜀
                    continue
                out.append([c["o"] if "o" in c else c.get("t", 0) - (row["started"] or 0), c.get("a"), c.get("m"), c.get("d")])
    for k in CHAT_FILES[1:]:
        if os.path.isfile(extra(row["video_id"], k)):
            out += yt_chat(extra(row["video_id"], k), row["started"])
    return sorted(([round(x[0], 1), *x[1:]] for x in out if x[0] >= 0), key=lambda x: x[0])  # 녹화 시작 전 채팅은 뺌


def merge_chat(rows, durs, full=None):
    """녹화 조각을 합칠 때 채팅도 한 파일로 (뒤 조각은 앞 조각 길이만큼 미룸). durs = 합친 파일에 들어간 길이 · full = 조각 원래 길이(끝을 잘라 붙였을 때).
    끝을 잘라 낸 조각의 채팅은 잘라 낸 구간 것도 살림: 그 장면은 뒤 조각에 그대로 있고, 그때의 채팅은 앞 조각만 받았음"""
    out, off = [], 0
    for r, d, f in zip(rows, durs, full or durs):
        out += [[x[0] + off, *x[1:]] for x in load_chat(r) if x[0] <= f + 1]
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


def same_pic(a, b):
    """두 그림이 같은 그림인지 (크기 · 압축만 다름) → True/False, 못 읽으면 None. 4:3 썸네일은 위아래 검은 띠를 빼고 견줌"""
    f = "crop=iw:'min(ih,iw*9/16)',scale=320:180,format=gray"
    r = subprocess.run(["ffmpeg", "-i", a, "-i", b, "-lavfi", f"[0]{f}[a];[1]{f}[b];[a][b]ssim", "-f", "null", "-"], capture_output=True, text=True, timeout=30)
    m = re.search(r"SSIM.*All:([\d.]+)", r.stderr)
    return float(m.group(1)) > 0.8 if m else None


def check_thumb(j, meta):
    """유튜브 썸네일이 바뀌었으면 예전 것은 extra/ 에 남기고 영상 옆 썸네일을 새것으로 → 바뀌었으면 True.
    처음엔 지금 썸네일의 지문만 기록 (받은 썸네일 파일은 jpg 로 바꿔 저장해 지문을 바로 견줄 수 없음)"""
    was, data = meta.get("thumb_src"), None
    for src in ("maxresdefault", "sddefault", "hqdefault"):  # 늘 큰 것부터 — 올라온 직후엔 큰 그림이 없다가 나중에 생기기도 함 (예전엔 작은 것으로 정해지면 다시 안 봤음)
        try:
            data = urllib.request.urlopen(f"https://i.ytimg.com/vi/{j['video_id']}/{src}.jpg", timeout=15).read()
            break
        except urllib.error.HTTPError as e:
            if e.code != 404 or src == "hqdefault":
                raise
    h, old = hashlib.md5(data).hexdigest(), meta.get("thumb_md5")
    meta.update(thumb_md5=h, thumb_src=src)
    base = os.path.splitext(j["filepath"])[0]
    cur, new = next((base + e for e in THUMB_EXT if os.path.exists(base + e)), None), base + ".jpg.tmp"

    def put():
        os.replace(new, base + ".jpg")
        if cur and cur != base + ".jpg":
            rm(cur)
    known, meta["thumb_hq"] = src == was and old, 1
    if src != "maxresdefault" and not known or not cur and (not known or old == h):
        return False  # 작은 그림뿐인데 처음이거나 크기가 달라짐 → 견줄 수 없음 (가진 것을 그대로 둠)
    if cur:
        with open(cur, "rb") as f:
            if f.read() == data:
                return False
    with open(new, "wb") as f:
        f.write(data)
    if not known or old == h:  # 지문으로는 바뀐 적 없음 → 같은 그림이면 더 선명한 원본으로만 바꾸고 '바뀜'으로 적지 않음. 받은 뒤 그림이 바뀌었으면 아래로
        same = same_pic(cur, new) if src == "maxresdefault" else None
        if same is not False:
            put() if same else rm(new)
            return False
    keep = extra(j["video_id"], f"thumb-{datetime.now():%Y%m%d-%H%M}{os.path.splitext(cur)[1] if cur else '.jpg'}")
    if cur:
        os.makedirs(EXTRA, exist_ok=True)
        shutil.copyfile(cur, keep)
    put()
    q("INSERT INTO history(video_id, t, kind, old) VALUES(?,?,?,?)", (j["video_id"], time.time(), "thumb", os.path.basename(keep) if cur else None))
    return True


def claim(live, yt, cz):
    """대기 중인 작업 하나 가져오기. yt/cz = 유튜브/치지직 각각 동시에 돌릴 수 있는 최대 개수 (0 이면 그 플랫폼은 안 가져옴)
    개수 확인과 가져오기가 한 문장이라 여러 스레드가 동시에 불러도 한도를 넘지 않음"""
    cz_sql = "url LIKE '%chzzk.naver.com%'"
    over = ",".join(map(str, list(REC_OVER))) or "0"  # 녹화가 끝나 저장만 하는 작업은 자리를 차지하지 않음 (이어 녹화가 저장을 기다리지 않게)
    running = "(SELECT COUNT(*) FROM jobs WHERE status='downloading' AND COALESCE(live,0)=? AND {} AND " + NOT_TWIN + " AND id NOT IN (" + over + "))"  # 예비 녹화는 세지 않음 (예비 때문에 다른 방송의 녹화가 밀리지 않게)
    r = q(f"""UPDATE jobs SET status='downloading', error=NULL, err_seen=0, started={time.time()}, cut=NULL WHERE id=(
             SELECT id FROM jobs WHERE status='queued' AND COALESCE(live,0)=? AND COALESCE(retry_at,0) <= {time.time()}
               AND (({cz_sql} AND ({running.format(cz_sql)} < ? OR (NOT {NOT_TWIN} AND {int(cz > 0)}))) OR (NOT {cz_sql} AND {running.format('NOT ' + cz_sql)} < ?))
             ORDER BY COALESCE(pri,0) DESC, id LIMIT 1) RETURNING *""", (live, live, cz, live, yt))  # "맨 앞으로" 한 것 먼저
    return r[0] if r else None


def forever(name, step):
    """작업 스레드는 예상 못 한 오류(DB 잠김 등)가 나도 죽지 않고 기록 후 계속."""
    while True:
        try:
            step()
        except Exception as e:
            log(f"{name} 오류 (30초 후 계속): {str(e)[:150]}")
            note(traceback.format_exc())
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
            if job_col(job["id"], "status") == "done":  # 녹화한 것 없이 목록에서 빠진 조각 등은 합칠 게 없음
                merge_when_saved(job)
    except Exception as e:  # 예상 못 한 오류로 이 영상이 '다운로드 중'으로 멈춰 있지 않게
        q("UPDATE jobs SET status='error', error=?, finished=? WHERE id=? AND status='downloading'",
          (f"내부 오류: {e}"[:500], time.time(), job["id"]))
        log(f"내부 오류: {job['title']} — {str(e)[:150]}")
        note(traceback.format_exc())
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
        if not live and (s["hold"] == "1" or yielding() or scan_pending()):  # '받기 멈춤' · 녹화가 밀리는 중 · 저장 폴더를 읽는 중: 새 영상을 시작하지 않음 (녹화는 놓치면 다시 못 받으니 계속)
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
            if job["id"] not in REC_OVER:  # 녹화는 끝나고 저장 중인 작업은 그 작업 스레드가 마무리함 ('오류'로 바꾸면 그동안 파일 삭제가 안 막힘)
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


def drop_recordings(opened, sub_id=None, vod=None):
    """다시보기로 빈 곳을 메운 방송의 끊긴 녹화본(조각 전부) 지우기 — 설정 gap_keep_rec=0 일 때.
    같은 구독(채널)의 녹화만: 방송 시작 시각이 초까지 같은 다른 채널 녹화를 지우지 않게.
    vod = 받은 다시보기 파일의 길이(초). 녹화본을 합친 것보다 짧거나, 어느 쪽이든 길이를 모르면 지우지 않음 (잘라 올렸거나 덜 받힌 다시보기일 수 있음)"""
    rows = q(f"SELECT id, video_id, sub_id, filepath, title, meta FROM jobs WHERE live=1 AND status='done' AND live_open=? AND (? IS NULL OR sub_id=?) AND {NOT_TWIN}", (opened, sub_id, sub_id))  # 예비 녹화는 지우지 않음
    lens = [(m.get("rec") or {}).get("len") or m.get("duration") or 0 for m in (json.loads(r["meta"] or "{}") for r in rows)]
    if rows and vod is not None and (not vod or not all(lens) or vod + 10 < sum(lens)):  # 길이를 모르는 것이 있어도 지우지 않음
        log(f"다시보기({vod / 60:.0f}분)가 녹화본({sum(lens) / 60:.0f}분)보다 짧거나 길이를 알 수 없어 끊긴 녹화본을 지우지 않음: {rows[0]['title']}")
        return
    for r in rows:
        for f in glob.glob(glob.escape(os.path.splitext(r["filepath"])[0]) + ".*") if r["filepath"] else []:
            rm(f)
        if r["filepath"] and os.path.exists(r["filepath"]):  # 못 지운 파일 → 저장 폴더 읽기가 목록에 다시 넣지 않게
            left_behind(r["video_id"], r["sub_id"], r["filepath"])
        q("DELETE FROM jobs WHERE id=?", (r["id"],))
        log(f"다시보기로 메웠으니 끊긴 녹화본 삭제: {r['title']}")


def after_sub(sub, url, entries, kind, first=False):
    """'구독한 뒤 올라온 것만' 받는 구독(whole=0): 목록에서 받을 것만 고름. 지금 방송 중 · 예정된 방송은 늘 남김.
    구독 첫 확인(first=True 로 부름)에 이미 올라와 있던 영상은 seen 에 '구독 전 영상'(old:)으로 적어만 두고 받지 않음. 그 뒤로는 아는 영상 가운데 가장 오래된 것보다 새것만
    (영상이 지워져 목록이 당겨지면 그 아래의 옛 영상이 올라오므로, '적어 둔 것이 아님'만으로는 새 영상인지 알 수 없음)"""
    if CHZZK_CH_RE.match(url) and "/live" in url:
        return entries
    now = {e["id"] for e in entries if e.get("live_status") in ("is_live", "is_upcoming")}
    ids, sid, key = [e["id"] for e in entries], sub["id"], f"base:{sub['id']}:{url}"
    known = set()
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        m = ",".join("?" * len(part))
        known |= {r["v"] for r in q(f"SELECT video_id v FROM jobs WHERE video_id IN ({m}) UNION SELECT video_id FROM removed WHERE video_id IN ({m})", part * 2)}
        known |= {r["key"].split(":", 2)[2] for r in q(f"SELECT key FROM seen WHERE key IN ({m})", [f"old:{sid}:{v}" for v in part])}
    if not q("SELECT 1 FROM seen WHERE key=?", (key,)):
        # 처음 보는 탭: 새 구독이거나, 이 종류를 나중에 켰음. (2.3.0 까지 확인해 오던 구독은 받은 것이 있으므로 아래로 — 그 사이 올라온 영상을 놓치지 않게)
        # 아는 영상이 목록에 하나라도 있거나 이 종류를 받은 적이 있으면 확인해 오던 것 (노래 영상은 종류가 music 이라 같이 봄)
        if not sub["last_checked"] or not (known or q("SELECT 1 FROM jobs WHERE sub_id=? AND kind IN (?, ?) LIMIT 1", (sid, kind, "music" if kind == "videos" else kind))):
            if first:
                for v in [key] + [f"old:{sid}:{v}" for v in ids if v not in now]:
                    q("INSERT OR IGNORE INTO seen(key, t) VALUES(?,?)", (v, time.time()))
            return [e for e in entries if e["id"] in now]
    new = set(ids) - known if "list=" in url else set(find_missing(ids, known, len(ids)))  # 재생목록은 새 영상이 끝에 붙기도 함
    return [e for e in entries if e["id"] in new | now]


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
            n = None if "list=" in u else int(s["sub_fetch_limit"])
            if sub["whole"]:
                found += enqueue(u, sub["id"], n, skip_removed=bool(sub["last_checked"]), pri=0 if sub["last_checked"] else -1)[0]  # 첫 확인의 것은 옛 영상 → 밀린 영상으로 (전부 받기를 끄면 같이 빠지게)
            else:  # 구독 전 영상을 적을 때는 점검이 보는 깊이(AUDIT_DEPTH)만큼 — 얕게 적으면 점검이 그 아래를 '새 영상'으로 봄
                entries, _, kind = list_entries(u, n and max(n, AUDIT_DEPTH))
                found += add_entries(after_sub(sub, u, entries, kind, first=True), kind, sub["id"], skip_removed=bool(sub["last_checked"]))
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


class NotSong(RuntimeError):
    """발표곡으로 찾은 영상이 노래가 아님"""


# 노래 영상으로 보는 제목 (커버 · 뮤직비디오 · 음원)
SONG_RE = re.compile(r"cover|커버|m/?v\b|music\s?video|뮤직\s?비디오|official\s?(audio|video)|original\s?song|오리지널\s?(곡|송)|歌ってみた|불러\s?보았다|\bfeat\b|\bft\.|\bost\b|lyric\s?video", re.I)


def is_song(e):
    """목록 항목이 노래 영상으로 보이는지: 제목에 노래 낱말이 있고 길이가 1분 ~ 15분 (길이를 모르면 통과)"""
    d = e.get("duration")
    return bool(SONG_RE.search(e.get("title") or "")) and (not d or 60 <= d <= 900)


def music_names(sub):
    """발표곡을 찾을 때 쓸 가수 이름들. 구독에 적어 둔 것(쉼표로 여러 개)이 있으면 그것, 없으면 채널 이름과 그 안의 한글 부분 · 영문 부분
    ('아무개 Amugae Ch.' → '아무개 Amugae Ch.' · '아무개' · 'Amugae'). 너무 짧은 이름은 뺌 (다른 낱말에 섞여 잘못 맞음)"""
    given = [x.strip() for x in (sub.get("music_names") or "").split(",") if x.strip()]
    if given:
        return given[:5]
    name = re.sub(r"[\[(【「][^\])】」]*[\])】」]", " ", sub.get("name") or "")
    name = re.sub(r"\b(official|channel|ch|tv)\b\.?|공식|채널", " ", name, flags=re.I)
    name = re.sub(r"\s+", " ", name).strip(" .·-|/")
    out = [name, " ".join(re.findall(r"[가-힣]+", name)), " ".join(re.findall(r"[A-Za-z][A-Za-z'.-]*", name))]
    return [x for x in dict.fromkeys(out) if len(x) >= (4 if x.isascii() else 2)]


def names_in(title, names):
    flat = lambda x: re.sub(r"[\W_]+", "", (x or "").lower())
    return any(flat(n) and flat(n) in flat(title) for n in names)


def music_check(sub, s):
    """구독한 유튜버의 발표곡을 찾아 대기열에 (노래 폴더에. ②는 채널 폴더에도) → 새로 넣은 개수. 세 군데서 찾음:
    ① 채널의 '발표곡' 탭 전체 — 정식 발매 싱글 · 앨범 (앨범마다 한 번만 펼침, 한 번에 새 앨범 10개까지)
    ② 채널에 올라온 노래 영상 — 제목으로. 처음 한 번은 채널의 영상 탭 전체에서 옛 노래까지 ('어디까지 받을까요'와 상관없이), 그 뒤로는 최신 것만
    ③ 다른 채널에 올라온 참여곡 — 이름으로 검색. 제목에 이름과 노래 낱말이 함께 있고, 인증 채널이거나 내가 구독한 채널이 올린 것만
       (팬이 다시 올린 영상 · 이름만 같은 다른 사람을 줄이려고). 받기 직전에 유튜브 분류가 '음악'인지도 확인 (run_job)
    유튜브에 묻는 요청이라 구독마다 하루 한 번만, 요청 사이엔 쉼"""
    base = channel_base(sub["url"])
    if not base:
        return 0
    o = base_opts(s, base) | {"extract_flat": "in_playlist", "extractor_args": {"youtube": {"lang": ["ko"]}}}

    def listing(url, limit):
        with yt_dlp.YoutubeDL(o | {"playlistend": limit}) as y:
            return [e for e in y.extract_info(url, download=False).get("entries") or [] if e and e.get("id")]

    nap = lambda: time.sleep(random.uniform(3, 8))
    try:
        albums = listing(base + "/releases", None)  # 발표곡 탭 전체 (예전엔 최신 30개만 봐서 그보다 오래된 앨범은 받지 못했음). 새로 여는 앨범은 아래처럼 한 번에 10개
    except yt_dlp.utils.DownloadError as e:
        if "does not have a" not in str(e):  # 발표곡 탭이 없는 채널은 정상
            raise
        albums = []
    sure, tab, opened = [], [], []  # tab = 채널의 영상 탭에 올라온 노래 (채널 폴더에도 둠)
    for a in [a for a in albums if not q("SELECT 1 FROM seen WHERE key=?", ("album:" + a["id"],))][:10]:
        if "list=" not in (a.get("url") or ""):  # 앨범이 아니라 곡 하나
            sure.append(a)
            if a.get("live_status") != "is_upcoming":  # 공개 전인 곡은 아직 (공개되면 받게)
                opened.append(a["id"])  # 이것도 '본 것'으로 — 안 그러면 날마다 다시 세어져, 이런 곡이 열 개면 앨범을 하나도 못 열었음
            continue
        nap()
        sure += [t for t in listing(a["url"], 100) if (t.get("duration") or 60) <= 1800]
        opened.append(a["id"])
    key, old = f"songs2:{sub['id']}", []  # 2.4.0: 예전 버전에서 노래 폴더에만 둔 곡을 알아보려고 한 번 더 전체를 봄
    if not q("SELECT 1 FROM seen WHERE key=?", (key,)):
        nap()
        old = [e for e in listing(base + "/videos", None) if is_song(e)]
        opened.append(key)
    elif "videos" not in (sub["kinds"] or "").split(","):  # 영상 탭도 구독하면 새 노래는 평소 확인이 가려 넣음
        nap()
        tab = [e for e in listing(base + "/videos", int(s["sub_fetch_limit"])) if is_song(e)]
    names, mine, maybe = music_names(sub), {r["name"] for r in q("SELECT name FROM subs")}, []
    for name in names[:2]:
        for word in ("cover", "MV"):
            nap()
            maybe += [e for e in listing(f"ytsearch15:{name} {word}", 15)
                      if e.get("duration") and is_song(e) and names_in(e.get("title"), names) and (e.get("channel_is_verified") or e.get("channel") in mine)]
    n = add_entries(tab, "videos", sub["id"]) + add_entries(old, "videos", sub["id"], pri=-1) + add_entries(sure, "music", sub["id"], filt=False) + add_entries(maybe, "music", sub["id"], {"check_music": 1}, filt=False)
    for a in opened:  # 다 넣은 뒤에 '본 앨범'으로 (중간에 실패하면 다음에 다시)
        q("INSERT OR REPLACE INTO seen(key, t) VALUES(?,?)", (a if a == key else "album:" + a, time.time()))
    if n:
        log(f"발표곡 {n}개를 찾음: {sub['name']}")
    return n


SONG_LOCK = threading.Lock()


def put_copy(src, dst):
    """영상 파일과 딸린 파일(썸네일 · 자막)을 다른 이름으로 하나 더. 같은 디스크면 하드 링크라 공간을 더 쓰지 않고, 아니면 복사. src 는 그대로"""
    a, b = os.path.splitext(src)[0], os.path.splitext(dst)[0]
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    for f in glob.glob(glob.escape(a) + ".*"):
        if f.endswith((".keep", ".nfo", ".tmp", ".part")) or not os.path.isfile(f):
            continue
        to = b + f[len(a):]
        if os.path.exists(to) and (os.path.samefile(f, to) or os.path.getsize(f) == os.path.getsize(to)):
            continue
        rm(to + ".tmp")
        try:
            try:
                os.link(f, to + ".tmp")
            except OSError:  # 다른 디스크 · 하드 링크가 안 되는 폴더(윈도우 연결 · 일부 NAS)
                if free_space(os.path.dirname(to))[1] < os.path.getsize(f) * 1.02 + 50e6:
                    raise OSError("남은 공간이 모자람")
                shutil.copy2(f, to + ".tmp")
            os.replace(to + ".tmp", to)
        except OSError:
            rm(to + ".tmp")
            raise


def place_song(jid):
    """받은 노래를 채널 폴더와 노래 폴더 두 곳에 → 두었으면 True. 노래 폴더에만 있던 곡은 채널 폴더에 채움 (유튜브에 묻지 않음)"""
    with SONG_LOCK:
        j = (q("SELECT * FROM jobs WHERE id=? AND status='done' AND song IS NOT NULL", (jid,)) or [None])[0]
        if not j or not j["filepath"] or not os.path.isfile(j["filepath"]):
            return False
        path, m = j["filepath"], json.loads(j["meta"] or "{}")
        sn = ((q("SELECT name FROM subs WHERE id=?", (j["sub_id"],)) or [{}])[0].get("name") if j["sub_id"] else None)
        ud = m.get("upload_date") or ""
        if not re.fullmatch(r"\d{8}", ud):
            ud = time.strftime("%Y%m%d", time.localtime(j["finished"] or time.time()))
        s = job_settings(j | {"kind": "videos"})

        def name(root, tmpl, ch):  # run_job 과 같은 규칙으로 지은 이름
            with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "windowsfilenames": True, "paths": {"home": safe_dir(root)}, "outtmpl": {"default": tmpl}}) as y:
                return y.prepare_filename({"id": j["video_id"], "title": j["title"], "ext": os.path.splitext(path)[1][1:], "upload_date": ud,
                                           "fname_channel": plain_name(ch), "fname_title": plain_name(j["title"])})
        up = m.get("channel") or m.get("uploader")
        song = name(s["music_folder"], outtmpl("", False, True), sn or up)
        if j["kind"] == "music" or os.path.dirname(path) == os.path.dirname(song):  # 노래 폴더에만 있음 → 채널 폴더에
            season = os.path.dirname(name(s["folder"], outtmpl("EP", False), up or sn))
            to = name(s["folder"], outtmpl(episode_code(season, ud, j["video_id"]), s["video_folder"] == "1"), up or sn)
            put_copy(path, to)
            for what, step in (("포스터", lambda: ensure_poster(to, {}, j["sub_id"])), ("nfo", lambda: write_nfo(to, m, j["title"], j["video_id"]))):
                try:
                    step()
                except Exception as e:
                    log(f"{what} 저장 실패: {str(e)[:80]}")
            q("UPDATE jobs SET kind='videos', filepath=?, song=? WHERE id=? AND status='done' AND filepath=?", (to, path, jid, path))
            note(f"채널 폴더에도 둠: {j['title']} — {to.removeprefix(HOST)}")
        else:
            put_copy(path, song)
            q("UPDATE jobs SET song=? WHERE id=? AND status='done' AND filepath=?", (song, jid, path))
            if j["song"] and j["song"] != song:  # 다시 받는 사이 제목이 바뀜 → 옛 이름의 것은 치움
                remove_files(j["song"])
            note(f"노래 폴더에도 둠: {j['title']} — {song.removeprefix(HOST)}")
        return True


def place_songs():
    """아직 두 곳에 있지 않은 노래를 채움 → 채운 개수. 하나가 실패해도 나머지는 계속, 실패한 것은 다음 차례에 다시"""
    n, bad = 0, []
    for r in q("SELECT id, title FROM jobs WHERE status='done' AND song=''"):
        try:
            n += place_song(r["id"])
        except Exception as e:
            bad.append(f"{r['title']} — {str(e)[:100]}")
    if n:
        log(f"노래 {n}개를 채널 폴더와 노래 폴더 두 곳에 둠")
    if bad:
        log(f"노래 {len(bad)}개를 두 곳에 두지 못함 (다음에 다시): {bad[0]}")
    return n


def mend_songs(done, lost):
    """점검: 두 곳 가운데 한쪽이 없어진 노래를 남은 쪽으로 채움 → 되살린 작업 번호들 (다시 받지 않음)"""
    back = set()
    for j in done:
        if not j["song"]:
            continue
        try:
            if j["id"] in lost:
                if os.path.isfile(j["song"]):
                    put_copy(j["song"], j["filepath"])
                    back.add(j["id"])
            elif not os.path.isfile(j["song"]):
                q("UPDATE jobs SET song='' WHERE id=? AND song=?", (j["id"], j["song"]))  # place_songs 가 다시 둠
        except OSError as e:
            log(f"노래 되살리기 실패: {j['title']} — {str(e)[:100]}")
    if back:
        log(f"채널 폴더에서 없어진 노래 {len(back)}개를 노래 폴더의 것으로 되살림")
    return back


def same_video(a, da, b, db):
    """제목 · 길이로 같은 영상인지. 길이를 모르면 제목이 글자까지 같아야 함"""
    flat = lambda x: re.sub(r"[\W_]+", "", x.lower())
    if not a or not b or sorted(x.lower() for x in EDITION_RE.findall(a)) != sorted(x.lower() for x in EDITION_RE.findall(b)):
        return False
    if not da or not db:
        return bool(flat(a)) and flat(a) == flat(b)
    x, y = flat(norm_title(a)) or flat(a), flat(norm_title(b)) or flat(b)
    return abs(da - db) <= 3 and bool(x and y) and (x == y or min(len(x), len(y)) >= 6 and (x in y or y in x))


def adopt(entries, kind, sub_id):
    """영상 ID 를 모른 채 폴더에서 읽어 들인 파일(file-…)이 채널 목록의 어느 영상인지 알아냄 → 이어진 영상 ID 들 (그 영상은 다시 받지 않음).
    제목 · 길이가 맞는 것이 하나뿐일 때만"""
    out, rows = set(), q("SELECT id, video_id, title, json_extract(meta, '$.duration') d FROM jobs WHERE sub_id=? AND status='done' AND video_id LIKE 'file-%'", (sub_id,))
    for r in rows:
        hits = [e for e in entries if e["id"] not in out and same_video(r["title"], r["d"], e.get("title"), e.get("duration"))]
        if len(hits) != 1:
            continue
        e, old = hits[0], r["video_id"]
        if not q("""UPDATE OR IGNORE jobs SET video_id=?, url=?, title=?, list_title=?, thumb=?, kind=CASE WHEN kind='music' THEN kind ELSE ? END
                    WHERE id=? RETURNING id""", (e["id"], e.get("webpage_url") or e.get("url"), e["title"], e["title"], thumb_of(e), kind, r["id"])):
            continue
        if q("SELECT 1 FROM jobs WHERE id=? AND video_id=?", (r["id"], old)):
            continue  # 이미 목록에 있는 영상
        for tb in ("history", "watched", "marks", "list_items", "plays"):
            q(f"UPDATE OR IGNORE {tb} SET video_id=? WHERE video_id=?", (e["id"], old))
        for f in glob.glob(glob.escape(extra(old, "")) + "*"):
            os.replace(f, extra(e["id"], os.path.basename(f).split(".", 1)[1]))
        out.add(e["id"])
        log(f"폴더에 있던 파일이 채널의 영상과 같음 → 이어 둠 (다시 받지 않음): {e['title']}")
    return out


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
    if meta.get("short") and not job["live"]:
        return f"원본보다 짧음 ({meta['short'][0]:.0f}초 / 원본 {meta['short'][1]:.0f}초) — 덜 받혔을 수 있음. 재생해 보고 이상하면 다시 받기"
    if flag := q("SELECT err FROM sums WHERE path=? AND bad IS NOT NULL", (p,)):
        return (f"파일을 끝까지 읽지 못함 ({flag[0]['err'][:60]}) — 디스크 오류일 수 있음. 재생해 보고 이상하면 다시 받기" if flag[0]["err"] else
                "파일 내용이 바뀜 (크기 · 날짜는 그대로 — 디스크 오류일 수 있음). 재생해 보고 이상하면 다시 받기")
    if (job.get("finished") or time.time()) < time.time() - 30 * 86400:
        return None  # 받은 지 오래된 파일은 있는지 · 크기가 그대로인지만 봄. 하나씩 열어 보면 6천 개에 20분 넘게 걸렸음 (열어 보는 검사는 최근 30일 것만)
    if (got := probe_duration(p)) <= 0:
        return "재생 불가 (손상)"
    want = meta.get("duration")
    if want and not job["live"] and abs(got - want) > max(3, want * 0.03):
        return f"길이 불일치 ({got:.0f}초 / 원본 {want}초) - 일부만 받아졌을 수 있음"
    return None


SUM_RATE = 30e6  # 지문을 뜰 때 읽는 속도 (초당 30MB) — 녹화 · 재생이 쓸 디스크를 다 차지하지 않게


def file_sum(path, rate=None):
    """파일 내용의 지문 (blake2b). rate = 읽는 속도 제한(초당 바이트 · 0 이면 없음). 끝까지 못 읽으면 OSError"""
    rate = SUM_RATE if rate is None else rate
    h, t0, n = hashlib.blake2b(digest_size=16), time.time(), 0
    with open(path, "rb") as f:
        size = os.fstat(f.fileno()).st_size
        while chunk := f.read(1 << 20):
            h.update(chunk)
            n += len(chunk)
            if rate and (wait := n / rate - (time.time() - t0)) > 0:
                time.sleep(min(wait, 1))
    if n != size:  # 공유 폴더가 오류 대신 '여기가 끝'이라고 답함 → 잘린 내용의 지문을 뜨면 멀쩡한 파일을 망가졌다고 하게 됨
        raise OSError(f"읽다가 끊김 ({n} / {size} 바이트)")
    return h.hexdigest()


def sum_step(budget=600, rate=None, now=None):
    """파일 지문: 받은 영상 파일의 내용 지문을 떠 두고, 한 바퀴 돌아 다시 떴을 때 크기 · 고친 날짜는 그대로인데 지문만 다르면
    디스크에서 조용히 망가진 것 → 기록에 남기고 다운로드 점검의 '파일 문제'에 알림. 끝까지 읽히지 않는 파일도 같이 알림. 파일은 그대로 둠 (다시 받을지는 사용자가).
    한 시간에 budget 초만: 확인한 지 가장 오래된 파일부터, 시작한 파일은 끝까지. 녹화가 밀리는 중이면 쉼 → 확인한 파일 수.
    크기나 날짜가 바뀐 파일 · 그 뒤에 다시 받은 파일(다시 받음 · 합침 · 바꿔 넣음)은 지문을 새로 뜸 — 문제로 표시됐던 파일도 그때 풀림"""
    q("DELETE FROM sums WHERE path NOT IN (SELECT filepath FROM jobs WHERE filepath IS NOT NULL)")  # 목록에서 빠진 파일만 (다시 받는 중인 파일의 표시는 남김 — 실패해 옛 파일로 돌아오면 그대로 알려야 함)
    end, n = time.time() + budget, 0
    for r in q("""SELECT j.title, j.filepath AS path, MAX(COALESCE(j.finished, 0)) AS finished, s.size, s.mtime, s.sum, s.bad, s.t FROM jobs j LEFT JOIN sums s ON s.path=j.filepath
                  WHERE j.status='done' AND j.filepath IS NOT NULL GROUP BY j.filepath ORDER BY COALESCE(s.t, 0), j.id"""):
        if time.time() >= end or yielding():
            break
        try:
            st = os.stat(r["path"])
            if (now or time.time()) - st.st_mtime < 3600:  # 방금 만든 파일 (아직 쓰는 중일 수 있음) → 다음에
                continue
            got = file_sum(r["path"], rate)
            if os.stat(r["path"]).st_mtime != st.st_mtime:  # 읽는 사이 바뀜
                continue
            # 건드린 적 없는 파일: 크기 · 날짜가 그대로(날짜는 2초까지 같은 것으로 — NAS · 공유 폴더는 시각을 덜 잘게 적음)이고, 지난번 확인 뒤에 다시 받은 적도 없음
            same = bool(r["sum"]) and r["size"] == st.st_size and abs(r["mtime"] - st.st_mtime) < 2 and r["finished"] <= (r["t"] or 0)
            if same and got != r["sum"]:
                got = file_sum(r["path"], rate)  # 한 번 더 읽어 봄: 읽을 때만 잠깐 어긋난 것이면 문제로 적지 않음
        except OSError as e:  # 없는 파일은 점검이 따로 알림. 있는데 못 읽는 파일은 문제로 적고 맨 뒤로 보냄
            # (안 보내면 이 파일이 늘 맨 앞이라, 20GB 를 읽다 실패하는 파일 하나가 매시간 정해진 시간을 다 쓰고 다른 파일은 영영 확인되지 않음)
            if os.path.exists(r["path"]):
                if not r["bad"]:
                    log(f"파일 지문: 끝까지 읽지 못함 (디스크 오류일 수 있음) — {r['title']} ({str(e)[:80]})")
                q("INSERT INTO sums(path, t, bad, err) VALUES(?,?,?,?) ON CONFLICT(path) DO UPDATE SET t=excluded.t, bad=COALESCE(sums.bad, excluded.bad), err=excluded.err",
                  (r["path"], time.time(), time.time(), str(e)[:150] or "읽기 오류"))
            continue
        n += 1
        if same:
            if got != r["sum"] and not r["bad"]:
                log(f"파일 내용이 바뀜 (크기 · 날짜는 그대로 — 디스크 오류일 수 있음): {r['title']}")
            q("UPDATE sums SET t=?, bad=?, err=NULL WHERE path=?", (time.time(), None if got == r["sum"] else r["bad"] or time.time(), r["path"]))
        else:
            q("INSERT OR REPLACE INTO sums(path, size, mtime, sum, t, bad, err) VALUES(?,?,?,?,?,NULL,NULL)", (r["path"], st.st_size, st.st_mtime, got, time.time()))
    return n


def sum_bg():
    """파일 지문은 따로 도는 스레드에서: 아주 큰 파일 하나를 읽는 동안(200GB 면 두 시간) 백업 · 폴더 읽기 · 녹화 정리가 밀리지 않게"""
    def run():
        try:
            sum_step()
        except Exception as e:
            log(f"파일 지문 실패: {str(e)[:150]}")
        finally:
            STATE["sum_on"] = False
    if not STATE.get("sum_on"):
        STATE["sum_on"] = True
        threading.Thread(target=run, daemon=True, name="파일 지문").start()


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


def source_short(entries):
    """받은 영상이 원본보다 짧은지: 점검이 이미 읽어 온 채널 목록의 길이와 견줌 (요청을 더 하지 않음) → 새로 찾은 수.
    폴더에서 읽어 들인 영상처럼 받을 때의 원본 기준이 없는 것도 이걸로 알 수 있음. 짧으면 meta.short = [받은 길이, 원본 길이] 로 적어 '파일 문제'에 알리고
    (다시 받을지는 사용자가), 같아졌거나 다시 받았으면 지움. 직접 녹화한 방송은 빼고, 10초 · 3% 안쪽 차이는 넘김 (목록의 길이는 초 단위로 어림한 값)"""
    want = {e["id"]: e["duration"] for e in entries if isinstance(e.get("duration"), (int, float)) and e["duration"] > 0}
    found, ids = 0, list(want)
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        for r in q(f"SELECT id, video_id, title, meta FROM jobs WHERE status='done' AND COALESCE(live,0)=0 AND video_id IN ({','.join('?' * len(part))})", part):
            meta = json.loads(r["meta"] or "{}")
            got, src = meta.get("duration"), want[r["video_id"]]
            short = isinstance(got, (int, float)) and got > 0 and got < src - max(10, src * 0.03)
            if short == ("short" in meta) and (not short or meta["short"] == [got, src]):
                continue
            if short:
                found += "short" not in meta
                if "short" not in meta:
                    log(f"받은 영상이 원본보다 짧음 ({got:.0f}초 / 원본 {src:.0f}초): {r['title']}")
                q("UPDATE jobs SET meta=json_set(meta, '$.short', json(?)) WHERE id=?", (json.dumps([got, src]), r["id"]))
            else:  # 이 칸만 고침 — 통째로 다시 적으면 그 사이 바뀐 다른 정보를 옛것으로 덮음
                q("UPDATE jobs SET meta=json_remove(meta, '$.short') WHERE id=?", (r["id"],))
    return found


def mark_source_gone(sub_id, kind, listed, sure=True):
    """점검 때 이미 받아 온 채널 목록(최신 N개)으로 '원본이 사라진' 받은 영상 표시 → [{id, title}] (새로 요청하지 않음).
    목록에 있는 받은 영상 중 가장 오래된 업로드 날짜보다 새로운데 목록에 없으면 삭제 · 비공개 등으로 사라진 것.
    다시 목록에 나오면 표시를 지움. 표시만 할 뿐 파일은 그대로 (치지직 생방송 녹화는 목록에 없으므로 제외).
    sure: 폴더에서 읽어 들였고 아직 어느 목록에서도 본 적 없는 영상은 종류가 짐작이라(지난 방송이 '영상'으로 들어옴), 제 탭이 아닌 곳에서 찾고 있을 수 있음.
    True = 이 구독의 탭 셋을 전부 끝까지 읽음 → 그런 영상도 판단함 / False = 이번엔 최신 것만 읽음 → 새로 표시하지 않음 (다음 전체 견주기 때)
    / None = 탭 일부만 받는 구독이라 끝내 알 수 없음 → 표시하지 않고, 예전 버전이 붙여 둔 표시는 지움"""
    rows = [r | {"m": json.loads(r["meta"] or "{}")} for r in q(
        "SELECT id, title, video_id, meta, list_title FROM jobs WHERE sub_id=? AND kind=? AND status='done' AND video_id NOT LIKE 'chzzk-live-%' AND video_id NOT LIKE 'file-%'", (sub_id, kind))]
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
            if not sure and m.get("imported") and r["list_title"] is None:  # 종류가 짐작인 영상
                if sure is None and m.pop("source_gone", None):
                    q("UPDATE jobs SET meta=? WHERE id=?", (json.dumps(m, ensure_ascii=False), r["id"]))
                if not m.get("source_gone"):
                    continue
            if not m.get("source_gone"):
                m["source_gone"] = time.time()
                q("UPDATE jobs SET meta=? WHERE id=?", (json.dumps(m, ensure_ascii=False), r["id"]))
                log(f"원본이 채널에서 사라짐 (받은 파일은 그대로): {r['title']}")
            gone.append({"id": r["id"], "title": r["title"]})
    return gone


def fix_kind(ids, kind):
    """유튜브 채널 탭(동영상 · 숏츠 · 라이브) 목록에 나온 영상의 종류를 그 탭에 맞춤 → 바꾼 개수. 노래(발표곡) · 내가 녹화한 생방송은 그대로.
    폴더에서 읽어 들인 영상은 종류를 파일 모양으로 짐작한 것이라 탭과 어긋날 수 있음 (지난 방송 → '영상', 세로로 한 짧은 방송 → '숏츠').
    어긋난 채로 두면 제 탭 목록에 없다고 '원본 사라짐'으로 잘못 표시되고, 스트리머 페이지 · 달력에서도 엉뚱한 칸에 들어감"""
    n = 0
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        n += len(q(f"""UPDATE jobs SET kind=? WHERE COALESCE(live, 0)=0 AND COALESCE(kind, 'videos') NOT IN (?, 'music')
                       AND video_id IN ({','.join('?' * len(part))}) RETURNING id""", [kind, kind, *part]))
    return n


def audit_start(s):
    """점검을 따로 도는 스레드에서 시작 → 시작했으면 True (이미 도는 중이면 False).
    예전엔 구독 확인 스레드에서 차례로 돌아, 점검하는 동안(영상 6천 개에 26분) 유튜브 생방송 시작을 알아채지 못했음"""
    if STATE.get("auditing"):
        return False
    STATE["auditing"] = True
    threading.Thread(target=run_audit, args=(s,), daemon=True, name="다운로드 점검").start()
    return True


def run_audit(s):
    """유튜브 ↔ 다운로드 기록 비교, 파일 상태 확인, 실패 재시도. 채널 목록을 견주는 동안(audit_subs)은 구독 확인이 유튜브를 쉼 (둘이 같이 물으면 요청이 두 배).
    그날 첫 점검 · '지금 점검'은 채널 전체를 하나씩 견줘 없는 영상을 모두 받음 (실수로 지운 영상 되살리기). 그날의 나머지 점검은 탭마다 최신 AUDIT_DEPTH 개만
    — 전체를 매번 보면 유튜브 요청이 두 배가 되고, 그동안 유튜브 구독 확인이 쉼"""
    STATE["auditing"] = STATE["audit_subs"] = True
    started, res, full, listed_ok = time.time(), {"subs": [], "missing_added": 0, "gone": []}, False, False
    try:  # 아래 준비도 try 안에서 — 밖에서 실패하면 '점검 중' 표시가 남아 재시작 전까지 점검도 유튜브 구독 확인도 하지 않았음
        day0 = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        full = STATE.pop("audit_full", False) or not any(json.loads(a["result"]).get("full") for a in q("SELECT result FROM audits WHERE started>=?", (day0,)))
        log("다운로드 점검 시작" + (" (채널 전체를 견줌)" if full else ""))
        removed = {r["video_id"] for r in q("SELECT video_id FROM removed")}
        known = {r["video_id"] for r in q("SELECT video_id FROM jobs")} | removed  # 지운 영상은 '놓친 영상' 아님 (몇 개 건너뛰었는지는 표시)
        for sub in q("SELECT * FROM subs WHERE enabled=1 ORDER BY name"):
            plat = platform_of(sub["url"])
            if paused() and plat == "youtube":  # 유튜브 차단 중엔 유튜브만 건너뜀 (예전엔 여기서 멈춰 치지직 비교도 안 했음)
                res["aborted"] = "유튜브 차단 신호로 유튜브 비교는 건너뜀 (치지직은 계속)"
                continue
            r = {"name": sub["name"], "platform": plat, "listed": 0, "missing": 0, "removed": 0, "error": None}
            whole = full and bool(sub["whole"])  # 2.1.2~2.3.0 은 모든 구독을 통째로 견줘, 전부 받기를 고르지 않은 채널의 옛 영상까지 받았음
            tabs = []  # (종류, 그 탭에 나온 영상들) — '사라짐' 표시는 탭을 다 읽고 종류를 바로잡은 뒤에
            for u in sub_urls(sub):
                try:
                    # 치지직 생방송 주소는 늘 limit 을 줌 (없으면 '직접 넣은 주소'로 보고, 방송 중이 아닐 때 오류를 냄)
                    entries, _, kind = list_entries(u, None if full and not (CHZZK_CH_RE.match(u) and "/live" in u) else AUDIT_DEPTH)
                except Exception as e:
                    if "does not have a" not in str(e):  # 숏츠/라이브 탭 없는 채널은 정상
                        r["error"] = str(e)[:200]
                        if BOT_RE.search(r["error"]) and plat == "youtube":
                            cooldown(r["error"])
                            break
                    continue
                if not q("SELECT 1 FROM subs WHERE id=? AND enabled=1", (sub["id"],)):
                    break  # 점검하는 사이(전체 견주기는 20분쯤) 이 구독을 지우거나 껐음 → 그 채널을 대기에 넣지 않음 (예전엔 지운 구독의 영상이 계속 들어왔음)
                ids = [e["id"] for e in entries]
                known |= adopt(entries, kind, sub["id"])
                res["short"] = res.get("short", 0) + source_short(entries)
                miss = (set(ids) - known if whole else set(find_missing(ids, known, int(s["sub_fetch_limit"]))) if sub["whole"]
                        else {e["id"] for e in after_sub(sub, u, entries if "list=" in u else entries[:AUDIT_DEPTH], kind)} - known)
                r["listed"] += len(entries)
                r["removed"] += sum(e["id"] in removed for e in entries)
                # 밀린 영상(탭의 최신 AUDIT_DEPTH 개 밖)은 뒤 순서로 — 예전엔 전체 점검이 옛 영상 수백 개를 넣으면, 그 뒤에 올라온 새 영상이 그 줄 맨 끝에 섰음
                # (하루 한도가 100개면 며칠 뒤에야 받음). 재생목록은 보통 오래된 순이라 가르지 않음
                late = set(ids[AUDIT_DEPTH:]) if whole and "list=" not in u else set()
                r["missing"] += (add_entries([e for e in entries if e["id"] in miss - late], kind, sub["id"])
                                 + add_entries([e for e in entries if e["id"] in miss & late], kind, sub["id"], pri=-1))
                if "list=" not in u:  # 재생목록은 보통 오래된 순이고 앞 N개만 본 것 → 그 뒤 영상을 '사라짐'으로 잘못 표시했음
                    if plat == "youtube":
                        res["kinds_fixed"] = res.get("kinds_fixed", 0) + fix_kind(ids, kind)
                    tabs.append((kind, set(ids)))
                time.sleep(random.uniform(3, 8))  # 탭 사이 대기
            if not r["error"]:  # 읽다 만 채널은 건너뜀 — 못 읽은 탭에 있는 영상을 '사라짐'으로 잘못 볼 수 있음
                three = {"videos", "shorts", "streams"} <= set((sub["kinds"] or "videos").split(","))
                for kind, listed in tabs:
                    res["gone"] += mark_source_gone(sub["id"], kind, listed, True if plat != "youtube" else full if three else None)
            res["subs"].append(r)
            res["missing_added"] += r["missing"]
            note(f"점검: {r['name']} — 채널 목록 {r['listed']}개 · 놓친 영상 {r['missing']}개 · 지웠던 영상 {r['removed']}개" + (f" · 오류 {r['error']}" if r["error"] else ""))
            time.sleep(random.uniform(5, 15))  # 채널 사이 대기

        STATE["audit_subs"] = False
        listed_ok = "aborted" not in res and (not res["subs"] or sum(not x["error"] for x in res["subs"]) * 2 >= len(res["subs"]))  # 유튜브가 막는 중이 아니었고, 채널의 절반 넘게 읽음
        # 파일을 폴더 안에서 옮겨 둔 것은 '없어진 파일'이 아님 → 먼저 저장 폴더를 읽어 경로를 고침 (예전엔 한 시간마다 도는 폴더 읽기보다 점검이 먼저 돌면 다시 받았음).
        # 폴더를 다 읽지 못했으면(다른 곳에서 읽는 중 · 남은 것이 있음) 이번 점검은 다시 받기를 건너뜀
        try:
            sc = scan_library()
        except Exception as e:  # 폴더 읽기가 실패해도 점검의 나머지(파일 확인 · 실패 재시도)는 그대로 함. 없어진 파일 다시 받기만 다음으로
            sc = None
            log(f"점검 중 저장 폴더 읽기 실패: {str(e)[:120]}")
        scanned = bool(sc) and not sc.get("more")
        if sc and sc.get("more"):
            scan_more()  # 남은 것은 바로 이어서 읽음 (안 그러면 다음 뒷정리(한 시간 안)까지 '폴더 읽는 중'으로 남아 새 받기가 기다림)
        done = q("SELECT id, title, filepath, meta, live, url, thumb, video_id, finished, sub_id, opts, song FROM jobs WHERE status='done'")
        res["files_checked"] = len(done)
        res["files_by"] = collections.Counter(platform_of(j["url"]) for j in done)  # 화면에서 플랫폼별로 볼 때
        res["file_issues"] = [{"id": j["id"], "title": j["title"], "issue": i} for j in done if (i := file_issue(j))]
        # 목록에는 있는데 파일이 없어진 받은 영상 · 노래(실수로 지움) → 다시 받음. 끝난 생방송 녹화만 뺌 (다시 녹화할 수 없음).
        # '원본이 사라짐' 표시가 있어도 받아 봄 — 채널 목록에서만 빠진 것(일부 공개)일 수 있음. 못 받으면 '포기'에 남음
        lost = {i["id"] for i in res["file_issues"] if i["issue"].startswith("파일 없음")}
        if not scanned:
            res["lost_wait"] = len(lost)
            if lost:
                log(f"저장 폴더를 아직 다 읽지 못해, 파일이 없어 보이는 영상 {len(lost)}개를 다시 받는 것은 다음 점검으로 미룸")
        elif len(lost) * 2 > len(done):  # 절반 넘게 없으면 지운 게 아니라 디스크가 안 붙은 것 → 받으면 엉뚱한 디스크를 채움
            res["lost_hold"] = len(lost)
            log(f"받은 영상 {len(done)}개 중 {len(lost)}개의 파일이 없음 → 받는 폴더(디스크 연결)를 확인해 주세요. 다시 받지 않음")
        else:
            mended = mend_songs(done, lost)
            res["file_issues"] = [i for i in res["file_issues"] if i["id"] not in mended]
            back = [j["id"] for j in done if j["id"] in lost - mended and not j["live"] and not j["video_id"].startswith("file-")]  # file- = 원본 주소를 모르는 파일
            for i in range(0, len(back), 500):
                q(f"UPDATE jobs SET status='queued', progress=0, error=NULL, retry_at=NULL, retries=0, pri=-1 WHERE status='done' AND id IN ({','.join(map(str, back[i:i + 500]))})")
            res["refetched"] = len(back)
            if back:
                event("refetch", f"파일이 없어진 받은 영상 {len(back)}개를 다시 받음 (대기에 넣음)")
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
        STATE["auditing"] = STATE["audit_subs"] = False
    for k in ("file_issues", "gave_up"):
        res.setdefault(k, [])
    res.setdefault("retried", 0)
    # 채널 전체 견주기를 못 했으면(유튜브가 막는 중이라 건너뜀 · 채널의 절반도 못 읽음 · 채널을 도는 중에 멈춤) '오늘 전체를 봤음'으로 적지 않음 → 다음 점검이 다시 전체를 봄
    res["full"] = bool(full and listed_ok)  # 채널 목록을 다 돈 뒤의 단계(파일 확인 등)에서 난 오류는 상관없음 — 그 때문에 채널 전체를 또 읽지 않게
    q("INSERT INTO audits(started, finished, result) VALUES(?,?,?)", (started, time.time(), json.dumps(res, ensure_ascii=False)))
    q("DELETE FROM audits WHERE id NOT IN (SELECT id FROM audits ORDER BY id DESC LIMIT 30)")
    for i in res["file_issues"][:50]:
        note(f"파일 문제: {i['title']} — {i['issue']}")
    for i in res["gave_up"][:50]:
        note(f"포기한 영상: {i['title']} — {i['error']}")
    log(f"다운로드 점검 완료: 놓친 영상 {res['missing_added']}개 추가, 파일 문제 {len(res['file_issues'])}개, "
        f"실패 재시도 {res['retried']}개, 포기 {len(res['gave_up'])}개" + (f", 썸네일 다시 받음 {res['thumbs_fixed']}개" if res.get("thumbs_fixed") else "")
        + (f", 더 높은 화질로 다시 받음 {res['upgraded']}개" if res.get("upgraded") else "") + (f", 썸네일 바뀜 {res['thumbs_changed']}개" if res.get("thumbs_changed") else "")
        + (f", 종류를 유튜브 탭에 맞춤 {res['kinds_fixed']}개" if res.get("kinds_fixed") else ""))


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
                    q("UPDATE jobs SET meta=json_patch(COALESCE(meta, '{}'), ?) WHERE id=?", (json.dumps({"up_n": m["up_n"], "up_at": now}), j["id"]))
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
        if m != before:  # 바뀐 칸만 고침 — 점검을 시작할 때 읽어 둔 정보라, 통째로 쓰면 그사이 바뀐 것(다시 받음 · 합침)을 옛 값으로 덮었음
            q("UPDATE jobs SET meta=json_patch(COALESCE(meta, '{}'), ?) WHERE id=? AND status='done'",
              (json.dumps({k: v for k, v in m.items() if before.get(k) != v}, ensure_ascii=False), j["id"]))
        time.sleep(0.2)
    # 예전에 받은 영상의 썸네일도 유튜브의 원본으로 (한 번씩 · 점검마다 500개)
    for j in [j for j in done if platform_of(j["url"]) == "youtube" and not j["live"] and j["filepath"] and re.fullmatch(r"[\w-]{11}", j["video_id"] or "")
              and (j["finished"] or 0) <= now - 30 * 86400 and "thumb_hq" not in (j["meta"] or "")][:500]:
        m = {k: v for k, v in json.loads(j["meta"] or "{}").items() if k.startswith("thumb_")}
        try:
            changed += check_thumb(j, m)
        except urllib.error.HTTPError as e:
            if e.code != 404:
                break
            m["thumb_hq"] = 1  # 원본이 사라진 영상 → 가진 것을 그대로
        except (OSError, subprocess.SubprocessError) as e:
            log(f"썸네일 원본 받기 멈춤 (다음 점검에 이어서): {str(e)[:80]}")
            break
        q("UPDATE jobs SET meta=json_patch(COALESCE(meta, '{}'), ?) WHERE id=? AND status='done'", (json.dumps(m), j["id"]))
        time.sleep(0.2)
    return {"thumbs_changed": changed, "upgraded": upgraded}


def library_roots():
    """영상을 저장하는 폴더들 → {바깥 폴더: 그 안의 가장 깊은 저장 폴더까지 몇 단계}. 다운로드 폴더 + 설정 · 구독에서 정한 폴더
    (서로 안에 든 것은 바깥 것만 훑으면 됨). 서버 전체(/)는 뺌"""
    s, dirs = settings(), {os.path.normpath(OUT)}
    for f in {s["folder"], s["youtube_folder"], s["chzzk_folder"], s["music_folder"]} | {r["folder"] or "" for r in q("SELECT folder FROM subs")}:
        try:
            dirs.add(safe_dir(f))
        except ValueError:
            pass
    dirs.discard(os.path.normpath(HOST))
    under = lambda x, o: x != o and os.path.commonpath([x, o]) == o
    return {r: max((os.path.relpath(x, r).count(os.sep) + 1 for x in dirs if under(x, r)), default=0)
            for r in sorted(dirs) if not any(under(r, o) for o in dirs)}


# 치튜브가 만든 파일 이름: "… 2026-12-20 - 제목 [영상ID].mp4" (유튜브는 앞에 '채널 - s2026e122001 - ')
LIB_RE = re.compile(r"(?:^|- )(\d{4})-(\d\d)-(\d\d) - (.+) \[(chzzk-live-\d+(?:-b)?(?:-p\d+)?|\d{5,10}|[\w-]{11})\]\.(?:mp4|mkv|webm|mov|m4v|ts)$", re.I)
SCAN_LOCK = threading.Lock()


def chan_dir(p):
    """영상 파일 → 채널(스트리머) 폴더. 영상별 폴더 · 유튜브의 'Season 연도' 폴더는 건너 올라감"""
    d, base = os.path.dirname(p), os.path.splitext(os.path.basename(p))[0]
    if os.path.basename(d) in (base, re.sub(r" \[[^\[\]]+\]$", "", base)):
        d = os.path.dirname(d)
    return os.path.dirname(d) if os.path.basename(d).startswith("Season ") else d


def probe_info(p):
    """영상 파일의 길이 · 안에 적힌 태그(제목 · 채널 · 설명) · 줄기(코덱 · 크기)"""
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name,width,height:format=duration:format_tags",
                        "-of", "json", p], capture_output=True, text=True, timeout=120)
    d = json.loads(r.stdout or "{}")
    f = d.get("format") or {}
    return {"duration": float(f.get("duration") or 0), "tags": {k.lower(): v for k, v in (f.get("tags") or {}).items()},
            "streams": [(x.get("codec_type"), x.get("codec_name"), x.get("width"), x.get("height")) for x in d.get("streams") or []]}


SHORT_MAX = 180  # 유튜브 숏츠의 가장 긴 길이(초)


VIDEO_RE = re.compile(r"\.(?:mp4|mkv|webm|mov|m4v|ts)$", re.I)
HALF_RE = re.compile(r"\.(?:f\d[\w-]*|fhls[\w-]*|fdash[\w-]*|temp|saving|part)\.\w+$", re.I)  # 받는 중 · 합치기 전의 조각
ID_RE = re.compile(r"\s*\[([\w-]{10}[AEIMQUYcgkosw048])\]\.\w+$")  # yt-dlp 가 붙이는 '[영상ID]' (유튜브 ID 의 끝 글자는 이 열여섯 가지뿐)
LINK_RE = re.compile(r"https?://(?:(?:www\.|m\.)?youtube\.com/(?:watch\?(?:\S*&)?v=|shorts/|live/)|youtu\.be/)([\w-]{11})|https?://chzzk\.naver\.com/video/(\d{5,10})")
FOREIGN = {}  # 파일 → (바뀐 때, 알아본 것): 한 시간마다 같은 파일을 다시 열어 보지 않게


def foreign(p, st, near, known):
    """치튜브가 지은 이름이 아닌 영상 파일(다른 사람 · 다른 프로그램이 받은 것) → LIB_RE 와 같은 (연, 월, 일, 제목, 영상 ID). 못 알아보면 None.
    영상 ID: 이름의 [ID] → 옆의 .info.json · 파일 안 태그에 적힌 주소 → 같은 채널의 아는 영상 중 제목 · 길이가 같은 것 → 그래도 모르면 'file-…'(이름 + 크기로 만듦).
    near = 그 파일이 든 채널 폴더의 정보. 채널 폴더 밖(None)이면 이름에 [ID] 가 있는 것만 — 같은 디스크의 영화 등이 섞이지 않게"""
    if FOREIGN.get(p, (0,))[0] == st.st_mtime:
        return FOREIGN[p][1]
    name, m = os.path.basename(p), ID_RE.search(p)
    vid = m.group(1) if m and re.search(r"[\d_-]|[a-z][A-Z]", m.group(1)) else None  # '[Instruments]' 같은 낱말이 아님
    if not vid and near is None:
        return None
    info, side = probe_info(p), {}
    if info["duration"] <= 0:
        FOREIGN[p] = (st.st_mtime, None)
        return None
    try:
        with open(os.path.splitext(p)[0] + ".info.json", encoding="utf-8") as f:
            side = json.load(f)
    except (OSError, ValueError):
        pass
    side, tags = side if isinstance(side, dict) else {}, info["tags"]
    if not vid and (l := next((l for x in (side.get("webpage_url"), tags.get("purl"), tags.get("comment")) if (l := LINK_RE.match(str(x or "")))), None)):
        vid = l.group(1) or l.group(2)
    title = ID_RE.sub("", name) if m and vid == m.group(1) else os.path.splitext(name)[0]
    d = next((d for x in (side.get("upload_date"), tags.get("date"), title) if (d := re.search(r"(?<!\d)(20\d\d)[-_. ]?(0[1-9]|1[0-2])[-_. ]?(0[1-9]|[12]\d|3[01])(?!\d)", str(x or "")))), None)
    day = d.groups() if d else tuple(time.strftime("%Y %m %d", time.localtime(st.st_mtime)).split())
    title = re.sub(r"^\W*20\d\d[-_. ]?\d\d[-_. ]?\d\d[\s_-]+", "", title) or title
    if not vid:
        hits = [r["video_id"] for r in known.values() if near.get("sub_id") and r["sub_id"] == near["sub_id"]
                and any(same_video(x, info["duration"], r["title"], r["d"]) for x in (title, tags.get("title")))]
        vid = hits[0] if len(hits) == 1 else "file-" + hashlib.blake2b(f"{name}|{st.st_size}".encode("utf-8", "replace"), digest_size=8).hexdigest()
    out = (*day, title, vid)
    if not vid.startswith("file-"):  # 모르는 채로 둔 것은 다음에 다시 봄 (그사이 목록에 그 영상이 생겼을 수 있음) — 목록에 넣은 뒤에는 어차피 건너뜀
        FOREIGN[p] = (st.st_mtime, out)
    return out


def file_meta(p, m, near):
    """영상 파일 하나 → 목록에 넣을 값 (jobs 칸, meta). 제목 · 채널 · 설명은 옆의 nfo → 파일 안 태그 → 파일 이름 순.
    near = 같은 채널 폴더에 있는 아는 영상에서 물려받을 것 (구독 · 채널 이름 · 생방송 주소). 열리지 않는 파일이면 None"""
    y, mo, dd, title, vid = m
    info = probe_info(p)
    if info["duration"] <= 0:
        return None
    tags, nfo, base = info["tags"], {}, os.path.splitext(p)[0]
    try:
        root = ET.parse(base + ".nfo").getroot()
        nfo = {k: (root.findtext(k) or "").strip() for k in ("title", "showtitle", "plot")}
    except (OSError, ET.ParseError):
        pass
    live, lost = vid.startswith("chzzk-live-"), vid.startswith("file-")  # lost = 원본 주소를 모름
    url = (("https://chzzk.naver.com/" if near.get("cz") else "https://www.youtube.com/") if lost else
           (near.get("live_url") or "https://chzzk.naver.com/") + (TWIN if re.search(r"-b(-p\d+)?$", vid) else "") if live else
           f"https://chzzk.naver.com/video/{vid}" if vid.isdigit() else f"https://www.youtube.com/watch?v={vid}")
    v = next((s for s in info["streams"] if s[0] == "video"), None)
    meta = {"channel": nfo.get("showtitle") or tags.get("artist") or near.get("ch") or os.path.basename(chan_dir(p)),
            "upload_date": y + mo + dd, "duration": info["duration"], "size": os.path.getsize(p),
            "description": nfo.get("plot") or tags.get("description") or tags.get("synopsis") or tags.get("comment"),
            "resolution": f"{v[2]}x{v[3]}" if v and v[2] and v[3] else None, "vcodec": v[1] if v else None,
            "webpage_url": None if live or lost else url, "subtitles": sorted(f[len(base) + 1:-4] for f in glob.glob(glob.escape(base) + ".*.srt")),
            "imported": time.time()}
    if live and is_ts(p):  # 녹화 뒤 정리가 안 된 채 목록과 끊겨 있던 녹화 → mp4 로 정리 (retry_unsaved)
        meta["unsaved"] = "목록과 끊겨 있던 녹화 파일 (mp4 로 정리할 차례를 기다림)"
    short = not live and not vid.isdigit() and not (lost and near.get("cz")) and v and v[2] and v[3] and v[3] > v[2] and info["duration"] <= SHORT_MAX  # 세로 · 3분 이하의 유튜브 영상 = 숏츠
    return ({"video_id": vid, "url": url, "title": nfo.get("title") or tags.get("title") or title, "sub_id": near.get("sub_id"),
             "kind": "streams" if live else "shorts" if short else "videos", "live": int(live)}, {k: x for k, x in meta.items() if x not in (None, "", [])})


def link_subs():
    """구독과 끊겨 있는 받은 영상을 채널 이름이 같은 구독에 이음 → 이은 개수.
    폴더에서 읽어 들인 영상 · 구독을 지웠다 다시 한 채널의 영상은 구독 번호가 없어, 구독의 '영상 보기'(스트리머 페이지)에 최근 확인된 몇십 개만 나왔음.
    같은 사이트에 그 이름의 구독이 하나뿐일 때만 (둘이면 어느 쪽인지 모름). 이름은 영상 정보의 채널, 안 맞으면 채널 폴더 이름"""
    by = collections.defaultdict(list)
    for s in q("SELECT id, url, name FROM subs"):
        by[(platform_of(s["url"]), (s["name"] or "").strip())].append(s["id"])
    one = {k: v[0] for k, v in by.items() if len(v) == 1 and k[1]}
    todo = collections.defaultdict(list)
    for r in q("SELECT id, url, filepath, json_extract(meta, '$.channel') ch FROM jobs WHERE sub_id IS NULL AND status='done'") if one else ():
        p = platform_of(r["url"])
        sid = one.get((p, str(r["ch"] or "").strip())) or (r["filepath"] and one.get((p, os.path.basename(chan_dir(r["filepath"])))))
        if sid:
            todo[sid].append(r["id"])
    n = 0
    for sid, ids in todo.items():
        for i in range(0, len(ids), 500):
            part = ids[i:i + 500]
            n += len(q(f"UPDATE jobs SET sub_id=? WHERE sub_id IS NULL AND id IN ({','.join('?' * len(part))}) RETURNING id", [sid, *part]))
    if n:
        log(f"구독과 끊겨 있던 영상 {n}개를 채널 이름이 같은 구독에 이음")
    return n


def scan_library(manual=False, limit=300):
    """저장 폴더를 훑어 목록에 없는 영상 파일을 목록에 넣음 → {added: 새로 넣음, revived: 끊긴 녹화, relinked: 옮겨진 파일}.
    파일 이름이 치튜브가 만든 꼴('… 날짜 - 제목 [영상ID].mp4')이 아니어도 봄 (foreign): 이름에 [영상ID] 가 있으면 어디에 있든, 없으면 채널 폴더 안의 것만.
    · 다른 치튜브로 받아 넣어 둔 영상 (누락본 채우기) · 목록과 끊긴 녹화 파일 → '완료'로 (속이 MPEG-TS 인 녹화는 뒤에서 mp4 로 정리)
    · 목록에 있지만 아직 못 받은 영상(대기 · 오류 · 취소)의 파일이 들어와 있으면 그 파일로 '완료'
    · 목록의 자리에는 없고 다른 곳에 있는 파일(옮김) → 경로만 고침
    사용자가 목록에서 지운 영상은 지운 뒤에 새로 넣은 파일일 때만 (manual = 직접 누른 '폴더 다시 읽기'는 지운 영상도 다시 넣음).
    2분 넘게 안 바뀐 파일만 (복사해 넣는 중인 파일을 건드리지 않게). 파일은 옮기지도 지우지도 않음. 한 번에 limit 개까지 — 남으면 다음에 이어서"""
    if not SCAN_LOCK.acquire(blocking=False):
        return None
    try:
        known = {r["video_id"]: r for r in q("SELECT id, video_id, status, filepath, sub_id, url, title, song, json_extract(meta, '$.duration') d, json_extract(meta, '$.channel') ch FROM jobs")}
        paths = {r["filepath"] for r in known.values() if r["filepath"] and r["status"] == "done"}  # 완료가 아닌 작업의 옛 경로에 파일이 돌아와 있으면 아래에서 그 파일로 완료
        paths |= {r["song"] for r in known.values() if r["song"]}  # 노래 폴더에 하나 더 둔 것
        gone = {r["video_id"]: r for r in q("SELECT video_id, t, path, size, kept FROM removed")}
        near = collections.defaultdict(dict)  # 채널 폴더 → 그 폴더의 아는 영상에서 물려받을 것
        for r in known.values():
            if r["filepath"]:
                n = near[chan_dir(r["filepath"])]
                n.update({k: v for k, v in (("sub_id", r["sub_id"]), ("ch", r["ch"])) if v and not n.get(k)})
                if platform_of(r["url"]) == "chzzk":
                    n["cz"] = True
                if "chzzk.naver.com/live/" in (r["url"] or ""):
                    n["live_url"] = r["url"].removesuffix(TWIN)  # 예비 녹화의 주소(?b)를 본 녹화에 물려주지 않게
        now, res, seen = time.time(), {"added": 0, "revived": 0, "relinked": 0}, 0
        try:
            music_root = safe_dir(settings()["music_folder"])
        except ValueError:
            music_root = None
        tops, names = {}, collections.defaultdict(list)  # 채널 폴더들이 든 폴더 → 치지직인지 · 채널 폴더 이름 → 구독들
        for k in ("youtube_folder", "chzzk_folder", "music_folder"):
            try:
                x = safe_dir(settings()[k])
                tops[x] = None if x in tops or k == "music_folder" else k == "chzzk_folder"  # None = 어느 쪽인지 폴더로는 모름
            except ValueError:
                pass
        for x in q("SELECT id, name, url FROM subs"):
            names[plain_name(x["name"])].append(x)

        def chan_of(p):
            """파일이 든 채널 폴더의 정보 (아는 영상이 있는 폴더 · 구독 이름과 같은 폴더 · YouTube/Chzzk/Music 바로 아래 폴더). 아니면 None"""
            x = os.path.dirname(p)
            while x not in roots and x not in tops and x != os.path.dirname(x):
                up = os.path.dirname(x)
                cz = tops.get(up)
                subs_ = [n for n in names.get(os.path.basename(x), ()) if cz is None or (platform_of(n["url"]) == "chzzk") == cz]
                if near.get(x) or subs_ or (up in tops and up != os.path.normpath(OUT)):  # 받는 폴더 바로 아래는 채널이 아닐 수 있음 (영화 폴더 등)
                    base = {"ch": os.path.basename(x), "cz": bool(cz) or bool(subs_ and platform_of(subs_[0]["url"]) == "chzzk")}
                    return base | ({"sub_id": subs_[0]["id"]} if len(subs_) == 1 else {}) | near.get(x, {})
                x = up
            return None

        roots = library_roots()
        for root, deep in roots.items():
            for dp, dirs, files in os.walk(root):
                # 숨김 · NAS 가 만든 폴더는 건너뜀, 치튜브가 만드는 깊이(저장 폴더/채널/Season/영상 폴더)까지만
                dirs[:] = [] if dp[len(root):].count(os.sep) >= 3 + deep else [x for x in dirs if not x.startswith((".", "@", "#"))]
                seen += len(files)
                if seen > 300_000:  # shortcut: 아주 큰 폴더는 앞의 30만 개까지만 봄 — 저장 폴더를 치튜브 전용으로 두면 넘지 않음
                    break
                for name in files:
                    p = os.path.join(dp, name)
                    if p in paths or not VIDEO_RE.search(name) or HALF_RE.search(name) or name.startswith("."):
                        continue
                    try:
                        st = os.stat(p)
                        if now - st.st_mtime < 120 or os.path.exists(os.path.splitext(p)[0] + ".saving.mp4"):
                            continue
                        if m := LIB_RE.search(name):
                            m, home = m.group(1, 2, 3, 4, 5), near[chan_dir(p)]
                        else:
                            home = chan_of(p)
                            m, home = foreign(p, st, home, known), home or {}
                            if not m:
                                continue
                        vid, row = m[4], known.get(m[4])
                        if row and (row["status"] == "downloading" or row["id"] in SAVING | MERGING):
                            continue
                        if row and row["status"] == "done":
                            if not row["filepath"] or not os.path.exists(row["filepath"]):  # 옮겨진 파일 (같은 영상의 다른 사본이면 그대로 둠)
                                if q("UPDATE jobs SET filepath=?, meta=json_set(COALESCE(meta, '{}'), '$.size', ?) WHERE id=? AND status='done' RETURNING id",
                                     (p, st.st_size, row["id"])):
                                    row["filepath"] = p
                                    paths.add(p)
                                    res["relinked"] += 1
                            continue
                        if row and keep_files(row["filepath"]):
                            continue  # '다시 받기'로 기존 파일을 비켜 둔 영상
                        if not row and not manual and (g := gone.get(vid)):
                            if g["kept"] == 1 and (g["path"] == p or g["size"] == st.st_size):
                                continue  # 목록에서만 지우고 남겨 둔 바로 그 파일 (자리나 크기가 같음). 나중에 새로 넣은 파일은 넣음
                            if g["kept"] is None and st.st_mtime <= (g["t"] or 0):
                                continue  # 예전 버전에서 지운 기록은 파일을 남겼는지 모름 → 지운 뒤에 만들어진 파일만
                        if res["added"] + res["revived"] >= limit:
                            res["more"] = True
                            continue
                        got = file_meta(p, m, home)
                        if not got:
                            continue
                        cols, meta = got
                        if cols["kind"] in ("videos", "shorts") and not cols["live"] and music_root and os.path.commonpath([p, music_root]) == music_root:
                            cols["kind"] = "music"  # 노래 폴더에 있는 영상
                        if row:  # 못 받고 있던 영상 → 넣어 준 파일로 완료 (구독 연결 · 제목은 원래 것 그대로)
                            old = json.loads(job_col(row["id"], "meta") or "{}")
                            ok = q("UPDATE jobs SET status='done', progress=100, error=NULL, err_seen=0, retry_at=NULL, filepath=?, meta=?, finished=? "
                                   "WHERE id=? AND status IN ('queued','error','cancelled') RETURNING id",
                                   (p, json.dumps(old | meta, ensure_ascii=False), st.st_mtime, row["id"]))
                        else:
                            ok = q("INSERT INTO jobs(video_id,url,title,sub_id,opts,kind,live,status,progress,filepath,meta,created,finished) "
                                   "VALUES(?,?,?,?,'{}',?,?,'done',100,?,?,?,?) ON CONFLICT(video_id) DO UPDATE SET status='done', progress=100, error=NULL, err_seen=0, "
                                   "retry_at=NULL, filepath=excluded.filepath, meta=excluded.meta, finished=excluded.finished "
                                   "WHERE jobs.status='queued' AND jobs.filepath IS NULL RETURNING id",  # 읽는 사이 구독 확인이 대기에 넣은 영상 (예전엔 그냥 지나쳐, 다 읽은 뒤 있는 영상을 또 받으러 갔음)
                                   (cols["video_id"], cols["url"], cols["title"], cols["sub_id"], cols["kind"], cols["live"], p,
                                    json.dumps(meta, ensure_ascii=False), now, st.st_mtime))
                        if ok:
                            q("DELETE FROM removed WHERE video_id=?", (vid,))
                            known[vid] = {"id": ok[0]["id"], "video_id": vid, "status": "done", "filepath": p, "sub_id": cols["sub_id"], "url": cols["url"], "ch": meta.get("channel"), "title": cols["title"], "d": meta["duration"], "song": None}
                            paths.add(p)
                            res["revived" if cols["live"] else "added"] += 1
                    except (OSError, ValueError, subprocess.SubprocessError) as e:  # 파일 하나가 이상해도(잠김 · 깨짐 · 시간 초과) 나머지는 계속
                        res["skipped"] = res.get("skipped", 0) + 1
                        if res["skipped"] == 1:
                            log(f"저장 폴더 읽기: 건너뜀 {name[:80]} — {str(e)[:80]}")
        if res["added"] or res["revived"] or res["relinked"]:
            log(f"저장 폴더 읽기: 목록에 없던 영상 {res['added']}개 · 끊겨 있던 녹화 {res['revived']}개를 목록에 넣음, 옮겨진 파일 {res['relinked']}개 다시 찾음"
                + (" (더 있음 — 이어서 읽습니다)" if res.get("more") else ""))
        link_subs()
        res_ = "json_extract(meta, '$.resolution')"  # 예전(2.1.0)에 일반 영상으로 읽어 들인 숏츠: 세로 · 3분 이하 → 숏츠로 (채널 목록에서 본 적 없는 것만 — 본 것은 점검이 탭에 맞춤)
        q(f"""UPDATE jobs SET kind='shorts' WHERE kind='videos' AND COALESCE(live, 0)=0 AND json_extract(meta, '$.imported') IS NOT NULL AND url LIKE '%youtube.com/%'
              AND list_title IS NULL AND json_extract(meta, '$.duration') <= ? AND instr({res_}, 'x') > 1
              AND CAST(substr({res_}, 1, instr({res_}, 'x') - 1) AS INTEGER) < CAST(substr({res_}, instr({res_}, 'x') + 1) AS INTEGER)""", (SHORT_MAX,))
        STATE["scan"] = res | {"t": time.time()}
        return res
    finally:
        SCAN_LOCK.release()


BACKUP_DIR = os.path.join(CONFIG, "backup")
BACKUP_KEEP = 7
EVENTS = os.path.join(CONFIG, "events.jsonl")  # 현황 '요약'에 남길 일. 시작 스크립트 · 멈춤 지킴이도 같은 파일에 한 줄씩 씀


def event(kind, msg):
    """스스로 고친 일(다시 켬 · yt-dlp 되돌림 · DB 복구 등)을 남김 → 현황 화면 요약 + 기록"""
    try:
        if os.path.exists(EVENTS) and os.path.getsize(EVENTS) > 64 << 10:  # 오래된 줄 정리
            lines = open(EVENTS, encoding="utf-8", errors="replace").readlines()[-200:]
            with open(EVENTS, "w", encoding="utf-8") as f:
                f.writelines(lines)
        with open(EVENTS, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.time(), "kind": kind, "msg": msg}, ensure_ascii=False) + "\n")
    except OSError:
        pass
    log(msg)


def events(days=7):
    out = []
    try:
        with open(EVENTS, encoding="utf-8", errors="replace") as f:
            for line in f.readlines()[-200:]:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if isinstance(e, dict) and isinstance(e.get("t"), (int, float)) and e["t"] > time.time() - days * 86400:
                    out.append({"t": e["t"], "kind": str(e.get("kind") or ""), "msg": str(e.get("msg") or "")[:300]})
    except OSError:
        pass
    return out[::-1]


def backups():
    return sorted(glob.glob(os.path.join(BACKUP_DIR, "chitube-*.db.gz")))


def backup_db(force=False):
    """받은 영상 목록 · 구독 · 설정(DB 전체)을 하루 한 번 압축해 둠 → config/backup/chitube-날짜.db.gz (백업 파일은 최근 7개만).
    받는 폴더의 '.chitube-backup' 에도 같은 것을 둠 — 설정 폴더가 통째로 사라져도 목록을 되살릴 수 있게. 오늘 것이 있으면 아무것도 안 함 → 만든 파일 경로.
    force = 오늘 것이 있어도 새로 씀 (끌 때: 폴더를 통째로 바꾸는 업데이트에서도 끄기 직전의 목록으로 이어지게)"""
    out = os.path.join(BACKUP_DIR, time.strftime("chitube-%Y%m%d.db.gz"))
    if os.path.exists(out) and not force:
        return None
    if not q("SELECT (SELECT COUNT(*) FROM jobs) + (SELECT COUNT(*) FROM subs) + (SELECT COUNT(*) FROM settings) + (SELECT COUNT(*) FROM removed) n")[0]["n"]:
        # 한 번도 쓴 적 없는 목록(영상 · 구독 · 설정 · 지운 기록이 모두 0)은 백업하지 않음 — 받는 폴더를 잘못 잡은 채 한 번 켰다 끄면, 그 빈 목록이 그날의 멀쩡한 백업을 덮어썼음.
        # 일부러 전부 지운 목록은 설정이나 지운 기록이 남아 있어 여기 걸리지 않음
        return None
    os.makedirs(BACKUP_DIR, exist_ok=True)
    snap = out + ".db"
    try:
        src, dst = sqlite3.connect(DB, timeout=30), sqlite3.connect(snap)
        try:
            src.backup(dst)  # 쓰는 중에도 앞뒤가 맞는 사본
        finally:
            src.close()
            dst.close()
        with open(snap, "rb") as a, gzip.open(out + ".tmp", "wb", 6) as b:
            shutil.copyfileobj(a, b)
        os.replace(out + ".tmp", out)
    finally:
        for f in (snap, out + ".tmp"):
            if os.path.exists(f):
                os.remove(f)
    for f in backups()[:-BACKUP_KEEP]:
        rm(f)
    try:  # 받는 폴더에도 (다른 디스크인 경우가 많음). 못 쓰면 넘어감
        side = os.path.join(OUT, ".chitube-backup")
        os.makedirs(side, exist_ok=True)
        shutil.copyfile(out, os.path.join(side, os.path.basename(out) + ".tmp"))  # 쓰다 꺼져도 반쪽 파일이 백업 자리에 남지 않게
        os.replace(os.path.join(side, os.path.basename(out) + ".tmp"), os.path.join(side, os.path.basename(out)))
        for f in sorted(glob.glob(os.path.join(side, "chitube-*.db.gz")))[:-BACKUP_KEEP]:
            rm(f)
    except OSError:
        pass
    log(f"목록 자동 백업: {os.path.basename(out)} ({os.path.getsize(out) / 1e6:.1f}MB)")
    return out


def extra_side():
    return os.path.join(OUT, ".chitube-backup", "extra")


def mirror_extra(back=False):
    """채팅 · 댓글 · 받아쓰기 등 영상별 덤 파일(EXTRA)의 사본을 받는 폴더에도 둠 (새것 · 바뀐 것만) → 옮긴 개수.
    back = 켤 때 거꾸로: 설정 폴더에 없는 것만 되살림 (업데이트하며 폴더를 통째로 바꾸면 채팅이 모두 사라졌음 — 생방송 채팅은 다시 받을 수 없음)"""
    src, dst = (extra_side(), EXTRA) if back else (EXTRA, extra_side())
    n = 0
    if not os.path.isdir(src):
        return n
    os.makedirs(dst, exist_ok=True)
    for e in os.scandir(src):
        if not e.is_file() or e.name.endswith(".tmp") or "-Frag" in e.name:  # 쓰는 중인 조각 · clip-* 임시 폴더는 뺌
            continue
        out = os.path.join(dst, e.name)
        try:
            if os.path.exists(out):
                a, b = e.stat(), os.stat(out)
                if back or (a.st_size == b.st_size and a.st_mtime <= b.st_mtime + 2):
                    continue
            shutil.copy2(e.path, out + ".tmp")  # 쓰다 꺼져도 반쪽 파일이 남지 않게
            os.replace(out + ".tmp", out)
            if not back and os.path.exists(out + ".part"):  # 다 받아 이름이 바뀐 채팅의 옛 사본 (남기면 되살릴 때 채팅이 두 번씩 나옴)
                rm(out + ".part")
            n += 1
        except FileNotFoundError:  # 옮기는 사이 지워지거나 이름이 바뀐 파일
            continue
    if n and back:
        event("extra", f"없어진 채팅 · 댓글 · 받아쓰기 파일 {n}개를 받는 폴더의 백업에서 되살림")
    return n


def repair_db():
    """시작할 때 DB 가 깨졌는지 확인 → 깨졌으면 그 파일은 옆에 남기고(app.db.broken-날짜) 가장 최근 자동 백업으로 되돌림.
    (정전 · 디스크 오류로 DB 가 깨지면 프로그램이 아예 안 켜졌음.) 백업이 없으면 빈 목록으로 시작 — 받아 둔 영상은 '저장 폴더 읽기'가 목록에 다시 넣음.
    DB 를 열지 못하는 것(권한 · 잠김)은 깨진 게 아니므로 건드리지 않음.
    DB 가 아예 없을 때(설정 폴더를 지우고 새로 설치 — 업데이트하며 폴더를 통째로 바꾼 경우)도 받는 폴더에 자동 백업이 있으면 그것으로 시작:
    목록 · 구독 · 설정 · 시청 기록이 이어짐 (채팅 · 댓글 · 받아쓰기는 mirror_extra 가 되살림. 로그인 정보는 설정 폴더에만 있어 이어지지 않음)"""
    side = sorted(glob.glob(os.path.join(OUT, ".chitube-backup", "chitube-*.db.gz")))
    fresh = missing = not os.path.exists(DB)
    if fresh and not side:
        return
    stamp = time.strftime("%Y%m%d-%H%M%S")
    if not fresh:
        try:
            c = sqlite3.connect(DB, timeout=30)
            try:
                ok = c.execute("PRAGMA quick_check(1)").fetchone()[0] == "ok"
                # 멀쩡하지만 한 번도 쓴 적 없는 목록(영상 · 구독 · 설정 · 지운 기록이 모두 0) + 받는 폴더에 백업이 있음 = 받는 폴더를 잘못 잡은 채 한 번 켰던 새 설치
                # → 목록이 없을 때와 같게 그 백업으로 시작. 일부러 전부 지운 목록(설정 · 지운 기록이 남음)은 되살리지 않음
                # (예전엔 목록 파일이 있다는 이유로 되살리지 않았음)
                fresh = ok and bool(side) and not c.execute("SELECT (SELECT COUNT(*) FROM jobs) + (SELECT COUNT(*) FROM subs) + (SELECT COUNT(*) FROM settings) + (SELECT COUNT(*) FROM removed)").fetchone()[0]
            finally:
                c.close()
        except sqlite3.OperationalError:
            return
        except sqlite3.DatabaseError:
            ok = False
        if ok and not fresh:
            return
        if not ok:
            for ext in ("", "-wal", "-shm"):
                if os.path.exists(DB + ext):
                    os.replace(DB + ext, f"{DB}.broken-{stamp}{ext}")
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    back = None
    # 날짜가 가장 새 것부터 (같은 날이면 설정 폴더 것 먼저). 예전엔 받는 폴더 것부터 봐서, 그쪽 사본이 오래된 채 멈춰 있으면 설정 폴더의 새 백업을 두고 옛 목록으로 되돌렸음
    for f in sorted(backups() + side, key=os.path.basename, reverse=True):
        try:
            with gzip.open(f, "rb") as a, open(DB + ".tmp", "wb") as b:
                shutil.copyfileobj(a, b)
            c = sqlite3.connect(DB + ".tmp")
            good = c.execute("PRAGMA quick_check(1)").fetchone()[0] == "ok"
            if good and fresh:  # 새로 설치한 날의 빈 목록 백업은 건너뛰고 그 전 것을
                good = c.execute("SELECT (SELECT COUNT(*) FROM jobs) + (SELECT COUNT(*) FROM subs)").fetchone()[0] > 0
            c.close()
            if good:
                os.replace(DB + ".tmp", DB)
                for ext in ("-wal", "-shm"):  # 비어 있던 목록의 딸린 파일 (남기면 되살린 목록에 옛 기록이 덧씌워짐)
                    if os.path.exists(DB + ext):
                        os.remove(DB + ext)
                back = f
                break
        except (OSError, EOFError, zlib.error, sqlite3.DatabaseError):  # zlib.error: 가운데가 깨진 백업 (예전엔 여기서 멈춰 치튜브가 켜지지 않았음)
            continue
    rm(DB + ".tmp")
    if fresh:
        if back:
            event("db", f"목록(DB)이 {'없어' if missing else '비어 있어'} 받는 폴더의 자동 백업 {os.path.basename(back)} 으로 시작함 — 목록 · 구독 · 설정이 이어집니다. "
                        "그 뒤에 받은 영상은 저장 폴더에서 다시 읽어 옵니다 (로그인은 다시 해 주세요)")
        return
    event("db", f"목록(DB)이 깨져 있어 {'자동 백업 ' + os.path.basename(back) + ' 으로 되돌림' if back else '빈 목록으로 시작함 (자동 백업 없음)'} — "
                f"깨진 파일은 app.db.broken-{stamp} 로 남겨 둠. 그 뒤에 받은 영상은 저장 폴더에서 다시 읽어 옵니다")


def scan_pending():
    """저장 폴더를 아직 다 읽지 못했으면 True → 그동안 새 영상 받기를 시작하지 않음 (생방송 녹화는 계속).
    새로 설치해 예전 폴더를 읽어 들이는 동안 구독 확인이 대기에 넣는 영상은 대부분 이미 폴더에 있는 것 — 다 읽으면 그 파일로 '완료'가 됨.
    읽기 전에 받기 시작하면 있는 영상을 하나씩 다시 확인하고(유튜브 요청), 다시 받기도 함 (실제 서버: 21GB 영상을 다시 받아 덮어씀).
    켠 뒤 첫 읽기는 10분까지만 기다림 (읽기가 돌지 못해도 받기가 영영 서 있지 않게)"""
    sc = STATE.get("scan")
    return bool((sc is None and time.time() < STATE.get("scan_wait", 0)) or (sc and sc.get("more")) or STATE.get("scan_more"))


def scan_more(limit=5000):
    """폴더 읽기가 '더 있음'으로 끝났으면 남은 것을 끝까지 이어 읽음 (한 번에 limit 개씩) → 도는 스레드, 할 일이 없으면 None.
    따로 도는 스레드에서: 한 시간마다의 뒷정리(백업 · 못 한 정리 다시)를 붙잡지 않게.
    예전엔 남은 것을 한 시간에 300개씩만 이어 읽어, 영상 몇천 개를 새로 읽어 들이는 데 몇 시간이 걸렸음"""
    if not (STATE.get("scan") or {}).get("more") or STATE.get("scan_more"):
        return None
    STATE["scan_more"] = True

    def work():
        try:
            while (res := scan_library(limit=limit)) and res.get("more"):
                pass
        except Exception as e:
            log(f"저장 폴더 읽기 실패: {str(e)[:150]}")
        finally:
            STATE["scan_more"] = False
    th = threading.Thread(target=work, daemon=True, name="저장 폴더 이어 읽기")
    th.start()
    return th


def hourly():
    """한 시간마다 하는 뒷정리 (켠 직후에도 한 번). 하나가 실패해도 나머지는 계속.
    구독 확인과 따로 도는 스레드에서: 큰 저장 폴더를 읽거나 NAS 가 멈칫하는 동안 구독 확인(유튜브 생방송 시작을 알아채는 곳)이 서 있지 않게"""
    try:
        q("DELETE FROM upcoming WHERE start < ?", (time.time() - 86400,))  # 지난 예약 방송 기록
        for name, f in (("목록 자동 백업", backup_db), ("채팅 · 댓글 백업", mirror_extra), ("저장 폴더 읽기", scan_library), ("정리 못 한 녹화 다시 정리", retry_unsaved), ("파일 지문", sum_bg), ("저장 폴더 이어 읽기", scan_more)):
            try:
                f()
            except Exception as e:
                log(f"{name} 실패: {str(e)[:150]}")
    finally:
        STATE["hourly_on"] = False


MUSIC_WAKE = threading.Event()  # '지금 확인' → 발표곡 찾기를 바로


def music_due():
    """발표곡을 켠 유튜브 구독 가운데 찾은 지 하루가 넘은 것을 차례로 찾음 → 찾아 본 구독 수. 유튜브가 막는 중이면 쉼"""
    n, s = 0, settings()
    for sub in q("SELECT * FROM subs WHERE enabled=1 AND kinds LIKE '%music%' ORDER BY COALESCE(music_at, 0)"):
        if paused():
            break
        if (platform_of(sub["url"]) != "youtube" or "music" not in (sub["kinds"] or "").split(",")
                or time.time() - (sub["music_at"] or 0) <= 86400):
            continue
        try:
            music_check(sub, s)
        except Exception as e:
            log(f"발표곡 확인 실패: {sub['name']} — {str(e)[:150]}")
            if BOT_RE.search(str(e)):
                cooldown(str(e))
        q("UPDATE subs SET music_at=? WHERE id=?", (time.time(), sub["id"]))
        n += 1
        time.sleep(random.uniform(5, 15))  # 채널 사이 대기
    return n


def walk_key(x, key):
    """겹겹이 싸인 유튜브 자료에서 그 이름의 값을 모두 (나온 차례대로)"""
    if isinstance(x, dict):
        if key in x:
            yield x[key]
        for v in x.values():
            yield from walk_key(v, key)
    elif isinstance(x, list):
        for v in x:
            yield from walk_key(v, key)


def yt_text(x):
    """유튜브의 글({simpleText} · {runs}) → 글자. 줄여 보이는 링크('https://exam…')는 진짜 주소로"""
    out = ""
    for u in (x or {}).get("runs") or [{"text": (x or {}).get("simpleText")}]:
        link = (((u.get("navigationEndpoint") or {}).get("urlEndpoint")) or {}).get("url") or ""
        if "/redirect?" in link:
            link = urllib.parse.parse_qs(urllib.parse.urlsplit(link).query).get("q", [""])[0]
        out += link if link.startswith("http") and re.match(r"https?://|www\.", u.get("text") or "") else u.get("text") or ""
    return out.replace("\r\n", "\n").replace("\u200b", "").strip()


AGO_RE = re.compile(r"(\d+)\s*(초|분|시간|일|주|개월|년|second|minute|hour|day|week|month|year)")


POST_NOW, POST_ERR = {}, {}  # 지금 읽는 구독 {sub, step: 글 | 사진, n} · 마지막 확인이 실패한 까닭 {구독 번호: 말} (화면의 현황)


def post_when(text, now):
    """'3일 전' · '2 months ago (edited)' → (올린 때(어림), prec). 유튜브는 정확한 날짜를 주지 않음 → 모르는 만큼 prec 로 적어 화면이 '쯤'으로 보여 줌"""
    m = AGO_RE.search(text or "")
    if not m:
        return now, 0
    n, u = int(m.group(1)), m.group(2)
    if u in ("개월", "month", "년", "year"):
        d = datetime.fromtimestamp(now)
        k = d.year * 12 + d.month - 1 - n * (12 if u in ("년", "year") else 1)
        return datetime(k // 12, k % 12 + 1, 15).timestamp(), 2 if u in ("년", "year") else 1
    sec = {"초": 1, "second": 1, "분": 60, "minute": 60, "시간": 3600, "hour": 3600, "일": 86400, "day": 86400, "주": 604800, "week": 604800}[u]
    return now - n * sec, int(sec == 604800)


def parse_post(th, now):
    """게시글 하나 → {id, t, prec, text, data}. 게시글이 아니면 None. data = {imgs: [주소], poll, video, share, member}"""
    post = th.get("post") or {}
    p, share = post.get("backstagePostRenderer"), post.get("sharedPostRenderer")
    src = p or ((share or {}).get("originalPost") or {}).get("backstagePostRenderer") or {}
    top = p or share or {}
    if not re.fullmatch(r"[\w-]{10,80}", top.get("postId") or ""):
        return None
    att, data = src.get("backstageAttachment") or {}, {}
    if share:
        data["share"] = {"a": yt_text(src.get("authorText")), "x": yt_text(src.get("contentText"))}
    if "sponsorsOnlyBadge" in top:
        data["member"] = 1
    imgs = []
    for im in walk_key(att, "backstageImageRenderer"):
        th_ = ((im.get("image") or {}).get("thumbnails") or [{}])[-1].get("url") or ""
        th_ = "https:" + th_ if th_.startswith("//") else th_
        if re.match(r"https://[\w.-]+\.(ggpht|googleusercontent)\.com/", th_):
            imgs.append(th_.split("=")[0] + "=s0")  # s0 = 올린 크기 그대로 (화면용 주소는 네모로 잘리고 작음)
    if imgs:
        data["imgs"] = imgs
    if poll := next(walk_key(att, "pollRenderer"), None):
        data["poll"] = {"n": yt_text(poll.get("totalVotes")), "c": [[yt_text(c.get("text")), yt_text(c.get("votePercentage"))] for c in poll.get("choices") or []]}
    if quiz := next(walk_key(att, "quizRenderer"), None):
        data["poll"] = {"n": yt_text(quiz.get("totalVotes")), "c": [[yt_text(c.get("text")), "정답" if c.get("isCorrect") else ""] for c in quiz.get("choices") or []]}
    if v := next(walk_key(att, "videoRenderer"), None):
        if re.fullmatch(r"[\w-]{11}", v.get("videoId") or ""):
            data["video"] = {"id": v["videoId"], "title": yt_text(v.get("title"))}
    t, prec = post_when(yt_text(top.get("publishedTimeText")), now)
    return {"id": top["postId"], "t": t, "prec": prec, "text": yt_text(top.get("content") if share else top.get("contentText")), "data": data}


def post_page(d, now):
    """받은 자료 한 장 → (게시글들, 다음 장을 부르는 것 또는 None)"""
    def lists(x):
        if isinstance(x, list) and any(isinstance(i, dict) and "backstagePostThreadRenderer" in i for i in x):
            yield x
        else:
            for v in x.values() if isinstance(x, dict) else x if isinstance(x, list) else ():
                yield from lists(v)
    rows = next(lists(d), [])
    return ([p for i in rows if (p := parse_post(i.get("backstagePostThreadRenderer") or {}, now))],
            next((i["continuationItemRenderer"] for i in rows if "continuationItemRenderer" in i), None))


def post_pages(base, s):
    """채널의 게시글을 새것부터 한 장(10개)씩. 게시글이 없는 채널은 빈 장 하나. yt-dlp 는 글에 붙은 영상만 꺼내 줘서, 읽는 길만 빌려 글 · 사진을 직접 꺼냄"""
    with yt_dlp.YoutubeDL(base_opts(s, base) | {"extractor_args": {"youtube": {"lang": ["ko"]}}}) as y:
        ie = y.get_info_extractor("YoutubeTab")
        ie.initialize()  # 한국어로 달라는 설정이 첫 장에도 붙게
        page = ie._download_webpage(base + "/posts", "posts")
        d, cfg = ie.extract_yt_initial_data("posts", page), ie.extract_ytcfg("posts", page)
        tab = next((t for t in walk_key(d, "tabRenderer") if t.get("selected")), None)
        if not tab:  # 채널 쪽이 아님 (확인 화면 등) → 글이 모두 사라진 것으로 보면 안 됨
            raise yt_dlp.utils.DownloadError("게시글 쪽을 읽지 못함 (유튜브가 다른 화면을 줌)")
        if not re.search(r"/(posts|community)$", next(walk_key(tab.get("endpoint"), "url"), "")):
            yield [], True  # 게시글 탭이 없는 채널은 홈으로 보내짐
            return
        visitor = ie._extract_visitor_data(d, cfg)
        rows, more = post_page(d, time.time())
        yield rows, not more
        while more:
            time.sleep(random.uniform(2, 5))
            d = ie._extract_response("posts", query=ie._extract_continuation({"contents": [{"continuationItemRenderer": more}]}), ep="browse", ytcfg=cfg,
                                     headers=ie.generate_api_headers(ytcfg=cfg, visitor_data=visitor), check_get_keys="onResponseReceivedEndpoints")
            rows, more = post_page(d, time.time())
            yield rows, not more


def post_dir(sub):
    """게시글 사진을 둘 곳: 그 채널 폴더 아래 '게시글' """
    j = q("SELECT filepath FROM jobs WHERE sub_id=? AND status='done' AND filepath IS NOT NULL AND kind!='music' ORDER BY id DESC LIMIT 1", (sub["id"],))
    root = safe_dir(job_settings({"url": sub["url"], "sub_id": sub["id"], "opts": None})["folder"])
    if j and os.path.commonpath([root, j[0]["filepath"]]) == root:
        return os.path.join(chan_dir(j[0]["filepath"]), "게시글")
    name = yt_dlp.utils.sanitize_filename(plain_name(sub["name"])).encode()[:60].decode("utf-8", "ignore").strip()
    return os.path.join(root, name, "게시글")


IMG_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}


def post_images(sub, limit=300):
    """아직 없는 게시글 사진 받기 (실패한 것 · 지워진 것은 다음 확인 때 다시) → 받은 장수"""
    n, bad, home = 0, 0, None
    for p in q("SELECT id, t, prec, data FROM posts WHERE ch=? AND data LIKE '%\"imgs\"%' ORDER BY ord DESC", (channel_base(sub["url"]),)):
        d = json.loads(p["data"])
        files = (d.get("files") or []) + [None] * len(d["imgs"])
        for i, u in enumerate(d["imgs"]):
            if n + bad >= limit or bad >= 10:  # 열 장을 못 받으면 그만 (인터넷 · 막힘) — 다음 확인에 이어서
                return n
            if files[i] and os.path.isfile(files[i]):
                continue
            try:
                home = home or post_dir(sub)
                os.makedirs(home, exist_ok=True)
                with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as r_:
                    ext = IMG_EXT.get(r_.headers.get_content_type())
                    body = r_.read((40 << 20) + 1)
                if not ext or not body or len(body) > 40 << 20:
                    raise ValueError("그림이 아니거나 너무 큼")
                out = os.path.join(home, time.strftime(("%Y-%m-%d", "%Y-%m", "%Y")[p["prec"]], time.localtime(p["t"])) + f" [{p['id']}]-{i + 1}{ext}")
                with open(out + ".tmp", "wb") as f:
                    f.write(body)
                os.replace(out + ".tmp", out)
                files[i], n = out, n + 1
                q("UPDATE posts SET data=json_set(data, '$.files', json(?)) WHERE id=?", (json.dumps(files[:len(d["imgs"])], ensure_ascii=False), p["id"]))
            except (OSError, ValueError) as e:
                bad += getattr(e, "code", 0) not in (404, 410)  # 원본이 지워진 사진은 세지 않음 (열 장이 쌓이면 그 아래 사진을 영영 못 받음)
                note(f"게시글 사진 받기 실패: {p['id']} — {str(e)[:100]}")
            time.sleep(random.uniform(0.3, 1))
    return n


def save_posts(ch, rows, end):
    """새것부터 이어서 읽은 게시글들 → DB. 읽은 범위 안에 있어야 할 글이 없으면 '원본 사라짐'. end = 맨 끝까지 읽음 → (새 글 수, 사라진 글 수)"""
    now, old = time.time(), {r["id"]: r for r in q("SELECT * FROM posts WHERE ch=?", (ch,))}
    rows = list({p["id"]: p for p in rows}.values())
    ords, new = [old[p["id"]]["ord"] if p["id"] in old else None for p in rows], 0
    for i in range(len(rows) - 1, -1, -1):  # 아래(옛 글)부터: 새 글의 차례는 바로 아래 글과 위 글 사이
        if ords[i] is None:
            lo = ords[i + 1] if i + 1 < len(rows) else None
            hi = next((o for o in reversed(ords[:i]) if o is not None), None)
            ords[i] = ((lo + hi) / 2 if hi > lo else lo + 1e-6) if lo is not None and hi is not None else lo + 1 if lo is not None else hi - 1 if hi is not None else 0.0
    for p, o in zip(rows, ords):
        was = old.get(p["id"])
        if not was:
            new += 1
            q("INSERT INTO posts(id, ch, ord, t, prec, text, data, seen) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET ch=excluded.ch, ord=excluded.ord, gone=NULL",  # 같은 채널을 다른 꼴의 주소로 다시 구독함 → 받아 둔 글을 이 주소로
              (p["id"], ch, o, p["t"], p["prec"], p["text"], json.dumps(p["data"], ensure_ascii=False), now))
            continue
        d = json.loads(was["data"])
        keep = {k: d[k] for k in ("files", "edits", "imgs") if k in d}  # 사진은 처음 것 그대로 (받아 둔 파일과 짝)
        if p["text"] != was["text"]:  # 올린 사람이 고침 → 고치기 전 글도 남김
            keep["edits"] = (d.get("edits") or []) + [{"t": now, "x": was["text"]}]
        q("UPDATE posts SET text=?, data=?, gone=NULL WHERE id=?", (p["text"], json.dumps(p["data"] | keep, ensure_ascii=False), p["id"]))
    got = {p["id"] for p in rows}
    end = end and len(rows) < 200  # 유튜브는 최근 200개까지만 내주고 끝이라고 함 → 그 아래 글은 있는지 알 수 없음
    span_ = [r for r in old.values() if rows and (end or r["ord"] > min(ords))]
    lost = [r["id"] for r in span_ if r["id"] not in got and not r["gone"] and not json.loads(r["data"]).get("member")]  # 멤버십 글은 로그인이 풀려도 안 보임
    if len(lost) > max(5, len(span_) / 2):  # 한꺼번에 많이 없어짐 = 잘못 읽은 것일 수 있음 → 표시하지 않음
        note(f"게시글 {len(lost)}개가 한꺼번에 안 보임 → '원본 사라짐'으로 표시하지 않음: {ch}")
        lost = []
    for i in lost:
        q("UPDATE posts SET gone=? WHERE id=?", (now, i))
    return new, len(lost)


def posts_check(sub, s, full=False):
    """구독 하나의 게시글: 아는 글이 나올 때까지 새것부터 읽음. 처음에는 옛 글까지 끝까지. full = 다 아는 글이어도 끝까지 (옛 글이 지워지거나 고쳐졌는지)"""
    ch, rows, end = channel_base(sub["url"]), [], False
    known = {r["id"] for r in q("SELECT id FROM posts WHERE ch=?", (ch,))} if sub["posts_all"] else set()
    err = None
    try:
        for page, end in post_pages(ch, s):
            rows += page
            POST_NOW["n"] = len(rows)
            if not full and any(p["id"] in known for p in page) or len(rows) >= 5000:
                break
    except Exception as e:  # 읽다 끊겨도 읽은 데까지는 담음 (다음 확인에 다시)
        err, end = e, False
    if err and known and not any(p["id"] in known for p in rows):
        rows = []  # 아는 글까지 이어 읽지 못함 → 담지 않고 다음 확인에 처음부터 (윗부분만 담으면 다음엔 거기서 멈춰 그 아래 글이 영영 빠짐)
    new, lost = save_posts(ch, rows, end)
    if end:
        q("UPDATE subs SET posts_all=1, posts_full=? WHERE id=?", (time.time(), sub["id"]))
    POST_NOW["step"] = "사진"
    pics = post_images(sub)
    log(f"게시글 확인: {sub['name']} — 새 글 {new}개 · 사진 {pics}장" + (f" · 원본 사라짐 {lost}개" if lost else ""))
    if err:
        raise err


FULL_TRY = {}  # 옛 글까지 읽기 시작한 때 (구독 id → 시각)


def posts_due():
    """게시글을 켠 유튜브 구독 가운데 읽은 지 12시간이 넘은 것을 차례로 → 읽은 구독 수. 유튜브가 막는 중이면 쉼"""
    n, s, full = 0, settings(), False
    for sub in q("SELECT * FROM subs WHERE enabled=1 AND kinds LIKE '%posts%' ORDER BY COALESCE(posts_at, 0)"):
        if paused() or s["hold"] == "1" or STATE.get("disk_low"):  # 유튜브 쉬는 중 · 받기 멈춤 · 공간 부족
            break
        if not channel_base(sub["url"]) or time.time() - (sub["posts_at"] or 0) <= 43200:
            continue
        POST_NOW.update(sub=sub["id"], step="글", n=0)
        POST_ERR.pop(sub["id"], None)
        try:
            old = not full and sub["posts_all"] and time.time() - max((sub["posts_full"] or 0) + 27 * 86400, FULL_TRY.get(sub["id"], 0)) > 3 * 86400
            if old:  # 한 달에 한 번 옛 글까지. 한 바퀴(12시간)에 구독 하나씩만 → 유튜브에 한꺼번에 묻지 않게. 읽다 실패하면 사흘 뒤에 다시
                full, FULL_TRY[sub["id"]] = True, time.time()
            posts_check(sub, s, bool(old))
        except Exception as e:
            POST_ERR[sub["id"]] = str(e)[:150]
            log(f"게시글 확인 실패: {sub['name']} — {str(e)[:150]}")
            if BOT_RE.search(str(e)):
                cooldown(str(e))
        finally:
            POST_NOW.clear()
        q("UPDATE subs SET posts_at=? WHERE id=?", (time.time(), sub["id"]))
        n += 1
        time.sleep(random.uniform(5, 15))  # 채널 사이 대기
    return n


def posts_state():
    """게시글을 켠 구독마다 어디까지 받았는지 → [{sub, name, n: 글, pics: 사진, have: 받은 사진, now: 하는 중이면 {step, n}, err, next: 다음 확인(0 = 곧)}]"""
    subs_ = [r for r in q("SELECT id, name, url, posts_at, posts_all, posts_full FROM subs WHERE enabled=1 AND kinds LIKE '%posts%' ORDER BY name") if channel_base(r["url"])]
    got = {r["ch"]: r for r in q("""SELECT ch, COUNT(*) n, SUM(COALESCE(json_array_length(data, '$.imgs'), 0)) pics,
        SUM((SELECT COUNT(*) FROM json_each(data, '$.files') f WHERE f.value IS NOT NULL)) have FROM posts GROUP BY ch""")} if subs_ else {}
    now, out = dict(POST_NOW), []
    for r in subs_:
        g = got.get(channel_base(r["url"])) or {"n": 0, "pics": 0, "have": 0}
        out.append({"sub": r["id"], "name": r["name"], "n": g["n"], "pics": g["pics"], "have": g["have"], "err": POST_ERR.get(r["id"]),
                    "now": {"step": now["step"], "n": now["n"]} if now.get("sub") == r["id"] else None, "next": r["posts_at"] + 43200 if r["posts_at"] else 0, "full": r["posts_full"] if r["posts_all"] else None})
    return out


def chan_page(d, about):
    """채널 쪽(ytInitialData)과 '정보' 창의 답 → {desc, links, handle, subs, videos, views, joined, country, img | clip: [영상 ID, 시작, 끝]}.
    움직이는 배너는 그 채널 영상 하나의 한 구간(30초)을 되풀이해 트는 것 — 그림 배너와 달리 따로 있는 파일이 아님"""
    meta = next(walk_key(d.get("metadata"), "channelMetadataRenderer"), None)
    if not meta:  # 확인 화면 등 → 배너 · 설명을 지운 것으로 보면 안 됨
        raise yt_dlp.utils.DownloadError("채널 쪽을 읽지 못함 (유튜브가 다른 화면을 줌)")
    head, a = d.get("header"), next(walk_key(about, "aboutChannelViewModel"), {})
    say = lambda x: (x.get("content") if isinstance(x, dict) else x) or ""
    links = []
    for v in walk_key(a.get("links"), "channelExternalLinkViewModel"):
        u = next((x for x in walk_key(v.get("link"), "url") if x.startswith("http")), "")
        if "/redirect?" in u:
            u = urllib.parse.parse_qs(urllib.parse.urlsplit(u).query).get("q", [""])[0]
        if re.match(r"https?://", u):
            links.append({"name": say(v.get("title"))[:100], "url": u[:500]})
    out = {"desc": (meta.get("description") or "").strip(), "links": links[:30] if a else None,  # None = '정보' 창을 못 읽음
           "handle": (re.search(r"/(@[^/?]+)", urllib.parse.unquote(meta.get("vanityChannelUrl") or "")) or [None, ""])[1],
           "subs": say(a.get("subscriberCountText")), "videos": say(a.get("videoCountText")), "views": say(a.get("viewCountText")),
           "joined": say(a.get("joinedDateText")), "country": say(a.get("country"))}
    vid = next(walk_key(next(walk_key(head, "videoBannerViewModel"), None), "watchEndpoint"), {})
    cut = next(walk_key(vid, "clipConfig"), {})
    if re.fullmatch(r"[\w-]{11}", vid.get("videoId") or ""):
        at = float(cut.get("startTimeMs") or 0) / 1000
        out["clip"] = [vid["videoId"], at, min(max(float(cut.get("endTimeMs") or 0) / 1000, at + 5), at + 60)]
    img = max((x for v in walk_key(head, "imageBannerViewModel") for l in walk_key(v, "sources") for x in l if str(x.get("url")).startswith("https://")), key=lambda x: x.get("width") or 0, default=None)
    if img and "clip" not in out:
        out["img"] = img["url"]
    return out


def chan_read(sub, s):
    """구독한 채널의 배너 · 설명 · 링크를 읽음 (유튜브: 채널 쪽 + '정보' 창 두 번 물음 · 치지직: 설명만)"""
    if m := CHZZK_CH_RE.match(sub["url"].strip()):
        c = chzzk_channel(m.group(1))
        return {"desc": (c.get("channelDescription") or "").strip(), "links": []}
    base = channel_base(sub["url"])
    with yt_dlp.YoutubeDL(base_opts(s, base) | {"extractor_args": {"youtube": {"lang": ["ko"]}}}) as y:
        ie = y.get_info_extractor("YoutubeTab")
        ie.initialize()
        page = ie._download_webpage(base, "channel")
        d, cfg = ie.extract_yt_initial_data("channel", page), ie.extract_ytcfg("channel", page)
        about, more = {}, next((c for p in walk_key(d.get("header"), "engagementPanel") for c in walk_key(p, "continuationItemRenderer")), None)
        if more:  # 링크 · 가입일은 '정보' 창을 열 때 따로 줌
            time.sleep(random.uniform(1, 3))
            about = ie._extract_response("channel", query=ie._extract_continuation({"contents": [{"continuationItemRenderer": more}]}), ep="browse", ytcfg=cfg,
                                         headers=ie.generate_api_headers(ytcfg=cfg, visitor_data=ie._extract_visitor_data(d, cfg)))
    return chan_page(d, about)


def chan_file(cid, ext):
    return extra(f"channel-{int(cid)}", ext)  # 받는 폴더에 두면 Plex · 저장 폴더 읽기가 영상으로 봄. 여기 것은 사본도 저절로 생김


def chan_media(cid, d, s):
    """배너 파일 만들기 (이미 있으면 그대로). 움직이는 배너는 받아 둔 영상이 있으면 그 파일에서 잘라 만들고, 없을 때만 유튜브에서 그 구간만 받음"""
    jpg, mp4 = chan_file(cid, "jpg"), chan_file(cid, "mp4")
    os.makedirs(EXTRA, exist_ok=True)
    run = lambda *a: subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *a], timeout=900, capture_output=True, check=True)
    if d.get("clip") and not os.path.isfile(mp4):
        v, a, b = d["clip"]
        have = [r["filepath"] for r in q("SELECT filepath FROM jobs WHERE video_id=? AND status='done' AND filepath IS NOT NULL", (v,)) if os.path.isfile(r["filepath"])]
        with tempfile.TemporaryDirectory(dir=EXTRA, prefix="clip-") as td:  # 컨테이너 안 /tmp 는 좁음 · 꺼져서 남으면 켤 때 치움
            src, at = have and have[0], a
            if not src:
                with yt_dlp.YoutubeDL(base_opts(s, "https://www.youtube.com/") | {"format": "bv*[height<=1080][vcodec^=avc1]/bv*[height<=1080]/b", "outtmpl": os.path.join(td, "v.%(ext)s"),
                                      "download_ranges": yt_dlp.utils.download_range_func(None, [(a, b)]), "external_downloader_args": {"ffmpeg_i": ["-rw_timeout", "30000000"]}}) as y:
                    y.download([f"https://www.youtube.com/watch?v={v}"])
                src, at = next(iter(glob.glob(os.path.join(td, "v.*"))), None), 0
                if not src:
                    raise OSError("배너로 쓰는 영상을 받지 못함")
            run("-ss", str(at), "-t", str(b - a), "-i", src, "-an", "-sn", "-vf", "scale='min(1920,iw)':-2", "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-f", "mp4", mp4 + ".tmp")
            os.replace(mp4 + ".tmp", mp4)
    if (d.get("clip") or d.get("img")) and not os.path.isfile(jpg):
        if d.get("clip"):
            run("-i", mp4, "-frames:v", "1", "-q:v", "2", "-f", "image2", jpg + ".tmp")
        else:
            with urllib.request.urlopen(urllib.request.Request(d["img"], headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as r_:
                body = r_.read((20 << 20) + 1)
                if r_.headers.get_content_type() not in IMG_EXT or not body or len(body) > 20 << 20:
                    raise ValueError("그림이 아니거나 너무 큼")
            with open(jpg + ".tmp", "wb") as f:
                f.write(body)
        os.replace(jpg + ".tmp", jpg)


def chan_key(d):  # 바뀌었는지 볼 것 (구독자 수처럼 늘 바뀌는 것은 빼고)
    return [d.get("desc"), d.get("links"), d.get("clip"), (d.get("img") or "").split("=")[0]]


def chan_check(sub, s):
    """배너 · 설명 · 링크가 바뀌었으면 한 줄 더 (전 것은 그대로 남김), 아니면 구독자 수 같은 것만 새로 적음"""
    ch, d = channel_base(sub["url"]) or sub["url"], chan_read(sub, s)
    was = (q("SELECT id, data FROM chans WHERE ch=? ORDER BY id DESC LIMIT 1", (ch,)) or [None])[0]
    if d["links"] is None:  # '정보' 창만 못 읽음 → 링크를 지운 것으로 보지 않고 전에 읽은 것을 씀
        d |= {k: (json.loads(was["data"]) if was else {}).get(k) or ([] if k == "links" else "") for k in ("links", "subs", "videos", "views", "joined", "country")}
    if was and chan_key(json.loads(was["data"])) == json.loads(json.dumps(chan_key(d))):
        cid = was["id"]
        q("UPDATE chans SET data=? WHERE id=?", (json.dumps(d, ensure_ascii=False), cid))
    else:
        cid = q("INSERT INTO chans(ch, t, data) VALUES(?,?,?) RETURNING id", (ch, time.time(), json.dumps(d, ensure_ascii=False)))[0]["id"]
        for ext in ("jpg", "mp4"):
            rm(chan_file(cid, ext))
        log(f"채널 배너 · 설명 저장: {sub['name']}" + (" (바뀜 — 전 것도 남김)" if was else ""))
    chan_media(cid, d, s)


def chans_due():
    """배너 · 설명을 읽은 지 사흘이 넘은 구독을 차례로 → 읽은 수. 실패해도 사흘 뒤에 다시 (꾸밈이라 급하지 않음)"""
    n, s = 0, settings()
    for sub in q("SELECT * FROM subs WHERE enabled=1 ORDER BY COALESCE(chan_at, 0)"):
        yt = channel_base(sub["url"])
        if s["hold"] == "1" or STATE.get("disk_low"):
            break
        if not (yt and not paused() or CHZZK_CH_RE.match(sub["url"].strip())) or time.time() - (sub["chan_at"] or 0) <= 259200:
            continue
        try:
            chan_check(sub, s)
        except Exception as e:
            log(f"채널 배너 · 설명 읽기 실패: {sub['name']} — {str(e)[:150]}")
            if yt and BOT_RE.search(str(e)):
                cooldown(str(e))
        q("UPDATE subs SET chan_at=? WHERE id=?", (time.time(), sub["id"]))
        n += 1
        time.sleep(random.uniform(5, 15))
    return n


def music_step():
    place_songs()
    music_due()
    chans_due()
    posts_due()  # 맨 뒤에: 처음 켠 날은 옛 글이 많아 오래 걸림
    MUSIC_WAKE.wait(600)
    MUSIC_WAKE.clear()


def scheduler():
    forever("구독 확인", scheduler_step)


def twin_entry(e):
    """방송 → 그 방송의 예비 녹화 작업 (주소 끝 ?b · ID 끝 -b · 제목 끝 (예비))"""
    return e | {"id": e["id"] + "-b", "url": e["url"] + TWIN, "title": f"{(e.get('title') or '').strip()} (예비)"}


def twin_title(job, title):
    """예비 녹화의 제목은 끝에 '(예비)' — 녹화가 끝나면 방송 제목으로 다시 적는데, 그때 빠지면 본 녹화와 구별이 안 됨"""
    return f"{title.strip()} (예비)" if title and job["url"].endswith(TWIN) and not title.strip().endswith("(예비)") else title


def recording(cid, sfx=""):
    """이 채널을 녹화 중(대기 포함)이거나 방금(1분 안) 녹화가 끝나 이어서 녹화할 참이면 True → 새 녹화를 또 만들지 않음.
    예전엔 방송 중 제목을 바꾸는 등으로 방송 ID 가 바뀌면 같은 방송을 새 녹화(새 폴더)로 또 받았음"""
    url = f"https://chzzk.naver.com/live/{cid}{sfx}"  # sfx = TWIN 이면 예비 녹화 쪽
    return REC_END.get(url, 0) > time.time() - 60 or any(r["id"] not in REC_OVER for r in q(  # 저장만 하는 중인 녹화는 빼고
        "SELECT id FROM jobs WHERE url=? AND live=1 AND status IN ('queued','downloading')", (url,)))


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


def progress_step(now=None):
    """도커 로그에 경과를 남김: 받는 중인 영상은 1분마다, 녹화는 5분마다, 전체 현황은 10분마다"""
    now, mb = now or time.time(), lambda n: f"{(n or 0) / 1e6:,.0f}MB"
    seen = STATE.setdefault("noted", {})
    for r in q("SELECT id, title, live FROM jobs WHERE status='downloading'"):
        st = LIVE.get(r["id"])
        if not st or now - seen.setdefault(r["id"], now) < (300 if r["live"] else 60):  # 1분 안에 끝나는 영상은 시작 · 완료 줄로 충분
            continue
        seen[r["id"]] = now
        rate_ = f" · {st['speed'] / 1e6:.1f}MB/s" if st.get("speed") else ""
        if st.get("status") == "recording":
            note(f"녹화 중 #{r['id']}: {hms(st.get('rec') or 0)} 담김 / 지난 시간 {hms(st.get('wall') or 0)} · 빈 곳 {st.get('lost') or 0}초 · {mb(st.get('bytes'))}{rate_} — {r['title']}")
        else:
            note(f"{st.get('post') or st.get('step') or ('mp4 로 저장 중' if st.get('status') == 'saving' else '받는 중')} #{r['id']}: {st.get('progress') or 0:.0f}%"
                 f" · {mb(st.get('bytes'))}{' / ' + mb(st['total']) if st.get('total') else ''}{rate_}{' · 남은 시간 ' + hms(st['eta']) if st.get('eta') else ''} — {r['title']}")
    if now - STATE.get("noted_all", 0) >= 600:
        STATE["noted_all"] = now
        STATE["noted"] = {k: v for k, v in seen.items() if k in LIVE}
        s, n = settings(), {r["k"]: r["n"] for r in q("SELECT CASE WHEN status='downloading' AND live=1 THEN 'rec' ELSE status END k, COUNT(*) n FROM jobs GROUP BY k")}
        try:
            free = f"{free_space(safe_dir(s['folder']))[1] / 1e9:,.1f}GB"
        except (OSError, ValueError):
            free = "모름"
        why = ("받기 멈춤" if s["hold"] == "1" else f"유튜브 쉬는 중 ({(STATE['paused_until'] - now) / 60:.0f}분 남음)" if paused() else "공간 부족" if STATE.get("disk_low")
               else "저장 폴더를 읽는 중" if scan_pending() else "녹화가 밀려 양보 중" if yielding() else "")
        note(f"현황: 녹화 {n.get('rec', 0)} · 받는 중 {n.get('downloading', 0)} · 대기 {n.get('queued', 0)} · 완료 {n.get('done', 0):,} · 문제 {n.get('error', 0)}"
             f" · 유튜브 24시간 {done_today()}/{s['daily_limit']} · 남은 공간 {free} · 켜진 지 {(now - STARTED) / 3600:.1f}시간" + (f" · {why}" if why else ""))
    time.sleep(15)


def boot_notes():
    """켤 때 도커 로그에: 무엇이 어떤 설정으로 도는지 (문제가 생겼을 때 로그만 보고 알 수 있게). 비밀번호 · 쿠키 내용은 적지 않음"""
    s, n = settings(), {r["status"]: r["n"] for r in q("SELECT status, COUNT(*) n FROM jobs GROUP BY status")}
    note(f"치튜브 {APP_VERSION} · yt-dlp {VERSIONS.get('yt-dlp')} · {VERSIONS.get('ffmpeg')} · {VERSIONS.get('deno')} · 파이썬 {sys.version.split()[0]} · 시간대 {time.strftime('%Z')}")
    note(f"목록: 완료 {n.get('done', 0):,} · 대기 {n.get('queued', 0):,} · 문제 {n.get('error', 0)} · 구독 {q('SELECT COUNT(*) n FROM subs WHERE enabled=1')[0]['n']}개 켜짐")
    note(f"로그인: 유튜브 {'있음' if cookie_file('https://www.youtube.com/') else '없음'} · 치지직 {'있음' if cookie_file('https://chzzk.naver.com/') else '없음'} · 화면 비밀번호 {'있음' if PASSWORD else '없음'}")
    note("설정: " + " · ".join(f"{k}={v}" for k, v in s.items() if v != ""))
    for k in dict.fromkeys((s["folder"], s["youtube_folder"], s["chzzk_folder"], s["music_folder"])):
        try:
            if k:
                note(f"저장 폴더 {k}: 남은 공간 {free_space(safe_dir(k))[1] / 1e9:,.1f}GB")
        except (OSError, ValueError) as e:
            note(f"저장 폴더 {k}: 확인하지 못함 — {e}")


WATCH_ERR = set()  # 방송 확인이 실패하고 있는 치지직 구독


def chzzk_watch_step():
    """구독한 치지직 채널(생방송 체크)의 방송 시작을 10초마다 확인 → 바로 녹화.
    방송 상태 API 하나만 부르는 가벼운 요청이라 유튜브 같은 차단 걱정 없음"""
    for sub in q("SELECT id, url, name, kinds FROM subs WHERE enabled=1 AND url LIKE '%chzzk.naver.com%' AND kinds LIKE '%streams%'"):
        try:  # 채널 하나의 확인이 실패해도(없어진 채널 404 · 잠깐 끊긴 네트워크) 나머지 채널은 계속 감시
            # (예전엔 여기서 멈추고 30초 뒤 처음부터 다시 → 목록에서 그 채널 뒤에 있는 채널은 방송을 시작해도 녹화가 안 됐음)
            if m := CHZZK_CH_RE.match(sub["url"].strip()):
                # 본 녹화 · (켠 구독은) 예비 녹화 가운데 지금 녹화 중이 아닌 것만. 방송 상태는 한 번만 물음
                need = [x for x in ("", TWIN)[:1 + ("twin" in (sub["kinds"] or "").split(","))] if not recording(m.group(1), x)]
                live = chzzk_live(m.group(1)) if need else []
                if "" in need and add_entries(live, "streams", sub["id"]):
                    log(f"치지직 방송 시작 → 녹화: {sub['name']}")
                if TWIN in need and add_entries([twin_entry(e) for e in live], "streams", sub["id"]):  # 같은 방송을 따로 한 번 더
                    log(f"치지직 방송 시작 → 예비 녹화도: {sub['name']}")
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
        if not STATE.get("auditing") and (STATE.pop("audit_now", False) or audit_due(audit_hours(s), last)):
            audit_start(s)
        if time.time() - STATE.get("hourly", 0) > 3600 and not STATE.get("hourly_on"):
            STATE.update(hourly=time.time(), hourly_on=True)
            threading.Thread(target=hourly, daemon=True, name="뒷정리").start()
        for sub in q("SELECT * FROM subs WHERE enabled=1 ORDER BY last_checked"):
            if (paused() or STATE.get("audit_subs")) and platform_of(sub["url"]) == "youtube":  # 유튜브 차단 중 · 점검이 채널 목록을 견주는 중엔 유튜브 구독만 쉼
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
            v[name] = subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.split("\n")[0].split(" Copyright")[0][:60]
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
    repair_db()
    try:  # 녹화를 이어서 시작하기 전에 (새 채팅은 되살린 파일 뒤에 이어 적힘)
        mirror_extra(back=True)
    except OSError as e:
        log(f"채팅 · 댓글 되살리기 실패: {str(e)[:150]}")
    init_db()
    tidy = []  # 녹화는 끝나고 mp4 로 저장하던 중 재시작됨 → 다시 저장
    resume_live = []  # 재시작으로 끊긴 녹화 → 이어서 녹화할 것
    for j in q("SELECT id, video_id, opts FROM jobs WHERE video_id LIKE 'selftest-%'"):  # 시험 녹화 도중 재시작됨 → 흔적 정리
        selftest_clean(j)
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
    STATE["scan_wait"] = time.time() + 600  # 켠 뒤 첫 '저장 폴더 읽기'가 끝날 때까지 새 받기를 기다림 (scan_pending)
    # ↑ 일꾼을 띄우기 전에 걸어 둠 — 예전엔 일꾼이 먼저 떠서, 이 줄에 오기 전에 대기 영상 몇 개를 받기 시작했음
    for i in range(MAX_PARALLEL * 2):  # 스레드는 공용, 플랫폼별 개수는 claim 에서 제한
        start(f"다운로드 {i + 1}", worker, i)
    for i in range(MAX_PARALLEL * 2):  # 유튜브·치지직 최대치만큼. 실제 개수는 claim 에서 설정값으로 제한
        start(f"라이브 녹화 {i + 1}", worker, i, 1)
    start("구독 확인", scheduler)
    start("치지직 방송 감시", forever, "치지직 방송 감시", chzzk_watch_step)
    start("작업 감시", forever, "작업 감시", watchdog_step)
    start("경과 기록", forever, "경과 기록", progress_step)
    start("발표곡 확인", forever, "발표곡 확인", music_step)
    start("받아쓰기", forever, "받아쓰기", speech_step)
    prune_logs()
    for jid in tidy:
        threading.Thread(target=finish_resumed, args=(jid,), daemon=True).start()
    for j in resume_live:  # 방송이 아직이면 새 조각으로 (방송 확인이 느릴 수 있어 뒤에서) + 끊긴 조각은 mp4 로 정리
        threading.Thread(target=continue_live, args=(j,), daemon=True).start()
        threading.Thread(target=finish_resumed, args=(j["id"],), daemon=True).start()
    for j in waiting_live({j["id"] for j in resume_live}):  # 이어서 녹화할지 확인하던 중에 꺼졌던 녹화 (인터넷을 기다리던 중 등)
        threading.Thread(target=continue_live, args=(j,), daemon=True).start()
    threading.Thread(target=backfill_nfo, daemon=True).start()
    log("시작됨")
    boot_notes()
    yield
    # 종료(컨테이너 중지 · 서버 재부팅): 녹화 중인 ffmpeg 를 정상 종료('q') → 녹화분이 깔끔하게 저장되고 빨리 끝남
    # (다음 시작 때 녹화분 보존 → 방송이 이어지면 새 조각으로). 예전엔 Docker 가 강제로 끝낼 때까지 기다렸음
    for r in q("SELECT video_id FROM jobs WHERE status='downloading' AND live=1"):
        stop_recording(r["video_id"])
    for name, f in (("목록 자동 백업", lambda: backup_db(force=True)), ("채팅 · 댓글 백업", mirror_extra)):
        try:
            f()
        except Exception as e:
            log(f"{name} 실패: {str(e)[:150]}")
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


def auth_cookie(pw):
    """로그인하면 주는 쿠키 값: 서버만 아는 열쇠(config/auth.key · 처음 한 번 만듦)와 비밀번호로 만듦.
    예전엔 비밀번호만으로 계산되는 값이라, 쿠키를 지어내 넣어 보는 것으로 비밀번호를 늦춤 없이 맞혀 볼 수 있었음 (맞는 쿠키는 줄을 서지 않고 바로 통과하므로).
    비밀번호를 바꾸거나 이 파일이 없어지면 로그인을 한 번 다시 함"""
    p, key = os.path.join(CONFIG, "auth.key"), b""
    try:
        with open(p, "rb") as f:
            key = f.read()
    except OSError:
        pass
    if len(key) < 32:
        key = os.urandom(32)
        try:  # 못 쓰면(권한 등) 이번 실행 동안만 씀 — 다시 켜면 로그인을 다시 함
            os.makedirs(CONFIG, exist_ok=True)
            with os.fdopen(os.open(p + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
                f.write(key)
            os.replace(p + ".tmp", p)
        except OSError:
            pass
    return "chitube=" + hmac.new(key, pw.encode(), hashlib.sha256).hexdigest()


AUTH_COOKIE = auth_cookie(PASSWORD)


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


def authed(h, basic=True):
    """비밀번호를 정했으면(CHITUBE_PASSWORD) 맞는 비밀번호(브라우저 기본 로그인 창, 아이디는 아무거나)나 그 뒤에 받은 쿠키가 있어야"""
    if not PASSWORD:
        return True
    same = lambda a, b: hmac.compare_digest(a.encode(), b.encode())
    if any(same(c.strip(), AUTH_COOKIE) for c in h.get("cookie", "").split(";")):
        return True
    if not basic:  # 쿠키만 볼 때 (비밀번호 확인은 Guard 가 한 줄로 세워서)
        return False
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
        deny, t0 = None, time.time()
        # 로그에 남길 접속 정보. 줄바꿈이 든 주소로 가짜 로그 줄을 만들지 못하게 제어 문자는 ? 로
        clean = lambda x: re.sub(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]", "?", str(x))[:200]
        method, path = scope.get("method", "WS"), clean(scope.get("path"))
        ip = clean((scope.get("client") or ("?",))[0]) + (f" (프록시가 알린 주소 {clean(h['x-forwarded-for'])[:60]})" if h.get("x-forwarded-for") else "")
        if scope.get("path") == "/api/health" and (scope.get("client") or ("",))[0] in ("127.0.0.1", "::1"):
            return await self.app(scope, receive, send)  # 멈춤 지킴이(같은 컨테이너)의 확인은 비밀번호 없이
        if scope.get("path") in ("/icon.png", "/app.webmanifest") and method in ("GET", "HEAD"):
            return await self.app(scope, receive, send)  # 홈 화면 아이콘: 휴대폰이 비밀번호 없이 따로 받아 감 (그림과 이름뿐)
        ok = authed(h, basic=False)  # 로그인한 브라우저(맞는 쿠키)는 바로
        if not ok and (h.get("authorization") or "chitube=" in h.get("cookie", "")):
            # 비밀번호나 지어낸 쿠키를 넣어 본 요청은 맞든 틀리든 한 줄로 서서 확인하고, 틀리면 1초 뒤에 답함 → 아무리 많이 동시에 넣어 봐도 1초에 하나.
            # 예전엔 맞는 답은 줄을 서지 않고 바로 나갔고(동시에 넣으면 그대로 뚫림), 쿠키로 넣어 보는 것은 아예 늦추지 않았음
            async with AUTH_SLOW:
                ok = authed(h)
                if not ok:
                    note(f"비밀번호가 맞지 않음: {method} {path} · {ip}")
                    await asyncio.sleep(1)
        if not ok:
            deny = (401, "비밀번호가 필요합니다")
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
                # 내가 누른 것(GET 이 아닌 요청) · 실패 · 3초 넘게 걸린 답만. 화면이 2초마다 묻는 것까지 남기면 볼 것이 묻힘 (uvicorn 의 접속 기록은 그래서 끔)
                ms, code = (time.time() - t0) * 1000, m["status"]
                if (method not in ("GET", "HEAD") and not path.endswith("/pos")) or (code >= 400 and not path.endswith("/thumb") and code != 416) or ms > 3000 or path == "/":
                    note(f"{'화면을 엶' if path == '/' else '화면에서 한 일' if method not in ('GET', 'HEAD') else '실패한 요청' if code >= 400 else '느린 답'}: {method} {path} → {code} ({ms:.0f}ms) · {ip}")
                m["headers"] = [*m.get("headers", []), (b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"SAMEORIGIN"),
                                (b"referrer-policy", b"same-origin"),  # 썸네일을 받아 올 때 내 서버 주소가 밖으로 안 나가게
                                *([(b"set-cookie", (AUTH_COOKIE + "; Path=/; HttpOnly; SameSite=Strict; Max-Age=31536000").encode())] if PASSWORD else [])]
            await send(m)
        await self.app(scope, receive, send if ws else out)


app.add_middleware(Guard)
# 화면: 내 서버 것만 실행 · 연결 (혹시 제목 등에 섞인 코드가 실행돼도 밖으로 못 내보내게). 썸네일만 밖(https)에서
CSP = ("default-src 'self'; img-src 'self' data: https:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; "
       "script-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'")


@app.get("/api/health")
async def health():
    """살아 있는지. 디스크 · DB 를 건드리지 않고 바로 답함 — 답이 없으면 프로그램이 통째로 멈춘 것 (guard.py 가 다시 켬)"""
    return {"ok": True, "t": time.time()}


class Opts(BaseModel):
    max_height: str = ""
    folder: str = ""
    kinds: str = ""
    interval_min: str = ""
    title_inc: str = ""  # 구독 필터 (쉼표 구분)
    title_exc: str = ""
    min_min: str = ""    # 최소 길이(분)
    music_names: str = ""  # 발표곡을 찾을 때 쓸 가수 이름 (쉼표로 여러 개, 비우면 채널 이름)
    whole: bool = False    # 채널 전체 받기 (False = 구독한 뒤 올라온 영상과 생방송만)


class Url(Opts):
    url: str
    backfill: bool = False  # whole 의 예전 이름
    force: bool = False     # 유튜브 봇 감지로 쉬는 중이어도 불이익을 확인하고 받기 (일시정지도 풀림)


@app.get("/")
def index():
    # no-cache: 업데이트 후에도 브라우저가 예전 화면을 보여 주지 않게 (매번 바뀌었는지 확인)
    return FileResponse(os.path.join(os.path.dirname(__file__), "index.html"), headers={"Cache-Control": "no-cache", "Content-Security-Policy": CSP})


@app.get("/icon.png")
def icon():
    return FileResponse(os.path.join(os.path.dirname(__file__), "icon.png"), headers={"Cache-Control": "public, max-age=604800"})


@app.get("/app.webmanifest")
def webmanifest():
    """휴대폰 홈 화면에 추가할 때의 이름 · 그림. minimal-ui = 뒤로 가기가 있는 창 (주소 줄 없는 창으로 열면 저장 · 원본 페이지에서 돌아올 길이 없음)"""
    return Response(json.dumps({"name": "치튜브", "short_name": "치튜브", "start_url": "/", "display": "minimal-ui", "background_color": "#f5f6f9", "theme_color": "#f5f6f9",
                                "icons": [{"src": "/icon.png", "sizes": "512x512", "type": "image/png", "purpose": p} for p in ("any", "maskable")]}, ensure_ascii=False), media_type="application/manifest+json")


JOB_FILTERS = {"active": "status='downloading'", "queued": "status='queued'", "done": "status='done'",
               "error": "status IN ('error','cancelled')"}  # 화면 상태 필터 (진행 중 / 대기 / 완료 / 오류·취소)


# 화면의 묶음 보기 (홈 · 스트리머 페이지 · 달력 · 사라진 영상). 날짜는 올라온 날(생방송 녹화는 방송한 날) 'YYYYMMDD'
# 직접 녹화한 방송은 녹화를 시작한 시각으로: 끊겨서 보존한 옛 녹화는 올라온 날이 비어 있고, 유튜브 생방송의 올라온 날은 세계 표준시라 새벽 방송이 전날로 찍힘
# 받은 영상은 day(올린 시각을 서버 시간대로 본 날 · run_job 이 적음)가 있으면 그것, 없으면(2.1.3 까지 받은 것 · 시각을 모르는 것) 올라온 날 그대로
DAY = ("(CASE WHEN live=1 AND started IS NOT NULL THEN strftime('%Y%m%d', started, 'unixepoch', 'localtime') "
       "ELSE COALESCE(json_extract(meta, '$.day'), json_extract(meta, '$.upload_date')) END)")
VIEWS = {"watching": "video_id IN (SELECT video_id FROM watched WHERE seen=0 AND pos>10)",  # 보다 만 영상 (이어서 보기)
         "fresh": "finished > CAST(strftime('%s', 'now') AS INTEGER) - 7 * 86400",  # 최근 7일에 새로 들어온 영상
         "today": f"substr({DAY}, 5, 4)=strftime('%m%d', 'now', 'localtime') AND substr({DAY}, 1, 4)<strftime('%Y', 'now', 'localtime')",  # 몇 년 전 오늘
         "streams": "(live=1 OR kind='streams')", "videos": "COALESCE(live,0)=0 AND COALESCE(kind,'videos')='videos'", "shorts": "COALESCE(live,0)=0 AND kind='shorts'", "music": "(kind='music' OR song IS NOT NULL)",
         "gone": "json_extract(meta, '$.source_gone') IS NOT NULL"}  # 원본은 사라졌지만 내 서버에 남은 영상


def sub_ids(sub):
    """'3' · '3,7' → [3, 7] (이름이 같은 구독을 한 스트리머로 묶어 볼 때 여러 개) · 'g2' → 그룹 2 의 구독들. 숫자가 아닌 것은 버림 — 하나도 없으면 아무 구독과도 안 맞는 [-1]"""
    if re.fullmatch(r"g[0-9]{1,9}", str(sub)):
        return next((g["subs"] for g in groups() if g["id"] == int(sub[1:])), []) or [-1]
    return [int(x) for x in str(sub).split(",") if x.strip().isdigit()] or [-1]


SORTS = {"new": "id DESC", "old": "id", "title": "title COLLATE NOCASE, id DESC",
         "watched": "(SELECT t FROM watched w WHERE w.video_id=jobs.video_id) DESC, id DESC",  # 마지막으로 본 순
         "size": "json_extract(meta, '$.size') DESC, id DESC", "duration": "json_extract(meta, '$.duration') DESC, id DESC",
         "upload": DAY + " DESC, id DESC", "oldest": DAY + ", id", "channel": "json_extract(meta, '$.channel') COLLATE NOCASE, id DESC"}


@app.get("/api/jobs")
def jobs(sub: str | None = None, platform: str | None = None, status: str | None = None, search: str | None = None,
         page: int = 1, per: int = 300, sort: str = "new", view: str | None = None, date: str | None = None, since: str | None = None, unseen: bool = False, noshorts: bool = False):
    """page/per: 화면 아래 1,2,3… 페이지. 대기 목록은 받을 순서(오래된 것부터), 나머지는 최근 것부터.
    view = 묶음 보기(VIEWS), date = 그 날(YYYYMMDD) · 그 달(YYYYMM) · 그 해(YYYY)의 영상, unseen = 다 본 것 빼기, noshorts = 숏츠 빼기, sub = 구독 번호 (쉼표로 여러 개)"""
    cols = "(SELECT pos FROM watched w WHERE w.video_id=jobs.video_id AND w.seen=0) AS wpos, (SELECT seen FROM watched w WHERE w.video_id=jobs.video_id) AS wseen, id, video_id, url, title, sub_id, status, progress, error, err_seen, kind, song IS NOT NULL AS song, live, thumb, cut, json_extract(meta, '$.source_gone') AS gone, json_extract(meta, '$.channel') AS channel, json_extract(meta, '$.duration') AS duration, started, " + DAY + " AS date, finished"  # meta(설명 등)는 상세에서만
    where, args = [], []
    if sub:
        ids = sub_ids(sub)
        where, args = [f"sub_id IN ({','.join('?' * len(ids))})"], ids
    if view in VIEWS:
        where.append(VIEWS[view])
    if date and date.isdigit() and len(date) in (4, 6, 8):
        where.append(DAY + " LIKE ?")
        args.append(date + "%")
    if since and since.isdigit() and len(since) == 8:  # 그날부터의 영상 (보는 화면의 '다음 영상')
        where.append(DAY + " >= ?")
        args.append(since)
    if unseen:
        where.append("video_id NOT IN (SELECT video_id FROM watched WHERE seen=1)")
    if noshorts:
        where.append("COALESCE(kind, '')!='shorts'")
    if platform == "chzzk":
        where.append("url LIKE '%chzzk.naver.com%'")
    elif platform == "youtube":
        where.append("url NOT LIKE '%chzzk.naver.com%'")
    elif platform == "music":  # 발표곡만
        where.append(VIEWS["music"])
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
            "yielding": yielding(),  # 녹화가 밀려 일반 받기가 양보하는 중
            "scanning": scan_pending(),  # 저장 폴더를 다 읽을 때까지 새 받기를 기다리는 중
            # 2초마다 오는 목록 응답에 실어 봇 감지 경고가 바로 뜨게
            "paused_until": STATE["paused_until"] if paused() else 0, "pause_reason": STATE["pause_reason"]}


@app.get("/api/years")
def years():
    """받은 영상이 있는 해 (새 해부터) — 영상 화면의 연도 단추"""
    return [r["y"] for r in q(f"SELECT DISTINCT substr({DAY}, 1, 4) y FROM jobs WHERE status='done' ORDER BY y DESC") if r["y"]]


class Bulk(BaseModel):
    ids: list[int]
    action: str  # cancel | retry | delete | delete_files | top | seen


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
        q(f"INSERT OR REPLACE INTO removed(video_id, t, sub_id, kept) SELECT video_id, ?, sub_id, 0 FROM jobs WHERE {cond}", [time.time(), *part])  # 파일이 없는 것들
        done += len(q(f"DELETE FROM jobs WHERE {cond} RETURNING id", part))
    now = {r["id"]: r["status"] for part in parts for r in q(f"SELECT id, status FROM jobs WHERE id IN ({marks(part)})", part)}  # 남은 것만 하나씩
    for jid in reversed(ids) if body.action == "top" else ids:  # 맨 앞으로: 뒤에서부터 올려 고른 순서 유지
        st = now.get(jid)
        if body.action == "top" and st == "queued":
            to_top(jid)
        elif body.action == "seen" and st == "done":
            set_seen(jid, Seen(seen=True))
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
    r = q(f"SELECT *, {DAY} AS date FROM jobs WHERE id=?", (jid,))  # date = 목록 · 달력과 같은 날 (화면의 '올라온 날')
    if not r:
        raise HTTPException(404)
    r[0]["meta"] = json.loads(r[0]["meta"] or "{}")
    r[0]["file_ok"] = bool(r[0]["filepath"] and os.path.isfile(r[0]["filepath"]))  # 완료인데 파일이 지워졌으면 화면에 '파일 없음'
    vid = r[0]["video_id"]
    r[0]["watch"] = (q("SELECT pos, dur, seen FROM watched WHERE video_id=?", (vid,)) or [None])[0]  # 이어보기
    r[0]["extra"] = {"chat": any(os.path.isfile(extra(vid, k)) for k in CHAT_FILES), "comments": os.path.isfile(extra(vid, "comments.json")),
                     "speech": os.path.isfile(extra(vid, "speech.jsonl")),
                     "history": q("SELECT id, t, kind, old, new FROM history WHERE video_id=? ORDER BY t", (vid,))}
    if r[0]["live"]:  # 끊겨서 여러 파일로 나뉜 녹화: 같은 방송의 파일들 (시작·끊긴 시각 → 화면에서 끊긴 지점·누락 시간 표시)
        r[0]["parts"] = parts_of(r[0]["video_id"])
    r[0]["marks"] = q("SELECT id, pos, note FROM marks WHERE video_id=? ORDER BY pos", (vid,))  # 책갈피
    r[0]["songs"] = songs_of(vid)
    r[0]["song_as"], r[0]["song_on"] = song_state(r[0])
    r[0]["together"] = together(r[0])
    # 이 영상이 든 묶음(콘서트 등)의 다른 영상
    r[0]["sets"] = q("""SELECT l.id AS list_id, l.name, j.id, j.title, json_extract(j.meta, '$.duration') AS duration FROM list_items i
                        JOIN lists l ON l.id=i.list_id AND l.kind='set' JOIN list_items o ON o.list_id=l.id JOIN jobs j ON j.video_id=o.video_id
                        WHERE i.video_id=? AND o.video_id!=? AND j.status='done' ORDER BY l.id, o.id""", (vid, vid))
    return r[0] | live_state(r[0])


SONG_LINE = re.compile(r"^\W{0,3}((?:\d{1,2}:)?\d{1,2}:\d{2})\s*[-–—~)\]|.:]*\s*(\S.*)$")


def songs_of(vid):
    """노래 방송의 곡 목록: 저장한 댓글 가운데 '시각 + 곡 이름' 줄이 가장 많은 댓글(셋 이상)에서 [{t: 초, title}] — 팬이 적어 둔 타임라인.
    댓글을 저장하지 않았거나 그런 댓글이 없으면 []. (설명란의 타임라인은 yt-dlp 가 이미 챕터로 넣음)"""
    try:
        with open(extra(vid, "comments.json"), encoding="utf-8") as f:
            cms = json.load(f)
    except (OSError, ValueError):
        return []
    best = []
    for c in cms if isinstance(cms, list) else []:
        rows = [m.groups() for line in str((c or {}).get("x") or "").split("\n") if (m := SONG_LINE.match(line.strip()))]
        if len(rows) > len(best):
            best = rows
    sec = lambda s: sum(int(x) * 60 ** i for i, x in enumerate(reversed(s.split(":"))))
    return sorted(({"t": sec(a), "title": b.strip()[:120]} for a, b in best), key=lambda x: x["t"]) if len(best) >= 3 else []


def together(row):
    """같은 시간에 녹화한 다른 방송(합방): 녹화한 시각이 1분 넘게 겹치는 것 → [{id, title, channel, started, duration}] (같이 보기)"""
    dur = json.loads(row["meta"] or "{}").get("duration") if isinstance(row["meta"], str) else (row["meta"] or {}).get("duration")
    if not (row["live"] and row["started"] and dur) or row["url"].endswith(TWIN):  # 예비 녹화는 본 녹화와 같은 방송 — 같이 볼 것이 아님
        return []
    return q("""SELECT id, title, started, json_extract(meta, '$.channel') AS channel, json_extract(meta, '$.duration') AS duration FROM jobs
                WHERE live=1 AND status='done' AND id!=? AND url!=? AND url NOT LIKE '%?b' AND started IS NOT NULL
                  AND started < ? AND started + json_extract(meta, '$.duration') > ? ORDER BY started LIMIT 5""",
             (row["id"], row["url"], row["started"] + dur - 60, row["started"] + 60))


class Mark(BaseModel):
    pos: float
    note: str = ""


@app.post("/api/jobs/{jid}/marks")
def add_mark(jid: int, body: Mark):
    """장면 책갈피: 그 장면의 위치와 메모"""
    if not (0 <= body.pos < 10 ** 7):
        raise HTTPException(400, "잘못된 위치입니다")
    return q("INSERT INTO marks(video_id, pos, note, t) VALUES(?,?,?,?) RETURNING id, pos, note", (job_row(jid)["video_id"], body.pos, body.note.strip()[:200], time.time()))[0]


@app.delete("/api/marks/{mid}")
def del_mark(mid: int):
    q("DELETE FROM marks WHERE id=?", (mid,))


@app.get("/api/marks")
def marks(limit: int = 50):
    """책갈피 모아 보기 (최근 것부터)"""
    return q("""SELECT m.id, m.pos, m.note, m.t, j.id AS jid, j.title, j.url FROM marks m JOIN jobs j ON j.video_id=m.video_id
                WHERE j.status='done' ORDER BY m.t DESC LIMIT ?""", (max(1, min(limit, 300)),))


@app.get("/api/jobs/{jid}/clip")
def job_clip(jid: int, start: float, end: float):
    """구간 잘라 저장: 원본은 그대로 두고 그 구간만 내 컴퓨터로 (화면은 다시 압축하지 않아 금방 끝나고 화질 그대로 · 소리는 카톡 · 아이폰에서도 나게 AAC 로).
    shortcut: 다시 압축하지 않아 시작이 앞쪽 가장 가까운 장면 전환 지점으로 몇 초 당겨질 수 있음 — 정확히 자르려면 다시 압축해야 함"""
    p = done_file(jid)
    if not (0 <= start < end <= start + 3600):
        raise HTTPException(400, "구간은 한 시간까지입니다")
    dur = json.loads(job_row(jid)["meta"] or "{}").get("duration") or 0
    if dur and start >= dur:
        raise HTTPException(400, "구간이 영상 길이를 벗어났습니다")
    os.makedirs(EXTRA, exist_ok=True)
    # 설정 폴더에는 목록(DB)도 있음 → 큰 구간이 공간을 다 쓰면 목록 저장이 실패함. 구간 크기를 어림해(길이 비율) 모자라면 시작하지 않음
    if free_space(EXTRA)[1] < (os.path.getsize(p) * min((end - start) / dur, 1) * 2.2 if dur else 0) + 300e6:
        raise HTTPException(507, "설정 폴더의 남은 공간이 모자라 구간을 만들지 못했습니다")
    if not PREVIEWS.acquire(blocking=False):
        raise HTTPException(429, "다른 구간을 만드는 중입니다. 잠시 뒤 다시 눌러 주세요")
    d = tempfile.mkdtemp(dir=EXTRA, prefix="clip-")  # 설정 폴더 쪽에 잠깐 만들었다가 보낸 뒤 지움 (컨테이너 안 /tmp 는 좁음). 보내는 도중 꺼져 남은 것은 켤 때 치움 (sweep_temp)
    try:
        out = os.path.join(d, "clip.mp4")  # 받는 이름은 아래 filename 으로 (긴 한글 제목을 파일 이름에 쓰면 255바이트를 넘어 실패할 수 있음)
        name = f"{os.path.splitext(os.path.basename(p))[0][:150]} ({hms(start).replace(':', '.')}-{hms(end).replace(':', '.')}).mp4"
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.2f}", "-to", f"{end:.2f}", "-i", p, "-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy",
                            "-avoid_negative_ts", "make_zero", "-movflags", "+faststart", out], capture_output=True, text=True, timeout=600)
        if r.returncode or not os.path.exists(out) or os.path.getsize(out) < 1000:
            raise HTTPException(500, "구간을 만들지 못했습니다: " + (r.stderr.strip().splitlines() or ["?"])[-1][:150])
        # 유튜브의 소리(Opus)는 mp4 에 담으면 카톡 · 아이폰에서 안 남 → 소리만 AAC 로. 자르면서 한 번에 바꾸면 앞당겨진 몇 초만큼 끝의 소리가 잘려 따로 함
        a = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_name", "-of", "csv=p=0", out], capture_output=True, text=True, timeout=60).stdout.strip()
        if a and a != "aac":
            aac = os.path.join(d, "aac.mp4")
            r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", out, "-map", "0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", aac], capture_output=True, text=True, timeout=600)
            if r.returncode or not os.path.exists(aac):
                raise HTTPException(500, "구간의 소리를 바꾸지 못했습니다: " + (r.stderr.strip().splitlines() or ["?"])[-1][:150])
            os.replace(aac, out)
    except BaseException:
        shutil.rmtree(d, ignore_errors=True)
        raise
    finally:
        PREVIEWS.release()
    from starlette.background import BackgroundTask
    return FileResponse(out, filename=name, background=BackgroundTask(shutil.rmtree, d, True), headers={"Content-Security-Policy": "sandbox"})


class ItemIn(BaseModel):
    jid: int
    start: float | None = None
    stop: float | None = None
    label: str = ""


class ListIn(BaseModel):
    name: str
    kind: str = "list"
    items: list[ItemIn] = []  # 만들면서 같이 담을 것 (새 플리)


class ListEdit(BaseModel):
    name: str
    order: list[int] = []   # 담긴 것의 번호를 새 차례로
    remove: list[int] = []  # 뺄 것


def put_items(lid, items):
    """목록 맨 뒤에 담음 → 담은 번호들. 플리(song)에 이미 있는 노래는 건너뜀 (재생목록 · 묶음은 예전처럼 여러 번 담을 수 있음)"""
    kind, rows = (q("SELECT kind FROM lists WHERE id=?", (lid,)) or [{}])[0].get("kind"), []
    if not kind:
        raise HTTPException(404)
    ok = lambda v: v is None or 0 <= v < 10 ** 7
    for i in items:  # 다 확인한 뒤에 넣음 (하나가 잘못됐을 때 앞의 것만 담기지 않게)
        if not (ok(i.start) and ok(i.stop)) or (i.stop is not None and i.stop <= (i.start or 0)):
            raise HTTPException(400, "잘못된 위치입니다")
        rows.append((lid, job_row(i.jid)["video_id"], i.start, i.stop, i.label.strip()[:120]))
    return [r["id"] for x in rows for r in q(f"""INSERT INTO list_items(list_id, video_id, start, stop, label, pos)
        SELECT ?,?,?,?,?, (SELECT COALESCE(MAX(pos), 0) + 1 FROM list_items WHERE list_id=?)
        {"WHERE NOT EXISTS (SELECT 1 FROM list_items WHERE list_id=? AND video_id=? AND start IS ?)" if kind == "song" else ""} RETURNING id""",
        (*x, lid, *((lid, x[1], x[2]) if kind == "song" else ())))]


@app.get("/api/lists")
def lists():
    """재생목록 · 묶음 · 플리 [{id, name, kind, n: 담긴 수, jid: 첫 영상(썸네일용), jids: 앞의 서로 다른 영상 넷(플리 표지용)}]"""
    out = {l["id"]: l | {"n": 0, "jid": None, "jids": []} for l in q("SELECT id, name, kind FROM lists ORDER BY t DESC")}
    for r in q("SELECT i.list_id, j.id FROM list_items i JOIN jobs j ON j.video_id=i.video_id AND j.status='done' ORDER BY i.pos, i.id"):
        if l := out.get(r["list_id"]):
            l["n"] += 1
            l["jid"] = l["jid"] or r["id"]
            if len(l["jids"]) < 4 and r["id"] not in l["jids"]:
                l["jids"].append(r["id"])
    return list(out.values())


@app.post("/api/lists")
def add_list(body: ListIn):
    if not body.name.strip():
        raise HTTPException(400, "이름을 적어 주세요")
    l = q("INSERT INTO lists(name, kind, t) VALUES(?,?,?) RETURNING id, name, kind", (body.name.strip()[:80], body.kind if body.kind in ("set", "song") else "list", time.time()))[0]
    try:
        put_items(l["id"], body.items)
    except HTTPException:
        del_list(l["id"])  # 담지 못했으면 빈 목록만 남기지 않음
        raise
    return l


@app.put("/api/lists/{lid}")
def edit_list(lid: int, body: ListEdit):
    """이름 · 차례 바꾸기, 빼기를 한 번에. 고치는 사이 다른 곳에서 담은 것은 그대로 맨 뒤에 남음"""
    if not body.name.strip():
        raise HTTPException(400, "이름을 적어 주세요")
    if not q("UPDATE lists SET name=? WHERE id=? RETURNING id", (body.name.strip()[:80], lid)):
        raise HTTPException(404)
    drop = set(body.remove)
    have = [r["id"] for r in q("SELECT id FROM list_items WHERE list_id=? ORDER BY pos, id", (lid,))]  # 이 목록의 것만 (남의 번호는 무시)
    rank = {i: n for n, i in enumerate(body.order)}
    keep = sorted((i for i in have if i not in drop), key=lambda i: rank.get(i, len(rank)))
    q("""UPDATE list_items SET pos=(SELECT key FROM json_each(?) WHERE value=list_items.id) + 1 WHERE id IN (SELECT value FROM json_each(?))""", (json.dumps(keep),) * 2)
    q("DELETE FROM list_items WHERE id IN (SELECT value FROM json_each(?))", (json.dumps([i for i in have if i in drop]),))


@app.delete("/api/lists/{lid}")
def del_list(lid: int):
    """목록만 지움 (영상은 그대로)"""
    q("DELETE FROM list_items WHERE list_id=?", (lid,))
    q("DELETE FROM lists WHERE id=?", (lid,))


@app.get("/api/lists/{lid}")
def list_detail(lid: int):
    l = q("SELECT id, name, kind FROM lists WHERE id=?", (lid,))
    if not l:
        raise HTTPException(404)
    return l[0] | {"items": q("""SELECT i.id AS item, i.start, i.stop, i.label, j.id, j.title, j.url, j.status, j.thumb, json_extract(j.meta, '$.channel') AS channel,
                                        json_extract(j.meta, '$.duration') AS duration FROM list_items i JOIN jobs j ON j.video_id=i.video_id
                                 WHERE i.list_id=? AND j.status='done' ORDER BY i.pos, i.id""", (lid,))}


@app.post("/api/lists/{lid}/items")
def add_item(lid: int, body: ItemIn):
    """영상 하나, 또는 그 영상의 한 구간(start~stop: 곡 하나)을 담음. 플리에 이미 있으면 id 가 비어 있음"""
    return {"id": next(iter(put_items(lid, [body])), None)}


@app.post("/api/lists/{lid}/bulk")
def add_items(lid: int, body: list[ItemIn]):
    """노래 여러 개를 한 번에 (플리 → 노래 더 넣기)"""
    return {"added": len(put_items(lid, body))}


SING_RE = re.compile(r"노래|노방|\bsong|sing(?:ing)?\b|karaoke|カラオケ|歌|콘서트|concert|커버|cover|피아노|기타 ?방송|버스킹", re.I)  # 노래 방송으로 보는 제목
TALK_RE = re.compile(r"^\W*(오프닝|엔딩|시작|종료|끝|인사|토크|잡담|휴식|쉬는 ?시간|광고|방종|opening|ending|start|end|talk|break|intro|outro)\W*$", re.I)  # 곡이 아닌 줄
SONG_MAX = 600  # 방송 속 한 곡은 길어도 10분까지 (다음 줄까지 이야기가 이어지는 곳 · 마지막 줄)
SUNG = {}  # 영상 ID → (댓글 파일이 바뀐 때, 곡들): 열 때마다 댓글 파일을 다시 읽지 않게


def sung_songs():
    """방송에서 부른 노래: 제목이 노래 방송으로 보이는 영상의 곡 목록(댓글의 시각)을 곡 하나씩 → [{id, start, stop, label, title, channel}]. 댓글을 저장한 영상만.
    제목의 낱말로 가리고(게임 방송의 타임라인을 곡으로 보지 않으려고), 틀린 것은 사용자가 고침 (set_song)"""
    out, keep = [], set()
    hid = {r["key"] for r in q("SELECT key FROM seen WHERE key LIKE 'nosung:%'")}  # 사용자가 '노래 아님'으로 뺀 줄
    for j in q("""SELECT id, video_id, issong, title, json_extract(meta, '$.channel') AS channel, json_extract(meta, '$.duration') AS duration FROM jobs
                  WHERE status='done' AND COALESCE(kind, '')!='music' AND song IS NULL AND json_extract(meta, '$.comments') IS NOT NULL ORDER BY COALESCE(finished, created) DESC, id DESC"""):
        if not (SING_RE.search(j["title"] or "") if j["issong"] is None else j["issong"]):
            continue
        try:
            at = os.path.getmtime(extra(j["video_id"], "comments.json"))
        except OSError:
            continue
        keep.add(j["video_id"])
        if SUNG.get(j["video_id"], (0,))[0] != at:
            SUNG[j["video_id"]] = (at, songs_of(j["video_id"]))
        rows, end = SUNG[j["video_id"]][1], j["duration"] or 10 ** 7
        for i, r in enumerate(rows):
            stop = min(rows[i + 1]["t"] if i + 1 < len(rows) else end, r["t"] + SONG_MAX, end)
            if stop - r["t"] >= 30 and not TALK_RE.match(r["title"]) and f"nosung:{j['video_id']}:{r['t']}" not in hid:
                out.append({"id": j["id"], "start": r["t"], "stop": stop, "label": r["title"], "title": j["title"], "channel": j["channel"]})
    for k in set(SUNG) - keep:
        SUNG.pop(k, None)
    return out


def song_state(j):
    """이 영상을 노래 화면에서 어떻게 보는지 → (one = 영상 하나가 한 곡 | sung = 곡 목록이 있는 방송 | None = 노래로 볼 수 없는 방송, 지금 노래로 보고 있는지). j = job() 의 것"""
    if j["kind"] == "music" or j["song"] is not None:
        return "one", True
    live = bool(j["live"]) or j["kind"] == "streams"
    if j["songs"] and (live or (j["meta"].get("duration") or 0) > 900):
        return "sung", bool(SING_RE.search(j["title"] or "") if j["issong"] is None else j["issong"])
    return (None if live else "one"), False


class SongIn(BaseModel):
    on: bool
    start: float | None = None  # 방송 속 한 곡만


@app.put("/api/jobs/{jid}/song")
def set_song(jid: int, body: SongIn):
    """노래인지 사용자가 직접 정함. 자동 확인이 다시 바꾸지 않음 (issong).
    노래로 → 노래 폴더에도 하나 더. 노래 아님 → 노래 폴더의 것만 치움 (채널 폴더의 영상은 그대로 · 노래 폴더에만 있던 것은 먼저 채널 폴더로)"""
    j = job(jid)
    if j["status"] != "done" or not j["file_ok"]:
        raise HTTPException(409, "다 받은 영상만 바꿀 수 있습니다")
    if body.start is not None:
        key = f"nosung:{j['video_id']}:{int(body.start)}"
        q("DELETE FROM seen WHERE key=?", (key,)) if body.on else q("INSERT OR REPLACE INTO seen(key, t) VALUES(?,?)", (key, time.time()))
        return {"song_on": body.on}
    how, on = song_state(j)
    if not how:
        raise HTTPException(409, "댓글에 곡 시각이 있는 방송만 노래 방송으로 볼 수 있습니다")
    if how == "sung":
        q("UPDATE jobs SET issong=? WHERE id=?", (int(body.on), jid))
        if body.on:  # 하나씩 뺀 줄도 되돌림
            q("DELETE FROM seen WHERE substr(key, 1, ?)=?", (len(j["video_id"]) + 8, f"nosung:{j['video_id']}:"))
    elif on != body.on:
        only = j["kind"] == "music" and j["song"] is None  # 노래 폴더에만 있음
        if body.on or only:
            q("UPDATE jobs SET song='' WHERE id=?", (jid,))
            try:
                place_song(jid)
            except Exception as e:
                q("UPDATE jobs SET song=NULL WHERE id=? AND song=''", (jid,))
                raise HTTPException(507, f"파일을 옮겨 두지 못했습니다: {str(e)[:100]}")
        with SONG_LOCK:
            q("UPDATE jobs SET issong=? WHERE id=?", (int(body.on), jid))
            now = q("SELECT filepath, song FROM jobs WHERE id=?", (jid,))[0]
            if not body.on and os.path.isfile(now["filepath"]):  # 채널 폴더의 영상이 있을 때만 노래 폴더의 것을 치움
                q("UPDATE jobs SET song=NULL, kind=CASE WHEN kind='music' THEN 'videos' ELSE kind END WHERE id=?", (jid,))
                if now["song"] and now["song"] != now["filepath"]:
                    remove_files(now["song"])
    note(f"{'노래로 표시' if body.on else '노래 아님으로 표시'}: {j['title']}")
    how, on = song_state(job(jid))
    return {"song_as": how, "song_on": on}


@app.get("/api/songs")
def songs():
    """노래 화면에 쓸 것을 한 번에: 받은 노래(최근 받은 순 · gone = 원본이 사라짐) · 방송에서 부른 노래"""
    return {"songs": q("""SELECT id, title, json_extract(meta, '$.channel') AS channel, json_extract(meta, '$.duration') AS duration, json_extract(meta, '$.source_gone') IS NOT NULL AS gone, """ + DAY + """ AS date
                          FROM jobs WHERE status='done' AND (kind='music' OR song IS NOT NULL) ORDER BY COALESCE(finished, created) DESC, id DESC"""), "sung": sung_songs(),
            "plays": q("SELECT j.id, NULLIF(p.start, -1) AS start, p.n, p.t FROM plays p JOIN jobs j ON j.video_id=p.video_id AND j.status='done'")}


@app.post("/api/plays")
def add_play(body: ItemIn):
    """노래를 들음 (화면이 30초 또는 곡의 절반을 들었을 때 한 번 알림) → 많이 들은 노래 · 최근 들은 노래"""
    if body.start is not None and not 0 <= body.start < 10 ** 7:
        raise HTTPException(400, "잘못된 위치입니다")
    q("INSERT INTO plays VALUES(?,?,1,?) ON CONFLICT(video_id, start) DO UPDATE SET n=n+1, t=excluded.t", (job_row(body.jid)["video_id"], -1 if body.start is None else body.start, time.time()))


@app.delete("/api/list_items/{iid}")
def del_item(iid: int):
    q("DELETE FROM list_items WHERE id=?", (iid,))


@app.get("/api/search")
def search(word: str = "", limit: int = 30):
    """통합 찾기의 '장면' 쪽: 챕터 · 책갈피 · 댓글 · 채팅에서 찾아 그 장면(영상 + 위치)으로, 게시글은 그 글로 → {chapters, marks, posts, comments, chat, speech}. 제목 · 채널은 목록 API 가 찾음.
    shortcut: 채팅 · 댓글은 저장해 둔 파일을 그때그때 훑음(6초까지) — 채팅이 아주 많아져 느려지면 색인을 만들어야 함"""
    w = word.strip()
    if len(w) < 2 or "\0" in w:  # NUL 문자는 프로그램에 넘길 수 없음 (예전엔 서버 오류)
        return {"chapters": [], "marks": [], "posts": [], "comments": [], "chat": [], "speech": []}
    like, n = f"%{w}%", max(1, min(limit, 100))
    out = {"chapters": q("""SELECT j.id, j.title, json_extract(c.value, '$.t') AS pos, json_extract(c.value, '$.title') AS text FROM jobs j, json_each(j.meta, '$.chapters') c
                            WHERE j.status='done' AND json_extract(c.value, '$.title') LIKE ? LIMIT ?""", (like, n)),
           "marks": q("SELECT j.id, j.title, m.pos, m.note AS text FROM marks m JOIN jobs j ON j.video_id=m.video_id WHERE j.status='done' AND m.note LIKE ? LIMIT ?", (like, n)),
           "posts": post_hits("instr(lower(text || COALESCE(json_extract(data, '$.share.x'), '')), lower(?))", (w,), n), "comments": [], "chat": [], "speech": []}
    by = {re.sub(r"[^\w-]", "_", r["video_id"] or ""): r for r in q("SELECT id, video_id, title, started FROM jobs WHERE status='done'")}
    end = time.time() + 6

    def grep(flags, kinds):
        """저장해 둔 파일에서 찾은 줄들 (고정 글자로 · 대소문자 무시). 시간이 다 되면 그때까지 찾은 것 — 예전엔 통째로 버려, 채팅이 많으면 늘 빈 결과였음"""
        try:
            raw = subprocess.run(["grep", "-rFi", *flags, *[f"--include=*.{k}" for k in kinds], "-e", w, EXTRA], capture_output=True, timeout=max(end - time.time(), 0.5)).stdout
        except subprocess.TimeoutExpired as e:
            raw, out["partial"] = e.stdout or b"", True  # 화면에 '일부만 찾음'
        except OSError:
            raw = b""
        return raw.decode("utf-8", "replace").splitlines()

    for line in grep(["-m", "5"], ("chat.jsonl", "speech.jsonl")):  # 한 줄에 글 하나인 파일: 파일마다 5줄까지
        path, _, text = line.partition(":")
        name = os.path.basename(path)
        job = by.get(name.split(".")[0])
        if not job:
            continue
        try:
            c = json.loads(text)
        except ValueError:
            continue
        if name.endswith(".chat.jsonl") and isinstance(c, dict) and len(out["chat"]) < n:
            pos = c["o"] if "o" in c else c.get("t", 0) - (job["started"] or 0)
            out["chat"].append({"id": job["id"], "title": job["title"], "pos": max(pos, 0), "text": f"{c.get('a') or ''}: {c.get('m') or ''}"[:200]})
        elif name.endswith(".speech.jsonl") and isinstance(c, dict) and "x" in c and len(out["speech"]) < n:
            out["speech"].append({"id": job["id"], "title": job["title"], "pos": c.get("s") or 0, "text": str(c["x"])[:200]})
    # 댓글(파일 하나가 한 줄) · 유튜브 채팅(한 줄이 길고 꼴이 다름)은 파일 이름만 받아 따로 읽음 — 줄째로 받으면 흔한 말 하나에 수백 MB 가 메모리에 올라옴
    files = grep(["-l"], ("comments.json", "live_chat.json"))
    for path in files:
        name = os.path.basename(path)
        job = by.get(name.split(".")[0])
        if not job or time.time() > end + 2:
            continue
        try:
            if name.endswith(".comments.json") and len(out["comments"]) < n:
                with open(path, encoding="utf-8") as f:
                    c = json.load(f)
                for x in c if isinstance(c, list) else []:
                    if isinstance(x, dict) and w.lower() in str(x.get("x") or "").lower() and len(out["comments"]) < n:
                        out["comments"].append({"id": job["id"], "title": job["title"], "pos": None, "text": f"{x.get('a') or ''}: {x.get('x') or ''}"[:200]})
            elif name.endswith(".live_chat.json") and len(out["chat"]) < n:
                got = [x for x in yt_chat(path, job["started"]) if w.lower() in str(x[2] or "").lower()][:5]
                out["chat"] += [{"id": job["id"], "title": job["title"], "pos": max(x[0], 0), "text": f"{x[1] or ''}: {x[2] or ''}"[:200]} for x in got][:n - len(out["chat"])]
        except (OSError, ValueError):
            continue
    return out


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


SHRINKS = threading.Semaphore(3)  # 카드가 한꺼번에 수십 장을 불러도 ffmpeg 는 셋까지


def small_pic(p, out, width):
    """화면용으로 줄인 그림 (설정 폴더 · 지워도 다시 만듦). 원본이 바뀌면 다시 만들고, 못 만들면 원본 그대로"""
    try:
        at = int(os.path.getmtime(p))
        if not os.path.isfile(out) or int(os.path.getmtime(out)) != at:
            os.makedirs(os.path.dirname(out), exist_ok=True)
            tmp = f"{out}.{threading.get_ident()}.jpg"
            with SHRINKS:
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", p, "-frames:v", "1", "-vf", f"scale='min({width},iw)':-2", "-q:v", "3", tmp], timeout=60, capture_output=True)
            if os.path.isfile(tmp) and os.path.getsize(tmp):
                os.utime(tmp, (at, at))
                os.replace(tmp, out)
            else:
                return p
        return out
    except (OSError, subprocess.SubprocessError):
        return p


@app.get("/api/jobs/{jid}/thumb")
def job_thumb(jid: int, small: bool = False):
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
            return FileResponse(small_pic(f, os.path.join(CONFIG, "thumb-small", f"{jid}.jpg"), 640) if small else f, headers={"Cache-Control": "no-cache"})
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


def merged_short(got, durs):
    """합친 파일 길이(got)가 조각 길이의 합보다 모자란지. 합친 뒤 조각을 지우므로 엄격하게: 조각마다 3초까지만 봐줌
    (예전엔 5% 까지 봐줘서, 여섯 시간 방송이면 18분이 빠져도 통과하고 조각이 지워질 수 있었음)"""
    return got < sum(durs) - 3 * len(durs)


def merge_over(rows, metas):
    """조각마다 끝에서 잘라 낼 길이: 다음 조각이 '이 조각의 끝과 겹친다'고 적어 둔 만큼 (rec.over · over_of). 마지막 조각은 0.
    그때 견준 바로 그 조각일 때만 — 사이 조각을 지웠거나 순서가 달라졌으면 자르지 않음 (엉뚱한 조각의 끝을 자르면 그 장면은 어디에도 안 남음).
    mp4 로 정리하지 못한 조각(MPEG-TS)도 파일 안 시각의 기준이 달라 자르지 않음. 자르지 않으면 겹친 채 남을 뿐 빠지는 것은 없음"""
    out = []
    for row, m, nxt in zip(rows, metas, metas[1:]):
        r = nxt.get("rec") or {}
        ok = r.get("over") and r.get("over_of") in (row["video_id"], (m.get("rec") or {}).get("tail")) and not is_ts(row["filepath"])
        out.append(min(r["over"], 60) if ok else 0)
    return out + [0]


MERGING = set()  # 합치는 중인 녹화 조각들의 id → 두 번 누르기 · 합치는 동안의 정리 · 삭제 방지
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
    if free_space(os.path.dirname(rows[0]["filepath"]))[1] < sum(os.path.getsize(r["filepath"]) for r in rows) * 1.02 + 50e6:
        raise HTTPException(409, "남은 공간이 모자라 합치지 못했습니다 (합친 파일만큼 더 필요 · 조각은 그대로 둠)")
    with MERGE_LOCK, SAVE_LOCK:  # 확인과 표시를 한 번에 (예전엔 조각 형식 검사(몇 초) 뒤에 표시해서, 그사이 한 번 더 누르면 같은 조각을 동시에 합쳤음)
        if any(r["id"] in MERGING for r in rows):
            raise HTTPException(409, "이미 합치는 중입니다")
        if any(r["id"] in SAVING for r in rows):  # '녹화 다시 정리'(finish_resumed)와 같은 자물쇠 안에서 한 번 더 — 위의 확인과 여기 사이에 정리가 시작됐을 수 있음
            raise HTTPException(400, "저장 중인 조각이 있습니다 (저장이 끝난 뒤에 합쳐 주세요)")
        MERGING.update(r["id"] for r in rows)  # 조각 전부 (합치는 동안 어느 조각도 정리 · 삭제 · 다시 받기 하지 않게)
    try:  # '합치는 중' 표시는 아래가 다 끝난 뒤에 내림 — 합친 파일을 놓은 직후에 내리면, 나머지 조각을 지우는 사이 '녹화 다시 정리'가 끼어들어 지운 조각을 되살릴 수 있음
        first = rows[0]["filepath"]
        out, lst = first + ".merging" + os.path.splitext(first)[1], f"/tmp/merge-{rows[0]['id']}.txt"
        try:
            probes = [probe_streams(r["filepath"]) for r in rows]
            if len({tuple(p[0]) for p in probes}) != 1:
                raise HTTPException(409, "조각마다 영상 형식(코덱·해상도)이 달라 이어 붙일 수 없습니다 (조각은 그대로 둠)")
            metas = [json.loads(r["meta"] or "{}") for r in rows]
            # 되감아 받은 조각은 앞 조각의 끝과 겹침(rec.over) → 앞 조각 끝을 그만큼 자르고 붙임. keep = 조각마다 실제로 들어가는 길이
            over = merge_over(rows, metas)
            keep = [p[1] - o if 0 < o < p[1] - 1 else p[1] for p, o in zip(probes, over)]
            with open(lst, "w") as f:
                f.writelines("file '" + r["filepath"].replace("'", "'\\''") + "'\n" + (f"outpoint {k:.3f}\n" if k < p[1] else "") for r, p, k in zip(rows, probes, keep))
            chaps, holes, rec_len, wall, off = [], [], 0, 0, 0  # 조각마다의 챕터 · 빈 곳을 앞 조각 길이만큼 밀어 이어 붙임
            for i, (row, p) in enumerate(zip(rows, probes)):
                m, cutlen, p = metas[i], probes[i][1] - keep[i], (probes[i][0], keep[i])  # cutlen = 이 조각 끝에서 잘라 낸 길이
                for c in m.get("chapters") or ([{"t": 0, "title": m["live_title"]}] if m.get("live_title") else []):
                    if not chaps or chaps[-1]["title"] != c["title"]:
                        chaps.append({"t": round(c["t"] + off), "title": c["title"]})
                pr = m.get("rec") or {}
                holes += [[round(h[0] + off, 1), h[1]] for h in pr.get("holes") or []]
                rec_len, wall, off = rec_len + (pr["len"] - cutlen if pr.get("len") else p[1]), wall + (pr["wall"] - cutlen if pr.get("wall") else p[1]), off + p[1]
                nxt = rows[i + 1] if i + 1 < len(rows) else None
                if nxt and nxt["started"] and (end := row["started"] + pr["wall"] if row["started"] and pr.get("wall") else row["cut"]):
                    gap = round(max(nxt["started"] - end, 0), 1)  # 이 조각이 끝난 때 ~ 다음 조각이 시작한 때 = 녹화하지 못한 시간
                    if gap >= 1:  # 되감아 받아 앞 조각과 이어진 조각은 빈 곳이 없음
                        holes.append([round(off, 1), gap])
                        wall += gap
            chapf = lst + ".chapters" if len(chaps) > 1 else None
            if chapf:
                with open(chapf, "w", encoding="utf-8") as f:
                    f.write(ffmeta(chaps, off))
            r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, *(["-f", "ffmetadata", "-i", chapf] if chapf else []),
                                "-map", "0", *(["-map_chapters", "1"] if chapf else []), "-c", "copy",
                                "-movflags", "+faststart", out], capture_output=True, text=True, timeout=3600)
            got = probe_streams(out)[1] if r.returncode == 0 else 0
            if merged_short(got, keep):  # 길이가 모자라면 실패로 보고 조각은 그대로 둠
                raise HTTPException(500, "합치기 실패: " + (r.stderr.strip().splitlines() or ["길이가 맞지 않음"])[-1][:200])
            os.replace(out, first)
        finally:
            for f in (out, lst, lst + ".chapters"):
                if os.path.exists(f):
                    os.remove(f)
        try:
            merge_chat(rows, keep, [p[1] for p in probes])
        except Exception as e:  # 채팅은 덤 — 영상 합치기는 그대로
            log(f"녹화 채팅 합치기 실패: {rows[0]['title']} — {str(e)[:100]}")
        for r in rows[1:]:  # 나머지 조각 영상과 딸린 파일(썸네일·nfo) 삭제, 비면 영상별 폴더도
            for f in glob.glob(glob.escape(os.path.splitext(r["filepath"])[0]) + "*"):
                rm(f)  # 못 지운 파일이 있어도 목록은 정리 (남기면 다시 합칠 때 이미 합친 파일 뒤에 또 붙음)
            try:
                os.rmdir(os.path.dirname(r["filepath"]))
            except OSError:
                pass
            if os.path.exists(r["filepath"]):  # 못 지운 조각 → 저장 폴더 읽기가 새 녹화로 다시 넣지 않게 (넣으면 다음에 합칠 때 한 번 더 붙음)
                left_behind(r["video_id"], r["sub_id"], r["filepath"])
            q("DELETE FROM jobs WHERE id=?", (r["id"],))
            # 이 조각에 찍어 둔 책갈피 · 담아 둔 목록 자리는 합친 영상으로 옮김: 위치는 앞 조각들의 길이만큼 뒤로 (채팅 · 챕터와 같은 규칙). 안 옮기면 조각과 함께 사라짐
            ahead = sum(keep[:rows.index(r)])
            q("UPDATE marks SET video_id=?, pos=pos+? WHERE video_id=?", (rows[0]["video_id"], ahead, r["video_id"]))
            q("UPDATE list_items SET video_id=?, start=start+?, stop=stop+? WHERE video_id=?", (rows[0]["video_id"], ahead, ahead, r["video_id"]))
            q("UPDATE OR IGNORE plays SET video_id=?, start=start+? WHERE video_id=? AND start>=0", (rows[0]["video_id"], ahead, r["video_id"]))
            drop_extra(r["video_id"])
        for k in ("speech.jsonl", "speech.jsonl.part"):  # 받아쓴 것은 1번째 조각만의 것 → 지우고 합친 파일로 다시 받아씀
            if os.path.exists(extra(rows[0]["video_id"], k)):
                rm(extra(rows[0]["video_id"], k))
        meta = json.loads(rows[0]["meta"] or "{}") | {"size": os.path.getsize(first), "duration": got, "merged": len(rows)}
        meta.pop("qc", None)  # 예전 버전의 품질 검사 결과 (1번째 조각만 본 것)
        for k in ("unsaved", "unsaved_n"):  # 합친 파일은 새로 만든 mp4 → 1번째 조각의 '정리하지 못함' 알림을 남기지 않음
            meta.pop(k, None)
        chapter_meta(meta, chaps)
        meta["rec"] = {"len": round(rec_len, 1), "wall": round(wall, 1), "holes": holes[:200],
                       "tail": (metas[-1].get("rec") or {}).get("tail") or rows[-1]["video_id"]}  # 이 파일의 끝 = 어느 조각의 끝인지 (나중에 녹화된 조각이 그 조각과 겹친다고 적어 뒀을 수 있음)
        q("UPDATE jobs SET meta=?, cut=NULL WHERE id=?", (json.dumps(meta, ensure_ascii=False), rows[0]["id"]))
        log(f"녹화 조각 {len(rows)}개 합침: {rows[0]['title']}")
        return {"merged": len(rows)}
    finally:
        MERGING.difference_update(r["id"] for r in rows)


@app.get("/api/jobs/{jid}/speech.vtt")
def job_speech(jid: int):
    """받아쓴 말 → 브라우저 재생기용 자막 (WebVTT)"""
    p = extra(job_row(jid)["video_id"], "speech.jsonl")
    if not os.path.isfile(p):
        raise HTTPException(404, "받아쓴 내용이 없습니다")
    clock = lambda t: f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{t % 60:06.3f}"
    out = ["WEBVTT", ""]
    with open(p, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                c = json.loads(line)
                out += [f"{clock(c['s'])} --> {clock(max(c['e'], c['s'] + 0.5))}", str(c["x"]).replace("-->", "→"), ""]
            except (ValueError, KeyError, TypeError):
                continue
    return Response("\n".join(out), media_type="text/vtt", headers={"Cache-Control": "no-store"})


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


# 같은 곡의 다른 판을 가르는 낱말 — 한쪽에만 있으면 다른 영상 (예전엔 괄호 안을 지우고 견줘 '노래'와 '노래 (Inst.)'를 같은 영상으로 묶었음)
EDITION_RE = re.compile(r"inst|off\s?vocal|\bmr\b|remix|acoustic|piano|반주|\bver\b|version", re.I)


@app.get("/api/dupes")
def dupes():
    """같은 영상으로 보이는 받은 영상 묶음 (다시 올린 영상 · 다른 주소로 두 번 받은 영상 · 같은 방송의 녹화와 다시보기).
    길이 차이 1% (최소 5초) 안 + 제목이 80% 넘게 같으면. 녹화 조각(-p2…)끼리는 빼고, 지울지는 사람이 (화면에서)"""
    rows = q("""SELECT id, video_id, title, url, live, finished, json_extract(meta, '$.duration') d, json_extract(meta, '$.channel') ch,
                       json_extract(meta, '$.size') b FROM jobs WHERE status='done'""")
    by_d, cz_by = collections.defaultdict(list), collections.defaultdict(list)
    for r in rows:
        r["n"] = norm_title(r["title"])
        r["nums"], r["ver"] = re.findall(r"\d+", r["n"]), sorted(x.lower() for x in EDITION_RE.findall(r["title"] or ""))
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
            m = None
            for i, b in enumerate(near):
                if (i < len(group) and b["id"] <= a["id"]) or abs(a["d"] - b["d"]) > max(5, max(a["d"], b["d"]) * 0.01):  # 같은 칸끼리만 번호 순서로 한 번씩 (옆 칸은 이쪽에서만 봄)
                    continue
                if a["ver"] != b["ver"] or (a["n"] != b["n"] and a["nums"] != b["nums"]):
                    continue  # 반주 판 · 리믹스 같은 다른 판, "1화" · "2화" 처럼 숫자만 다른 연재물은 다른 영상 (길이가 비슷해도)
                if a["n"] != b["n"] and 2 * min(len(a["n"]), len(b["n"])) < 0.8 * (len(a["n"]) + len(b["n"])):
                    continue  # 글자 수만으로도 80% 가 안 됨 → 견줄 것 없음 (영상 6천 개에 10초 걸리던 것을 줄임)
                if a["n"] != b["n"]:
                    m = m or difflib.SequenceMatcher(None, "", a["n"])  # 견주는 준비(두 번째 글)는 a 마다 한 번만 — 짝마다 새로 만들면 느림
                    m.set_seq1(b["n"])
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


class Pos(BaseModel):
    pos: float
    dur: float = 0


@app.put("/api/jobs/{jid}/pos")
def save_pos(jid: int, body: Pos):
    """이어보기: 보던 곳을 서버에 기억 → 다른 기기에서 열어도 그 자리에서. 끝(마지막 3%, 짧은 영상은 마지막 10% · 30초까지)까지 봤으면 '다 봄'으로 하고 처음부터.
    처음 10초 안쪽은 적지 않음 (잠깐 열어 본 것). 영상을 목록에서 지우면 같이 지움"""
    vid, pos, dur = job_row(jid)["video_id"], max(body.pos, 0), max(body.dur, 0)
    if not (pos == pos and dur == dur) or pos > 10 ** 7:  # 숫자가 아닌 값(NaN) · 말이 안 되는 값
        raise HTTPException(400, "잘못된 위치입니다")
    if dur and pos >= dur - max(dur * 0.03, min(30, dur * 0.1)):
        q("INSERT OR REPLACE INTO watched(video_id, pos, dur, t, seen) VALUES(?, 0, ?, ?, 1)", (vid, dur, time.time()))
    elif pos >= 10:
        q("INSERT INTO watched(video_id, pos, dur, t) VALUES(?,?,?,?) ON CONFLICT(video_id) DO UPDATE SET pos=excluded.pos, dur=excluded.dur, t=excluded.t, seen=0",
          (vid, pos, dur, time.time()))
    return {"ok": True}


class Seen(BaseModel):
    seen: bool


@app.put("/api/jobs/{jid}/seen")
def set_seen(jid: int, body: Seen):
    """시청 기록을 손으로 바꿈: seen = 다 본 것으로 표시 (이어서 보기에서 빠지고 다음엔 처음부터) / 아니면 그 영상의 시청 기록을 지움 (보던 곳 · 다 봄 표시 모두).
    영상 파일은 건드리지 않음. 표시한 뒤 다시 보기 시작하면 save_pos 가 '보던 중'으로 되돌림"""
    row = job_row(jid)
    vid = row["video_id"]
    if body.seen:
        q("INSERT OR REPLACE INTO watched(video_id, pos, dur, t, seen) VALUES(?, 0, ?, ?, 1)", (vid, json.loads(row["meta"] or "{}").get("duration") or 0, time.time()))
    else:
        q("DELETE FROM watched WHERE video_id=?", (vid,))
    return {"watch": (q("SELECT pos, dur, seen FROM watched WHERE video_id=?", (vid,)) or [None])[0]}


SELFTEST = {}  # 시험 녹화: {state: running | ok | fail, msg, steps: [[이름, 결과], …], t, done}
SELFTEST_LOCK = threading.Lock()


def selftest_pick():
    """시험 녹화할 방송: 지금 방송 중인 치지직 채널 중 구독하지 않은 곳 (구독 채널의 진짜 녹화와 얽히지 않게) · 성인 인증이 필요 없는 곳"""
    mine = {m.group(1) for r in q("SELECT url FROM subs") if (m := CHZZK_CH_RE.match((r["url"] or "").strip()))}
    for v in (chzzk_api("/v1/lives?size=30&sortType=POPULAR") or {}).get("data") or []:
        ch = v.get("channel") or {}
        if ch.get("channelId") and ch["channelId"] not in mine and not v.get("adult") and not recording(ch["channelId"]):
            return ch["channelId"], ch.get("channelName") or "?"
    raise RuntimeError("시험할 방송을 찾지 못했습니다 (치지직 방송 목록을 받지 못함)")


def selftest_clean(j):
    """시험 녹화의 흔적 지우기: 파일 · 폴더 · 목록 · 채팅 (받은 영상이 아니라 시험용 임시 파일)"""
    try:
        d = safe_dir(json.loads(j["opts"] or "{}").get("folder") or "")
        if os.path.basename(d) == ".selftest":
            shutil.rmtree(d, ignore_errors=True)
    except ValueError:
        pass
    q("DELETE FROM jobs WHERE id=?", (j["id"],))
    drop_extra(j["video_id"])


def selftest(sec=60):
    """시험 녹화: 지금 방송 중인 채널을 sec 초 녹화 → 중지 → mp4 로 저장 → 확인까지 진짜 녹화와 같은 길로 해 봄 (결과는 SELFTEST).
    서버에서만 생기는 문제(디스크 · 권한 · 네트워크 · 프로그램 버전)를 중요한 방송 전에 미리 알 수 있음. 끝나면 시험 파일은 지움.
    shortcut: 1분짜리라 몇 시간 녹화해야 생기는 문제(디스크가 느려 저장이 오래 걸림 등)는 못 봄"""
    steps, jid, t0 = [], None, time.time()

    def step(name, result):
        steps.append([name, result])
        SELFTEST.update(steps=steps)

    def wait(done, limit, why):
        end = time.time() + limit
        while not done():
            if time.time() > end:
                raise RuntimeError(why)
            time.sleep(1)

    row = lambda: (q("SELECT * FROM jobs WHERE id=?", (jid,)) or [{}])[0]
    try:
        cid, name = selftest_pick()
        step("방송 찾기", name)
        s = settings()
        opts = {"folder": (s["chzzk_folder"] or s["folder"]).rstrip("/") + "/.selftest"}
        safe_dir(opts["folder"])
        jid = q("INSERT INTO jobs(video_id,url,title,opts,kind,live,created) VALUES(?,?,?,?,'streams',1,?) RETURNING id",
                (f"selftest-{int(t0)}", f"https://chzzk.naver.com/live/{cid}", f"시험 녹화 ({name})", json.dumps(opts, ensure_ascii=False), t0))[0]["id"]
        SELFTEST.update(msg="녹화가 시작되기를 기다리는 중", job=jid)
        # 영상 시각이 읽히기 시작하면 녹화가 된 것. 그 전에 작업이 끝나 버리면(오류 · 목록에서 빠짐) 실패
        wait(lambda: LIVE.get(jid, {}).get("rec") or row().get("status") in (None, "error", "done", "cancelled"),
             120, "녹화가 시작되지 않았습니다 (동시 녹화 자리가 없거나 방송을 받아 오지 못함)")
        if not LIVE.get(jid, {}).get("rec"):
            raise RuntimeError(row().get("error") or "녹화가 시작되자마자 끝났습니다")
        step("녹화 시작", f"{time.time() - t0:.0f}초 만에")
        t1 = time.time()
        while LIVE.get(jid, {}).get("rec", 0) < sec and time.time() - t1 < sec + 60 and row().get("status") == "downloading":
            # 진짜 방송이 녹화 자리를 기다림 → 시험이 비켜 줌 (치지직만 — 유튜브는 자리가 따로라, 유튜브가 쉬는 중 대기하는 생방송 때문에 시험이 늘 멈췄음)
            if q("SELECT 1 FROM jobs WHERE live=1 AND status='queued' AND url LIKE '%chzzk.naver.com%' AND id!=? LIMIT 1", (jid,)):
                raise RuntimeError("진짜 방송 녹화가 시작되어 시험을 멈췄습니다 (조금 뒤 다시 해 보세요)")
            SELFTEST.update(msg=f"녹화 중 ({LIVE.get(jid, {}).get('rec', 0)}/{sec}초)")
            time.sleep(1)
        cancel(jid)  # 화면의 '중지'와 같음 → 저장
        t2 = time.time()
        SELFTEST.update(msg="mp4 로 저장하는 중")
        wait(lambda: row().get("status") != "downloading", 300, "저장이 5분 안에 끝나지 않았습니다")
        j = row()
        m, p = json.loads(j.get("meta") or "{}"), j.get("filepath")
        r = m.get("rec") or {}
        lost = sum(h[1] for h in r.get("holes") or [])
        step("녹화", f"{hms(r.get('len') or 0)} 담김 · 빈 곳 {lost:.0f}초")
        bad = [x for x in (
            j.get("status") != "done" and (j.get("error") or "완료되지 않음"),
            not (p and os.path.isfile(p)) and "녹화 파일이 없음",
            p and os.path.isfile(p) and is_ts(p) and ("mp4 로 정리되지 않음: " + (m.get("unsaved") or "")),
            (m.get("duration") or 0) < sec * 0.75 and f"저장된 길이가 짧음 ({hms(m.get('duration') or 0)})",
            (r.get("len") or 0) < sec * 0.75 and f"담긴 길이가 짧음 ({hms(r.get('len') or 0)})",
            lost > 3 and f"녹화 중 {lost:.0f}초가 비었음", m.get("check_warn")) if x]
        if bad:
            raise RuntimeError(" · ".join(bad))
        step("저장", f"{time.time() - t2:.0f}초 · {(m.get('size') or 0) / 1e6:.0f}MB · {m.get('resolution') or ''}")
        SELFTEST.update(state="ok", msg=f"정상입니다 — {sec}초 녹화해 mp4 로 저장하고 길이까지 확인했습니다")
    except Exception as e:
        SELFTEST.update(state="fail", msg=str(e)[:300])
    finally:
        try:
            if jid:
                # 아직 대기 중이면 대기열에서 먼저 뺌 — 그냥 지우면, 지우는 사이 녹화 스레드가 가져가 지워진 작업을 녹화하기 시작할 수 있음
                q("UPDATE jobs SET status='cancelled' WHERE id=? AND status='queued'", (jid,))
                for _ in range(2):  # 아직 녹화 중이면 멈춤 (두 번째는 바로 끝냄)
                    if row().get("status") == "downloading":
                        cancel(jid)
                        time.sleep(3)
                for _ in range(30):
                    if row().get("status") != "downloading" and jid not in SAVING:
                        break
                    time.sleep(1)
                if j := row():
                    selftest_clean(j)
        except Exception as e:
            log(f"시험 녹화 정리 실패: {str(e)[:100]}")
        SELFTEST.update(done=time.time())
        log(f"시험 녹화: {SELFTEST.get('msg')}")


@app.post("/api/selftest")
def selftest_start():
    """시험 녹화 시작 (1분쯤 걸림). 진행 · 결과는 GET /api/selftest"""
    busy = q(f"SELECT COUNT(*) n FROM jobs WHERE live=1 AND status IN ('queued','downloading') AND url LIKE '%chzzk.naver.com%' AND {NOT_TWIN}")[0]["n"]  # 예비 녹화는 녹화 자리를 쓰지 않음
    if busy >= min(int(settings()["chzzk_live_concurrency"]), MAX_PARALLEL):
        raise HTTPException(409, "지금은 녹화 자리가 다 차 있어 시험하지 않습니다 (녹화가 끝난 뒤에)")
    if not SELFTEST_LOCK.acquire(blocking=False):  # 한 번에 하나만 (두 번 눌러도)
        raise HTTPException(409, "이미 시험 녹화 중입니다")
    SELFTEST.clear()
    SELFTEST.update(state="running", msg="방송 중인 채널을 찾는 중", steps=[], t=time.time())

    def run():
        try:
            selftest()
        finally:
            SELFTEST_LOCK.release()
    threading.Thread(target=run, daemon=True, name="시험 녹화").start()
    return SELFTEST


@app.get("/api/selftest")
def selftest_state():
    return SELFTEST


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
        j = q("SELECT filepath, title, song FROM jobs WHERE id=? AND status!='downloading'", (jid,))
        if j:
            n = remove_files(j[0]["filepath"]) + remove_files(j[0]["song"])
            forget(jid)
            log(f"목록과 파일 삭제: {j[0]['title']} (파일 {n}개)")
        return
    j = q("SELECT filepath FROM jobs WHERE id=? AND status!='downloading'", (jid,))
    if j:
        restore_keep(j[0]["filepath"])  # 다시 받기 대기 중이던 영상이면 비켜 둔 파일을 되돌린 뒤 목록에서만 뺌
        forget(jid)


def left_behind(vid, sub_id, path):
    """'지운 영상' 기록. 지금 그 파일이 남아 있으면(목록에서만 지움 · 지우려다 못 지움) 자리와 크기를 같이 적음"""
    try:
        size = os.path.getsize(path) if path and os.path.isfile(path) else None
    except OSError:
        size = None
    q("INSERT OR REPLACE INTO removed(video_id, t, sub_id, path, size, kept) VALUES(?,?,?,?,?,?)",
      (vid, time.time(), sub_id, path if size is not None else None, size, int(size is not None)))


def forget(jid):
    """목록에서 지우고 '지운 영상'으로 기억 (구독 확인 · 점검이 다시 받지 않게). 파일을 남겨 둔 채 지웠으면 그 파일의 자리 · 크기도 적어 둠
    → 저장 폴더 읽기가 '남겨 둔 바로 그 파일'은 다시 넣지 않고, 나중에 새로 넣은 파일만 알아봄"""
    for j in q("SELECT video_id, sub_id, filepath FROM jobs WHERE id=?", (jid,)):
        left_behind(j["video_id"], j["sub_id"], j["filepath"])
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


class GroupIn(BaseModel):
    name: str
    subs: list[int] = []


def group_row(body):
    """화면에서 온 그룹 → (이름, 채널 주소들)"""
    if not body.name.strip():
        raise HTTPException(400, "이름을 적어 주세요")
    urls = [r["url"] for r in q("SELECT url FROM subs WHERE id IN (SELECT value FROM json_each(?)) ORDER BY name", (json.dumps(body.subs),))]
    if not urls:
        raise HTTPException(400, "채널을 하나 이상 골라 주세요")
    return body.name.strip()[:80], json.dumps(urls, ensure_ascii=False)


@app.get("/api/groups")
def groups():
    """구독 그룹 [{id, name, subs: 구독 번호들}]. 한 채널이 여러 그룹에 들어갈 수 있음"""
    out = q("SELECT id, name, urls FROM sub_groups ORDER BY name COLLATE NOCASE, id")
    ids = {r["url"]: r["id"] for r in q("SELECT id, url FROM subs")}
    return [{"id": g["id"], "name": g["name"], "subs": [ids[u] for u in json.loads(g["urls"]) if u in ids]} for g in out]


@app.post("/api/groups")
def add_group(body: GroupIn):
    return q("INSERT INTO sub_groups(name, urls) VALUES(?,?) RETURNING id, name", group_row(body))[0]


@app.put("/api/groups/{gid}")
def edit_group(gid: int, body: GroupIn):
    was = q("SELECT urls FROM sub_groups WHERE id=?", (gid,))
    if not was:
        raise HTTPException(404)
    name, urls = group_row(body)
    have = {r["url"] for r in q("SELECT url FROM subs")}  # 지금 구독에 없는 채널은 화면에 안 보임 → 고칠 때 빠지지 않게 (다시 구독하면 그 자리로)
    q("UPDATE sub_groups SET name=?, urls=? WHERE id=?", (name, json.dumps(json.loads(urls) + [u for u in json.loads(was[0]["urls"]) if u not in have], ensure_ascii=False), gid))


@app.delete("/api/groups/{gid}")
def del_group(gid: int):
    """그룹만 지움 (구독 · 영상은 그대로)"""
    q("DELETE FROM sub_groups WHERE id=?", (gid,))


def post_chs(sub):
    """'3,7' → 그 구독들의 게시글이 달린 채널 주소"""
    ids = sub_ids(sub)
    return [b for r in q(f"SELECT url FROM subs WHERE id IN ({','.join('?' * len(ids))})", ids) if (b := channel_base(r["url"]))] or [""]


@app.get("/api/posts")
def posts(sub: str, when: str = "", search: str = "", gone: bool = False, page: int = 1, pics: bool = False):
    """스트리머 페이지의 게시글 (새것부터 10개씩 · pics = 받아 둔 사진이 있는 글만 30개씩) → {posts, total, all, gone, months: [[묶음, 개수]]}. when = '2026-10' · 해만 아는 옛 글은 '2025'"""
    chs = post_chs(sub)
    by = "ord" if len(chs) == 1 else "t"  # 차례(ord)는 채널마다 따로 → 여러 채널을 모아 볼 때는 올린 때로
    ym = "strftime(CASE prec WHEN 2 THEN '%Y' ELSE '%Y-%m' END, t, 'unixepoch', 'localtime')"
    base, args, per = f"FROM posts WHERE ch IN ({','.join('?' * len(chs))})", list(chs), 30 if pics else 10
    if pics:
        base += " AND EXISTS (SELECT 1 FROM json_each(data, '$.files') f WHERE f.value IS NOT NULL)"
    months = [[r["m"], r["n"]] for r in q(f"SELECT {ym} m, COUNT(*) n {base} GROUP BY m ORDER BY MAX({by}) DESC", args)]
    n_gone = q(f"SELECT COUNT(*) n {base} AND gone IS NOT NULL", args)[0]["n"]
    if when:
        base, args = base + f" AND {ym}=?", args + [when]
    if search.strip():
        base, args = base + " AND instr(lower(text || COALESCE(json_extract(data, '$.share.x'), '')), lower(?))", args + [search.strip()]
    if gone:
        base += " AND gone IS NOT NULL"
    who = {channel_base(r["url"]): r["name"] for r in q("SELECT url, name FROM subs")} if len(chs) > 1 else {}  # 모아 볼 때만 누구 글인지
    rows = q(f"SELECT id, ch, t, prec, text, data, gone {base} ORDER BY {by} DESC, ord DESC LIMIT {per} OFFSET ?", args + [(max(page, 1) - 1) * per])
    for r in rows:
        d = json.loads(r.pop("data"))
        r["who"] = who.get(r.pop("ch"))
        r |= {k: d[k] for k in ("poll", "video", "share", "member", "edits") if d.get(k)}
        r["imgs"] = [bool(f) for f in ((d.get("files") or []) + [None] * len(d.get("imgs") or []))[:len(d.get("imgs") or [])]]
        if r.get("video"):
            j = q("SELECT id, title, json_extract(meta, '$.duration') duration FROM jobs WHERE video_id=? AND status='done'", (r["video"]["id"],))
            r["video"] |= {"jid": j[0]["id"], "title": j[0]["title"], "duration": j[0]["duration"]} if j else {}
    return {"posts": rows, "total": q(f"SELECT COUNT(*) n {base}", args)[0]["n"], "all": sum(n for _, n in months), "gone": n_gone, "months": months}


def post_hits(where, args, n):
    """여러 채널의 게시글에서 고르기 (홈의 새 게시글 · 통합 찾기) → [{id, t, prec, text, who, sub: 그 사람의 구독 번호들, pic}] 새것부터. 지금 구독한 채널만"""
    by = {}
    for s in q("SELECT id, url, name FROM subs ORDER BY name"):
        by.setdefault(channel_base(s["url"]), s)
    rows = q(f"SELECT id, ch, t, prec, substr(text, 1, 300) AS text, json_extract(data, '$.files[0]') AS pic FROM posts WHERE ch IN (SELECT value FROM json_each(?)) AND {where} ORDER BY t DESC, ord DESC LIMIT ?",
             (json.dumps([u for u in by if u]), *args, n))
    for r in rows:
        s = by[r.pop("ch")]
        r |= {"who": s["name"], "pic": bool(r["pic"]), "sub": ",".join(str(x["id"]) for x in q("SELECT id FROM subs WHERE name=? ORDER BY name, id", (s["name"],)))}
    return rows


@app.get("/api/posts/new")
def new_posts():
    """홈의 '새 게시글': 이레 안에 올라온 글 4개까지. 날까지 아는 글만 (켤 때 한꺼번에 들어온 옛 글은 새 글이 아님)"""
    return post_hits("prec=0 AND t>?", (time.time() - 7 * 86400,), 4)


@app.get("/api/posts/days")
def post_days(ym: str, sub: str = ""):
    """달력의 게시글: 그 달(YYYYMM)에 올라온 글. 날까지 아는 글만 ('2개월 전'처럼만 아는 옛 글은 어느 날인지 몰라 빠짐)"""
    chs = post_chs(sub) if sub else None
    rows = post_hits("prec=0 AND strftime('%Y%m', t, 'unixepoch', 'localtime')=?" + (f" AND ch IN ({','.join('?' * len(chs))})" if chs else ""), [ym, *(chs or [])], 2000)
    return [r | {"day": time.strftime("%Y%m%d", time.localtime(r["t"]))} for r in rows]


@app.get("/api/posts/{pid}/img/{n}")
def post_img(pid: str, n: int, small: bool = False):
    """게시글 사진. small = 화면용으로 줄인 것 (원본은 한 장에 10MB 가 넘기도 해 휴대폰이 버거움) — 처음 볼 때 만들어 설정 폴더에 둠. 지워도 다시 만듦"""
    r = q("SELECT json_extract(data, '$.files') f FROM posts WHERE id=?", (pid,))
    files = json.loads(r[0]["f"] or "[]") if r else []
    if not (1 <= n <= len(files)) or not files[n - 1] or not os.path.isfile(files[n - 1]):
        raise HTTPException(404, "게시글 사진 없음")
    p = files[n - 1]
    if small and not p.endswith(".gif"):  # 움직이는 그림은 그대로
        p = small_pic(p, os.path.join(CONFIG, "post-small", f"{pid}-{n}.jpg"), 1280)
    return FileResponse(p, headers={"Cache-Control": "private, max-age=86400", "Content-Security-Policy": "sandbox"})


@app.get("/api/channel")
def channel(sub: str):
    """스트리머 페이지 머리: 지금 배너 · 설명 · 링크 + 전에 쓰던 것(old). 유튜브와 치지직을 함께 구독한 사람은 유튜브 것 먼저"""
    ids = [int(x) for x in sub.split(",") if x.isdigit()][:20]
    out = None
    for u in sorted((r["url"] for r in q(f"SELECT url FROM subs WHERE id IN ({','.join('?' * len(ids)) or 'NULL'})", ids)), key=lambda u: not channel_base(u)):
        rows = [json.loads(r["data"]) | {"id": r["id"], "t": r["t"], "img": os.path.isfile(chan_file(r["id"], "jpg")), "loop": os.path.isfile(chan_file(r["id"], "mp4"))}
                for r in q("SELECT * FROM chans WHERE ch=? ORDER BY id DESC LIMIT 50", (channel_base(u) or u,))]
        if rows and (not out or not (out["desc"] or out["img"])):
            out = rows[0] | {"url": u, "old": rows[1:]}
    return out or {}


@app.get("/api/channel/{cid}/{kind}")
def channel_file(cid: int, kind: str):
    p = chan_file(cid, {"img": "jpg", "loop": "mp4"}.get(kind, "x"))
    if not os.path.isfile(p):
        raise HTTPException(404, "배너 없음")
    return FileResponse(p, media_type="video/mp4" if kind == "loop" else "image/jpeg", headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})


@app.get("/api/tabs")
def tabs(sub: str):
    """스트리머 페이지: 탭마다 영상 수 {videos, shorts, streams, music, gone} + 길이 합(secs) · 가장 오래된 날(since) — 받아 둔 것만.
    (구독 목록에 실으면 구독 화면이 5초마다 모든 영상 정보를 풀어 읽게 됨)"""
    ids = sub_ids(sub)
    keys = ("videos", "shorts", "streams", "music", "gone")
    chs = post_chs(sub)
    return {"posts": q(f"SELECT COUNT(*) n FROM posts WHERE ch IN ({','.join('?' * len(chs))})", chs)[0]["n"]} | q(f"SELECT {', '.join(f'COALESCE(SUM({VIEWS[k]}), 0) AS {k}' for k in keys)}, "
             f"COALESCE(SUM(json_extract(meta, '$.duration')), 0) AS secs, MIN({DAY}) AS since FROM jobs "
             f"WHERE status='done' AND sub_id IN ({','.join('?' * len(ids))})", ids)[0]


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
    if not q("INSERT OR IGNORE INTO subs(url,name,avatar,max_height,folder,kinds,interval_min,title_inc,title_exc,min_min,music_names,whole) VALUES(?,?,?,?,?,?,?,?,?,?,?,?) RETURNING id",
             (url, name, avatar, o["max_height"], o["folder"], kinds, iv, *flt, body.music_names.strip()[:200], int(body.whole or body.backfill))):  # 스케줄러가 1분 내 확인
        raise HTTPException(409, f"이미 구독 중입니다: {name}")  # 예전엔 아무 일도 안 하고 '구독했습니다'라고 했음
    log(f"구독 추가: {name}")
    link_subs()  # 이 채널의 영상을 이미 받아 뒀으면 바로 이음
    if body.whole or body.backfill:
        start_backfill(q("SELECT * FROM subs WHERE url=?", (url,))[0])
    return {"name": name}


def backfill(sub):
    """구독 채널의 기존 영상 전부를 최근 것부터 대기열에 추가 (평소 확인은 최신 몇 개만 봄).
    유튜브는 하루 최대 개수 한도대로 며칠에 걸쳐 받음. 치지직 생방송 주소는 목록이 아니라 제외"""
    total = 0
    for u in sub_urls(sub):
        if CHZZK_CH_RE.match(u) and "/live" in u:
            continue
        try:
            entries, _, kind = list_entries(u)
            if not q("SELECT 1 FROM subs WHERE id=? AND whole=1", (sub["id"],)):
                return log(f"기존 영상 가져오기 멈춤 (전부 받기를 껐거나 구독을 지움): {sub['name']}")  # 목록을 읽는 사이(몇 분) 바뀜
            total += add_entries(entries, kind, sub["id"], skip_removed=False, pri=-1)  # 목록이 최신순이라 최근 영상부터 · 사용자가 누른 것이라 지운 영상도 · 새로 올라오는 영상보다는 뒤에
        except Exception as e:
            if "does not have a" not in str(e):  # 숏츠/라이브 탭이 없는 채널은 정상
                log(f"기존 영상 가져오기 실패: {sub['name']} — {str(e)[:120]}")
    log(f"기존 영상 가져오기: {sub['name']} — {total}개 추가 (최근 영상부터)")


def start_backfill(sub):
    threading.Thread(target=backfill, args=(sub,), daemon=True).start()


@app.post("/api/subs/{sid}/backfill")
def backfill_sub(sid: int):
    sub = q("SELECT * FROM subs WHERE id=?", (sid,))
    if not sub:
        raise HTTPException(404)
    q("UPDATE subs SET whole=1 WHERE id=?", (sid,))  # 전부 받기로 한 채널 → 그 뒤로도 전체 점검이 빠진 영상을 채움
    start_backfill(sub[0])
    log(f"기존 영상 가져오는 중: {sub[0]['name']}")


@app.put("/api/subs/{sid}")
def update_sub(sid: int, body: Opts):  # 이후 다운로드부터 적용 (대기 중인 영상 포함)
    o, (kinds, iv, flt) = clean_opts(body), clean_sub(body)
    was = q("SELECT * FROM subs WHERE id=?", (sid,))
    q("UPDATE subs SET max_height=?, folder=?, kinds=?, interval_min=?, title_inc=?, title_exc=?, min_min=?, music_names=?, whole=? WHERE id=?",
      (o["max_height"], o["folder"], kinds, iv, *flt, body.music_names.strip()[:200], int(body.whole), sid))
    if was and body.whole and not was[0]["whole"]:
        start_backfill(q("SELECT * FROM subs WHERE id=?", (sid,))[0])
    elif was and was[0]["whole"] and not body.whole:  # 전체 받기를 끔 → 아직 안 받은 밀린 영상은 대기에서 빼고 '구독 전 영상'으로 적음 (다음 확인이 다시 넣지 않게)
        out = q("DELETE FROM jobs WHERE sub_id=? AND status='queued' AND pri<0 AND filepath IS NULL AND kind!='music' AND song IS NULL RETURNING video_id", (sid,))
        for r in out:
            q("INSERT OR IGNORE INTO seen(key, t) VALUES(?,?)", (f"old:{sid}:{r['video_id']}", time.time()))
        if out:
            log(f"채널 전체 받기를 끔 → 대기 중이던 옛 영상 {len(out)}개를 뺌: {was[0]['name']}")


@app.post("/api/subs/{sid}/check")
def check_now(sid: int):
    q("UPDATE subs SET music_at=0, posts_at=0 WHERE id=?", (sid,))  # 게시글도 · 발표곡도 지금 다시 찾음 (따로 도는 스레드를 깨움)
    MUSIC_WAKE.set()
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
    q("DELETE FROM upcoming WHERE sub_id=?", (sid,))
    # 남는 영상(받은 것 · 받는 중)은 구독 연결을 끊음. 구독 번호는 다시 쓰이므로, 안 끊으면 다음에 추가한 다른 채널의
    # 영상으로 잡혀 그 채널 목록에 섞이고 · 그 채널의 저장 폴더 설정을 따르고 · 점검이 '원본 사라짐'으로 잘못 표시했음
    q("UPDATE jobs SET sub_id=NULL WHERE sub_id=?", (sid,))
    q("DELETE FROM subs WHERE id=?", (sid,))
    q("DELETE FROM seen WHERE key LIKE ? OR key LIKE ? OR key=?", (f"base:{sid}:%", f"old:{sid}:%", f"songs2:{sid}"))  # 구독 번호는 다시 쓰임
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


def upcoming_rows(lo, hi):
    """다가오는 방송 가운데 시작 시각이 lo ~ hi 인 것 (시작해서 목록에 들어온 것은 빼고)"""
    return q("""SELECT u.video_id, u.sub_id, u.url, u.title, u.thumb, u.start, s.name FROM upcoming u LEFT JOIN subs s ON s.id=u.sub_id
                WHERE u.start BETWEEN ? AND ? AND u.video_id NOT IN (SELECT video_id FROM jobs) ORDER BY u.start""", (lo, hi))


def soon_warnings(disks, now=None):
    """30분 안에 시작하는 예약 방송이 있으면 미리 확인 — 저장 공간 · 로그인에 문제가 있을 때만 알림 줄에 (방송이 시작한 뒤에 알면 늦음)"""
    now = now or time.time()
    rows = upcoming_rows(now, now + 1800)
    if not rows:
        return []
    exp = login_info("youtube").get("expires")
    bad = [w for w in (any(d["low"] for d in disks) and "남은 공간이 부족합니다", exp and exp < now and "유튜브 로그인이 만료됐습니다 (멤버십 방송이면 다시 로그인)") if w]
    return [f"{time.strftime('%H:%M', time.localtime(rows[0]['start']))} 에 시작하는 방송({rows[0]['name'] or rows[0]['title']}) 전에 확인: {' · '.join(bad)}"] if bad else []


@app.get("/api/upcoming")
def upcoming():
    """다가오는 방송 (홈 · 달력). 시작 시각이 30분 지난 것까지 — 방송은 흔히 늦게 시작함"""
    return upcoming_rows(time.time() - 1800, time.time() + 90 * 86400)


def program_check():
    """프로그램 파일이 릴리스 때 것과 같은지: manifest.json(파일 이름 → sha256, 릴리스 때 적어 둠)과 견줘 다르거나 없는 파일 이름들.
    덮어쓰다 빠진 파일 · 받다 깨진 파일 · 손으로 고친 파일을 알림 (고치지는 않음). manifest.json 이 없으면 확인하지 못함 → None"""
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        with open(os.path.join(here, "manifest.json"), encoding="utf-8") as f:
            want = json.load(f)
    except (OSError, ValueError):
        return None
    bad = []
    for name, digest in sorted(want.items()):
        try:
            with open(os.path.join(here, name), "rb") as f:
                same = hashlib.sha256(f.read()).hexdigest() == digest
        except OSError:
            same = False
        if not same:
            bad.append(name)
    return bad


def setting_warnings(s, disks):
    """화면에 보일 '위험한 설정' 안내"""
    w = []
    if STATE.setdefault("program", [program_check()])[0]:  # 켤 때 한 번만 읽음 (파일은 이미지 안에 있어 도는 중에는 안 바뀜)
        w.append(f"프로그램 파일이 릴리스 때와 다릅니다: {', '.join(STATE['program'][0])} — 새 버전 파일을 다시 덮어쓰고 빌드하세요 (리눅스 · 맥: sh update.sh)")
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


PACE = {"at": 0}


def pace():
    """최근 30일에 받은 양: {days: 며칠 치인지, per: {디스크: 하루 평균 바이트}}. 받기 시작한 지 사흘이 안 됐으면 어림이 안 되므로 비움. 30분마다 다시 셈"""
    now = time.time()
    if now - PACE["at"] > 1800:
        first = q("SELECT MIN(finished) t FROM jobs WHERE status='done'")[0]["t"] or now
        days, per, dev = min(30, (now - first) / 86400), {}, {}
        for r in q("SELECT filepath p, json_extract(meta, '$.size') b FROM jobs WHERE status='done' AND filepath IS NOT NULL AND finished>=?", (now - 30 * 86400,)) if days >= 3 else ():
            d = os.path.dirname(r["p"])
            if d not in dev:
                try:
                    dev[d] = os.stat(d).st_dev
                except OSError:
                    dev[d] = None
            per[dev[d]] = per.get(dev[d], 0) + (r["b"] or 0) / days
        PACE.update(at=now, days=round(days), per=per)
    return PACE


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
            low, per = float(s["min_free_gb"]) * 1e9, pace()["per"].get(os.stat(p).st_dev, 0)
            disks.append({"path": p, "total": shutil.disk_usage(p).total, "free": free, "per": per, "days": PACE["days"],
                          "fill": max(0, free - low) / per if per else None,  # 최근처럼 받으면 며칠 뒤에 새 받기가 멈추는지
                          "low": free < low})  # 새 다운로드 멈추는 기준 아래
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
        "app_version": APP_VERSION, "updates": STATE.get("updates"), "ytdlp": ytdlp_state(), "password": bool(PASSWORD),
        "posts": posts_state(),  # 게시글 받는 현황
        "speech": {"mode": s["speech"], **SPEECH},  # 말한 내용 받아쓰기
        "sums": q("SELECT COUNT(*) AS n, COALESCE(SUM(bad IS NOT NULL), 0) AS bad, (SELECT COUNT(DISTINCT filepath) FROM jobs WHERE status='done' AND filepath IS NOT NULL) AS total FROM sums")[0],  # 파일 지문
        "program": STATE.setdefault("program", [program_check()])[0],  # 프로그램 파일 확인: [] = 릴리스 때와 같음 · [이름…] = 다른 파일 · None = 확인 못 함
        "env": STATE.setdefault("env", host_env())[1],  # 실행 환경 (윈도우 · 맥 · 시놀로지 · 리눅스)
        # 확인(숨기기)하지 않은 오류만. '다시 받기 실패 → 기존 파일 보존' 처럼 완료인데 남은 안내도 포함
        "errors": q(f"SELECT id, title, error FROM jobs WHERE {NEW_ERR} ORDER BY id DESC LIMIT 10"),
        "errors_new": q(f"SELECT COUNT(*) n FROM jobs WHERE {NEW_ERR}")[0]["n"],
        "warnings": soon_warnings(disks) + setting_warnings(s, disks),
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
def audit_now():  # 구독 확인 스레드가 바로 실행. 직접 누른 점검은 채널 전체를 견줌
    STATE["audit_now"] = STATE["audit_full"] = True
    STATE.pop("audit_cache", None)
    WAKE.set()


@app.post("/api/jobs/{jid}/redownload")
def redownload(jid: int):  # 기존 파일과 딸린 파일(썸네일·자막·nfo) 지우고 다시 받기
    if jid in SAVING or jid in MERGING:
        raise HTTPException(409, "녹화를 저장하거나 합치는 중입니다 (끝난 뒤에)")
    j = q("SELECT filepath, live, url, video_id, live_open FROM jobs WHERE id=? AND status!='downloading'", (jid,))
    if j and j[0]["video_id"].startswith("file-"):
        raise HTTPException(400, "폴더에서 찾은 파일이라 원본 주소를 몰라 다시 받을 수 없습니다")
    if j and j[0]["live"] and j[0]["filepath"] and os.path.isfile(j[0]["filepath"]):
        # 끝난 방송은 다시 녹화할 수 없음 → 지우면 녹화본만 사라짐 (예전엔 지운 뒤 '방송 중이 아님' 오류로 녹화를 잃었음)
        raise HTTPException(400, "생방송 녹화는 다시 받을 수 없습니다 (끝난 방송은 다시 녹화 안 됨 · 녹화 파일만 지워짐). 치지직 '다시보기' 주소로 받으세요")
    if j and j[0]["live"] and (m := re.search(r"chzzk\.naver\.com/live/([0-9a-f]{32})", j[0]["url"] or "")):
        # 치지직 생방송 주소는 채널마다 하나 → 그 방송이 끝난 뒤의 '다시 받기'는 지금 하는 다른 방송을 옛 제목으로 녹화했음
        # (녹화 뒤 정리가 실패해 파일 경로 없이 '오류'가 된 카드는 위 조건을 빠져나갔음). 같은 방송 = 방송 번호 또는 시작 시각이 같음
        try:
            cur = chzzk_live(m.group(1))
        except Exception:
            cur = []
        if not any(c["id"] == part_of(j[0]["video_id"])[0] or (c.get("open_date") and c.get("open_date") == j[0]["live_open"]) for c in cur):
            raise HTTPException(400, "그 방송은 끝났거나 지금 확인할 수 없어 다시 녹화하지 않습니다. 치지직 '다시보기' 주소로 받으세요")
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
                   f"메모리 {int(rss) // 1024}MB 실행 {(up - int(st[19]) / hz) / 60:.0f}분\n  "
                   # '-cookies' · '-headers' 다음 칸은 값만 따로 와서('이름=값; …') 위 규칙에 안 걸림 → 통째로 가림 (yt-dlp 가 ffmpeg 에 로그인 쿠키를 이렇게 넘김)
                   + " ".join("***" if i and cmd[i - 1] in ("-cookies", "-headers") else hide_secret(a) for i, a in enumerate(cmd)))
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
            j["meta"] = {k: m[k] for k in ("check_warn", "unsaved", "rec", "size", "duration", "resolution", "vcodec") if k in m}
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


VER_RE = re.compile(r"\d{4}\.\d{1,2}\.\d{1,2}(\.\d+)?")  # yt-dlp 버전 꼴 (시작 스크립트가 pip 명령에 넣으므로 다른 글자는 안 받음)


def ytdlp_state():
    """yt-dlp 고정 상태: pin = 고정한 버전(없으면 None), prev = 되돌릴 수 있는 바로 전 버전 (시작 확인을 통과했던 것), bad = 치튜브를 못 켜서 건너뛴 버전"""
    def read(name):
        try:
            return [v for v in open(os.path.join(CONFIG, name), encoding="utf-8").read().split() if VER_RE.fullmatch(v)]
        except OSError:
            return []
    cur = yt_dlp.version.__version__
    return {"pin": (read("ytdlp_pin") or [None])[0], "bad": (read("ytdlp_bad") or [None])[0],
            "prev": next((v for v in reversed(read("ytdlp_versions")) if ver(v) != ver(cur)), None)}


class Pin(BaseModel):
    version: str = ""


@app.post("/api/ytdlp/pin")
def ytdlp_pin(body: Pin, after: bool = False, now: bool = False):
    """yt-dlp 를 이전 버전으로 되돌려 고정 (새 버전에서 받기가 안 될 때). version 을 비우면 고정을 풀고 다시 최신으로.
    재시작해야 바뀜 → 바로 재시작 (녹화 중이면 updates_apply 와 같이 409 · after · now)"""
    v, f = body.version.strip(), os.path.join(CONFIG, "ytdlp_pin")
    if v and not VER_RE.fullmatch(v):
        raise HTTPException(400, "yt-dlp 버전 꼴이 아닙니다 (예: 2026.12.12)")
    if (n := live_recording()) and not (after or now):  # 재시작을 못 하면 고정도 적지 않음 — 적어 두면 다음 예기치 않은 재시작 때 말없이 적용됨
        raise HTTPException(409, f"생방송 {n}개를 녹화 중입니다")
    if v:
        with open(f + ".tmp", "w", encoding="utf-8") as fh:
            fh.write(v + "\n")
        os.replace(f + ".tmp", f)
        log(f"yt-dlp 를 {v} 로 되돌려 고정 (재시작 뒤 적용)")
    else:
        rm(f)
        rm(os.path.join(CONFIG, "ytdlp_bad"))  # 건너뛰던 버전도 다시 시도 (그사이 치튜브를 새 버전으로 올렸을 수 있음)
        log("yt-dlp 고정을 풂 → 재시작 뒤 최신으로")
    return updates_apply(after, now)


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
           "chat": {"off", "live", "all"}, "comments": {"0", "20", "100", "500"}, "upgrade": {"0", "1"}, "speech": {"off", "base", "small"}}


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
    if k in ("folder", "music_folder"):
        try:
            safe_dir(v)
        except ValueError as e:
            return str(e)
    p, _, base = k.partition("_")
    if p in PLATFORMS and base in OVERRIDES:  # 탭별 기본값: 비우면 공통 설정, 아니면 공통 항목과 같은 규칙
        return bad_setting(base, v) if v else None
    return None


SUB_COLS = ("url", "name", "avatar", "enabled", "max_height", "folder", "kinds", "interval_min", "title_inc", "title_exc", "min_min", "whole", "music_names")


@app.post("/api/library/scan")
def library_scan():
    """'폴더 다시 읽기': 저장 폴더에 넣어 둔 영상을 목록에 (목록에서 지웠던 영상도 다시). 뒤에서 돌고 결과는 기록 · 상태에"""
    def work():
        try:
            res = ran = scan_library(manual=True, limit=5000)
            while res and res.get("more"):  # 5,000개가 넘으면 남은 것도 이어서 (예전엔 다시 눌러야 했음)
                res = scan_library(manual=True, limit=5000)
            if ran is not None:
                retry_unsaved()
        except Exception as e:
            log(f"저장 폴더 읽기 실패: {str(e)[:150]}")
    threading.Thread(target=work, daemon=True, name="저장 폴더 읽기").start()
    log("저장 폴더 다시 읽는 중")


@app.get("/api/backup/db")
def backup_download():
    """가장 최근 자동 백업 내려받기 (목록 · 구독 · 설정이 든 DB. 로그인 정보는 없음)"""
    if not (b := backups()):
        raise HTTPException(404, "아직 자동 백업이 없습니다 (켠 뒤 한 시간 안에 처음 만듭니다)")
    return FileResponse(b[-1], filename=os.path.basename(b[-1]), media_type="application/gzip")


@app.get("/api/summary")
def summary():
    """현황 화면 요약: 어제 · 오늘 녹화한 방송 · 받은 영상 · 문제, 스스로 고친 일(최근 7일), 자동 백업"""
    day0 = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    size, dur = "COALESCE(SUM(json_extract(meta, '$.size')), 0)", "COALESCE(SUM(json_extract(meta, '$.duration')), 0)"

    def day(a, b):
        rng = "finished >= ? AND finished < ?"
        return {"rec": q(f"""SELECT COUNT(*) n, {dur} sec, {size} b,
                                    COALESCE(SUM({CUT_SQL} OR COALESCE(json_array_length(json_extract(meta, '$.rec.holes')), 0) > 0), 0) cut,
                                    COALESCE(SUM(json_extract(meta, '$.unsaved') IS NOT NULL OR json_extract(meta, '$.check_warn') IS NOT NULL), 0) warn
                             FROM jobs WHERE status='done' AND live=1 AND {rng}""", (a, b))[0],
                "dl": q(f"SELECT COUNT(*) n, {size} b FROM jobs WHERE status='done' AND COALESCE(live,0)=0 AND json_extract(meta, '$.imported') IS NULL AND {rng}", (a, b))[0],
                "err": q(f"SELECT COUNT(*) n FROM jobs WHERE status='error' AND {rng}", (a, b))[0]["n"]}
    b = backups()
    return {"yesterday": day(day0 - 86400, day0), "today": day(day0, time.time() + 1), "events": events(),
            "backup": {"n": len(b), "last": os.path.getmtime(b[-1]) if b else None, "size": os.path.getsize(b[-1]) if b else 0},
            "scan": STATE.get("scan")}


@app.get("/api/backup")
def backup():
    """설정·구독 목록을 파일로 (로그인 정보는 비밀번호와 같아서 넣지 않음, 받은 영상 목록도 제외)"""
    data = {"app": "chitube", "version": APP_VERSION, "settings": settings(),
            "subs": q(f"SELECT {','.join(SUB_COLS)} FROM subs ORDER BY id"),
            "groups": [{"name": g["name"], "urls": json.loads(g["urls"])} for g in q("SELECT name, urls FROM sub_groups ORDER BY id")]}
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
            txt(sub.get("title_inc")), txt(sub.get("title_exc")), txt(sub.get("min_min")) if digits(txt(sub.get("min_min"))) else "",
            int(sub.get("whole") in (1, "1", True)), txt(sub.get("music_names"))[:200])


@app.post("/api/restore")
def restore(body: dict):
    """백업 파일 불러오기: 설정은 덮어쓰고(잘못된 값은 건너뜀), 구독 · 그룹은 없는 것만 추가"""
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
    for g in body.get("groups") if isinstance(body.get("groups"), list) else []:  # 이름이 같은 그룹이 이미 있으면 그대로 둠
        if isinstance(g, dict) and isinstance(n := g.get("name"), str) and n.strip() and isinstance(g.get("urls"), list):
            if urls := [u for u in g["urls"] if isinstance(u, str)]:
                q("INSERT INTO sub_groups(name, urls) SELECT ?1, ?2 WHERE NOT EXISTS (SELECT 1 FROM sub_groups WHERE name=?1)", (n.strip()[:80], json.dumps(urls, ensure_ascii=False)))
    log(f"백업 불러옴: 설정 {len(sets)}개, 구독 {added}개 추가")
    link_subs()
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
    was = settings()
    for k, v in body.items():
        if k in DEFAULTS:
            q("INSERT OR REPLACE INTO settings VALUES(?,?)", (k, str(v).strip()))
    if diff := [f"{k}: {was[k] or '(비움)'} → {v or '(비움)'}" for k, v in body.items() if was[k] != v]:
        note("설정 바꿈: " + " · ".join(diff))
    return settings()
