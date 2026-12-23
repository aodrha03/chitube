"""받아쓰기: 영상 하나의 말소리를 글로. 치튜브가 낮은 우선순위로 따로 띄움 — 여기서 무슨 일이 나도 녹화 · 받기는 그대로.
쓰는 법: python speech.py <영상> <결과.jsonl> <모델 base|small> <받아쓰기 프로그램 폴더> <모델 폴더>
10분씩 잘라 받아쓰고 '<결과>.part' 에 덧붙임 → 중간에 꺼져도 다음에 이어서. 다 끝나면 <결과> 로.
줄 꼴: {"s": 시작(초), "e": 끝(초), "x": 글} — .part 에만 {"src": 영상 파일의 [크기, 고친 때]} · {"c": 끝낸 토막 번호}
끝나는 값: 0 = 다 함 · 3 = 받아쓰는 사이 영상 파일이 바뀜(합침 · 다시 받음) → 결과를 남기지 않음, 나중에 처음부터 · 그 밖 = 실패"""
import json, os, subprocess, sys

CHUNK = 600  # 한 번에 받아쓰는 길이(초): 6시간 방송을 통째로 풀면 메모리를 1GB 넘게 씀


def lines(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    c = json.loads(line)
                except ValueError:  # 쓰다가 꺼져 잘린 마지막 줄
                    continue
                if isinstance(c, dict):
                    yield c


def stamp(src):
    st = os.stat(src)
    return [st.st_size, int(st.st_mtime)]


def main(src, out, model, lib, models, load=None):
    # 확인이 실패하면(느린 NAS · 파일이 바뀌는 중) 여기서 멈춤 — 예전엔 '소리 없음'으로 보고 빈 결과를 '다 함'으로 남겼음
    probe = lambda what: subprocess.run(["ffprobe", "-v", "error", *what, "-of", "csv=p=0", src], capture_output=True, text=True, timeout=300, check=True).stdout.strip()
    part, sig = out + ".part", stamp(src)
    old = list(lines(part))
    if old and old[0].get("src") != sig:  # 다른 파일(합치기 전 조각 · 다시 받기 전 영상)을 받아쓰던 것 → 버리고 처음부터
        os.remove(part)
        old = []
    done = max([c["c"] for c in old if "c" in c], default=-1)
    dur = float(probe(["-show_entries", "format=duration"]) or 0) if probe(["-select_streams", "a", "-show_entries", "stream=index"]) else 0  # 소리가 없는 영상은 빈 결과로 끝
    if (done + 1) * CHUNK < dur:
        if load is None:
            sys.path.insert(0, lib)
            import numpy as np
            from faster_whisper import WhisperModel
            m = WhisperModel(model, device="cpu", compute_type="int8", download_root=models, cpu_threads=int(os.environ.get("SPEECH_THREADS", "2")))
            def load(pcm):  # → [(시작, 끝, 글)]. 무슨 말인지는 토막마다 다시 알아냄: 처음 10분이 다른 나라 노래였다고 방송 전체를 그 말로 받아쓰지 않게
                segs, _ = m.transcribe(np.frombuffer(pcm, np.int16).astype(np.float32) / 32768, vad_filter=True)
                return [(s.start, s.end, s.text) for s in segs]
        with open(part, "a", encoding="utf-8") as f:
            f.write("\n" if old else json.dumps({"src": sig}) + "\n")  # 쓰다가 꺼져 잘린 마지막 줄에 새 줄이 붙어 버리지 않게
            for k in range(done + 1, int(dur // CHUNK) + 1):
                if k * CHUNK >= dur:
                    break
                pcm = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(k * CHUNK), "-t", str(CHUNK), "-i", src, "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                                     capture_output=True, check=True).stdout
                for a, b, x in load(pcm) if len(pcm) > 3200 else []:
                    if x.strip():
                        f.write(json.dumps({"s": round(k * CHUNK + a, 1), "e": round(k * CHUNK + b, 1), "x": x.strip()}, ensure_ascii=False) + "\n")
                f.write(json.dumps({"c": k}) + "\n")
                f.flush()
    if stamp(src) != sig or (dur and not os.path.exists(part)):  # 받아쓰는 사이 영상이 바뀜 · 쓰던 파일이 지워짐(조각을 합침) → 빈 결과를 '다 함'으로 남기지 않음
        if os.path.exists(part):
            os.remove(part)
        return 3
    with open(out + ".tmp", "w", encoding="utf-8") as f:
        f.writelines(json.dumps(c, ensure_ascii=False) + "\n" for c in lines(part) if "x" in c)
    os.replace(out + ".tmp", out)
    if os.path.exists(part):
        os.remove(part)
    return 0


if __name__ == "__main__":
    try:  # 가장 낮은 우선순위로, 치튜브가 꺼지면 같이 꺼지게 (남아서 같은 파일을 둘이 쓰지 않게)
        os.nice(19)
        import ctypes
        ctypes.CDLL("libc.so.6").prctl(1, 9)  # PR_SET_PDEATHSIG = SIGKILL
        if os.getppid() == 1:  # 그사이 이미 꺼졌음
            sys.exit(1)
    except (OSError, AttributeError):
        pass
    sys.exit(main(*sys.argv[1:6]))
