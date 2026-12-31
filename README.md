<p align="center">
  <img src="docs/images/banner.svg" alt="치튜브 ChiTube — 유튜브 · 치지직 자동 다운로더" width="100%">
</p>

<p align="center">
  <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/release-v2.6.1-ff0033" alt="v2.6.1"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white" alt="Docker">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/yt--dlp-powered-red" alt="yt-dlp">
  <img src="https://img.shields.io/badge/ffmpeg-007808?logo=ffmpeg&logoColor=white" alt="ffmpeg">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Synology-DSM%207.2+-B5B5B6?logo=synology&logoColor=white" alt="Synology">
  <img src="https://img.shields.io/badge/Linux-FCC624?logo=linux&logoColor=black" alt="Linux">
  <img src="https://img.shields.io/badge/macOS-000000?logo=apple&logoColor=white" alt="macOS">
  <img src="https://img.shields.io/badge/Windows-WSL%20%7C%20Docker%20Desktop-0078D6" alt="Windows">
  <img src="https://img.shields.io/badge/Portainer-13BEF9?logo=portainer&logoColor=white" alt="Portainer">
</p>

<p align="center"><b>한국어</b> · <a href="README.en.md">English</a></p>

<p align="center">
  <b>채널을 구독해 두면 새 영상을 알아서 받고, 생방송은 시작하자마자 녹화합니다.</b><br>
  받은 그대로 저장하는, 웹 화면 하나짜리 Docker 앱 — NAS · 리눅스 서버 · 맥 · 윈도우 어디서나 같은 방법으로 설치됩니다.
</p>

<p align="center">
  <a href="#-빠른-시작">빠른 시작</a> ·
  <a href="#-스크린샷">스크린샷</a> ·
  <a href="#-주요-기능">주요 기능</a> ·
  <a href="docs/MANUAL.md">사용 설명서</a> ·
  <a href="#-자주-묻는-질문">FAQ</a> ·
  <a href="CHANGELOG.md">변경 기록</a>
</p>

---

<p align="center">
  <img src="docs/images/home.png" alt="홈 — 지금 녹화 중 · 다음 방송 · 새 게시글" width="90%">
</p>

## 🚀 빠른 시작

필요한 것: **Docker** (Docker Compose v2 포함)

```sh
git clone https://github.com/aodrha03/chitube.git
cd chitube
docker compose up -d --build
```

브라우저에서 **`http://서버주소:8945`** 를 열면 끝입니다. 설정을 하나도 바꾸지 않아도 기본값으로 동작합니다.

| 저장 위치 | 내용 |
|---|---|
| `downloads/` | 받은 영상 (`.env` 의 `DOWNLOAD_DIR` 로 다른 디스크 지정 가능) |
| `config/` | 설정 · 데이터베이스 · 로그인 정보 |

### 📦 환경별 설치 파일

[Releases](https://github.com/aodrha03/chitube/releases/latest) 에서 내 환경에 맞는 파일을 받으세요. 압축을 풀면 맨 위의 **`설치방법.md`** 가 그 환경의 순서를 알려 줍니다. 파일은 리눅스용 · 윈도우용 둘이고, 시놀로지 · 포테이너는 리눅스용을 받아 아래 안내를 따르면 됩니다.

| 환경 | 받을 파일 | 설치 순서 |
|---|---|---|
| 시놀로지 (DSM 7.2+) | `chitube-버전-linux.zip` (리눅스와 같은 파일) | [시놀로지 설치](docs/install/synology.md) |
| 리눅스 · 맥 | `chitube-버전-linux.zip` (또는 `git clone`) | [리눅스 설치](docs/install/linux.md) |
| 포테이너 | 파일 없이 저장소 주소로 바로 (또는 `chitube-버전-linux.zip`) | [포테이너 설치](docs/install/portainer.md) |
| 윈도우 | `chitube-버전-windows.zip` — **`시작.bat` 더블클릭** | [윈도우 설치](docs/install/windows.md) |

## 📸 스크린샷

> 스크린샷은 데모용 가짜 데이터로 찍었습니다.

| 홈 — 지금 녹화 중 · 다음 방송 · 새 게시글 | 보는 화면 — 방송 지도 · 채팅 · 챕터 |
|:---:|:---:|
| <img src="docs/images/home.png" alt="홈 화면"> | <img src="docs/images/watch.png" alt="보는 화면"> |
| **영상 — 진행 중 · 대기 · 문제 · 받은 영상** | **고르기 — 여러 개 골라 한 번에 담기 · 다 봄** |
| <img src="docs/images/videos.png" alt="영상 화면"> | <img src="docs/images/select.png" alt="고르기 화면"> |
| **스트리머 — 배너 · 설명 · 영상 · 노래 · 게시글** | **게시글 — 사진은 크게, 글은 옆에** |
| <img src="docs/images/streamer.png" alt="스트리머 화면"> | <img src="docs/images/posts.png" alt="게시글 사진 크게 보기"> |
| **노래 — ChiTube Music · 내 플리** | **플리 — 전체 재생 · 섞어 재생** |
| <img src="docs/images/songs.png" alt="노래 화면"> | <img src="docs/images/playlist.png" alt="플리 화면"> |
| **가사 — 노래를 따라가고, 줄을 누르면 그 자리로** | **휴대폰 — 홈 · 보는 화면 · 가사** |
| <img src="docs/images/lyrics.png" alt="가사 화면"> | <img src="docs/images/phone.png" alt="휴대폰 화면"> |
| **구독 — 채널 그룹 · 지금 확인 · 바꾸기** | **달력 — 방송 · 올라온 영상 · 게시글 · 예정된 방송** |
| <img src="docs/images/subscriptions.png" alt="구독 화면"> | <img src="docs/images/calendar.png" alt="달력 화면"> |

<details>
<summary><b>⚙️ 설정 · 🌙 어두운 화면 · 🌐 English UI</b> — 밝기는 기기를 따르거나 직접 고르고, 화면 말은 오른쪽 위에서</summary>
<br>
<img src="docs/images/settings.png" alt="설정 화면">
<img src="docs/images/dark.png" alt="어두운 화면">
<img src="docs/images/english.png" alt="English UI">
</details>

## ✨ 주요 기능

| | <img src="https://img.shields.io/badge/YouTube-FF0033?logo=youtube&logoColor=white" alt="YouTube"> | <img src="https://img.shields.io/badge/치지직-00FFA3?logoColor=black" alt="치지직"> |
|---|---|---|
| **주소로 바로 받기** | 영상 · 숏츠 · 라이브 · 재생목록 | 다시보기 · 생방송 |
| **구독 (새 영상 자동)** | 채널 · 재생목록 · 발표곡 · 게시글, 확인 주기 30분 ~ 하루 | 채널, 생방송은 **10초마다** 확인 → 바로 녹화 |
| **로그인** | 멤버십 영상 | 성인 인증 영상 |
| **받는 속도** | 차단 예방을 위해 천천히 (동시 1개) | 다시보기 하나를 8갈래로 나눠 빠르게 |

### 🎬 받은 그대로 저장
- 올라온 영상 · 방송을 **다시 압축하지 않고 그대로** 저장 — 설정이 단순하고 그래픽카드가 필요 없음
- **해상도**만 고르면 됨: 최고 화질 · 4K · 1440p · 1080p(기본) · 720p · 480p · 360p — YouTube / 치지직 따로, 구독 채널마다, 받을 때마다
- 받은 영상은 웹 화면에서 바로 재생하거나 **저장**으로 내려받기

### 🔴 생방송 녹화
- 구독한 채널이 방송을 켜면 **10초 안에** 녹화 시작
- 녹화가 끊기면 **몇 초 안에 이어서** 녹화하고, 끊긴 시각 · 빠진 시간을 기록 (앞 조각의 정리를 기다리지 않음)
- **인터넷이 잠깐 끊겨도** 포기하지 않고, 돌아오면 이어서 녹화
- 방송이 끝나면 나뉜 녹화 파일을 **자동으로 한 파일로** (형식이 같을 때)
- 녹화 썸네일이 없으면 녹화 장면으로 만들어 둠
- 녹화 중에도 **미리보기** — 최근 10초를 저장되는 화질 그대로 재생
- 녹화하는 동안 **채팅도 같이 저장** — 영상 위치에 맞춰 흘러가고, 시각을 누르면 그 장면으로
- 녹화가 **실시간으로 담기고 있는지** 보임 — 끝나면 어디가 몇 초 비었는지 녹화 상태로 남음
- mp4 로 옮겨 담은 뒤 **확인하고 나서야 녹화 원본을 지움** (끝까지 옮겼는지 · 길이가 맞는지)
- 방송 **제목 · 카테고리가 바뀐 곳이 챕터**로 (치지직)
- **시험 녹화** — 중요한 방송 전에 1분 녹화해 서버가 제대로 녹화하는지 확인
- 녹화한 방송은 나중에 올라오는 **다시보기를 또 받지 않음** (녹화가 일부만 담았으면 다시보기도 받음)

### 📺 Plex · Jellyfin 에 바로
- 채널 = 쇼, 업로드 연도 = 시즌, 날짜 + 순번 = 에피소드
- 영상마다 **썸네일 · 자막(.srt) · nfo** 를 함께 저장, 채널 포스터까지
- 유튜브 설명란 타임스탬프를 **챕터**로 넣어 플레이어에서 구간 이동 (선택: SponsorBlock 광고 구간을 챕터로 **표시만**)

```
YouTube/채널명/Season 2026/채널명 - s2026e101801 - 2026-10-18 - 제목 [영상ID].mp4
```

### 🛡️ 알아서 관리
- **하루 2번 자동 점검** — 놓친 영상 · 손상된 파일 · 실패한 다운로드를 찾아 다시 받기
- 유튜브 **차단 신호를 감지하면 자동으로 쉬었다가** 다시 시작
- 디스크 공간이 부족하면 새 다운로드를 멈추고, 공간이 생기면 다시 시작. 지금처럼 받으면 **언제 찰지**도 미리 보임
- **원본이 지워져도 받은 영상은 그대로** — 다시 받기에 실패해도 기존 파일 보존
- **전체 감시** — 녹화 · 다운로드가 멈추면 몇 분 안에 정리하고 이어서 녹화 · 다시 받기, 일시적 오류는 1분 → 5분 → 15분 뒤 바로 다시
- **끊긴 녹화는 다시보기로 메우기** (치지직)
- **이어 녹화는 30초 앞에서부터** — 잠깐 끊긴 녹화는 겹친 만큼 잘라 빈 곳 없이 이어 붙임 · 꼭 남길 채널은 **예비 녹화**로 한 번 더 (치지직)
- **화질 올려 받기** — 막 올라와 낮은 화질로 받힌 유튜브 영상은 더 높은 화질이 생기면 다시 받음
- 올린 사람이 **제목 · 썸네일을 바꾸면** 예전 것을 기록으로 남김
- **스스로 고침** — 새 yt-dlp 로 안 켜지면 잘 됐던 버전으로 되돌려 켜고, 프로그램이 멈추면 다시 켬
- **받은 영상 목록 자동 백업** — 하루 한 번, 목록(DB)이 깨지면 백업으로 스스로 복구
- **파일 지문** — 디스크에서 조용히 망가진 파일(크기 · 날짜는 그대로인데 내용만 바뀜)을 찾아 알림
- **폴더에 넣은 영상 · 끊긴 녹화를 목록에** — 다른 치튜브로 받은 영상을 저장 폴더에 넣으면 알아봄
- 업데이트할 때 녹화 중이면 **끝난 뒤 자동으로** · **진단 파일** 하나로 문제 원인 확인

### 🧰 편의
- 구독 **필터** — 제목 포함 · 제외 단어, 최소 길이
- 제목 · 채널 **찾기**, 5가지 **정렬**, 실패한 영상 한 번에 다시 받기
- 대기 줄에 **왜 기다리는지 · 얼마나 걸릴지**, 새 받기만 잠깐 세우는 **받기 멈춤**
- **통계** — 받은 개수 · 용량을 날짜별 · 채널별로, **요약** — 어제 · 오늘 한 일과 스스로 고친 일
- **노래 메뉴** — 받은 노래만 모아 듣고, 가수별로 보고, 원하는 노래만 골라 **플리**로. 영상을 보며 듣거나 소리만, 다른 메뉴로 가도 이어짐. 노래가 아닌 것 · 빠진 노래는 직접 고침
- **구독 그룹** — 채널 여럿을 묶어 영상 · 생방송 · 노래 · 게시글 · 달력을 한 화면에
- **골라 보기** — 안 본 것만 · 숏츠 빼기 · 연도, 여러 개 골라 한 번에 담기, 마우스를 올리면 미리 보기, 재생 단축키
- **가사 · 잠들기 타이머** — 자막을 받아 둔 노래는 가사가 따라가고, 정한 시간 뒤에 저절로 멈춤
- **게시글 저장** — 구독한 유튜브 채널의 게시글(글 · 사진 · 투표)을 옛것까지, 원본이 지워져도 그대로. 사진은 크게 넘겨 보고, 사진이 있는 글만 모아 볼 수도 있음
- **발표곡 받기** — 구독한 유튜버의 노래(발표곡 탭 · 노래 영상)를 채널 폴더와 Music 폴더 두 곳에, 참여곡은 Music 폴더에
- **남이 받은 영상도 목록에** — 폴더에 넣으면 알아보고 이어 줌 (다시 받지 않음)
- 유튜브 **인기 댓글 저장**(선택), **같은 영상 찾기**(지울 것은 직접 고름)
- **홈** — 지금 녹화 중 · 다음 방송 · 새 게시글 · 이어서 보기 · 새로 들어온 영상 · 몇 년 전 오늘
- **보는 화면** — 유튜브처럼 큰 영상 + 채팅 + 다음 영상, 긴 방송용 **방송 지도**(채팅 몰린 곳 · 빈 곳 · 챕터 · 장면 미리보기), **작은 창**으로 계속 보기
- **스트리머 페이지 · 달력** — 채널 배너(움직이는 배너도) · 설명 · 링크와 전에 쓰던 것, 그 사람의 영상 · 숏츠 · 생방송 · 노래 · 사라진 영상, 방송한 날 · 그날 올라온 영상 · 게시글과 유튜브 예약 방송
- **찾고 모으기** — 챕터 · 채팅 · 댓글 · 책갈피까지 찾아 그 장면으로, 노래 방송 **곡 목록**, **책갈피**, **구간 저장**, **재생목록 · 묶음**, 합방 **같이 보기**
- **말한 내용으로 찾기** — 받아쓰기를 켜면 방송에서 한 말로 장면을 찾고 자막으로도 봄 (기본은 끔 · 켤 때 400~750MB 내려받음)
- 메뉴 6개(홈 · 영상 · 노래 · 구독 · 달력 · 설정), 밝기는 기기를 따르거나 늘 밝게 · 늘 어둡게, 휴대폰은 **홈 화면에 추가**해 앱처럼
- **설정 · 구독 백업 / 복원** — 서버를 옮길 때 파일 하나로
- 화면 언어 **한국어 / English**
- 프로그램(yt-dlp) 업데이트를 웹 화면에서 버튼 하나로

## 🏗️ 구조

```mermaid
flowchart LR
    U["🖥️ 웹 화면<br/>(브라우저)"] -->|주소 · 구독 · 설정| S["⚙️ FastAPI 서버"]
    S <--> DB[("🗂️ SQLite<br/>대기열 · 설정")]
    S --> W["👷 작업 스레드<br/>다운로드 · 녹화 · 구독 확인 · 점검"]
    W -->|yt-dlp| YT["▶ YouTube"]
    W -->|yt-dlp · 치지직 API| CZ["● 치지직"]
    W -->|받은 그대로| OUT[("📁 downloads/<br/>Plex · Jellyfin")]
```

| 구성 | 사용 기술 |
|---|---|
| 서버 | Python 3.12 · FastAPI · SQLite |
| 다운로드 | yt-dlp · aria2 (치지직 다시보기 나눠 받기) · deno |
| 영상 처리 | ffmpeg (영상 · 소리 합치기, 녹화를 mp4 로 옮겨 담기 — 다시 압축하지 않음) |
| 로그인 | 컨테이너 안 Chromium + noVNC (내 브라우저 창에서 직접 로그인) |
| 화면 | HTML 한 파일 (프레임워크 없음) |

## ⚙️ 기본값 한눈에

| 항목 | 기본값 | 바꾸는 곳 |
|---|---|---|
| 해상도 | 최대 1080p (받은 그대로 저장) | 설정 → 받기 |
| 유튜브 동시 다운로드 | 1개 · 24시간 최대 100개 | 설정 → 자세한 설정 |
| 치지직 동시 다운로드 · 녹화 | 2개 · 5개 | 설정 → 자세한 설정 |
| 구독 확인 주기 | 6시간 (치지직 생방송은 10초) | 설정 → 자세한 설정 · 구독 채널별 |
| 자동 점검 | 하루 2번 (새벽 4시 · 오후 4시) | 설정 → 자세한 설정 |
| 최소 여유 공간 | 20 GB | 설정 → 자세한 설정 |

## ❓ 자주 묻는 질문

<details>
<summary><b>NAS(시놀로지)에서 돌아가나요?</b></summary>

네. DSM 7.2 이상 Container Manager 에서 프로젝트를 만들면 됩니다. 받은 그대로 저장해서 CPU 를 거의 쓰지 않으므로 작은 모델(ARM 포함)에서도 됩니다. → [시놀로지 설치](docs/MANUAL.md#시놀로지-dsm-72-이상)
</details>

<details>
<summary><b>용량을 줄이는 압축(인코딩) 기능은 없나요?</b></summary>

없습니다. 받은 그대로 저장하고, 용량은 **해상도**로 조절합니다. → [해상도](docs/MANUAL.md#해상도)
</details>

<details>
<summary><b>유튜브에 차단당하지 않나요?</b></summary>

기본값이 천천히 받도록 맞춰져 있습니다 (동시 1개, 영상 사이 15~45초, 하루 100개). 차단 신호가 오면 자동으로 1시간 쉽니다. 동시 다운로드 수를 올리면 차단 위험이 커집니다.
</details>

<details>
<summary><b>멤버십 · 성인 인증 영상도 받을 수 있나요?</b></summary>

본인 계정으로 로그인하면 됩니다. 설정 → 로그인 → 브라우저로 로그인 → 평소처럼 로그인. 볼 수 있는 권한이 있는 영상만 받을 수 있습니다. → [로그인](docs/MANUAL.md#5-로그인-멤버십--성인-인증-영상)
</details>

<details>
<summary><b>녹화 중인 파일을 복사하거나 옮겨도 되나요?</b></summary>

**아니요, 어떤 OS 에서든 받는 중 · 녹화 중인 파일은 복사하거나 옮기지 마세요.** 복사 · 이동하는 방법(탐색기 · Finder · 네트워크 공유)과 Docker 가 폴더를 연결하는 방식에 따라 녹화가 멈추거나, 끝날 때 파일을 찾지 못해 mp4 로 저장이 안 될 수 있습니다. 녹화 중 확인은 영상 창의 **미리보기**를 쓰고, 복사 · 이동은 **받은 영상**으로 내려온 뒤에 하세요. (녹화가 멈추면 45초 뒤(설정으로 바꿀 수 있음) 자동으로 그때까지 녹화분을 저장하고 새 파일로 이어서 녹화하지만, 멈춘 동안은 빠집니다)
</details>

<details>
<summary><b>스트리머가 영상을 지우면 받은 파일도 지워지나요?</b></summary>

아니요. 이 프로그램은 받은 영상을 자동으로 지우지 않습니다. '다시 받기'를 눌러도 새로 받기에 성공해야 기존 파일을 바꾸고, 실패하면 기존 파일이 그대로 남습니다. 점검 때 채널에서 사라진 영상은 **원본 사라짐** 으로 표시만 됩니다.
</details>

<details>
<summary><b>밖에서(인터넷으로) 접속해도 되나요?</b></summary>

**그대로는 안 됩니다.** 웹 화면은 기본으로 비밀번호가 없고, 서버 폴더와 로그인된 계정에 접근할 수 있습니다. 밖에서 쓰려면 VPN(Tailscale, WireGuard 등)으로 집 네트워크에 들어와서 접속하거나, `.env` 에 `CHITUBE_PASSWORD` 를 정하고 https(리버스 프록시) 뒤에 두세요.
</details>

<details>
<summary><b>업데이트는 어떻게 하나요?</b></summary>

유튜브가 바뀌어 안 받아질 때는 설정 → 현황 → 상태 → **재시작해서 업데이트** (yt-dlp 최신 설치). 이 프로그램 자체는 치튜브 폴더에서 `sh update.sh` 한 줄입니다 (리눅스 · 맥 — 새 버전을 받아 프로그램 파일만 바꾸고 다시 빌드, `git clone` 했다면 `git pull && docker compose up -d --build`). 직접 할 때는 새 파일로 **덮어쓰고** `docker compose up -d --build` — 폴더째 지우면 받은 영상도 지워집니다. 설정 · 기록 · 받은 영상은 `config/` · `downloads/` 에 그대로 남습니다.
</details>

더 많은 내용은 **[사용 설명서](docs/MANUAL.md)** 의 [문제 해결](docs/MANUAL.md#11-문제-해결)을 보세요.

## ⚠️ 주의

- **웹 화면은 기본으로 비밀번호가 없습니다.** 집 안 네트워크에서만 쓰세요. 밖에서 접속해야 하면 `.env` 에 `CHITUBE_PASSWORD` 를 정하고 https(리버스 프록시 · VPN) 뒤에 두세요. 비밀번호 없이는 집 안 주소(IP · `localhost` · `.local`)로만 열립니다 — 도메인 주소로 열려면 비밀번호를 정하거나 `ALLOW_ORIGINS` 에 그 주소를 적으세요.
- 개인 소장 · 백업 용도의 도구입니다. 받은 영상의 저작권과 각 플랫폼(YouTube · 치지직) 이용약관을 지키는 책임은 사용자에게 있습니다.
- `config/` 폴더(로그인 쿠키 · 설정 · DB)는 계정 정보와 같습니다. 공유하거나 저장소에 올리지 마세요. (`.gitignore` 에서 제외됨)
- **상표 고지**: YouTube 는 Google LLC 의, 치지직(CHZZK)은 NAVER Corp. 의 상표입니다. 치튜브는 두 회사와 관련이 없는 비공식 도구이며, 두 회사의 후원이나 승인을 받지 않았습니다.

## 🙏 사용한 오픈소스

[yt-dlp](https://github.com/yt-dlp/yt-dlp) · [FFmpeg](https://ffmpeg.org/) · [FastAPI](https://fastapi.tiangolo.com/) · [Uvicorn](https://www.uvicorn.org/) · [deno](https://deno.com/) · [aria2](https://aria2.github.io/) · [noVNC](https://novnc.com/)

## 📄 라이선스

[MIT](LICENSE) © 2026 Lee Myung Gyun

<sub>YouTube 는 Google LLC 의, 치지직(CHZZK)은 NAVER Corp. 의 상표입니다. 치튜브는 두 회사와 관련이 없는 비공식 도구이며, 두 회사의 후원이나 승인을 받지 않았습니다.</sub>
