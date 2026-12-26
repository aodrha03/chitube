"""진짜 yt-dlp · ffmpeg 로 녹화와 받기를 처음부터 끝까지 밟아 보는 시험 (2분쯤). 인터넷은 쓰지 않음 — 컨테이너 안에 가짜 방송 · 파일 서버를 띄움.
test_main.py · test_210.py 는 받기 도구를 가짜로 바꿔 빠르게 보고, 이 시험은 진짜 도구가 만드는 파일로 봄. 일회용 컨테이너에서: python test_live.py
  ① 저절로 끝나는 생방송: 받아 간 조각만큼, 마지막 조각까지 mp4 로 저장되는지
  ② 중간에 조각이 사라지는 생방송: 빠진 만큼이 빈 곳으로 적히고 나머지는 끝까지 담기는지
  ③ 일반 영상 받기  ④ 녹화가 밀리는 동안은 천천히 받기
  ⑤ 다시 받기: 새 파일이 기존 것보다 짧으면 기존 파일을 남김  ⑥ 파일이 없어진 영상을 점검이 다시 받음
  ⑦ 저장하다 멈춘 녹화를 나중에 다시 정리  ⑧ 진단 파일에서 쿠키 값 가리기  ⑨ 한국 새벽에 올라온 영상의 날짜  ⑩ 예비 녹화를 본 녹화와 동시에"""
import calendar, json, os, re, shutil, signal, subprocess, sys, tempfile, threading, time
import yt_dlp
import main

main.DB = os.path.join(tempfile.mkdtemp(), "t.db")
main.LOG_DIR, main.EXTRA, main.OUT = tempfile.mkdtemp(), tempfile.mkdtemp(), tempfile.mkdtemp()
main.init_db()
for k, v in (("min_free_gb", "0"), ("chat", "off"), ("sleep_requests", "0")):
    main.q("INSERT OR REPLACE INTO settings(key, value) VALUES(?, ?)", (k, v))
logs, real_log = [], main.log
main.log = lambda m: (logs.append(m), real_log(m))[1]
ff = lambda *a: subprocess.Popen(["ffmpeg", "-y", "-v", "error", *a])
SRC = ["-f", "lavfi", "-i", "testsrc=size=640x360:rate=30", "-f", "lavfi", "-i", "sine=frequency=440"]
ENC = ["-c:v", "libx264", "-preset", "ultrafast", "-g", "60", "-keyint_min", "60", "-sc_threshold", "0", "-c:a", "aac"]
SEG = 2  # 가짜 방송의 조각 길이(초). 조각 목록에는 최근 5조각만 남음


def serve(folder, port, log=subprocess.DEVNULL):
    return subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1", "--directory", folder], stdout=subprocess.DEVNULL, stderr=log)


def run(vid, url, live):
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,kind) VALUES(?,?,?,'{}','downloading',?,?)", (vid, url, vid, live, "streams" if live else "videos"))
    job = main.q("SELECT * FROM jobs WHERE video_id=?", (vid,))[0]
    del logs[:]
    t0 = time.time()
    main.run_job(job, main.job_settings(job), threading.Event())
    row = main.q("SELECT * FROM jobs WHERE id=?", (job["id"],))[0]
    return row, json.loads(row["meta"] or "{}"), time.time() - t0


class LiveDL(yt_dlp.YoutubeDL):  # 주소만 가짜 방송이고 나머지는 진짜 yt-dlp 그대로
    def extract_info(self, *a, **k):
        raw = super().extract_info(*a, **k)
        raw.update(is_live=True, live_status="is_live", channel="가짜 채널")
        return raw


def broadcast(vid, secs, port, pause=None, ok=True):
    """secs 초짜리 가짜 생방송을 녹화 → (작업, 영상 정보, 녹화가 받아 간 조각 번호들). pause = (몇 초 뒤, 몇 초 동안) 방송 서버를 멈춤.
    ok = 끝까지 mp4 로 정리됐는지까지 확인 (일부러 저장을 멈춰 보는 시험은 False)"""
    hls, acc = tempfile.mkdtemp(), tempfile.mktemp()
    gen = ff("-re", *SRC, "-t", str(secs), *ENC, "-f", "hls", "-hls_time", str(SEG), "-hls_list_size", "5", "-hls_flags", "delete_segments", f"{hls}/live.m3u8")
    web = serve(hls, port, open(acc, "w"))
    while not os.path.exists(f"{hls}/live.m3u8"):
        time.sleep(0.2)
    if pause:
        def hold():
            time.sleep(pause[0])
            os.kill(web.pid, signal.SIGSTOP)
            time.sleep(pause[1])
            os.kill(web.pid, signal.SIGCONT)
        threading.Thread(target=hold, daemon=True).start()
    real, main.yt_dlp.YoutubeDL = main.yt_dlp.YoutubeDL, LiveDL
    try:
        row, meta, _ = run(vid, f"http://127.0.0.1:{port}/live.m3u8", 1)
    finally:
        main.yt_dlp.YoutubeDL = real
    gen.wait()
    web.kill()
    got = sorted({int(m.group(1)) for line in open(acc) if (m := re.search(r'"GET /live(\d+)\.ts[^"]*" 200', line))})
    print(f"\n== {vid}: 받아 간 조각 {got[0]}~{got[-1]} 가운데 {len(got)}개 ({len(got) * SEG}초) · 상태 {row['status']} · 파일 길이 {meta.get('duration')} · 성적표 {meta.get('rec')}\n", flush=True)
    if ok:
        assert row["status"] == "done" and not row["error"] and row["filepath"].endswith(".mp4") and not main.is_ts(row["filepath"]), row
        assert got[-1] == secs // SEG - 1 and "unsaved" not in meta and "check_warn" not in meta, (got, meta)  # 마지막 조각까지 받아 가고, mp4 로 정리됨
    return row, meta, got


# ① 저절로 끝나는 생방송
row, meta, got = broadcast("natural0001", 44, 8101)
r = meta["rec"]
assert got == list(range(got[0], got[-1] + 1)) and abs(meta["duration"] - len(got) * SEG) < 1, (got, meta["duration"])
assert abs(r["len"] - len(got) * SEG) < 1 and r["holes"] == [] and abs(r["wall"] - r["len"]) < 0.5, r  # 성적표도 끝부분까지
assert not any("멈춤" in x or "끊김" in x for x in logs) and any("완료" in x for x in logs), logs
assert not [f for dp, _, fs in os.walk(main.OUT) for f in fs if f.endswith((".part", ".saving.mp4", ".ytdl"))]  # 임시 파일이 안 남음
# ② 중간에 조각이 사라지는 생방송: 서버가 16초 멈춘 사이 조각 목록이 지나가 버림
row, meta, got = broadcast("natural0002", 60, 8102, pause=(14, 16))
r = meta["rec"]
missing, lost = got[-1] - got[0] + 1 - len(got), sum(h[1] for h in r["holes"])
assert missing >= 1 and abs(r["len"] - len(got) * SEG) < 1 and abs(lost - missing * SEG) < 1 and abs(r["wall"] - (r["len"] + lost)) < 0.5, (r, len(got), missing)
assert abs(meta["duration"] - r["len"]) < 1 or abs(meta["duration"] - (r["len"] + lost)) < 1, (meta["duration"], r)  # 10초 넘게 빈 곳은 저장할 때 당겨 붙음
# ③ 일반 영상 받기
web = tempfile.mkdtemp()
for name, secs in (("a.mp4", 40), ("b.mp4", 12)):
    ff(*SRC, "-t", str(secs), *ENC, "-b:v", "2500k", "-maxrate", "2500k", "-bufsize", "2500k", f"{web}/{name}").wait()
srv = serve(web, 8111)
time.sleep(1)
row, meta, took = run("plain000001", "http://127.0.0.1:8111/a.mp4", 0)
size = os.path.getsize(f"{web}/a.mp4")
assert row["status"] == "done" and not row["error"] and row["progress"] == 100 and abs(main.probe_duration(row["filepath"]) - 40) < 1, row
assert abs(meta["size"] - size) < size * 0.02 and "check_warn" not in meta and any(f.endswith(".nfo") for f in os.listdir(os.path.dirname(row["filepath"]))), meta
assert not [f for dp, _, fs in os.walk(main.OUT) for f in fs if f.endswith((".part", ".ytdl", ".temp.mp4"))]
# ④ 녹화가 실시간보다 30초 뒤처져 있는 동안: 일반 받기는 천천히 (끝까지 받기는 함)
main.BEHIND[999] = (30, 0)
row, meta, slow = run("plain000002", "http://127.0.0.1:8111/b.mp4", 0)
main.BEHIND.clear()
size = os.path.getsize(f"{web}/b.mp4")
print(f"\n== 늦춰 받기: {size / 1e6:.1f}MB 를 {slow:.1f}초에 = {size / slow / 1024:.0f}KB/s (그냥 받으면 {took:.1f}초쯤)\n", flush=True)
assert row["status"] == "done" and abs(main.probe_duration(row["filepath"]) - 12) < 1 and size / slow < main.YIELD_RATE * 1.6, (row, slow)


def again(vid):
    """대기 중인 그 작업을 일꾼처럼 집어서 돌림 → (작업, 영상 정보)"""
    job = main.claim(0, 1, 1)
    assert job and job["video_id"] == vid, job
    del logs[:]
    main.run_job(job, main.job_settings(job), threading.Event())
    row = main.q("SELECT * FROM jobs WHERE id=?", (job["id"],))[0]
    return row, json.loads(row["meta"] or "{}")


leftovers = lambda: [f for dp, _, fs in os.walk(main.OUT) for f in fs if f.endswith((".part", ".ytdl", ".keep", ".temp.mp4"))]
# ⑤ 다시 받기: 같은 주소의 영상이 그사이 짧아졌으면(올린 사람이 잘라 냄 · 덜 받힘) 새 파일을 쓰지 않고 기존 파일을 남김
p1 = main.q("SELECT * FROM jobs WHERE video_id='plain000001'")[0]
old_path, old_size = p1["filepath"], os.path.getsize(p1["filepath"])
os.replace(f"{web}/a.mp4", f"{web}/a40.mp4")
shutil.copy(f"{web}/b.mp4", f"{web}/a.mp4")  # 40초짜리였던 주소가 이제 12초짜리
main.redownload(p1["id"])
assert not os.path.exists(old_path) and os.path.exists(old_path + ".keep")
row, meta = again("plain000001")
print(f"\n== 짧아진 영상 다시 받기: {row['status']} · {row['error']}\n", flush=True)
assert row["status"] == "done" and row["filepath"] == old_path and os.path.getsize(old_path) == old_size and abs(main.probe_duration(old_path) - 40) < 1, row
assert "기존 파일보다 짧음" in (row["error"] or "") and not leftovers(), (row["error"], leftovers())
shutil.copy(f"{web}/a40.mp4", f"{web}/a.mp4")  # 원본이 그대로면 새로 받은 파일로 바뀜
main.redownload(p1["id"])
row, meta = again("plain000001")
assert row["status"] == "done" and not row["error"] and abs(main.probe_duration(row["filepath"]) - 40) < 1 and "check_warn" not in meta and not leftovers(), (row, leftovers())
# 새 파일을 확인하지 못했을 때(느린 NAS 의 검사 시간 초과)도 기존 파일을 남김
real_cf = main.check_file
main.check_file = lambda path, want=None: (None, None)
main.redownload(p1["id"])
row, meta = again("plain000001")
main.check_file = real_cf
assert row["status"] == "done" and "확인하지 못함" in (row["error"] or "") and abs(main.probe_duration(row["filepath"]) - 40) < 1 and not leftovers(), (row, leftovers())
# ⑥ 목록에는 있는데 파일이 없어진 영상: 점검이 대기에 다시 넣고, 일꾼이 받아 같은 자리에 되살림
p2 = main.q("SELECT * FROM jobs WHERE video_id='plain000002'")[0]
os.remove(p2["filepath"])
keep = (main.list_entries, main.time.sleep, main.recheck_recent, main.fix_thumb)
main.list_entries, main.time.sleep, main.recheck_recent, main.fix_thumb = (lambda u, limit=None: ([], "x", "videos")), (lambda x: None), (lambda s, done: {}), (lambda j: False)
main.run_audit(main.settings())
main.list_entries, main.time.sleep, main.recheck_recent, main.fix_thumb = keep
res = json.loads(main.q("SELECT result FROM audits ORDER BY id DESC LIMIT 1")[0]["result"])
assert res["refetched"] == 1 and "lost_hold" not in res and main.job_col(p2["id"], "status") == "queued", res
row, meta = again("plain000002")
assert row["status"] == "done" and not row["error"] and row["filepath"] == p2["filepath"] and abs(main.probe_duration(row["filepath"]) - 12) < 1 and not leftovers(), row
# ⑦ 녹화를 mp4 로 저장하는 중에 '중지 · 취소'를 누름 → 녹화 파일 그대로 완료 + '정리하지 못함' 표시 → 나중에 뒤에서 다시 정리
real_remux = main.remux


def stop_in_save(src, dur, jid, *a, **k):
    main.CANCEL.add(jid)
    raise RuntimeError("저장을 멈춤")


main.remux = stop_in_save
row, meta, got = broadcast("natural0003", 16, 8103, ok=False)
main.remux = real_remux
assert row["status"] == "done" and main.is_ts(row["filepath"]) and "나중에 다시 정리" in meta.get("unsaved", ""), (row, meta)
os.utime(row["filepath"], (time.time() - 3600,) * 2)
main.retry_unsaved()
for _ in range(300):
    if not main.STATE.get("tidying"):
        break
    time.sleep(0.1)
row = main.q("SELECT * FROM jobs WHERE id=?", (row["id"],))[0]
assert not main.is_ts(row["filepath"]) and "unsaved" not in json.loads(row["meta"]) and abs(main.probe_duration(row["filepath"]) - len(got) * SEG) < 2, row
# ⑧ 진단 파일(남에게 보여 주는 것): ffmpeg 에 넘긴 로그인 쿠키 · 헤더 값이 보이지 않음
# (이름만 ffmpeg 인 프로그램을 잠깐 띄움 — yt-dlp 가 ffmpeg 에 쿠키를 넘길 때와 같은 꼴의 명령줄)
fp = subprocess.Popen(["ffmpeg", "-c", "import time; time.sleep(20)", "-cookies", "NID_AUT=topsecret; path=/; domain=.example.com;\r\n", "-headers", "X-Key: alsosecret\r\n",
                       "-i", "https://example.com/live.m3u8?token=querysecret"], executable=sys.executable)
time.sleep(1)
procs = main.diag_procs()
fp.kill()
assert "ffmpeg" in procs and not any(x in procs for x in ("topsecret", "alsosecret", "querysecret")) and "-cookies ***" in procs and "-headers ***" in procs, procs

# ⑨ 한국 새벽에 올라온 영상: 올라온 날(세계 표준시)은 전날이지만, 달력 · 날짜 순은 서버 시간대의 날 (파일 이름은 예전 그대로 올라온 날)
os.environ["TZ"] = "Asia/Seoul"
time.tzset()
shutil.copy(f"{web}/b.mp4", f"{web}/dawn.mp4")
up = calendar.timegm((2031, 1, 2, 18, 30, 0))  # 세계 표준시 1월 2일 18:30 = 한국 1월 3일 03:30 (가짜 서버가 파일 시각을 올린 시각으로 알려 줌)
os.utime(f"{web}/dawn.mp4", (up, up))
row, meta, _ = run("plain000009", "http://127.0.0.1:8111/dawn.mp4", 0)
print(f"\n== 새벽에 올라온 영상: 올라온 날 {meta.get('upload_date')} · 서버 시간대의 날 {meta.get('day')}\n", flush=True)
assert row["status"] == "done" and meta["upload_date"] == "20310102" and meta.get("day") == "20310103", meta
assert main.q(f"SELECT {main.DAY} AS d FROM jobs WHERE id=?", (row["id"],))[0]["d"] == "20310103" and main.job(row["id"])["date"] == "20310103"
assert " - 2031-01-02 - " in os.path.basename(row["filepath"]) and "2031-01-03" not in row["filepath"], row["filepath"]
shutil.copy(f"{web}/b.mp4", f"{web}/noon.mp4")  # 올린 날이 두 시간대에서 같은 영상(세계 표준시 03:00 = 한국 12:00)에는 day 를 따로 적지 않음
os.utime(f"{web}/noon.mp4", (up - 15.5 * 3600, up - 15.5 * 3600))
row, meta, _ = run("plain000010", "http://127.0.0.1:8111/noon.mp4", 0)
assert row["status"] == "done" and meta["upload_date"] == "20310102" and "day" not in meta and main.job(row["id"])["date"] == "20310102", meta
# ⑩ 예비 녹화: 같은 방송을 본 녹화 · 예비 녹화가 동시에. 한쪽을 중지해도 다른 쪽은 끝까지, 파일도 따로
hls = tempfile.mkdtemp()
gen = ff("-re", *SRC, "-t", "40", *ENC, "-f", "hls", "-hls_time", str(SEG), "-hls_list_size", "5", "-hls_flags", "delete_segments", f"{hls}/live.m3u8")
tw = serve(hls, 8103)
while not os.path.exists(f"{hls}/live.m3u8"):
    time.sleep(0.2)
real, main.yt_dlp.YoutubeDL = main.yt_dlp.YoutubeDL, LiveDL
pair, ths = {}, []
for vid, url in (("chzzk-live-7001", "http://127.0.0.1:8103/live.m3u8"), ("chzzk-live-7001-b", "http://127.0.0.1:8103/live.m3u8" + main.TWIN)):
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,kind) VALUES(?,?,'같은 방송','{}','downloading',1,'streams')", (vid, url))
    pair[vid] = j = main.q("SELECT * FROM jobs WHERE video_id=?", (vid,))[0]
    ths.append(threading.Thread(target=main.run_job, args=(j, main.job_settings(j), threading.Event())))
    ths[-1].start()
time.sleep(16)
main.cancel(pair["chzzk-live-7001"]["id"])  # 본 녹화만 중지
for t in ths:
    t.join(120)
main.yt_dlp.YoutubeDL = real
gen.wait()
tw.kill()
a, b = (main.q("SELECT * FROM jobs WHERE video_id=?", (v,))[0] for v in pair)
la, lb = (main.probe_duration(x["filepath"]) for x in (a, b))
print(f"\n== 예비 녹화: 본 {a['status']} {la:.0f}초 (중간에 중지) · 예비 {b['status']} {lb:.0f}초 «{b['title']}»\n", flush=True)
assert a["status"] == b["status"] == "done" and a["filepath"] != b["filepath"] and b["title"].endswith("(예비)") and not a["title"].endswith("(예비)"), (a, b)
assert 6 < la < 26 and lb > la + 8, (la, lb)
srv.kill()
print("진짜 도구로 밟아 보는 시험 통과")
