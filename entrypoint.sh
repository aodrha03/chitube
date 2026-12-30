#!/bin/sh
# 컨테이너 시작 (웹 화면의 "재시작해서 업데이트"도 이 과정을 거침)
mkdir -p /config/cache /downloads 2>/dev/null  # 폴더를 연결하지 않고 실행해도 시작되게
export PIP_DISABLE_PIP_VERSION_CHECK=1  # 업데이트 안내 문구는 끔 (동작엔 영향 없음)
pipi() { pip install -q --no-cache-dir --root-user-action=ignore --retries 2 --timeout 20 "$@"; }
ver() { python -c "import yt_dlp.version as v; print(v.__version__)" 2>/dev/null; }
ok_ver() { case "$1" in ""|*[!0-9.]*) return 1 ;; *) return 0 ;; esac; }  # 숫자와 점만 (파일에서 읽은 값을 명령에 넣기 전에 확인)
saved() { [ -f "/config/$1" ] || return 0; V=$(tr -d ' \r\n' < "/config/$1"); ok_ver "$V" && echo "$V"; }
# 지금 깔린 yt-dlp 로 치튜브가 불러와지는지 (네트워크 · DB 를 쓰지 않는 확인)
check() { (cd /app && timeout 180 python -c "import main; main.selfcheck()") >/tmp/selfcheck.log 2>&1; }
note() { printf '{"t": %s, "kind": "ytdlp", "msg": "%s"}\n' "$(date +%s)" "$1" >> /config/events.jsonl; echo "[치튜브] $1"; }

# 1) yt-dlp·deno 최신화 (유튜브가 자주 바뀜)
OLD=$(ver); PIN=$(saved ytdlp_pin); BAD=$(saved ytdlp_bad)
if [ -n "$PIN" ]; then    # 화면에서 "이전 버전으로 되돌리기"를 누름 → 그 버전에 고정 (고정을 풀 때까지 올리지 않음)
  [ "$OLD" = "$PIN" ] || pipi "yt-dlp[default]==$PIN"
elif [ -n "$BAD" ]; then  # 지난번에 치튜브를 못 켠 버전은 건너뛰고 그다음 최신으로
  pipi -U "yt-dlp[default]!=$BAD"
else
  pipi -U 'yt-dlp[default]'
fi
deno upgrade >/dev/null 2>&1

# 2) 새 yt-dlp 로 치튜브가 켜지는지 확인 → 안 되면 잘 됐던 버전으로 되돌림
#    (yt-dlp 가 크게 바뀌면 치튜브가 아예 안 켜져 웹 화면도 못 열었음 — 고칠 방법이 서버에 들어가는 것뿐이었음)
NEW=$(ver); GOODV=""
if check; then
  GOODV=$NEW
else
  echo "[치튜브] yt-dlp $NEW 로 시작 확인 실패:"; tail -3 /tmp/selfcheck.log
  LIST=$(pip index versions yt-dlp 2>/dev/null | sed -n 's/^Available versions: //p' | tr -d ' ' | tr ',' '\n' | head -6)
  for V in $(saved ytdlp_good) $OLD $LIST; do  # 마지막으로 잘 됐던 버전 → 올리기 전 버전 → 그 앞 버전들
    ok_ver "$V" && [ "$V" != "$NEW" ] || continue
    pipi "yt-dlp[default]==$V" || continue
    if check; then
      GOODV=$(ver)
      [ -n "$PIN" ] || echo "$NEW" > /config/ytdlp_bad
      note "새 yt-dlp $NEW 로는 치튜브가 켜지지 않아 $GOODV 로 되돌려 켬 (고쳐진 새 버전이 나오면 그때 올라감)"
      break
    fi
  done
  if [ -z "$GOODV" ]; then  # 어느 버전으로도 안 됨 = yt-dlp 탓이 아님 → 원래대로 두고 그대로 켜 봄
    pipi "yt-dlp[default]==$NEW"
    echo "[치튜브] 시작 확인을 통과한 yt-dlp 버전이 없습니다 — 그대로 켭니다 (자세한 내용: /tmp/selfcheck.log)"
  fi
fi
if [ -n "$GOODV" ]; then  # 잘 됐던 버전 기록 (되돌릴 곳 · 화면의 "이전 버전")
  echo "$GOODV" > /config/ytdlp_good
  [ "$(tail -1 /config/ytdlp_versions 2>/dev/null)" = "$GOODV" ] || echo "$GOODV" >> /config/ytdlp_versions
  tail -5 /config/ytdlp_versions > /config/ytdlp_versions.tmp && mv /config/ytdlp_versions.tmp /config/ytdlp_versions
fi

# 3) /config·/downloads 소유권을 PUID/PGID 로 (시놀로지/NAS 파일 권한)
#    받는 폴더는 맨 위 폴더의 주인이 다를 때만 — 켤 때마다 파일 몇만 개를 다 훑으면 그만큼 늦게 켜짐 (녹화 중에 다시 켜지면 그동안 녹화가 빔)
chown -R "$PUID:$PGID" /config 2>/dev/null || true
[ "$(stat -c %u:%g /downloads 2>/dev/null)" = "$PUID:$PGID" ] || chown -R "$PUID:$PGID" /downloads 2>/dev/null || true

# 4) PUID 로 실제 쓸 수 있는지 확인 → 못 쓰면 sqlite "unable to open database file" 대신 원인을 또렷하게
for d in /config /downloads; do
  if ! setpriv --reuid="$PUID" --regid="$PGID" --clear-groups sh -c "touch $d/.perm_test 2>/dev/null && rm -f $d/.perm_test"; then
    echo "============================================================"
    echo " [권한 오류] '$d' 폴더에 쓸 수 없습니다 (현재 PUID=$PUID PGID=$PGID)."
    echo "  호스트에서 이 폴더를 해당 계정이 쓸 수 있게 해주세요:"
    echo "    - 리눅스/시놀로지(SSH): sudo chown -R $PUID:$PGID <호스트의 그 폴더>"
    echo "    - 시놀로지 DSM: 공유폴더 권한에서 그 계정에 '읽기/쓰기' 허용"
    echo "    - 빠른 확인: .env 에서 PUID=0, PGID=0 으로 두고 다시 실행"
    echo " [Permission error] Cannot write to '$d' (PUID=$PUID PGID=$PGID)."
    echo "  Make the folder writable for that account on the host: sudo chown -R $PUID:$PGID <that folder>,"
    echo "  or on Synology allow Read/Write for the account in shared folder permissions,"
    echo "  or quick check: set PUID=0 and PGID=0 in .env and start again."
    echo "============================================================"
    exit 1
  fi
done

# 5) 멈춤 지킴이를 같이 띄우고 (치튜브가 통째로 멈추면 다시 켬 · $$ = 아래 exec 뒤 치튜브의 PID), PUID/PGID 권한으로 실행
setpriv --reuid="$PUID" --regid="$PGID" --clear-groups python /app/guard.py $$ &
# --no-access-log: 화면이 2초마다 묻는 줄이 로그를 뒤덮지 않게. 누른 것 · 실패 · 느린 답은 치튜브가 직접 남김 (main.py 의 Guard)
exec setpriv --reuid="$PUID" --regid="$PGID" --clear-groups uvicorn main:app --host 0.0.0.0 --port 8000 --no-access-log
