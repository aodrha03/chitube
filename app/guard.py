"""멈춤 지킴이: 치튜브가 응답하는지 밖에서 지켜보다가, 정말 멈췄으면 끝내서 다시 켜지게 함.
치튜브가 통째로 멈추면 스스로는 알 수도 고칠 수도 없어서 따로 도는 작은 프로그램으로 둠 (시작 스크립트가 같이 띄움: python guard.py <치튜브 PID>).
치튜브를 끝내면 컨테이너가 끝나고 Docker 가 다시 켬 (compose 의 restart: unless-stopped). 다시 켜지면 받던 영상은 이어받고 녹화는 새 조각으로 이어감.
잠깐 느린 것으로는 움직이지 않음: 5분 내내 응답이 없을 때만, 녹화 중이면 30분 (다시 켜면 녹화가 잠깐 끊기므로 더 기다림).
한 번이라도 응답한 뒤부터 셈 — 켜지는 데 오래 걸리는 것(큰 저장 폴더 정리 등)을 멈춤으로 보고 다시 켜기를 되풀이하지 않게"""
import json, os, signal, sys, time, urllib.error, urllib.request

URL = "http://127.0.0.1:8000/api/health"
EVERY = 30                 # 확인 간격 (초)
DEAD, DEAD_REC = 300, 1800  # 이만큼 계속 응답이 없으면 다시 켬: 평소 · 녹화 중
EVENTS = os.path.join(os.environ.get("CONFIG_DIR", "/config"), "events.jsonl")


def alive(timeout=10):
    """치튜브가 답을 하는지. 오류 응답(401 · 500)도 '살아 있음' — 여기서 보는 건 통째로 멈췄는지뿐 (멀쩡한 치튜브를 끝내는 쪽이 더 나쁨)"""
    try:
        with urllib.request.urlopen(URL, timeout=timeout):
            return True
    except urllib.error.HTTPError:
        return True
    except Exception:
        return False


def recording(proc="/proc"):
    """녹화 중인 ffmpeg(.part 에 쓰는 것)가 있는지 — 치튜브가 답을 못 해도 알 수 있게 실행 중인 프로그램 목록에서 직접 봄"""
    for pid in filter(str.isdigit, os.listdir(proc)):
        try:
            with open(f"{proc}/{pid}/cmdline", "rb") as f:
                cmd = f.read().split(b"\0")
        except OSError:
            continue
        if b"ffmpeg" in cmd[0] and any(a.endswith(b".part") for a in cmd):
            return True
    return False


def should_restart(silent, rec):
    return silent >= (DEAD_REC if rec else DEAD)


def note(msg):
    """현황 화면 요약에 남김 (치튜브가 다시 켜진 뒤 읽음)"""
    print(time.strftime("%m-%d %H:%M:%S ") + msg, flush=True)
    try:
        with open(EVENTS, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.time(), "kind": "guard", "msg": msg}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def watch(pid, sleep=time.sleep, clock=time.monotonic):
    """치튜브(pid)가 끝날 때까지 지켜봄 → 다시 켰으면 True"""
    since, up = None, False
    while os.path.exists(f"/proc/{pid}"):
        if alive():
            since, up = None, True
        elif up:
            since = clock() if since is None else since
            rec = recording()
            if should_restart(clock() - since, rec):
                note(f"멈춤 지킴이: 치튜브가 {int((clock() - since) // 60)}분째 응답이 없어 다시 켬" + (" (녹화는 새 조각으로 이어감)" if rec else ""))
                os.kill(pid, signal.SIGTERM)  # 먼저 정상 종료 (녹화를 깔끔하게 닫음) → 20초 안에 안 끝나면 강제로
                for _ in range(20):
                    if not os.path.exists(f"/proc/{pid}"):
                        return True
                    sleep(1)
                os.kill(pid, signal.SIGKILL)
                return True
        sleep(EVERY)
    return False


if __name__ == "__main__":
    watch(int(sys.argv[1]))
