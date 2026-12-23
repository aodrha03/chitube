"""진짜 yt-dlp · ffmpeg 로 녹화와 받기를 처음부터 끝까지 밟아 보는 시험 (2분쯤). 인터넷은 쓰지 않음 — 컨테이너 안에 가짜 방송 · 파일 서버를 띄움.
test_main.py · test_210.py 는 받기 도구를 가짜로 바꿔 빠르게 보고, 이 시험은 진짜 도구가 만드는 파일로 봄. 일회용 컨테이너에서: python test_live.py
  ① 저절로 끝나는 생방송: 받아 간 조각만큼, 마지막 조각까지 mp4 로 저장되는지
  ② 중간에 조각이 사라지는 생방송: 빠진 만큼이 빈 곳으로 적히고 나머지는 끝까지 담기는지
  ③ 일반 영상 받기  ④ 녹화가 밀리는 동안은 천천히 받기"""
import json, os, re, signal, subprocess, sys, tempfile, threading, time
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


def broadcast(vid, secs, port, pause=None):
    """secs 초짜리 가짜 생방송을 녹화 → (작업, 영상 정보, 녹화가 받아 간 조각 번호들). pause = (몇 초 뒤, 몇 초 동안) 방송 서버를 멈춤"""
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
srv.kill()
print("진짜 도구로 밟아 보는 시험 통과")
