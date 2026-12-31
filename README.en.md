<p align="center">
  <img src="docs/images/banner.svg" alt="ChiTube — YouTube & Chzzk auto-downloader" width="100%">
</p>

<p align="center">
  <a href="CHANGELOG.en.md"><img src="https://img.shields.io/badge/release-v2.6.1-ff0033" alt="v2.6.1"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white" alt="Docker">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/yt--dlp-powered-red" alt="yt-dlp">
  <img src="https://img.shields.io/badge/ffmpeg-007808?logo=ffmpeg&logoColor=white" alt="ffmpeg">
</p>

<p align="center"><a href="README.md">한국어</a> · <b>English</b></p>

<p align="center">
  <b>Subscribe to channels and ChiTube downloads new videos on its own — and starts recording live streams the moment they go live.</b><br>
  A self-hosted Docker app with a simple web UI that saves videos exactly as downloaded. Installs the same way on a NAS, Linux server, Mac or Windows.
</p>

<p align="center">
  <a href="#-quick-start">Quick start</a> ·
  <a href="#-screenshots">Screenshots</a> ·
  <a href="#-features">Features</a> ·
  <a href="docs/MANUAL.en.md">User manual</a> ·
  <a href="#-faq">FAQ</a> ·
  <a href="CHANGELOG.en.md">Changelog</a>
</p>

---

<p align="center">
  <img src="docs/images/english.png" alt="ChiTube web UI in English" width="90%">
</p>

> The web UI can be switched to **English** with the button at the top right. See the **[user manual](docs/MANUAL.en.md)** for details (per-platform install guides are linked below).

## 🚀 Quick start

Requirement: **Docker** (with Docker Compose v2)

```sh
git clone https://github.com/aodrha03/chitube.git
cd chitube
docker compose up -d --build
```

Open **`http://<server>:8945`** in your browser. It works with the default settings out of the box.

| Folder | Contents |
|---|---|
| `downloads/` | Downloaded videos (use `DOWNLOAD_DIR` in `.env` to point to another disk) |
| `config/` | Settings, database and login info |

To update later, run `sh update.sh` in the ChiTube folder (Linux · macOS: replaces the program files only and rebuilds; with a git clone use `git pull && docker compose up -d --build`). `config/` and `downloads/` are never touched.

### 📦 Install packages

Get the file for your platform from [Releases](https://github.com/aodrha03/chitube/releases/latest). Each zip contains a short install guide in Korean (`설치방법.md`) and English (`INSTALL.en.md`). There are two files, Linux and Windows; on Synology or Portainer take the Linux one and follow the guide below.

| Platform | File | Notes |
|---|---|---|
| Synology (DSM 7.2+) | `chitube-<ver>-linux.zip` (same file as Linux) | [Synology install](docs/install/synology.en.md) |
| Linux · macOS | `chitube-<ver>-linux.zip` (or `git clone`) | [Linux install](docs/install/linux.en.md) |
| Portainer | Stack from this repository URL (or `chitube-<ver>-linux.zip`) | [Portainer install](docs/install/portainer.en.md) |
| Windows | `chitube-<ver>-windows.zip` — double-click **`시작.bat`** (start) | [Windows install](docs/install/windows.en.md) |

## 📸 Screenshots

> Taken with made-up demo data. The Korean UI is shown; every page is also available in English.

| Home — recording now · next broadcast · new posts | Watch page — stream map · chat · chapters |
|:---:|:---:|
| <img src="docs/images/home.png" alt="Home"> | <img src="docs/images/watch.png" alt="Watch page"> |
| **Videos — in progress · waiting · problems · downloaded** | **Select — add several to a list or mark as watched** |
| <img src="docs/images/videos.png" alt="Videos"> | <img src="docs/images/select.png" alt="Select"> |
| **Streamer — banner · description · videos · songs · posts** | **Posts — large photo with the text beside it** |
| <img src="docs/images/streamer.png" alt="Streamer page"> | <img src="docs/images/posts.png" alt="Post photo"> |
| **Songs — ChiTube Music · my playlists** | **Playlist — play all · shuffle** |
| <img src="docs/images/songs.png" alt="Songs"> | <img src="docs/images/playlist.png" alt="Playlist"> |
| **Lyrics — follow the song, click a line to jump** | **Phone — home · watch page · lyrics** |
| <img src="docs/images/lyrics.png" alt="Lyrics"> | <img src="docs/images/phone.png" alt="Phone"> |
| **Subscribe — groups · check now · edit** | **Calendar — streams · uploads · posts · scheduled** |
| <img src="docs/images/subscriptions.png" alt="Subscriptions"> | <img src="docs/images/calendar.png" alt="Calendar"> |

## ✨ Features

| | <img src="https://img.shields.io/badge/YouTube-FF0033?logo=youtube&logoColor=white" alt="YouTube"> | <img src="https://img.shields.io/badge/Chzzk-00FFA3?logoColor=black" alt="Chzzk"> |
|---|---|---|
| **Download by URL** | Videos · Shorts · Live · Playlists | Replays · Live streams |
| **Subscriptions** | Channels · playlists · songs · posts, check every 30 min – 1 day | Channels, live checked **every 10 s** → record immediately |
| **Login** | Members-only videos | Age-restricted videos |
| **Speed** | Slow on purpose to avoid blocks (1 at a time) | Replays split into 8 parallel connections |

### 🎬 Saved as downloaded
- Videos and streams are saved **as they are, with no re-encoding** — simple settings, no graphics card needed
- Just pick a **resolution**: best available · 4K · 1440p · 1080p (default) · 720p · 480p · 360p — per platform, per subscription, or per download
- Play in the browser, or download with **Save**

### 🔴 Live recording
- Starts recording **within 10 s** of a subscribed channel going live
- If a recording breaks, it **continues in a new file within seconds** and logs when and how long it was cut (without waiting for the previous part to be saved)
- A **short internet outage** does not end the recording: it continues once the connection is back
- When the stream ends, split parts are **joined into one file automatically** (when their formats match)
- Streams that were cut are **filled in from the replay** (Chzzk)
- **Continuations start 30 seconds back** — a short interruption is joined without a gap (the overlap is trimmed); **Backup recording** records must-keep channels a second time (Chzzk)
- **Live preview** of the last 10 s while recording
- **Chat is saved** while recording — it scrolls with the video, and clicking a time jumps to that moment
- Shows whether a recording is **keeping up with real time**, and afterwards where and how long any gaps were
- The original recording is deleted **only after the mp4 copy is verified** (read to the end, right length)
- **Title or category changes become chapters** (Chzzk)
- **Test recording** — record one minute before an important stream to check the server

### 📺 Plex · Jellyfin ready
- Channel = show, upload year = season, date + index = episode
- Thumbnail · subtitles (.srt) · .nfo saved next to each video, plus a channel poster
- YouTube chapters embedded (optional: SponsorBlock segments **marked** as chapters, never cut)

```
YouTube/Channel/Season 2026/Channel - s2026e101801 - 2026-10-18 - Title [videoID].mp4
```

### 🛡️ Runs unattended
- **Watchdog**: stalled recordings and downloads are cleaned up within minutes and resumed or retried
- Network/server errors are retried after 1 → 5 → 15 minutes; full **audit twice a day** for missed or broken files
- Pauses automatically when YouTube signals a block, and when disk space runs low; it also shows **when the disk will be full** at the current pace
- **Quality upgrade** — a fresh YouTube video that was only available in low quality is downloaded again once a better one appears
- Keeps a **history of changed titles and thumbnails**
- **Fixes itself** — goes back to the last working yt-dlp if a new one stops ChiTube from starting, and restarts if it freezes
- **Automatic backup of the download list** — daily; a damaged database is restored from the backup
- **File fingerprints** — finds files the disk damaged silently (same size and date, different content) and tells you
- **Recognises videos you put in the folders** and recordings that were cut off from the list
- **Never deletes your downloads** — re-downloading only replaces a file after the new one succeeds
- Updates wait until live recordings finish · **diagnostics file** for troubleshooting

### 🧰 Convenience
- Subscription **filters** (title include/exclude, minimum length)
- Search, 5 sort orders, retry all failed videos at once
- The queue tells you **why it is waiting and how long**; **Hold** stops new downloads for a while
- **Statistics** — count and size by day and by channel; **Summary** — what happened yesterday and today, and what was fixed automatically
- **Songs menu** — only your songs, by artist, with **playlists** made from the ones you pick; watch the video or listen to audio only while using other pages. Remove what is not a song, or add one that was missed
- **Subscription groups** — gather several channels and see their videos, live streams, songs, posts and calendar in one place
- **Easy picking** — unwatched only, without Shorts or by year, add several videos to a list at once, previews on hover, playback shortcuts
- **Lyrics and sleep timer** — lyrics follow along for songs with saved subtitles, and the music stops at the time you choose
- **Saved posts** — text, photos and polls from the YouTube channels you subscribe to, kept even if the original is deleted; view photos large, or only the posts with photos
- **Songs in both places** — a subscribed artist's releases and song videos go to the channel folder and `Music/`, collaborations to `Music/`
- **Videos downloaded by others** — put them in the folders and they are recognised and linked, not downloaded again
- Optional **YouTube top comments**, and **Find duplicates** (you choose what to delete)
- **Home** — recording now, next broadcast, new posts, continue watching, new videos, on this day
- **Watch page** — large player with chat and up next, a **stream map** for long streams (chat peaks, gaps, chapters, scene preview), and a **mini player**
- **Streamer page · Calendar** — the channel's banner (moving ones too), description and links, with earlier ones kept; a person's videos, Shorts, live streams, songs and "source gone"; broadcast days, that day's uploads and posts, and scheduled YouTube streams
- **Find and collect** — search chapters, chat, comments and bookmarks and jump to the scene; **song lists** for singing streams, **bookmarks**, **clips**, **playlists · collections**, and **Watch together** for collabs
- **Search what was said** — optional transcription turns speech into search hits and a subtitle track (off by default; downloads 400–750 MB when turned on)
- Six menus (Home · Videos · Songs · Subscribe · Calendar · Settings); light or dark follows the device or your choice; add it to a phone's home screen like an app
- Settings & subscriptions **backup / restore**
- UI in **Korean / English** (server log and error messages stay in Korean)

## ❓ FAQ

<details>
<summary><b>Does it run on a Synology NAS?</b></summary>

Yes, with Container Manager on DSM 7.2+. Videos are saved as downloaded, so it barely uses the CPU and runs on small models (ARM included).
</details>

<details>
<summary><b>Is there a compression (encoding) feature to save space?</b></summary>

No. Videos are saved as downloaded, and you control their size with the **resolution**. → [Resolution](docs/MANUAL.en.md#resolution)
</details>

<details>
<summary><b>Will YouTube block me?</b></summary>

The defaults are deliberately slow (1 download at a time, 15–45 s between videos, 100 per day). If YouTube signals a block, ChiTube pauses automatically. Raising concurrency increases the risk.
</details>

<details>
<summary><b>Can I copy a file while it is being recorded?</b></summary>

**No — on any OS.** Copying or moving a file that is still downloading/recording can stall the recording. Use **Preview** in the video window instead, and copy files after they appear under **Downloaded**.
</details>

<details>
<summary><b>Can I open it to the internet?</b></summary>

**Not as it is.** The web UI has no password by default and can access server folders and your logged-in accounts. Use a VPN (Tailscale, WireGuard, …) to reach it from outside, or set `CHITUBE_PASSWORD` in `.env` and put it behind https (a reverse proxy).
</details>

## ⚠️ Notes

- **The web UI has no password by default.** Use it on your home network only. If you need outside access, set `CHITUBE_PASSWORD` in `.env` and put it behind https (reverse proxy or VPN). Without a password it only opens on home addresses (an IP, `localhost`, `.local`) — to open it on a domain name, set the password or list the address in `ALLOW_ORIGINS`.
- This is a tool for personal archiving and backup. You are responsible for respecting copyright and each platform's terms of service.
- The `config/` folder (login cookies, settings, DB) is as sensitive as your account. Do not share it or commit it (excluded by `.gitignore`).
- **Trademarks**: YouTube is a trademark of Google LLC, and Chzzk (치지직) is a trademark of NAVER Corp. ChiTube is an unofficial tool, not affiliated with, sponsored or endorsed by either company.

## 🙏 Built with

[yt-dlp](https://github.com/yt-dlp/yt-dlp) · [FFmpeg](https://ffmpeg.org/) · [FastAPI](https://fastapi.tiangolo.com/) · [Uvicorn](https://www.uvicorn.org/) · [deno](https://deno.com/) · [aria2](https://aria2.github.io/) · [noVNC](https://novnc.com/)

## 📄 License

[MIT](LICENSE) © 2026 Lee Myung Gyun
