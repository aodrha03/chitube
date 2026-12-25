#!/bin/sh
# 치튜브 업데이트 (리눅스 · 맥) — 새 버전을 받아 프로그램 파일만 바꾸고 다시 빌드합니다.
#   sh update.sh            가장 새 버전으로
#   sh update.sh 2.2.0      그 버전으로 (예전 버전으로 되돌릴 때도)
#   sh update.sh -y         생방송을 녹화하는 중이어도 묻지 않고
# 건드리지 않는 것: config/ (설정 · 목록 · 로그인) · downloads/ (받은 영상) · .env
# 바꾸기 전의 프로그램 파일은 .update-backup/ 에 남깁니다. 새 버전이 빌드되지 않으면 그 파일로 되돌리고, 돌고 있던 치튜브는 그대로 둡니다.
#
# ChiTube updater (Linux / macOS): downloads a release, replaces the program files only and rebuilds.
#   sh update.sh [-y] [version]
# Never touches config/, downloads/ or .env. The previous program files are kept in .update-backup/;
# if the new version does not build they are put back and the running ChiTube is left alone.
set -eu

die() { echo "$*" >&2; exit 1; }

main() {
  base=${CHITUBE_UPDATE_BASE:-https://github.com/aodrha03/chitube}  # 받는 곳 (시험할 때만 바꿈)
  yes='' ver='' self=''
  if [ -f "$0" ]; then case "${0##*/}" in *.sh) self=$0 ;; esac; fi  # 'curl … | sh' 로 돌 때는 $0 이 셸 이름 → 지금 있는 폴더에서
  for a in "$@"; do
    case "$a" in
      -y|--yes) yes=1 ;;
      -h|--help) if [ -n "$self" ]; then sed -n '2,12p' "$self" | sed 's/^# \{0,1\}//'; else echo "sh update.sh [-y] [버전 / version]"; fi; return 0 ;;
      -*) die "모르는 옵션: $a / Unknown option: $a" ;;
      *) ver=$a ;;
    esac
  done

  [ -z "$self" ] || cd "$(dirname "$self")"
  [ -f docker-compose.yml ] && [ -f Dockerfile ] && [ -f app/main.py ] ||
    die "치튜브 폴더가 아닙니다 — docker-compose.yml 이 있는 폴더에서 실행하세요. / Run this inside the ChiTube folder (the one with docker-compose.yml)."
  [ ! -e .git ] ||
    die "git 으로 받은 폴더입니다. 이렇게 하세요: git pull && docker compose up -d --build / This is a git clone: use git pull instead."
  for c in curl tar docker; do
    command -v "$c" >/dev/null 2>&1 || die "$c 이(가) 필요합니다. / $c is required."
  done
  if docker compose version >/dev/null 2>&1; then dc="docker compose"
  elif command -v docker-compose >/dev/null 2>&1; then dc="docker-compose"
  else die "docker compose 가 필요합니다. / docker compose is required."
  fi

  cur=$(sed -n 's/^APP_VERSION = "\([^"]*\)".*/\1/p' app/main.py | head -n 1)
  if [ -z "$ver" ]; then  # 가장 새 릴리스: 그 주소가 넘겨 주는 곳(…/releases/tag/버전)에서 버전을 읽음
    url=$(curl -fsSLI -o /dev/null -w '%{url_effective}' "$base/releases/latest") ||
      die "새 버전을 확인하지 못했습니다 (인터넷 연결을 확인하세요). / Could not check for the latest version."
    case "$url" in
      */releases/tag/*) ver=${url##*/releases/tag/} ;;
      *) die "릴리스를 찾지 못했습니다. / No release found." ;;
    esac
  fi
  case "$ver" in
    ''|*[!0-9A-Za-z._-]*) die "버전 이름이 이상합니다: $ver / Bad version name: $ver" ;;
  esac
  if [ "$ver" = "$cur" ]; then
    echo "이미 $cur 입니다. / Already on $cur."
    return 0
  fi

  if [ -z "$yes" ]; then  # 녹화하는 중이면 물어봄: 다시 켜지는 동안 녹화가 잠깐 끊김 (켜지면 이어서 녹화)
    rec=$($dc exec -T chitube python -c "import sqlite3; print(sqlite3.connect('/config/app.db').execute(\"SELECT COUNT(*) FROM jobs WHERE status='downloading' AND live=1\").fetchone()[0])" 2>/dev/null) || rec=0
    case "$rec" in ''|*[!0-9]*) rec=0 ;; esac
    if [ "$rec" -gt 0 ]; then
      printf '%s' "지금 생방송 ${rec}개를 녹화하고 있습니다. 업데이트하면 녹화가 잠깐 끊겼다가 이어집니다. 계속할까요? [y/N] / Recording ${rec} live stream(s) now; updating interrupts them briefly. Continue? [y/N] "
      ans=''
      { read -r ans < /dev/tty; } 2>/dev/null || { ans=''; echo; }  # 답할 터미널이 없으면(예약 실행 등) 그만두는 쪽으로
      case "$ans" in
        y|Y|yes|YES) ;;
        *) echo "그만둡니다. 녹화가 끝난 뒤 다시 실행하세요. / Cancelled — run it again after the recording ends."; return 0 ;;
      esac
    fi
  fi

  tmp=$(mktemp -d) || die "임시 폴더를 만들지 못했습니다. / Could not create a temporary folder."
  trap 'rm -rf "$tmp"' EXIT
  echo "받는 중: $ver / Downloading $ver"
  # 받은 파일이 있는지도 봄: curl 은 버전에 따라 없는 주소(404)에서도 성공했다고 답하는 일이 있음
  curl -fsSL -o "$tmp/src.tgz" "$base/archive/refs/tags/$ver.tar.gz" && [ -s "$tmp/src.tgz" ] ||
    die "받지 못했습니다 — 버전 이름과 인터넷 연결을 확인하세요. / Download failed: check the version name and your connection."
  mkdir "$tmp/x"
  tar -xzf "$tmp/src.tgz" -C "$tmp/x" || die "압축을 풀지 못했습니다. / Could not unpack the download."
  src=$(find "$tmp/x" -mindepth 1 -maxdepth 1 -type d | head -n 1)
  [ -n "$src" ] && [ -f "$src/docker-compose.yml" ] && [ -f "$src/Dockerfile" ] && [ -f "$src/app/main.py" ] ||
    die "받은 파일이 치튜브가 아닙니다. / The download is not a ChiTube release."
  got=$(sed -n 's/^APP_VERSION = "\([^"]*\)".*/\1/p' "$src/app/main.py" | head -n 1)
  [ "$got" = "${ver#v}" ] ||  # 태그가 엉뚱한 커밋에 붙었으면 설치한 뒤에도 버전이 안 맞아, 실행할 때마다 다시 받게 됨
    die "받은 묶음의 버전($got)이 요청한 버전($ver)과 다릅니다 — 아무것도 바꾸지 않았습니다. / The download says version $got, not $ver; nothing was changed."

  # 프로그램 파일만: 내 자료(config · downloads · .env)는 받은 묶음에 있어도 건너뜀
  bak=.update-backup
  mkdir -p "$bak"
  for f in "$src"/* "$src"/.[!.]*; do
    [ -e "$f" ] || continue
    n=${f##*/}
    case "$n" in config|downloads|.env|.git|"$bak") continue ;; esac
    [ ! -e "$n" ] || cp -R "$n" "$bak/" || die "예전 파일을 남겨 두지 못해 그만둡니다 (디스크 공간 · 권한 확인). 아무것도 바꾸지 않았습니다. / Could not back up the current files; nothing was changed."
  done
  echo "$cur" > "$bak/VERSION"
  for f in "$src"/* "$src"/.[!.]*; do
    [ -e "$f" ] || continue
    n=${f##*/}
    case "$n" in config|downloads|.env|.git|"$bak") continue ;; esac
    cp -R "$f" . || { restore; die "새 파일을 넣지 못해 예전 파일로 되돌렸습니다 (디스크 공간 · 권한 확인). / Could not copy the new files; the previous files were put back."; }
  done

  echo "빌드하는 중 (몇 분 걸릴 수 있습니다) / Building — this can take a few minutes"
  if ! $dc build; then  # 돌고 있던 치튜브는 아직 예전 것 그대로
    restore
    die "새 버전을 빌드하지 못해 예전 파일($cur)로 되돌렸습니다. 치튜브는 그대로 돌고 있습니다. / The new version did not build; the previous files ($cur) were put back and ChiTube keeps running."
  fi
  $dc up -d
  echo "끝: $cur → $ver. 브라우저에서 새로 고치세요. 예전 프로그램 파일은 $bak/ 에 있습니다. / Done: $cur → $ver. Reload the page; the previous program files are in $bak/."
}

restore() {  # .update-backup/ 에 남긴 예전 프로그램 파일을 제자리에
  for f in "$bak"/* "$bak"/.[!.]*; do
    [ -e "$f" ] || continue
    [ "${f##*/}" = VERSION ] || cp -R "$f" . || echo "되돌리지 못한 파일: ${f##*/} — $bak/ 에서 직접 옮기세요. / Could not restore ${f##*/}; copy it back from $bak/." >&2
  done
}

main "$@"; exit  # 한 줄에: 이 파일이 새 버전으로 바뀐 뒤에는 더 읽지 않게
