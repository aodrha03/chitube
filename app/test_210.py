"""2.1.0 시험. test_main.py 와 같은 방법으로 따로 돌림 (일회용 컨테이너에서): python test_210.py"""
import json, os, shutil, subprocess, tempfile, threading, time
import main

main.DB = os.path.join(tempfile.mkdtemp(), "t.db")
main.LOG_DIR, main.EXTRA = tempfile.mkdtemp(), tempfile.mkdtemp()
main.init_db()
main.q("INSERT OR REPLACE INTO settings(key, value) VALUES('min_free_gb', '0')")
ff = lambda *a: subprocess.run(["ffmpeg", "-y", "-v", "error", *a], check=True)
SRC = ["-f", "lavfi", "-i", "testsrc=size=320x240:rate=10", "-f", "lavfi", "-i", "sine"]
ENC = ["-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac"]
d = tempfile.mkdtemp()
meta_of = lambda vid: json.loads(main.q("SELECT meta FROM jobs WHERE video_id=?", (vid,))[0]["meta"] or "{}")


def fails(f, word):
    try:
        f()
    except Exception as e:
        assert word in str(getattr(e, "detail", e)), e
        return True
    raise AssertionError(f"오류가 나야 함: {word}")


# ── 녹화 시각 따라가기: 담긴 길이 · 빈 곳 (영상 시각이 2초 넘게 건너뛴 곳)
a, b, hole = f"{d}/a.ts", f"{d}/b.ts", f"{d}/hole.ts"
ff(*SRC, "-t", "6", *ENC, "-f", "mpegts", a)
st = {}
main.ts_follow(a, st)
assert st["video"] and abs(st["media"] / 90000 - 6) < 0.5 and st["holes"] == [] and "t0" in st and st["off"] == os.path.getsize(a), st
main.ts_follow(a, st)  # 새로 쓰인 게 없으면 그대로
assert abs(st["media"] / 90000 - 6) < 0.5
ff(*SRC, "-t", "4", *ENC, "-output_ts_offset", "40", "-f", "mpegts", b)  # 40초 뒤 시각에서 시작하는 조각을 이어 붙임 = 중간이 빈 녹화
whole = open(a, "rb").read() + open(b, "rb").read()
open(hole, "wb").write(whole)
one = {}
main.ts_follow(hole, one)
assert len(one["holes"]) == 1 and abs(one["holes"][0][0] - 5.9) < 0.5 and 30 < one["holes"][0][1] < 36, one["holes"]
assert abs(one["media"] / 90000 - 9.8) < 0.6, one["media"] / 90000  # 빈 곳은 담긴 길이에 안 들어감
assert abs(one["lost"] / 90000 - one["holes"][0][1]) < 0.1  # 빈 곳 합계는 따로 셈 (목록은 500개까지만 적어도 합계는 끝까지)
st = {}  # 쓰이는 대로 나눠 읽어도(패킷 중간에서 끊겨도) 한 번에 읽은 것과 같음
for cut in (len(whole) // 3, len(whole) // 3 * 2 + 77, len(whole)):
    open(f"{d}/inc.ts", "wb").write(whole[:cut])
    main.ts_follow(f"{d}/inc.ts", st)
assert (st["media"], st["holes"]) == (one["media"], one["holes"])
# 한참 못 읽고 밀리면(프로그램이 잠깐 멈췄다 돌아옴) 뒤쪽만 읽되, 건너뛴 곳은 녹화돼 있으니 담긴 길이로 셈 · 그 뒤로도 계속 읽힘
st = {}
open(f"{d}/skip.ts", "wb").write(whole[:188 * 600])
main.ts_follow(f"{d}/skip.ts", st)
assert st["video"] and 0 < st["media"] / 90000 < 4, st
open(f"{d}/skip.ts", "wb").write(open(a, "rb").read())
main.ts_follow(f"{d}/skip.ts", st, limit=188 * 200 + 8)  # 한도가 패킷 크기의 배수가 아니어도 경계에 맞춰 읽음
got = lambda s: (s["media"] + s.get("skipped", 0)) / 90000  # 담긴 길이 = 조각마다 확인한 길이 + 건너뛰어 읽은 길이
assert st["off"] == os.path.getsize(a) and abs(got(st) - 6) < 0.5 and st["skipped"] > 0 and st["holes"] == [] and "skip" not in st and not st.get("lost"), (got(st), st)
assert st["media"] < 6 * 90000 - st["skipped"] + 9000  # 건너뛴 곳은 '확인한 길이'에 넣지 않음 (저장 뒤 길이 확인이 느슨해지지 않게)
open(f"{d}/skip.ts", "wb").write(whole)
main.ts_follow(f"{d}/skip.ts", st)
assert len(st["holes"]) == 1 and abs(got(st) - got(one)) < 0.1 and st["lost"] == one["lost"], (st["holes"], got(st), got(one))  # 진짜 빈 곳은 그대로 잡음
ff("-f", "lavfi", "-i", "sine", "-t", "5", "-c:a", "aac", "-f", "mpegts", f"{d}/ao.ts")  # 소리만 있는 녹화는 소리를 따라감
st = {}
main.ts_follow(f"{d}/ao.ts", st)
assert not st["video"] and abs(st["media"] / 90000 - 5) < 0.8, st
def pkt(pts, pid=256, sid=0xE0):
    """시각 하나만 든 가장 작은 영상 패킷 (시험용)"""
    h = bytes([0x47, 0x40 | pid >> 8, pid & 255, 0x10, 0, 0, 1, sid, 0, 0, 0x80, 0x80, 5,
               0x21 | (pts >> 30 & 7) << 1, pts >> 22 & 255, 1 | (pts >> 15 & 127) << 1, pts >> 7 & 255, 1 | (pts & 127) << 1])
    return h + b"\xff" * (188 - len(h))


def stream(name, steps, start=0):
    """시각이 steps 만큼씩 나아가는 영상 파일을 만들어 따라가 본 결과"""
    t, out = start, [pkt(start)]
    for s in steps:
        t = (t + s) % (1 << 33)
        out.append(pkt(t))
    open(f"{d}/{name}", "wb").write(b"".join(out))
    st = {}
    main.ts_follow(f"{d}/{name}", st)
    return st


# 화면이 거의 안 바뀌어 4초에 한 장만 오는 방송: 빈 곳으로 보지 않음. 그런 방송도 한참(평소의 8배 넘게) 건너뛰면 빈 곳
st = stream("slow.ts", [4 * 90000] * 20 + [60 * 90000] + [4 * 90000] * 3)
assert st["media"] == 23 * 4 * 90000 and st["holes"] == [[80.0, 60.0]] and st["lost"] == 60 * 90000, st
# 빈 곳이 아주 많은 방송: 목록은 500개까지만 적지만 합계는 끝까지 셈 (안 세면 '뒤처짐'이 끝없이 커져 일반 받기가 서 버림)
st = stream("many.ts", [9000] * 10 + ([5 * 90000] + [9000] * 3) * 600)
assert len(st["holes"]) == 500 and st["lost"] == 600 * 5 * 90000 and st["media"] == (10 + 1800) * 9000, (len(st["holes"]), st["lost"], st["media"])
st = stream("wrap.ts", [9000] * 20, start=(1 << 33) - 90000)  # 33비트 시각이 한 바퀴 돌아도(26.5시간마다) 그대로 이어서 셈
assert st["media"] == 20 * 9000 and st["holes"] == [] and not st.get("lost"), st
st = stream("back.ts", [9000] * 10 + [-50 * 90000] + [9000] * 10)  # 시각이 뒤로 가면(방송 쪽이 시계를 다시 맞춤) 빈 곳도 담긴 길이도 아님
assert st["media"] == 20 * 9000 and st["holes"] == [] and not st.get("lost"), st
open(f"{d}/x.bin", "wb").write(b"x" * 4000)  # MPEG-TS 가 아니면 따라가지 않음
st = {}
main.ts_follow(f"{d}/x.bin", st)
assert st.get("nots") and "t0" not in st and main.rec_now(1, st) == {}
assert main.is_ts(a) and not main.is_ts(f"{d}/x.bin") and not main.is_ts(f"{d}/없음")
# ── 실시간을 따라가는지: 최근 몇 분 동안 실제 시간이 흐른 만큼 방송 시각이 나아갔는지. 20초 넘게 뒤처지거나 방금 빈 곳이 생기면 일반 받기가 양보
main.BEHIND.clear()
st = {"media": 100 * 90000, "holes": [[10, 30]], "lost": 30 * 90000, "t0": 1000}
assert main.rec_now(7, st, now=1125) == {"rec": 100, "wall": 130, "lost": 30} and main.BEHIND[7][0] == 0 and not main.yielding()
st["media"] = 160 * 90000  # 60초 뒤: 방송 시각도 60초 나아감 → 실시간
assert main.rec_now(7, st, now=1185) == {"rec": 160, "wall": 190, "lost": 30} and main.BEHIND[7][0] == 0
assert main.rec_now(7, st, now=1225) == {"rec": 160, "wall": 230, "lost": 30} and main.BEHIND[7][0] == 40 and main.yielding()  # 40초 동안 그대로 → 40초 뒤처짐
st["lost"] += 40 * 90000  # 건너뛰어 따라잡음 = 빈 곳 40초 → 뒤처짐은 0, 빈 곳이 70초
assert main.rec_now(7, st, now=1225) == {"rec": 160, "wall": 230, "lost": 70} and main.BEHIND[7][0] == 0
slow = {"media": 0, "holes": [], "t0": 0}  # 방송 쪽 시계가 0.1% 느린 열 시간 방송: 빠진 게 없으면 '빠짐'으로 보이지 않음
for sec in range(0, 36000, 3):
    slow["media"] = int(sec * 0.999 * 90000)
    r = main.rec_now(8, slow, now=5000 + sec)
assert r["wall"] - r["rec"] <= 1 and main.BEHIND[8][0] < 1, r
main.BEHIND.pop(8)
sk = {"media": 50 * 90000, "skipped": 250 * 90000, "holes": [], "t0": 0}  # 건너뛰어 읽은 길이도 담긴 길이로 보임
assert main.rec_now(9, sk, now=10) == {"rec": 300, "wall": 300, "lost": 0}
main.BEHIND.pop(9)
main.BEHIND[7] = (0, time.time() - 10)
assert main.yielding()
main.BEHIND[7] = (0, time.time() - 500)
assert not main.yielding()
# 10분을 양보해도 그대로면 그만둠 (방송 쪽 문제로 받기가 하염없이 서지 않게), 30분 뒤엔 다시 양보할 수 있음
main.BEHIND[7], T = (99, 0), 1_000_000
assert main.yielding(T) and main.yielding(T + 599) and not main.yielding(T + 601) and not main.yielding(T + 1000) and main.yielding(T + 601 + 1801)
main.STATE.pop("yield_rest", None), main.STATE.pop("yield_since", None)
asked, real_claim, real_sleep = [], main.claim, main.time.sleep
main.claim = lambda live, yt, cz: asked.append((live, yt, cz))


def halt(s):
    raise KeyboardInterrupt


main.time.sleep = halt
for behind, live in ((30, 0), (30, 1), (0, 0)):  # 양보 중엔 일반 받기를 새로 시작하지 않음 (녹화는 그대로)
    main.BEHIND[7] = (behind, 0)
    try:
        main.worker_step(0, live)
    except KeyboardInterrupt:
        pass
main.claim, main.time.sleep = real_claim, real_sleep
main.BEHIND.clear()
assert asked[0] == (0, 0, 0) and asked[1][0] == 1 and asked[1][2] > 0 and asked[2][1] > 0 and asked[2][2] > 0, asked
# ── mp4 로 옮겨 담기: 다 옮겨 담은 걸 확인한 뒤에만 녹화 파일을 지움
src, tmp = f"{d}/rec [t1].mp4", f"{d}/rec [t1].saving.mp4"
ff(*SRC, "-t", "5", *ENC, "-f", "mpegts", src)
assert main.remux(src, 5, -1, {"title": "제목"}, want=4.8) == src and open(src, "rb").read(12)[4:8] == b"ftyp" and not os.path.exists(tmp)
ff(*SRC, "-t", "5", *ENC, "-f", "mpegts", src)
raw = open(src, "rb").read()
assert fails(lambda: main.remux(src, 5, -1, None, want=100), "녹화한 길이보다 짧음")  # 녹화하며 센 길이보다 짧게 만들어짐
assert open(src, "rb").read() == raw and not os.path.exists(tmp)
big = f"{d}/big [t2].mp4"
ff(*SRC, "-t", "20", *ENC, "-muxrate", "6M", "-f", "mpegts", big)  # 15MB (ffmpeg 가 처음에 미리 읽는 양보다 커야 '덜 읽음'이 보임)
assert os.path.getsize(big) > 12e6
real_run = main.run_ffmpeg
main.run_ffmpeg = lambda cmd, dur, jid, stdin=None: real_run(cmd[:-1] + ["-t", "2", cmd[-1]], dur, jid, stdin)  # 옮겨 담다 일찍 끝남 (끝 코드는 정상)
raw = os.path.getsize(big)
assert fails(lambda: main.remux(big, 20, -1), "끝까지 옮겨 담지 못함")
main.run_ffmpeg = real_run
assert os.path.getsize(big) == raw and main.is_ts(big) and not os.path.exists(f"{d}/big [t2].saving.mp4")
real_fs = main.free_space
main.free_space = lambda p: (p, 1000)
assert fails(lambda: main.remux(big, 20, -1), main.NO_SPACE) and main.is_ts(big)
main.free_space = real_fs
mp4 = main.remux(big, 20, -1)
assert not main.is_ts(mp4) and abs(main.probe_duration(mp4) - 20) < 1
assert main.remux(mp4, main.probe_duration(mp4), -1) == mp4 and abs(main.probe_duration(mp4) - 20) < 1  # mp4 를 다시 정리해도 됨
assert fails(lambda: main.remux(mp4, 500, -1), "원래보다 짧음") and abs(main.probe_duration(mp4) - 20) < 1
# 녹화 파일이 사라졌거나 만든 파일을 제자리에 못 놓아도 '저장 실패'로만 (다른 오류로 새어 나가면 다 녹화한 방송이 '오류'가 됨)
assert fails(lambda: main.remux(f"{d}/없는 녹화 [t9].mp4", 5, -1), "저장 실패")
ff(*SRC, "-t", "3", *ENC, "-f", "mpegts", src)
real_rep = main.os.replace
main.os.replace = lambda a, b: (_ for _ in ()).throw(PermissionError("잠김"))
assert fails(lambda: main.remux(src, 3, -1), "저장 실패") and main.is_ts(src) and not os.path.exists(tmp)
main.os.replace = real_rep
# 녹화 상태 확인이 실패해도 멈춤 감시는 그대로 돎
real_follow, seen_stall = main.ts_follow, []
main.ts_follow = lambda f, st: (_ for _ in ()).throw(ValueError("시험"))
real_sc, main.stall_check = main.stall_check, lambda jid, got, st: seen_stall.append(got)
wdir = tempfile.mkdtemp()
open(f"{wdir}/x [chzzk-live-7009].mp4.part", "wb").write(b"G" * 1880)
wstop, real_sl = [], main.time.sleep
main.time.sleep = lambda s: wstop.append(1)
main.watch_size(-9, wdir, "x", wstop, True, {})
main.ts_follow, main.stall_check, main.time.sleep = real_follow, real_sc, real_sl
assert seen_stall == [1880] and main.LIVE.pop(-9)["bytes"] == 1880
# 옮겨 담는 ffmpeg 의 표준 입력은 녹화 파일 → 키 입력('q')으로 멈출 수 없음 (예전엔 멈춤 감시가 보낸 'q' 에 앞부분만 남았음)
ff(*SRC, "-t", "20", *ENC, "-muxrate", "6M", "-f", "mpegts", big)
seen = {}
def spy(cmd, dur, jid, stdin=None):
    p = subprocess.Popen(cmd, stdin=stdin, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    seen["same"] = os.path.samefile(f"/proc/{p.pid}/fd/0", big)
    return None if p.wait() == 0 else "실패"
main.run_ffmpeg = spy
assert main.remux(big, 20, -1) == big and seen.get("same"), seen
main.run_ffmpeg = real_run
# 녹화를 멈출 때 'q' 는 표준 입력이 파이프인 프로그램에만 씀 — 파일이면 쓰려고 여는 순간 그 파일이 비워짐
keepme = f"{d}/keep.part"
open(keepme, "wb").write(b"0123456789")
cat = subprocess.Popen(["sleep", "30"], stdin=open(keepme, "rb"))
real_procs, main.procs = main.procs, lambda exe, vid: [(cat.pid, [b"ffmpeg", b"-i", b"u", keepme.encode(), b""])]
assert main.stop_recording("v") and open(keepme, "rb").read() == b"0123456789"
main.procs = real_procs
cat.kill()
# ── 녹화 성적표: 저장을 마친 파일의 길이 · 담긴 길이 · 지난 시간 · 빈 곳. 파일이 녹화한 길이보다 짧으면 알림
m = main.rec_report({}, mp4, {"t0": 100, "t": 400, "media": 300 * 90000, "lost": 20 * 90000, "holes": [[10, 20]]})
assert m["rec"] == {"len": 300.0, "wall": 320.0, "holes": [[10, 20]]} and "짧습니다" in m["check_warn"] and abs(m["duration"] - 20) < 1, m
m = main.rec_report({"rec": {"len": 1}}, mp4, None, 99)
assert m["rec"] == {"len": 1} and abs(m["duration"] - 20) < 1 and "check_warn" not in m
m = main.rec_report({}, mp4, {"t0": 1, "media": 12 * 90000, "skipped": 6 * 90000, "holes": []})  # 건너뛰어 읽은 길이는 담긴 길이엔 넣되, 확인한 길이(sure)는 따로
assert m["rec"] == {"len": 18.0, "wall": 18.0, "holes": [], "sure": 12.0} and "check_warn" not in m, m
assert main.rec_report({}, f"{d}/없음.mp4", None, 99)["duration"] == 99 and main.hms(3723) == "1:02:03" and main.hms(59) == "0:59"
# ── 정리 못 한 녹화: 표시해 두고(영상 창에 알림) 공간이 생기면 다시 정리
uns = f"{d}/못 [chzzk-live-7001].mp4"
ff(*SRC, "-t", "6", *ENC, "-f", "mpegts", uns)
main.q("INSERT INTO jobs(video_id,url,title,opts,live,status,filepath,meta) VALUES('chzzk-live-7001','u','정리 못 한 녹화','{}',1,'done',?,?)",
       (uns, json.dumps({"rec": {"len": 5.9, "wall": 6, "holes": []}})))
uj = main.q("SELECT * FROM jobs WHERE video_id='chzzk-live-7001'")[0]
main.free_space = lambda p: (p, 1000)
assert main.finish_kept(uj, uns) == uns and main.is_ts(uns) and main.NO_SPACE in meta_of("chzzk-live-7001")["unsaved"]
main.retry_unsaved()  # 공간이 아직 모자람 → 시도하지 않고 횟수도 안 셈
assert not main.STATE.get("tidying") and "unsaved_n" not in meta_of("chzzk-live-7001")
main.free_space = real_fs
main.retry_unsaved()  # 방금 바뀐 파일(복사해 넣는 중일 수 있음)은 10분 지나야 손댐
assert not main.STATE.get("tidying") and main.is_ts(uns)
os.utime(uns, (time.time() - 3600, time.time() - 3600))
main.retry_unsaved()
for _ in range(100):
    if not main.STATE.get("tidying"):
        break
    time.sleep(0.1)
um = meta_of("chzzk-live-7001")
assert not main.is_ts(uns) and "unsaved" not in um and um["unsaved_n"] == 1 and abs(um["duration"] - 6) < 1 and um["rec"]["len"] == 5.9, um
assert not main.SAVING and uj["id"] not in main.LIVE
real_fk, twice = main.finish_kept, []  # 같은 녹화를 둘이 동시에 정리하지 않음 (둘이 같은 임시 파일에 쓰면 깨진 파일이 원본을 덮음)
main.finish_kept = lambda *a, **k: twice.append(1)
main.SAVING.add(uj["id"])
main.finish_resumed(uj["id"])
assert not twice and uj["id"] in main.SAVING  # 먼저 하던 쪽의 '저장 중' 표시도 그대로
main.SAVING.discard(uj["id"])
main.finish_kept = real_fk
main.retry_unsaved()
assert not main.STATE.get("tidying")  # 다 정리됨 → 할 일 없음
# ── 합치기: 길이는 조각마다 3초까지만 봐줌 · 공간이 모자라면 시작하지 않음
assert main.merged_short(6 * 3600 - 600, [3 * 3600, 3 * 3600]) and not main.merged_short(6 * 3600 - 5, [3 * 3600, 3 * 3600])
assert not main.merged_short(9.5, [5, 5]) and main.merged_short(3, [5, 5])
p1, p2 = f"{d}/합 [chzzk-live-7003].mp4", f"{d}/합 [chzzk-live-7003-p2].mp4"
for p in (p1, p2):
    ff(*SRC, "-t", "5", *ENC, p)
for vid, p in (("chzzk-live-7003", p1), ("chzzk-live-7003-p2", p2)):
    main.q("INSERT INTO jobs(video_id,url,title,opts,live,status,filepath,meta) VALUES(?,'u','합칠 방송','{}',1,'done',?,'{}')", (vid, p))
mj = main.q("SELECT id FROM jobs WHERE video_id='chzzk-live-7003'")[0]["id"]
main.free_space = lambda p: (p, 1000)
assert fails(lambda: main.merge_parts(mj), "남은 공간이 모자라") and os.path.exists(p2) and not main.MERGING
main.free_space = real_fs
assert main.merge_parts(mj) == {"merged": 2} and not os.path.exists(p2) and abs(main.probe_duration(p1) - 10) < 1
# ── 녹화 중 감시: 진짜로 쓰이는 녹화 파일을 따라가 화면에 담긴 길이 · 지난 시간 · 빈 곳을 알림
wd = tempfile.mkdtemp()
part = f"{wd}/w [chzzk-live-7002].mp4.part"
rec_p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-re", *SRC, "-t", "7", *ENC, "-f", "mpegts", part])
st, stop = {}, []
th = threading.Thread(target=main.watch_size, args=(-7, wd, "w", stop, True, st), daemon=True)
th.start()
rec_p.wait()
time.sleep(3.5)
seen = dict(main.LIVE.get(-7) or {})
stop.append(1)
th.join(5)
assert 5 < st["media"] / 90000 <= 7.1 and seen.get("rec", 0) >= 5 and seen["lost"] == 0 and "nospace" not in seen, (st, seen)
assert -7 in main.BEHIND
main.BEHIND.clear()
main.LIVE.pop(-7, None)
# ── 저장 폴더 읽기: 목록에 없는 영상 파일을 목록에 (다른 치튜브로 받은 것 · 목록과 끊긴 녹화), 옮겨진 파일은 경로만 고침
import gzip, shutil
lib = tempfile.mkdtemp()
real_out, main.OUT, old = main.OUT, lib, time.time() - 3600
main.q("INSERT INTO subs(id, url, name, folder) VALUES(77, 'https://chzzk.naver.com/" + "d" * 32 + "', '스트리머', 'YouTube/키즈')")


def put(rel, ts=False, tags=(), when=old):
    p = os.path.join(lib, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    ff(*SRC, "-t", "3", *ENC, *tags, "-f", "mpegts" if ts else "mp4", p)
    os.utime(p, (when, when))
    return p


row = lambda vid: (main.q("SELECT * FROM jobs WHERE video_id=?", (vid,)) or [None])[0]
yt_name = "채널A - s2026e120101 - 2026-12-01 - 파일 제목 [abcdefghijk]"
yt = put(f"YouTube/채널A/Season 2026/{yt_name}/{yt_name}.mp4", tags=("-metadata", "title=태그 제목", "-metadata", "artist=태그 채널"))
main.write_nfo(yt, {"channel": "nfo 채널", "upload_date": "20261201", "description": "nfo 설명"}, "nfo 제목", "abcdefghijk")
open(yt[:-4] + ".ko.srt", "w").write("1\n00:00:00,000 --> 00:00:01,000\n자막\n")
vod = put("Chzzk/스트리머/2026-12-02 - 다시보기 [12345678].mp4", tags=("-metadata", "title=다시보기 진짜 제목"))
rec = put("Chzzk/스트리머/2026-12-03 - 생방 2026-12-03 19_00 [chzzk-live-555000].mp4", ts=True)
deep = put("YouTube/키즈/채널B/Season 2026/채널B - s2026e120501 - 2026-12-05 - 깊은 곳 [deepdeep001].mp4")
main.q("INSERT INTO jobs(video_id,url,title,sub_id,status,filepath,live,meta) VALUES('chzzk-live-444000',?,'아는 녹화',77,'done',?,1,?)",
       ("https://chzzk.naver.com/live/" + "d" * 32, os.path.join(lib, "Chzzk/스트리머/2026-11-30 - 아는 녹화 [chzzk-live-444000].mp4"), json.dumps({"channel": "스트리머 정식 이름"})))
for junk in ("Chzzk/스트리머/2026-12-03 - 생방 [chzzk-live-555001].temp.mp4", "Chzzk/스트리머/2026-12-03 - 생방 [chzzk-live-555002].mp4.part",
             "YouTube/채널A/날짜 없음 [zzzzzzzzzz1].mp4", "YouTube/.숨김/2026-12-01 - 숨김 [hiddenhid01].mp4", "YouTube/@eaDir/2026-12-01 - 시놀로지 [synosyno001].mp4",
             "YouTube/a/b/c/d/e/2026-12-01 - 너무 깊음 [toodeep0001].mp4"):
    put(junk)
fresh = put("Chzzk/스트리머/2026-12-04 - 복사 중 [87654321].mp4", when=time.time())  # 방금 바뀐 파일 = 복사해 넣는 중일 수 있음
broken = os.path.join(lib, "Chzzk/스트리머/2026-12-06 - 깨진 파일 [11112222].mp4")
open(broken, "wb").write(b"not a video")
os.utime(broken, (old, old))
before = main.done_today()
res = main.scan_library()
assert (res["added"], res["revived"], res["relinked"]) == (4, 1, 0), res  # 2.4.0: 치튜브가 지은 이름이 아닌 '날짜 없음'도 채널 폴더 안이라 넣음
j = row("abcdefghijk")
m = json.loads(j["meta"])
assert (j["status"], j["title"], j["filepath"], j["url"], j["kind"], j["live"]) == ("done", "nfo 제목", yt, "https://www.youtube.com/watch?v=abcdefghijk", "videos", 0), j
assert (m["channel"], m["upload_date"], m["description"], m["resolution"], m["subtitles"]) == ("nfo 채널", "20261201", "nfo 설명", "320x240", ["ko"]) and m["imported"] and abs(m["duration"] - 3) < 0.5
assert abs(j["finished"] - old) < 2 and main.done_today() == before  # 가져온 영상은 유튜브 하루 한도에 안 셈
j = row("12345678")
assert (j["title"], j["url"], j["sub_id"]) == ("다시보기 진짜 제목", "https://chzzk.naver.com/video/12345678", 77) and json.loads(j["meta"])["channel"] == "스트리머 정식 이름"
j = row("chzzk-live-555000")  # 목록과 끊겨 있던 녹화: 같은 폴더의 아는 녹화에서 구독 · 생방송 주소를 물려받고, 속이 MPEG-TS 라 정리 대기
assert (j["live"], j["kind"], j["url"], j["sub_id"]) == (1, "streams", "https://chzzk.naver.com/live/" + "d" * 32, 77) and "unsaved" in json.loads(j["meta"])
assert row("deepdeep001") and not any(row(v) for v in ("chzzk-live-555001", "chzzk-live-555002", "zzzzzzzzzz1", "hiddenhid01", "synosyno001", "toodeep0001", "87654321", "11112222"))
assert main.scan_library() == {"added": 0, "revived": 0, "relinked": 0, "skipped": 0} or main.STATE["scan"]["added"] == 0  # 다시 읽어도 그대로
os.utime(fresh, (old, old))
assert main.scan_library()["added"] == 1 and row("87654321")
main.retry_unsaved()  # 끊겨 있던 녹화를 mp4 로 정리
for _ in range(100):
    if not main.STATE.get("tidying"):
        break
    time.sleep(0.1)
assert not main.is_ts(rec) and "unsaved" not in meta_of("chzzk-live-555000") and abs(meta_of("chzzk-live-555000")["duration"] - 3) < 0.5
# 목록에서만 지우고 파일은 남겨 둔 영상은 스스로 다시 넣지 않음 — 남겨 둔 바로 그 파일(자리나 크기가 같음)인지로 가림.
# 예전엔 파일이 바뀐 때(ctime)로 가렸는데, 켤 때마다 파일 주인을 맞추면서(chown) 그 값이 바뀌어 지운 영상이 전부 되살아났음
main.forget(row("abcdefghijk")["id"])
gone = main.q("SELECT kept, path, size FROM removed WHERE video_id='abcdefghijk'")[0]
assert (gone["kept"], gone["path"], gone["size"]) == (1, yt, os.path.getsize(yt)) and not row("abcdefghijk")
os.chmod(yt, 0o640)  # 파일 정보가 바뀜 (ctime 이 지금으로)
os.utime(yt, (old + 60, old + 60))
assert main.scan_library()["added"] == 0 and not row("abcdefghijk")
main.q("UPDATE removed SET path='/옮기기 전 자리' WHERE video_id='abcdefghijk'")  # 남겨 둔 파일을 다른 폴더로 옮김 → 크기가 같으니 그 파일
assert main.scan_library()["added"] == 0 and not row("abcdefghijk")
main.q("UPDATE removed SET size=size+1 WHERE video_id='abcdefghijk'")  # 자리도 크기도 다름 = 지운 뒤에 새로 넣은 파일
assert main.scan_library()["added"] == 1 and row("abcdefghijk") and not main.q("SELECT 1 FROM removed WHERE video_id='abcdefghijk'")
main.forget(row("abcdefghijk")["id"])
main.q("UPDATE removed SET kept=0, path=NULL, size=NULL WHERE video_id='abcdefghijk'")  # 파일까지 지웠던 영상의 파일이 다시 들어옴
assert main.scan_library()["added"] == 1 and row("abcdefghijk")
main.forget(row("abcdefghijk")["id"])
main.q("UPDATE removed SET kept=NULL, path=NULL, size=NULL WHERE video_id='abcdefghijk'")  # 예전 버전에서 지운 기록: 파일을 남겼는지 모름 → 지운 뒤에 만들어진 파일만
assert main.scan_library()["added"] == 0 and not row("abcdefghijk")
main.q("UPDATE removed SET t=1 WHERE video_id='abcdefghijk'")
assert main.scan_library()["added"] == 1 and row("abcdefghijk")
main.forget(row("abcdefghijk")["id"])
assert main.scan_library(manual=True)["added"] == 1 and row("abcdefghijk")  # 직접 누른 '폴더 다시 읽기'는 지운 영상도 다시 넣음
main.q("INSERT INTO jobs(video_id,url,title,status,filepath,opts) VALUES('nofile00001','u','파일 없는 영상','done','/없는 곳/영상.mp4','{}')")
main.forget(row("nofile00001")["id"])
assert main.q("SELECT kept, path, size FROM removed WHERE video_id='nofile00001'")[0] == {"kept": 0, "path": None, "size": None}
# 옮겨진 파일: 목록의 자리에 없으면 새 자리로 경로만 고침. 자리에 그대로 있으면(다른 사본) 건드리지 않음
moved = os.path.join(lib, "Chzzk/옮긴 곳/2026-12-02 - 다시보기 [12345678].mp4")
os.makedirs(os.path.dirname(moved))
shutil.copy2(vod, moved)
assert main.scan_library()["relinked"] == 0 and row("12345678")["filepath"] == vod
os.remove(vod)
assert main.scan_library()["relinked"] == 1 and row("12345678")["filepath"] == moved
# 목록에 있지만 못 받고 있던 영상(오류 · 대기)의 파일이 들어오면 그 파일로 완료. 받는 중인 것은 건드리지 않음
main.q("INSERT INTO jobs(video_id,url,title,sub_id,status,error,opts) VALUES('errorvideo1','https://www.youtube.com/watch?v=errorvideo1','원래 제목',5,'error','원본 삭제됨','{}')")
main.q("INSERT INTO jobs(video_id,url,title,status,opts) VALUES('busyvideo01','https://www.youtube.com/watch?v=busyvideo01','받는 중','downloading','{}')")
put("YouTube/채널A/Season 2026/채널A - s2026e120701 - 2026-12-07 - 넣어 준 파일 [errorvideo1].mp4")
put("YouTube/채널A/Season 2026/채널A - s2026e120702 - 2026-12-07 - 받는 중 [busyvideo01].mp4")
assert main.scan_library()["added"] == 1
j = row("errorvideo1")
assert (j["status"], j["title"], j["sub_id"], j["error"]) == ("done", "원래 제목", 5, None) and j["filepath"].endswith("[errorvideo1].mp4")
assert row("busyvideo01")["status"] == "downloading" and not row("busyvideo01")["filepath"]
main.q("DELETE FROM jobs WHERE video_id='busyvideo01'")
# 저장 폴더를 다 읽기 전에는 새 받기를 시작하지 않음 (2.1.1): 켠 뒤 첫 읽기 전(10분까지) · 더 읽을 것이 남았을 때 · 이어 읽는 중
keep_scan = main.STATE.pop("scan", None)
main.STATE["scan_wait"] = time.time() + 600
assert main.scan_pending() and main.jobs(status="active")["scanning"] is True
main.STATE["scan_wait"] = time.time() - 1
assert not main.scan_pending()  # 10분이 지나면 기다리지 않음
main.STATE["scan"] = {"added": 0, "more": True}
assert main.scan_pending()
main.STATE["scan"] = {"added": 3}
assert not main.scan_pending() and main.jobs(status="active")["scanning"] is False
main.STATE["scan_more"] = True
assert main.scan_pending()
main.STATE["scan_more"] = False
main.STATE["scan"] = keep_scan
# 많이 남았으면 끝까지 이어 읽음 (2.1.1): 한 번에 2개씩만 읽게 해도 다섯 개가 다 들어옴 · 도는 동안엔 하나만
for i in range(5):
    put(f"YouTube/채널C/2026-12-0{i + 1} - 많은 파일 {i} [manyfiles0{i}].mp4")
assert main.scan_more() is None  # 남은 것이 없으면 아무것도 안 함
res = main.scan_library(limit=2)
assert res["added"] == 2 and res["more"] and main.STATE["scan"]["more"]
th = main.scan_more(limit=2)
assert th and main.scan_more(limit=2) is None
th.join(120)
assert not th.is_alive() and all(row(f"manyfiles0{i}") for i in range(5)) and not main.STATE["scan"].get("more") and not main.STATE["scan_more"]
assert any("이어서 읽습니다" in e["msg"] for e in main.LOG)
assert main.chan_dir(yt) == os.path.join(lib, "YouTube/채널A") and main.chan_dir(vod) == os.path.join(lib, "Chzzk/스트리머")
assert main.chan_dir(os.path.join(lib, "Chzzk/스트리머/2026-12-02 - 방송/2026-12-02 - 방송 [1234567].mp4")) == os.path.join(lib, "Chzzk/스트리머")
# ── 목록 자동 백업: 하루 한 번 · 백업 파일은 7개까지 · 받는 폴더에도
main.BACKUP_DIR = os.path.join(tempfile.mkdtemp(), "backup")
os.makedirs(main.BACKUP_DIR)
for i in range(1, 10):
    open(os.path.join(main.BACKUP_DIR, f"chitube-2026010{i}.db.gz"), "wb").close()
bk = main.backup_db()
assert bk and gzip.open(bk).read(15) == b"SQLite format 3" and main.backup_db() is None and len(main.backups()) == 7 and main.backups()[-1] == bk
assert os.path.exists(os.path.join(lib, ".chitube-backup", os.path.basename(bk)))
# ── DB 가 깨졌으면 시작할 때 자동 백업으로 되돌림 (깨진 파일은 남김). 멀쩡하거나 없으면 그대로
real_db, real_ev = main.DB, main.EVENTS
main.EVENTS = os.path.join(tempfile.mkdtemp(), "events.jsonl")
main.DB = os.path.join(tempfile.mkdtemp(), "app.db")
main.OUT = tempfile.mkdtemp()
main.repair_db()  # 없는 DB · 받는 폴더에 백업도 없음 → 아무것도 안 함 (백업이 있을 때는 아래에서)
assert not os.path.exists(main.DB)
main.OUT = lib
shutil.copyfile(real_db, main.DB)
main.repair_db()
assert not glob_broken(main.DB) if (glob_broken := lambda p: [f for f in os.listdir(os.path.dirname(p)) if ".broken-" in f]) else 0
assert main.q("SELECT COUNT(*) n FROM jobs")[0]["n"] > 3 and not main.events()
with open(main.DB, "r+b") as f:
    f.seek(0)
    f.write(b"\x00" * 8192)
main.repair_db()
assert len(glob_broken(main.DB)) >= 1 and main.q("SELECT 1 FROM jobs WHERE video_id='12345678'") and "되돌림" in main.events()[0]["msg"], main.events()
main.init_db()
with open(main.DB, "r+b") as f:
    f.write(b"\x00" * 8192)
no_backup, main.BACKUP_DIR, main.OUT = main.BACKUP_DIR, tempfile.mkdtemp(), tempfile.mkdtemp()
main.repair_db()  # 백업이 없으면 빈 목록으로 시작 (프로그램은 켜짐)
main.init_db()
assert main.q("SELECT COUNT(*) n FROM jobs")[0]["n"] == 0 and "빈 목록" in main.events()[0]["msg"]
# 설정 폴더를 통째로 지우고 새로 설치 (2.1.1): DB 가 없어도 받는 폴더에 자동 백업이 있으면 그것으로 시작
main.DB, main.BACKUP_DIR, main.OUT = real_db, tempfile.mkdtemp(), tempfile.mkdtemp()
assert main.backup_db() and os.listdir(os.path.join(main.OUT, ".chitube-backup"))
main.DB, main.BACKUP_DIR, main.EVENTS = os.path.join(tempfile.mkdtemp(), "새 폴더", "app.db"), tempfile.mkdtemp(), os.path.join(tempfile.mkdtemp(), "events.jsonl")
main.repair_db()
assert os.path.exists(main.DB) and main.q("SELECT 1 FROM jobs WHERE video_id='12345678'") and "받는 폴더의 자동 백업" in main.events()[0]["msg"], main.events()
main.repair_db()  # 멀쩡한 DB 는 그대로 (기록도 더 남기지 않음)
assert len(main.events()) == 1
main.DB, main.OUT, main.EVENTS = os.path.join(tempfile.mkdtemp(), "app.db"), tempfile.mkdtemp(), os.path.join(tempfile.mkdtemp(), "events.jsonl")
main.repair_db()  # 처음 설치 (DB 도 백업도 없음): 아무것도 안 함
assert not os.path.exists(main.DB) and not main.events()
# 끌 때의 백업: 오늘 것이 있어도 새로 씀 → 그 뒤 새로 설치하면 끄기 직전 목록으로 · 빈 목록의 백업은 건너뜀
main.DB, main.BACKUP_DIR, main.OUT = real_db, tempfile.mkdtemp(), tempfile.mkdtemp()
first = main.backup_db()
main.q("INSERT INTO jobs(video_id,url,title,status,opts) VALUES('afterbackup','https://www.youtube.com/watch?v=afterbackup','백업 뒤에 받은 영상','done','{}')")
assert first and main.backup_db() is None and main.backup_db(force=True) == first
side = os.path.join(main.OUT, ".chitube-backup")
assert os.listdir(side) == [os.path.basename(first)]  # 임시 파일이 남지 않음
empty_db = os.path.join(tempfile.mkdtemp(), "app.db")
main.DB = empty_db
main.init_db()
with gzip.open(os.path.join(side, "chitube-29991231.db.gz"), "wb") as f:  # 더 새 날짜의 빈 목록 백업 (새로 설치한 날 만들어진 것)
    f.write(open(empty_db, "rb").read())
main.DB, main.BACKUP_DIR, main.EVENTS = os.path.join(tempfile.mkdtemp(), "app.db"), tempfile.mkdtemp(), os.path.join(tempfile.mkdtemp(), "events.jsonl")
main.repair_db()
assert main.q("SELECT 1 FROM jobs WHERE video_id='afterbackup'") and os.path.basename(first) in main.events()[0]["msg"], main.events()
main.DB = real_db
main.q("DELETE FROM jobs WHERE video_id='afterbackup'")
main.DB, main.EVENTS, main.BACKUP_DIR, main.OUT = real_db, real_ev, no_backup, lib
# 구독과 끊긴 영상 잇기 (2.1.1): 채널 이름이 같은 구독에 — 같은 사이트 · 그 이름의 구독이 하나뿐일 때만 · 받은 영상만
for sid, u, nm in ((91, "https://www.youtube.com/@linkme", "이을 채널"), (92, "https://chzzk.naver.com/" + "9" * 32, "이을 채널"),
                   (93, "https://www.youtube.com/@dup1", "겹친 이름"), (94, "https://www.youtube.com/@dup2", "겹친 이름")):
    main.q("INSERT INTO subs(id, url, name) VALUES(?,?,?)", (sid, u, nm))
YT, CZ = "https://www.youtube.com/watch?v=", "https://chzzk.naver.com/video/"
for vid, u, st_, ch, fp, sid in (("linkvid0001", YT, "done", "이을 채널", None, None), ("77001", CZ, "done", "이을 채널", None, None), ("linkvid0003", YT, "done", "겹친 이름", None, None),
                                 ("linkvid0004", YT, "queued", "이을 채널", None, None), ("linkvid0005", YT, "done", "옛 이름", os.path.join(lib, "YouTube/이을 채널/Season 2026/2026-12-01 - 폴더로 [linkvid0005].mp4"), None),
                                 ("linkvid0006", YT, "done", "이을 채널", None, 5), ("linkvid0007", YT, "done", "모르는 채널", None, None)):
    main.q("INSERT INTO jobs(video_id,url,title,status,filepath,sub_id,meta,opts) VALUES(?,?,'잇기',?,?,?,?,'{}')", (vid, u + vid, st_, fp, sid, json.dumps({"channel": ch})))
subof = lambda vid: row(vid)["sub_id"]
assert main.link_subs() == 3 and main.link_subs() == 0
assert [subof(v) for v in ("linkvid0001", "77001", "linkvid0003", "linkvid0004", "linkvid0005", "linkvid0006", "linkvid0007")] == [91, 92, None, None, 91, 5, None]
assert main.tabs("91")["videos"] == 2  # 구독의 '영상 보기'에 나옴
# 폴더에서 읽은 숏츠 (2.1.1): 세로 · 3분 이하의 유튜브 영상은 숏츠로 — 새로 읽을 때도, 예전에 일반 영상으로 읽어 둔 것도
tall = os.path.join(lib, "YouTube/이을 채널/2026-12-02 - 세로 영상 [tallshort01].mp4")
os.makedirs(os.path.dirname(tall), exist_ok=True)
ff("-f", "lavfi", "-i", "testsrc2=size=180x320:rate=10", "-f", "lavfi", "-i", "sine", "-t", "3", *ENC, tall)
os.utime(tall, (old, old))
for vid, res_, dur, imp, u in (("oldshort001", "1080x1920", 59, 1, YT), ("oldwide0001", "1920x1080", 59, 1, YT), ("oldlong0001", "1080x1920", 600, 1, YT), ("oldmine0001", "1080x1920", 59, None, YT), ("77002", "1080x1920", 59, 1, CZ)):
    main.q("INSERT INTO jobs(video_id,url,title,status,kind,live,meta,opts) VALUES(?,?,'잇기','done','videos',0,?,'{}')", (vid, u + vid, json.dumps({"resolution": res_, "duration": dur, **({"imported": 1} if imp else {})})))
assert main.scan_library()["added"] == 1
assert [row(v)["kind"] for v in ("tallshort01", "oldshort001", "oldwide0001", "oldlong0001", "oldmine0001", "77002")] == ["shorts", "shorts", "videos", "videos", "videos", "videos"]
assert subof("tallshort01") == 91  # 읽어 들이면서 구독에도 이어짐 (폴더 이름)
main.q("DELETE FROM jobs WHERE title='잇기'"); main.q("DELETE FROM subs WHERE id IN (91,92,93,94)")
# ── 현황 요약: 어제 · 오늘 녹화 · 받은 영상 · 문제, 스스로 고친 일
main.EVENTS = os.path.join(tempfile.mkdtemp(), "events.jsonl")
main.event("guard", "멈춤 지킴이 시험")
day0 = main.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
sm0 = main.summary()["yesterday"]  # 자정 직후에 돌리면 앞 시험이 넣은 영상이 '어제'에 걸림 → 늘어난 만큼만 봄
for vid, live, st_, fin, meta in (("sumrec00001", 1, "done", day0 - 3600, {"duration": 7200, "size": 5e9, "rec": {"len": 7100, "wall": 7200, "holes": [[10, 40]]}}),
                                  ("sumrec00002", 1, "done", day0 - 7200, {"duration": 3600, "size": 2e9}),
                                  ("sumdl000001", 0, "done", day0 - 100, {"size": 1e9}), ("sumdl000002", 0, "done", day0 - 100, {"size": 1e9, "imported": 1}),
                                  ("sumerr00001", 0, "error", day0 - 100, {}), ("sumtoday001", 0, "done", day0 + 1, {"size": 3e9})):
    main.q("INSERT INTO jobs(video_id,url,title,status,live,finished,meta,opts) VALUES(?,'https://www.youtube.com/watch?v=x','t',?,?,?,?,'{}')", (vid, st_, live, fin, json.dumps(meta)))
sm = main.summary()
more = lambda k: {x: round(sm["yesterday"][k][x] - sm0[k][x], 3) for x in sm0[k]}
assert more("rec") == {"n": 2, "sec": 10800, "b": 7e9, "cut": 1, "warn": 0} and more("dl") == {"n": 1, "b": 1e9} and sm["yesterday"]["err"] - sm0["err"] == 1, (sm0, sm["yesterday"])
assert sm["today"]["dl"]["n"] >= 1 and sm["events"][0]["msg"] == "멈춤 지킴이 시험" and sm["backup"]["n"] == 7
main.q("DELETE FROM jobs WHERE video_id LIKE 'sum%'")
main.OUT = real_out
# ── 이어보기: 보던 곳을 기억 (처음 10초 안쪽은 안 적음), 끝까지 보면 '다 봄', 목록에서 지우면 같이 지움
main.q("INSERT INTO jobs(video_id,url,title,status,opts,meta) VALUES('watchvid001','https://www.youtube.com/watch?v=watchvid001','이어 볼 영상','done','{}',?)", (json.dumps({"duration": 3600}),))
wj = main.q("SELECT id FROM jobs WHERE video_id='watchvid001'")[0]["id"]
main.save_pos(wj, main.Pos(pos=5, dur=3600))
assert main.job(wj)["watch"] is None
main.save_pos(wj, main.Pos(pos=1234.5, dur=3600))
assert main.job(wj)["watch"] == {"pos": 1234.5, "dur": 3600, "seen": 0}
row_ = next(j for j in main.jobs(search="이어 볼 영상")["jobs"] if j["id"] == wj)
assert (row_["wpos"], row_["wseen"]) == (1234.5, 0)
main.save_pos(wj, main.Pos(pos=3575, dur=3600))  # 끝에서 30초 안 = 다 봄 → 다음엔 처음부터
assert main.job(wj)["watch"] == {"pos": 0, "dur": 3600, "seen": 1}
row_ = next(j for j in main.jobs(search="이어 볼 영상")["jobs"] if j["id"] == wj)
assert (row_["wpos"], row_["wseen"]) == (None, 1)
main.save_pos(wj, main.Pos(pos=600, dur=3600))  # 다시 보기 시작하면 이어보기로
assert main.job(wj)["watch"]["seen"] == 0 and fails(lambda: main.save_pos(wj, main.Pos(pos=float("nan"))), "잘못된 위치") and fails(lambda: main.save_pos(999999, main.Pos(pos=50)), "")
main.save_pos(wj, main.Pos(pos=20, dur=45))  # 짧은 영상: 반쯤 본 것은 다 본 게 아님, 마지막 10% 에 들어가야 다 봄
assert main.job(wj)["watch"]["seen"] == 0
main.save_pos(wj, main.Pos(pos=41, dur=45))
assert main.job(wj)["watch"]["seen"] == 1
# 손으로 바꾸기 (2.1.1): 시청 기록 지우기 / 다 본 것으로 표시
watching = lambda: wj in [j["id"] for j in main.jobs(status="done", view="watching")["jobs"]]
assert main.set_seen(wj, main.Seen(seen=False)) == {"watch": None} and main.job(wj)["watch"] is None
assert main.set_seen(wj, main.Seen(seen=False)) == {"watch": None}  # 기록이 없어도 그대로
assert main.set_seen(wj, main.Seen(seen=True)) == {"watch": {"pos": 0, "dur": 3600, "seen": 1}}  # 길이는 영상 정보의 것
row_ = next(j for j in main.jobs(search="이어 볼 영상")["jobs"] if j["id"] == wj)
assert (row_["wpos"], row_["wseen"]) == (None, 1) and not watching()
main.save_pos(wj, main.Pos(pos=600, dur=3600))  # 표시한 뒤 다시 보면 보던 중으로
assert watching() and main.set_seen(wj, main.Seen(seen=True))["watch"]["seen"] == 1 and not watching()  # 보던 영상을 다 본 것으로 → 이어서 보기에서 빠짐
main.save_pos(wj, main.Pos(pos=700, dur=3600))
assert watching() and main.set_seen(wj, main.Seen(seen=False)) == {"watch": None} and not watching()  # 보던 영상의 기록 지우기
assert fails(lambda: main.set_seen(999999, main.Seen(seen=True)), "") and os.path.exists(main.DB)
main.set_seen(wj, main.Seen(seen=True))  # 아래에서 영상을 지우면 이것도 같이 지워져야 함
main.delete_job(wj)
assert not main.q("SELECT 1 FROM watched WHERE video_id='watchvid001'")
# ── 녹화가 중간에 끊겨 보존된 방송도 채널 이름 · 날짜가 남음 (녹화를 시작할 때 먼저 적어 둠)
kout = tempfile.mkdtemp()
real_out4, main.OUT = main.OUT, kout
kpart = f"{kout}/Chzzk/끊긴 스트리머/2026-12-22 - 끊길 방송 [chzzk-live-7030].mp4.part"
os.makedirs(os.path.dirname(kpart))


class CutDL:
    def __init__(self, o): self.params = {"outtmpl": {"default": ""}}
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def extract_info(self, *a, **k): return {"title": "끊길 방송", "channel": "끊긴 스트리머", "upload_date": "20261222", "is_live": True}
    def prepare_filename(self, raw): return kpart[:-5]
    def add_post_processor(self, *a, **k): pass
    def process_ie_result(self, raw, download=True):
        ff(*SRC, "-t", "6", *ENC, "-muxrate", "3M", "-f", "mpegts", kpart)  # 2MB 쯤 녹화하다가 끊김
        raise main.yt_dlp.utils.DownloadError("ERROR: ffmpeg exited with code -9")


real_dl5, real_ln, real_chat = main.yt_dlp.YoutubeDL, main.live_now, main.chzzk_chat_live
main.yt_dlp.YoutubeDL, main.live_now, main.chzzk_chat_live = CutDL, (lambda job, **k: False), (lambda *a: None)
real_marks, main.live_marks = main.live_marks, lambda *a: None
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live) VALUES('chzzk-live-7030','https://chzzk.naver.com/live/" + "9" * 32 + "','끊길 방송','{}','downloading',1)")
cj = main.q("SELECT * FROM jobs WHERE video_id='chzzk-live-7030'")[0]
main.run_job(cj, main.job_settings(cj), threading.Event())
cr = main.q("SELECT status, filepath, meta FROM jobs WHERE video_id='chzzk-live-7030'")[0]
cm = json.loads(cr["meta"])
assert cr["status"] == "done" and cr["filepath"] == kpart[:-5] and not main.is_ts(cr["filepath"]), cr
assert (cm["channel"], cm["upload_date"]) == ("끊긴 스트리머", "20261222") and abs(cm["duration"] - 6) < 1 and "unsaved" not in cm, cm
main.yt_dlp.YoutubeDL, main.live_now, main.chzzk_chat_live, main.live_marks, main.OUT = real_dl5, real_ln, real_chat, real_marks, real_out4
main.REC_END.clear()
# ── 시작 확인(시작 스크립트가 부름) · yt-dlp 이전 버전으로 되돌려 고정 / 고정 풀기
main.selfcheck()
cfg, real_cfg, cur = tempfile.mkdtemp(), main.CONFIG, main.yt_dlp.version.__version__
main.CONFIG = cfg
assert main.ytdlp_state() == {"pin": None, "bad": None, "prev": None}
open(f"{cfg}/ytdlp_versions", "w").write(f"2026.01.01\n2026.02.02\n{cur}\n;rm\n")  # 버전 꼴이 아닌 줄은 무시
assert main.ytdlp_state()["prev"] == "2026.02.02"
real_apply, called = main.updates_apply, []
main.updates_apply = lambda after=False, now=False: called.append((after, now)) or {"restart": 1}
assert fails(lambda: main.ytdlp_pin(main.Pin(version="1.0; rm -rf /")), "버전 꼴") and not os.path.exists(f"{cfg}/ytdlp_pin")
assert main.ytdlp_pin(main.Pin(version="2026.02.02")) == {"restart": 1} and open(f"{cfg}/ytdlp_pin").read() == "2026.02.02\n"
open(f"{cfg}/ytdlp_bad", "w").write("2026.03.03\n")
assert main.ytdlp_state() == {"pin": "2026.02.02", "bad": "2026.03.03", "prev": "2026.02.02"}
main.ytdlp_pin(main.Pin(), now=True)
assert not os.path.exists(f"{cfg}/ytdlp_pin") and not os.path.exists(f"{cfg}/ytdlp_bad") and called == [(False, False), (False, True)]
# 녹화 중이면 고정을 적지 않고 409 (적어만 두면 다음에 저절로 다시 켜질 때 말없이 적용됨). '녹화가 끝나면'을 고르면 적음
main.q("INSERT INTO jobs(video_id,url,title,status,live,opts) VALUES('pinlive0001','https://chzzk.naver.com/live/" + "e" * 32 + "','녹화 중','downloading',1,'{}')")
assert fails(lambda: main.ytdlp_pin(main.Pin(version="2026.02.02")), "녹화 중") and not os.path.exists(f"{cfg}/ytdlp_pin") and len(called) == 2
assert main.ytdlp_pin(main.Pin(version="2026.02.02"), after=True) == {"restart": 1} and os.path.exists(f"{cfg}/ytdlp_pin") and called[-1] == (True, False)
main.q("DELETE FROM jobs WHERE video_id='pinlive0001'")
os.remove(f"{cfg}/ytdlp_pin")
main.updates_apply, main.CONFIG = real_apply, real_cfg
# ── 방송 제목 · 카테고리가 바뀐 곳 → 챕터. 녹화가 10초 넘게 빈 곳은 저장할 때 당겨 붙으니 그만큼 앞으로
assert main.wall_to_pos(100, []) == 100 and main.wall_to_pos(100, [[50, 5]]) == 100  # 짧게 빈 곳은 그대로 남음
assert main.wall_to_pos(100, [[50, 30]]) == 70 and main.wall_to_pos(60, [[50, 30]]) == 50  # 빈 곳 안이면 빈 곳이 시작한 자리
assert main.wall_to_pos(200, [[50, 30], [100, 20]]) == 150 and main.wall_to_pos(40, [[50, 30]]) == 40
cj = {"video_id": "chzzk-live-7010", "started": 1000}
assert main.chapters_of(cj, []) == []
os.makedirs(main.EXTRA, exist_ok=True)
json.dump([{"t": 1003, "cat": "Just Chatting", "title": "오늘 방송"}, {"t": 1300, "cat": "Just Chatting", "title": "오늘 방송"},
           {"t": 2000, "cat": "마인크래프트", "title": "오늘 방송"}, {"t": 5000, "cat": "마인크래프트", "title": "제목 = 바꿈; #1"}],
          open(main.extra("chzzk-live-7010", "marks.json"), "w"))
ch = main.chapters_of(cj, [[500, 100]])
assert ch == [{"t": 0, "title": "Just Chatting · 오늘 방송"}, {"t": 900, "title": "마인크래프트 · 오늘 방송"}, {"t": 3900, "title": "마인크래프트 · 제목 = 바꿈; #1"}], ch
assert main.chapter_meta({"chapters": 1}, ch[:1]) == {"live_title": "Just Chatting · 오늘 방송"} and main.chapter_meta({}, ch)["chapters"] == ch
assert "title=마인크래프트 · 제목 \\= 바꿈\\; \\#1" in main.ffmeta(ch, 6000) and "START=900000" in main.ffmeta(ch, 6000) and "END=6000000" in main.ffmeta(ch, 6000)
csrc = f"{d}/챕터 [chzzk-live-7010].mp4"
ff(*SRC, "-t", "8", *ENC, "-f", "mpegts", csrc)
main.remux(csrc, 8, -1, None, 0, [{"t": 0, "title": "처음"}, {"t": 3, "title": "게임 = 바꿈"}])
got = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_chapters", "-of", "json", csrc], capture_output=True, text=True).stdout)["chapters"]
assert [(round(float(c["start_time"])), c["tags"]["title"]) for c in got] == [(0, "처음"), (3, "게임 = 바꿈")], got
assert not os.path.exists(f"{d}/챕터 [chzzk-live-7010].saving.chapters")
# 조각을 합치면 챕터 · 녹화 성적표도 이어 붙임 (조각 사이 녹화하지 못한 시간은 빈 곳으로)
q1, q2 = f"{d}/이음 [chzzk-live-7020].mp4", f"{d}/이음 [chzzk-live-7020-p2].mp4"
for p in (q1, q2):
    ff(*SRC, "-t", "6", *ENC, p)
for vid, p, started, cut, meta in (("chzzk-live-7020", q1, 1000, 1010, {"live_title": "잡담", "rec": {"len": 6, "wall": 6, "holes": [[2, 1]]}}),
                                   ("chzzk-live-7020-p2", q2, 1050, None, {"chapters": [{"t": 0, "title": "잡담"}, {"t": 4, "title": "게임"}], "rec": {"len": 6, "wall": 6, "holes": []}})):
    main.q("INSERT INTO jobs(video_id,url,title,opts,live,status,filepath,meta,started,cut) VALUES(?,'u','이을 방송','{}',1,'done',?,?,?,?)", (vid, p, json.dumps(meta), started, cut))
real_rm, main.rm = main.rm, lambda f: False  # 합친 뒤 조각 파일을 못 지움 (잠김 · 권한)
main.merge_parts(main.q("SELECT id FROM jobs WHERE video_id='chzzk-live-7020'")[0]["id"])
main.rm = real_rm
left = main.q("SELECT kept, path FROM removed WHERE video_id='chzzk-live-7020-p2'")
assert left == [{"kept": 1, "path": q2}] and os.path.exists(q2) and not main.q("SELECT 1 FROM jobs WHERE video_id='chzzk-live-7020-p2'"), left
mm = meta_of("chzzk-live-7020")
assert mm["chapters"] == [{"t": 0, "title": "잡담"}, {"t": 10, "title": "게임"}] and mm["merged"] == 2, mm
assert mm["rec"]["holes"] == [[2, 1], [6.0, 44.0]] and mm["rec"]["len"] == 12 and mm["rec"]["wall"] == 56, mm["rec"]  # 1006 에 끝나고 1050 에 다시 시작 → 44초 비었음
got = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_chapters", "-of", "json", q1], capture_output=True, text=True).stdout)["chapters"]
assert [(round(float(c["start_time"])), c["tags"]["title"]) for c in got] == [(0, "잡담"), (10, "게임")], got
# ── 시험 녹화: 구독하지 않은 · 성인 인증이 필요 없는 방송을 고름, 끝나면 시험 폴더(.selftest)만 지움
real_api = main.chzzk_api
main.q("INSERT INTO subs(url, name) VALUES('https://chzzk.naver.com/" + "a" * 32 + "', '구독 중')")
main.chzzk_api = lambda path: {"data": [{"channel": {"channelId": "a" * 32, "channelName": "구독 중"}}, {"adult": True, "channel": {"channelId": "b" * 32, "channelName": "성인"}},
                                         {"channel": {"channelId": "c" * 32, "channelName": "고를 방송"}}]}
assert main.selftest_pick() == ("c" * 32, "고를 방송")
main.chzzk_api = lambda path: {"data": []}
assert fails(main.selftest_pick, "찾지 못했습니다")
main.chzzk_api = real_api
real_out2, main.OUT = main.OUT, tempfile.mkdtemp()
os.makedirs(f"{main.OUT}/Chzzk/.selftest/채널")
open(f"{main.OUT}/Chzzk/.selftest/채널/시험 [selftest-1].mp4", "w").close()
open(f"{main.OUT}/Chzzk/남길 파일.mp4", "w").close()
for vid, folder in (("selftest-1", "Chzzk/.selftest"), ("selftest-2", "Chzzk")):  # 폴더 이름이 .selftest 가 아니면 폴더는 건드리지 않음
    main.q("INSERT INTO jobs(video_id,url,title,opts,live) VALUES(?,'u','시험','{}',1)", (vid,))
    main.q("UPDATE jobs SET opts=? WHERE video_id=?", (json.dumps({"folder": folder}), vid))
    main.selftest_clean(main.q("SELECT id, video_id, opts FROM jobs WHERE video_id=?", (vid,))[0])
assert not os.path.exists(f"{main.OUT}/Chzzk/.selftest") and os.path.exists(f"{main.OUT}/Chzzk/남길 파일.mp4") and not main.q("SELECT 1 FROM jobs WHERE video_id LIKE 'selftest-%'")
main.q("INSERT INTO jobs(video_id,url,title,opts,live,status) VALUES('chzzk-live-busy1','https://chzzk.naver.com/live/" + "f" * 32 + "','진짜 녹화','{}',1,'queued')")
main.q("INSERT OR REPLACE INTO settings(key, value) VALUES('chzzk_live_concurrency', '1')")
assert fails(main.selftest_start, "자리가 다 차")  # 진짜 녹화의 자리를 시험이 차지하지 않음
main.q("DELETE FROM jobs WHERE video_id='chzzk-live-busy1'")
main.q("DELETE FROM settings WHERE key='chzzk_live_concurrency'")
assert main.SELFTEST_LOCK.acquire(blocking=False)
assert fails(main.selftest_start, "이미 시험") and not main.q("SELECT 1 FROM jobs WHERE video_id LIKE 'selftest-%'")  # 두 번 눌러도 하나만
main.SELFTEST_LOCK.release()
real_pick, real_clean, real_sl2, at_clean = main.selftest_pick, main.selftest_clean, main.time.sleep, []
main.selftest_pick = lambda: ("9" * 32, "시험 채널")
main.selftest_clean = lambda j: at_clean.append(j["status"]) or real_clean(j)


def give_up(sec):
    raise RuntimeError("기다리다 그만둠")


main.time.sleep = give_up
main.selftest()
main.time.sleep = real_sl2
# 대기 중인 시험 작업은 대기열에서 먼저 빼고(cancelled) 지움 — 그냥 지우면 그사이 녹화 스레드가 가져가 지워진 작업을 녹화할 수 있음
assert at_clean == ["cancelled"] and main.SELFTEST["state"] == "fail" and "그만둠" in main.SELFTEST["msg"] and "done" in main.SELFTEST, (at_clean, main.SELFTEST)
assert not main.q("SELECT 1 FROM jobs WHERE video_id LIKE 'selftest-%'") and not os.path.exists(f"{main.OUT}/Chzzk/.selftest")
main.selftest_pick, main.selftest_clean = real_pick, real_clean
main.OUT = real_out2
# ── 발표곡: 노래로 보는 영상 · 찾을 이름 · 구독 주소
song = lambda title, d=200: main.is_song({"title": title, "duration": d})
assert song("【cover】좋은 날 / 아무개") and song("아무개 - 새 노래 M/V", 240) and song("Official Audio", None) and song("곡 (feat. 아무개)") and song("歌ってみた")
assert not song("커버곡 연습 방송 다시보기", 7200) and not song("MV Teaser", 28) and not song("오늘의 잡담") and not song("movie night")
assert main.music_names({"name": "아무개 Amugae Ch. [공식]"}) == ["아무개 Amugae", "아무개", "Amugae"], main.music_names({"name": "아무개 Amugae Ch. [공식]"})
assert main.music_names({"name": "채널 이름", "music_names": "IU, 아이유 ,"}) == ["IU", "아이유"] and main.music_names({"name": "AB 공식"}) == []
assert main.names_in("【COVER】 좋은 날 - 아 무 개 x 다른이", ["없는 이름", "아무개"]) and not main.names_in("좋은 날 cover", ["아무개"])
yb = "https://www.youtube.com/@singer"
assert main.sub_urls({"url": yb, "kinds": "videos,music"}) == [yb + "/videos"] and main.sub_urls({"url": yb, "kinds": "music"}) == []
assert main.channel_base(yb + "/releases") == yb
assert len(main.sub_urls({"url": "https://chzzk.naver.com/" + "f" * 32, "kinds": "videos,streams,music"})) == 2
assert main.bad_setting("music_folder", "../x") and not main.bad_setting("music_folder", "Music")
rs = main.restore_sub({"url": yb, "kinds": "videos,music", "music_names": "가수 이름"})
assert len(rs) == len(main.SUB_COLS) and rs[-1] == "가수 이름" and rs[6] == "videos,music"
# 발표곡도 받는 구독: 채널에 올라온 노래 영상은 '노래'로 넣고 노래 폴더에 따로 받음
main.q("INSERT INTO subs(id, url, name, kinds, folder) VALUES(301, ?, '가수 Singer', 'videos,music', '가수 폴더')", (yb,))
main.q("INSERT INTO subs(id, url, name, kinds) VALUES(302, 'https://www.youtube.com/@friend', '친구 채널', 'videos')")
vids = [{"id": "songvideo01", "url": "u1", "title": "【cover】 어떤 곡", "duration": 200}, {"id": "talkvideo01", "url": "u2", "title": "오늘의 잡담", "duration": 200}]
assert main.add_entries([dict(v) for v in vids], "videos", 301) == 2 and main.add_entries([dict(vids[0]) | {"id": "songvideo02"}], "videos", 302) == 1
kind = lambda vid: main.q("SELECT kind FROM jobs WHERE video_id=?", (vid,))[0]["kind"]
assert (kind("songvideo01"), kind("talkvideo01"), kind("songvideo02")) == ("videos", "videos", "videos")
songcol = lambda vid: main.q("SELECT song FROM jobs WHERE video_id=?", (vid,))[0]["song"]
assert (songcol("songvideo01"), songcol("talkvideo01"), songcol("songvideo02")) == ("", None, None)  # 2.4.0: 노래는 채널 폴더에 + 노래 폴더에 하나 더
js = lambda vid: main.job_settings(main.q("SELECT * FROM jobs WHERE video_id=?", (vid,))[0])["folder"]
assert js("songvideo01") == "가수 폴더" and js("talkvideo01") == "가수 폴더"
with main.yt_dlp.YoutubeDL({"outtmpl": {"default": main.outtmpl("", False, True)}, "quiet": True}) as y:  # 노래 파일 이름: 가수/날짜 - 곡 [ID]
    mname = y.prepare_filename({"id": "abcdefghijk", "ext": "mp4", "upload_date": "20261201", "fname_channel": "가수", "fname_title": "곡"})
assert mname == "가수/2026-12-01 - 곡 [abcdefghijk].mp4" and main.LIB_RE.search(os.path.basename(mname))
assert [j["video_id"] for j in main.jobs(platform="music")["jobs"]] == ["songvideo01"]
# 발표곡 찾기: 발표곡 탭의 앨범(한 번만 펼침) + 이름으로 찾은 참여곡(제목에 이름 · 노래 낱말, 인증 채널이거나 내가 구독한 채널이 올린 것만)
asked = []
track = lambda i, title, d=200, **k: {"id": i, "url": f"https://www.youtube.com/watch?v={i}", "title": title, "duration": d} | k


class MusicDL:
    def __init__(self, o): pass
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def extract_info(self, url, download=False):
        asked.append(url)
        if url.endswith("/releases"):
            return {"entries": [{"id": "OLAKalbum1", "url": "https://www.youtube.com/playlist?list=OLAKalbum1", "title": "첫 앨범"}, track("single00001", "싱글 곡")]}
        if "list=OLAKalbum1" in url:
            return {"entries": [track("albumtrack1", "수록곡 하나"), track("albumtrack2", "수록곡 둘"), track("albumlong01", "앨범 전체 듣기", 7200)]}
        if url.startswith("ytsearch15:") and url.endswith("cover"):
            return {"entries": [track("collab00001", "【cover】 합작 곡 / 친구 x 가수", channel="큰 채널", channel_is_verified=True),
                                track("fanclip0001", "가수 cover 모음 [팬 편집]", channel="팬 채널"),
                                track("othername01", "전혀 다른 사람 cover", channel="큰 채널", channel_is_verified=True),
                                track("friendsong1", "Singer x 친구 - 합작 cover", channel="친구 채널"),
                                track("teaser00001", "가수 cover teaser", 20, channel="큰 채널", channel_is_verified=True)]}
        return {"entries": []}


real_dl, real_sleep, main.yt_dlp.YoutubeDL, main.time.sleep = main.yt_dlp.YoutubeDL, main.time.sleep, MusicDL, lambda x: None
s301 = main.q("SELECT * FROM subs WHERE id=301")[0]
assert main.music_check(s301, main.settings()) == 5, [r["video_id"] for r in main.q("SELECT video_id FROM jobs WHERE kind='music'")]
got = {r["video_id"]: json.loads(r["opts"]) for r in main.q("SELECT video_id, opts FROM jobs WHERE (kind='music' OR song IS NOT NULL) AND sub_id=301")}
assert set(got) == {"songvideo01", "single00001", "albumtrack1", "albumtrack2", "collab00001", "friendsong1"}, set(got)
assert got["collab00001"] == {"check_music": 1} and got["albumtrack1"] == {} and main.q("SELECT 1 FROM seen WHERE key='album:OLAKalbum1'")
assert yb + "/videos" in asked and main.q("SELECT 1 FROM seen WHERE key='songs2:301'")  # 처음 한 번은 채널의 영상 전체에서 옛 노래까지 (2.3.2)
asked.clear()
assert main.music_check(s301, main.settings()) == 0 and yb + "/videos" not in asked and not any("list=OLAKalbum1" in u for u in asked)  # 본 앨범은 다시 펼치지 않음
s303 = {"id": 303, "url": "https://www.youtube.com/@only", "name": "노래만", "kinds": "music"}
main.q("INSERT INTO subs(id, url, name, kinds) VALUES(303, 'https://www.youtube.com/@only', '노래만', 'music')")
asked.clear()
main.music_check(s303, main.settings())
assert "https://www.youtube.com/@only/videos" in asked
# 발표곡 찾기는 구독 확인과 따로 돎 (오래 걸려도 생방송 시작을 알아채는 구독 확인이 서 있지 않게): 켠 구독을 하루에 한 번씩 · '지금 확인'을 누르면 다시
calls, real_mc = [], main.music_check
main.music_check = lambda sub, s: calls.append(sub["id"]) or 2
main.q("UPDATE subs SET music_at=0")
assert main.music_due() == 2 and sorted(calls) == [301, 303]  # 발표곡을 안 켠 구독(302)은 찾지 않음
assert main.music_due() == 0 and len(calls) == 2
main.MUSIC_WAKE.clear()
main.check_now(301)
assert main.MUSIC_WAKE.is_set() and main.music_due() == 1 and calls[-1] == 301
main.check_now(301)
main.STATE["paused_until"] = time.time() + 600  # 유튜브가 막는 중이면 쉼
assert main.music_due() == 0 and len(calls) == 3
main.STATE["paused_until"] = 0
main.music_check = lambda sub, s: 1 / 0  # 한 구독에서 실패해도 다음 구독으로 · 실패한 구독도 하루 뒤에 다시
main.q("UPDATE subs SET music_at=0")
assert main.music_due() == 2 and main.music_due() == 0
main.music_check = real_mc
# 한 시간마다 하는 뒷정리도 따로 돎: 하나가 실패해도 나머지는 하고, 끝나면 다음 차례를 받게 표시를 내림
real3, ran = (main.backup_db, main.scan_library, main.retry_unsaved), []
main.backup_db, main.scan_library, main.retry_unsaved = (lambda: 1 / 0), (lambda: ran.append("scan")), (lambda: ran.append("tidy"))
main.STATE["hourly_on"] = True
main.hourly()
assert ran == ["scan", "tidy"] and main.STATE["hourly_on"] is False
main.backup_db, main.scan_library, main.retry_unsaved = real3
# 이름으로 찾은 영상은 받기 직전에 유튜브 분류를 봄: 음악이 아니면 받지 않고 다시 찾지도 않음
msrc = f"{d}/노래 [collab00001].mp4"
ff(*SRC, "-t", "2", *ENC, msrc)
cat = {}


class SongDL:
    def __init__(self, o): self.params = {"outtmpl": {"default": ""}}
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def extract_info(self, *a, **k): return {"title": "합작 곡", "upload_date": "20261201", "categories": cat["v"]}
    def prepare_filename(self, raw):
        cat["channel"] = raw.get("fname_channel")
        return msrc
    def add_post_processor(self, *a, **k): pass
    def process_ie_result(self, raw, download=True): return {"title": "합작 곡", "requested_downloads": [{"filepath": msrc}], "duration": 2}


main.yt_dlp.YoutubeDL = SongDL
for vid, cats, want in (("friendsong1", ["Entertainment"], None), ("collab00001", ["Music"], "done")):
    cat["v"] = cats
    main.q("UPDATE jobs SET status='downloading' WHERE video_id=?", (vid,))
    mj = main.q("SELECT * FROM jobs WHERE video_id=?", (vid,))[0]
    main.run_job(mj, main.job_settings(mj), threading.Event())
    assert (main.q("SELECT status FROM jobs WHERE video_id=?", (vid,)) or [{"status": None}])[0]["status"] == want, vid
assert main.q("SELECT 1 FROM removed WHERE video_id='friendsong1'") and cat["channel"] == "가수 Singer"  # 폴더는 구독한 가수 이름
main.yt_dlp.YoutubeDL, main.time.sleep = real_dl, real_sleep
# 노래 폴더에 넣어 둔 영상은 '노래'로 읽음
mlib = tempfile.mkdtemp()
real_out3, main.OUT = main.OUT, mlib
os.makedirs(f"{mlib}/Music/가수")
ff(*SRC, "-t", "2", *ENC, f"{mlib}/Music/가수/2026-12-01 - 넣어 둔 곡 [musicfile01].mp4")
os.utime(f"{mlib}/Music/가수/2026-12-01 - 넣어 둔 곡 [musicfile01].mp4", (time.time() - 3600,) * 2)
assert main.scan_library()["added"] == 1 and kind("musicfile01") == "music"
main.OUT = real_out3
# ── 멈춤 지킴이: 한 번 응답한 뒤 5분(녹화 중 30분) 내내 응답이 없을 때만 끝냄. 켜지는 중(아직 한 번도 응답 없음)엔 기다림
import guard, http.server
web = {"code": 200}


class Health(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(web["code"])
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(("127.0.0.1", 0), Health)
threading.Thread(target=srv.serve_forever, daemon=True).start()
guard.URL = f"http://127.0.0.1:{srv.server_port}/api/health"
assert guard.alive()
web["code"] = 500
assert guard.alive()  # 오류 응답이라도 답을 하면 살아 있는 것 — 통째로 멈춘 것만 다시 켬 (멀쩡한 치튜브를 끝내는 쪽이 더 나쁨)
guard.URL = "http://127.0.0.1:9/api/health"  # 아무도 없는 포트
assert not guard.alive(2)
srv.shutdown()
assert guard.should_restart(300, False) and not guard.should_restart(299, False) and guard.should_restart(1800, True) and not guard.should_restart(1799, True)
fp = tempfile.mkdtemp()
for pid, cmd in ((10, b"ffmpeg\0-i\0u\0/d/a [v].mp4.part\0"), (11, b"ffmpeg\0-i\0x.mp4\0y.saving.mp4\0"), (12, b"python\0x.part\0")):
    os.makedirs(f"{fp}/{pid}")
    open(f"{fp}/{pid}/cmdline", "wb").write(cmd)
assert guard.recording(fp)
os.remove(f"{fp}/10/cmdline")
assert not guard.recording(fp)
guard.EVENTS = os.path.join(tempfile.mkdtemp(), "events.jsonl")
clock = [0]
tick = lambda s: clock.__setitem__(0, clock[0] + s)
for rec_on, answers, want_at in ((False, [True, True] + [False] * 50, 30 + 30 + 300), (True, [True] + [False] * 100, 30 + 1800)):
    victim, clock[0], seq = subprocess.Popen(["sleep", "300"]), 0, iter(answers)
    guard.alive, guard.recording = (lambda: next(seq)), (lambda: rec_on)
    assert guard.watch(victim.pid, tick, lambda: clock[0]) is True and victim.wait() in (-15, -9)
    assert want_at <= clock[0] <= want_at + 30, (clock[0], want_at)  # 마지막 응답 뒤 정한 시간이 지나서야
assert "응답이 없어 다시 켬" in open(guard.EVENTS, encoding="utf-8").read()
victim, n = subprocess.Popen(["sleep", "300"]), [0]
guard.alive = lambda: False  # 켜지는 중: 한 번도 응답한 적 없음 → 아무리 오래 걸려도 끝내지 않음


def slow_start(s):
    n[0] += 1
    if n[0] == 500:  # (시험을 끝내려고 밖에서 끝냄)
        victim.kill()
        victim.wait()


assert guard.watch(victim.pid, slow_start, lambda: n[0] * 30) is False and victim.returncode == -9
# ── 녹화가 끝난 뒤 끝부분까지 마저 읽음: 3초마다 읽는 사이에 방송이 끝나면 마지막 몇 초가 성적표에서 빠졌음
tl = f"{d}/tail [x].mp4.part"
open(tl, "wb").write(whole[:len(whole) // 2 // 188 * 188])
st = {}
main.ts_follow(tl, st)
open(tl, "wb").write(whole)  # 마지막으로 본 뒤에 더 쓰이고
os.replace(tl, tl[:-5])  # 녹화가 끝나 파일 이름이 바뀜
main.rec_tail(tl[:-5], st)
assert (st["media"], st["holes"], st["off"]) == (one["media"], one["holes"], len(whole)), st
busy = {"busy": True}  # 지켜보던 스레드가 아직 안 끝났으면 손대지 않음 (둘이 같이 읽으면 같은 곳을 두 번 셈)
main.rec_tail(tl[:-5], busy)
assert busy == {"busy": True}
main.rec_tail("/없는/파일", st)  # 못 읽어도 조용히 넘어감 (녹화 저장은 그대로 가야 함)
main.rec_tail(tl[:-5], None)
# ── 녹화가 끝나면 녹화 스레드부터 풀어 줌: 저장(mp4 로 옮겨 담기)은 몇 시간 녹화면 몇 분이 걸림 → 그동안 방송이 이어지거나 다시 켜지면 바로 녹화.
# 예전엔 저장이 끝나야 이어서 녹화해서 그 몇 분을 녹화하지 못했음. ① 방송 조각 목록이 끝나서 끝난 녹화 ② 중간에 끊긴 녹화
assert not main.q("SELECT video_id FROM jobs WHERE live=1 AND status IN ('queued','downloading')")
eout = tempfile.mkdtemp()
real_out6, main.OUT, URL8, CID8 = main.OUT, eout, "https://chzzk.naver.com/live/" + "8" * 32, "8" * 32
efile = f"{eout}/Chzzk/끊긴 스트리머/2026-12-22 - 이을 방송 [chzzk-live-8100].mp4"
os.makedirs(os.path.dirname(efile))
gate, order, real_remux = threading.Event(), [], main.remux


def slow_remux(*a, **k):  # 저장이 오래 걸리는 큰 녹화
    order.append("저장 시작")
    assert gate.wait(30)
    order.append("저장 끝")
    return real_remux(*a, **k)


class EndDL(CutDL):
    def prepare_filename(self, raw): return efile
    def process_ie_result(self, raw, download=True):
        ff(*SRC, "-t", "6", *ENC, "-muxrate", "3M", "-f", "mpegts", efile)
        return {"title": "이을 방송", "requested_downloads": [{"filepath": efile}]}


class StopDL(CutDL):
    def prepare_filename(self, raw): return efile.replace("8100", "8200")
    def process_ie_result(self, raw, download=True):
        ff(*SRC, "-t", "6", *ENC, "-muxrate", "3M", "-f", "mpegts", efile.replace("8100", "8200") + ".part")
        raise main.yt_dlp.utils.DownloadError("ERROR: ffmpeg exited with code -9")


real_dl6, real_ln6, real_chat6, real_marks6 = main.yt_dlp.YoutubeDL, main.live_now, main.chzzk_chat_live, main.live_marks
main.live_now, main.chzzk_chat_live, main.live_marks, main.remux = (lambda job, **k: True), (lambda *a: None), (lambda *a: None), slow_remux
for vid, DL in (("chzzk-live-8100", EndDL), ("chzzk-live-8200", StopDL)):
    main.yt_dlp.YoutubeDL = DL
    gate.clear()
    order.clear()
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,kind) VALUES(?,?,'이을 방송','{}','downloading',1,'streams')", (vid, URL8))
    ej = main.q("SELECT * FROM jobs WHERE video_id=?", (vid,))[0]
    dl = threading.Event()
    th = threading.Thread(target=main.job_thread, args=(ej, main.job_settings(ej), dl), daemon=True)
    th.start()
    assert dl.wait(40), (vid, "녹화가 끝났는데 녹화 스레드를 풀어 주지 않음", order)
    assert "저장 끝" not in order and main.job_col(ej["id"], "status") == "downloading" and ej["id"] in main.REC_OVER, (vid, order)
    # 저장하기 전에 녹화 파일의 경로부터 적어 둠 — 그사이 다시 켜져도 이 파일을 찾아 이어 감 (못 찾으면 처음부터 다시 녹화로 돌아가 같은 방송을 둘이 녹화했음)
    assert main.job_col(ej["id"], "filepath") == (efile if DL is EndDL else efile.replace("8100", "8200")), (vid, main.job_col(ej["id"], "filepath"))
    main.REC_END.clear()
    assert not main.recording(CID8)  # 저장 중인 녹화는 '이 채널 녹화 중'이 아님 → 방송이 새로 켜지면 바로 녹화
    main.continue_live(ej)  # 풀려난 녹화 스레드가 하는 일: 방송이 이어지고 있으면 다음 조각을 대기열에
    nxt = main.q("SELECT * FROM jobs WHERE video_id=?", (vid + "-p2",))
    assert nxt and nxt[0]["status"] == "queued" and main.job_col(ej["id"], "cut") and main.recording(CID8), (vid, nxt)
    got = main.claim(1, 1, 1)  # 동시 녹화가 1개뿐이어도: 저장 중인 녹화는 녹화 자리를 차지하지 않음
    assert got and got["video_id"] == vid + "-p2" and "저장 끝" not in order, (vid, got)
    p2 = efile.replace("8100]", vid[-4:] + "-p2]")
    ff(*SRC, "-t", "3", *ENC, p2)
    main.q("UPDATE jobs SET status='done', filepath=?, meta='{}' WHERE id=?", (p2, got["id"]))  # 이어 녹화한 조각이 먼저 끝남 (앞 조각은 아직 저장 중)
    main.live_ended(got)
    assert ej["id"] in main.MERGE_AFTER and main.q("SELECT 1 FROM jobs WHERE video_id=?", (vid + "-p2",))  # 합치기는 앞 조각의 저장이 끝난 뒤로
    said, real_log9 = [], main.log
    main.log = lambda m: said.append(m) or real_log9(m)
    main.merge_when_saved(got)  # 뒤 조각의 저장이 먼저 끝났을 때: 앞 조각이 아직 저장 중이면 조용히 넘김 ('합치기 안 함' 기록을 남기지 않음)
    main.log = real_log9
    assert not said and ej["id"] in main.MERGE_AFTER, said
    gate.set()
    th.join(60)
    er = main.q("SELECT status, filepath, meta, error FROM jobs WHERE id=?", (ej["id"],))[0]
    em = json.loads(er["meta"])
    assert not th.is_alive() and ej["id"] not in main.REC_OVER and ej["id"] not in main.MERGE_AFTER
    assert er["status"] == "done" and not main.is_ts(er["filepath"]) and em.get("merged") == 2 and abs(em["duration"] - 9) < 1.5 and "unsaved" not in em, (vid, er)
    assert abs(em["rec"]["len"] - 9) < 1.5 and not main.q("SELECT 1 FROM jobs WHERE video_id=?", (vid + "-p2",)), (vid, em)  # 끝부분까지 읽은 길이 + 합쳐진 조각은 목록에서 빠짐
# 방송이 끝난 걸 확인하면 '방금 녹화가 끝남' 표시도 지움 → 방송이 새로 켜지면 1분을 기다리지 않고 바로 녹화
main.live_now = lambda job, **k: False
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,kind) VALUES('chzzk-live-8300',?,'끝난 방송','{}','done',1,'streams')", (URL8,))
main.REC_END[URL8] = time.time()
assert main.recording(CID8)
main.continue_live(main.q("SELECT * FROM jobs WHERE video_id='chzzk-live-8300'")[0])
assert URL8 not in main.REC_END and not main.recording(CID8) and not main.q("SELECT 1 FROM jobs WHERE video_id='chzzk-live-8300-p2'")
main.yt_dlp.YoutubeDL, main.live_now, main.chzzk_chat_live, main.live_marks, main.remux, main.OUT = real_dl6, real_ln6, real_chat6, real_marks6, real_remux, real_out6
# ── 인터넷이 잠깐 끊겨 녹화가 끝났을 때: '방송이 아직 켜져 있나' 확인도 같이 실패함 → 그걸 '방송 끝'으로 보지 않고 될 때까지 다시 확인.
# 예전엔 세 번(10초쯤) 실패하면 끝난 것으로 봐서, 인터넷이 돌아와도 그 방송의 나머지를 영영 녹화하지 않았음 (같은 방송은 이미 목록에 있어 방송 감시도 새로 만들지 않음)
real_cl, real_sl7, fail = main.chzzk_live, main.time.sleep, []
naps = []
main.time.sleep = naps.append


def flaky(cid):  # 처음 n 번은 인터넷이 끊겨 있음
    if len(fail) < flaky.n:
        fail.append(1)
        raise OSError("[Errno 101] Network is unreachable")
    return flaky.live


lj = {"id": 1, "url": URL8, "title": "끊긴 방송"}
main.chzzk_live, flaky.n, flaky.live = flaky, 8, [{"id": "x"}]
assert main.live_now(lj) is None and len(fail) == 3  # 기다리라고 하지 않으면 예전처럼 세 번까지만 → '모름' (켜져 있다고도 끝났다고도 하지 않음)
fail.clear()
main.REC_END.clear()
assert main.live_now(lj, patient=600) is True and len(fail) == 8  # 여덟 번 실패한 뒤 인터넷이 돌아옴 → 방송 중
assert main.recording(CID8)  # 기다리는 동안은 '이어서 녹화할 참' → 방송 감시가 같은 방송을 새 녹화로 또 만들지 않음
fail.clear()
flaky.live = []
assert main.live_now(lj, patient=600) is False and len(fail) == 8  # 돌아와 보니 방송이 끝나 있음
fail.clear()
flaky.n = 10 ** 9
real_time, clock = main.time.time, [1000.0]
main.time.time = lambda: clock.__setitem__(0, clock[0] + 20) or clock[0]  # 시계를 빨리 돌림
assert main.live_now(lj, patient=600) is None and 5 < len(fail) < 40, len(fail)  # 끝내 안 되면 정한 시간만큼만 기다리고 그만둠 (시계가 한 번 볼 때마다 20초씩 감)
main.time.time = real_time
# 풀려난 녹화 스레드(continue_live)는 기다리는 쪽: 인터넷이 돌아오면 이어서 녹화
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,kind) VALUES('chzzk-live-8400',?,'끊긴 방송','{}','done',1,'streams')", (URL8,))
fail.clear()
flaky.n, flaky.live = 6, [{"id": "x"}]
main.continue_live(main.q("SELECT * FROM jobs WHERE video_id='chzzk-live-8400'")[0])
assert len(fail) == 6 and main.q("SELECT status FROM jobs WHERE video_id='chzzk-live-8400-p2'") == [{"status": "queued"}]
main.q("DELETE FROM jobs WHERE video_id LIKE 'chzzk-live-8400%'")


class BotDL:  # 유튜브가 막는 중 (until 번째까지): 계속 물으면 더 막힘 → 10분에 한 번씩만 다시 확인
    until = 10 ** 9
    def __init__(self, o): pass
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def extract_info(self, *a, **k):
        fail.append(1)
        if len(fail) <= BotDL.until:
            raise main.yt_dlp.utils.DownloadError("Sign in to confirm you're not a bot")
        return {"live_status": "is_live"}


class NetDL(BotDL):  # 유튜브에 닿지 않음(일시적) → 기다림
    def extract_info(self, *a, **k):
        fail.append(1)
        if len(fail) < 6:
            raise main.yt_dlp.utils.DownloadError("<urlopen error [Errno -3] Temporary failure in name resolution>")
        return {"live_status": "is_live"}


real_dl7, yj = main.yt_dlp.YoutubeDL, {"id": 2, "url": "https://www.youtube.com/watch?v=ytlive00002", "title": "유튜브 생방"}
fail.clear()
del naps[:]
main.yt_dlp.YoutubeDL = BotDL
assert main.live_now(yj) is None and len(fail) == 3 and 600 not in naps  # 기다리라고 하지 않으면 세 번까지만
fail.clear()
BotDL.until = 4
assert main.live_now(yj, patient=3600) is True and len(fail) == 5 and naps.count(600) == 4, (len(fail), naps)  # 풀리면 이어서 녹화
fail.clear()
main.yt_dlp.YoutubeDL = NetDL
assert main.live_now(yj, patient=600) is True and len(fail) == 6
main.yt_dlp.YoutubeDL, main.chzzk_live, main.time.sleep = real_dl7, real_cl, real_sl7
main.REC_END.clear()
# ── 이어서 녹화할지 확인하는 동안 '끊김' 표시를 먼저 적어 둠 → 확인을 기다리다 다시 켜져도(정전 · 업데이트) 켤 때 이어서 확인
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,kind) VALUES('chzzk-live-8500',?,'기다리는 방송','{}','done',1,'streams')", (URL8,))
wj = lambda: main.q("SELECT * FROM jobs WHERE video_id='chzzk-live-8500'")[0]
mine = lambda skip=(): [j["video_id"] for j in main.waiting_live(skip) if j["video_id"].startswith("chzzk-live-85")]
during, real_ln8 = [], main.live_now
main.live_now = lambda job, **k: during.append(wj()["cut"]) or None  # 확인 못 함 (인터넷이 끊김)
main.continue_live(wj())
assert during[0] and wj()["cut"] == during[0]  # 확인하는 동안에도, 끝내 확인하지 못해도 표시는 남음
assert mine() == ["chzzk-live-8500"] and mine({wj()["id"]}) == []  # 켤 때 다시 확인할 녹화 (재시작으로 끊겨 이미 이어 가기로 한 것은 빼고)
main.live_now = lambda job, **k: False  # 다시 켜진 뒤 확인해 보니 방송이 끝나 있음 → 표시는 그대로 (끊겼던 것은 맞음)
main.continue_live(wj())
assert wj()["cut"] == during[0]
main.q("UPDATE jobs SET cut=NULL WHERE video_id='chzzk-live-8500'")
main.continue_live(wj())  # 평소: 방송이 끝나서 녹화가 끝남 → 표시를 남기지 않음
assert wj()["cut"] is None and mine() == []
main.q("UPDATE jobs SET cut=? WHERE video_id='chzzk-live-8500'", (time.time() - 4 * 3600,))
assert mine() == []  # 오래된 끊김은 되살리지 않음
main.q("UPDATE jobs SET cut=? WHERE video_id='chzzk-live-8500'", (time.time(),))
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,kind) VALUES('chzzk-live-8501',?,'새 방송','{}','done',1,'streams')", (URL8,))
assert mine() == []  # 그 채널에 더 새 녹화가 있으면(다음 조각 · 새 방송) 그쪽이 이어 감
main.q("DELETE FROM jobs WHERE video_id IN ('chzzk-live-8500','chzzk-live-8501')")
main.live_now = real_ln8
main.REC_END.clear()
# ── 다시 정리할 녹화를 고르다 실패해도(NAS 가 잠깐 끊김) '하는 중' 표시가 남지 않음 — 남으면 재시작 전까지 다시 정리를 안 했음
uns2 = f"{d}/못2 [chzzk-live-8600].mp4"
ff(*SRC, "-t", "3", *ENC, "-f", "mpegts", uns2)
os.utime(uns2, (time.time() - 3600,) * 2)
main.q("INSERT INTO jobs(video_id,url,title,opts,live,status,filepath,meta) VALUES('chzzk-live-8600','u','정리 못 한 녹화','{}',1,'done',?,?)", (uns2, json.dumps({"unsaved": "x"})))
real_fs8, main.free_space = main.free_space, lambda p: 1 / 0
assert fails(main.retry_unsaved, "division") and not main.STATE.get("tidying")
main.free_space = real_fs8
main.retry_unsaved()
for _ in range(100):
    if not main.STATE.get("tidying"):
        break
    time.sleep(0.1)
assert not main.is_ts(uns2) and "unsaved" not in meta_of("chzzk-live-8600")
# ── 이어 녹화를 정하다 오류가 나도, 아직 저장 중인 앞 조각을 '오류'로 바꾸지 않음 (저장하는 스레드가 마무리함 · '오류'가 되면 그동안 파일 삭제가 안 막힘)
assert not main.q("SELECT 1 FROM jobs WHERE live=1 AND status IN ('queued','downloading')")
real_jt, real_cl8 = main.job_thread, main.continue_live
main.job_thread = lambda job, s, dl: (main.REC_OVER.add(job["id"]) if job["video_id"] == "chzzk-live-8700" else None, dl.set())


def db_locked(job):
    raise RuntimeError("DB 잠김")


main.continue_live = db_locked
for vid, want in (("chzzk-live-8700", "downloading"), ("chzzk-live-8701", "error")):  # 뒤의 것 = 저장 중이 아닌 작업은 예전처럼 오류로
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,kind) VALUES(?,?,'저장 중','{}','queued',1,'streams')", (vid, URL8))
    assert fails(lambda: main.worker_step(0, 1), "DB 잠김")
    assert main.q("SELECT status FROM jobs WHERE video_id=?", (vid,))[0]["status"] == want, vid
main.job_thread, main.continue_live = real_jt, real_cl8
main.REC_OVER.clear()
main.q("DELETE FROM jobs WHERE video_id IN ('chzzk-live-8700','chzzk-live-8701')")
# ── 녹화 안쪽에 빈 곳이 10초 넘게 있으면(한 파일이어도) 끊겼던 녹화로 보고 다시보기를 받아 메움. 예전엔 조각이 나뉘었는지 · 길이 90% 만 봤음
hz = "6" * 32
main.q("INSERT INTO jobs(video_id,url,title,opts,live,status,live_open,finished,filepath,meta) VALUES('chzzk-live-8800',?,'빈 곳 있는 방송','{}',1,'done','2026-12-22 10:00:00',?,?,?)",
       (f"https://chzzk.naver.com/live/{hz}", time.time(), uns2, json.dumps({"duration": 3500, "rec": {"len": 3500, "wall": 3530, "holes": [[100, 4], [900, 26]]}})))
real_api8, main.chzzk_api = main.chzzk_api, lambda path: {"liveOpenDate": "2026-12-22 10:00:00"}
assert not main.recorded_replay(hz, {"videoNo": 8801, "videoType": "REPLAY", "duration": 3600, "videoTitle": "다시보기"}) and main.GAP_OPEN["8801"] == "2026-12-22 10:00:00"
main.q("UPDATE jobs SET meta=? WHERE video_id='chzzk-live-8800'", (json.dumps({"duration": 3500, "rec": {"len": 3500, "wall": 3506, "holes": [[100, 6]]}}),))
assert main.recorded_replay(hz, {"videoNo": 8802, "videoType": "REPLAY", "duration": 3600, "videoTitle": "다시보기"})  # 몇 초짜리 빈 곳은 그대로 건너뜀
# 빈 곳이 방송 자체에 있던 것(스트리머 쪽이 끊김)이면 다시보기도 그만큼 짧음 → 받아 봐야 용량만 두 배라 받지 않음
main.q("UPDATE jobs SET meta=? WHERE video_id='chzzk-live-8800'", (json.dumps({"duration": 3500, "rec": {"len": 3500, "wall": 3530, "holes": [[900, 30]]}}),))
assert main.recorded_replay(hz, {"videoNo": 8803, "videoType": "REPLAY", "duration": 3505, "videoTitle": "다시보기"}) and "8803" not in main.GAP_OPEN
main.chzzk_api = real_api8
# 공유기가 꺼졌을 때 나는 오류도 '잠깐의 오류'로 (조금 뒤 다시 받기 · 유튜브 생방송 이어 녹화를 기다림)
assert main.TRANSIENT_RE.search("<urlopen error [Errno 113] No route to host>") and not main.TRANSIENT_RE.search("Private video")
# ── 새 화면이 쓰는 묶음 보기 (홈 · 스트리머 페이지 · 달력 · 사라진 영상)
main.q("INSERT INTO subs(id, url, name, kinds) VALUES(901, 'https://chzzk.naver.com/" + "5" * 32 + "', '하늘', 'videos,streams'), (902, 'https://www.youtube.com/@sky', '하늘', 'videos,music')")
md, yr, tnow = time.strftime("%m%d"), int(time.strftime("%Y")), time.time()
for vid, sub, kind, live, date, dur, extra, fin in (
        ("v9010", 901, "streams", 1, f"{yr - 2}{md}", 7200, {}, tnow - 30 * 86400),            # 2년 전 오늘의 녹화
        ("v9011", 901, "videos", 0, f"{yr}0105", 3600, {"source_gone": 1}, tnow - 30 * 86400),  # 원본이 사라진 다시보기
        ("v9012", 902, "videos", 0, f"{yr}{md}", 600, {}, tnow - 3600),                        # 오늘 올라와 방금 받은 영상
        ("v9013", 902, "shorts", 0, f"{yr - 1}1231", 30, {}, tnow - 3600),
        ("v9014", 902, "music", 0, f"{yr - 1}{md}", 240, {}, tnow - 9 * 86400),               # 1년 전 오늘의 노래
        ("v9015", 902, "streams", 0, f"{yr}0105", 5400, {}, tnow - 9 * 86400)):               # 지난 생방송(다시보기)
    main.q("INSERT INTO jobs(video_id,url,title,sub_id,opts,kind,live,status,meta,finished) VALUES(?,?,?,?,'{}',?,?,'done',?,?)",
           (vid, "https://x/" + vid, vid, sub, kind, live, json.dumps({"upload_date": date, "duration": dur, "channel": "하늘"} | extra), fin))
main.q("INSERT INTO jobs(video_id,url,title,sub_id,opts,kind,status) VALUES('v9016','https://x/v9016','대기 중',902,'{}','videos','queued')")
main.q("INSERT INTO watched(video_id,pos,dur,t,seen) VALUES('v9011',900,3600,10,0),('v9015',2000,5400,20,0),('v9012',5,600,30,0),('v9013',30,30,40,1)")
got = lambda **k: [j["video_id"] for j in main.jobs(sub="901,902", status="done", **k)["jobs"]]
assert got(view="watching", sort="watched") == ["v9015", "v9011"]  # 보다 만 영상: 마지막으로 본 순 (10초도 안 본 것 · 다 본 것은 빼고)
assert sorted(got(view="today")) == ["v9010", "v9014"]  # 몇 년 전 오늘 (올해 것은 아님)
assert sorted(got(view="fresh")) == ["v9012", "v9013"] and got(view="gone") == ["v9011"]
assert sorted(got(view="streams")) == ["v9010", "v9015"] and sorted(got(view="videos")) == ["v9011", "v9012"] and got(view="shorts") == ["v9013"] and got(view="music") == ["v9014"]  # 2.1.2: 숏츠는 따로
assert sorted(got(date=f"{yr}01")) == ["v9011", "v9015"] and got(date=f"{yr}0105", view="streams") == ["v9015"] and got(date="2026-01") == got()  # 날짜 꼴이 아니면 무시
assert sorted(j["video_id"] for j in main.jobs(sub=901, status="done")["jobs"]) == ["v9010", "v9011"] and main.jobs(sub="x")["jobs"] == []
row = main.jobs(sub="902", status="done", view="music")["jobs"][0]
assert row["date"] == f"{yr - 1}{md}" and row["finished"] and row["channel"] == "하늘"
tb = main.tabs("901,902")
assert {k: tb[k] for k in ("videos", "shorts", "streams", "music", "gone")} == {"videos": 2, "shorts": 1, "streams": 2, "music": 1, "gone": 1} and main.tabs("901")["gone"] == 1
assert tb["secs"] == 7200 + 3600 + 600 + 30 + 240 + 5400 and tb["since"] == f"{yr - 2}{md}", tb  # 길이 합 · 가장 오래된 날은 스트리머 페이지에서만 셈
s902 = next(s for s in main.subs() if s["id"] == 902)
assert (s902["done"], s902["total"]) == (4, 5) and "secs" not in s902  # 구독 목록은 5초마다 불리니 가볍게
# 다음 영상: 그날부터 오래된 순으로
assert got(since=f"{yr}0105", sort="oldest")[:2] == ["v9011", "v9015"] and got(since="x") == got()
# 직접 녹화한 방송의 날짜는 녹화를 시작한 시각으로 (올라온 날이 비었거나 세계 표준시여도)
t_rec = time.mktime((yr, 3, 9, 1, 30, 0, 0, 0, -1))
main.q("UPDATE jobs SET started=?, meta=json_remove(meta, '$.upload_date') WHERE video_id='v9010'", (t_rec,))
assert got(date=f"{yr}0309") == ["v9010"] and main.jobs(sub="901", status="done", date=f"{yr}03")["jobs"][0]["date"] == f"{yr}0309"
main.q("DELETE FROM jobs WHERE video_id LIKE 'v90%'")
main.q("DELETE FROM watched WHERE video_id LIKE 'v90%'")
main.q("DELETE FROM subs WHERE id IN (901, 902)")
# ── 다가오는 방송 (유튜브 예약 방송): 목록에 넣었다 빼기를 되풀이하지 않고 따로 적어 둠 → 시작하면 평소처럼 들어옴. 30분 전에 저장 공간 · 로그인 확인
main.q("INSERT INTO subs(id, url, name, kinds) VALUES(911, 'https://www.youtube.com/@soon', '별이', 'streams')")
plan = {"id": "soonlive001", "url": "https://www.youtube.com/watch?v=soonlive001", "title": "크리스마스 콘서트 리허설", "live_status": "is_upcoming", "release_timestamp": time.time() + 1200}
assert main.add_entries([dict(plan), {"id": "soonlive002", "url": "u", "title": "시각을 모르는 예약", "live_status": "is_upcoming"}], "streams", 911) == 0
assert not main.q("SELECT 1 FROM jobs WHERE video_id LIKE 'soonlive%'")  # 받으려다 실패하기를 되풀이하지 않음
up = main.upcoming()
assert [(u["video_id"], u["name"], u["title"]) for u in up] == [("soonlive001", "별이", "크리스마스 콘서트 리허설")] and abs(up[0]["start"] - time.time() - 1200) < 5
assert main.soon_warnings([{"low": False}]) == [] and "남은 공간이 부족" in main.soon_warnings([{"low": True}])[0] and "별이" in main.soon_warnings([{"low": True}])[0]
assert main.soon_warnings([{"low": True}], now=time.time() - 7200) == []  # 30분 안에 시작하는 방송이 없으면 조용히
assert main.add_entries([dict(plan) | {"live_status": "is_live"}], "streams", 911) == 1 and main.upcoming() == []  # 방송이 시작하면 평소처럼 목록에 · 다가오는 방송에서는 빠짐
assert main.add_entries([dict(plan) | {"id": "soonlive003"}], "streams") == 1  # 주소를 직접 넣은 것은 예전 그대로 (받아 보고 알려 줌)
main.delete_sub(911)
assert not main.q("SELECT 1 FROM upcoming")
main.q("DELETE FROM jobs WHERE video_id LIKE 'soonlive%'")
# ── 화면 파일(index.html)의 스크립트가 문법 오류 없이 읽히는지 — 한 글자만 틀려도 화면이 통째로 안 뜸 (이미지에 든 deno 로 확인)
import re
page_js = "\n".join(re.findall(r"<script>(.*?)</script>", open("index.html", encoding="utf-8").read(), re.S))
open(f"{d}/page.js", "w", encoding="utf-8").write(page_js)
chk = subprocess.run(["deno", "check", f"{d}/page.js"], capture_output=True, text=True, env=os.environ | {"DENO_DIR": f"{d}/deno", "NO_COLOR": "1"})
assert chk.returncode == 0, chk.stderr[-600:]
for fn in ("loadHome", "openWatch", "drawMap", "loadStreamer", "drawCal", "closeWatch"):  # 새 화면의 함수가 다 들어 있는지
    assert f"function {fn}(" in page_js, fn
# ── 점검: 따로 도는 스레드에서 (구독 확인을 세우지 않음) · 하나씩 열어 보는 검사는 최근 30일 것만
real_ra, gate2, ran2 = main.run_audit, threading.Event(), []
main.run_audit = lambda s: (ran2.append(main.STATE["auditing"]), gate2.wait(10), main.STATE.__setitem__("auditing", False))
assert main.audit_start(main.settings()) is True and main.audit_start(main.settings()) is False  # 도는 중엔 또 시작하지 않음
gate2.set()
for _ in range(50):
    if not main.STATE["auditing"]:
        break
    time.sleep(0.1)
assert ran2 == [True] and main.audit_start(main.settings()) is True
for _ in range(50):
    if not main.STATE["auditing"]:
        break
    time.sleep(0.1)
main.run_audit = real_ra
junk = f"{d}/깨진 파일 [junk0000001].mp4"
open(junk, "wb").write(b"not a video")
jj = {"filepath": junk, "meta": json.dumps({"size": 11}), "live": 0}
assert main.file_issue(jj | {"finished": time.time() - 86400}) == "재생 불가 (손상)" and main.file_issue(jj) == "재생 불가 (손상)"
assert main.file_issue(jj | {"finished": time.time() - 40 * 86400}) is None  # 오래된 파일은 열어 보지 않음
assert "크기 변경" in main.file_issue(jj | {"finished": time.time() - 40 * 86400, "meta": json.dumps({"size": 99})})  # 크기 · 있는지는 늘 봄
# ── 소리만 있는 녹화도 mp4 로 정리됨 (예전엔 영상 줄기가 없다고 실패해 '정리 못 함'으로 남았음)
ao = f"{d}/소리만 [chzzk-live-8900].mp4"
ff("-f", "lavfi", "-i", "sine", "-t", "8", "-c:a", "aac", "-f", "mpegts", ao)
st = {}
main.ts_follow(ao, st)
assert main.remux(ao, 8, -1, None, st["media"] / 90000) == ao and not main.is_ts(ao) and abs(main.probe_duration(ao) - 8) < 1
# ── 채팅 파일에 이상한 줄이 있어도 그 줄만 건너뜀 (예전엔 채팅이 통째로 안 열렸음)
open(main.extra("chatbad0001", "chat.jsonl"), "w", encoding="utf-8").write('[1, 2]\n7\n{"o": 3.2, "a": "눈사람", "m": "안녕"}\n깨진 줄\n')
assert main.load_chat({"video_id": "chatbad0001", "started": 0}) == [[3.2, "눈사람", "안녕", None]]
# ── 찾고 모으기: 책갈피 · 곡 목록 · 구간 저장 · 재생목록 · 묶음 · 같이 보기 · 통합 찾기
cf = f"{d}/모으기 [collect0001].mp4"
ff(*SRC, "-t", "20", *ENC, "-g", "10", cf)  # 1초마다 장면 전환 지점 (실제 방송처럼)
t0 = time.time() - 5000
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,kind,filepath,started,meta) VALUES('collect0001','https://chzzk.naver.com/live/" + "1" * 32 + "','노래 방송','{}','done',1,'streams',?,?,?)",
       (cf, t0, json.dumps({"duration": 3000, "channel": "하늘", "chapters": [{"t": 0, "title": "잡담"}, {"t": 600, "title": "노래 · 신청곡"}]})))
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,kind,started,meta) VALUES('collect0002','https://chzzk.naver.com/live/" + "2" * 32 + "','같이 보기 방송','{}','done',1,'streams',?,?)",
       (t0 + 600, json.dumps({"duration": 3000, "channel": "모래"})))
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,kind,started,meta) VALUES('collect0003','https://chzzk.naver.com/live/" + "3" * 32 + "','다른 날 방송','{}','done',1,'streams',?,?)",
       (t0 - 90000, json.dumps({"duration": 3000})))
c1, c2 = (main.q("SELECT id FROM jobs WHERE video_id=?", (v,))[0]["id"] for v in ("collect0001", "collect0002"))
# 책갈피
mk = main.add_mark(c1, main.Mark(pos=612.5, note="  앵콜 시작  "))
main.add_mark(c1, main.Mark(pos=30, note="인사"))
assert mk["note"] == "앵콜 시작" and [m["pos"] for m in main.job(c1)["marks"]] == [30, 612.5] and fails(lambda: main.add_mark(c1, main.Mark(pos=-1)), "위치")
assert [(m["jid"], m["note"]) for m in main.marks()][:2] == [(c1, "인사"), (c1, "앵콜 시작")]
# 곡 목록: 댓글 가운데 '시각 + 곡 이름' 줄이 가장 많은 것 (셋 이상)
json.dump([{"a": "팬", "x": "좋아요 12:30 여기 최고"}, {"a": "타임라인", "x": "곡 목록\n55:10 첫눈처럼\n1:02:48 - 별 헤는 밤\n[1:15:30] 크리스마스 메들리\n그냥 글"}, {"a": "x", "x": "1:00 하나\n2:00 둘"}],
          open(main.extra("collect0001", "comments.json"), "w", encoding="utf-8"), ensure_ascii=False)
assert main.job(c1)["songs"] == [{"t": 3310, "title": "첫눈처럼"}, {"t": 3768, "title": "별 헤는 밤"}, {"t": 4530, "title": "크리스마스 메들리"}], main.job(c1)["songs"]
assert main.songs_of("collect0002") == []
# 같이 보기: 녹화한 시각이 겹치는 다른 방송만
assert [x["title"] for x in main.job(c1)["together"]] == ["같이 보기 방송"] and [x["id"] for x in main.job(c2)["together"]] == [c1]
# 재생목록 · 묶음
l1, s1 = main.add_list(main.ListIn(name=" 겨울 노래 ")), main.add_list(main.ListIn(name="크리스마스 콘서트", kind="set"))
assert (l1["name"], l1["kind"], s1["kind"]) == ("겨울 노래", "list", "set") and fails(lambda: main.add_list(main.ListIn(name="  ")), "이름")
main.add_item(l1["id"], main.ItemIn(jid=c1, start=3310, stop=3768, label="첫눈처럼"))
main.add_item(l1["id"], main.ItemIn(jid=c2))
for j in (c1, c2):
    main.add_item(s1["id"], main.ItemIn(jid=j))
ld = main.list_detail(l1["id"])
assert [(i["id"], i["start"], i["stop"], i["label"]) for i in ld["items"]] == [(c1, 3310, 3768, "첫눈처럼"), (c2, None, None, "")]
assert {x["id"]: x["n"] for x in main.lists()} == {l1["id"]: 2, s1["id"]: 2}
assert [(x["name"], x["id"]) for x in main.job(c1)["sets"]] == [("크리스마스 콘서트", c2)] and fails(lambda: main.add_item(999999, main.ItemIn(jid=c1)), "")
main.del_item(ld["items"][1]["item"])
assert len(main.list_detail(l1["id"])["items"]) == 1
# 구간 잘라 저장: 원본은 그대로, 그 구간만
clip = main.job_clip(c1, 5, 12)
assert abs(main.probe_duration(clip.path) - 7) < 2.5 and os.path.getsize(cf) > 0 and fails(lambda: main.job_clip(c1, 5, 5), "구간") and fails(lambda: main.job_clip(c1, 0, 4000), "한 시간") and fails(lambda: main.job_clip(c1, 3000, 3010), "길이") and os.path.basename(os.path.dirname(clip.path)).startswith("clip-")
shutil.rmtree(os.path.dirname(clip.path))
# 유튜브 소리(Opus)는 카톡 · 아이폰에서 안 남 → 자른 구간은 AAC 로, 화면은 그대로, 소리가 끝까지
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:r=30:d=40", "-f", "lavfi", "-i", "sine=1000:d=40", "-c:v", "libx264", "-g", "150", "-keyint_min", "150", "-c:a", "libopus", cf + ".opus.mp4"], check=True)
_done = main.done_file; main.done_file = lambda jid: cf + ".opus.mp4"
clip = main.job_clip(c1, 8, 18); main.done_file = _done
_st = {x["codec_type"]: x for x in json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name,duration", "-of", "json", clip.path], capture_output=True, text=True).stdout)["streams"]}
assert _st["audio"]["codec_name"] == "aac" and _st["video"]["codec_name"] == "h264" and abs(float(_st["audio"]["duration"]) - float(_st["video"]["duration"])) < .3 and os.listdir(os.path.dirname(clip.path)) == ["clip.mp4"], _st
shutil.rmtree(os.path.dirname(clip.path)); os.remove(cf + ".opus.mp4")
# 통합 찾기: 챕터 · 책갈피 · 댓글 · 채팅 → 영상과 위치
open(main.extra("collect0001", "chat.jsonl"), "w", encoding="utf-8").write('{"o": 700.5, "a": "눈사람", "m": "신청곡 받아요?"}\n{"o": 800, "a": "겨울밤", "m": "ㅋㅋ"}\n')
real_run2 = main.subprocess.run
def slow_grep(cmd, **k):  # 채팅이 많아 훑다가 시간이 다 됨 → 그때까지 찾은 것은 돌려줌 (예전엔 통째로 버려 늘 빈 결과였음)
    if cmd[0] == "grep" and "-m" in cmd:
        raise subprocess.TimeoutExpired(cmd, 6, output=(main.extra("collect0001", "chat.jsonl") + ':{"o": 700.5, "a": "눈사람", "m": "신청곡 받아요?"}\n' + main.extra("collect0001", "chat.jsonl") + ':{"o": 9').encode())
    return real_run2(cmd, **k)
main.subprocess.run = slow_grep
sp = main.search("신청곡")
main.subprocess.run = real_run2
assert sp.get("partial") and [(x["id"], x["pos"]) for x in sp["chat"]] == [(c1, 700.5)], sp
sr = main.search("신청곡")
assert "partial" not in sr
assert [(x["id"], x["pos"]) for x in sr["chapters"]] == [(c1, 600)] and [(x["id"], x["pos"], x["text"]) for x in sr["chat"]] == [(c1, 700.5, "눈사람: 신청곡 받아요?")], sr
assert [x["text"] for x in main.search("앵콜")["marks"]] == ["앵콜 시작"] and main.search("메들리")["comments"][0]["id"] == c1 and main.search("x") == {"chapters": [], "marks": [], "posts": [], "comments": [], "chat": [], "speech": []} and main.search("앵\0콜") == main.search("x")
# 영상을 목록에서 지우면 책갈피 · 담아 둔 것도 같이
main.delete_job(c1)
assert not main.q("SELECT 1 FROM marks") and not main.q("SELECT 1 FROM list_items WHERE video_id='collect0001'") and main.list_detail(s1["id"])["items"][0]["id"] == c2
main.del_list(l1["id"])
main.del_list(s1["id"])
assert main.lists() == [] and not main.q("SELECT 1 FROM list_items")
main.q("DELETE FROM jobs WHERE video_id LIKE 'collect%'")
# ── 파일 지문: 크기 · 날짜는 그대로인데 내용만 바뀐 파일(디스크에서 조용히 망가짐)을 찾음. 파일은 건드리지 않음
sf, two = f"{d}/지문 [sumtest0001].mp4", time.time() - 7200
def write(data, when=two):
    open(sf, "wb").write(data)
    os.utime(sf, (when, when))
write(b"a" * 300000)
main.q("INSERT INTO jobs(video_id,url,title,opts,status,kind,filepath,meta) VALUES('sumtest0001','https://www.youtube.com/watch?v=sumtest0001','지문 시험','{}','done','videos',?,'{}')", (sf,))
main.BEHIND.clear()
row = lambda: (main.q("SELECT * FROM sums WHERE path=?", (sf,)) or [None])[0]
issue = lambda: main.file_issue_(main.q("SELECT * FROM jobs WHERE video_id='sumtest0001'")[0]) or ""
assert main.sum_step(rate=0) >= 1 and row()["sum"] == main.file_sum(sf, 0) and row()["bad"] is None and "내용이 바뀜" not in issue()
first = row()["sum"]
write(b"a" * 150000 + b"b" + b"a" * 149999, two + 0.4)  # 한 바이트만 바뀜 · 크기와 날짜는 그대로 (공유 폴더처럼 시각이 조금 다르게 읽혀도)
main.sum_step(rate=0)
assert row()["bad"] and row()["sum"] == first and "내용이 바뀜" in issue() and open(sf, "rb").read(150001)[-1:] == b"b"  # 알리기만 하고 파일은 그대로
was = row()["bad"]
main.sum_step(rate=0)
assert row()["bad"] == was  # 다음 바퀴에도 그대로 표시 (처음 알아챈 시각)
write(b"a" * 300000)  # 백업에서 되돌림 (같은 날짜) → 풀림
main.sum_step(rate=0)
assert row()["bad"] is None and "내용이 바뀜" not in issue()
write(b"c" * 200000, two - 50)  # 다시 받음 · 바꿔 넣음 (크기 · 날짜가 바뀜) → 지문을 새로 뜸, 망가진 것 아님
main.sum_step(rate=0)
assert row()["bad"] is None and row()["size"] == 200000 and row()["sum"] != first
write(b"d" * 200000, time.time())  # 방금 만든 파일은 다음에
main.sum_step(rate=0)
assert row()["sum"] != main.file_sum(sf, 0)  # 아직 옛 지문 그대로 (건너뜀)
assert main.sum_step(rate=0, now=time.time() + 7200) >= 1 and row()["sum"] == main.file_sum(sf, 0) and row()["bad"] is None
real_y, main.yielding = main.yielding, lambda: True  # 녹화가 밀리는 중이면 쉼
assert main.sum_step(rate=0) == 0
main.yielding = real_y
t0 = time.time(); main.file_sum(sf, 100000)  # 읽는 속도 제한: 200KB 를 초당 100KB 로 → 1초쯤
assert 0.8 < time.time() - t0 < 4, time.time() - t0
main.sum_bg()  # 한 시간마다는 따로 도는 스레드에서
for _ in range(100):
    if not main.STATE.get("sum_on"):
        break
    time.sleep(0.1)
assert not main.STATE.get("sum_on")
# 읽히지 않는 파일(나쁜 섹터)이 하나 있어도 다른 파일은 계속 확인하고, 그 파일은 문제로 알림. 예전엔 그 파일이 늘 맨 앞이라 매시간 거기서만 시간을 다 썼음
sg = f"{d}/지문 둘 [sumtest0002].mp4"
open(sg, "wb").write(b"z" * 1000)
os.utime(sg, (two, two))
main.q("INSERT INTO jobs(video_id,url,title,opts,status,kind,filepath,meta) VALUES('sumtest0002','https://www.youtube.com/watch?v=sumtest0002','지문 둘','{}','done','videos',?,'{}')", (sg,))
main.q("DELETE FROM sums")
write(b"d" * 200000)
real_fsum = main.file_sum
def bad_sector(path, rate=None):
    if path == sf:
        raise OSError(5, "Input/output error")
    return real_fsum(path, rate)
main.file_sum = bad_sector
main.sum_step(rate=0)
main.file_sum = real_fsum
other = main.q("SELECT sum, bad FROM sums WHERE path=?", (sg,))[0]
assert other["sum"] and not other["bad"] and row()["bad"] and row()["err"] and row()["sum"] is None and "끝까지 읽지 못함" in issue(), (other, row())
assert row()["t"] > time.time() - 60  # 못 읽은 파일도 '방금 본 것'으로 적어 차례의 맨 뒤로 (안 적으면 늘 맨 앞)
main.sum_step(rate=0)
assert row()["bad"] is None and row()["err"] is None and row()["sum"] == main.file_sum(sf, 0) and "읽지 못함" not in issue()  # 다시 읽히면 풀림
main.q("UPDATE jobs SET finished=? WHERE video_id='sumtest0001'", (time.time() + 5,))  # 지난 확인 뒤에 다시 받은 파일: 크기 · 날짜가 같아도(받을 때 서버 날짜를 물려받음) 망가진 게 아님
write(b"e" * 200000)
main.sum_step(rate=0)
assert row()["bad"] is None and row()["sum"] == main.file_sum(sf, 0)
main.q("UPDATE jobs SET finished=NULL WHERE video_id='sumtest0001'")
main.q("DELETE FROM jobs WHERE video_id IN ('sumtest0001', 'sumtest0002')")
main.sum_step(rate=0)
assert row() is None  # 목록에서 빠진 파일의 지문은 지움
# ── 되감아 이어 받기: 이어 녹화한 조각의 앞이 앞 조각의 끝과 겹치면, 겹친 길이를 찾아 합칠 때 앞 조각 끝을 그만큼 자름 (빠지지도 겹치지도 않게)
assert main.overlap([(i * 3000, i) for i in range(100)], list(range(60, 150))) == 60  # 끝 40장이 다음 조각의 앞과 같음
assert main.overlap([(i * 3000, i) for i in range(100)], list(range(80, 170))) is None  # 20장만 겹침 → 너무 짧아 믿지 않음
assert main.overlap([(i * 3000, 7) for i in range(100)], [7] * 90) is None  # 멈춘 화면(같은 프레임이 되풀이) → 어디인지 몰라 자르지 않음
assert main.overlap([(i * 3000, i) for i in range(100)], list(range(500, 590))) is None and main.overlap([], [1, 2]) is None and main.overlap([(0, 1)] * 40, []) is None
# 새 조각이 겹친 구간을 다 담기 전에 또 끊김(앞 40장 가운데 35장만 있음) · 겹친 구간 가운데 한 장이 빠짐 → 자르지 않음 (자르면 그 사이 장면은 어느 조각에도 안 남음)
assert main.overlap([(i * 3000, i) for i in range(100)], list(range(60, 95))) is None
assert main.overlap([(i * 3000, i) for i in range(100)], [x for x in range(60, 150) if x != 75]) is None
# 지켜보는 파일은 ID 까지 맞는 것만: 본 녹화와 예비 녹화는 제목 · 시작 시각이 같음
wn = tempfile.mkdtemp()
for v in ("chzzk-live-91", "chzzk-live-91-b", "chzzk-live-91-p2"):
    open(f"{wn}/2026-12-22 - 콘서트 2026-12-22 19_00 [{v}].mp4.part", "w").close()
import glob as _g
seen = lambda v: [os.path.basename(f) for f in _g.glob(os.path.join(wn, "**", _g.escape(main.watch_name(f"{wn}/2026-12-22 - 콘서트 2026-12-22 19_00 [{v}].mp4", v)) + "*.part"), recursive=True)]
assert all(len(seen(v)) == 1 and f"[{v}]" in seen(v)[0] for v in ("chzzk-live-91", "chzzk-live-91-b", "chzzk-live-91-p2")), [seen(v) for v in ("chzzk-live-91", "chzzk-live-91-b")]
assert main.twin_title({"url": "https://chzzk.naver.com/live/x?b"}, "콘서트 ") == "콘서트 (예비)" and main.twin_title({"url": "https://chzzk.naver.com/live/x"}, "콘서트") == "콘서트" and main.twin_title({"url": "u?b"}, "콘서트 (예비)") == "콘서트 (예비)"
full, ra, rb = f"{d}/rw_full.ts", f"{d}/rw_a.ts", f"{d}/rw_b.ts"
ff("-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30", "-f", "lavfi", "-i", "sine", "-t", "40", "-c:v", "libx264", "-preset", "ultrafast", "-g", "30", "-c:a", "aac", "-f", "mpegts", full)
ff("-i", full, "-t", "25", "-c", "copy", "-f", "mpegts", ra)   # 앞 조각: 방송의 0~25초
ff("-ss", "17", "-i", full, "-c", "copy", "-f", "mpegts", rb)  # 다음 조각: 17초부터 다시 받음 (8초 겹침) — 다른 ffmpeg 가 받아 시각 · 패킷 번호는 다름
sa, sb = {}, {"rewind": True}
main.ts_follow(ra, sa)
main.ts_follow(rb, sb)
T, RU = time.time() - 3000, "https://chzzk.naver.com/live/" + "8" * 32
ma, mb = f"{d}/되감기 [chzzk-live-880011].mp4", f"{d}/되감기 [chzzk-live-880011-p2].mp4"
ff("-i", ra, "-c", "copy", ma)
ff("-i", rb, "-c", "copy", mb)
for vid, f_, st_ in (("chzzk-live-880011", ma, T), ("chzzk-live-880011-p2", mb, T + 60)):
    main.q("INSERT INTO jobs(video_id,url,title,opts,live,status,filepath,started,meta) VALUES(?,?,'되감은 방송','{}',1,'done',?,?,'{}')", (vid, RU, f_, st_))
ja, jb = (main.q("SELECT * FROM jobs WHERE video_id=?", (v,))[0] for v in ("chzzk-live-880011", "chzzk-live-880011-p2"))
main.TAIL.clear()
main.rewound(ja, sa)  # 앞 조각이 끝남 → 끝부분을 기억
assert "over" not in sa and abs(main.TAIL[RU]["end"] - (T + 25)) < 0.5 and main.TAIL[RU]["clean"]
assert not main.can_rewind(jb)  # 시험의 앞 조각은 25초뿐
main.TAIL[RU]["len"] = 65
assert main.can_rewind(jb) and not main.can_rewind(ja) and not main.can_rewind(jb | {"url": RU + "?b"})  # 앞 조각의 끝을 기억할 때만 앞에서부터 받음 (1번째 조각 · 다른 녹화는 평소처럼)
main.TAIL[RU]["len"] = 12
assert not main.can_rewind(jb)  # 앞 조각이 너무 짧으면(40초 안 됨) 되감지 않음 — 되감은 분량이 그 앞 조각까지 닿아 겹친 채 남음
main.TAIL[RU]["len"] = 25 + 40
main.rewound(jb, sb)  # 다음 조각이 끝남 → 앞 조각 끝과 8초 겹침을 찾고, 시작 시각을 '첫 장면이 방송된 때'(T+17)로 당김
assert abs(sb["over"] - 8) < 0.2 and abs(jb["started"] - (T + 17)) < 0.5 and abs(main.job_col(jb["id"], "started") - (T + 17)) < 0.5, (sb.get("over"), jb["started"] - T)
for j, s_ in ((ja, sa), (jb, sb)):
    main.q("UPDATE jobs SET meta=? WHERE id=?", (json.dumps(main.rec_report({}, j["filepath"], s_)), j["id"]))
mb_ = json.loads(main.job_col(jb["id"], "meta"))
assert mb_["rec"]["over"] == sb["over"] and mb_["rec"]["over_of"] == "chzzk-live-880011" and "over" not in json.loads(main.job_col(ja["id"], "meta"))["rec"] and RU not in main.TAIL or main.TAIL[RU]["vid"] == "chzzk-live-880011-p2"
rws = [main.q("SELECT * FROM jobs WHERE id=?", (x["id"],))[0] for x in (ja, jb)]
assert main.merge_over(rws, [{}, mb_]) == [sb["over"], 0]
assert main.merge_over(rws, [{}, {"rec": mb_["rec"] | {"over_of": "chzzk-live-880011-p7"}}]) == [0, 0]  # 그때 견준 조각이 아니면(사이 조각을 지움) 자르지 않음
assert main.merge_over(rws, [{"rec": {"tail": "chzzk-live-880011-p7"}}, {"rec": mb_["rec"] | {"over_of": "chzzk-live-880011-p7"}}]) == [sb["over"], 0]  # 앞 조각이 이미 합쳐진 파일이면 그 파일의 끝 조각과 견줌
assert main.merge_over([rws[0] | {"filepath": ra}, rws[1]], [{}, mb_]) == [0, 0]  # 정리 못 한 녹화(MPEG-TS)의 끝은 자르지 않음
main.add_mark(jb["id"], main.Mark(pos=5, note="뒤 조각의 장면"))  # 뒤 조각에 찍어 둔 책갈피 · 담아 둔 곡 → 합치면 합친 영상의 제자리로
rl = main.add_list(main.ListIn(name="되감기 목록"))["id"]
main.add_item(rl, main.ItemIn(jid=jb["id"], start=4, stop=9, label="곡"))
main.add_item(rl, main.ItemIn(jid=jb["id"]))
for vid, when, said in (("chzzk-live-880011", T + 5, "처음"), ("chzzk-live-880011", T + 20, "겹친 곳"), ("chzzk-live-880011-p2", T + 30, "뒤")):  # 겹친 구간(17~25초)의 채팅은 앞 조각만 받았음
    with open(main.extra(vid, "chat.jsonl"), "a", encoding="utf-8") as f:
        main.chat_write(f, t=when, a="눈사람", m=said)
assert main.merge_parts(ja["id"]) == {"merged": 2}
frames = int(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", ma], capture_output=True, text=True).stdout.strip())
mm = json.loads(main.job_col(ja["id"], "meta"))
assert abs(main.probe_duration(ma) - 40) < 0.5 and 1200 <= frames <= 1204, (main.probe_duration(ma), frames)  # 40초 방송 그대로: 겹친 8초가 두 번 들어가지도, 빠지지도 않음
assert mm["rec"]["holes"] == [] and abs(mm["rec"]["len"] - 40) < 1, mm["rec"]  # 이어졌으니 빈 곳 없음
assert [(round(c[0]), c[2]) for c in main.load_chat(main.q("SELECT * FROM jobs WHERE id=?", (ja["id"],))[0])] == [(5, "처음"), (20, "겹친 곳"), (30, "뒤")]  # 채팅도 한 번씩 · 제자리에 (잘라 낸 구간의 채팅도 남음)
ko = sum(1 for _ in [0]) and sb["over"]
assert [(round(m_["pos"] - (25 - ko), 1), m_["note"]) for m_ in main.job(ja["id"])["marks"]] == [(5.0, "뒤 조각의 장면")]  # 책갈피: 앞 조각이 들어간 길이만큼 뒤로
li = main.list_detail(rl)["items"]
assert [(i["id"], i["start"] and round(i["start"] - (25 - ko), 1), i["stop"] and round(i["stop"] - (25 - ko), 1)) for i in li] == [(ja["id"], 4.0, 9.0), (ja["id"], None, None)], li
assert json.loads(main.job_col(ja["id"], "meta"))["rec"]["tail"] == "chzzk-live-880011-p2"
main.del_list(rl)
assert fails(lambda: main.add_item(main.add_list(main.ListIn(name="잘못된 구간"))["id"], main.ItemIn(jid=ja["id"], start=50, stop=10)), "위치")  # 끝이 시작보다 앞선 구간은 담지 않음
main.q("DELETE FROM lists")
# 겹친 곳을 못 찾으면(30초 넘게 끊김 · 다른 방송) 자르지 않고, 처음에 한꺼번에 받은 분량만큼만 시작 시각을 당김
main.q("INSERT INTO jobs(video_id,url,title,opts,live,status,started,meta) VALUES('chzzk-live-880011-p3',?,'되감은 방송','{}',1,'done',?,'{}')", (RU, T + 500))
jc, sc = main.q("SELECT * FROM jobs WHERE video_id='chzzk-live-880011-p3'")[0], {"rewind": True, "burst": 29.5}
main.ts_follow(f"{d}/ao.ts", sc)
main.rewound(jc, sc)
assert "over" not in sc and abs(jc["started"] - (T + 500 - 22)) < 0.5, jc["started"] - T
main.rewound({"id": 0, "url": RU, "video_id": "chzzk-live-880011-p4", "started": T, "title": "x"}, {"rewind": True, "t0": 1, "sig": 5})  # 속이 이상해도 녹화 저장을 막지 않음
assert RU not in main.TAIL  # 실패하면 앞 조각의 기억도 지움 (다음 조각이 낡은 기억과 견주지 않게)
jd, sd = dict(jc) | {"started": T + 900}, {"rewind": True, "burst": 5000.0}  # 앞 조각의 길이를 잘못 센 것 같은 값 → 시작 시각을 옮기지 않음
main.ts_follow(f"{d}/ao.ts", sd)
main.rewound(jd, sd)
assert jd["started"] == T + 900 and "over" not in sd
main.q("DELETE FROM jobs WHERE video_id LIKE 'chzzk-live-880011%'")
# 같은 일을 B 프레임이 있는 방송(실제 방송 설정에 가까움)으로: 겹친 6초를 잘라 붙여도 빠지는 장면 없이
bfull, ba, bb = f"{d}/bf_full.ts", f"{d}/bf_a.ts", f"{d}/bf_b.ts"
ff("-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30", "-f", "lavfi", "-i", "sine", "-t", "20", "-c:v", "libx264", "-preset", "fast", "-bf", "2", "-g", "30", "-c:a", "aac", "-f", "mpegts", bfull)
ff("-i", bfull, "-t", "14", "-c", "copy", "-f", "mpegts", ba)
ff("-ss", "8", "-i", bfull, "-c", "copy", "-f", "mpegts", bb)
s1, s2 = {}, {"rewind": True}
main.ts_follow(ba, s1)
main.ts_follow(bb, s2)
m1, m2 = f"{d}/비프레임 [chzzk-live-880022].mp4", f"{d}/비프레임 [chzzk-live-880022-p2].mp4"
ff("-i", ba, "-c", "copy", m1)
ff("-i", bb, "-c", "copy", m2)
for vid, f_, st_ in (("chzzk-live-880022", m1, T), ("chzzk-live-880022-p2", m2, T + 30)):
    main.q("INSERT INTO jobs(video_id,url,title,opts,live,status,filepath,started,meta) VALUES(?,?,'B 프레임 방송','{}',1,'done',?,?,'{}')", (vid, RU, f_, st_))
j1, j2 = (main.q("SELECT * FROM jobs WHERE video_id=?", (v,))[0] for v in ("chzzk-live-880022", "chzzk-live-880022-p2"))
main.TAIL.clear()
main.rewound(j1, s1)
main.rewound(j2, s2)
assert 5 < s2.get("over", 0) < 6.2, s2.get("over")
for j, s_ in ((j1, s1), (j2, s2)):
    main.q("UPDATE jobs SET meta=? WHERE id=?", (json.dumps(main.rec_report({}, j["filepath"], s_)), j["id"]))
assert main.merge_parts(j1["id"]) == {"merged": 2}
bframes = int(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", m1], capture_output=True, text=True).stdout.strip())
assert 600 <= bframes <= 606 and abs(main.probe_duration(m1) - 20) < 0.5, (bframes, main.probe_duration(m1))
main.q("DELETE FROM jobs WHERE video_id LIKE 'chzzk-live-880022%'")
# ── 말한 내용 받아쓰기: 따로 뜨는 프로그램(speech.py)이 10분씩 잘라 받아쓰고, 중간에 꺼져도 이어서. 결과는 찾기 · 자막에
import speech
sv, so = f"{d}/받아쓰기 [speechtest01].mp4", main.extra("speechtest01", "speech.jsonl")
ff(*SRC, "-t", "25", *ENC, sv)
speech.CHUNK, calls = 10, []
fake = lambda pcm: calls.append(len(pcm)) or [(1.0, 2.5, f" 눈이 온다 {len(calls)} "), (3, 4, "  ")]
os.makedirs(main.EXTRA, exist_ok=True)
assert speech.main(sv, so, "base", "", "", load=fake) == 0
rows = [json.loads(l) for l in open(so, encoding="utf-8")]
assert rows == [{"s": 1.0, "e": 2.5, "x": "눈이 온다 1"}, {"s": 11.0, "e": 12.5, "x": "눈이 온다 2"}, {"s": 21.0, "e": 22.5, "x": "눈이 온다 3"}], rows  # 토막마다 위치를 더함 · 빈 글은 뺌
assert len(calls) == 3 and abs(calls[0] - 320000) < 3200 and not os.path.exists(so + ".part")
os.remove(so)
half = json.dumps({"src": speech.stamp(sv)}) + '\n{"s": 1.0, "e": 2.5, "x": "앞에서 한 것"}\n{"c": 0}\n{"s": 11, "e"'
open(so + ".part", "w", encoding="utf-8").write(half)  # 첫 토막만 끝내고 꺼짐 (마지막 줄은 쓰다 잘림)
calls.clear()
speech.main(sv, so, "base", "", "", load=fake)
assert len(calls) == 2 and [r["x"] for r in map(json.loads, open(so, encoding="utf-8"))] == ["앞에서 한 것", "눈이 온다 1", "눈이 온다 2"]  # 이어서: 끝낸 토막은 다시 하지 않음
os.remove(so)
# 다른 파일을 받아쓰던 것(조각을 합치기 전 · 다시 받기 전)이 남아 있으면 버리고 처음부터
open(so + ".part", "w", encoding="utf-8").write(half.replace(str(speech.stamp(sv)[0]), "123"))
calls.clear()
assert speech.main(sv, so, "base", "", "", load=fake) == 0 and len(calls) == 3 and "앞에서 한 것" not in open(so, encoding="utf-8").read()
os.remove(so)
# 받아쓰는 사이 영상 파일이 바뀌거나(다시 받음) 쓰던 파일이 지워지면(조각을 합침) 결과를 남기지 않음 — 예전엔 빈 결과가 '다 함'으로 남아 다시는 받아쓰지 않았음
def touch(pcm):
    os.utime(sv, (time.time() - 99, time.time() - 99))
    return [(1.0, 2.0, "옛 영상의 말")]
assert speech.main(sv, so, "base", "", "", load=touch) == 3 and not os.path.exists(so) and not os.path.exists(so + ".part")
def gone(pcm):
    os.path.exists(so + ".part") and os.remove(so + ".part")
    return [(1.0, 2.0, "지워진 뒤의 말")]
assert speech.main(sv, so, "base", "", "", load=gone) == 3 and not os.path.exists(so)
calls.clear()
ff("-f", "lavfi", "-i", "testsrc=size=320x240:rate=10", "-t", "3", "-c:v", "libx264", "-preset", "ultrafast", f"{d}/mute.mp4")
assert speech.main(f"{d}/mute.mp4", so, "base", "", "", load=fake) == 0
assert open(so).read() == "" and len(calls) == 0  # 소리가 없는 영상은 빈 결과로 끝 (다시 하지 않게)
os.remove(so)
assert fails(lambda: speech.main(f"{d}/없는 파일.mp4", so, "base", "", "", load=fake), "") and not os.path.exists(so)  # 파일 확인이 실패하면 '소리 없음'으로 넘기지 않고 멈춤
open(so, "w").close()
os.remove(so)
# 치튜브 쪽: 설정을 켰을 때만, 따로 띄워서. 가짜 받아쓰기 프로그램 폴더로 처음부터 끝까지
lib = tempfile.mkdtemp()
open(f"{lib}/numpy.py", "w").write("int16 = float32 = None\nclass A:\n    def astype(self, t): return self\n    def __truediv__(self, n): return self\ndef frombuffer(b, t): return A()\n")
os.makedirs(f"{lib}/faster_whisper")
open(f"{lib}/faster_whisper/__init__.py", "w", encoding="utf-8").write("""class S:
    start, end, text = 2.0, 3.0, '크리스마스 선물'
class I:
    language, language_probability = 'ko', 0.9
class WhisperModel:
    def __init__(self, *a, **k): pass
    def transcribe(self, audio, language=None, vad_filter=False): return [S()], I()
""")
main.q("INSERT INTO jobs(video_id,url,title,opts,status,kind,filepath,finished,meta) VALUES('speechtest01','https://www.youtube.com/watch?v=speechtest01','받아쓸 영상','{}','done','videos',?,?,?)",
       (sv, time.time() - 4000, json.dumps({"duration": 25})))
sj = main.q("SELECT id FROM jobs WHERE video_id='speechtest01'")[0]["id"]
real_sr, real_sn, main.speech_ready = main.speech_ready, main.speech_next, lambda: lib
main.q("UPDATE jobs SET finished=? WHERE video_id!='speechtest01' AND finished < ?", (time.time(), time.time() - 1700))  # 다른 시험이 남긴 영상은 '방금 받은 것'으로 → 차례에서 빠짐
assert real_sn()["video_id"] == "speechtest01"
none = lambda sec: None
main.speech_step(none)
assert not os.path.exists(so) and main.settings()["speech"] == "off"  # 기본은 끔 → 아무것도 안 함
assert fails(lambda: main.put_settings({"speech": "huge"}), "선택지")
main.put_settings({"speech": "base"})
real_y2, main.yielding = main.yielding, lambda: True
main.speech_step(none)
assert not os.path.exists(so)  # 녹화가 밀리는 중이면 쉼
main.yielding = real_y2
main.speech_step(lambda sec: time.sleep(0.2))
assert [json.loads(l)["x"] for l in open(so, encoding="utf-8")] == ["크리스마스 선물"] * 1 and "now" not in main.SPEECH and not main.SPEECH.get("err"), main.SPEECH
assert main.job(sj)["extra"]["speech"] and [(h["id"], h["pos"], h["text"]) for h in main.search("선물")["speech"]] == [(sj, 2.0, "크리스마스 선물")]
vtt = main.job_speech(sj).body.decode()
assert vtt.startswith("WEBVTT") and "00:00:02.000 --> 00:00:03.000\n크리스마스 선물" in vtt, vtt
main.speech_step(none)
assert main.SPEECH.get("done", 0) >= 1 and "now" not in main.SPEECH  # 다 했으면 할 일 없음
os.remove(so)
# 고리가 도중에 죽어도(DB 잠김 등) 받아쓰기 프로그램을 남기지 않음 — 남으면 다음 바퀴가 띄운 것과 같은 파일을 둘이 써서 결과가 망가짐
open(f"{lib}/faster_whisper/__init__.py", "a").write("import time\ntime.sleep(30)\n")
real_jc, hits = main.job_col, []
def locked(jid, col):
    if col == "status" and jid == sj and not hits:
        hits.append(1)
        raise RuntimeError("database is locked")
    return real_jc(jid, col)
main.job_col = locked
assert fails(lambda: main.speech_step(lambda sec: time.sleep(0.3)), "locked")
main.job_col = real_jc
time.sleep(0.5)
assert not subprocess.run(["pgrep", "-f", "speech.py"], capture_output=True, text=True).stdout.strip(), "받아쓰기 프로그램이 남아 있음"
assert "now" not in main.SPEECH
for f_ in (so, so + ".part"):
    os.path.exists(f_) and os.remove(f_)
# 받아쓰는 사이 영상이 바뀌면(조각을 합침 · 다시 받음) 멈추고 쓰던 것을 지움 — 그 영상은 '실패'로 치지 않고 나중에 처음부터
def swap(sec):
    time.sleep(0.3)
    os.utime(sv, (time.time() - 5000, time.time() - 5000))
main.speech_step(swap)
assert "speechtest01" not in main.SPEECH_BAD and not os.path.exists(so) and not os.path.exists(so + ".part")
assert not subprocess.run(["pgrep", "-f", "speech.py"], capture_output=True, text=True).stdout.strip()
# 받아쓰기 프로그램이 죽어도 그 영상만 건너뜀. 셋이 잇달아 실패하면 영상 탓이 아님 → 풀어 주고 한 시간 쉼 (영상 6천 개를 차례로 다 실패시키지 않게)
open(f"{lib}/faster_whisper/__init__.py", "w").write("raise RuntimeError('모델이 깨짐')\n")
main.SPEECH_FAILS.clear()
main.speech_step(lambda sec: time.sleep(0.2))
assert "speechtest01" in main.SPEECH_BAD and "모델이 깨짐" in main.SPEECH["err"] and not os.path.exists(so)
waits = []
main.SPEECH_FAILS[:] = ["a", "b"]
main.SPEECH_BAD.clear()
main.speech_step(lambda sec: waits.append(sec) or time.sleep(0.2))
assert 3600 in waits and not main.SPEECH_BAD and not main.SPEECH_FAILS, (waits, main.SPEECH_BAD)
main.SPEECH_BAD.add("speechtest01")
main.put_settings({"speech": "off"})
main.speech_step(none)
assert not main.SPEECH_BAD  # 껐다 켜면 실패했던 영상도 다시 해 봄
main.put_settings({"speech": "base"})
main.speech_ready = lambda: (_ for _ in ()).throw(RuntimeError("받아쓰기 프로그램을 내려받지 못함: 인터넷 없음"))  # 내려받기 실패 → 알리고 한 시간 뒤 다시
main.speech_step(none)
assert "내려받지 못함" in main.SPEECH["err"]
main.speech_ready, main.speech_next = real_sr, real_sn
main.put_settings({"speech": "off"})
open(so, "w").write("")
main.delete_job(sj)
assert not os.path.exists(so)  # 영상을 목록에서 지우면 받아쓴 것도
# ── 예비 녹화: 켠 치지직 구독의 생방송을 따로 한 번 더 녹화 — 본 녹화와 섞이지 않는 따로 된 작업 (주소 끝 ?b · ID 끝 -b)
assert main.part_of("chzzk-live-7733-b") == ("chzzk-live-7733-b", 1) and main.part_of("chzzk-live-7733-b-p3") == ("chzzk-live-7733-b", 3) and main.part_of("chzzk-live-7733-p2") == ("chzzk-live-7733", 2)
assert main.LIB_RE.search("2026-12-22 - 방송 [chzzk-live-7733-b].mp4").group(5) == "chzzk-live-7733-b" and main.LIB_RE.search("2026-12-22 - 방송 [chzzk-live-7733-b-p2].mp4").group(5) == "chzzk-live-7733-b-p2"
TC, TD = "7" * 32, "6" * 32
main.q("DELETE FROM subs")
main.q("DELETE FROM jobs WHERE status IN ('queued','downloading')")
main.q("INSERT INTO subs(id, url, name, kinds, enabled) VALUES(901, ?, '예비 켠 채널', 'streams,twin', 1), (902, ?, '보통 채널', 'streams', 1)", (f"https://chzzk.naver.com/{TC}", f"https://chzzk.naver.com/{TD}"))
assert main.sub_urls(main.q("SELECT * FROM subs WHERE id=901")[0]) == [f"https://chzzk.naver.com/{TC}/live"]  # 'twin' 은 확인할 주소가 아님
real_cl, real_sec, main.CHZZK_LIVE_SEC = main.chzzk_live, main.CHZZK_LIVE_SEC, 0
main.chzzk_live = lambda cid: [{"id": "chzzk-live-" + ("77331" if cid == TC else "77332"), "url": f"https://chzzk.naver.com/live/{cid}", "title": "콘서트", "live_status": "is_live", "open_date": "2026-12-22 19:00:00"}]
main.REC_END.clear()
main.chzzk_watch_step()
tw = {r["video_id"]: r for r in main.q("SELECT * FROM jobs WHERE video_id LIKE 'chzzk-live-7733%'")}
assert sorted(tw) == ["chzzk-live-77331", "chzzk-live-77331-b", "chzzk-live-77332"], sorted(tw)  # 켠 구독만 하나 더
tb = tw["chzzk-live-77331-b"]
assert tb["url"] == f"https://chzzk.naver.com/live/{TC}?b" and tb["title"] == "콘서트 (예비)" and tb["live"] == 1 and tb["sub_id"] == 901 and main.platform_of(tb["url"]) == "chzzk"
main.chzzk_watch_step()
assert len(main.q("SELECT 1 FROM jobs WHERE video_id LIKE 'chzzk-live-7733%'")) == 3  # 녹화 중(대기)이면 또 만들지 않음
assert main.recording(TC) and main.recording(TC, main.TWIN) and main.recording(TD) and not main.recording(TD, main.TWIN)
# 녹화 자리: 예비는 자리를 차지하지도, 자리가 없다고 기다리지도 않음 — 동시 녹화가 1개여도 다른 채널의 녹화가 예비 때문에 밀리지 않음
assert main.claim(1, 1, 0) is None  # 치지직 녹화를 0 으로 둔 때는 예비도 안 함
got = [main.claim(1, 1, 1) for _ in range(3)]
assert [g and g["video_id"] for g in got] == ["chzzk-live-77331", "chzzk-live-77331-b", None], [g and g["video_id"] for g in got]  # 본 녹화 하나(한도) + 예비. 다른 채널은 한도 때문에 기다림
main.q("UPDATE jobs SET status='done' WHERE video_id='chzzk-live-77331'")  # 본 녹화가 끝남 · 예비만 녹화 중 → 다른 채널이 바로 녹화됨
assert main.claim(1, 1, 1)["video_id"] == "chzzk-live-77332"
# 예비가 끊기면 예비끼리 이어 감 (본 녹화의 조각과 섞이지 않음)
main.live_now, real_ln7 = (lambda job, **k: True), main.live_now
main.q("UPDATE jobs SET status='done' WHERE video_id='chzzk-live-77331-b'")
main.continue_live(main.q("SELECT * FROM jobs WHERE video_id='chzzk-live-77331-b'")[0])
tp = main.q("SELECT * FROM jobs WHERE video_id='chzzk-live-77331-b-p2'")
assert tp and tp[0]["url"].endswith("?b") and [p["video_id"] for p in main.parts_of("chzzk-live-77331-b")] == ["chzzk-live-77331-b", "chzzk-live-77331-b-p2"]
assert [p["video_id"] for p in main.parts_of("chzzk-live-77331")] == ["chzzk-live-77331"] and not main.q("SELECT 1 FROM jobs WHERE video_id='chzzk-live-77331-p2'")
main.live_now = real_ln7
# 같이 보기에는 안 나오고, '다시보기로 메웠으니 녹화본 지우기'(설정)에도 예비는 남김
main.q("UPDATE jobs SET status='done', started=?, live_open='2026-12-22 19:00:00', meta=? WHERE video_id LIKE 'chzzk-live-7733%'", (time.time() - 5000, json.dumps({"duration": 3000})))
mainrow = main.q("SELECT * FROM jobs WHERE video_id='chzzk-live-77331'")[0]
assert [x["title"] for x in main.together(mainrow)] == ["콘서트"] and main.together(main.q("SELECT * FROM jobs WHERE video_id='chzzk-live-77331-b'")[0]) == []  # 다른 채널(5552)만 · 예비는 빼고
main.drop_recordings("2026-12-22 19:00:00", 901)
assert [r["video_id"] for r in main.q("SELECT video_id FROM jobs WHERE sub_id=901 ORDER BY id")] == ["chzzk-live-77331-b", "chzzk-live-77331-b-p2"]
main.chzzk_live, main.CHZZK_LIVE_SEC = real_cl, real_sec
main.q("DELETE FROM jobs WHERE video_id LIKE 'chzzk-live-7733%'")
main.q("DELETE FROM subs WHERE id IN (901, 902)")
main.REC_END.clear()

# ── 2.1.2: 그날 첫 점검 · '지금 점검'은 채널 전체를 견줘 없는 영상을 모두 받음 (그날의 나머지 점검은 최신 것만)
main.q("UPDATE subs SET enabled=0")
main.q("DELETE FROM audits")
main.q("INSERT INTO subs(id, url, name, kinds) VALUES(951, 'https://www.youtube.com/@fullaudit', '전체 점검', 'videos')")
main.q("INSERT INTO subs(id, url, name, kinds) VALUES(952, 'https://chzzk.naver.com/" + "e" * 32 + "', '치지직 점검', 'streams')")
fa = lambda i: f"fa00000000{i}"
main.q("INSERT INTO jobs(video_id,url,title,opts,status,sub_id,kind,meta) VALUES(?,?,'둘','{}','done',951,'videos','{}')", (fa(2), "https://www.youtube.com/watch?v=" + fa(2)))
main.q("INSERT INTO removed(video_id, t) VALUES(?, 1)", (fa(5),))
calls = []
def fake_le(u, limit=None):
    calls.append((u, limit))
    if "chzzk" in u:
        return [], "c", "streams"
    return [{"id": fa(i), "url": "https://www.youtube.com/watch?v=" + fa(i), "title": f"영상 {i}"} for i in range(1, 6)], "x", "videos"  # 최신순
keep = (main.list_entries, main.time.sleep, main.file_issue, main.mark_source_gone, main.fix_thumb, main.recheck_recent)
main.list_entries, main.time.sleep, main.file_issue, main.mark_source_gone, main.fix_thumb, main.recheck_recent = fake_le, (lambda x: None), (lambda j: None), (lambda *a: []), (lambda j: False), (lambda s, done: {})
st = lambda v: (main.q("SELECT status FROM jobs WHERE video_id=?", (v,)) or [{"status": None}])[0]["status"]
last_audit = lambda: json.loads(main.q("SELECT result FROM audits ORDER BY id DESC LIMIT 1")[0]["result"])
main.q("UPDATE subs SET whole=1")  # 2.3.1: 전체 견주기는 '채널 전체 받기'를 켠 구독만
main.run_audit(main.settings())  # 그날 첫 점검 → 전체
r1 = last_audit()
assert r1["full"] and r1["missing_added"] == 3, r1
assert [st(fa(i)) for i in range(1, 6)] == ["queued", "done", "queued", "queued", None]  # 가진 것보다 오래된 영상도 받음 · 화면에서 지운 영상은 빼고
assert ("https://www.youtube.com/@fullaudit/videos", None) in calls and [l for u, l in calls if "chzzk" in u] == [main.AUDIT_DEPTH], calls  # 치지직 생방송 주소는 늘 limit
main.q("DELETE FROM jobs WHERE video_id IN (?,?,?)", (fa(1), fa(3), fa(4)))
main.q("DELETE FROM removed WHERE video_id=?", (fa(5),))  # 지운 영상도 '아는 영상'이라 바닥이 됨 → 잠깐 빼고 봄
calls.clear()
main.run_audit(main.settings())  # 같은 날 두 번째 → 최신 것만 · 가진 것 중 가장 오래된 것보다 새 영상만
r2 = last_audit()
assert not r2["full"] and r2["missing_added"] == 1 and [st(fa(i)) for i in (1, 3, 4)] == ["queued", None, None] and calls[0][1] == main.AUDIT_DEPTH, (r2, calls)
main.q("INSERT INTO removed(video_id, t) VALUES(?, 1)", (fa(5),))
main.audit_now()  # 직접 누른 '지금 점검' → 전체
assert main.STATE.pop("audit_now") and main.STATE.get("audit_full")
main.run_audit(main.settings())
r3 = last_audit()
assert r3["full"] and r3["missing_added"] == 2 and "audit_full" not in main.STATE and [st(fa(i)) for i in (3, 4, 5)] == ["queued", "queued", None]
# 목록에는 있는데 파일이 없어진 받은 영상 · 노래 → 다시 받음 ('원본이 사라짐' 표시가 있어도 받아 봄). 끝난 생방송 녹화만 알리기만
for v, kind, live, meta in (("lostvideo01", "videos", 0, {}), ("lostmusic01", "music", 0, {}), ("lostlive001", "streams", 1, {}), ("lostgone001", "videos", 0, {"source_gone": 1})):
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,kind,live,meta,filepath,retries,error) VALUES(?,?,?,'{}','done',?,?,?,?,5,'옛 안내')",
           (v, "https://www.youtube.com/watch?v=" + v, v, kind, live, json.dumps(meta), "/없는/곳/" + v + ".mp4"))
for i in range(8):  # 멀쩡한 영상 (없어진 것이 절반을 넘지 않게)
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,kind,meta) VALUES(?,?,'멀쩡','{}','done','videos','{}')", (f"finevideo{i:02}", f"https://www.youtube.com/watch?v=finevideo{i:02}"))
lostids = {r["id"] for r in main.q("SELECT id FROM jobs WHERE video_id LIKE 'lost%'")}
main.file_issue = lambda j: "파일 없음 (삭제/이동됨)" if j["id"] in lostids else None
main.run_audit(main.settings())
r4 = last_audit()
assert r4["refetched"] == 3 and "lost_hold" not in r4, r4
assert [st(v) for v in ("lostvideo01", "lostmusic01", "lostlive001", "lostgone001")] == ["queued", "queued", "done", "queued"]
assert main.q("SELECT retries, error, progress FROM jobs WHERE video_id='lostvideo01'")[0] == {"retries": 0, "error": None, "progress": 0}
assert [i["title"] for i in main.audit()["history"][0]["result"]["file_issues"]] == ["lostlive001"]  # 다시 받는 것은 '파일 문제'에서 빠짐
# 절반 넘게 없으면 디스크가 안 붙은 것 → 하나도 다시 받지 않고 알리기만
main.q("UPDATE jobs SET status='done' WHERE video_id LIKE 'lost%'")
main.STATE.pop("audit_cache", None)
main.file_issue = lambda j: "파일 없음 (삭제/이동됨)"
ndone = main.q("SELECT COUNT(*) n FROM jobs WHERE status='done'")[0]["n"]
main.run_audit(main.settings())
r5 = last_audit()
assert r5["lost_hold"] == ndone and "refetched" not in r5 and st("lostvideo01") == "done" and main.q("SELECT COUNT(*) n FROM jobs WHERE status='done'")[0]["n"] == ndone, r5
main.list_entries, main.time.sleep, main.file_issue, main.mark_source_gone, main.fix_thumb, main.recheck_recent = keep
# 같은 영상 찾기: 반주 판(Inst.) 같은 다른 판은 같은 영상이 아님 · 괄호 속 덧말만 다른 것은 그대로 같은 영상
for v, title in (("dupsong0001", "Night Walk"), ("dupsong0002", "Night Walk (Inst.)"), ("dupsong0003", "별이 뜨는 밤 (자막)"), ("dupsong0004", "별이 뜨는 밤")):
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,kind,meta,finished) VALUES(?,?,?,'{}','done','music',?,1)", (v, "https://www.youtube.com/watch?v=" + v, title, json.dumps({"duration": 282.1})))
dg = [sorted(i["title"] for i in grp["items"]) for grp in main.dupes()["groups"] if any(i["title"].startswith(("Night", "별이")) for i in grp["items"])]
assert dg == [["별이 뜨는 밤", "별이 뜨는 밤 (자막)"]], dg
main.q("DELETE FROM jobs WHERE video_id LIKE 'dupsong%'")
main.q("DELETE FROM jobs WHERE video_id LIKE 'fa0000%' OR video_id LIKE 'lost%' OR video_id LIKE 'finevideo%'")
main.q("DELETE FROM subs WHERE id IN (951, 952)")
main.q("DELETE FROM removed WHERE video_id=?", (fa(5),))
main.q("UPDATE subs SET enabled=1")

# ── 2.1.3 ───────────────────────────────────────────────────────────────────
jrow = lambda vid: (main.q("SELECT * FROM jobs WHERE video_id=?", (vid,)) or [None])[0]
# 기록: 깨진 글자(UTF-8 이 아닌 파일 이름 등)가 섞여도 오류 없이 남고, 상태 화면이 보낼 수 있는 글자가 됨
main.log("건너뜀 " + os.fsdecode(b"2026-01-01 - \xb0\xa1 [abcdefghijk].mp4"))
assert json.dumps({"m": main.LOG[0]["msg"]}, ensure_ascii=False).encode() and "건너뜀 2026-01-01" in main.LOG[0]["msg"]
# 저장 폴더 읽기: 이름이 깨진 파일 하나 때문에 통째로 멈추지 않음 (그 파일만 건너뛰고 나머지는 넣음)
bd = os.path.join(main.OUT, "YouTube", "깨진 이름"); os.makedirs(bd, exist_ok=True)
for name in ("2026-12-07 - 임시 [badname0001].mp4", "2026-12-08 - 멀쩡한 파일 [goodname001].mp4"):
    ff(*SRC, "-t", "2", *ENC, os.path.join(bd, name))
    os.utime(os.path.join(bd, name), (time.time() - 3600,) * 2)
os.rename(os.path.join(bd, "2026-12-07 - 임시 [badname0001].mp4"), os.path.join(os.fsencode(bd), b"2026-12-07 - \xb0\xa1\xb3\xaa [badname0001].mp4"))
res = main.scan_library()
assert res and res.get("skipped", 0) >= 1 and jrow("goodname001") and not jrow("badname0001"), res
os.remove(os.path.join(os.fsencode(bd), b"2026-12-07 - \xb0\xa1\xb3\xaa [badname0001].mp4"))
main.q("DELETE FROM jobs WHERE video_id='goodname001'")
shutil.rmtree(bd)
# 폴더 값에 NUL: 받지 않고, 이미 저장돼 있어도 켤 때 하는 일(임시 파일 치우기 · 폴더 훑기)이 멈추지 않음 (예전엔 치튜브가 아예 안 켜졌음)
assert fails(lambda: main.safe_dir("x\0y"), "잘못된 경로")
assert main.restore({"app": "chitube", "settings": {"folder": "x\0"}, "subs": [{"url": "https://www.youtube.com/@nulfolder", "folder": "y\0"}]})["settings"] == 0
assert main.q("SELECT folder FROM subs WHERE url='https://www.youtube.com/@nulfolder'") == [{"folder": None}]
main.q("DELETE FROM subs WHERE url='https://www.youtube.com/@nulfolder'")
main.q("INSERT OR REPLACE INTO settings(key, value) VALUES('music_folder', ?)", ("노래\0",))
assert all("\0" not in r for r in main.library_roots())
main.sweep_temp()
main.q("DELETE FROM settings WHERE key='music_folder'")
# 받은 파일 검사: '검사하지 못함'(느린 NAS 의 시간 초과)은 '멀쩡함'과 다른 답 → 다시 받기가 확인 못 한 새 파일로 기존 파일을 바꾸지 않게
real_pd = main.probe_duration
main.probe_duration = lambda p: (_ for _ in ()).throw(main.subprocess.TimeoutExpired("ffprobe", 1))
assert main.check_file("x") == (None, None)
main.probe_duration = real_pd
# 조각 합치기 ↔ 뒤에서 도는 '녹화 다시 정리': 합치는 동안엔 조각 전부가 '합치는 중' → 정리가 끼어들지 않음
# (예전엔 정리가 합치기보다 늦게 끝나면 합친 파일을 1번째 조각만으로 덮었음 — 나머지 조각은 이미 지운 뒤)
m1, m2 = f"{d}/합3 [chzzk-live-7103].mp4", f"{d}/합3 [chzzk-live-7103-p2].mp4"
for vid, p_ in (("chzzk-live-7103", m1), ("chzzk-live-7103-p2", m2)):
    ff(*SRC, "-t", "5", *ENC, p_)
    main.q("INSERT INTO jobs(video_id,url,title,opts,live,status,filepath,meta) VALUES(?,'u','합칠 방송 3','{}',1,'done',?,?)", (vid, p_, json.dumps({"unsaved": "공간이 모자람", "unsaved_n": 1})))
mids = [jrow(v)["id"] for v in ("chzzk-live-7103", "chzzk-live-7103-p2")]
during, tidied = [], []
real_ps, real_fk = main.probe_streams, main.finish_kept
main.finish_kept = lambda job, path, rec=None: tidied.append(job["id"]) or path
def spy(p_):
    if not during:
        during.append(set(main.MERGING))
        for i in mids:
            main.finish_resumed(i)  # 이때 정리 스레드가 끼어듦
    return real_ps(p_)
main.probe_streams = spy
late, real_mc = [], main.merge_chat
main.merge_chat = lambda *a_, **k: late.append(set(main.MERGING))  # 합친 파일을 놓은 뒤(조각을 지우기 전)에 불림
assert main.merge_parts(mids[0]) == {"merged": 2}
main.probe_streams, main.merge_chat = real_ps, real_mc
assert during == [set(mids)] and tidied == [] and not main.MERGING and not main.SAVING and abs(main.probe_duration(m1) - 10) < 1, (during, tidied)
assert late == [set(mids)]  # 합친 파일을 놓은 뒤 나머지 조각을 지우는 동안에도 '합치는 중' (그사이 정리가 끼어들어 지운 조각을 되살리지 않게)
assert "unsaved" not in meta_of("chzzk-live-7103") and "unsaved_n" not in meta_of("chzzk-live-7103")  # 합친 파일은 새 mp4 → '정리하지 못함' 알림을 남기지 않음
main.finish_resumed(mids[0])  # 합치기가 끝난 뒤에는 정리할 수 있음
assert tidied == [mids[0]] and not main.SAVING
main.finish_kept = real_fk
main.q("DELETE FROM jobs WHERE video_id LIKE 'chzzk-live-7103%'")
# 다시보기로 메운 뒤 끊긴 녹화본 지우기(설정): 다시보기가 녹화본보다 짧거나 길이를 모르면 지우지 않음
dr = f"{d}/녹화 [chzzk-live-7201].mp4"
open(dr, "wb").write(b"x")
main.q("INSERT INTO jobs(video_id,url,title,opts,live,status,filepath,live_open,sub_id,meta) VALUES('chzzk-live-7201','u','끊긴 방송','{}',1,'done',?,'2026-12-23 20:00:00',955,?)",
       (dr, json.dumps({"rec": {"len": 3600}})))
main.drop_recordings("2026-12-23 20:00:00", 955, 3000)  # 다시보기 50분 < 녹화 60분
main.drop_recordings("2026-12-23 20:00:00", 955, 0)     # 길이를 모름
assert os.path.exists(dr) and jrow("chzzk-live-7201")
main.q("UPDATE jobs SET meta='{}' WHERE video_id='chzzk-live-7201'")
main.drop_recordings("2026-12-23 20:00:00", 955, 9999)  # 녹화본의 길이를 모름 → 견줄 수 없으니 지우지 않음
assert os.path.exists(dr) and jrow("chzzk-live-7201")
main.q("UPDATE jobs SET meta=? WHERE video_id='chzzk-live-7201'", (json.dumps({"rec": {"len": 3600}}),))
main.drop_recordings("2026-12-23 20:00:00", 955, 3595)  # 10초까지는 같은 것으로
assert not os.path.exists(dr) and not jrow("chzzk-live-7201")
# 비밀번호: 넣어 본 요청(비밀번호 · 지어낸 쿠키)은 맞든 틀리든 한 줄로 서서 확인, 틀리면 1초 뒤 답 → 동시에 많이 넣어 봐도 1초에 하나.
# 로그인한 브라우저(맞는 쿠키)와 아무것도 안 넣은 첫 요청은 기다리지 않음
import asyncio as _aio, base64 as _b64
real_pw, real_ck, real_asleep = main.PASSWORD, main.AUTH_COOKIE, main.asyncio.sleep
main.PASSWORD = "비밀 2"
main.AUTH_COOKIE = main.auth_cookie(main.PASSWORD)
# 쿠키는 서버만 아는 열쇠(config/auth.key)로 만든 값 — 비밀번호만으로는 계산할 수 없음 (예전엔 계산돼서, 쿠키를 지어내 넣어 보는 것으로 비밀번호를 늦춤 없이 맞혀 볼 수 있었음)
assert main.AUTH_COOKIE != "chitube=" + main.hmac.new(main.PASSWORD.encode(), b"chitube", main.hashlib.sha256).hexdigest()
assert main.auth_cookie("비밀 2") == main.AUTH_COOKIE != main.auth_cookie("비밀 3")  # 다시 켜도 같은 값 (로그인이 이어짐) · 비밀번호를 바꾸면 달라짐
assert os.path.getsize(os.path.join(main.CONFIG, "auth.key")) == 32 and os.stat(os.path.join(main.CONFIG, "auth.key")).st_mode & 0o777 == 0o600
naps = []
async def nap(x):
    naps.append(x)
    await real_asleep(0.15)
main.asyncio.sleep = nap
basic = lambda pw: ("authorization", "Basic " + _b64.b64encode(f"x:{pw}".encode()).decode())
async def knock(headers, tag=None, order=None):
    sent = []
    async def recv():
        return {"type": "http.request", "body": b""}
    async def send(m):
        sent.append(m)
    async def inner(scope, receive, send_):
        await send_({"type": "http.response.start", "status": 200, "headers": []})
    await main.Guard(inner)({"type": "http", "method": "GET", "path": "/api/x", "headers": [(k.encode(), v.encode("latin-1")) for k, v in [("host", "nas"), *headers]]}, recv, send)
    if order is not None:
        order.append(f"{tag} {sent[0]['status']}")
    return sent[0]["status"]
def one(*headers):
    async def go():
        main.AUTH_SLOW = main.asyncio.Lock()  # asyncio.run 마다 새 루프 → 자물쇠도 새로
        return await knock(headers)
    return _aio.run(go())
assert one() == 401 and naps == []                                             # 아무것도 안 넣은 첫 요청은 바로 401 (브라우저가 로그인 창을 띄움)
assert one(("cookie", "chitube=" + "0" * 64)) == 401 and naps == [1]           # 지어낸 쿠키 (예전엔 늦추지 않아 마음껏 넣어 볼 수 있었음)
assert one(basic("틀림")) == 401 and naps == [1, 1]
assert one(basic("비밀 2")) == 200 and one(("cookie", main.AUTH_COOKIE)) == 200 and naps == [1, 1]  # 맞으면 기다리지 않음
async def race():
    main.AUTH_SLOW, order = main.asyncio.Lock(), []
    await _aio.gather(knock([basic("틀림")], "틀림", order), knock([basic("비밀 2")], "맞음", order), knock([("cookie", main.AUTH_COOKIE)], "쿠키", order))
    return order
assert _aio.run(race()) == ["쿠키 200", "틀림 401", "맞음 200"]  # 맞는 비밀번호도 먼저 온 틀린 답 뒤에 줄을 섬 (예전엔 바로 나가서, 동시에 넣어 보면 늦추는 게 소용없었음)
main.PASSWORD, main.AUTH_COOKIE, main.asyncio.sleep = real_pw, real_ck, real_asleep
main.AUTH_SLOW = main.asyncio.Lock()
# 점검: 유튜브 탭 목록에 나온 영상은 종류를 그 탭에 맞춤 → 폴더에서 읽어 들인 지난 방송('영상'으로 들어옴) · 세로로 한 방송('숏츠'로 들어옴)을
# 제 탭에 없다고 '원본 사라짐'으로 잘못 표시하지 않음 (실제 서버: 유튜브 목록 855개 = 받은 영상 855개인 채널에 '사라짐' 표시가 붙었음)
main.q("UPDATE subs SET enabled=0")
main.q("DELETE FROM audits")
main.q("INSERT INTO subs(id, url, name, kinds) VALUES(961, 'https://www.youtube.com/@kindfix', '종류 맞춤', 'videos,shorts,streams')")
def J(vid, kind, day, **m):
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,sub_id,kind,meta) VALUES(?,?,?,'{}','done',961,?,?)",
           (vid, "https://www.youtube.com/watch?v=" + vid, vid, kind, json.dumps({"upload_date": day, "imported": 1} | m)))
J("kfvideo0001", "videos", "20261201"); J("kfvideo0002", "videos", "20261210")
J("kfstream001", "videos", "20261205")  # 지난 방송인데 '영상'으로 읽어 들임 (유튜브는 라이브 탭에 둠)
J("kfvlive0001", "shorts", "20261206")  # 세로로 한 짧은 방송인데 '숏츠'로 읽어 들임 (라이브 탭)
J("kfshort0001", "shorts", "20261203"); J("kfshort0002", "shorts", "20261208")
J("kfsong00001", "music", "20261204")   # 채널에 올라온 노래 (동영상 탭 · 종류는 노래 그대로)
J("kfgone00001", "videos", "20261207")  # 진짜로 채널에서 사라진 영상
main.q("UPDATE jobs SET meta=json_set(meta, '$.source_gone', 1) WHERE video_id='kfstream001'")  # 2.1.2 가 잘못 붙인 표시
ent = lambda *ids: [{"id": i, "url": "https://www.youtube.com/watch?v=" + i, "title": i} for i in ids]
tabs_ = {"/videos": ent("kfvideo0002", "kfsong00001", "kfvideo0001"), "/shorts": ent("kfshort0002", "kfshort0001"), "/streams": ent("kfvlive0001", "kfstream001")}
keep = (main.list_entries, main.time.sleep, main.file_issue, main.fix_thumb, main.recheck_recent)
main.list_entries = lambda u, limit=None: next((tabs_[k], "x", k[1:]) for k in tabs_ if u.endswith(k))
main.time.sleep, main.file_issue, main.fix_thumb, main.recheck_recent = (lambda x: None), (lambda j: None), (lambda j: False), (lambda s, done: {})
kind_of = lambda v: jrow(v)["kind"]
gone_of = lambda v: meta_of(v).get("source_gone")
main.run_audit(main.settings())
r = last_audit()
assert r["full"] and r["kinds_fixed"] == 2 and r["missing_added"] == 0, r
assert [kind_of(v) for v in ("kfstream001", "kfvlive0001", "kfsong00001", "kfvideo0001", "kfshort0001")] == ["streams", "streams", "music", "videos", "shorts"]
assert not gone_of("kfstream001") and not gone_of("kfvlive0001") and gone_of("kfgone00001") and [g["title"] for g in r["gone"]] == ["kfgone00001"], r["gone"]
assert main.tabs("961")["streams"] == 2  # 스트리머 페이지의 생방송 탭 · 달력에도 제자리로
main.run_audit(main.settings())  # 다시 돌려도 그대로 (같은 날 두 번째 = 최신 것만 보는 점검)
assert not last_audit()["full"] and not last_audit().get("kinds_fixed") and kind_of("kfstream001") == "streams" and gone_of("kfgone00001")
# 한 탭을 읽다 실패한 채널은 '사라짐'을 표시하지 않음 (못 읽은 탭에 있는 영상일 수 있음)
main.q("UPDATE jobs SET kind='videos', meta=json_remove(meta, '$.source_gone') WHERE video_id IN ('kfstream001', 'kfgone00001')")
def le_fail(u, limit=None):
    if u.endswith("/streams"):
        raise RuntimeError("잠깐 연결이 끊김")
    return next((tabs_[k], "x", k[1:]) for k in tabs_ if u.endswith(k))
main.list_entries = le_fail
main.run_audit(main.settings())
assert not gone_of("kfstream001") and not gone_of("kfgone00001") and last_audit()["subs"][0]["error"]
# 폴더에서 읽어 들인 숏츠 고치기(2.1.1): 채널 목록에서 본 적 있는 영상은 탭이 기준이라 건드리지 않음 (안 그러면 점검이 맞춘 종류를 한 시간 뒤 되돌림)
J("kfportrait1", "videos", "20261209", duration=40, resolution="1080x1920")
J("kfportrait2", "videos", "20261209", duration=40, resolution="1080x1920")
main.q("UPDATE jobs SET list_title='목록에서 본 제목' WHERE video_id='kfportrait1'")
main.scan_library()
assert kind_of("kfportrait1") == "videos" and kind_of("kfportrait2") == "shorts"
# 유튜브가 막는 중이라 견주지 못한 날은 '오늘 전체를 봤음'으로 적지 않음 → 다음 점검이 다시 전체를 봄 (예전엔 그날은 전체 견주기를 건너뛰었음)
main.q("DELETE FROM audits")
main.list_entries = lambda u, limit=None: next((tabs_[k], "x", k[1:]) for k in tabs_ if u.endswith(k))
real_paused, main.paused = main.paused, lambda: True
main.run_audit(main.settings())
assert not last_audit()["full"] and "건너뜀" in last_audit()["aborted"]
main.paused = real_paused
main.run_audit(main.settings())
assert last_audit()["full"]
main.list_entries, main.time.sleep, main.file_issue, main.fix_thumb, main.recheck_recent = keep
main.q("DELETE FROM jobs WHERE video_id LIKE 'kf%'")
main.q("DELETE FROM subs WHERE id=961")
# 새로 올라온 영상이 밀린 영상보다 먼저: 전체 견주기가 넣는 옛 영상(탭의 최신 30개 밖) · 없어진 파일 다시 받기는 뒤 순서
# (예전엔 옛 영상 수백 개가 줄 앞에 서서, 그 뒤에 올라온 새 영상은 하루 한도가 100개면 며칠 뒤에야 받았음)
main.q("DELETE FROM audits")
main.q("INSERT INTO subs(id, url, name, kinds) VALUES(963, 'https://www.youtube.com/@backlog', '밀린 채널', 'videos')")
main.q("UPDATE subs SET whole=1 WHERE name='밀린 채널'")
ids40 = [f"bl{i:09}" for i in range(40)]  # 최신순
main.q("INSERT INTO jobs(video_id,url,title,opts,status,kind,sub_id,meta,filepath) VALUES('lostpri0001','https://www.youtube.com/watch?v=lostpri0001','없어진 파일','{}','done','videos',963,'{}','/없는/곳/x.mp4')")
main.list_entries, main.time.sleep, main.fix_thumb, main.recheck_recent = (lambda u, limit=None: (ent(*ids40), "x", "videos")), (lambda x: None), (lambda j: False), (lambda s, done: {})
main.file_issue = lambda j: "파일 없음 (삭제/이동됨)" if j["video_id"] == "lostpri0001" else None
main.run_audit(main.settings())
assert last_audit()["full"] and last_audit()["missing_added"] == 40 and last_audit()["refetched"] == 1, last_audit()
assert [jrow(v)["pri"] for v in (ids40[0], ids40[29], ids40[30], ids40[39], "lostpri0001")] == [0, 0, -1, -1, -1]
main.add_entries(ent("blnewupload"), "videos", 963)  # 그 뒤에 올라온 새 영상 (구독 확인이 넣음)
order = [j["video_id"] for j in main.jobs(status="queued", sub="963", per=300)["jobs"]]
assert order.index(ids40[29]) < order.index("blnewupload") < min(order.index(ids40[30]), order.index("lostpri0001")), order
# 폴더를 다 읽지 못한 점검(다른 곳에서 읽는 중)은 없어진 파일 다시 받기를 건너뜀 — 옮겨 둔 파일을 없어진 것으로 보지 않게
main.q("UPDATE jobs SET status='done', pri=0 WHERE video_id='lostpri0001'")
main.SCAN_LOCK.acquire()
main.run_audit(main.settings())
main.SCAN_LOCK.release()
assert last_audit().get("lost_wait") == 1 and "refetched" not in last_audit() and jrow("lostpri0001")["status"] == "done", last_audit()
# 점검하는 사이 지운 구독은 대기에 넣지 않음 (예전엔 지운 구독의 영상이 계속 들어왔음)
main.q("INSERT INTO subs(id, url, name, kinds) VALUES(964, 'https://www.youtube.com/@gonesub', '지울 채널', 'videos')")
def le_del(u, limit=None):
    if "gonesub" in u:
        main.q("DELETE FROM subs WHERE id=964")  # 목록을 받아 오는 사이 사용자가 구독을 지움
        return ent("delsub00001"), "x", "videos"
    return ent(*ids40), "x", "videos"
main.list_entries = le_del
main.run_audit(main.settings())
assert not jrow("delsub00001")
main.list_entries, main.time.sleep, main.file_issue, main.fix_thumb, main.recheck_recent = keep
main.q("DELETE FROM jobs WHERE video_id LIKE 'bl%' OR video_id='lostpri0001'")
main.q("DELETE FROM subs WHERE id=963")
# 켠 뒤 '폴더를 다 읽을 때까지 받기 기다리기'는 일꾼을 띄우기 전에 걸어 둠 (예전엔 일꾼이 먼저 떠서 대기 영상 몇 개를 받기 시작했음)
import inspect
src = inspect.getsource(main.lifespan)
assert src.index('STATE["scan_wait"]') < src.index('start(f"다운로드')
# 다가오는 방송: 구독 확인이 실제로 지나는 길(list_entries → add_entries)에서도 적힘
# (예전엔 목록을 읽는 곳에서 예정된 방송을 먼저 빼 버려, 달력의 예정된 방송이 실제로는 한 번도 적히지 않았음)
main.q("INSERT INTO subs(id, url, name, kinds) VALUES(962, 'https://www.youtube.com/@upc', '예정 채널', 'streams')")
real_ei = main.yt_dlp.YoutubeDL.extract_info
main.yt_dlp.YoutubeDL.extract_info = lambda self, url, download=False, **k: {"channel": "예정 채널", "entries": [
    {"id": "upcoming0001", "url": "https://www.youtube.com/watch?v=upcoming0001", "title": "내일 방송", "live_status": "is_upcoming", "release_timestamp": int(time.time()) + 3600},
    {"id": "waslive0001", "url": "https://www.youtube.com/watch?v=waslive0001", "title": "지난 방송", "live_status": "was_live"}]}
assert main.enqueue("https://www.youtube.com/@upc/streams", 962, 15)[0] == 1
main.yt_dlp.YoutubeDL.extract_info = real_ei
assert [u["video_id"] for u in main.upcoming()] == ["upcoming0001"] and jrow("waslive0001") and not jrow("upcoming0001")
main.delete_sub(962)
main.q("DELETE FROM jobs WHERE video_id='waslive0001'")
main.q("UPDATE subs SET enabled=1")
# 폴더 읽기: 다시 받으려고 대기 · 오류로 있던 영상의 파일이 제자리에 돌아와 있으면(디스크가 다시 붙음) 그 파일로 완료
# (예전엔 목록의 모든 경로를 '아는 파일'로 건너뛰어, 원본이 사라진 영상은 파일이 있는데도 오류로 남았음)
rd = os.path.join(main.OUT, "YouTube", "돌아온 채널"); os.makedirs(rd, exist_ok=True)
back, race = os.path.join(rd, "2026-12-09 - 돌아온 파일 [backfile001].mp4"), os.path.join(rd, "2026-12-10 - 읽는 사이 [racefile001].mp4")
for f in (back, race):
    ff(*SRC, "-t", "2", *ENC, f)
    os.utime(f, (time.time() - 3600,) * 2)
main.q("INSERT INTO jobs(video_id,url,title,opts,status,error,filepath,meta) VALUES('backfile001','https://www.youtube.com/watch?v=backfile001','돌아온 파일','{}','error','원본이 사라짐',?,'{}')", (back,))
# 읽는 사이(이번 읽기를 시작한 뒤) 구독 확인이 대기에 넣은 영상도 그 파일로 완료 (예전엔 지나쳐서, 다 읽은 뒤 있는 영상을 또 받으러 갔음)
real_fm = main.file_meta
def late(p_, m, near):
    main.q("INSERT OR IGNORE INTO jobs(video_id,url,title,opts,status) VALUES(?,?,'읽는 사이 대기에 들어온 영상','{}','queued')", (m[4], "https://www.youtube.com/watch?v=" + m[4]))
    return real_fm(p_, m, near)
main.file_meta = late
main.scan_library()
main.file_meta = real_fm
assert (jrow("backfile001")["status"], jrow("backfile001")["filepath"], jrow("backfile001")["error"]) == ("done", back, None)
assert (jrow("racefile001")["status"], jrow("racefile001")["filepath"], jrow("racefile001")["title"]) == ("done", race, "읽는 사이 대기에 들어온 영상")
main.q("DELETE FROM jobs WHERE video_id IN ('backfile001', 'racefile001')")
shutil.rmtree(rd)
# 목록 백업 · 되살리기: 빈 목록은 백업하지 않음 · 비어 있는 목록은 없는 것과 같게 되살림 · 가운데가 깨진 백업은 건너뜀 · 날짜가 새 것부터
keep_env = (main.DB, main.BACKUP_DIR, main.OUT, main.EVENTS)
good_db, n0 = main.DB, main.q("SELECT COUNT(*) n FROM jobs")[0]["n"]
main.BACKUP_DIR, main.OUT = tempfile.mkdtemp(), tempfile.mkdtemp()
good = main.backup_db(force=True)
side = os.path.join(main.OUT, ".chitube-backup")
side_good = os.path.join(side, os.path.basename(good))
size0 = os.path.getsize(side_good)
blank = os.path.join(tempfile.mkdtemp(), "app.db")  # 받는 폴더를 잘못 잡은 채 한 번 켠 새 설치 = 빈 목록
main.DB, main.BACKUP_DIR = blank, tempfile.mkdtemp()
main.init_db()
assert n0 > 0 and main.backup_db(force=True) is None and os.path.getsize(side_good) == size0  # 끌 때 그날의 멀쩡한 백업을 덮지 않음
main.EVENTS = os.path.join(tempfile.mkdtemp(), "events.jsonl")
main.repair_db()  # 받는 폴더를 바로잡고 다시 켬 → 비어 있는 목록은 없는 것과 같게 백업으로 시작
assert main.q("SELECT COUNT(*) n FROM jobs")[0]["n"] == n0 and "비어 있어" in main.events()[0]["msg"] and not os.path.exists(blank + "-wal"), main.events()
raw = bytearray(open(side_good, "rb").read())
raw[len(raw) // 2:len(raw) // 2 + 400] = os.urandom(400)
open(os.path.join(side, "chitube-29991231.db.gz"), "wb").write(raw)  # 날짜는 더 새것인데 가운데가 깨진 백업
main.DB, main.EVENTS = os.path.join(tempfile.mkdtemp(), "app.db"), os.path.join(tempfile.mkdtemp(), "events.jsonl")
main.repair_db()  # 예전엔 여기서 오류가 나 치튜브가 켜지지 않았음
assert main.q("SELECT COUNT(*) n FROM jobs")[0]["n"] == n0 and os.path.basename(good) in main.events()[0]["msg"], main.events()
main.DB = good_db  # 받는 폴더의 사본이 오래된 채 멈춰 있어도, 설정 폴더의 더 새 백업으로 되돌림 (예전엔 받는 폴더 것부터 봤음)
main.q("INSERT INTO jobs(video_id,url,title,status,opts) VALUES('newerbackup','u','새 백업에만 있는 영상','done','{}')")
main.BACKUP_DIR, main.OUT = tempfile.mkdtemp(), tempfile.mkdtemp()
newer = main.backup_db(force=True)
side2 = os.path.join(main.OUT, ".chitube-backup")
os.remove(os.path.join(side2, os.path.basename(newer)))
shutil.copy(side_good, os.path.join(side2, "chitube-20200101.db.gz"))
main.q("DELETE FROM jobs WHERE video_id='newerbackup'")
broken = os.path.join(tempfile.mkdtemp(), "app.db")
open(broken, "wb").write("깨진 파일".encode() * 500)
main.DB, main.EVENTS = broken, os.path.join(tempfile.mkdtemp(), "events.jsonl")
main.repair_db()
assert main.q("SELECT 1 FROM jobs WHERE video_id='newerbackup'") and os.path.basename(newer) in main.events()[0]["msg"], main.events()
main.DB, main.BACKUP_DIR, main.OUT, main.EVENTS = keep_env
# 같은 영상 찾기: 길이가 10초 칸의 경계에 걸친 짝도 번호 순서와 상관없이 찾음 (예전엔 더 짧은 쪽의 번호가 클 때 놓쳤음)
for vid, sec in (("dupbkt00001", 120.2), ("dupbkt00002", 119.6)):
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,meta,finished) VALUES(?,?,'경계에 걸친 영상','{}','done',?,1)", (vid, "https://www.youtube.com/watch?v=" + vid, json.dumps({"duration": sec})))
assert any(len(g["items"]) == 2 and g["items"][0]["title"] == "경계에 걸친 영상" for g in main.dupes()["groups"])
main.q("DELETE FROM jobs WHERE video_id LIKE 'dupbkt%'")
# 치지직: 다시보기의 방송 시작 시각을 못 물어봤으면 이번엔 받지 않고 다음에 다시 판단 (예전엔 '녹화하지 않은 방송'으로 보고 받았음)
cid = "c" * 32
main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,live_open) VALUES('chzzk-live-7301',?,'녹화','{}','done',1,'2026-12-23 20:00:00')", ("https://chzzk.naver.com/live/" + cid,))
real_ro, main.replay_open = main.replay_open, lambda no: (_ for _ in ()).throw(RuntimeError("잠깐 연결이 끊김"))
assert [main.recorded_replay(cid, {"videoNo": 99887766, "videoType": "REPLAY"}) for _ in range(3)] == [True, True, False]  # 세 번 연달아 안 되면 받음 (조용히 영영 건너뛰지 않게)
main.replay_open = real_ro
main.q("DELETE FROM jobs WHERE video_id='chzzk-live-7301'")
# 2.1.2 가 이미 대기에 넣어 둔 밀린 영상: 올린 뒤 처음 켤 때 한 번 뒤 순서로 (안 그러면 새 영상이 여전히 그 뒤에 섬). 직접 넣은 것 · 맨 앞으로 한 것 · 녹화는 그대로
import sqlite3 as _sq
c_ = _sq.connect(main.DB); c_.execute("PRAGMA user_version=0"); c_.commit(); c_.close()
for vid, sid, pri, live in (("uvsub00001", 5, 0, 0), ("uvmanual01", None, 0, 0), ("uvtop00001", 5, 7, 0), ("uvlive0001", 5, 0, 1)):
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,sub_id,pri,live) VALUES(?,?,'t','{}','queued',?,?,?)", (vid, "https://www.youtube.com/watch?v=" + vid, sid, pri, live))
main.init_db()
assert [jrow(v)["pri"] for v in ("uvsub00001", "uvmanual01", "uvtop00001", "uvlive0001")] == [-1, 0, 7, 0]
main.q("UPDATE jobs SET pri=0 WHERE video_id='uvsub00001'")
main.init_db()  # DB 마다 한 번만 — 그 뒤에 들어온 새 영상을 뒤로 보내지 않음
assert jrow("uvsub00001")["pri"] == 0
main.q("DELETE FROM jobs WHERE video_id LIKE 'uv%'")
# '원본 사라짐': 종류가 짐작인 영상(읽어 들였고 아직 어느 목록에서도 못 본 것)은 탭을 전부 끝까지 읽은 점검에서만 표시
main.q("INSERT INTO subs(id, url, name, kinds) VALUES(965, 'https://www.youtube.com/@onlyvideos', '동영상만 구독', 'videos')")
def J2(vid, day, **m):
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,sub_id,kind,meta) VALUES(?,?,?,'{}','done',965,'videos',?)", (vid, "https://www.youtube.com/watch?v=" + vid, vid, json.dumps({"upload_date": day} | m)))
J2("ovlisted001", "20261201", imported=1); J2("ovlisted002", "20261210", imported=1)
J2("ovstream001", "20261205", imported=1, source_gone=1)  # 지난 방송(동영상 탭에는 없음)인데 '영상'으로 읽어 들임 — 2.1.2 가 붙인 표시
J2("ovtrue00001", "20261206")                             # 치튜브가 받은 영상(짐작이 아님)이 목록에서 빠짐 = 진짜로 사라짐
seen_ = {"ovlisted001", "ovlisted002"}
titles = lambda sure: [g["title"] for g in main.mark_source_gone(965, "videos", seen_, sure)]
assert titles(None) == ["ovtrue00001"] and not gone_of("ovstream001") and gone_of("ovtrue00001")  # 탭 일부만 받는 구독: 짐작인 영상은 표시하지 않고, 붙어 있던 표시는 지움
assert titles(False) == ["ovtrue00001"] and not gone_of("ovstream001")                               # 최신 것만 읽은 점검: 새로 표시하지 않음
assert titles(True) == ["ovstream001", "ovtrue00001"] and gone_of("ovstream001")                     # 탭을 전부 끝까지 읽음: 표시함
assert titles(False) == ["ovstream001", "ovtrue00001"]                                               # 이미 표시된 것은 그대로 알림
main.q("DELETE FROM jobs WHERE video_id LIKE 'ov%'")
main.q("DELETE FROM subs WHERE id=965")
# 점검 안에서 부르는 폴더 읽기가 실패해도 점검의 나머지는 그대로 하고, '오늘 전체를 봤음'도 그대로 (그 때문에 채널 전체를 또 읽지 않게)
main.q("UPDATE subs SET enabled=0")
main.q("INSERT INTO subs(id, url, name, kinds) VALUES(966, 'https://www.youtube.com/@scanfail', '폴더 읽기 실패', 'videos')")
main.q("DELETE FROM audits")
keep = (main.list_entries, main.time.sleep, main.file_issue, main.fix_thumb, main.recheck_recent, main.scan_library)
main.list_entries, main.time.sleep, main.file_issue, main.fix_thumb, main.recheck_recent = (lambda u, limit=None: ([], "x", "videos")), (lambda x: None), (lambda j: None), (lambda j: False), (lambda s, done: {})
main.scan_library = lambda *a, **k: (_ for _ in ()).throw(_sq.OperationalError("database is locked"))
main.run_audit(main.settings())
r = last_audit()
assert r["full"] and "aborted" not in r and "files_checked" in r and "lost_wait" in r and "refetched" not in r, r
main.list_entries, main.time.sleep, main.file_issue, main.fix_thumb, main.recheck_recent, main.scan_library = keep
main.q("DELETE FROM subs WHERE id=966")
main.q("UPDATE subs SET enabled=1")
# 일부러 전부 지운 목록(쓰던 흔적 = 설정이 남아 있음)은 빈 목록이어도 그대로 둠: 켤 때 옛 백업으로 되살리지 않고, 백업도 함
keep_env = (main.DB, main.BACKUP_DIR, main.OUT, main.EVENTS)
main.BACKUP_DIR, main.OUT = tempfile.mkdtemp(), tempfile.mkdtemp()
assert main.backup_db(force=True)  # 받는 폴더에 예전 목록의 백업이 있음
cleared = os.path.join(tempfile.mkdtemp(), "app.db")
main.DB, main.EVENTS, main.BACKUP_DIR = cleared, os.path.join(tempfile.mkdtemp(), "events.jsonl"), tempfile.mkdtemp()
main.init_db()
main.q("INSERT OR REPLACE INTO settings(key, value) VALUES('hold', '1')")
main.repair_db()
assert main.q("SELECT COUNT(*) n FROM jobs")[0]["n"] == 0 and not main.events()
assert main.backup_db(force=True)
main.DB, main.BACKUP_DIR, main.OUT, main.EVENTS = keep_env

# 게시글 (2.5.0): 읽기 · 날짜 어림 · 차례 · 고친 글 · 원본 사라짐 · 사진 · 화면에 주는 것
import datetime, io, types
now_ = datetime.datetime(2026, 12, 30, 12).timestamp()
assert [main.post_when(x, now_)[1] for x in ("3시간 전", "2 days ago", "3주 전", "2개월 전(수정됨)", "1 year ago (edited)", "")] == [0, 0, 1, 1, 2, 0]
assert time.strftime("%Y-%m", time.localtime(main.post_when("2 months ago", now_)[0])) == "2026-10" and time.strftime("%Y", time.localtime(main.post_when("13개월 전", now_)[0])) == "2025"
pth = lambda i, ago="1일 전", att=None, **k: {"backstagePostThreadRenderer": {"post": {"backstagePostRenderer": {"postId": f"Ugkxtest{i:04d}", "publishedTimeText": {"runs": [{"text": ago}]},
      "contentText": {"runs": [{"text": f"글 {i} "}, {"text": "https://exam…", "navigationEndpoint": {"urlEndpoint": {"url": "https://www.youtube.com/redirect?q=https%3A%2F%2Fexample.com%2Fa"}}}]}, **({"backstageAttachment": att} if att else {}), **k}}}}
pim = lambda u: {"backstageImageRenderer": {"image": {"thumbnails": [{"url": u + "=s288-c-fcrop64=1,0-rw"}, {"url": u + "=s1024-c-fcrop64=1,00000000ffffffff-rw-nd-v1"}]}}}
one = {"contents": [{"x": [pth(3, att={"postMultiImageRenderer": {"images": [pim("https://yt3.ggpht.com/a"), pim("https://yt3.ggpht.com/b"), pim("https://evil.example/c")]}}),
       pth(2, att={"pollRenderer": {"choices": [{"text": {"runs": [{"text": "바다"}]}, "votePercentage": {"simpleText": "60%"}}], "totalVotes": {"simpleText": "10명 투표"}}}), pth(1), {"continuationItemRenderer": {"n": 1}}]}]}
rows_, more_ = main.post_page(one, now_)
assert more_ == {"n": 1} and [p["id"][-1] for p in rows_] == ["3", "2", "1"] and rows_[0]["text"] == "글 3 https://example.com/a" and rows_[0]["data"]["imgs"] == ["https://yt3.ggpht.com/a=s0", "https://yt3.ggpht.com/b=s0"], rows_
assert rows_[1]["data"]["poll"] == {"n": "10명 투표", "c": [["바다", "60%"]]} and main.post_page({"contents": []}, now_) == ([], None)
sid_ = main.q("INSERT INTO subs(url,name,kinds) VALUES('https://www.youtube.com/@posttest','글 쓰는 사람','posts') RETURNING id")[0]["id"]
sub_ = lambda: main.q("SELECT * FROM subs WHERE id=?", (sid_,))[0]
assert main.sub_urls(sub_()) == []  # 게시글은 영상 탭이 아님
mk = lambda *n: [main.parse_post(pth(i)["backstagePostThreadRenderer"], now_) for i in n]
keep_p, keep_open, keep_sleep = main.post_pages, main.urllib.request.urlopen, main.time.sleep
main.time.sleep = lambda x: None
class Img(io.BytesIO):
    headers = types.SimpleNamespace(get_content_type=lambda: "image/png")
main.urllib.request.urlopen = lambda rq, timeout=0: Img(b"png")
main.post_pages = lambda ch, s_: iter([(rows_, False), (mk(0), True)])
main.posts_check(sub_(), main.settings())
got_ = lambda **k: main.posts(str(sid_), **k)
assert [p["id"][-1] for p in got_()["posts"]] == ["3", "2", "1", "0"] and sub_()["posts_all"] == 1 and main.tabs(str(sid_))["posts"] == 4
assert got_()["posts"][0]["imgs"] == [True, True] and main.post_img("Ugkxtest0003", 1).path.endswith("[Ugkxtest0003]-1.png") and os.path.basename(os.path.dirname(main.post_img("Ugkxtest0003", 2).path)) == "게시글"
ff("-f", "lavfi", "-i", "color=red:s=3000x2000", "-frames:v", "1", main.post_img("Ugkxtest0003", 2).path)
sm_ = main.post_img("Ugkxtest0003", 2, small=True).path
assert sm_.endswith("0003-2.jpg") and main.probe_info(sm_)["streams"][0][2:4] == (1280, 854) and main.post_img("Ugkxtest0003", 1, small=True).path == main.post_img("Ugkxtest0003", 1).path, main.probe_info(sm_)  # 줄이지 못하면 원본
os.remove(main.post_img("Ugkxtest0003", 1).path)  # 지워진 사진은 다음 확인 때 다시 받음
new_ = mk(5, 4, 3, 1)
new_[2]["text"] = "고친 글"
main.post_pages = lambda ch, s_: iter([(new_, False), (1 / 0, True)] if False else [(new_, False)])
main.posts_check(sub_(), main.settings())
r_ = got_()
assert [p["id"][-1] for p in r_["posts"]] == ["5", "4", "3", "2", "1", "0"] and [p["id"][-1] for p in r_["posts"] if p["gone"]] == ["2"] and r_["gone"] == 1, r_  # 읽은 범위 밖(0)은 사라진 게 아님
assert r_["posts"][2]["text"] == "고친 글" and r_["posts"][2]["edits"][0]["x"].startswith("글 3") and r_["posts"][2]["imgs"] == [True, True]
assert [p["id"][-1] for p in got_(gone=True)["posts"]] == ["2"] and got_(search="고친")["total"] == 1 and got_(when=r_["months"][0][0])["total"] == r_["months"][0][1]
def broken(ch, s_):
    yield mk(6, 5), False
    raise OSError("끊김")
main.post_pages = broken  # 읽다 끊겨도 읽은 데까지는 담고, 확인한 때를 적어 바로 되풀이하지 않음
main.q("UPDATE subs SET posts_at=0, posts_all=0 WHERE id=?", (sid_,))
st_ = lambda: next(x for x in main.posts_state() if x["sub"] == sid_)
assert st_()["next"] == 0 and st_()["pics"] >= st_()["have"] and not st_()["now"]
assert main.posts_due() == 1 and "끊김" in st_()["err"] and st_()["n"] == got_()["all"] and st_()["next"] > time.time() + 43000 and not main.POST_NOW  # 현황: 실패한 까닭이 남고, 끝나면 '하는 중'이 풀림
assert main.posts_due() == 0 and got_()["posts"][0]["id"][-1] == "6" and got_()["gone"] == 1
# 한 달에 한 번은 아는 글이 나와도 끝까지: 옛 글이 지워진 것을 알아챔. 실패하면 사흘 쉬고, 한 바퀴에 구독 하나씩만
main.q("UPDATE subs SET posts_at=0, posts_all=1, posts_full=1 WHERE id=?", (sid_,))
assert main.posts_due() == 1 and sid_ in main.FULL_TRY and st_()["full"] == 1  # 읽다 끊김 → 다 확인한 것으로 적지 않음
main.post_pages = lambda ch, s_: iter([(mk(6, 5), False), (mk(4, 3, 1), True)])
main.q("UPDATE subs SET posts_at=0 WHERE id=?", (sid_,))
assert main.posts_due() == 1 and st_()["full"] == 1 and not next(p for p in got_()["posts"] if p["id"][-1] == "0")["gone"]  # 사흘 안에는 평소처럼
main.FULL_TRY.clear(); main.q("UPDATE subs SET posts_at=0 WHERE id=?", (sid_,))
assert main.posts_due() == 1 and st_()["full"] > time.time() - 60 and next(p for p in got_()["posts"] if p["id"][-1] == "0")["gone"]
main.q("UPDATE posts SET gone=NULL WHERE id LIKE '%0'"); main.FULL_TRY.clear()
main.post_pages = lambda ch, s_: iter([([], True)])  # 갑자기 하나도 안 보임 → 사라졌다고 하지 않음
main.posts_check(sub_(), main.settings())
assert got_()["gone"] == 1
try:
    main.post_img("없는글", 1)
    raise SystemExit("없는 사진이 404 가 아님")
except main.HTTPException as e:
    assert e.status_code == 404
main.post_pages, main.urllib.request.urlopen, main.time.sleep = keep_p, keep_open, keep_sleep
for i in range(16):  # 화면은 열 개씩 쪽으로 넘김: 겹치거나 빠지는 글이 없어야 함
    main.q("INSERT INTO posts(id,ch,ord,t,prec,text,data,seen) VALUES(?,?,?,?,0,'','{}',1)", (f"pg{i}", main.channel_base(sub_()["url"]), 500 + i, 1000 + i))
pg_ = [[p["id"] for p in got_(page=n)["posts"]] for n in (1, 2, 3, 4)]
assert [len(x) for x in pg_[:2]] == [10, 10] and not pg_[3] and len(set(sum(pg_, []))) == len(sum(pg_, [])) == got_()["total"], pg_
main.q("DELETE FROM subs WHERE id=?", (sid_,))
main.q("DELETE FROM posts")
# 화면용으로 줄인 그림: 원본이 바뀌면 다시 만들고, 못 줄이면 원본
sm_ = tempfile.mkdtemp(); big_, out_ = f"{sm_}/b.jpg", f"{sm_}/s/1.jpg"
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=1280x720", "-frames:v", "1", big_], check=True)
os.utime(big_, (1000, 1000)); assert main.small_pic(big_, out_, 640) == out_ and os.path.getsize(out_) < os.path.getsize(big_)
ino_ = os.stat(out_).st_ino; main.small_pic(big_, out_, 640); assert os.stat(out_).st_ino == ino_
os.utime(big_, (900, 900)); main.small_pic(big_, out_, 640); assert int(os.path.getmtime(out_)) == 900
open(f"{sm_}/x.jpg", "w").write("그림 아님"); assert main.small_pic(f"{sm_}/x.jpg", f"{sm_}/s/x.jpg", 640) == f"{sm_}/x.jpg" and main.small_pic(f"{sm_}/none.jpg", f"{sm_}/s/n.jpg", 640) == f"{sm_}/none.jpg"

# 채팅 · 댓글 · 받아쓰기도 받는 폴더에 사본: 설정 폴더가 통째로 없어져도 켤 때 되살림 (2.4.1)
keep_env = (main.EXTRA, main.OUT, main.EVENTS)
main.EXTRA, main.OUT, main.EVENTS = tempfile.mkdtemp(), tempfile.mkdtemp(), os.path.join(tempfile.mkdtemp(), "events.jsonl")
put = lambda kind, text, vid="chzzk-live-77": open(main.extra(vid, kind), "w").write(text)
has = lambda d_: sorted(os.listdir(d_))
put("chat.jsonl", "a\n"), put("live_chat.json.part", "반", "yt77"), put("live_chat.json.part-Frag3", "x", "yt77"), put("comments.json.tmp", "x"), os.makedirs(os.path.join(main.EXTRA, "clip-1"))
assert main.mirror_extra() == 2 and main.mirror_extra() == 0
put("chat.jsonl", "a\nb\n")  # 녹화하며 늘어난 채팅
os.rename(main.extra("yt77", "live_chat.json.part"), main.extra("yt77", "live_chat.json"))
assert main.mirror_extra() == 2 and has(main.extra_side()) == ["chzzk-live-77.chat.jsonl", "yt77.live_chat.json"]
main.EXTRA = os.path.join(tempfile.mkdtemp(), "새 설정", "extra")
assert main.mirror_extra(back=True) == 2 and open(main.extra("chzzk-live-77", "chat.jsonl")).read() == "a\nb\n" and "되살림" in main.events()[0]["msg"]
put("chat.jsonl", "a\nb\nc\n")
assert main.mirror_extra(back=True) == 0 and open(main.extra("chzzk-live-77", "chat.jsonl")).read() == "a\nb\nc\n"  # 있는 것은 덮지 않음
main.drop_extra("chzzk-live-77")  # 목록에서 지우면 사본도 (다시 켤 때 되살아나지 않게)
assert has(main.extra_side()) == ["yt77.live_chat.json"] and main.mirror_extra(back=True) == 0
main.EXTRA, main.OUT, main.EVENTS = keep_env

# ── 2.2.0 ───────────────────────────────────────────────────────────────────
# 달력 · 날짜 순의 날: 받을 때 적어 둔 day(올린 시각을 서버 시간대로 본 날)가 있으면 그 날, 없으면(2.1.3 까지 받은 것) 올라온 날 그대로,
# 직접 녹화한 방송은 예전처럼 녹화를 시작한 날 (day 가 적혀 있어도)
for vid, m, live, st in (("dayaaaaaaa1", {"upload_date": "20310102", "day": "20310103"}, 0, None), ("dayaaaaaaa2", {"upload_date": "20310102"}, 0, None),
                         ("dayaaaaaaa3", {"upload_date": "20310102", "day": "20310103"}, 1, time.mktime((2031, 1, 5, 1, 0, 0, 0, 0, -1)))):
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,kind,meta,started) VALUES(?,?,?,'{}','done',?,?,?,?)",
           (vid, "https://www.youtube.com/watch?v=" + vid, "날짜 " + vid, live, "streams" if live else "videos", json.dumps(m), st))
day = lambda vid: main.q(f"SELECT {main.DAY} AS d FROM jobs WHERE video_id=?", (vid,))[0]["d"]
assert (day("dayaaaaaaa1"), day("dayaaaaaaa2"), day("dayaaaaaaa3")) == ("20310103", "20310102", "20310105")
assert [j["video_id"] for j in main.jobs(status="done", date="20310103")["jobs"]] == ["dayaaaaaaa1"]  # 달력에서 그 날을 누르면
assert [j["video_id"] for j in main.jobs(status="done", date="20310102")["jobs"]] == ["dayaaaaaaa2"]
assert [j["video_id"] for j in main.jobs(status="done", date="203101", sort="oldest")["jobs"]] == ["dayaaaaaaa2", "dayaaaaaaa1", "dayaaaaaaa3"]  # 올라온 날 순
assert main.job(jrow("dayaaaaaaa1")["id"])["date"] == "20310103" and main.job(jrow("dayaaaaaaa2")["id"])["date"] == "20310102"  # 영상 창 · 보는 화면의 '올라온 날'

# ── 2.3.0 ───────────────────────────────────────────────────────────────────
# 프로그램 파일 확인: manifest.json 이 지금 파일과 맞아야 함 (안 맞으면 릴리스 전에 다시 만들기 — 저장소 폴더에서:
#   python3 -c "import hashlib,json,glob,os;os.chdir('app');json.dump({f:hashlib.sha256(open(f,'rb').read()).hexdigest() for f in sorted(glob.glob('*.py')+['index.html']) if not f.startswith('test_')},open('manifest.json','w'),indent=1)")
import hashlib
here = os.path.dirname(os.path.abspath(main.__file__))
man = json.load(open(os.path.join(here, "manifest.json")))
assert sorted(man) == sorted(f for f in os.listdir(here) if (f.endswith(".py") and not f.startswith("test_")) or f == "index.html"), sorted(man)
main.STATE.pop("program", None)
assert main.program_check() == [], main.program_check()  # 릴리스 때와 같음
keep_idx = open(os.path.join(here, "index.html"), "rb").read()
open(os.path.join(here, "index.html"), "ab").write(b" ")  # 한 글자만 달라도
os.rename(os.path.join(here, "speech.py"), os.path.join(here, "speech.py.gone"))  # 덮어쓰다 빠진 파일도
assert main.program_check() == ["index.html", "speech.py"] and any("프로그램 파일이 릴리스 때와 다릅니다: index.html, speech.py" in w for w in main.setting_warnings(main.settings(), []))
open(os.path.join(here, "index.html"), "wb").write(keep_idx)
os.rename(os.path.join(here, "speech.py.gone"), os.path.join(here, "speech.py"))
os.rename(os.path.join(here, "manifest.json"), os.path.join(here, "manifest.json.x"))
assert main.program_check() is None  # 목록이 없으면 확인 못 함 (경고는 안 띄움)
os.rename(os.path.join(here, "manifest.json.x"), os.path.join(here, "manifest.json"))
main.STATE.pop("program", None)
# 원본보다 짧은 영상: 채널 목록의 길이와 견줌 (요청 없이) — 짧으면 알리고, 같아지면 지움. 직접 녹화한 방송 · 10초 안쪽 차이는 넘김
for vid, dur, live in (("shortaaaaa1", 600, 0), ("shortaaaaa2", 1795, 0), ("shortaaaaa3", 600, 1), ("shortaaaaa4", 1800, 0)):
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,live,kind,meta,filepath) VALUES(?,?,?,'{}','done',?,'videos',?,?)", (vid, "https://www.youtube.com/watch?v=" + vid, "짧음 " + vid, live, json.dumps({"duration": dur}), "/nonexistent/" + vid + ".mp4"))
ent = [{"id": "shortaaaaa1", "duration": 1800}, {"id": "shortaaaaa2", "duration": 1800}, {"id": "shortaaaaa3", "duration": 1800}, {"id": "shortaaaaa4", "duration": None}, {"id": "nothere0001", "duration": 5}]
short = lambda vid: json.loads(jrow(vid)["meta"]).get("short")
assert main.source_short(ent) == 1 and short("shortaaaaa1") == [600, 1800] and not short("shortaaaaa2") and not short("shortaaaaa3") and not short("shortaaaaa4")
assert main.source_short(ent) == 0  # 이미 알린 것은 다시 세지 않음
os.makedirs("/tmp/shortchk", exist_ok=True)
open("/tmp/shortchk/a.mp4", "wb").write(b"x" * 10)
main.q("UPDATE jobs SET filepath='/tmp/shortchk/a.mp4' WHERE video_id='shortaaaaa1'")
assert "원본보다 짧음 (600초 / 원본 1800초)" in main.file_issue_(jrow("shortaaaaa1"))
main.q("UPDATE jobs SET meta=? WHERE video_id='shortaaaaa1'", (json.dumps({"duration": 1800, "short": [600, 1800]}),))  # 다시 받아 길이가 맞음
assert main.source_short(ent) == 0 and not short("shortaaaaa1")

# ── 2.3.1 ───────────────────────────────────────────────────────────────────
# 전체 점검도 '채널 전체 받기'를 켠 구독만 통째로 견줌. 끈 구독은 구독한 뒤 올라온 영상(가진 것보다 새것)만 — 옛 영상은 받지 않음
main.q("DELETE FROM subs"); main.q("DELETE FROM audits")
for sid, url, whole in ((961, "https://www.youtube.com/@wholeoff", 0), (962, "https://www.youtube.com/@wholeon", 1)):
    main.q("INSERT INTO subs(id,url,name,enabled,kinds,last_checked,whole) VALUES(?,?,?,1,'videos',1,?)", (sid, url, url[-8:], whole))
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,sub_id,kind,meta) VALUES(?,?,'가진 것','{}','done',?,'videos','{}')", (f"wh{sid}00003", "https://www.youtube.com/watch?v=x", sid))
lim = []
def fake_whole(u, limit=None):
    lim.append((u.split("@")[1].split("/")[0], limit))
    sid = 961 if "wholeoff" in u else 962
    return [{"id": f"wh{sid}0000{i}", "url": f"https://www.youtube.com/watch?v=wh{sid}0000{i}", "title": f"영상 {i}"} for i in range(1, 6)], "x", "videos"  # 최신순: 1 · 2 는 새것, 4 · 5 는 옛것
keep = (main.list_entries, main.time.sleep, main.file_issue, main.mark_source_gone, main.fix_thumb, main.recheck_recent)
main.list_entries, main.time.sleep, main.file_issue, main.mark_source_gone, main.fix_thumb, main.recheck_recent = fake_whole, (lambda x: None), (lambda j: None), (lambda *a: []), (lambda j: False), (lambda s, done: {})
main.STATE["audit_full"] = True
main.run_audit(main.settings())
main.list_entries, main.time.sleep, main.file_issue, main.mark_source_gone, main.fix_thumb, main.recheck_recent = keep
got = lambda sid: [bool(jrow(f"wh{sid}0000{i}")) for i in range(1, 6)]
assert ("wholeoff", None) in lim and ("wholeon", None) in lim, lim  # 목록은 둘 다 통째로 읽음 (원본 사라짐 · 길이 견주기) — 받는 것만 다름
assert got(961) == [True, True, True, False, False] and got(962) == [True] * 5, (got(961), got(962))
# 새 구독의 첫 확인: 이미 올라온 영상은 적어만 두고 받지 않음 · 지금 방송 중인 것은 받음 → 그 뒤 새로 올라온 것만
main.delete_sub(961); main.delete_sub(962)
feed, asked = [], []
def fake_feed(u, limit=None):
    asked.append(limit)
    return [{"url": "https://www.youtube.com/watch?v=" + e["id"], "title": e["id"]} | e for e in feed[:limit]], "x", "videos"
main.list_entries, main.time.sleep = fake_feed, (lambda x: None)
have = lambda: sorted(r["video_id"] for r in main.q("SELECT video_id FROM jobs WHERE sub_id=963"))
row = lambda: main.q("SELECT * FROM subs WHERE id=963")[0]
old = [{"id": f"nsold{i:06}"} for i in range(40)]
main.q("INSERT INTO subs(id,url,name,enabled,kinds,last_checked) VALUES(963,'https://www.youtube.com/@newsub','새 구독',1,'videos',0)")
feed[:] = [{"id": "nslive00001", "live_status": "is_live"}] + old
main.check_sub(row(), main.settings())
assert have() == ["nslive00001"] and asked == [main.AUDIT_DEPTH], (have(), asked)
main.check_sub(row(), main.settings())
assert have() == ["nslive00001"]  # 다시 확인해도 옛 영상은 안 들어옴
feed[:] = [{"id": "nsnew000001"}] + old[5:]  # 새 영상 하나 + 채널이 최근 영상 다섯을 지워 옛 영상이 목록으로 당겨짐
main.check_sub(row(), main.settings())
assert have() == ["nslive00001", "nsnew000001"], have()
main.STATE["audit_full"] = True
main.file_issue, main.mark_source_gone, main.fix_thumb, main.recheck_recent = (lambda j: None), (lambda *a: []), (lambda j: False), (lambda s, done: {})
main.run_audit(main.settings())  # 전체 점검도 옛 영상을 넣지 않음
assert have() == ["nslive00001", "nsnew000001"], have()
# 한 번에 스무 개 넘게 올라와 아는 영상이 하나도 안 보여도, 예전부터 확인해 오던 구독은 놓치지 않음 (적어 둔 기준이 없는 2.3.0 의 구독)
main.q("DELETE FROM seen WHERE key LIKE '%:963:%'")
feed[:] = [{"id": f"nsmany{i:05}"} for i in range(15)]
main.check_sub(row(), main.settings())
assert len(have()) == 17, have()
# 전체 받기를 켜면 최근 것부터 · 끄면 아직 안 받은 옛 영상은 대기에서 빠지고 다음 확인에도 안 들어옴
real_start, main.start_backfill = main.start_backfill, main.backfill
feed[:] = old
main.update_sub(963, main.Opts(kinds="videos", whole=True))
assert row()["whole"] == 1 and [r["video_id"] for r in main.q("SELECT video_id FROM jobs WHERE sub_id=963 AND pri<0 ORDER BY id")] == [e["id"] for e in old]
main.update_sub(963, main.Opts(kinds="videos"))
main.check_sub(row(), main.settings())
assert row()["whole"] == 0 and len(have()) == 17, have()
# 새 구독을 전부 받기로 했다가 끄면 첫 확인이 넣은 최근 영상도 같이 빠짐 · 목록을 읽는 사이 끄면 옛 영상을 넣지 않음
main.q("UPDATE subs SET last_checked=0, whole=1 WHERE id=963")
main.check_sub(row(), main.settings())
assert len(have()) == 32, have()
stale = row()
main.update_sub(963, main.Opts(kinds="videos"))
main.backfill(stale)
assert len(have()) == 17, have()
# 받은 것이 모두 노래인 예전 구독: 첫 확인을 '새 구독'으로 착각하지 않고 그 사이 올라온 영상을 받음
main.q("DELETE FROM seen WHERE key LIKE '%:963:%'")
main.q("UPDATE jobs SET kind='music' WHERE sub_id=963")
feed[:] = [{"id": "nssong00001"}, {"id": "nssong00002"}]
main.check_sub(row(), main.settings())
assert len(have()) == 19, have()
main.start_backfill = real_start
main.delete_sub(963)
assert not main.q("SELECT 1 FROM seen WHERE key LIKE '%:963:%'")
# 치지직: 구독할 때 이미 있던 다시보기는 안 받고, 지금 하는 방송은 받음
CW = "a1" * 16
main.q("INSERT INTO subs(id,url,name,enabled,kinds,last_checked) VALUES(964,?,'새 치지직',1,'videos,streams',0)", (f"https://chzzk.naver.com/{CW}",))
main.list_entries = lambda u, limit=None: (([{"id": "chzzk-live-5550001", "url": f"https://chzzk.naver.com/live/{CW}", "title": "방송", "live_status": "is_live"}], "x", "streams") if "/live" in u
                                           else ([{"id": str(8800000 + i), "url": f"https://chzzk.naver.com/video/{8800000 + i}", "title": "다시보기"} for i in range(20, 0, -1)], "x", "videos"))
main.check_sub(main.q("SELECT * FROM subs WHERE id=964")[0], main.settings())
assert [r["video_id"] for r in main.q("SELECT video_id FROM jobs WHERE sub_id=964")] == ["chzzk-live-5550001"]
main.delete_sub(964)
main.list_entries, main.time.sleep, main.file_issue, main.mark_source_gone, main.fix_thumb, main.recheck_recent = keep

# ── 2.3.2 ── 발표곡을 켠 구독: '구독한 뒤 올라온 것만'이어도 채널의 옛 노래는 모두 받음 (밀린 순서로 · 노래 아닌 영상은 안 받음), 전부 받기를 껐다고 노래가 빠지지 않음
main.q("INSERT INTO subs(id,url,name,enabled,kinds,last_checked,whole) VALUES(970,'https://www.youtube.com/@oldsongs','옛 노래',1,'videos,music',1,1)")
class SongDL:
    def __init__(self, o): self.o = o
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def extract_info(self, url, download=False):
        return {"entries": [{"id": f"oldsong{i:04}", "url": f"https://www.youtube.com/watch?v=oldsong{i:04}", "title": "밤 산책 (Cover)" if i % 2 else "여행 브이로그", "duration": 200} for i in range(60)][:self.o["playlistend"]] if url.endswith("/videos") else []}
real_dl, real_sleep, main.yt_dlp.YoutubeDL, main.time.sleep = main.yt_dlp.YoutubeDL, main.time.sleep, SongDL, lambda x: None
assert main.music_check(main.q("SELECT * FROM subs WHERE id=970")[0], main.settings()) == 30
main.yt_dlp.YoutubeDL, main.time.sleep = real_dl, real_sleep
main.update_sub(970, main.Opts(kinds="videos,music"))
assert main.q("SELECT COUNT(*) n FROM jobs WHERE sub_id=970 AND kind='videos' AND song='' AND pri=-1 AND status='queued'")[0]["n"] == 30
main.delete_sub(970)

# ── 2.4.0 ── 노래를 채널 폴더와 노래 폴더 두 곳에
real_out4, main.OUT = main.OUT, tempfile.mkdtemp()
O = main.OUT
real_poster, main.ensure_poster = main.ensure_poster, lambda *a: None
main.q("INSERT INTO subs(id,url,name,enabled,kinds,last_checked,whole,title_exc) VALUES(980,'https://www.youtube.com/@two','두 곳 가수',1,'videos,music',1,1,'쇼츠모음')")
E = lambda i, title, d=200, **k: {"id": i, "url": "https://www.youtube.com/watch?v=" + i, "title": title, "duration": d} | k
R = lambda vid: (main.q("SELECT * FROM jobs WHERE video_id=?", (vid,)) or [None])[0]
def put(rel, sec=2, old=True, *more):
    p = os.path.join(O, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    ff(*SRC, "-t", str(sec), *ENC, *more, p)
    if old:
        os.utime(p, (time.time() - 3600,) * 2)
    return p
def done(vid, path, **m):
    main.q("UPDATE jobs SET status='done', filepath=?, meta=?, finished=1 WHERE video_id=?", (path, json.dumps({"channel": "두 곳 가수", "upload_date": "20260305", "duration": 2, "size": os.path.getsize(path)} | m), vid))
# 거르기에 걸린 노래는 노래 폴더에만 · 노래 아닌 영상은 빠짐
assert main.add_entries([E("twosong0001", "새벽 (Cover)"), E("twosong0002", "쇼츠모음 cover"), E("twotalk0001", "쇼츠모음 잡담")], "videos", 980) == 2
assert (R("twosong0001")["kind"], R("twosong0001")["song"]) == ("videos", "") and (R("twosong0002")["kind"], R("twosong0002")["song"]) == ("music", None) and not R("twotalk0001")
a1 = put("YouTube/두 곳 가수/Season 2026/두 곳 가수 - s2026e030501 - 2026-03-05 - 새벽 (Cover) [twosong0001].mp4")
open(a1[:-4] + ".ko.srt", "w").write("1"); open(a1[:-4] + ".nfo", "w").write("n")
done("twosong0001", a1)
assert main.place_songs() == 1 and main.place_songs() == 0
b1 = f"{O}/Music/두 곳 가수/2026-03-05 - 새벽 (Cover) [twosong0001].mp4"
assert R("twosong0001")["song"] == b1 and os.path.samefile(a1, b1) and os.path.exists(b1[:-4] + ".ko.srt") and not os.path.exists(b1[:-4] + ".nfo")
assert main.scan_library()["added"] == 0 and R("twosong0001")["filepath"] == a1  # 노래 폴더의 것을 새 영상 · 옮긴 파일로 보지 않음
assert [x["id"] for x in main.songs()["songs"] if x["id"] == R("twosong0001")["id"]] and main.tabs("980")["videos"] == 1 == main.tabs("980")["music"]
# 예전 버전에서 노래 폴더에만 받은 곡 → 다시 받지 않고 채널 폴더에 채움 · 아직 안 받은 곡은 채널 폴더로 받게
for v in ("twosong0003", "twosong0004"):
    main.q("INSERT INTO jobs(video_id,url,title,sub_id,opts,status,kind) VALUES(?,?,?,980,'{}','queued','music')", (v, "https://www.youtube.com/watch?v=" + v, "밤 (Cover)"))
b3 = put("Music/두 곳 가수/2026-03-05 - 밤 (Cover) [twosong0003].mp4")
done("twosong0003", b3)
assert main.add_entries([E("twosong0003", "밤 (Cover)"), E("twosong0004", "밤 (Cover)")], "videos", 980) == 0
assert (R("twosong0003")["kind"], R("twosong0004")["kind"], R("twosong0004")["song"], R("twosong0004")["status"]) == ("music", "videos", "", "queued")
assert main.place_songs() == 1
r3, n3 = R("twosong0003"), "두 곳 가수 - s2026e030502 - 2026-03-05 - 밤 (Cover) [twosong0003]"
assert r3["kind"] == "videos" and r3["song"] == b3 and os.path.samefile(r3["filepath"], b3) and r3["filepath"] == f"{O}/YouTube/두 곳 가수/Season 2026/{n3}/{n3}.mp4", r3["filepath"]
assert os.path.exists(r3["filepath"][:-4] + ".nfo")
# 하드 링크가 안 되는 폴더면 복사 · 공간이 모자라면 반쪽 파일을 남기지 않고 다음에 다시
real_link, os.link, real_free = os.link, lambda *a: (_ for _ in ()).throw(OSError("EXDEV")), main.free_space
os.remove(b1); main.q("UPDATE jobs SET song='' WHERE video_id='twosong0001'")
main.free_space = lambda p: (p, 0)
assert main.place_songs() == 0 and R("twosong0001")["song"] == "" and not _g.glob(b1 + "*")
main.free_space = real_free
assert main.place_songs() == 1 and os.path.getsize(b1) == os.path.getsize(a1) and not os.path.samefile(a1, b1)
os.link = real_link
# 점검: 한쪽이 없어지면 남은 쪽으로 채움 (다시 받지 않음)
rows4 = lambda: main.q("SELECT id, title, filepath, song FROM jobs WHERE status='done' AND sub_id=980")
os.remove(a1); os.remove(b3)
assert main.mend_songs(rows4(), {R("twosong0001")["id"]}) == {R("twosong0001")["id"]} and os.path.isfile(a1) and R("twosong0003")["song"] == ""
assert main.place_songs() == 1 and os.path.isfile(b3)
# 2.6.0: 노래인지 사용자가 직접 고침 — 노래 폴더의 것만 치우고, 자동 확인이 되돌리지 않음
S = lambda vid, on, start=None: main.set_song(R(vid)["id"], main.SongIn(on=on, start=start))
insong = lambda vid: any(x["id"] == R(vid)["id"] for x in main.songs()["songs"])
assert S("twosong0001", False) == {"song_as": "one", "song_on": False} and os.path.isfile(a1) and not os.path.exists(b1) and not insong("twosong0001")
assert main.add_entries([E("twosong0001", "새벽 (Cover)")], "videos", 980) == 0 and R("twosong0001")["song"] is None and main.place_songs() == 0
main.q("UPDATE jobs SET sub_id=NULL WHERE video_id='twosong0001'")  # 구독을 지웠다가 다시 만들어도
main.add_entries([E("twosong0001", "새벽 (Cover)")], "music", 980, filt=False)
assert (R("twosong0001")["kind"], R("twosong0001")["song"], R("twosong0001")["sub_id"]) == ("videos", None, 980)
assert S("twosong0001", True)["song_on"] and os.path.isfile(b1) and insong("twosong0001") and S("twosong0001", True)["song_on"]
# 노래 폴더에만 있던 것 → 채널 폴더로 옮긴 뒤 노래에서 뺌 · 옮기지 못하면 아무것도 지우지 않음
b5 = put("Music/두 곳 가수/2026-03-05 - 티저 (Cover) [twosong0005].mp4")
main.q("INSERT INTO jobs(video_id,url,title,sub_id,opts,status,kind) VALUES('twosong0005','https://www.youtube.com/watch?v=twosong0005','티저 (Cover)',980,'{}','queued','music')")
done("twosong0005", b5)
keep_link, os.link, main.free_space = os.link, lambda *a: (_ for _ in ()).throw(OSError("EXDEV")), lambda p: (p, 0)
try:
    S("twosong0005", False); assert 0
except main.HTTPException as e:
    assert e.status_code == 507
assert os.path.isfile(b5) and (R("twosong0005")["kind"], R("twosong0005")["song"], R("twosong0005")["filepath"]) == ("music", None, b5)
os.link, main.free_space = keep_link, real_free
S("twosong0005", False); r5 = R("twosong0005")
assert r5["kind"] == "videos" and r5["song"] is None and "/YouTube/" in r5["filepath"] and os.path.isfile(r5["filepath"]) and not os.path.exists(b5)
main.delete_job(r5["id"], files=True)
# 방송에서 부른 노래: 한 줄만 빼기 · 방송 통째로 · 제목에 노래 낱말이 없는 방송 넣기
main.q("INSERT INTO jobs(video_id,url,title,status,kind,live,filepath,meta,finished) VALUES('sungfix0001','https://x','저녁 노래 방송','done','streams',1,?,?,1)", (a1, json.dumps({"comments": 1, "duration": 4000})))
real_of, main.songs_of = main.songs_of, lambda v: [{"t": 100, "title": "가"}, {"t": 400, "title": "나"}] if v == "sungfix0001" else real_of(v)
open(main.extra("sungfix0001", "comments.json"), "w").write("[]")
sg = lambda: [x["label"] for x in main.sung_songs() if x["id"] == R("sungfix0001")["id"]]
assert sg() == ["가", "나"]
S("sungfix0001", False, 100); assert sg() == ["나"]
assert S("sungfix0001", False) == {"song_as": "sung", "song_on": False} and sg() == []
main.q("UPDATE jobs SET title='저녁 잡담' WHERE video_id='sungfix0001'")
assert S("sungfix0001", True)["song_on"] and sg() == ["가", "나"]
main.songs_of = real_of; main.q("DELETE FROM jobs WHERE video_id='sungfix0001'"); os.remove(main.extra("sungfix0001", "comments.json"))
main.delete_job(R("twosong0003")["id"], files=True)  # 파일까지 지우면 두 곳 다
assert not os.path.exists(b3) and not os.path.exists(r3["filepath"]) and not R("twosong0003")
# ── 2.6.0 ── 채널 배너 · 설명 · 링크: 바뀔 때만 한 줄 더 · 움직이는 배너는 받아 둔 영상에서 잘라 만듦
def cpage(desc, banner):
    return {"metadata": {"channelMetadataRenderer": {"description": desc, "vanityChannelUrl": "http://www.youtube.com/@two"}}, "header": {"x": banner}}
VB = {"videoBannerViewModel": {"playbackCommand": {"watchEndpoint": {"videoId": "bannervid01", "watchEndpointClipConfig": {"clipConfig": {"startTimeMs": "1000", "endTimeMs": "7000"}}}}}}
IB = {"imageBannerViewModel": {"image": {"sources": [{"url": "https://img/a=w1060", "width": 1060}, {"url": "https://img/a=w2560", "width": 2560}]}}}
AB = {"aboutChannelViewModel": {"subscriberCountText": "구독자 1명", "joinedDateText": {"content": "가입일: 2020. 1. 1."}, "links": [
    {"channelExternalLinkViewModel": {"title": {"content": "집"}, "link": {"content": "example.com", "commandRuns": [{"url": "https://www.youtube.com/redirect?q=https%3A%2F%2Fexample.com%2Fa"}]}}},
    {"channelExternalLinkViewModel": {"title": {"content": "나쁜 것"}, "link": {"content": "x", "commandRuns": [{"url": "https://www.youtube.com/redirect?q=javascript%3Aalert(1)"}]}}}]}}
got = main.chan_page(cpage("안녕\n둘째 줄", VB), AB)
assert got["clip"] == ["bannervid01", 1.0, 7.0] and "img" not in got and got["links"] == [{"name": "집", "url": "https://example.com/a"}] and got["handle"] == "@two" and got["joined"] == "가입일: 2020. 1. 1.", got
assert main.chan_page(cpage("", IB), AB)["img"] == "https://img/a=w2560" and main.chan_page(cpage("", {}), {})["links"] is None
assert fails(lambda: main.chan_page({"header": {}}, {}), "읽지 못함")
csub = main.q("SELECT * FROM subs WHERE id=980")[0]
cv = put("YouTube/두 곳 가수/배너 영상 [bannervid01].mp4")
main.q("INSERT INTO jobs(video_id,url,title,sub_id,status,kind,filepath,meta) VALUES('bannervid01','https://x','배너 영상',980,'done','videos',?,'{}')", (cv,))
real_read, answer = main.chan_read, {}
main.chan_read = lambda sub, s: json.loads(json.dumps(answer))
look = lambda: main.channel("980")
answer = got | {"clip": ["bannervid01", 0, 2]}
main.chan_check(csub, main.settings()); c1_ = look()
assert c1_["loop"] and c1_["img"] and c1_["old"] == [] and main.probe_duration(main.chan_file(c1_["id"], "mp4")) > 0.5
main.chan_check(csub, main.settings()); assert look()["id"] == c1_["id"]  # 그대로면 새 줄 없음
answer = answer | {"subs": "구독자 2명", "links": None}
main.chan_check(csub, main.settings()); assert look()["id"] == c1_["id"] and look()["links"] == got["links"] and look()["subs"] == "구독자 1명"  # 정보 창만 못 읽음 → 링크를 지우지 않음
answer = got | {"desc": "새 설명"}; answer.pop("clip")
main.chan_check(csub, main.settings()); c2_ = look()
assert c2_["desc"] == "새 설명" and not c2_["img"] and [o["desc"] for o in c2_["old"]] == ["안녕\n둘째 줄"] and c2_["old"][0]["loop"]  # 전 배너와 설명은 남음
assert main.channel_file(c1_["id"], "loop") and fails(lambda: main.channel_file(c2_["id"], "loop"), "배너 없음") and fails(lambda: main.channel_file(c1_["id"], "../x"), "배너 없음")
main.chan_read = real_read
main.delete_job(R("bannervid01")["id"], files=True); main.q("DELETE FROM chans")
# ── 2.4.0 ── 다른 사람이 받아 넣은 파일: 이름의 [ID] 는 어디에 있든 · 태그의 주소 · ID 가 없으면 채널 폴더 안의 것만
put("아무 폴더/Some Upload [aB3dEfGhIj0].mp4")
put("YouTube/두 곳 가수/tagged.mp4", 2, True, "-metadata", "comment=https://www.youtube.com/watch?v=tagvideo000", "-metadata", "title=태그 제목")
nf = put("YouTube/두 곳 가수/20260102 - 이름만 있는 영상.mp4")
put("영화/어떤 영화.mp4"); put("YouTube/두 곳 가수/조각.f137.mp4"); put("YouTube/두 곳 가수/복사 중.mp4", 2, False)
assert main.add_entries([E("queued00001", "대기 중이던 영상", None)], "videos", 980) == 1
put("YouTube/두 곳 가수/대기 중이던 영상.mp4")
sc = main.scan_library()
assert sc["added"] == 4, (sc, [r["title"] for r in main.q("SELECT title FROM jobs ORDER BY id DESC LIMIT 8")])
assert R("aB3dEfGhIj0")["title"] == "Some Upload" and R("tagvideo000")["title"] == "태그 제목" and R("tagvideo000")["sub_id"] == 980 and R("queued00001")["status"] == "done"
fr = main.q("SELECT * FROM jobs WHERE video_id LIKE 'file-%' AND sub_id=980")
assert len(fr) == 1 and fr[0]["filepath"] == nf and fr[0]["sub_id"] == 980 and json.loads(fr[0]["meta"])["upload_date"] == "20260102" and fr[0]["title"] == "이름만 있는 영상", fr
assert main.scan_library()["added"] == 0
assert fails(lambda: main.redownload(fr[0]["id"]), "원본 주소를 몰라")
main.mark_source_gone(980, "videos", {"twosong0001"}, True)
assert not json.loads(R(fr[0]["video_id"])["meta"]).get("source_gone")
# 채널 목록에 제목 · 길이가 같은 영상이 나오면 그 영상으로 이어지고 다시 받지 않음 (길이가 다르면 아님)
assert main.add_entries([E("realvid0001", "이름만 있는 영상!", 900)], "videos", 980) == 1 and R(fr[0]["video_id"])
assert main.add_entries([E("realvid0002", "[4K] 이름만 있는 영상", 2)], "videos", 980) == 0 and R("realvid0002")["filepath"] == nf and not R(fr[0]["video_id"])
assert main.same_video("노래방송 (1부)", None, "노래방송 (2부)", None) is False and main.same_video("곡 (Inst.)", 200, "곡", 200) is False
main.delete_sub(980)
main.q("DELETE FROM jobs WHERE video_id LIKE 'two%' OR video_id IN ('aB3dEfGhIj0','tagvideo000','queued00001','realvid0001','realvid0002')")
main.ensure_poster, main.OUT = real_poster, real_out4
# 플리: 고른 노래로 만들기 · 같은 노래는 한 번만 · 차례 바꾸기 · 빼기 (노래 파일은 그대로)
for i in range(3):
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,kind,meta,finished) VALUES(?,?,?,'{}','done','music','{}',?)", (f"plsong{i:05}", "u", f"플리 곡 {i}", i))
ps = [R(f"plsong{i:05}")["id"] for i in range(3)]
lid = main.add_list(main.ListIn(name="밤 플리", kind="song", items=[main.ItemIn(jid=x) for x in (ps[0], ps[1], ps[0])]))["id"]
its = lambda: main.list_detail(lid)["items"]
assert [i["title"] for i in its()] == ["플리 곡 0", "플리 곡 1"] and main.add_items(lid, [main.ItemIn(jid=ps[2]), main.ItemIn(jid=ps[1])]) == {"added": 1}
o4 = [i["item"] for i in its()]
main.edit_list(lid, main.ListEdit(name="새 이름", order=o4[::-1], remove=[o4[1]]))
assert [i["title"] for i in its()] == ["플리 곡 2", "플리 곡 0"] and main.list_detail(lid)["name"] == "새 이름" and R("plsong00001")
main.q("DELETE FROM jobs WHERE video_id LIKE 'plsong%'")
# 게시글을 읽다 끊김: 아는 글까지 못 이어 읽었으면 담지 않음 → 다음 확인에 빠짐없이 · 순서대로 · '사라짐' 없이
main.q("INSERT INTO subs(id,url,name,posts_all) VALUES(984,'https://www.youtube.com/@gapdemo','틈',1)")
P9 = lambda i: {"id": f"gap{i:03}", "t": i, "prec": 0, "text": str(i), "data": {}}
gch, real_pp, real_pi, cut = main.channel_base("https://www.youtube.com/@gapdemo"), main.post_pages, main.post_images, [True]
main.save_posts(gch, [P9(i) for i in range(9, -1, -1)], True)
def fake_pp(b, s):
    for a in (39, 29, 19, 9):
        if cut[0] and a < 39:
            raise OSError("끊김")
        yield [P9(i) for i in range(a, a - 10, -1)], a == 9
main.post_pages, main.post_images = fake_pp, lambda s: 0
sub9 = lambda: main.q("SELECT * FROM subs WHERE id=984")[0]
assert fails(lambda: main.posts_check(sub9(), main.settings()), "끊김") and main.q("SELECT COUNT(*) n FROM posts WHERE ch=?", (gch,))[0]["n"] == 10
cut[0] = False
main.posts_check(sub9(), main.settings())
gr = main.q("SELECT id, gone FROM posts WHERE ch=? ORDER BY ord DESC", (gch,))
assert [x["id"] for x in gr] == [f"gap{i:03}" for i in range(39, -1, -1)] and not any(x["gone"] for x in gr), gr
# 같은 채널을 다른 꼴의 주소로 다시 구독해도 저장해 둔 글이 보임 · 게시글 탭 주소로도 채널을 알아봄
main.save_posts("https://www.youtube.com/channel/UCgapdemo", [P9(i) for i in range(39, -1, -1)], True)
assert main.q("SELECT COUNT(*) n FROM posts WHERE ch LIKE '%UCgapdemo'")[0]["n"] == 40 and main.channel_base("https://www.youtube.com/@gapdemo/posts") == gch
# 유튜브는 최근 200개쯤까지만 줌 → 거기서 끝나도 더 오래된 글은 '원본 사라짐'이 아님 (구독을 지웠다가 다시 넣을 때)
cap = "https://www.youtube.com/@gapcap"
main.save_posts(cap, [P9(i) for i in range(303, 99, -1)], False)
assert main.save_posts(cap, [P9(i) for i in range(303, 103, -1)], True) == (0, 0) and main.save_posts(cap, [P9(i) for i in range(303, 104, -1)], True)[1] == 5
main.post_pages, main.post_images = real_pp, real_pi
main.q("DELETE FROM posts WHERE id LIKE 'gap%'"); main.q("DELETE FROM subs WHERE id=984")
# 구독 그룹: 여러 채널을 모아 봄 · 구독을 지워도 그룹은 남고, 다시 구독하면 그 자리로 · 백업에도
for i, n in ((985, "가"), (986, "나"), (987, "다")):
    main.q("INSERT INTO subs(id,url,name) VALUES(?,?,?)", (i, f"https://www.youtube.com/@group{i}", n))
    main.q("INSERT INTO jobs(video_id,url,title,opts,status,kind,meta,sub_id) VALUES(?,?,?,'{}','done','videos','{}',?)", (f"grp{i:08}", "u", n, i))
    main.q("INSERT INTO posts(id,ch,ord,t,prec,text,data,seen) VALUES(?,?,?,?,0,?,'{}',1)", (f"gp{i}", main.channel_base(f"https://www.youtube.com/@group{i}"), 990 - i, i, n))
# 새 게시글(홈) · 통합 찾기: 날까지 아는 이레 안의 글만 새 글, 찾기는 모든 글에서
assert main.new_posts() == []
main.q("UPDATE posts SET t=?, text='새 우산 소식', data=? WHERE id='gp985'", (time.time() - 86400, json.dumps({"files": ["/x.jpg"]})))
main.q("UPDATE posts SET t=?, prec=1 WHERE id='gp986'", (time.time() - 86400,))
assert [(x["id"], x["who"], x["sub"], x["pic"]) for x in main.new_posts()] == [("gp985", "가", "985", True)]
assert [x["id"] for x in main.search("우산")["posts"]] == ["gp985"] and main.search("없는말이다")["posts"] == [] and main.search("%_")["posts"] == [] and main.search("우")["posts"] == []
main.q("UPDATE posts SET t=985, text='가', data='{}' WHERE id='gp985'"); main.q("UPDATE posts SET t=986, prec=0 WHERE id='gp986'")
# 들은 노래: 같은 곡은 횟수만 늘고, 방송 속 곡은 시작한 곳마다 따로
gj = R("grp00000985")["id"]
for st in (None, None, 12.5):
    main.add_play(main.ItemIn(jid=gj, start=st))
assert sorted((x["start"] or 0, x["n"]) for x in main.songs()["plays"] if x["id"] == gj) == [(0, 2), (12.5, 1)] and fails(lambda: main.add_play(main.ItemIn(jid=gj, start=-3)), "위치")
main.drop_extra("grp00000985")
assert not main.songs()["plays"]
gid = main.add_group(main.GroupIn(name=" 친구들 ", subs=[986, 985]))["id"]
G = lambda: next(g for g in main.groups() if g["id"] == gid)
assert G() == {"id": gid, "name": "친구들", "subs": [985, 986]} and main.sub_ids(f"g{gid}") == [985, 986] and main.sub_ids("g99999") == [-1]
assert main.tabs(f"g{gid}")["videos"] == 2 and {j["title"] for j in main.jobs(sub=f"g{gid}")["jobs"]} == {"가", "나"}
assert [(x["id"], x["who"]) for x in main.posts(f"g{gid}")["posts"]] == [("gp986", "나"), ("gp985", "가")] and main.posts("985")["posts"][0]["who"] is None
main.edit_group(gid, main.GroupIn(name="둘", subs=[986, 987]))
assert G()["subs"] == [986, 987] and fails(lambda: main.add_group(main.GroupIn(name=" ", subs=[985])), "이름") and fails(lambda: main.add_group(main.GroupIn(name="빈", subs=[1234567])), "채널")
bk = json.loads(main.backup().body)
main.delete_sub(987)
assert G()["subs"] == [986]
main.edit_group(gid, main.GroupIn(name="둘", subs=[986]))  # 구독을 지운 채널은 이름을 고쳐도 그룹에 남음
main.q("INSERT INTO subs(id,url,name) VALUES(988,'https://www.youtube.com/@group987','다')")
assert G()["subs"] == [986, 988]
main.del_group(gid)
assert not main.groups() and main.q("SELECT 1 FROM subs WHERE id=986")
main.restore({"app": "chitube", "groups": bk["groups"] + [{"name": 3}, "x", {"name": "빈", "urls": [1]}]}); main.restore({"app": "chitube", "groups": bk["groups"]})
assert [(g["name"], g["subs"]) for g in main.groups()] == [("둘", [986, 988])]
main.q("DELETE FROM sub_groups"); main.q("DELETE FROM subs WHERE id BETWEEN 985 AND 988"); main.q("DELETE FROM jobs WHERE video_id LIKE 'grp%'"); main.q("DELETE FROM posts WHERE id LIKE 'gp9%'")
# 2.6.1 영상 고르기: 해 · 안 본 것만 · 숏츠 빼기 · 골라서 다 본 것으로 (받은 영상만)
for i, (k, st, d) in enumerate((("videos", "done", "19980105"), ("shorts", "done", "19980106"), ("videos", "done", "19970301"), ("videos", "queued", "19980107"))):
    main.q("INSERT INTO jobs(id,video_id,url,title,opts,status,kind,meta) VALUES(?,?,'u',?,'{}',?,?,?)", (98100 + i, f"flt{i:08}", f"고르기{i}", st, k, json.dumps({"upload_date": d})))
F = lambda **k: [x["id"] - 98100 for x in main.jobs(search="고르기", status="done", sort="old", **k)["jobs"]]
assert sorted(F()) == [0, 1, 2] and sorted(F(date="1998")) == [0, 1] and F(date="1998", noshorts=True) == [0] and F(date="1997") == [2] and sorted(F(date="19")) == [0, 1, 2]
assert {"1998", "1997"} <= set(main.years()) and main.years() == sorted(main.years(), reverse=True)
main.bulk(main.Bulk(ids=[98100, 98103, 98100], action="seen"))
assert sorted(F(unseen=True)) == [1, 2] and [r["video_id"] for r in main.q("SELECT video_id FROM watched WHERE video_id LIKE 'flt%'")] == ["flt00000000"]
main.q("DELETE FROM jobs WHERE video_id LIKE 'flt%'"); main.q("DELETE FROM watched WHERE video_id LIKE 'flt%'")
# 사진이 있는 글만 (받지 못한 사진 자리는 빼고) · 달력의 게시글은 날까지 아는 글만
main.q("INSERT INTO subs(id,url,name) VALUES(981,'https://www.youtube.com/@picdemo','사진')")
pch = main.channel_base("https://www.youtube.com/@picdemo"); noon = lambda d: time.mktime((1998, 3, d, 12, 0, 0, 0, 0, -1))
for i, (f, prec, d) in enumerate((([None, "/b.jpg"], 0, 5), ([None], 0, 6), ([], 0, 6), (["/c.jpg"], 1, 7))):
    main.q("INSERT INTO posts(id,ch,ord,t,prec,text,data,seen) VALUES(?,?,?,?,?,'글',?,1)", (f"pic{i}", pch, i, noon(d), prec, json.dumps({"imgs": ["u"] * len(f), "files": f})))
r = main.posts("981", pics=True)
assert [x["id"] for x in r["posts"]] == ["pic3", "pic0"] and r["total"] == r["all"] == 2 and r["posts"][1]["imgs"] == [False, True] and main.posts("981")["all"] == 4
assert sorted((x["id"], x["day"]) for x in main.post_days("199803")) == [("pic0", "19980305"), ("pic1", "19980306"), ("pic2", "19980306")] == sorted((x["id"], x["day"]) for x in main.post_days("199803", "981")) and main.post_days("199804") == []
main.q("DELETE FROM posts WHERE id LIKE 'pic%'"); main.q("DELETE FROM subs WHERE id=981")
# 공간이 언제 찰지: 최근 30일에 받은 양의 하루 평균 · 받기 시작한 지 사흘이 안 되면 어림하지 않음
real_q, now9 = main.q, time.time()
main.q = lambda sql, a=(): [{"t": now9 - 10 * 86400}] if "MIN(finished)" in sql else [{"p": "/tmp/a.mp4", "b": 5e9}, {"p": "/tmp/b.mp4", "b": 5e9}, {"p": "/없는폴더/c.mp4", "b": None}] if "'$.size'" in sql else real_q(sql, a)
main.PACE["at"] = 0; pc = main.pace()
assert pc["days"] == 10 and abs(pc["per"][os.stat("/tmp").st_dev] - 1e9) < 1e6, pc
main.q = lambda sql, a=(): [{"t": now9 - 86400}] if "MIN(finished)" in sql else real_q(sql, a)
main.PACE["at"] = 0; assert main.pace()["per"] == {}
main.q = real_q; main.PACE["at"] = 0
# 홈 화면 아이콘: 비밀번호를 걸어도 이 둘은 열림(휴대폰이 로그인 없이 받아 감), 나머지는 그대로 막힘
import asyncio
def hit(path, method="GET"):
    got = []
    async def app(scope, receive, send): got.append("열림")
    async def send(m): got.append(m.get("status"))
    async def receive(): return {"type": "http.request", "body": b"", "more_body": False}
    asyncio.run(main.Guard(app)({"type": "http", "path": path, "method": method, "headers": [(b"host", b"x")], "query_string": b"", "client": ("203.0.113.9", 1), "scheme": "http"}, receive, send))
    return got[0]
real_pw, main.PASSWORD = main.PASSWORD, "x1"
assert [hit(p) for p in ("/icon.png", "/app.webmanifest", "/", "/api/jobs", "/icon.png/..", "//icon.png")] == ["열림", "열림", 401, 401, 401, 401] and hit("/icon.png", "POST") == 401
main.PASSWORD = real_pw
assert os.path.getsize(os.path.join(os.path.dirname(main.__file__), "icon.png")) > 1000 and json.loads(main.webmanifest().body)["icons"][0]["src"] == "/icon.png"
# 도커 로그: 주소의 비밀 값은 남기지 않음 (유튜브 영상 · 재생목록 번호만)
import io, contextlib
with contextlib.redirect_stdout(io.StringIO()) as so:
    main.note("받음 https://rr1.example.com/videoplayback?sig=SECRET&ip=1 · https://www.youtube.com/watch?v=abcdefghijk")
assert "SECRET" not in so.getvalue() and "watch?v=abcdefghijk" in so.getvalue(), so.getvalue()
print("test_210 시험 통과")
