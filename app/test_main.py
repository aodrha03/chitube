import io
import json
from main import BOT_RE, DEFAULTS, next_check, normalize, resolve, safe_dir, sub_urls

sub = {"url": "https://www.youtube.com/@abc/videos", "kinds": "videos,shorts,streams"}
assert sub_urls(sub) == [f"https://www.youtube.com/@abc/{k}" for k in ("videos", "shorts", "streams")]
assert sub_urls({"url": "https://www.youtube.com/@abc", "kinds": None}) == ["https://www.youtube.com/@abc/videos"]
assert sub_urls({"url": "https://www.youtube.com/playlist?list=PL1", "kinds": "shorts"}) == ["https://www.youtube.com/playlist?list=PL1"]
assert next_check({"last_checked": 1000, "interval_min": "5"}, DEFAULTS) == 1000 + 30 * 60  # 최소 30분 강제
assert next_check({"last_checked": 1000, "interval_min": ""}, DEFAULTS) == 1000 + 360 * 60
assert BOT_RE.search("ERROR: Sign in to confirm you're not a bot") and BOT_RE.search("HTTP Error 429: Too Many Requests")
assert not BOT_RE.search("Video unavailable. This video is private")

assert normalize("https://www.youtube.com/@abc") == "https://www.youtube.com/@abc/videos"
assert normalize("https://www.youtube.com/@abc/") == "https://www.youtube.com/@abc/videos"
assert normalize("https://www.youtube.com/@abc/shorts") == "https://www.youtube.com/@abc/shorts"
assert normalize(" https://www.youtube.com/watch?v=x ") == "https://www.youtube.com/watch?v=x"

from main import ver
assert ver("2026.08.19") == (2026, 8, 19) and ver("deno 2.9.7 (stable, aarch64)") == (2, 9, 7)
assert ver("v2.10.0") > ver("deno 2.9.7") and ver("2026.10.1") > ver("2026.08.19")

# 기본 → 유튜버 → 영상 순서로 덮어쓰기, 빈 값은 무시
r = resolve(DEFAULTS, {"quality": "small", "max_height": "720", "folder": "키즈"}, {"max_height": ""})
assert (r["max_height"], r["folder"]) == ("720", "키즈") and "quality" not in r  # 화질 설정은 2.0.0 에서 없어짐 (예전 값이 와도 무시)

# 저장 경로: 상대 경로 → 다운로드 폴더 아래, '/' 로 시작 → 서버 절대 경로 (컨테이너의 /host 아래)
import tempfile, main as _m
_m.HOST = tempfile.mkdtemp()  # compose 의 서버 루트 연결(/:/host) 대신
assert safe_dir("") == "/downloads" and safe_dir("a/b") == "/downloads/a/b"
assert safe_dir("/volume1/video/YouTube") == _m.HOST + "/volume1/video/YouTube"
for bad in ("..", "../etc", "a/../../x", "/../etc", "/a/../../etc"):
    try:
        safe_dir(bad)
        raise AssertionError(bad)
    except ValueError:
        pass
# 점검: 놓친 영상 판정 (유튜브 목록은 최신순)
from datetime import datetime
from main import audit_due, find_missing, next_audit
ids = ["n1", "n2", "a", "n3", "b", "old1", "old2"]
assert find_missing(ids, {"a", "b"}, 15) == ["n1", "n2", "n3"]  # 받은 것 중 가장 오래된 b 보다 새로운 것만
assert find_missing(ids, set(), 3) == ["n1", "n2", "a"]          # 기록 없으면 최신 limit 개
assert find_missing(ids, set(ids), 15) == []
now = datetime(2026, 10, 18, 10, 0)
four = datetime(2026, 10, 18, 4, 0).timestamp()
assert audit_due([4, 16], 0, now) and audit_due([4, 16], four - 1, now)
assert not audit_due([4, 16], four, now) and not audit_due([], 0, now)
assert next_audit([4, 16], now) == datetime(2026, 10, 18, 16, 0).timestamp()
assert next_audit([4], now) == datetime(2026, 10, 19, 4, 0).timestamp() and next_audit([], now) is None
# Plex 에피소드 번호: 같은 날 영상은 순번으로 구분, 다시 받으면 기존 번호 유지
import tempfile
from main import episode_code
d = tempfile.mkdtemp()
assert episode_code(d, "20180425", "A") == "s2018e042501"
for n in ("s2018e042501 - 2018-04-25 - x [A]", "s2018e042502 - 2018-04-25 - y [B]", "s2018e060501 - 2018-06-05 - z [C]"):
    open(f"{d}/채널 - {n}.mp4", "w").close()
assert episode_code(d, "20180425", "B") == "s2018e042502"   # 다시 받기
assert episode_code(d, "20180425", "N") == "s2018e042503"   # 같은 날 새 영상
assert episode_code(d, "20180605", "N") == "s2018e060502" and episode_code(d, "20181231", "N") == "s2018e123101"
# 설정 검증: 잘못된 값이 저장되면 작업 스레드가 int() 에서 멈췄음
from main import bad_setting
assert bad_setting("daily_limit", "") and bad_setting("daily_limit", "abc") and bad_setting("concurrency", "21")
assert not bad_setting("daily_limit", "100") and not bad_setting("sleep_requests", "0.5")
assert bad_setting("subtitles", "vp9") and not bad_setting("subtitles", "manual")
assert bad_setting("rate_limit", "fast") and not bad_setting("rate_limit", "") and not bad_setting("rate_limit", "10M")
assert bad_setting("folder", "../x") and not bad_setting("folder", "YouTube") and not bad_setting("audit_hours", "")
assert bad_setting("audit_hours", "새벽") and not bad_setting("audit_hours", "4,16") and not bad_setting("unknown", "x")
# 자막: 직접 만든 자막 전부 + 자동 생성 원어(겹치면 생략), 자동 번역은 안 받음
from main import subtitle_langs
raw = {"subtitles": {"ko": [], "en": [], "live_chat": []}, "automatic_captions": {"en-orig": [], "fr": [], "de": []}, "language": "en"}
assert subtitle_langs(raw, "all") == ["ko", "en"] and subtitle_langs(raw, "manual") == ["ko", "en"] and subtitle_langs(raw, "off") == []
assert subtitle_langs({"automatic_captions": {"ja-orig": [], "ko": []}}, "all") == ["ja-orig"]
assert subtitle_langs({"automatic_captions": {"ja": [], "ko": []}, "language": "ja"}, "all") == ["ja"]
assert subtitle_langs({"automatic_captions": {"ja": []}, "language": "ko"}, "all") == [] and subtitle_langs({}, "all") == []
# nfo: Jellyfin 이 읽는 형식
import os, xml.etree.ElementTree as ET
from main import write_nfo
d = tempfile.mkdtemp(); os.makedirs(f"{d}/채널/Season 2023")
v = f"{d}/채널/Season 2023/채널 - s2023e040102 - 2023-04-01 - 제목 & <특수> [abc].mp4"
write_nfo(v, {"channel": "채널", "upload_date": "20230401", "description": "설명 <b>", "duration": 125}, "제목 & <특수>", "abc")
e = ET.parse(v[:-4] + ".nfo").getroot()
assert (e.find("title").text, e.find("season").text, e.find("episode").text, e.find("aired").text, e.find("plot").text, e.find("runtime").text, e.find("uniqueid").text) == ("제목 & <특수>", "2023", "40102", "2023-04-01", "설명 <b>", "2", "abc")
assert ET.parse(f"{d}/채널/tvshow.nfo").getroot().find("title").text == "채널"
import main
# 영상별 폴더 / 치지직 주소 판별
from main import outtmpl, show_dir, CHZZK_CH_RE, sub_urls as su
t = outtmpl("s2026e101601", True)
assert t.count("[%(id)s]") == 2 and t.endswith(".%(ext)s") and "/Season %(upload_date>%Y)s/" in t  # 폴더 + 파일
assert outtmpl("x", False).count("[%(id)s]") == 1
c = outtmpl("", True, chzzk=True)  # 치지직: 스트리머/날짜 - 제목/날짜 - 제목 [ID].mp4 (시즌 없음, ID 는 파일에만)
assert "Season" not in c and c.count("[%(id)s]") == 1 and c.count("%(upload_date>%Y-%m-%d)s - %(fname_title).100B") == 2
# aria2c 제어 파일: 조각 1MB × 10개(전체 9.5MB) 중 0·1·9번 완료 → 받은 양 3MB
import struct
ctl = os.path.join(tempfile.mkdtemp(), "x.aria2")
with open(ctl, "wb") as fh:
    fh.write(struct.pack(">HII", 1, 0, 0) + struct.pack(">IQQI", 1 << 20, 9_961_472, 0, 2) + bytes([0b11000000, 0b01000000]) + struct.pack(">I", 0))
assert main.aria2_done(ctl) == (3 << 20, 9_961_472), main.aria2_done(ctl)
from main import plain_name  # 파일 이름용: 이모지(ZWJ·국기·피부색 포함)만 빼고 한글·기호는 그대로
assert plain_name("고양이 😂🐱 영상 👨‍👩‍👧 🇰🇷 Part 1!") == "고양이 영상 Part 1!", plain_name("고양이 😂🐱 영상 👨‍👩‍👧 🇰🇷 Part 1!")
assert plain_name("🔥🔥") == "제목 없음" and plain_name("( ܸ ⩌⩊⩌ ܸ )") == "( ܸ ⩌⩊⩌ ܸ )"
assert show_dir("/d/Ch/Season 2026/N [a]/N [a].mp4") == "/d/Ch" and show_dir("/d/Ch/Season 2026/N [a].mp4") == "/d/Ch"
cid = "7ce8032370ac5121dcabce7bad375ced"
for u in (f"https://chzzk.naver.com/{cid}", f"https://chzzk.naver.com/live/{cid}", f"https://chzzk.naver.com/{cid}/videos"):
    assert CHZZK_CH_RE.match(u).group(1) == cid
assert not CHZZK_CH_RE.match("https://chzzk.naver.com/video/15297533")  # 다시보기 하나는 yt-dlp 가 직접
assert su({"url": f"https://chzzk.naver.com/{cid}", "kinds": "videos,shorts,streams"}) == [
    f"https://chzzk.naver.com/{cid}", f"https://chzzk.naver.com/{cid}/live"]  # 숏츠 없음
assert bad_setting("video_folder", "2") and not bad_setting("video_folder", "1")
# 탭(플랫폼)별 기본값: 공통 → 탭 → 채널 → 영상 순, 비우면 다음 단계로
from main import platform_of
assert platform_of("https://chzzk.naver.com/video/1") == "chzzk" and platform_of("https://youtu.be/x") == "youtube"
r = resolve(DEFAULTS, {"quality": "", "max_height": "720", "folder": "/volume1/video/Chzzk"}, {"folder": ""}, {})
assert (r["max_height"], r["folder"]) == ("720", "/volume1/video/Chzzk")
assert bad_setting("chzzk_folder", "") is None and bad_setting("youtube_max_height", "abc")
assert not bad_setting("youtube_folder", "/volume1/video/YouTube") and bad_setting("youtube_folder", "/../etc")
print("ok")

# 봇 차단 신호 → 작업은 대기열로 되돌리고 전체 일시정지 (실제 유튜브 대신 가짜 YoutubeDL 로 확인)
import os, tempfile, main, yt_dlp
main.DB = os.path.join(tempfile.mkdtemp(), "t.db")
main.init_db()
main.q("INSERT OR REPLACE INTO settings(key, value) VALUES('min_free_gb', '0')")  # 테스트하는 PC 디스크가 거의 차 있어도 작업 스레드가 멈추지 않게


class Blocked:
    def __init__(self, *a): pass
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def extract_info(self, *a, **k): raise yt_dlp.utils.DownloadError("ERROR: [youtube] x: Sign in to confirm you're not a bot")


real, yt_dlp.YoutubeDL = yt_dlp.YoutubeDL, Blocked
main.q("INSERT INTO jobs(video_id,url,title,opts) VALUES('x','u','t','{}')")
job = main.claim(0, 1, 1)
main.run_job(job, main.job_settings(job))
assert main.q("SELECT status FROM jobs")[0]["status"] == "queued" and main.paused()
# 플랫폼별 동시 개수: 치지직 한도 1 이면 두 번째 치지직은 못 가져오고, 유튜브 한도 0 이면 유튜브도 안 가져옴
main.q("INSERT INTO jobs(video_id,url,title,opts) VALUES('c1','https://chzzk.naver.com/video/1','c','{}'),"
       "('c2','https://chzzk.naver.com/video/2','c','{}')")
assert main.claim(0, 0, 1)["video_id"] == "c1" and main.claim(0, 0, 1) is None
assert main.claim(0, 1, 1)["video_id"] == "x" and main.claim(0, 1, 1) is None and main.claim(0, 1, 2)["video_id"] == "c2"
main.q("DELETE FROM jobs WHERE video_id IN ('c1','c2')")
main.q("UPDATE jobs SET status='queued' WHERE video_id='x'")
main.STATE["paused_until"] = 0
main.q("INSERT INTO subs(url,name) VALUES('https://www.youtube.com/@x','x')")
main.check_sub(main.q("SELECT * FROM subs")[0], main.settings() | {"sub_fetch_limit": "1"})
assert main.paused() and "not a bot" in main.q("SELECT last_error FROM subs")[0]["last_error"]
yt_dlp.YoutubeDL = real
print("bot ok")

# 기존 영상 전부 받기: 목록(최신순) 그대로 넣어 최근 영상이 먼저 받아짐
real_list, main.list_entries = main.list_entries, lambda u, limit=None: ([{"id": "new"}, {"id": "old"}], "x", "videos")
main.q("UPDATE subs SET whole=1")
main.backfill(main.q("SELECT * FROM subs")[0])
main.q("UPDATE subs SET whole=0")
assert [r["video_id"] for r in main.q("SELECT video_id FROM jobs WHERE video_id IN ('new','old') ORDER BY id")] == ["new", "old"]
main.list_entries = real_list
print("backfill ok")

# 일괄 처리: 다시 받기는 오류·취소만 (완료된 건 파일을 지우므로 제외), 삭제는 받는 중 제외
main.q("INSERT INTO jobs(video_id,url,title,opts,status) VALUES('be','u','t','{}','error'),('bd','u','t','{}','done'),('bg','u','t','{}','downloading')")
ids = {r["video_id"]: r["id"] for r in main.q("SELECT id, video_id FROM jobs WHERE video_id IN ('be','bd','bg')")}
assert main.bulk(main.Bulk(ids=list(ids.values()), action="retry"))["done"] == 1
st = {r["video_id"]: r["status"] for r in main.q("SELECT video_id, status FROM jobs WHERE video_id IN ('be','bd','bg')")}
assert st == {"be": "queued", "bd": "done", "bg": "downloading"}, st
assert main.bulk(main.Bulk(ids=list(ids.values()), action="delete"))["done"] == 2
assert [r["video_id"] for r in main.q("SELECT video_id FROM jobs WHERE video_id IN ('be','bd','bg')")] == ["bg"]
assert main.jobs(status="error", search="zz-없는제목")["jobs"] == []
print("bulk ok")

# 대기열 페이지: 받을 순서(먼저 넣은 것부터), 페이지마다 per 개
main.q("INSERT INTO jobs(video_id,url,title,opts) VALUES('q1','u','t','{}'),('q2','u','t','{}'),('q3','u','t','{}')")
order = [r["video_id"] for r in main.q("SELECT video_id FROM jobs WHERE status='queued' AND title LIKE '%t%' ORDER BY id")]
p1, p2 = (main.jobs(status="queued", search="t", per=2, page=n) for n in (1, 2))
assert [j["video_id"] for j in p1["jobs"]] == order[:2] and [j["video_id"] for j in p2["jobs"]] == order[2:4]
assert p1["total"] == len(order)
# 맨 앞으로: 나중에 넣은 영상이라도 먼저 받음
last = main.q("SELECT id, video_id FROM jobs WHERE status='queued' ORDER BY id DESC LIMIT 1")[0]
main.bulk(main.Bulk(ids=[last["id"]], action="top"))
assert main.claim(0, 99, 99)["video_id"] == last["video_id"]
# 유튜브 하루 한도는 치지직 완료를 세지 않음
n = main.done_today()
main.q("INSERT INTO jobs(video_id,url,title,opts,status,finished) VALUES('cz-done','https://chzzk.naver.com/video/9','t','{}','done',?)", (main.time.time(),))
assert main.done_today() == n
# 끊긴 생방송: 녹화분 보존(.part → 완성 이름), 방송이 이어지면 '-p2' 로 이어서 녹화, 직접 중지하면 안 이어짐
real_out, main.OUT = main.OUT, tempfile.mkdtemp()
part = os.path.join(main.OUT, "a", "녹화 [chzzk-live-7].mp4.part")
os.makedirs(os.path.dirname(part))
with open(part, "wb") as fh:
    fh.write(b"\0" * 2_000_000)
assert main.keep_partial("chzzk-live-7", {"folder": ""}) == part[:-5] and os.path.exists(part[:-5])
main.OUT = real_out
real_live, main.chzzk_live = main.chzzk_live, lambda cid: [{"id": "chzzk-live-7"}]
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live) VALUES('chzzk-live-7','https://chzzk.naver.com/live/" + "a" * 32 + "','방송','{}','error',1)")
lj = main.q("SELECT * FROM jobs WHERE video_id='chzzk-live-7'")[0]
main.STOPPED.add(lj["id"])
main.continue_live(lj)
assert not main.q("SELECT 1 FROM jobs WHERE video_id='chzzk-live-7-p2'")  # 직접 중지 → 안 이어짐
main.continue_live(lj)
assert main.q("SELECT live, status FROM jobs WHERE video_id='chzzk-live-7-p2'") == [{"live": 1, "status": "queued"}]
main.q("UPDATE jobs SET status='done' WHERE video_id='chzzk-live-7-p2'")  # p2 도 녹화하다 끊김 (녹화분은 보존돼 '완료')
main.continue_live(main.q("SELECT * FROM jobs WHERE video_id='chzzk-live-7-p2'")[0])
assert main.q("SELECT 1 FROM jobs WHERE video_id='chzzk-live-7-p3'")  # p2 도 끊기면 p3
assert main.q("SELECT cut FROM jobs WHERE video_id='chzzk-live-7'")[0]["cut"]  # 끊긴 시각 기록 → 화면 표시
assert [p["video_id"] for p in main.job(lj["id"])["parts"]] == ["chzzk-live-7", "chzzk-live-7-p2", "chzzk-live-7-p3"]
main.chzzk_live = real_live
# 성인 인증 실패: 자동 재시도 한도로 막고 이어서 녹화도 안 함
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,error) VALUES('chzzk-live-8','https://chzzk.naver.com/live/" + "a" * 32 + "','성인','{}','error',1,?)", (main.ADULT_MSG,))
main.continue_live(main.q("SELECT * FROM jobs WHERE video_id='chzzk-live-8'")[0])
assert not main.q("SELECT 1 FROM jobs WHERE video_id='chzzk-live-8-p2'")
assert main.ADULT_RE.search("ERROR: [chzzk:video] 1: Failed to download MPD manifest: HTTP Error 401: Unauthorized")
# 생방송 녹화로 받은 방송의 다시보기는 건너뜀 (liveOpenDate == 녹화 때 openDate)
main.q("UPDATE jobs SET live_open='2026-10-21 15:48:03', status='done' WHERE video_id='chzzk-live-7'")  # 완료된 녹화만
real_api, main.chzzk_api = main.chzzk_api, lambda path: {"liveOpenDate": "2026-10-21 15:48:03" if path.endswith("/901") else "2026-10-20 10:00:00"}
main.q("INSERT OR REPLACE INTO settings(key, value) VALUES('gap_fill', '0')")  # 이 방송은 끊겼던 방송 → 메우기를 끄고 건너뛰기만 시험
assert main.recorded_replay("a" * 32, {"videoNo": 901, "videoType": "REPLAY"})
assert not main.recorded_replay("a" * 32, {"videoNo": 902, "videoType": "REPLAY"})
assert not main.recorded_replay("a" * 32, {"videoNo": 903, "videoType": "UPLOAD"})
assert not main.recorded_replay("b" * 32, {"videoNo": 904, "videoType": "REPLAY"})  # 녹화 없는 채널은 상세 조회 안 함
main.q("DELETE FROM settings WHERE key='gap_fill'")
main.chzzk_api = real_api
# 쿠키: yt-dlp 엔 복사본만 줌 → 끝날 때 다시 써도 원본(다시 로그인한 새 쿠키)은 그대로
ck = main.COOKIE_FILES["youtube"]
had = os.path.exists(ck)
if not had:
    with open(ck, "w") as fh:
        fh.write("# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t0\tSID\tnew\n")
o = main.base_opts(main.settings(), "https://www.youtube.com/watch?v=x")
assert o["cookiefile"] != ck
with open(o["cookiefile"], "w") as fh:
    fh.write("옛 쿠키")
assert "옛 쿠키" not in open(ck).read()
if not had:
    os.remove(ck)
# 봇 감지로 쉬는 중엔 유튜브 다운로드 막힘 (확인하면 force 로 재개)
main.STATE["paused_until"] = main.time.time() + 60
try:
    main.download(main.Url(url="https://www.youtube.com/watch?v=zzz"))
    raise AssertionError("막혀야 함")
except main.HTTPException as e:
    assert e.status_code == 409
main.STATE["paused_until"] = 0
# 이어서 녹화 파일 ID: 유튜브 ID(11자) 자체가 '-p숫자'로 끝나도 원래 ID 로 봄
assert main.part_of("chzzk-live-7-p3") == ("chzzk-live-7", 3) and main.part_of("chzzk-live-7") == ("chzzk-live-7", 1)
assert main.part_of("abcdefgh-p1") == ("abcdefgh-p1", 1) and main.part_of("abcdefgh-p1-p2") == ("abcdefgh-p1", 2)
assert main.low_disk(main.settings() | {"min_free_gb": "99999999"}) and not main.low_disk(main.settings() | {"min_free_gb": "0"})
try:  # 미리보기는 받는 중인 영상만
    main.job_preview(main.q("SELECT id FROM jobs WHERE status='done' LIMIT 1")[0]["id"]); raise AssertionError
except main.HTTPException as e:
    assert e.status_code == 404
# 녹화 조각 합치기: 두 조각 → 1번째 자리에 한 파일, 나머지 조각 파일·목록 정리
md = tempfile.mkdtemp()
for i in (1, 2):
    main.subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=160x90:d=2", "-f", "lavfi", "-i", "sine=d=2",
                         "-c:v", "libx264", "-c:a", "aac", "-shortest", f"{md}/rec{i}.mp4"], check=True)
for vid, i in (("chzzk-live-9", 1), ("chzzk-live-9-p2", 2)):
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,filepath,started) VALUES(?,?,?,?,?,?,?,?)",
           (vid, "https://chzzk.naver.com/live/" + "a" * 32, "합치기", "{}", "done", 1, f"{md}/rec{i}.mp4", i))
mj = main.q("SELECT id FROM jobs WHERE video_id='chzzk-live-9'")[0]["id"]
assert main.merge_parts(mj) == {"merged": 2}
assert 3.8 < main.probe_streams(f"{md}/rec1.mp4")[1] < 4.3 and not os.path.exists(f"{md}/rec2.mp4")
assert not main.q("SELECT 1 FROM jobs WHERE video_id='chzzk-live-9-p2'")
# 정렬: 허용 목록 밖 값은 기본 정렬 (SQL 에 그대로 넣지 않음)
assert main.jobs(sort="title; DROP TABLE jobs")["jobs"] and main.jobs(sort="size")["jobs"]
# 백업 → 복원: 구독 추가, 설정 적용, 잘못된 값은 건너뜀, 다른 파일은 거부
bk = json.loads(main.backup().body)
assert "settings" in bk and "subs" in bk
r = main.restore({"app": "docker_youtube", "settings": {"sub_fetch_limit": "15", "concurrency": "abc", "crf": "30"},
                  "subs": [{"url": "https://www.youtube.com/@restore_test", "name": "복원"}]})
assert r == {"settings": 1, "subs": 1} and main.settings()["sub_fetch_limit"] == "15"  # 없어진 설정(crf)은 건너뜀
assert main.q("SELECT enabled FROM subs WHERE url='https://www.youtube.com/@restore_test'")[0]["enabled"] == 1
try:
    main.restore({"settings": {}}); raise AssertionError
except main.HTTPException as e:
    assert e.status_code == 400
# 미리보기: 받는 중인 파일을 다시 인코딩 없이(같은 화질) 5초 이상 잘라 줌
pd = os.path.join(main.OUT, "pv_unit"); os.makedirs(pd, exist_ok=True)
main.subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=320x180:d=30", "-c:v", "libx264", "-g", "30",
                     "-movflags", "+frag_keyframe+empty_moov", "-f", "mp4", f"{pd}/t [pvunit01234].mp4.part"], check=True)
main.q("INSERT INTO jobs(video_id,url,title,opts,status) VALUES('pvunit01234','https://www.youtube.com/watch?v=pvunit01234','t',?,'downloading')",
       (json.dumps({"folder": "pv_unit"}),))
clip = main.job_preview(main.q("SELECT id FROM jobs WHERE video_id='pvunit01234'")[0]["id"]).body
assert len(clip) > 10_000 and b"avc1" in clip[:3000]  # 다시 인코딩 없이 원본 코덱 그대로
main.shutil.rmtree(pd)
# 지워진 파일은 file_ok=False, 저장된 썸네일 파일은 /thumb 로 (치지직 생방송 썸네일 주소 만료 대비)
td = tempfile.mkdtemp()
open(f"{td}/v [thumbtest01].mp4", "wb").close(); open(f"{td}/v [thumbtest01].jpg", "wb").write(b"jpg")
main.q("INSERT INTO jobs(video_id,url,title,opts,status,filepath) VALUES('thumbtest01','u','t','{}','done',?)", (f"{td}/v [thumbtest01].mp4",))
tj = main.q("SELECT id FROM jobs WHERE video_id='thumbtest01'")[0]["id"]
assert main.job(tj)["file_ok"] and main.job_thumb(tj).path.endswith(".jpg")
os.remove(f"{td}/v [thumbtest01].mp4")
assert not main.job(tj)["file_ok"]
# 예전 버그로 '오류'가 된 녹화(파일 있음)는 시작할 때 완료로, 덮어써진 시작 시각은 생성 시각으로
open(f"{td}/r [chzzk-live-77].mp4", "wb").close()
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,filepath,created,started,cut,error) VALUES('chzzk-live-77','u','t','{}','error',1,?,100,500,150,'x')",
       (f"{td}/r [chzzk-live-77].mp4",))
main.init_db()
assert main.q("SELECT status, started, error FROM jobs WHERE video_id='chzzk-live-77'") == [{"status": "done", "started": 100, "error": None}]
# 형식이 다른 조각(H.264 + H.265): 이어 붙이면 깨지므로 409, 조각은 그대로 둠
for i, cv in ((1, "libx264"), (2, "libx265")):
    main.subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s={'160x90' if i == 1 else '320x180'}:d=2", "-f", "lavfi", "-i", "sine=d=2",
                         "-c:v", cv, "-c:a", "aac", "-shortest", f"{md}/mix{i}.mp4"], check=True)
for vid, i in (("chzzk-live-88", 1), ("chzzk-live-88-p2", 2)):
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,filepath,started) VALUES(?,?,?,?,?,?,?,?)",
           (vid, "https://chzzk.naver.com/live/" + "a" * 32, "섞임", "{}", "done", 1, f"{md}/mix{i}.mp4", i))
xj = main.q("SELECT id FROM jobs WHERE video_id='chzzk-live-88'")[0]["id"]
try:
    main.merge_parts(xj); raise AssertionError
except main.HTTPException as e:
    assert e.status_code == 409
assert os.path.exists(f"{md}/mix2.mp4") and main.q("SELECT 1 FROM jobs WHERE video_id='chzzk-live-88-p2'") and not main.MERGING
# 끝난 생방송 녹화는 '다시 받기'로 지워지지 않음 (다시 녹화 불가 → 녹화만 사라졌음)
rec = f"{td}/live [chzzk-live-99].mp4"; open(rec, "wb").close()
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,filepath) VALUES('chzzk-live-99','u','t','{}','done',1,?)", (rec,))
lj99 = main.q("SELECT id FROM jobs WHERE video_id='chzzk-live-99'")[0]["id"]
try:
    main.redownload(lj99); raise AssertionError
except main.HTTPException as e:
    assert e.status_code == 400
assert os.path.exists(rec) and main.q("SELECT status FROM jobs WHERE id=?", (lj99,))[0]["status"] == "done"
assert main.bulk(main.Bulk(ids=[lj99], action="retry")) == {"done": 0}
# 받는 중 예상 못 한 오류 → 그 영상이 '다운로드 중'으로 멈추지 않고 '오류' (점검이 다시 시도)
main.add_entries([{"id": "crashtest01", "url": "https://www.youtube.com/watch?v=crashtest01", "title": "t"}], "videos")
main.q("UPDATE jobs SET pri=99 WHERE video_id='crashtest01'")
main.q("INSERT OR REPLACE INTO settings VALUES('concurrency','20')")  # 앞 테스트가 남긴 '받는 중' 영상 때문에 동시 개수가 꽉 차지 않게
real_run, main.run_job = main.run_job, lambda job, s, dl=None: (_ for _ in ()).throw(RuntimeError("boom"))
cj, cev = main.claim(0, 20, 20), main.threading.Event()
assert cj["video_id"] == "crashtest01"
main.job_thread(cj, main.job_settings(cj), cev)  # 받기 스레드가 오류를 기록하고 작업 스레드를 깨움 (작업 스레드는 죽지 않고 다음 영상으로)
assert cev.is_set()
main.run_job = real_run
assert main.q("SELECT status, error FROM jobs WHERE video_id='crashtest01'") == [{"status": "error", "error": "내부 오류: boom"}]
# 재시작으로 남은 합치기 임시 파일 정리
mt = os.path.join(main.OUT, "x.mp4.merging.mp4"); open(mt, "wb").close()
main.sweep_temp()
assert not os.path.exists(mt)
# 점검 결과: 그 뒤에 고쳐진 것(완료로 바뀜·파일 다시 생김)은 목록에서 빠짐
main.q("INSERT INTO audits(started, finished, result) VALUES(?,?,?)", (main.time.time(), main.time.time(), json.dumps(
    {"subs": [], "missing_added": 0, "files_checked": 1, "retried": 0,
     "file_issues": [{"id": tj, "title": "t", "issue": "파일 없음 (삭제/이동됨)"}, {"id": lj99, "title": "t", "issue": "파일 없음 (삭제/이동됨)"}],
     "gave_up": [{"id": lj99, "title": "t", "error": "x"}, {"id": main.q("SELECT id FROM jobs WHERE video_id='crashtest01'")[0]["id"], "title": "c", "error": "x"}]})))
ar = main.audit()["history"][0]["result"]
assert [i["id"] for i in ar["file_issues"]] == [tj]  # tj 는 파일이 지워진 채, lj99 는 파일 있음 → 빠짐
assert [g["title"] for g in ar["gave_up"]] == ["c"]  # lj99 는 완료 → 빠짐, crashtest01 은 아직 오류
# 원본이 지워진 영상을 '다시 받기' → 실패해도 기존 파일은 그대로 (예전엔 먼저 지워서 영영 잃었음)
kd = os.path.join(main.OUT, "keep_unit"); os.makedirs(kd, exist_ok=True)
kv = f"{kd}/v [keepunit001].mp4"
open(kv, "wb").write(b"old"); open(f"{kd}/v [keepunit001].jpg", "wb").write(b"jpg")
main.q("INSERT INTO jobs(video_id,url,title,opts,status,filepath) VALUES('keepunit001','https://www.youtube.com/watch?v=keepunit001','t',?,'done',?)",
       (json.dumps({"folder": "keep_unit"}), kv))
kj = main.q("SELECT id FROM jobs WHERE video_id='keepunit001'")[0]["id"]
main.redownload(kj)
assert not os.path.exists(kv) and os.path.exists(kv + ".keep")  # 비켜 둠
real_attempt = main.yt_dlp.YoutubeDL.extract_info
main.yt_dlp.YoutubeDL.extract_info = lambda self, *a, **k: (_ for _ in ()).throw(main.yt_dlp.utils.DownloadError("ERROR: [youtube] keepunit001: Video unavailable. This video has been removed by the uploader"))
main.run_job(main.claim(0, 20, 20) if False else main.q("SELECT * FROM jobs WHERE id=?", (kj,))[0], main.job_settings(main.q("SELECT * FROM jobs WHERE id=?", (kj,))[0]))
main.yt_dlp.YoutubeDL.extract_info = real_attempt
r = main.q("SELECT status, filepath, error FROM jobs WHERE id=?", (kj,))[0]
assert r["status"] == "done" and r["filepath"] == kv and open(kv, "rb").read() == b"old" and "기존 파일 그대로" in r["error"], r
assert os.path.exists(f"{kd}/v [keepunit001].jpg") and not main.keep_files(kv)
# 다시 받기 대기 중에 목록에서 삭제해도 파일은 되돌아옴
main.redownload(kj); main.delete_job(kj)
assert os.path.exists(kv) and not main.keep_files(kv)
main.shutil.rmtree(kd)
# 백업 복원: 손으로 고친 이상한 값은 건너뜀 (예전엔 서버 오류 + 이상한 구독이 반쯤 저장됨)
n0 = main.q("SELECT COUNT(*) n FROM subs")[0]["n"]
r = main.restore({"app": "chitube", "settings": ["x"], "subs": [{"url": 123}, {"url": ["a"]}, "문자", None, {"url": "file:///etc/passwd"},
                  {"url": "https://www.youtube.com/@fuzz_ok", "quality": "evil", "folder": "../../etc", "max_height": "abc", "kinds": 5, "interval_min": "1", "enabled": "x"}]})
assert r == {"settings": 0, "subs": 1} and main.q("SELECT COUNT(*) n FROM subs")[0]["n"] == n0 + 1
assert main.q("SELECT quality, folder, max_height, kinds, interval_min, enabled FROM subs WHERE url='https://www.youtube.com/@fuzz_ok'") == \
    [{"quality": None, "folder": None, "max_height": None, "kinds": "videos", "interval_min": None, "enabled": 1}]
# 오류 숨기기: 확인한 오류는 상태 화면·카드에서 빠지고, 다시 받으면(claim) 새 오류로 다시 보임
main.q("INSERT INTO jobs(video_id,url,title,opts,status,error) VALUES('errseen0001','https://www.youtube.com/watch?v=errseen0001','t','{}','error','x')")
ej = main.q("SELECT id FROM jobs WHERE video_id='errseen0001'")[0]["id"]
new = lambda: [r["id"] for r in main.q(f"SELECT id FROM jobs WHERE {main.NEW_ERR}")]
assert ej in new() and main.errors_seen(main.Ids(ids=[ej])) == {"hidden": 1} and ej not in new()
assert main.q("SELECT err_seen FROM jobs WHERE id=?", (ej,))[0]["err_seen"] == 1
main.q("UPDATE jobs SET status='queued', pri=999 WHERE id=?", (ej,))
assert main.claim(0, 99, 99)["id"] == ej and main.q("SELECT err_seen FROM jobs WHERE id=?", (ej,))[0]["err_seen"] == 0
main.q("UPDATE jobs SET status='error', error='y' WHERE id=?", (ej,))
assert ej in new() and main.errors_seen(main.Ids()) ["hidden"] >= 1 and not new()
# 방송 시작 직후 '방송 중이 아님' → 같은 작업을 다시 (오류·새 파일로 튀지 않음), 6번 넘으면 오류
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live) VALUES('chzzk-live-555','https://chzzk.naver.com/live/" + "c" * 32 + "','시작','{}','downloading',1)")
sj = main.q("SELECT * FROM jobs WHERE video_id='chzzk-live-555'")[0]
real = (main.yt_dlp.YoutubeDL.extract_info, main.live_now, main.time.sleep)
main.yt_dlp.YoutubeDL.extract_info = lambda self, *a, **k: (_ for _ in ()).throw(main.yt_dlp.utils.DownloadError("ERROR: [chzzk:live] ccc: The channel is not currently live"))
main.live_now, main.time.sleep = (lambda job, **k: True), (lambda sec: None)
main.run_job(sj, main.job_settings(sj))
assert main.q("SELECT status, retries, error FROM jobs WHERE id=?", (sj["id"],)) == [{"status": "queued", "retries": 1, "error": None}]
main.continue_live(main.q("SELECT * FROM jobs WHERE id=?", (sj["id"],))[0])
assert not main.q("SELECT 1 FROM jobs WHERE video_id='chzzk-live-555-p2'")  # 새 파일로 튀지 않음
main.q("UPDATE jobs SET status='downloading', retries=6 WHERE id=?", (sj["id"],))
main.run_job(main.q("SELECT * FROM jobs WHERE id=?", (sj["id"],))[0], main.job_settings(sj))
assert main.q("SELECT status FROM jobs WHERE id=?", (sj["id"],))[0]["status"] == "error"
main.yt_dlp.YoutubeDL.extract_info, main.live_now, main.time.sleep = real
# 녹화 멈춤 감시: 설정 초만큼 안 커지면 정상 종료('q' → 안 끝나면 stop_recording 이 강제 종료), 다시 커지면 초기화
calls = []
real_stop, real_procs, real_kill = main.stop_recording, main.procs, main.os.kill
main.stop_recording = lambda vid, now=False: calls.append(("q", vid))
main.procs = lambda exe, vid: [(4242, [])]
main.os.kill = lambda pid, sig: calls.append(("kill", pid, sig))
st = {}
main.stall_check(sj["id"], 1000, st); st["t"] -= 46
main.stall_check(sj["id"], 1000, st)
assert calls == [("q", "chzzk-live-555")] and st["acted"] == 1
st["t"] -= 31
main.stall_check(sj["id"], 1000, st); assert len(calls) == 1  # 강제 종료는 stop_recording 이 10초 뒤 알아서 (한 번만 부름)
main.stall_check(sj["id"], 2000, st); assert st["acted"] == 0  # 다시 커지면 처음부터
main.stop_recording, main.procs, main.os.kill = real_stop, real_procs, real_kill
# 'q' 는 녹화 중인(.part 에 쓰는) ffmpeg 에만: 녹화가 끝나 mp4 로 고치는 ffmpeg 가 받으면 녹화본이 앞부분만 남았음
import subprocess
cats = {n: subprocess.Popen(["cat"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) for n in ("fix", "rec")}
main.procs = lambda exe, vid: [(cats["fix"].pid, [b"ffmpeg", b"-i", b"a [v].mp4", b"a [v].temp.mp4", b""]),  # /proc 꼴: 끝이 빈 칸
                               (cats["rec"].pid, [b"ffmpeg", b"-i", b"u", b"a [v].mp4.part", b""])]
assert main.stop_recording("v")
for p in cats.values():
    p.stdin.close()
assert cats["rec"].stdout.read() == b"q" and cats["fix"].stdout.read() == b""
main.procs = lambda exe, vid: [(cats["fix"].pid, [b"ffmpeg", b"-i", b"a [v].mp4", b"a [v].temp.mp4", b""]),
                               (cats["fix"].pid, [b"ffmpeg", b"-i", b"a [v].mp4.part", b"-f", b"mp4", b"pipe:1", b""])]  # 녹화 중 미리보기
assert not main.stop_recording("v", now=True)  # 고치는 · 미리보기 ffmpeg 만 있으면 아무것도 안 끔
main.procs = real_procs
# 녹화가 끝나 .part 가 없어지면 멈춤 감시를 안 함 (예전엔 '멈춤'으로 보고 위 'q' 를 보냈음)
wd = tempfile.mkdtemp(); wp = f"{wd}/w [chzzk-live-557]_t.mp4.part"; open(wp, "wb").write(b"x")
seen, wstop, real_sc, real_sl = [], [], main.stall_check, main.time.sleep
main.stall_check = lambda jid, got, st: seen.append(got)
main.time.sleep = lambda s: os.remove(wp) if os.path.exists(wp) else wstop.append(1)
main.watch_size(-1, wd, "w", wstop)
main.stall_check, main.time.sleep = real_sc, real_sl
assert seen == [1], seen
# 녹화분 보존: 파일이 잠겨 이름을 못 바꿔도 .part 그대로 보존 (잃지 않음)
kd = tempfile.mkdtemp(); pf = f"{kd}/rec [chzzk-live-556].mp4.part"; open(pf, "wb").write(b"\0" * 2_000_000)
real_rep, real_sleep = main.os.replace, main.time.sleep
main.os.replace = lambda a, b: (_ for _ in ()).throw(PermissionError("locked")); main.time.sleep = lambda s: None
real_out, main.OUT = main.OUT, kd
assert main.keep_partial("chzzk-live-556", {"folder": ""}) == pf and os.path.exists(pf)
main.os.replace, main.time.sleep, main.OUT = real_rep, real_sleep, real_out
# 실행 환경 구분 (윈도우 · 맥 · 시놀로지 · 리눅스)
def env_of(kernel, *paths, osrel=None):
    d = tempfile.mkdtemp(); pv = os.path.join(d, "version"); open(pv, "w").write(kernel)
    h = os.path.join(d, "host")
    for p in paths:
        os.makedirs(os.path.join(h, os.path.dirname(p)), exist_ok=True)
        if not p.endswith("/"):  # 'Users/' 같은 폴더는 위에서 만들어짐, 나머지는 빈 파일
            open(os.path.join(h, p), "w").close()
    if osrel:
        os.makedirs(os.path.join(h, "etc"), exist_ok=True); open(os.path.join(h, "etc/os-release"), "w").write(osrel)
    real, main.HOST = main.HOST, h
    try:
        return main.host_env(pv)
    finally:
        main.HOST = real
assert env_of("Linux version 5.15.167.4-microsoft-standard-WSL2")[0] == "windows"
assert env_of("Linux version 6.8.0-117-generic", "Users/")[0] == "mac"
assert env_of("Linux version 4.4.302+", "etc/synoinfo.conf")[0] == "synology"
assert env_of("Linux version 6.1.0-18-amd64", osrel='PRETTY_NAME="Debian GNU/Linux 12 (bookworm)"\n') == ("linux", "리눅스 · Debian GNU/Linux 12 (bookworm)")
# 원본 사라짐: 목록의 가장 오래된 받은 영상보다 새로운데 목록에 없으면 표시, 다시 나오면 지움, 더 오래된 건 판단 안 함
main.q("INSERT INTO subs(url, name) VALUES('https://www.youtube.com/@gone_test', 'g')")
gsid = main.q("SELECT id FROM subs WHERE url='https://www.youtube.com/@gone_test'")[0]["id"]
for vid, d in (("goneA000001", "20261001"), ("goneB000001", "20261005"), ("goneC000001", "20260901")):
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,sub_id,kind,meta) VALUES(?,?,?,?,?,?,?,?)",
           (vid, "u", vid, "{}", "done", gsid, "videos", json.dumps({"upload_date": d})))
g = main.mark_source_gone(gsid, "videos", {"goneA000001"})
assert [x["title"] for x in g] == ["goneB000001"]  # C 는 목록 범위보다 오래돼 판단하지 않음
gone_of = lambda v: json.loads(main.q("SELECT meta FROM jobs WHERE video_id=?", (v,))[0]["meta"]).get("source_gone")
assert gone_of("goneB000001") and not gone_of("goneC000001")
assert any(j["gone"] for j in main.jobs(sub=gsid)["jobs"])  # 목록 카드에 표시 칸
assert main.mark_source_gone(gsid, "videos", {"goneA000001", "goneB000001"}) == [] and not gone_of("goneB000001")  # 다시 나오면 지움
# 치튜브 새 버전 알림: GitHub 최신 릴리스가 더 높으면 '새 버전 있음'
class FakeResp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): pass
real_open = main.urllib.request.urlopen
main.urllib.request.urlopen = lambda req, timeout=0: FakeResp(json.dumps({"tag_name": "99.0.0", "info": {"version": "0"}}).encode())
main.check_updates()
ct = next(i for i in main.STATE["updates"]["items"] if i["name"] == "치튜브")
assert ct["outdated"] and ct["latest"] == "99.0.0" and ct["url"].endswith("/releases/latest")
main.urllib.request.urlopen = lambda req, timeout=0: FakeResp(json.dumps({"tag_name": "1.0", "info": {"version": "0"}}).encode())
main.check_updates()
assert not next(i for i in main.STATE["updates"]["items"] if i["name"] == "치튜브")["outdated"]  # 태그 "1.0" 은 1.0.x 보다 낮음
main.urllib.request.urlopen = real_open
# 구독 필터: 포함 단어 하나라도 · 제외 단어 없음 · 최소 길이(분). 길이 모르는 영상(생방송)은 통과
f = {"title_inc": "노래, 커버", "title_exc": "쇼츠", "min_min": "3"}
assert main.sub_match(f, {"title": "오늘의 노래", "duration": 300}) and not main.sub_match(f, {"title": "잡담", "duration": 300})
assert not main.sub_match(f, {"title": "노래 쇼츠", "duration": 300}) and not main.sub_match(f, {"title": "커버", "duration": 60})
assert main.sub_match(f, {"title": "커버 생방송"}) and main.sub_match({"title_inc": None, "title_exc": "", "min_min": ""}, {"title": "x"})
main.q("INSERT INTO subs(url, name, title_exc) VALUES('https://www.youtube.com/@flt_test', 'f', '예고')")
fsid = main.q("SELECT id FROM subs WHERE url='https://www.youtube.com/@flt_test'")[0]["id"]
assert main.add_entries([{"id": "fltA0000001", "url": "u", "title": "본편"}, {"id": "fltB0000001", "url": "u", "title": "예고편"}], "videos", fsid) == 1
assert main.add_entries([{"id": "fltB0000001", "url": "u", "title": "예고편"}], "videos") == 1  # 수동 다운로드는 필터 없음
main.q("UPDATE jobs SET status='done', meta=? WHERE video_id='fltA0000001'", (json.dumps({"size": 5e9}),))
assert main.bad_setting("auto_merge", "2") and not main.bad_setting("sponsorblock", "1")
# 방송 끝 → 조각이 여러 개면 자동 합치기 (설정으로 끔), 조각 하나면 안 함
calls, real_ln, real_mp = [], main.live_now, main.merge_parts
main.live_now, main.merge_parts = (lambda j, **k: False), (lambda jid: calls.append(jid))
lj = {"id": 99901, "video_id": "chzzk-live-5-p2", "title": "끝난 방송"}
main.live_ended(lj)
main.live_ended(lj | {"id": 99902, "video_id": "chzzk-live-5"})
main.q("INSERT OR REPLACE INTO settings(key, value) VALUES('auto_merge', '0')")
main.live_ended(lj | {"id": 99903})
assert calls == [99901]
main.live_now, main.merge_parts = real_ln, real_mp
main.q("DELETE FROM settings WHERE key='auto_merge'")
# 녹화 썸네일: 옆에 .jpg 가 없으면 녹화 장면으로
td = tempfile.mkdtemp()
main.subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10", "-t", "2", f"{td}/rec.mp4"], check=True)
main.frame_thumb(f"{td}/rec.mp4", 2)
assert os.path.getsize(f"{td}/rec.jpg") > 0
# 치지직 다시보기 미리보기: aria2c 가 앞·뒤를 동시에 받는 중 → 받아 둔 가장 뒤쪽 구간에서 (파일 끝 빈칸 말고)
def aria2_file(bits, piece=1 << 20):
    total = len(bits) * piece
    bm = bytes(int("".join(map(str, (bits + [0] * 7)[i:i + 8])), 2) for i in range(0, len(bits), 8))
    b = b"\x00\x01" + b"\x00" * 4 + (0).to_bytes(4, "big") + piece.to_bytes(4, "big") + total.to_bytes(8, "big") + b"\x00" * 8 + len(bm).to_bytes(4, "big") + bm
    f = os.path.join(tempfile.mkdtemp(), "v.mp4.aria2")
    open(f, "wb").write(b)
    return f
af = aria2_file([1] * 30 + [0] * 40 + [1] * 20 + [0] * 10)  # 100MB, 100초 → 조각 1개 = 1초
assert main.aria2_done(af) == (50 << 20, 100 << 20)
assert main.aria2_seek(af, 100) == 75  # 70~90초 받아 둠 → 끝(90초)에서 15초 전
assert main.aria2_seek(aria2_file([1] * 30 + [0] * 60 + [1] * 5 + [0] * 5), 100) == 15  # 뒤쪽 5초는 짧아 앞 구간 끝에서
assert main.aria2_seek(aria2_file([0] * 10), 100) is None
# '지금 확인'은 구독 확인 스레드를 바로 깨움
main.WAKE.clear(); main.check_now(fsid); assert main.WAKE.is_set()
main.WAKE.clear(); main.audit_now(); assert main.WAKE.is_set()
main.STATE.pop("audit_now", None)
# 방송이 끝나 오류로 멈춘 녹화 → 정상 종료처럼 mp4 정리 (화질 그대로 옮겨 담기만)
td = tempfile.mkdtemp()
main.subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10", "-f", "lavfi", "-i", "sine", "-t", "3",
                     "-c:v", "libx264", "-c:a", "aac", "-f", "mpegts", f"{td}/rec.mp4"], check=True)
main.q("INSERT INTO jobs(video_id,url,title,opts,live) VALUES('chzzk-live-9077','u','끝난 방송','{}',1)")
kj = main.q("SELECT * FROM jobs WHERE video_id='chzzk-live-9077'")[0]
out = main.finish_kept(kj, f"{td}/rec.mp4")
assert out == f"{td}/rec.mp4" and main.probe_streams(out)[1] > 2 and os.path.exists(f"{td}/rec.jpg")
assert json.loads(main.q("SELECT meta FROM jobs WHERE id=?", (kj["id"],))[0]["meta"])["size"] == os.path.getsize(out)
assert b"ftyp" in open(out, "rb").read(16)  # MPEG-TS → mp4
# 생방송 녹화로 받은 방송: 방송 전체를 담았으면 다시보기 건너뜀, 일부만(늦게 발견 · 끊김) 담았으면 다시보기도 받음
cz = "c" * 32
main.q("INSERT INTO jobs(video_id,url,title,opts,live,status,live_open,meta) VALUES('chzzk-live-9088',?,'방송','{}',1,'done','2026-10-20 20:00:00',?)",
       (f"https://chzzk.naver.com/live/{cz}", json.dumps({"duration": 3000})))
real_api, main.chzzk_api = main.chzzk_api, lambda path: {"liveOpenDate": "2026-10-20 20:00:00"}
assert main.recorded_replay(cz, {"videoNo": 501, "videoType": "REPLAY", "duration": 3100})
assert not main.recorded_replay(cz, {"videoNo": 502, "videoType": "REPLAY", "duration": 7200})
main.chzzk_api = real_api
# 끝난 작업에 진행 표시 스레드가 늦게 남긴 '녹화 중' 상태는 무시 → 오류 항목도 취소 · 목록에서 삭제가 됨
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,error) VALUES('stale000001','u','t','{}','error',1,'x')")
sj = main.q("SELECT id FROM jobs WHERE video_id='stale000001'")[0]["id"]
main.LIVE[sj] = {"status": "recording", "progress": 0}
assert main.job(sj)["status"] == "error" and next(j for j in main.jobs()["jobs"] if j["id"] == sj)["status"] == "error"
main.cancel(sj)
assert sj not in main.CANCEL  # 끝난 작업엔 취소 신호를 남기지 않음 (예전엔 다시 받으면 바로 취소됐음)
main.delete_job(sj)
assert not main.q("SELECT 1 FROM jobs WHERE id=?", (sj,))
main.LIVE.pop(sj, None)
# 치지직: 녹화 중(또는 방금 끝나 이어서 녹화할 참)인 채널은 방송 ID 가 바뀌어도 새 녹화를 또 만들지 않음
rc = "d" * 32
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live) VALUES('chzzk-live-955501',?,'방송','{}','downloading',1)", (f"https://chzzk.naver.com/live/{rc}",))
assert main.recording(rc) and not main.recording("e" * 32)
main.q("UPDATE jobs SET status='done', finished=? WHERE video_id='chzzk-live-955501'", (main.time.time() - 120,))
assert not main.recording(rc)
# ffmpeg 오류 출력이 많아도(깨진 녹화본) 멈추지 않고 끝남
err = main.run_ffmpeg(["sh", "-c", "head -c 300000 /dev/zero | tr '\\0' x >&2; exit 1"], 0, -1)
assert err and len(err) <= 3000
assert main.run_ffmpeg(["true"], 0, -1) is None
# 썸네일 만들기가 실패해도 예외로 받기를 망치지 않음
main.frame_thumb(f"{td}/없는파일.mp4")
# 방송 상태 확인이 잠깐 실패하면 다시 확인 (바로 '방송 끝'으로 보지 않음)
calls_, real_cl = [], main.chzzk_live
def flaky(cid):
    calls_.append(1)
    if len(calls_) < 2:
        raise OSError("일시 오류")
    return [{"id": "x"}]
main.chzzk_live, real_sleep, main.time.sleep = flaky, main.time.sleep, lambda x: None
assert main.live_now({"video_id": "chzzk-live-1", "url": "https://chzzk.naver.com/live/" + "a" * 32, "title": "t"}) and len(calls_) == 2
main.chzzk_live, main.time.sleep = real_cl, real_sleep
# 재시작 뒤 녹화를 mp4 로 저장하는 중엔 목록에서 삭제 막음
rj = main.q("INSERT INTO jobs(video_id,url,title,opts,status) VALUES('saving00001','u','s','{}','done') RETURNING id")[0]["id"]
main.SAVING.add(rj)
try:
    main.delete_job(rj); assert False
except main.HTTPException as e:
    assert e.status_code == 409
assert main.bulk(main.Bulk(ids=[rj], action="delete"))["done"] == 0
main.SAVING.discard(rj)
# 이어 녹화는 구독 필터 없이 (방송 중 제목이 제외 단어로 바뀌어도)
main.q("INSERT INTO subs(url, name, title_exc) VALUES('https://chzzk.naver.com/" + "f" * 32 + "', 'fx', '휴방')")
fx = main.q("SELECT id FROM subs WHERE name='fx'")[0]["id"]
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,sub_id) VALUES('chzzk-live-9601','https://chzzk.naver.com/live/" + "f" * 32 + "','휴방 공지','{}','done',1,?)", (fx,))
real_ln = main.live_now
main.live_now = lambda j, **k: True
main.continue_live(main.q("SELECT * FROM jobs WHERE video_id='chzzk-live-9601'")[0])
main.live_now = real_ln
assert main.q("SELECT 1 FROM jobs WHERE video_id='chzzk-live-9601-p2'")
# 녹화가 아직 안 끝났으면 다시보기는 이번엔 건너뛰되 기억하지 않음 (끝난 뒤 다시 판단)
main.q("INSERT INTO jobs(video_id,url,title,opts,live,status,live_open) VALUES('chzzk-live-9602',?,'방송','{}',1,'downloading','2026-10-26 20:00:00')",
       (f"https://chzzk.naver.com/live/{cz}",))
real_api, main.chzzk_api = main.chzzk_api, lambda path: {"liveOpenDate": "2026-10-26 20:00:00"}
assert main.recorded_replay(cz, {"videoNo": 601, "videoType": "REPLAY", "duration": 3000}) and "601" not in main.REPLAY_SEEN
main.chzzk_api = real_api
# 정수 설정에 소수가 들어가면 거부 (쓰는 곳의 int() 가 실패해 작업 스레드가 멈췄음). 대기 시간 · 여유 공간은 소수 허용
assert main.bad_setting("concurrency", "1.5") and main.bad_setting("chzzk_concurrency", "2.0")
assert not main.bad_setting("concurrency", "3") and not main.bad_setting("sleep_requests", "1.5") and not main.bad_setting("min_free_gb", "0.5")
# 생방송 녹화가 끝남 → 녹화 파일(MPEG-TS)을 다시 압축하지 않고 mp4 로 옮겨 담아 완료 (코덱 그대로)
cd_ = tempfile.mkdtemp()
rec_ = f"{cd_}/v [liverec0001].mp4"
main.subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10", "-f", "lavfi", "-i", "sine", "-t", "2",
                     "-c:v", "libx264", "-c:a", "aac", "-f", "mpegts", rec_], check=True)
class FakeDL:
    def __init__(self, o): self.params = {"outtmpl": {"default": ""}}
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def extract_info(self, *a, **k): return {"title": "녹화 시험", "upload_date": "20261027", "is_live": True}
    def prepare_filename(self, raw): return rec_
    def add_post_processor(self, *a, **k): pass
    def process_ie_result(self, raw, download=True):
        return {"title": "녹화 시험", "requested_downloads": [{"filepath": rec_}]}
real_dl, main.yt_dlp.YoutubeDL = main.yt_dlp.YoutubeDL, FakeDL
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live) VALUES('liverec0001','https://www.youtube.com/watch?v=liverec0001','t','{}','downloading',1)")
xj = main.q("SELECT * FROM jobs WHERE video_id='liverec0001'")[0]
main.run_job(xj, main.job_settings(xj), main.threading.Event())
main.yt_dlp.YoutubeDL = real_dl
main.REC_END.clear()
r = main.q("SELECT status, filepath, meta FROM jobs WHERE id=?", (xj["id"],))[0]
assert r["status"] == "done" and r["filepath"] == rec_ and b"ftyp" in open(rec_, "rb").read(16), r
assert main.video_codec(rec_) == "h264" and json.loads(r["meta"])["size"] == os.path.getsize(rec_) and xj["id"] not in main.LIVE
assert not [f for f in os.listdir(cd_) if ".saving." in f]
# 로그인한 상태에서 녹화가 한참 되다 강제로 끝남 → '로그인 없이 다시'로 처음부터 다시 녹화하지 않고 녹화분 보존 (실제 로그 사례)
lvd = main.safe_dir("Chzzk")
os.makedirs(lvd, exist_ok=True)
lpart = os.path.join(lvd, "2026-10-27 - 몰살 2026-10-27 17_43 [chzzk-live-77701].mp4.part")
open(lpart, "wb").write(b"\0" * 2_000_000)
tries_ = []
class KilledDL(FakeDL):
    def extract_info(self, *a, **k):
        tries_.append(1)
        return {"title": "몰살", "upload_date": "20261027", "is_live": True}
    def prepare_filename(self, raw): return lpart[:-5]
    def process_ie_result(self, raw, download=True):
        raise main.yt_dlp.utils.DownloadError("ERROR: ffmpeg exited with code -9")
ckf = main.COOKIE_FILES["chzzk"]
open(ckf, "w").write("# Netscape HTTP Cookie File\n.naver.com\tTRUE\t/\tTRUE\t0\tNID_AUT\tx\n")
real_dl, main.yt_dlp.YoutubeDL = main.yt_dlp.YoutubeDL, KilledDL
real_ln, main.live_now = main.live_now, lambda j, **k: True
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live) VALUES('chzzk-live-77701','https://chzzk.naver.com/live/" + "9" * 32 + "','몰살','{}','downloading',1)")
kj3 = main.q("SELECT * FROM jobs WHERE video_id='chzzk-live-77701'")[0]
main.run_job(kj3, main.job_settings(kj3))
main.yt_dlp.YoutubeDL, main.live_now = real_dl, real_ln
os.remove(ckf)
r = main.q("SELECT status, filepath FROM jobs WHERE id=?", (kj3["id"],))[0]
assert len(tries_) == 1 and r["status"] == "done" and r["filepath"] == lpart[:-5] and os.path.isfile(lpart[:-5])
# 1. DB 는 WAL (읽기 · 쓰기가 서로 막지 않음)
assert main.q("PRAGMA journal_mode")[0]["journal_mode"] == "wal"
# 3. 로그 파일
main.log("로그 파일 시험 줄")
assert "로그 파일 시험 줄" in main.logs_file().body.decode()
# 7. 받은 직후 파일 검사
assert main.check_file(f"{td}/없는파일.mp4")[1]  # 열리지 않음 = 깨짐
main.subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10", "-t", "2", f"{cd_}/len.mkv"], check=True)
assert main.check_file(f"{cd_}/len.mkv", 60) == ("길이가 원본과 다름 (2초 / 원본 60초)", False)  # 길이 차이는 깨짐 아님
assert main.check_file(f"{cd_}/len.mkv", 2) == (None, False)
# 5. 일시적 오류 → 바로 '오류' 말고 조금 뒤 다시 (그 전엔 안 가져감)
class NetDL(FakeDL):
    def process_ie_result(self, raw, download=True):
        raise main.yt_dlp.utils.DownloadError("ERROR: unable to download video data: HTTP Error 503: Service Unavailable")
real_dl, main.yt_dlp.YoutubeDL = main.yt_dlp.YoutubeDL, NetDL
main.q("UPDATE jobs SET status='done' WHERE status IN ('queued','downloading')")
main.q("INSERT INTO jobs(video_id,url,title,opts,status) VALUES('netfail0001','https://www.youtube.com/watch?v=netfail0001','n','{}','downloading')")
nj = main.q("SELECT * FROM jobs WHERE video_id='netfail0001'")[0]
main.run_job(nj, main.job_settings(nj))
main.yt_dlp.YoutubeDL = real_dl
r = main.q("SELECT status, retries, retry_at FROM jobs WHERE id=?", (nj["id"],))[0]
assert r["status"] == "queued" and r["retries"] == 1 and r["retry_at"] > main.time.time() + 50
assert main.claim(0, 5, 5) is None  # 1분 뒤까지는 안 가져감
main.q("UPDATE jobs SET status='done' WHERE id=?", (nj["id"],))
# 2. 전체 감시자: 받기 스레드가 사라진 '받는 중' 작업은 대기열로, 진행이 오래 없으면 ffmpeg 를 끝냄
real_sleep, main.time.sleep = main.time.sleep, lambda x: None
main.q("INSERT INTO jobs(video_id,url,title,opts,status) VALUES('orphan00001','https://www.youtube.com/watch?v=orphan00001','o','{}','downloading')")
oj = main.q("SELECT id FROM jobs WHERE video_id='orphan00001'")[0]["id"]
main.watchdog_step()
main.WD[oj] = (main.WD[oj][0], main.WD[oj][1] - 200)
main.watchdog_step()
assert main.q("SELECT status FROM jobs WHERE id=?", (oj,))[0]["status"] == "queued"
main.q("UPDATE jobs SET status='done' WHERE id=?", (oj,))
fp = main.subprocess.Popen(["ffmpeg", "-v", "error", "-re", "-f", "lavfi", "-i", "testsrc", "-f", "nut", f"{td}/w [wdkill0001].nut"])
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live) VALUES('wdkill0001','https://chzzk.naver.com/live/x','w','{}','downloading',1)")
wj = main.q("SELECT id FROM jobs WHERE video_id='wdkill0001'")[0]["id"]
main.ACTIVE.add(wj); main.LIVE[wj] = {"status": "recording", "bytes": 10}
main.watchdog_step()
main.WD[wj] = (main.WD[wj][0], main.WD[wj][1] - 200)
main.watchdog_step()
main.time.sleep = real_sleep
assert fp.wait(10) != 0 and wj in main.KILLED  # 멈춘 녹화의 ffmpeg 를 끝냄 → 녹화분 보존 · 이어서 녹화
main.KILLED.discard(wj); main.ACTIVE.discard(wj); main.LIVE.pop(wj, None)
main.q("UPDATE jobs SET status='done' WHERE id=?", (wj,))
# 다 받은 뒤 후처리(진행 표시 없음)라도 ffmpeg 가 CPU 를 쓰는 중이면 안 끊음, CPU 를 안 쓰면 끊음
main.time.sleep = lambda x: None
for vid, busy in (("wdbusy0001", True), ("wdidle0001", False)):
    fp = main.subprocess.Popen(["ffmpeg", "-v", "error", *([] if busy else ["-re"]), "-f", "lavfi", "-i", "testsrc2=s=1280x720", "-c:v", "libx264", "-f", "null", f"/dev/null/[{vid}]"]
                               if busy else ["ffmpeg", "-v", "error", "-re", "-f", "lavfi", "-i", "nullsrc=s=16x16:r=1", "-f", "null", f"/x/[{vid}]"])
    main.q(f"INSERT INTO jobs(video_id,url,title,opts,status) VALUES('{vid}','https://www.youtube.com/watch?v={vid}','b','{{}}','downloading')")
    bj = main.q("SELECT id FROM jobs WHERE video_id=?", (vid,))[0]["id"]
    main.ACTIVE.add(bj); main.LIVE[bj] = {"status": "downloading", "bytes": 10, "progress": 100}
    main.watchdog_step(); real_sleep(3)
    main.WD[bj] = (main.WD[bj][0], main.WD[bj][1] - 1300)
    main.watchdog_step()
    assert (bj in main.KILLED) != busy and (fp.poll() is None if busy else fp.wait(10) == -9), vid
    fp.kill(); main.KILLED.discard(bj); main.ACTIVE.discard(bj); main.LIVE.pop(bj, None)
    main.q("UPDATE jobs SET status='done' WHERE id=?", (bj,))
main.time.sleep = real_sleep
assert main.TRANSIENT_RE.search("진행이 멈춰서 정리함: ERROR: aria2c exited with code -9") and not main.TRANSIENT_RE.search("Video unavailable")
# 1. 녹화가 끊겼던 방송은 다시보기로 빈 곳 메움 (다시보기 구독 · 생방송만 구독 둘 다)
gz = "7" * 32
main.q("INSERT INTO jobs(video_id,url,title,opts,live,status,live_open,cut,finished,filepath) VALUES('chzzk-live-9701',?,'끊긴 방송','{}',1,'done','2026-10-27 10:00:00',123,?,?)",
       (f"https://chzzk.naver.com/live/{gz}", main.time.time(), f"{td}/gap [chzzk-live-9701].mp4"))
open(f"{td}/gap [chzzk-live-9701].mp4", "wb").write(b"x")
real_api = main.chzzk_api
main.chzzk_api = lambda path: {"data": [{"videoNo": 7001, "videoType": "REPLAY", "videoTitle": "끊긴 방송 다시보기", "duration": 3600}]} if "/videos?" in path \
    else {"liveOpenDate": "2026-10-27 10:00:00"}
assert not main.recorded_replay(gz, {"videoNo": 7002, "videoType": "REPLAY", "duration": 3600}) and main.GAP_OPEN["7002"] == "2026-10-27 10:00:00"
main.q("INSERT INTO subs(url, name, kinds) VALUES(?, 'gapsub', 'streams')", (f"https://chzzk.naver.com/{gz}",))
gsub = main.q("SELECT * FROM subs WHERE name='gapsub'")[0]
assert main.gap_replays(gsub) == 1 and main.gap_replays(gsub) == 0  # 한 번만
assert main.q("SELECT live_open FROM jobs WHERE video_id='7001'")[0]["live_open"] == "2026-10-27 10:00:00"
main.chzzk_api = real_api
main.drop_recordings("2026-10-27 10:00:00")  # 설정 '지우기'일 때: 다시보기를 받은 뒤 끊긴 녹화본 삭제
assert not main.q("SELECT 1 FROM jobs WHERE video_id='chzzk-live-9701'") and not os.path.exists(f"{td}/gap [chzzk-live-9701].mp4")
main.q("UPDATE jobs SET status='done' WHERE video_id='7001'")
# 2. 녹화 중엔 업데이트(재시작)를 바로 하지 않음 → 끝난 뒤 자동으로
main.q("INSERT INTO jobs(video_id,url,title,opts,live,status) VALUES('chzzk-live-9702','https://chzzk.naver.com/live/x','녹화 중','{}',1,'downloading')")
try:
    main.updates_apply(); assert False
except main.HTTPException as e:
    assert e.status_code == 409
assert main.updates_apply(after=True) == {"after": True} and main.STATE.pop("restart_after")
main.q("UPDATE jobs SET status='done' WHERE video_id='chzzk-live-9702'")
# 4. 위험한 설정 안내
main.q("INSERT OR REPLACE INTO settings(key, value) VALUES('concurrency', '3')")
assert any("유튜브 동시 다운로드 3개" in w for w in main.status()["warnings"])
main.q("INSERT OR REPLACE INTO settings(key, value) VALUES('concurrency', '20')")
# 3. 진단 파일
import zipfile
zf = zipfile.ZipFile(io.BytesIO(main.diag().body))
assert {"logs.txt", "status.json", "settings.json", "jobs_active.json", "processes.txt", "threads.txt", "state.json"} <= set(zf.namelist()) and "cookie" not in zf.read("settings.json").decode().lower()
# '방금 녹화가 끝남'은 녹화 끝난 시각으로 (작업 완료 시각 X)
re_c = "8" * 32
main.q("INSERT INTO jobs(video_id,url,title,opts,live,status,finished) VALUES('chzzk-live-9901',?,'끝','{}',1,'done',?)",
       (f"https://chzzk.naver.com/live/{re_c}", main.time.time()))
assert not main.recording(re_c)  # 작업은 방금 끝났어도 녹화는 오래전에 끝남 → 새 방송 바로 녹화
main.REC_END[f"https://chzzk.naver.com/live/{re_c}"] = main.time.time()
assert main.recording(re_c)  # 녹화가 방금 끝남 → 이어서 녹화할 참이라 새 녹화를 만들지 않음
main.REC_END.clear()
# 유튜브가 알려 준 길이와 달라도 파일은 지우지 않음 (예전엔 지우고 다시 받기를 반복하다 영상을 잃을 수 있었음)
ld = tempfile.mkdtemp()
main.subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10", "-t", "2", f"{ld}/l [lenwarn0001].mkv"], check=True)
class LenDL(FakeDL):
    def extract_info(self, *a, **k): return {"title": "길이 다름", "upload_date": "20261027"}
    def prepare_filename(self, raw): return f"{ld}/l [lenwarn0001].mkv"
    def process_ie_result(self, raw, download=True):
        return {"title": "길이 다름", "duration": 60, "requested_downloads": [{"filepath": f"{ld}/l [lenwarn0001].mkv"}]}
real_dl, main.yt_dlp.YoutubeDL = main.yt_dlp.YoutubeDL, LenDL
main.q("INSERT INTO jobs(video_id,url,title,opts,status) VALUES('lenwarn0001','https://www.youtube.com/watch?v=lenwarn0001','l','{}','downloading')")
lj2 = main.q("SELECT * FROM jobs WHERE video_id='lenwarn0001'")[0]
main.run_job(lj2, main.job_settings(lj2))
main.yt_dlp.YoutubeDL = real_dl
r = main.q("SELECT status, filepath, meta FROM jobs WHERE id=?", (lj2["id"],))[0]
assert r["status"] == "done" and os.path.isfile(r["filepath"]) and "길이가 원본과 다름" in json.loads(r["meta"])["check_warn"]
# 파일까지 삭제: 영상 · 썸네일 · 자막 · nfo 와 빈 영상별 폴더까지, 다른 영상 파일은 그대로
dd = os.path.join(tempfile.mkdtemp(), "ch", "Season 2026")
vd = os.path.join(dd, "ch - s2026e1027 - t [delfile0001]")
os.makedirs(vd)
for ext in (".mp4", ".jpg", ".nfo", ".ko.srt"):
    open(os.path.join(vd, "ch - s2026e1027 - t [delfile0001]" + ext), "w").write("x")
open(os.path.join(dd, "other [other000001].mp4"), "w").write("x")
main.q("INSERT INTO jobs(video_id,url,title,opts,status,filepath) VALUES('delfile0001','u','삭제','{}','done',?)",
       (os.path.join(vd, "ch - s2026e1027 - t [delfile0001].mp4"),))
dj = main.q("SELECT id FROM jobs WHERE video_id='delfile0001'")[0]["id"]
main.delete_job(dj, files=True)
assert not os.path.exists(vd) and os.path.exists(os.path.join(dd, "other [other000001].mp4")) and not main.q("SELECT 1 FROM jobs WHERE id=?", (dj,))
main.q("INSERT INTO jobs(video_id,url,title,opts,status,filepath) VALUES('delfile0002','u','삭제2','{}','downloading',?)", (os.path.join(dd, "other [other000001].mp4"),))
dj2 = main.q("SELECT id FROM jobs WHERE video_id='delfile0002'")[0]["id"]
assert main.bulk(main.Bulk(ids=[dj2], action="delete_files"))["done"] == 0 and os.path.exists(os.path.join(dd, "other [other000001].mp4"))  # 받는 중은 안 지움
main.q("UPDATE jobs SET status='done' WHERE id=?", (dj2,))
# 지운 영상은 구독 확인 · 점검으로 다시 받지 않음, 주소를 넣어 직접 받으면 다시 받음
main.q("INSERT INTO subs(url, name) VALUES('https://www.youtube.com/@rm_test', 'rm')")
rsub = main.q("SELECT id FROM subs WHERE name='rm'")[0]["id"]
assert main.add_entries([{"id": "removed0001", "url": "u", "title": "지울 영상"}], "videos", rsub) == 1
main.delete_job(main.q("SELECT id FROM jobs WHERE video_id='removed0001'")[0]["id"])
assert main.add_entries([{"id": "removed0001", "url": "u", "title": "지울 영상"}], "videos", rsub) == 0  # 구독 확인: 다시 안 받음
assert "removed0001" in {r["video_id"] for r in main.q("SELECT video_id FROM removed")}
assert main.add_entries([{"id": "removed0001", "url": "u", "title": "지울 영상"}], "videos") == 1  # 직접 받기: 받음
assert not main.q("SELECT 1 FROM removed WHERE video_id='removed0001'")
main.q("UPDATE jobs SET status='done' WHERE video_id='removed0001'")
# 구독 삭제 → 그 채널의 대기 영상도 대기열에서 (받은 건 그대로)
main.q("INSERT INTO subs(url, name) VALUES('https://www.youtube.com/@delsub', 'ds')")
dsid = main.q("SELECT id FROM subs WHERE name='ds'")[0]["id"]
main.q("INSERT INTO jobs(video_id,url,title,opts,status,sub_id) VALUES('dsq0000001','u','q','{}','queued',?),('dsd0000001','u','d','{}','done',?)", (dsid, dsid))
main.delete_sub(dsid)
assert not main.q("SELECT 1 FROM jobs WHERE video_id='dsq0000001'") and main.q("SELECT 1 FROM jobs WHERE video_id='dsd0000001'")
# 지운 영상: 자동 확인은 건너뛰고, 기존 영상 전부 받기 · 첫 확인은 받음, 구독을 지우면 기억도 지움
main.q("INSERT INTO subs(url, name) VALUES('https://www.youtube.com/@rm2', 'rm2')")
r2 = main.q("SELECT id FROM subs WHERE name='rm2'")[0]["id"]
main.add_entries([{"id": "removed0002", "url": "u", "title": "x"}], "videos", r2)
main.delete_job(main.q("SELECT id FROM jobs WHERE video_id='removed0002'")[0]["id"])
assert main.q("SELECT sub_id FROM removed WHERE video_id='removed0002'")[0]["sub_id"] == r2
assert main.add_entries([{"id": "removed0002", "url": "u", "title": "x"}], "videos", r2) == 0  # 자동 확인
assert main.add_entries([{"id": "removed0002", "url": "u", "title": "x"}], "videos", r2, skip_removed=False) == 1  # 직접 누른 받기
main.delete_job(main.q("SELECT id FROM jobs WHERE video_id='removed0002'")[0]["id"])
main.delete_sub(r2)
assert not main.q("SELECT 1 FROM removed WHERE video_id='removed0002'")
assert main.clear_removed()["cleared"] >= 0 and main.q("PRAGMA index_list(jobs)")
# 다시보기 건너뛰기는 매번 지금 기록으로 판단 (녹화를 지우면 바로 다시보기를 받음)
rz = "6" * 32
main.q("INSERT INTO jobs(video_id,url,title,opts,live,status,live_open,meta) VALUES('chzzk-live-9951',?,'방송','{}',1,'done','2026-10-28 20:00:00',?)",
       (f"https://chzzk.naver.com/live/{rz}", json.dumps({"duration": 3000})))
real_api, main.chzzk_api = main.chzzk_api, lambda path: {"liveOpenDate": "2026-10-28 20:00:00"}
assert main.recorded_replay(rz, {"videoNo": 9951, "videoType": "REPLAY", "duration": 3000})
main.q("DELETE FROM jobs WHERE video_id='chzzk-live-9951'")
main.q("INSERT INTO jobs(video_id,url,title,opts,live,status,live_open) VALUES('chzzk-live-9952',?,'다른 방송','{}',1,'done','2026-10-01 20:00:00')", (f"https://chzzk.naver.com/live/{rz}",))
assert not main.recorded_replay(rz, {"videoNo": 9951, "videoType": "REPLAY", "duration": 3000})  # 녹화를 지웠으니 다시보기를 받음
main.chzzk_api = real_api
# '지금 확인'은 지운 영상을 그대로 건너뜀 (새 구독 첫 확인만 지운 영상도 받음)
main.q("INSERT INTO subs(url, name, last_checked) VALUES('https://www.youtube.com/@ck1', 'ck1', 5000)")
ck1 = main.q("SELECT id FROM subs WHERE name='ck1'")[0]["id"]
main.check_now(ck1)
assert main.q("SELECT last_checked FROM subs WHERE id=?", (ck1,))[0]["last_checked"] == 1
main.STATE.pop("audit_now", None); main.WAKE.clear()
# 유튜브 차단 중에도 점검은 치지직 채널을 비교함 (유튜브만 건너뜀)
main.q("UPDATE subs SET enabled=0")
main.q("INSERT INTO subs(url, name, kinds, enabled) VALUES('https://chzzk.naver.com/" + "5" * 32 + "', 'cz_audit', 'videos', 1), ('https://www.youtube.com/@yt_audit', 'yt_audit', 'videos', 1)")
real_le, real_sleep2 = main.list_entries, main.time.sleep
main.list_entries = lambda u, limit=None: ([{"id": "czaudit01", "url": "https://chzzk.naver.com/video/1", "title": "다시보기"}], "c", "videos")
main.time.sleep = lambda x: None
main.STATE["paused_until"] = main.time.time() + 600
main.run_audit(main.settings())
main.STATE["paused_until"] = 0
main.list_entries, main.time.sleep = real_le, real_sleep2
res = json.loads(main.q("SELECT result FROM audits ORDER BY id DESC LIMIT 1")[0]["result"])
assert [x["name"] for x in res["subs"]] == ["cz_audit"] and res["subs"][0]["platform"] == "chzzk" and "치지직은 계속" in res["aborted"]
main.q("DELETE FROM subs WHERE name IN ('cz_audit','yt_audit')")
print("queue page ok")

# 저장 취소: ffmpeg 가 출력 없이 멈춰 있어도 바로 끝남 (예전엔 출력 줄이 와야 취소를 봤음)
main.CANCEL.add(9901)
t0 = main.time.time()
assert main.run_ffmpeg(["sleep", "30"], 0, 9901) is not None and main.time.time() - t0 < 5
main.CANCEL.discard(9901)
# 녹화 중지를 이미 눌렀으면 다시 눌러도 '취소(파일 삭제)'가 되지 않음 → 저장 유지
jid = main.q("INSERT INTO jobs(video_id, url, title, status, live) VALUES('stopx', 'https://chzzk.naver.com/live/x', 't', 'downloading', 1) RETURNING id")[0]["id"]
main.STOPPED.add(jid); main.LIVE[jid] = {"status": "saving"}
assert main.cancel(jid) == {"saved": True} and jid not in main.CANCEL
assert main.live_state(main.q("SELECT * FROM jobs WHERE id=?", (jid,))[0]).get("stopping")
main.STOPPED.discard(jid); main.LIVE.pop(jid, None); main.q("DELETE FROM jobs WHERE id=?", (jid,))
# kill_same: 같은 프로세스만 강제 종료
pr = main.subprocess.Popen(["sleep", "30"])
main.kill_same(pr.pid, [b"other"]); assert pr.poll() is None
main.kill_same(pr.pid, open(f"/proc/{pr.pid}/cmdline", "rb").read().split(b"\0")); assert pr.wait(5) == -9
print("cancel/tune ok")

# 진단: 쿠키 · 토큰은 가리고 프로세스 · 스레드 · 상태 · 멈춤 순간 기록이 들어감
assert main.hide_secret("Cookie: NID_AUT=abc; NID_SES=x") == "Cookie: ***"
assert main.hide_secret("https://a.b/c.m3u8?hdnts=st=1~exp=2") == "https://a.b/c.m3u8?***"
pr = main.subprocess.Popen(["ffmpeg", "-v", "error", "-re", "-f", "lavfi", "-i", "nullsrc=s=16x16:r=1", "-headers", "Cookie: SECRET1", "-f", "null", "/x/[diag0001]"])
main.time.sleep(1)
main.snapshot("테스트 멈춤")
import io, zipfile
z = zipfile.ZipFile(io.BytesIO(main.diag().body))
names = set(z.namelist())
assert {"processes.txt", "threads.txt", "state.json", "jobs_active.json"} <= names and any(n.startswith("stall-") for n in names), names
ptxt = z.read("processes.txt").decode()
assert "[diag0001]" in ptxt and "SECRET1" not in ptxt and "상태 " in ptxt
assert "테스트 멈춤" in z.read(next(n for n in names if n.startswith("stall-"))).decode() and "MainThread" in z.read("threads.txt").decode()
pr.kill(); pr.wait()
print("diag ok")

# 방송이 끝났는데 API 가 늦게 알려 줘 만든 이어 녹화 조각: '방송 중이 아님' → 오류 카드 대신 목록에서 빼고 앞 조각의 끊김 표시 지움
cu = "https://chzzk.naver.com/live/" + "d" * 32
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,cut) VALUES('chzzk-live-777',?,'끝','{}','done',1,123)", (cu,))
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live) VALUES('chzzk-live-777-p2',?,'끝','{}','downloading',1)", (cu,))
pj = main.q("SELECT * FROM jobs WHERE video_id='chzzk-live-777-p2'")[0]
real = (main.yt_dlp.YoutubeDL.extract_info, main.live_now, main.time.sleep, main.live_ended)
main.yt_dlp.YoutubeDL.extract_info = lambda self, *a, **k: (_ for _ in ()).throw(main.yt_dlp.utils.DownloadError("ERROR: [chzzk:live] ddd: The channel is not currently live"))
ended = []
main.live_now, main.time.sleep, main.live_ended = (lambda job, **k: False), (lambda sec: None), (lambda job: ended.append(job["video_id"]))
main.run_job(pj, main.job_settings(pj))
main.continue_live(pj)  # 빠진 작업이면 아무것도 안 함
main.time.sleep = real[2]; main.time.sleep(0.5)
assert not main.q("SELECT 1 FROM jobs WHERE id=?", (pj["id"],)) and ended == ["chzzk-live-777"]
assert main.q("SELECT cut FROM jobs WHERE video_id='chzzk-live-777'")[0]["cut"] is None
main.yt_dlp.YoutubeDL.extract_info, main.live_now, main.time.sleep, main.live_ended = real
main.q("DELETE FROM jobs WHERE video_id LIKE 'chzzk-live-777%'")
print("phantom part ok")

# 점검 결과 유튜브 · 치지직 따로 보기
ya = main.q("INSERT INTO jobs(video_id,url,title,opts,status,filepath) VALUES('aplat_y01','https://www.youtube.com/watch?v=aplat_y01','유','{}','error',NULL) RETURNING id")[0]["id"]
ca = main.q("INSERT INTO jobs(video_id,url,title,opts,status) VALUES('aplat_c01','https://chzzk.naver.com/video/9','치','{}','error') RETURNING id")[0]["id"]
main.q("INSERT INTO audits(started, finished, result) VALUES(?,?,?)", (main.time.time(), main.time.time(), json.dumps({
    "subs": [{"name": "y", "platform": "youtube", "missing": 2}, {"name": "c", "platform": "chzzk", "missing": 1}], "missing_added": 3,
    "gone": [], "file_issues": [], "files_checked": 5, "files_by": {"youtube": 3, "chzzk": 2}, "retried": 1, "retried_by": {"chzzk": 1},
    "gave_up": [{"id": ya, "title": "유", "error": "x"}, {"id": ca, "title": "치", "error": "x"}], "aborted": "유튜브 차단"})))
main.STATE.pop("audit_cache", None)
y, c = main.audit("youtube")["history"][0]["result"], main.audit("chzzk")["history"][0]["result"]
assert [g["id"] for g in y["gave_up"]] == [ya] and [g["id"] for g in c["gave_up"]] == [ca] and y["gave_up_n"] == 1
assert (y["missing_added"], c["missing_added"], y["files_checked"], c["files_checked"], y["retried"], c["retried"]) == (2, 1, 3, 2, 0, 1)
assert y.get("aborted") and not c.get("aborted") and len(main.audit()["history"][0]["result"]["gave_up"]) == 2
main.q("DELETE FROM jobs WHERE id IN (?,?)", (ya, ca)); main.q("DELETE FROM audits WHERE id=(SELECT MAX(id) FROM audits)")
print("audit platform ok")

# 취소: 종료 신호(15)를 무시·늦게 처리하는 프로그램도 한 번에 끝냄 (예전엔 두 번 눌러야 했음)
main.shutil.copy(main.sys.executable, "/tmp/ffmpeg")
pr = main.subprocess.Popen(["/tmp/ffmpeg", "-c", "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(30)", "o [cancel0001].mp4"])
cj = main.q("INSERT INTO jobs(video_id,url,title,opts,status) VALUES('cancel0001','https://www.youtube.com/watch?v=cancel0001','c','{}','downloading') RETURNING id")[0]["id"]
main.LIVE[cj] = {"status": "downloading"}; main.time.sleep(0.5)
main.cancel(cj)
assert pr.wait(3) == -9 and cj in main.CANCEL
main.CANCEL.discard(cj); main.LIVE.pop(cj, None); main.q("DELETE FROM jobs WHERE id=?", (cj,))
print("cancel once ok")

# ── 2.0.0 보안 · 다운로드 고침 ──
# 다른 사이트가 내 브라우저를 시켜 보낸 요청은 막음 (읽기 · 같은 주소 · 브라우저가 아닌 호출은 그대로)
H = {"host": "nas:8945"}
assert main.cross_site("POST", H | {"origin": "http://evil.example"}) and main.cross_site("DELETE", H | {"origin": "null"})
assert main.cross_site("GET", H | {"origin": "http://evil.example"}, ws=True)  # 로그인용 브라우저 화면(웹소켓)
assert not main.cross_site("POST", H | {"origin": "http://nas:8945"}) and not main.cross_site("POST", H) and not main.cross_site("GET", H | {"origin": "http://evil.example"})
assert not main.cross_site("POST", {"host": "127.0.0.1:8000", "x-forwarded-host": "tube.example.com", "origin": "https://tube.example.com"})  # 리버스 프록시
assert main.cross_site("POST", H | {"origin": "http://nas:8945", "sec-fetch-site": "cross-site"}) and not main.cross_site("POST", {"host": "x", "origin": "https://y", "sec-fetch-site": "same-origin"})
# 비밀번호: 안 정하면 누구나, 정하면 맞는 비밀번호나 받은 쿠키만
import base64 as _b64
assert main.authed({})
main.PASSWORD = "비밀번호 1"
basic = lambda pw: {"authorization": "Basic " + _b64.b64encode(f"아무개:{pw}".encode()).decode()}
assert main.authed(basic("비밀번호 1")) and not main.authed(basic("틀림")) and not main.authed({}) and not main.authed({"authorization": "Basic !!!"})
assert main.authed({"cookie": "a=b; " + main.AUTH_COOKIE}) and not main.authed({"cookie": "chitube=0"})
main.PASSWORD = ""
# 문지기를 실제로 거쳐서: 다른 사이트 요청 403, 웹소켓 닫기, 정상 응답엔 보안 헤더
import asyncio as _aio
def through(scope_type, method="POST", headers=()):
    sent = []
    async def recv(): return {"type": "websocket.connect" if scope_type == "websocket" else "http.request", "body": b""}
    async def send(m): sent.append(m)
    async def inner(scope, receive, send_):
        await send_({"type": "http.response.start", "status": 200, "headers": []})
    _aio.run(main.Guard(inner)({"type": scope_type, "method": method, "path": "/api/x", "headers": [(k.encode(), v.encode()) for k, v in headers]}, recv, send))
    return sent
assert through("http", headers=[("host", "nas"), ("origin", "http://evil.example")])[0]["status"] == 403
assert through("websocket", headers=[("host", "nas"), ("origin", "http://evil.example")])[0] == {"type": "websocket.close", "code": 1008}
ok = through("http", headers=[("host", "nas"), ("origin", "http://nas")])[0]
assert ok["status"] == 200 and (b"x-frame-options", b"SAMEORIGIN") in ok["headers"] and (b"x-content-type-options", b"nosniff") in ok["headers"]
# 주소: http(s) 만, 구독은 영상 하나의 주소를 받지 않음
for bad_url, fn in (("file:///etc/passwd", main.download), ("javascript:alert(1)", main.download), ("https://www.youtube.com/watch?v=abcdefghijk", main.add_sub), ("https://youtu.be/abcdefghijk", main.add_sub)):
    try:
        fn(main.Url(url=bad_url)); assert False, bad_url
    except main.HTTPException as e:
        assert e.status_code == 400
# 취소했거나 실패한 영상의 주소를 다시 넣으면 다시 대기열로 (고른 해상도도 반영). 받은 영상 · 구독 확인은 그대로
for vid, st in (("requeue0001", "cancelled"), ("requeue0002", "error"), ("requeue0003", "done")):
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,error,retries) VALUES(?,?,?,?,?,?,?)", (vid, "u", "t", "{}", st, "오류" if st == "error" else None, 6))
ents = [{"id": v, "url": "u", "title": "t"} for v in ("requeue0001", "requeue0002", "requeue0003")]
main.add_entries(ents, "videos", sub_id=fx)  # 구독 확인으로 다시 보여도 취소한 영상은 그대로
assert main.job_col(main.q("SELECT id FROM jobs WHERE video_id='requeue0001'")[0]["id"], "status") == "cancelled"
assert main.add_entries(ents, "videos", opts={"max_height": "720"}) == 2
rq = {r["video_id"]: r for r in main.q("SELECT * FROM jobs WHERE video_id LIKE 'requeue%'")}
assert [rq[f"requeue000{i}"]["status"] for i in (1, 2, 3)] == ["queued", "queued", "done"] and rq["requeue0002"]["error"] is None and rq["requeue0002"]["retries"] == 0
assert json.loads(rq["requeue0001"]["opts"]) == {"max_height": "720"}
# 치지직 방송 감시: 채널 하나가 실패해도(없어진 채널 404) 뒤 채널은 계속 확인 → 녹화 시작
main.q("DELETE FROM subs WHERE url LIKE '%chzzk.naver.com%'")
bad_c, good_c = "1" * 32, "2" * 32
for c_, n_ in ((bad_c, "없어진 채널"), (good_c, "방송 중 채널")):
    main.q("INSERT INTO subs(url, name, kinds, enabled) VALUES(?, ?, 'streams', 1)", (f"https://chzzk.naver.com/{c_}", n_))
def live_or_404(cid):
    if cid == bad_c:
        raise OSError("HTTP Error 404: Not Found")
    return [{"id": "chzzk-live-9701", "url": f"https://chzzk.naver.com/live/{cid}", "title": "방송", "live_status": "is_live"}]
real_cl, main.chzzk_live, real_sleep, main.time.sleep = main.chzzk_live, live_or_404, main.time.sleep, lambda x: None
main.chzzk_watch_step(); main.chzzk_watch_step()
main.chzzk_live, main.time.sleep = real_cl, real_sleep
assert main.q("SELECT 1 FROM jobs WHERE video_id='chzzk-live-9701'") and sum("방송 확인 실패" in l["msg"] for l in main.LOG) == 1
# 저장 폴더 하나가 잘못돼도 상태 화면은 열림 (절대 경로를 쓰다가 서버 루트 연결을 뺀 경우)
main.q("INSERT OR REPLACE INTO settings VALUES('chzzk_folder', '/volume9/없는연결')")
real_host, main.HOST = main.HOST, "/없는_host"
assert main.status()["disks"]
main.HOST = real_host
main.q("DELETE FROM settings WHERE key='chzzk_folder'")
print("보안 · 다운로드 고침 검사 통과")

# ───── 2.0.1 고침 검사 ─────
import collections as _c, subprocess as _sp
from fastapi import HTTPException as _HE
def _raises(code, f, *a, **k):
    try:
        f(*a, **k)
    except _HE as e:
        return e.status_code == code
    return False
# 썸네일: 채널 · 재생목록 항목은 'thumbnails' 목록만 옴 → 받는 동안에도 보이게 주소를 넣음
assert main.thumb_of({"thumbnail": "https://i/a.jpg"}) == "https://i/a.jpg"
assert main.thumb_of({"thumbnails": [{"url": "https://i/s.jpg"}, {"url": "https://i/b.jpg"}, {"id": "x"}]}) == "https://i/b.jpg"
assert main.thumb_of({}) is None and main.thumb_of({"thumbnail": "/etc/passwd"}) is None
main.add_entries([{"id": "thumbflat01", "url": "https://www.youtube.com/watch?v=thumbflat01", "title": "t", "thumbnails": [{"url": "https://i/f.jpg"}]}], "videos")
assert main.q("SELECT thumb FROM jobs WHERE video_id='thumbflat01'")[0]["thumb"] == "https://i/f.jpg"
# 받는 중인 영상의 썸네일 파일 (아직 파일 경로가 없어도 저장 폴더에서 찾음)
real_out, main.OUT = main.OUT, tempfile.mkdtemp()
main.q("UPDATE jobs SET status='downloading' WHERE video_id='thumbflat01'")
tj = main.q("SELECT id FROM jobs WHERE video_id='thumbflat01'")[0]["id"]
assert _raises(404, main.job_thumb, tj)
os.makedirs(os.path.join(main.OUT, "YouTube", "채널", "v [thumbflat01]"))
tjpg = os.path.join(main.OUT, "YouTube", "채널", "v [thumbflat01]", "v [thumbflat01].jpg"); open(tjpg, "wb").close()
open(tjpg[:-4] + ".f399.mp4.part", "wb").close()
assert main.job_thumb(tj).path == tjpg
# 임시파일 정리: 이름 끝이 임시파일 꼴일 때만 (제목에 '.saving.' 이 든 멀쩡한 영상은 그대로)
keep1, gone1, gone2 = (os.path.join(main.OUT, n) for n in ("Life.saving.tips [tempkeep001].mp4", "녹화 [chzzk-live-1].saving.mp4", "녹화 [chzzk-live-1].mp4.merging.mp4"))
for f in (keep1, gone1, gone2):
    open(f, "wb").close()
main.sweep_temp()
assert os.path.exists(keep1) and not os.path.exists(gone1) and not os.path.exists(gone2)
main.q("UPDATE jobs SET status='cancelled' WHERE video_id='thumbflat01'")
main.OUT = real_out
# 저장 기준 폴더 끝에 / 가 있어도
real_out, main.OUT = main.OUT, "/downloads/"
assert main.safe_dir("a") == "/downloads/a"
main.OUT = real_out
# 빈 재생목록 · 탭은 영상 0개 (목록 자체가 영상 한 개로 들어가지 않음), 영상 하나의 주소는 그 영상
class ListDL:
    info = {}
    def __init__(self, o): pass
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def extract_info(self, *a, **k): return ListDL.info
real_dl, main.yt_dlp.YoutubeDL = main.yt_dlp.YoutubeDL, ListDL
ListDL.info = {"id": "PLempty", "title": "빈 목록", "entries": []}
assert main.list_entries("https://www.youtube.com/playlist?list=PLempty")[0] == []
ListDL.info = {"id": "single00001", "title": "하나"}
assert [e["id"] for e in main.list_entries("https://www.youtube.com/watch?v=single00001")[0]] == ["single00001"]
# 구독: 같은 채널을 다른 꼴 주소로 넣어도 하나, 이미 있으면 409, 해상도에 글자면 400
ListDL.info = {"id": "UCdup", "channel": "겹침 채널", "entries": []}
assert main.add_sub(main.Url(url="https://www.youtube.com/@dupch/videos"))["name"] == "겹침 채널"
assert main.q("SELECT url FROM subs WHERE name='겹침 채널'") == [{"url": "https://www.youtube.com/@dupch"}]
assert _raises(409, main.add_sub, main.Url(url="https://www.youtube.com/@dupch/"))
assert _raises(400, main.add_sub, main.Url(url="https://www.youtube.com/@dupch2", max_height="abc"))
main.yt_dlp.YoutubeDL = real_dl
assert _raises(400, main.clean_opts, main.Opts(max_height="1080p")) and main.clean_opts(main.Opts(max_height="720"))["max_height"] == "720"
# 치지직: 없는 채널(내용이 빈 응답)은 400
real_api = main.chzzk_api
main.chzzk_api = lambda p: None
assert _raises(400, main.add_sub, main.Url(url="https://chzzk.naver.com/" + "a" * 32))
# 치지직 정기 확인 · 점검: 이미 녹화 중이면 새 녹화를 만들지 않음 (주소로 직접 받기는 그대로)
main.chzzk_api = lambda p: {"channelId": "b" * 32, "channelName": "방송인"}
real_cl, real_rec = main.chzzk_live, main.recording
main.chzzk_live, main.recording = (lambda cid: [{"id": "chzzk-live-555"}]), (lambda cid: True)
lu = "https://chzzk.naver.com/live/" + "b" * 32
assert main.chzzk_entries(lu, 15)[0] == [] and main.chzzk_entries(lu)[0] == [{"id": "chzzk-live-555"}]
main.recording = lambda cid: False
assert main.chzzk_entries(lu, 15)[0] == [{"id": "chzzk-live-555"}]
main.chzzk_api, main.chzzk_live, main.recording = real_api, real_cl, real_rec
# 구독 삭제: 남는 영상은 구독 연결을 끊음 (구독 번호가 다시 쓰여 다른 채널 영상으로 잡히지 않게) · 다시 구독하면 다시 연결 + 종류도 맞춤
main.q("INSERT INTO subs(url, name) VALUES('https://www.youtube.com/@reuse1', 'reuse1')")
rs = main.q("SELECT id FROM subs WHERE name='reuse1'")[0]["id"]
main.q("INSERT INTO jobs(video_id,url,title,opts,status,sub_id,kind) VALUES('reusedone01','u','d','{}','done',?,'videos')", (rs,))
main.delete_sub(rs)
assert main.q("SELECT sub_id FROM jobs WHERE video_id='reusedone01'")[0]["sub_id"] is None
main.q("INSERT INTO subs(url, name) VALUES('https://www.youtube.com/@reuse2', 'reuse2')")
rs2 = main.q("SELECT id FROM subs WHERE name='reuse2'")[0]["id"]
assert not main.q("SELECT 1 FROM jobs WHERE sub_id=?", (rs2,))
main.add_entries([{"id": "reusedone01", "url": "u", "title": "d"}], "streams", rs2)
assert main.q("SELECT sub_id, kind FROM jobs WHERE video_id='reusedone01'") == [{"sub_id": rs2, "kind": "streams"}]
main.delete_sub(rs2)
# 다시 받기: 자동 재시도 횟수도 처음부터
main.q("INSERT INTO jobs(video_id,url,title,opts,status,retries) VALUES('retryzero01','u','r','{}','error',6)")
rz1 = main.q("SELECT id FROM jobs WHERE video_id='retryzero01'")[0]["id"]
main.redownload(rz1)
assert main.q("SELECT status, retries FROM jobs WHERE id=?", (rz1,)) == [{"status": "queued", "retries": 0}]
main.q("UPDATE jobs SET status='cancelled' WHERE id=?", (rz1,))
# 최근 속도: 시작부터 평균이 아니라 최근 몇 초
h = _c.deque()
assert main.rate(h, 100.0, 0) is None and main.rate(h, 100.5, 500) is None
assert main.rate(h, 101.0, 1000) == 1000 and main.rate(h, 104.0, 4000) == 1000
for i in range(1, 21):  # 그 뒤 10초는 10배 빠르게 → 최근 속도는 10000 (시작부터 평균이면 6800)
    v = main.rate(h, 104.0 + i * 0.5, 4000 + i * 5000)
assert v == 10000 and len(h) < 20
assert main.rate(_c.deque([(0.0, 900)]), 2.0, 100) == 0  # 받은 양이 줄어든 것처럼 보여도 음수 속도는 없음
# 진행 표시: 영상 + 소리를 합친 전체 기준, 자막 파일의 숫자는 안 보임, 다 받은 뒤엔 무엇을 하는지 + 받은 양
seen = []
hd = tempfile.mkdtemp()
main.subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10", "-t", "2", f"{hd}/h [hooktest001].mkv"], check=True)
class HookDL(FakeDL):
    def __init__(self, o): self.params, self.o = {"outtmpl": {"default": ""}}, o
    def extract_info(self, *a, **k): return {"title": "진행", "upload_date": "20261208", "thumbnails": [{"url": "https://i/late.jpg"}]}
    def prepare_filename(self, raw): return f"{hd}/h [hooktest001].mkv"
    def process_ie_result(self, raw, download=True):
        ph, pp = self.o["progress_hooks"][0], self.o["postprocessor_hooks"][0]
        snap = lambda: seen.append(dict(main.LIVE[hj["id"]]))
        snap()
        ph({"status": "downloading", "downloaded_bytes": 9000, "speed": 5e5, "filename": "x.ko.vtt", "info_dict": {"ext": "vtt"}}); snap()  # 자막
        pp({"status": "started", "postprocessor": "FFmpegThumbnailsConvertor", "info_dict": {"format_id": "399+140", "requested_formats": [
            {"format_id": "399", "filesize": 3000}, {"format_id": "140", "filesize_approx": 1000}]}}); snap()
        ph({"status": "downloading", "downloaded_bytes": 1500, "total_bytes": 3000, "filename": "v", "info_dict": {"format_id": "399"}}); snap()
        ph({"status": "downloading", "downloaded_bytes": 3000, "total_bytes": 3000, "filename": "v", "info_dict": {"format_id": "399"}})
        ph({"status": "finished", "downloaded_bytes": 3000, "total_bytes": 3000, "filename": "v", "info_dict": {"format_id": "399"}})
        ph({"status": "downloading", "downloaded_bytes": 500, "total_bytes": 1000, "filename": "a", "info_dict": {"format_id": "140"}}); snap()
        pp({"status": "started", "postprocessor": "Merger", "info_dict": {}}); snap()
        return {"title": "진행", "requested_downloads": [{"filepath": f"{hd}/h [hooktest001].mkv"}]}
real_dl, main.yt_dlp.YoutubeDL = main.yt_dlp.YoutubeDL, HookDL
main.q("INSERT INTO jobs(video_id,url,title,opts,status) VALUES('hooktest001','https://www.youtube.com/watch?v=hooktest001','h','{}','downloading')")
hj = main.q("SELECT * FROM jobs WHERE video_id='hooktest001'")[0]
main.run_job(hj, main.job_settings(hj))
main.yt_dlp.YoutubeDL = real_dl
assert seen[0].get("step") == "영상 정보 확인 중" and seen[1] == {"status": "downloading", "progress": 0, "step": "자막 받는 중"}, seen[:2]
assert seen[2].get("step") == "받기 시작하는 중"
assert (seen[3]["bytes"], seen[3]["total"], round(seen[3]["progress"], 1)) == (1500, 4000, 37.5), seen[3]
assert (seen[4]["bytes"], seen[4]["total"], round(seen[4]["progress"], 1)) == (3500, 4000, 87.5), seen[4]  # 소리로 넘어가도 0% 로 안 돌아감
assert seen[5] == {"status": "downloading", "progress": 100, "post": "영상 · 소리 합치는 중", "bytes": 3500}, seen[5]
r = main.q("SELECT status, thumb FROM jobs WHERE id=?", (hj["id"],))[0]
assert r == {"status": "done", "thumb": "https://i/late.jpg"}, r  # 썸네일 없이 들어간 영상은 받을 때 채움
# 채널 탭 · 재생목록 주소가 영상 한 개로 들어온 작업은 통째로 받지 않고 오류로
class TabDL(FakeDL):
    def extract_info(self, *a, **k): return {"_type": "playlist", "id": "UCx", "title": "탭", "entries": iter(())}
    def process_ie_result(self, raw, download=True): raise AssertionError("목록을 통째로 받으려 함")
real_dl, main.yt_dlp.YoutubeDL = main.yt_dlp.YoutubeDL, TabDL
main.q("INSERT INTO jobs(video_id,url,title,opts,status) VALUES('UCx','https://www.youtube.com/@x/playlists','탭','{}','downloading')")
tb = main.q("SELECT * FROM jobs WHERE video_id='UCx'")[0]
main.run_job(tb, main.job_settings(tb))
main.yt_dlp.YoutubeDL = real_dl
r = main.q("SELECT status, error FROM jobs WHERE id=?", (tb["id"],))[0]
assert r["status"] == "error" and "영상 하나의 주소가 아닙니다" in r["error"], r
main.q("DELETE FROM jobs WHERE id=?", (tb["id"],))
# 치지직이 429 를 줘도 유튜브를 쉬게 하지 않고, 그 작업을 쉬지 않고 되풀이하지도 않음
class Cz429(FakeDL):
    def extract_info(self, *a, **k): raise main.yt_dlp.utils.DownloadError("ERROR: HTTP Error 429: Too Many Requests")
real_dl, main.yt_dlp.YoutubeDL = main.yt_dlp.YoutubeDL, Cz429
main.STATE["paused_until"] = 0
main.q("INSERT INTO jobs(video_id,url,title,opts,status) VALUES('99429','https://chzzk.naver.com/video/99429','c','{}','downloading')")
cz9 = main.q("SELECT * FROM jobs WHERE video_id='99429'")[0]
main.run_job(cz9, main.job_settings(cz9))
main.yt_dlp.YoutubeDL = real_dl
assert not main.paused() and main.q("SELECT status FROM jobs WHERE id=?", (cz9["id"],))[0]["status"] == "error"
main.q("DELETE FROM jobs WHERE id=?", (cz9["id"],))
main.q("INSERT INTO subs(url, name, kinds, last_checked) VALUES(?, 'cz429', 'videos', 5)", ("https://chzzk.naver.com/" + "c" * 32,))
cs = main.q("SELECT * FROM subs WHERE name='cz429'")[0]
real_enq, real_sleep = main.list_entries, main.time.sleep
main.list_entries, main.time.sleep = (lambda *a, **k: (_ for _ in ()).throw(OSError("HTTP Error 429: Too Many Requests"))), (lambda x: None)
main.check_sub(cs, main.settings())
assert not main.paused() and "429" in main.q("SELECT last_error FROM subs WHERE id=?", (cs["id"],))[0]["last_error"]
main.list_entries = real_enq
main.delete_sub(cs["id"])
# 영상 사이 쉬기: 쉬는 시간이 안 끝났으면 어느 스레드도 유튜브를 가져오지 않음 (치지직 · 생방송 녹화는 그대로)
asked = []
def spy_claim(live, yt, cz):
    asked.append((yt, cz))
    raise KeyboardInterrupt
real_claim, main.claim = main.claim, spy_claim
main.q("INSERT OR REPLACE INTO settings VALUES('concurrency','1')")
for next_at, live in ((main.time.time() + 100, 0), (0, 0), (main.time.time() + 100, 1)):
    main.STATE["next_at"] = next_at
    try:
        main.worker_step(0, live)
    except KeyboardInterrupt:
        pass
main.claim, main.STATE["next_at"] = real_claim, 0
assert [a[0] for a in asked] == [0, 1, int(main.settings()["live_concurrency"])] and all(a[1] > 0 for a in asked), asked
main.time.sleep = real_sleep
# 점검: 파일 검사가 시간 초과 · 파일 사라짐으로 실패하면 그 파일만 건너뜀
real_pd = main.probe_duration
main.probe_duration = lambda p: (_ for _ in ()).throw(_sp.TimeoutExpired("ffprobe", 120))
fi = os.path.join(tempfile.mkdtemp(), "f.mp4"); open(fi, "wb").write(b"x")
assert main.file_issue({"filepath": fi, "meta": "{}", "live": 0}) is None
main.probe_duration = real_pd
# 점검이 중간에 실패해도 기록은 남음 (안 남으면 '점검할 시각'이 계속 참이라 끝없이 다시 돌았음) · 재생목록은 '원본 사라짐' 판정 안 함
main.q("INSERT INTO subs(url, name, kinds) VALUES('https://www.youtube.com/playlist?list=PLaudit', 'plaudit', 'videos')")
real_le, real_fi, real_msg, real_sleep = main.list_entries, main.file_issue, main.mark_source_gone, main.time.sleep
main.list_entries, main.time.sleep = (lambda u, limit=None: ([], "x", "videos")), (lambda x: None)
called = []
main.mark_source_gone = lambda sid, kind, listed, sure=True: called.append(sid) or []
main.file_issue = lambda j: (_ for _ in ()).throw(RuntimeError("검사 도구 고장"))
n0 = main.q("SELECT COUNT(*) n FROM audits")[0]["n"]
main.run_audit(main.settings())
last = json.loads(main.q("SELECT result FROM audits ORDER BY id DESC LIMIT 1")[0]["result"])
assert main.q("SELECT COUNT(*) n FROM audits")[0]["n"] == min(n0 + 1, 30) and "검사 도구 고장" in last["aborted"] and last["file_issues"] == [] and not main.STATE["auditing"]
pl_id = main.q("SELECT id FROM subs WHERE name='plaudit'")[0]["id"]
assert pl_id not in called and called  # 채널 구독은 판정함
assert not main.audit_due(main.audit_hours(main.settings()), main.q("SELECT MAX(started) t FROM audits")[0]["t"])
assert main.audit()["history"][0]["result"]["file_issues_n"] == 0  # 화면용 응답도 그대로 열림
main.list_entries, main.file_issue, main.mark_source_gone, main.time.sleep = real_le, real_fi, real_msg, real_sleep
main.delete_sub(pl_id)
# 다시보기로 메운 뒤 끊긴 녹화본 지우기: 같은 구독의 녹화만 (시작 시각이 같은 다른 채널 녹화는 그대로)
main.q("INSERT INTO jobs(video_id,url,title,opts,live,status,live_open,sub_id) VALUES('chzzk-live-8801','u','가','{}',1,'done','2026-12-08 20:00:00',901),('chzzk-live-8802','u','나','{}',1,'done','2026-12-08 20:00:00',902)")
main.drop_recordings("2026-12-08 20:00:00", 901)
assert [r["video_id"] for r in main.q("SELECT video_id FROM jobs WHERE video_id LIKE 'chzzk-live-880%'")] == ["chzzk-live-8802"]
main.q("DELETE FROM jobs WHERE video_id='chzzk-live-8802'")
# 녹화 프로그램이 뜨기 전에 누른 취소 → 진행 확인 스레드가 녹화를 끝냄 (신호만 남아 나중에 녹화본을 지우지 않게)
main.q("INSERT INTO jobs(video_id,url,title,opts,live,status) VALUES('chzzk-live-8811','u','취소','{}',1,'downloading')")
cl = main.q("SELECT id FROM jobs WHERE video_id='chzzk-live-8811'")[0]["id"]
killed, stop = [], []
real_stop, real_sleep = main.stop_recording, main.time.sleep
main.stop_recording = lambda vid, now=False: killed.append((vid, now)) or stop.append(True)
main.time.sleep = lambda x: None
main.CANCEL.add(cl)
main.watch_size(cl, tempfile.mkdtemp(), "없는 이름", stop)
main.stop_recording, main.time.sleep = real_stop, real_sleep
main.CANCEL.discard(cl); main.LIVE.pop(cl, None)
assert killed == [("chzzk-live-8811", True)], killed
main.q("DELETE FROM jobs WHERE id=?", (cl,))
# 합치기: 두 번 누르면 두 번째는 409 (형식 검사보다 먼저 표시)
main.q("INSERT INTO jobs(video_id,url,title,opts,live,status,filepath) VALUES('chzzk-live-8821','u','합','{}',1,'done',?),('chzzk-live-8821-p2','u','합','{}',1,'done',?)", (fi, fi))
mg = main.q("SELECT id FROM jobs WHERE video_id='chzzk-live-8821'")[0]["id"]
main.MERGING.add(mg)
assert _raises(409, main.merge_parts, mg) and mg in main.MERGING
main.MERGING.discard(mg)
real_ps = main.probe_streams
main.probe_streams = lambda p: (_ for _ in ()).throw(RuntimeError("검사 실패"))
try:
    main.merge_parts(mg)
except RuntimeError:
    pass
main.probe_streams = real_ps
assert mg not in main.MERGING  # 검사에서 실패해도 '합치는 중' 표시가 남지 않음
main.q("DELETE FROM jobs WHERE video_id LIKE 'chzzk-live-8821%'")
# 시작할 때 끊긴 녹화분 찾기: 저장 폴더를 못 써도 프로그램은 켜짐
main.q("INSERT OR REPLACE INTO settings VALUES('youtube_folder', '/volume9/없는연결')")
real_host, main.HOST = main.HOST, "/없는_host"
assert main.kept_or_none({"video_id": "x", "url": "https://www.youtube.com/watch?v=x", "sub_id": None, "opts": "{}", "title": "t"}) is None
main.HOST = real_host
main.q("DELETE FROM settings WHERE key='youtube_folder'")
# 비밀번호 없이 쓸 때: 집 안 주소가 아닌 접속 주소(Host)는 막음 (나쁜 사이트가 자기 도메인을 내 서버 IP 로 돌리는 'DNS 바꿔치기')
for host, strange in (("192.168.0.5:8945", False), ("localhost:8945", False), ("nas", False), ("nas.local:8945", False), ("[::1]:8945", False), ("", False),
                      ("box.tail12.ts.net", False), ("evil.example:8945", True), ("192.168.0.5.evil.example", True), ("tube.example.com", True)):
    assert main.strange_host({"host": host}) == strange, host
assert through("http", "GET", [("host", "evil.example:8945")])[0]["status"] == 403
assert through("websocket", headers=[("host", "evil.example:8945"), ("origin", "http://evil.example:8945")])[0] == {"type": "websocket.close", "code": 1008}
assert through("http", "GET", [("host", "192.168.0.5:8945")])[0]["status"] == 200
main.ALLOW_ORIGINS = {"tube.example.com"}
assert not main.strange_host({"host": "tube.example.com"}) and not main.strange_host({"host": "tube.example.com:443"}) and main.strange_host({"host": "evil.example"})
main.ALLOW_ORIGINS = {"*"}
assert not main.strange_host({"host": "evil.example"})
main.ALLOW_ORIGINS, main.PASSWORD = set(), "pw"
assert not main.strange_host({"host": "tube.example.com"})  # 비밀번호가 있으면 어느 주소로든 (그 사이트는 비밀번호를 모름)
main.PASSWORD = ""
# 숫자 칸: '²' 같은 글자는 숫자가 아님 (예전엔 통과된 뒤 int() 에서 구독 확인이 멈췄음)
assert main.digits("30") and not main.digits("²") and not main.digits("") and not main.digits(None) and not main.digits("٣")
assert main.bad_setting("daily_limit", "²") and not main.bad_setting("daily_limit", "50")
assert _raises(400, main.clean_sub, main.Opts(min_min="²")) and main.audit_hours({"audit_hours": "4,²,16"}) == [4, 16]
assert main.restore_sub({"url": "https://www.youtube.com/@a", "min_min": "²", "interval_min": "٣٠"})[7:] == (None, "", "", "", 0, "")  # 끝 칸 = 발표곡 찾을 이름 (2.1.0)
# 받은 파일 보기: 영상 · 소리가 아니면 내려받기로만, 열려도 스크립트는 못 돌게
hd2 = tempfile.mkdtemp()
for n in ("a [filetest001].mp4", "b [filetest002].html"):
    open(os.path.join(hd2, n), "wb").close()
main.q("INSERT INTO jobs(video_id,url,title,opts,status,filepath) VALUES('filetest001','u','a','{}','done',?),('filetest002','u','b','{}','done',?)",
       (os.path.join(hd2, "a [filetest001].mp4"), os.path.join(hd2, "b [filetest002].html")))
f1, f2 = (main.job_file(main.q("SELECT id FROM jobs WHERE video_id=?", (v,))[0]["id"]) for v in ("filetest001", "filetest002"))
assert f1.headers["content-disposition"].startswith("inline") and f2.headers["content-disposition"].startswith("attachment")
assert f1.headers["content-security-policy"] == f2.headers["content-security-policy"] == "sandbox"
# 파일 지우기: 못 지워도(없는 폴더 · 잠김) 멈추지 않고 기록만, 없는 파일은 지운 것으로
assert main.rm(os.path.join(hd2, "없는 파일")) and not main.rm(hd2) and any("지우지 못함" in l["msg"] for l in main.LOG)
assert main.remove_files(os.path.join(hd2, "b [filetest002].html")) == 1
main.q("DELETE FROM jobs WHERE video_id LIKE 'filetest00%'")
# 받은 파일 검사: 한 번 실패해도 다시 봐서 멀쩡하면 통과 (검사 프로그램이 잠깐 실패한 걸 '손상'으로 보고 지우지 않게)
tries = iter([0, 12.0])
real_pd, real_sleep, main.probe_duration, main.time.sleep = main.probe_duration, main.time.sleep, (lambda p: next(tries)), (lambda x: None)
assert main.check_file("x") == (None, False)
main.probe_duration = lambda p: 0
assert main.check_file("x") == ("재생 불가 (손상)", True)
main.probe_duration, main.time.sleep = real_pd, real_sleep
# 죽은 스레드는 기록에 남음
th = main.threading.Thread(target=lambda: 1 / 0, name="시험 스레드"); th.start(); th.join()
assert any("스레드 오류 (시험 스레드): ZeroDivisionError" in l["msg"] for l in main.LOG)
# 예상 못 한 오류도 이유를 담아 응답 (화면에 '500' 숫자만 뜨지 않게)
class _Req:
    method = "GET"
    class url: path = "/api/x"
rsp = _aio.run(main.oops(_Req, RuntimeError("이유")))
assert rsp.status_code == 500 and "RuntimeError" in json.loads(rsp.body)["detail"] and "이유" in json.loads(rsp.body)["detail"]
# 진단 파일의 로그: 주소에 붙은 토큰은 가림
main.log("오류: 받기 실패 https://cdn.example/v.mp4?token=SECRET123&x=1 끝")
zd = zipfile.ZipFile(io.BytesIO(main.diag().body))
assert "SECRET123" not in zd.read("logs.txt").decode() and "https://cdn.example/v.mp4?***" in zd.read("logs.txt").decode()
# '다시 받기'로 기다리던 영상을 취소하거나 그 구독을 지우면: 비켜 둔 기존 파일을 되돌리고 '완료'로 (파일이 .keep 로 남지 않게)
kd2 = tempfile.mkdtemp()
for vid in ("keepcancel1", "keepdelsub1"):
    for ext in ("mp4", "jpg"):
        open(os.path.join(kd2, f"k [{vid}].{ext}"), "wb").close()
main.q("INSERT INTO subs(url, name) VALUES('https://www.youtube.com/@keepsub', 'keepsub')")
ks = main.q("SELECT id FROM subs WHERE name='keepsub'")[0]["id"]
main.q("INSERT INTO jobs(video_id,url,title,opts,status,filepath,sub_id,finished) VALUES('keepcancel1','u','k','{}','done',?,NULL,111),('keepdelsub1','u','k','{}','done',?,?,111),('keepqueued1','u','q','{}','queued',NULL,?,NULL)",
       (os.path.join(kd2, "k [keepcancel1].mp4"), os.path.join(kd2, "k [keepdelsub1].mp4"), ks, ks))
kid = {v: main.q("SELECT id FROM jobs WHERE video_id=?", (v,))[0]["id"] for v in ("keepcancel1", "keepdelsub1")}
for v in kid.values():
    main.redownload(v)
assert sorted(os.listdir(kd2)) == sorted(f"k [{v}].{e}.keep" for v in kid for e in ("mp4", "jpg"))
main.cancel(kid["keepcancel1"]); main.delete_sub(ks)
assert sorted(os.listdir(kd2)) == sorted(f"k [{v}].{e}" for v in kid for e in ("mp4", "jpg"))
assert main.q("SELECT video_id, status, sub_id, finished FROM jobs WHERE video_id LIKE 'keep%' ORDER BY video_id") == [
    {"video_id": "keepcancel1", "status": "done", "sub_id": None, "finished": 111}, {"video_id": "keepdelsub1", "status": "done", "sub_id": None, "finished": 111}]
# 저장 중 · 합치는 중인 녹화는 다시 받기도 막음
main.SAVING.add(kid["keepcancel1"])
assert _raises(409, main.redownload, kid["keepcancel1"])
main.SAVING.discard(kid["keepcancel1"])
main.q("DELETE FROM jobs WHERE video_id LIKE 'keep%'")
# 오류 확인: 고른 게 없으면(빈 목록) 아무것도 숨기지 않음 (예전엔 전부 숨겼음)
main.q("INSERT INTO jobs(video_id,url,title,opts,status,error) VALUES('seenempty01','u','e','{}','error','x')")
assert main.errors_seen(main.Ids(ids=[])) == {"hidden": 0} and main.errors_seen(main.Ids())["hidden"] >= 1
main.q("DELETE FROM jobs WHERE video_id='seenempty01'")
# 이어서 녹화: 대기열로 돌아간 녹화(유튜브 차단으로 쉼 등)는 그 작업이 다시 녹화 → 새 조각을 만들지 않음
main.q("INSERT INTO jobs(video_id,url,title,opts,live,status) VALUES('ytlivebot01','https://www.youtube.com/watch?v=ytlivebot01','봇','{}',1,'queued')")
yb = main.q("SELECT * FROM jobs WHERE video_id='ytlivebot01'")[0]
real_ln, main.live_now = main.live_now, lambda j, **k: True
main.continue_live(yb)
main.live_now = real_ln
assert not main.q("SELECT 1 FROM jobs WHERE video_id='ytlivebot01-p2'") and main.q("SELECT cut FROM jobs WHERE id=?", (yb["id"],))[0]["cut"] is None
main.q("DELETE FROM jobs WHERE id=?", (yb["id"],))
main.kill(2 ** 22 + 12345)  # 이미 끝난 프로세스여도 오류 없이
# 받기 멈춤: 새 영상(유튜브 · 치지직)을 시작하지 않고, 생방송 녹화는 계속
asked = []
real_claim, main.claim = main.claim, spy_claim
main.put_settings({"hold": "1"})
for live in (0, 1):
    try:
        main.worker_step(0, live)
    except KeyboardInterrupt:
        pass
main.claim = real_claim
assert asked[0] == (0, 0) and asked[1][0] > 0 and asked[1][1] > 0, asked
assert main.jobs()["hold"] is True and "daily_limit" in main.jobs() and main.bad_setting("hold", "2")
main.put_settings({"hold": "0"})
# 남은 공간의 '녹화 몇 시간 분량' 안내는 생방송을 녹화하는 사람에게만
main.q("UPDATE subs SET enabled=0"); main.q("UPDATE jobs SET status='cancelled' WHERE status='downloading'")
dk = [{"path": "/downloads", "free": 10e9}]
assert not any("녹화 약" in w for w in main.setting_warnings(main.settings(), dk))
main.q("INSERT INTO subs(url, name, kinds, last_checked) VALUES('https://www.youtube.com/@recwarn', 'recwarn', 'streams', 9e12)")
assert any("녹화 약" in w for w in main.setting_warnings(main.settings(), dk))
main.q("DELETE FROM subs WHERE name='recwarn'")
# 설정: 목록 · 묶음 · 참거짓 같은 값은 받지 않음 (글자로 바뀌어 저장되지 않게), 복원은 그런 값만 건너뜀
for v in ({"a": 1}, ["x"], True, None):
    assert _raises(400, main.put_settings, {"folder": v}), v
assert main.put_settings({"daily_limit": 120})["daily_limit"] == "120"
assert main.restore({"app": "chitube", "settings": {"folder": {"a": 1}, "daily_limit": 100}})["settings"] == 1 and main.settings()["folder"] == "YouTube"
# 점검: 썸네일 파일이 없는 받은 영상은 다시 만듦 (주소로 못 받으면 영상의 한 장면), 이미 있으면 그대로
td = tempfile.mkdtemp()
main.subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10", "-t", "2", f"{td}/t [thumbfix0001].mp4"], check=True)
tjob = {"filepath": f"{td}/t [thumbfix0001].mp4", "thumb": None, "url": "https://chzzk.naver.com/video/1", "video_id": "thumbfix0001", "title": "t"}
assert main.fix_thumb(tjob) and os.path.getsize(f"{td}/t [thumbfix0001].jpg") > 0
assert not main.fix_thumb(tjob)  # 이미 있음
assert not main.fix_thumb(tjob | {"filepath": f"{td}/없는 파일.mp4"})
ran = []
real_run = main.subprocess.run
def fake_run(cmd, **k):  # 주소로 받는 ffmpeg 만 흉내 (https 주소 · https 로만)
    if cmd[0] == "ffmpeg" and "-protocol_whitelist" in cmd:
        ran.append(cmd[cmd.index("-i") + 1]); open(cmd[-1], "wb").write(b"jpg")
        return main.subprocess.CompletedProcess(cmd, 0)
    return real_run(cmd, **k)
os.remove(f"{td}/t [thumbfix0001].jpg")
main.subprocess.run = fake_run
assert main.fix_thumb(tjob | {"thumb": "http://insecure/x.jpg", "url": "https://www.youtube.com/watch?v=thumbfix0001", "video_id": "abcdefghijk"})
main.subprocess.run = real_run
assert ran == ["https://i.ytimg.com/vi/abcdefghijk/maxresdefault.jpg"], ran
os.remove(f"{td}/t [thumbfix0001].jpg")
main.q("INSERT INTO jobs(video_id,url,title,opts,status,filepath,meta) VALUES('thumbfix0001','https://chzzk.naver.com/video/1','t','{}','done',?,'{}')", (tjob["filepath"],))
real_le, real_sleep = main.list_entries, main.time.sleep
main.list_entries, main.time.sleep = (lambda u, limit=None: ([], "x", "videos")), (lambda x: None)
main.run_audit(main.settings())
main.list_entries, main.time.sleep = real_le, real_sleep
assert json.loads(main.q("SELECT result FROM audits ORDER BY id DESC LIMIT 1")[0]["result"])["thumbs_fixed"] >= 1 and os.path.exists(f"{td}/t [thumbfix0001].jpg")
main.q("DELETE FROM jobs WHERE video_id='thumbfix0001'")
# 고른 해상도 근처 화질이 없으면 바로 위 화질로 (치지직 다시보기: 1080 · 720 · 144p 만 있는데 360p 를 고르면 144p 가 됐음)
cz_f = [{"width": 1920, "height": 1080}, {"width": 1280, "height": 720}, {"width": 256, "height": 144}, {"width": None, "height": None, "vcodec": "none"}]
assert [main.nearest_height(h, cz_f) for h in (360, 480, 720, 1080, 2160, 144, 240)] == [720, 720, 720, 1080, 2160, 144, 240]
yt_f = [{"width": w, "height": h} for w, h in ((256, 144), (640, 360), (854, 480), (1280, 720), (1920, 1080), (1080, 1920))]
assert [main.nearest_height(h, yt_f) for h in (360, 480, 1440)] == [360, 480, 1440] and main.nearest_height(360, None) == 360 and main.nearest_height(100, cz_f) == 144
# 여러 개 한 번에: 수천 개도 빠르게 (파일 없는 대기 · 문제 영상은 한 번에), 결과는 하나씩 할 때와 같음
main.q("DELETE FROM removed")
main.executemany = None
for i in range(3000):
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,sub_id) VALUES(?,?,?,?,?,?)", (f"bulkfast{i:04d}", "u", "b", "{}", "queued" if i < 2000 else "error", 77))
bid = [r["id"] for r in main.q("SELECT id FROM jobs WHERE video_id LIKE 'bulkfast%' ORDER BY id")]
t0 = main.time.time()
assert main.bulk(main.Bulk(ids=bid + bid[:10], action="cancel")) == {"done": 2000}  # 겹친 번호는 한 번만
assert main.q("SELECT status, COUNT(*) n FROM jobs WHERE video_id LIKE 'bulkfast%' GROUP BY status ORDER BY status") == [{"status": "cancelled", "n": 2000}, {"status": "error", "n": 1000}]
assert main.bulk(main.Bulk(ids=bid, action="delete")) == {"done": 3000} and not main.q("SELECT 1 FROM jobs WHERE video_id LIKE 'bulkfast%' LIMIT 1")
assert main.q("SELECT COUNT(*) n, MIN(sub_id) s FROM removed WHERE video_id LIKE 'bulkfast%'") == [{"n": 3000, "s": 77}]  # 지운 영상으로 기억
assert main.time.time() - t0 < 10, main.time.time() - t0
main.q("DELETE FROM removed")
# 없는 치지직 채널: 치지직은 오류 대신 번호가 빈 '(알 수 없음)' 을 줌 → 구독 · 받기 모두 거절
real_api, main.chzzk_api = main.chzzk_api, lambda p: {"channelId": None, "channelName": "(알 수 없음)"}
assert _raises(400, main.add_sub, main.Url(url="https://chzzk.naver.com/" + "0" * 32)) and _raises(400, main.download, main.Url(url="https://chzzk.naver.com/" + "0" * 32))
assert not main.q("SELECT 1 FROM subs WHERE name='(알 수 없음)'")
main.chzzk_api = real_api
# 이미 있던 영상을 구독에 잇기만 한 건 '새 영상'으로 세지 않음 (새로 넣은 것만)
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live) VALUES('chzzk-live-8901','u','녹화','{}','done',1)")
assert main.add_entries([{"id": "chzzk-live-8901", "url": "u", "title": "녹화"}, {"id": "chzzk-live-8902", "url": "u", "title": "새"}], "streams", 4242) == 1
assert [r["sub_id"] for r in main.q("SELECT sub_id FROM jobs WHERE video_id LIKE 'chzzk-live-890%' ORDER BY video_id")] == [4242, 4242]
main.q("DELETE FROM jobs WHERE video_id LIKE 'chzzk-live-890%'")
# 통계: 다 받은 것만 · 날짜별(서버 시간대) · 사이트별 · 채널별 용량 순
base = main.stats(7)
now_t = main.time.time()
for vid, url, st, fin, meta in (("stat1", "https://youtu.be/stat1", "done", now_t, {"size": 100, "channel": "가"}),
                                ("stat2", "https://chzzk.naver.com/video/1", "done", now_t, {"size": 300, "channel": "나"}),
                                ("stat3", "https://youtu.be/stat3", "done", now_t - 3 * 86400, {"size": 50, "channel": "가"}),
                                ("stat4", "https://youtu.be/stat4", "error", now_t, {"size": 999, "channel": "가"}),
                                ("stat5", "https://youtu.be/stat5", "done", now_t - 40 * 86400, {"channel": "다"})):
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,finished,meta) VALUES(?,?,?,?,?,?,?)", (vid, url, "s", "{}", st, fin, main.json.dumps(meta)))
s7 = main.stats(7)
assert len(s7["days"]) == 7 and s7["days"][-1]["d"] == main.datetime.now().strftime("%Y-%m-%d")
gain = lambda k, p, f: s7["days"][k][p][f] - base["days"][k][p][f]
assert (gain(-1, "youtube", "n"), gain(-1, "youtube", "b"), gain(-1, "chzzk", "n"), gain(-1, "chzzk", "b")) == (1, 100, 1, 300)
assert gain(-4, "youtube", "n") == 1 and sum(d["youtube"]["n"] for d in s7["days"]) - sum(d["youtube"]["n"] for d in base["days"]) == 2  # 40일 전 · 오류는 빠짐
assert s7["total"]["youtube"]["n"] - base["total"].get("youtube", {"n": 0})["n"] == 3  # 전체엔 40일 전도 (크기 없는 영상은 0 으로)
chs = {(c["name"], c["p"]): c for c in s7["channels"]}
assert chs[("나", "chzzk")]["b"] == 300 and chs[("가", "youtube")] == {"name": "가", "p": "youtube", "n": 2, "b": 150}
assert len(main.stats(9999)["days"]) == 365 and len(main.stats(-5)["days"]) == 1
main.q("DELETE FROM jobs WHERE video_id LIKE 'stat_'")
import gzip as _gz, os as _os, time as _t
X = lambda vid: [_os.path.basename(f) for f in sorted(main.glob.glob(main.extra(vid, "") + "*"))]
# ── 제목 바뀐 기록: 목록 제목끼리 견줌 (처음 본 건 기준만), 새로 넣은 영상은 넣을 때 기준을 저장
main.add_entries([{"id": "hist0000001", "url": "u", "title": "처음 제목"}], "videos", None)
assert main.q("SELECT list_title FROM jobs WHERE video_id='hist0000001'") == [{"list_title": "처음 제목"}]
main.q("INSERT INTO jobs(video_id,url,title,opts,status) VALUES('hist0000002','u','원래','{}','done')")  # 예전 버전에서 넣은 영상 (기준 없음)
main.note_titles([{"id": "hist0000001", "title": "처음 제목"}, {"id": "hist0000002", "title": "번역된 제목"}, {"id": "nothere0001", "title": "x"}, {"id": "hist0000001x"}])
assert not main.q("SELECT 1 FROM history") and main.q("SELECT list_title FROM jobs WHERE video_id='hist0000002'") == [{"list_title": "번역된 제목"}]
main.note_titles([{"id": "hist0000001", "title": "바꾼 제목 😀"}, {"id": "hist0000002", "title": "   "}])
assert main.q("SELECT video_id, kind, old, new FROM history") == [{"video_id": "hist0000001", "kind": "title", "old": "처음 제목", "new": "바꾼 제목 😀"}]
main.note_titles([{"id": "hist0000001", "title": "바꾼 제목 😀"}])  # 그대로면 더 안 남김
assert len(main.q("SELECT 1 FROM history")) == 1
real_q = main.q
main.q = lambda *a: (_ for _ in ()).throw(main.sqlite3.OperationalError("locked")) if "list_title FROM" in a[0] else real_q(*a)
main.note_titles([{"id": "hist0000001", "title": "z"}])  # 기록이 실패해도 구독 확인은 계속
main.q = real_q
# ── 채팅: 치지직 한 줄 읽기 (생방송 msg · 다시보기 content, 후원 금액)
assert main.cz_chat({"msg": "안녕", "profile": '{"nickname":"가"}', "extras": '{"payAmount":1000}'}) == ("가", "안녕", 1000)
assert main.cz_chat({"content": "다시", "profile": None, "extras": "null"}) == ("?", "다시", None)
# 저장한 채팅 → 영상 위치: 생방송은 실제 시각 - 녹화 시작, 다시보기는 위치 그대로, 녹화 전 채팅은 뺌, 유튜브 채팅 파일도
_os.makedirs(main.EXTRA, exist_ok=True)
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,started) VALUES('chzzk-live-9177','https://chzzk.naver.com/live/' || ?, 'c', '{}', 'done', 1, 1000)", ("a" * 32,))
cj = main.q("SELECT * FROM jobs WHERE video_id='chzzk-live-9177'")[0]
with open(main.extra("chzzk-live-9177", "chat.jsonl"), "w") as f:
    f.write('{"t": 1010.04, "a": "가", "m": "둘째"}\n{"t": 995, "a": "전", "m": "녹화 전"}\n{"t": 1003, "a": "나", "m": "첫째", "d": 1000}\n{"t": 10')  # 마지막 줄은 쓰다 끊김
yt_live = {"isLive": True, "replayChatItemAction": {"actions": [{"addChatItemAction": {"item": {"liveChatTextMessageRenderer": {
    "timestampUsec": "1020000000", "authorName": {"simpleText": "유"}, "message": {"runs": [{"text": "hi "}, {"emoji": {"shortcuts": [":wave:"]}}]}}}}}]}}
with open(main.extra("chzzk-live-9177", "live_chat.json.part"), "w") as f:
    f.write(json.dumps(yt_live) + "\n" + json.dumps({"replayChatItemAction": {"actions": [{"addChatItemAction": {"item": {"liveChatPaidMessageRenderer": {
        "authorName": {"simpleText": "후"}, "message": {"runs": [{"text": "돈"}]}, "purchaseAmountText": {"simpleText": "₩5,000"}}}}}]}, "videoOffsetTimeMsec": "25500"}) + "\n")
assert main.load_chat(cj) == [[3.0, "나", "첫째", 1000], [10.0, "가", "둘째", None], [20.0, "유", "hi :wave:", None], [25.5, "후", "돈", "₩5,000"]], main.load_chat(cj)
assert json.loads(main.job_chat(cj["id"]).body) == main.load_chat(cj)  # 압축을 못 푸는 쪽엔 그대로
class _Req:
    headers = {"accept-encoding": "gzip, deflate"}
assert json.loads(_gz.decompress(main.job_chat(cj["id"], _Req()).body)) == main.load_chat(cj)
d = main.job(cj["id"])
assert d["extra"]["chat"] and not d["extra"]["comments"] and d["extra"]["history"] == []
# 녹화 조각을 합치면 채팅도 한 파일로 (뒤 조각은 앞 조각 길이만큼 뒤로), 조각 채팅 파일은 정리
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,started) VALUES('chzzk-live-9177-p2','u','c','{}','done',1,2000)")
with open(main.extra("chzzk-live-9177-p2", "chat.jsonl"), "w") as f:
    f.write('{"t": 2001.5, "a": "다", "m": "뒤 조각"}\n{"t": 2500, "a": "늦", "m": "조각 끝 뒤"}\n')
p2 = main.q("SELECT * FROM jobs WHERE video_id='chzzk-live-9177-p2'")[0]
main.merge_chat([cj, p2], [30.0, 60.0])
assert X("chzzk-live-9177") == ["chzzk-live-9177.chat.jsonl"] and X("chzzk-live-9177-p2") == []
assert [x[:3] for x in main.load_chat(cj)] == [[3.0, "나", "첫째"], [10.0, "가", "둘째"], [20.0, "유", "hi :wave:"], [25.5, "후", "돈"], [31.5, "다", "뒤 조각"]]
main.q("UPDATE jobs SET started=99999 WHERE id=?", (cj["id"],))  # 합친 뒤엔 위치로 저장돼 녹화 시작 시각과 상관없음
assert len(main.load_chat(main.q("SELECT * FROM jobs WHERE id=?", (cj["id"],))[0])) == 5
main.merge_chat([p2], [10.0])  # 채팅 없는 조각뿐이면 아무 일 없음
# 치지직 생방송 채팅 받기: 서버 확인(cmd 0)에 답하고, 숨긴 글은 빼고, 녹화가 끝나면(stop) 멈춤
sent, stop = [], []
class FakeWS:
    msgs = [{"cmd": 10100}, {"cmd": 0}, {"cmd": 93101, "bdy": [{"msg": "ㅋㅋ", "msgTime": 1700000000000, "profile": '{"nickname":"가"}'},
            {"msg": "숨김", "msgStatusType": "HIDDEN", "msgTime": 1, "profile": "{}"}]},
            {"cmd": 93102, "bdy": [{"msg": "후원", "msgTime": 1700000001000, "profile": '{"nickname":"나"}', "extras": '{"payAmount":2000}'}]}]
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def send(self, m): sent.append(json.loads(m))
    def recv(self, timeout=None):
        if self.msgs:
            return json.dumps(self.msgs.pop(0))
        stop.append(True)
        raise TimeoutError
import websockets.sync.client as _wsc
real_conn, _wsc.connect = _wsc.connect, lambda *a, **k: FakeWS()
real_api, main.chzzk_api = main.chzzk_api, lambda p: {"chatChannelId": "N1"} if "live-detail" in p else {"accessToken": "tok"}
main.chzzk_chat_live({"video_id": "chzzk-live-9188", "url": "https://chzzk.naver.com/live/" + "b" * 32, "title": "t"}, {}, stop)
assert sent[0]["cmd"] == 100 and sent[0]["cid"] == "N1" and sent[0]["bdy"]["accTkn"] == "tok" and {"ver": "3", "cmd": 10000} in sent
with open(main.extra("chzzk-live-9188", "chat.jsonl")) as f:
    assert [json.loads(x) for x in f] == [{"t": 1700000000.0, "a": "가", "m": "ㅋㅋ"}, {"t": 1700000001.0, "a": "나", "m": "후원", "d": 2000}]
# 채팅 서버가 끊기면 다시 붙음 (녹화가 끝나면 그만)
tries, stop2 = [], []
def flaky_conn(*a, **k):
    tries.append(1)
    if len(tries) == 2:
        stop2.append(True)
    raise OSError("끊김")
_wsc.connect = flaky_conn
real_sleep, main.time.sleep = main.time.sleep, lambda s: None
main.chzzk_chat_live({"video_id": "chzzk-live-9189", "url": "https://chzzk.naver.com/live/" + "b" * 32, "title": "t"}, {}, stop2)
main.time.sleep = real_sleep
assert len(tries) == 2
_wsc.connect = real_conn
# 지난 방송(다시보기) 채팅: 다음 위치를 따라 끝까지, 채팅 없는 영상은 파일 안 남김
pages = {0: {"videoChats": [{"playerMessageTime": 1500, "content": "a", "profile": '{"nickname":"x"}'}], "nextPlayerMessageTime": 9000},
         9000: {"videoChats": [{"playerMessageTime": 9000, "content": "숨", "messageStatusType": "HIDDEN"}, {"playerMessageTime": 9100, "content": "b"}], "nextPlayerMessageTime": 9000}}
main.chzzk_api = lambda p: pages[int(p.split("=")[-1])]
main.time.sleep = lambda s: None
main.chat_replay({"video_id": "9955501", "title": "r"}, {}, True)
assert [x[:3] for x in main.load_chat({"video_id": "9955501", "started": None})] == [[1.5, "x", "a"], [9.1, "?", "b"]]
main.chzzk_api = lambda p: {"videoChats": [], "nextPlayerMessageTime": None}
main.chat_replay({"video_id": "9955502", "title": "r"}, {}, True)
main.time.sleep = real_sleep
assert X("9955502") == []
main.chzzk_api = real_api
# 유튜브 생방송 채팅: yt-dlp 의 채팅 받기를 따로 (녹화가 끝나면 stop 으로 멈춤)
class ChatDL(FakeDL):
    def __init__(self, o): self.o = o
    def download(self, urls):
        assert self.o["skip_download"] and self.o["subtitleslangs"] == ["live_chat"] and self.o["outtmpl"]["default"].endswith("ytlive00001.%(ext)s")
        self.o["progress_hooks"][0]({"status": "downloading"})
        ytstop.append(True)
        self.o["progress_hooks"][0]({"status": "downloading"})
ytstop = []
real_dl, main.yt_dlp.YoutubeDL = main.yt_dlp.YoutubeDL, ChatDL
open(main.extra("ytlive00001", "live_chat.json.part-Frag3.part"), "w").write("x")
main.yt_chat_live({"video_id": "ytlive00001", "url": "https://www.youtube.com/watch?v=ytlive00001", "title": "t"}, main.settings(), ytstop)  # 멈춤 예외는 삼킴
main.yt_dlp.YoutubeDL = real_dl
assert X("ytlive00001") == []  # 멈춘 뒤 조각 임시 파일 정리
# ── 댓글: 위쪽 댓글만 저장, 받는 동안 yt-dlp 에 댓글을 달라고 함 (설정에서 켰을 때 · 유튜브만)
assert main.save_comments("cmt00000001", {"comments": [{"author": "가", "text": "좋아요", "like_count": 3, "parent": "root", "is_pinned": True},
                                                          {"author": "나", "text": "답글", "parent": "abc"}, {"author": "다", "text": "둘째"}]}) == 2
assert main.save_comments("cmt00000002", {}) == 0 and X("cmt00000002") == []
seen_o = []
class CommentDL(HookDL):
    def __init__(self, o): super().__init__(o); seen_o.append(o)
    def process_ie_result(self, raw, download=True):
        return {"title": "댓글", "requested_downloads": [{"filepath": f"{hd}/h [hooktest001].mkv"}], "comments": [{"author": "가", "text": "첫 댓글", "parent": "root"}]}
main.q("UPDATE jobs SET status='downloading' WHERE id=?", (hj["id"],))
main.yt_dlp.YoutubeDL = CommentDL
main.run_job(hj, main.job_settings(hj) | {"comments": "20"})
main.yt_dlp.YoutubeDL = real_dl
assert seen_o[0]["getcomments"] and seen_o[0]["extractor_args"]["youtube"]["max_comments"] == ["20", "20", "0", "0"]
cmj = main.job(hj["id"])
assert cmj["status"] == "done" and cmj["meta"]["comments"] == 1 and cmj["extra"]["comments"]
assert json.loads(main.job_comments(hj["id"]).path and open(main.job_comments(hj["id"]).path).read()) == [{"a": "가", "x": "첫 댓글", "l": None, "t": None, "p": False, "o": False}]
seen_o.clear()
main.q("UPDATE jobs SET status='downloading' WHERE id=?", (hj["id"],))
main.yt_dlp.YoutubeDL = CommentDL
main.run_job(hj, main.job_settings(hj))  # 기본(0)은 묻지 않음
main.yt_dlp.YoutubeDL = real_dl
assert "getcomments" not in seen_o[0]
assert _raises(404, main.job_comments, cj["id"]) and _raises(404, main.job_chat, 99999999)
# ── 썸네일 바뀜: 처음엔 지문만, 바뀌면 예전 것을 extra 에 남기고 새것으로 (큰 썸네일이 없으면 보통 크기로)
tb = tempfile.mkdtemp()
vp = f"{tb}/v [thumbchg001].mp4"
open(vp, "w").write("v"); open(f"{tb}/v [thumbchg001].webp", "wb").write(b"old-webp")
pics = {"maxresdefault": [b"A", b"A", b"B"]}
class Resp:
    def __init__(self, b): self.b = b
    def read(self): return self.b
def fake_open(url, timeout=None):
    name = url.rsplit("/", 1)[1][:-4]
    if name not in pics:
        raise main.urllib.error.HTTPError(url, 404, "nf", {}, None)
    return Resp(pics[name].pop(0))
real_open, main.urllib.request.urlopen = main.urllib.request.urlopen, fake_open
tj, tm = {"video_id": "thumbchg001", "filepath": vp}, {}
assert not main.check_thumb(tj, tm) and tm == {"thumb_md5": main.hashlib.md5(b"A").hexdigest(), "thumb_src": "maxresdefault", "thumb_hq": 1}
assert not main.check_thumb(tj, tm)
assert main.check_thumb(tj, tm)
assert open(f"{tb}/v [thumbchg001].jpg", "rb").read() == b"B" and not _os.path.exists(f"{tb}/v [thumbchg001].webp")
old = main.q("SELECT id, old FROM history WHERE video_id='thumbchg001' AND kind='thumb'")
assert len(old) == 1 and old[0]["old"].startswith("thumbchg001.thumb-") and old[0]["old"].endswith(".webp")
assert open(_os.path.join(main.EXTRA, old[0]["old"]), "rb").read() == b"old-webp"
# 작은 그림만 있던 영상에 큰 그림이 생김 → 바꾸되 '썸네일 바뀜'으로 적지 않음. 큰 그림이 잠깐 안 보여도 작은 것으로 덮지 않음
def _jpg(size, name):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s={size}", "-frames:v", "1", f"{tb}/{name}.jpg"], check=True)
    return open(f"{tb}/{name}.jpg", "rb").read()
big, small, vp3 = _jpg("1280x720", "big"), _jpg("640x480", "w [thumbchg003]"), f"{tb}/w [thumbchg003].mp4"
now3, tj3, tm3 = (lambda: open(f"{tb}/w [thumbchg003].jpg", "rb").read()), {"video_id": "thumbchg003", "filepath": vp3}, {}
pics = {"sddefault": [small]}
assert not main.check_thumb(tj3, tm3) and tm3["thumb_src"] == "sddefault" and now3() == small
pics = {"maxresdefault": [big, big]}
assert not main.check_thumb(tj3, tm3) and tm3["thumb_src"] == "maxresdefault" and now3() == big
pics = {"sddefault": [small]}
assert not main.check_thumb(tj3, tm3) and now3() == big and not main.q("SELECT 1 FROM history WHERE video_id='thumbchg003'")
# 다시 압축된 그림 → 같은 그림의 원본으로 조용히 바꿈 · 다른 그림이면 예전 것을 남기고 '바뀜'
subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", f"{tb}/big.jpg", "-q:v", "9", f"{tb}/w [thumbchg003].jpg"], check=True)
pics, tm3 = {"maxresdefault": [big]}, {}
assert now3() != big and not main.check_thumb(tj3, tm3) and now3() == big and tm3["thumb_hq"] == 1
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "mandelbrot=s=1280x720", "-frames:v", "1", f"{tb}/other.jpg"], check=True)
other = open(f"{tb}/other.jpg", "rb").read()
pics, tm3 = {"maxresdefault": [other]}, {}
assert main.check_thumb(tj3, tm3) and now3() == other and len(main.q("SELECT 1 FROM history WHERE video_id='thumbchg003'")) == 1 and not _os.path.exists(f"{tb}/w [thumbchg003].jpg.tmp")
assert main.chzzk_thumb_size({"livePlaybackJson": '{"thumbnail": {"types": ["270", "480", "1080"]}}'}) == "1080" and main.chzzk_thumb_size({}) == main.chzzk_thumb_size({"livePlaybackJson": "x"}) == "480"
pics = {"hqdefault": [b"H"]}
tm2 = {}
assert not main.check_thumb({"video_id": "thumbchg002", "filepath": vp}, tm2) and tm2["thumb_src"] == "hqdefault"
main.urllib.request.urlopen = real_open
main.q("INSERT INTO jobs(video_id,url,title,opts,status,filepath) VALUES('thumbchg001','u','t','{}','done',?)", (vp,))
tcj = main.q("SELECT id FROM jobs WHERE video_id='thumbchg001'")[0]["id"]
assert main.job_old_thumb(tcj, old[0]["id"]).path.endswith(old[0]["old"])
assert _raises(404, main.job_old_thumb, cj["id"], old[0]["id"])  # 다른 영상의 기록 번호로는 못 봄
assert main.job(tcj)["extra"]["history"][0]["kind"] == "thumb"
# 목록에서 지우면 덤 파일 · 기록도 지움 (같은 앞글자의 다른 영상 것은 그대로)
open(main.extra("thumbchg0011", "comments.json"), "w").write("[]")
main.delete_job(tcj)
assert X("thumbchg001") == [] and not main.q("SELECT 1 FROM history WHERE video_id='thumbchg001'") and X("thumbchg0011") == ["thumbchg0011.comments.json"]
# ── 화질 올려 받기: 7일 안 · 고른 화질보다 낮음 · 하루 한 번 · 세 번까지 · 한 점검에 10개까지
now_t = _t.time()
up = tempfile.mkdtemp()
def up_job(vid, res, fin=0, meta=None, opts="{}"):
    open(f"{up}/{vid}.mp4", "w").write("x")
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,filepath,finished,meta) VALUES(?,?,?,?,?,?,?,?)",
           (vid, "https://www.youtube.com/watch?v=" + vid, vid, opts, "done", f"{up}/{vid}.mp4", now_t - fin, json.dumps({"resolution": res, "thumb_md5": "x", **(meta or {})})))
up_job("upgrade0001", "640x360")                          # 360p → 1080p 생김 → 다시 받기
up_job("upgrade0002", "1920x1080")                        # 고른 화질(1080) 그대로 → 확인 안 함
up_job("upgrade0003", "640x360", fin=8 * 86400)           # 7일 지남
up_job("upgrade0004", "640x360", meta={"up_n": 3})        # 세 번 확인함
up_job("upgrade0005", "640x360", meta={"up_n": 1, "up_at": now_t - 3600})  # 오늘 확인함
up_job("upgrade0006", "1280x720", opts='{"max_height": "720"}')  # 이 영상은 720 으로 고름
up_job("upgrade0007", "854x480")                          # 아직 더 높은 화질 없음
asked = []
real_best, main.best_height = main.best_height, lambda j, want: asked.append((j["video_id"], want)) or (1080 if j["video_id"] == "upgrade0001" else 480)
real_ct, main.check_thumb = main.check_thumb, lambda j, m: False
main.time.sleep = lambda s: None
updone = [j for j in main.q("SELECT id, title, filepath, meta, live, url, thumb, video_id, finished, sub_id, opts FROM jobs WHERE video_id LIKE 'upgrade%'")]
r = main.recheck_recent(main.settings(), updone, now_t)
assert sorted(asked) == [("upgrade0001", 1080), ("upgrade0007", 1080)] and r == {"thumbs_changed": 0, "upgraded": 1}, (asked, r)
assert main.q("SELECT status FROM jobs WHERE video_id='upgrade0001'") == [{"status": "queued"}]
m7 = json.loads(main.q("SELECT meta FROM jobs WHERE video_id='upgrade0007'")[0]["meta"])
assert m7["up_n"] == 1 and abs(m7["up_at"] - now_t) < 1
asked.clear()
main.recheck_recent(main.settings() | {"upgrade": "0"}, updone, now_t)
assert asked == []  # 설정을 끄면 묻지 않음
main.best_height = lambda j, want: (_ for _ in ()).throw(main.yt_dlp.utils.DownloadError("Sign in to confirm you're not a bot"))
main.STATE["paused_until"] = 0
updone7 = [j for j in main.q("SELECT id, title, filepath, meta, live, url, thumb, video_id, finished, sub_id, opts FROM jobs WHERE video_id LIKE 'upgrade%'")]
main.recheck_recent(main.settings(), updone7, now_t + 86400)
assert main.paused()  # 유튜브가 막으면 쉬기
main.STATE["paused_until"] = 0
main.best_height, main.check_thumb, main.time.sleep = real_best, real_ct, real_sleep
main.q("DELETE FROM jobs WHERE video_id LIKE 'upgrade%'")
# ── 같은 영상 찾기
def dj(vid, title, d, url="https://youtu.be/x", live=0, ch="채널"):
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,finished,meta) VALUES(?,?,?,?,?,?,?,?)",
           (vid, url, title, "{}", "done", live, now_t, json.dumps({"duration": d, "channel": ch})))
dj("dupe0000001", "【공식】 노래 영상 (2024)", 300)
dj("dupe0000002", "노래 영상 😀", 302)                 # 제목 기호 · 이모지 · 길이 2초 차이 → 같음
dj("dupe0000003", "노래 영상", 330)                    # 길이가 많이 다름 → 아님
dj("dupe0000004", "전혀 다른 영상", 301)               # 제목이 다름 → 아님
dj("chzzk-live-9105", "방송 제목", 3000, "https://chzzk.naver.com/live/x", 1, "치")
dj("chzzk-live-9105-p2", "방송 제목", 3001, "https://chzzk.naver.com/live/x", 1, "치")  # 같은 녹화 조각 → 아님
dj("9777001", "방송 제목", 9000, "https://chzzk.naver.com/video/9777001", 0, "치")       # 녹화와 다시보기
dj("dupe0000005", "길이 모름", None)
dj("dupe0000006", "파이썬 강의 1화", 600); dj("dupe0000007", "파이썬 강의 2화", 601)  # 숫자만 다른 연재물 → 아님
g = {tuple(sorted(i["title"] for i in x["items"])): x["why"] for x in main.dupes()["groups"]}
assert g.get(tuple(sorted(("노래 영상 😀", "【공식】 노래 영상 (2024)")))) == "제목 · 길이가 거의 같음", g
assert g.get(("방송 제목", "방송 제목", "방송 제목")) == "같은 방송의 녹화와 다시보기", g
assert not any("노래 영상" in t and len(k) > 2 for k in g for t in k) and not any("전혀 다른 영상" in k for k in g)
assert not any("파이썬 강의 1화" in k for k in g)
main.q("DELETE FROM jobs WHERE video_id LIKE 'dupe%' OR video_id LIKE 'chzzk-live-9105%' OR video_id='9777001'")
assert main.norm_title("[LIVE] 노래!! 2024-01-05 (풀버전)") == "노래"
# 2.0.2: 끝난 치지직 방송의 오류 카드를 '다시 받기' → 지금 하는 다른 방송을 옛 제목으로 녹화했음 (녹화 파일 경로가 비어 있으면 막는 조건을 빠져나감)
cz_ = "c" * 32
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,live_open) VALUES('chzzk-live-9301',?,'어제 방송','{}','error',1,'2026-12-14 19:27:40')",
       (f"https://chzzk.naver.com/live/{cz_}",))
oj = main.q("SELECT id FROM jobs WHERE video_id='chzzk-live-9301'")[0]["id"]
real_cl = main.chzzk_live
for now_live in ([{"id": "chzzk-live-9302", "open_date": "2026-12-15 19:28:20"}], []):  # 다른 방송 중 · 방송 안 함
    main.chzzk_live = lambda cid: now_live
    try:
        main.redownload(oj); raise AssertionError
    except main.HTTPException as e:
        assert e.status_code == 400
    assert main.q("SELECT status FROM jobs WHERE id=?", (oj,))[0]["status"] == "error"
    assert main.bulk(main.Bulk(ids=[oj], action="retry")) == {"done": 0}
def api_down(cid): raise OSError("치지직 API 안 됨")
main.chzzk_live = api_down
try:
    main.redownload(oj); raise AssertionError
except main.HTTPException as e:
    assert e.status_code == 400
# 같은 방송이 아직 켜져 있으면 다시 녹화 (방송 번호가 같거나, 제목을 바꿔 번호가 바뀌었어도 시작 시각이 같음)
for same in ([{"id": "chzzk-live-9301", "open_date": "2026-12-14 19:27:40"}], [{"id": "chzzk-live-9399", "open_date": "2026-12-14 19:27:40"}]):
    main.chzzk_live = lambda cid: same
    main.q("UPDATE jobs SET status='error' WHERE id=?", (oj,))
    main.redownload(oj)
    assert main.q("SELECT status FROM jobs WHERE id=?", (oj,))[0]["status"] == "queued"
main.chzzk_live = real_cl
main.q("DELETE FROM jobs WHERE id=?", (oj,))
# 2.0.2: 생방송 녹화 뒤 yt-dlp 의 'mp4 로 고치기'(FixupM3u8)는 안 돌림 — 바로 뒤 remux 가 같은 일을 함.
# 예전엔 그 단계가 실패하면 다 녹화한 방송이 '오류'가 되고 파일은 목록과 끊긴 채 남았음 (큰 녹화는 저장도 두 번 걸렸음)
fx_ = tempfile.mkdtemp()
fxrec = f"{fx_}/v [fixuplive01].mp4"
main.subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10", "-f", "lavfi", "-i", "sine", "-t", "2",
                     "-c:v", "libx264", "-c:a", "aac", "-f", "mpegts", fxrec], check=True)
seen_ = {}
class FixDL:
    def __init__(self, o): self.params = {"outtmpl": {"default": ""}}
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def extract_info(self, *a, **k): return {"title": "고치기 시험", "upload_date": "20261218", "is_live": seen_["live"]}
    def prepare_filename(self, raw): return fxrec
    def add_post_processor(self, *a, **k): pass
    def process_ie_result(self, raw, download=True):
        seen_["fixup"] = self.params.get("fixup")
        return {"title": "고치기 시험", "requested_downloads": [{"filepath": fxrec}], "duration": 2}
real_dl, main.yt_dlp.YoutubeDL = main.yt_dlp.YoutubeDL, FixDL
for live_, want in ((True, "never"), (False, None)):  # 일반 영상은 yt-dlp 기본 그대로
    seen_.clear(); seen_["live"] = live_
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,live) VALUES('fixuplive01','https://www.youtube.com/watch?v=fixuplive01','t','{}','downloading',?)", (int(live_),))
    fj = main.q("SELECT * FROM jobs WHERE video_id='fixuplive01'")[0]
    main.run_job(fj, main.job_settings(fj), main.threading.Event())
    assert seen_["fixup"] == want, seen_
    assert main.q("SELECT status FROM jobs WHERE id=?", (fj["id"],))[0]["status"] == "done"
    main.q("DELETE FROM jobs WHERE id=?", (fj["id"],))
main.yt_dlp.YoutubeDL = real_dl
main.REC_END.clear()
# 설정: 고를 수 있는 값만
assert main.bad_setting("chat", "all") is None and main.bad_setting("chat", "x") and main.bad_setting("comments", "7") and main.bad_setting("upgrade", "1") is None
for v in ("chzzk-live-9177", "chzzk-live-9188", "chzzk-live-9189", "9955501", "cmt00000001", "thumbchg0011", "ytlive00001", "hooktest001"):
    main.drop_extra(v)
main.q("DELETE FROM jobs WHERE video_id IN ('hist0000001','hist0000002','chzzk-live-9177','chzzk-live-9177-p2')")
print("기존 검사 통과 (2.0.2 까지)")
