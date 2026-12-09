# ChiTube User Manual

[← README](../README.en.md) · [한국어](MANUAL.md) · **English**

> YouTube is a trademark of Google LLC, and Chzzk (치지직) is a trademark of NAVER Corp. ChiTube is an unofficial tool, not affiliated with, sponsored or endorsed by either company.

> The web UI can be switched to English with the **English** button at the top right. Menu names below follow the English UI. Folder names created on disk (e.g. `Season 2026`) are the same in both languages.

## Contents

1. [Installation](#1-installation)
   - [Linux · macOS · Windows](#linux--macos--windows) · [Synology (DSM 7.2+)](#synology-dsm-72) · [Portainer](#portainer)
2. [Tour of the UI](#2-tour-of-the-ui)
3. [Downloading · Subscriptions](#3-downloading--subscriptions)
4. [Live recording](#4-live-recording)
5. [Login (members-only · age-restricted videos)](#5-login-members-only--age-restricted-videos)
6. [Resolution · Subtitles · Chapters](#6-resolution--subtitles--chapters)
7. [Save location · Plex · Jellyfin](#7-save-location--plex--jellyfin)
8. [Notices · Automatic audit](#8-notices--automatic-audit)
9. [Avoiding YouTube blocks](#9-avoiding-youtube-blocks)
10. [Backup · Updates](#10-backup--updates)
11. [Troubleshooting](#11-troubleshooting)
12. [Upgrading from 1.x to 2.0](#12-upgrading-from-1x-to-20)

---

## 1. Installation

> Short per-platform guides: [Synology](install/synology.en.md) · [Linux · macOS](install/linux.en.md) · [Portainer](install/portainer.en.md) · [Windows](install/windows.en.md)

On every platform, put the **whole project folder** (`Dockerfile`, `entrypoint.sh`, `docker-compose.yml`, `app/`, and the empty `config/` and `downloads/` folders) on the server and run it with `docker-compose.yml`. It works with the defaults, so you don't need to edit any file.

When it's running, open `http://<server>:8945` in your browser.

> ⚠ Don't remove `restart: unless-stopped` from `docker-compose.yml`. The "Restart to update" button relies on it to start ChiTube again.

### Linux · macOS · Windows

Requirements: Docker + Docker Compose v2 (the `docker compose` command). On Windows, WSL or Docker Desktop.

```sh
cd chitube
docker compose up -d --build
```

**Change the save location / file owner (optional)**

```sh
cp .env.example .env
nano .env          # edit DOWNLOAD_DIR, PUID, PGID
docker compose up -d
```

| Setting | Meaning | Example |
|---|---|---|
| `PORT` | Web UI port | `8945` |
| `DOWNLOAD_DIR` | Where videos are saved (default `./downloads`) | `/mnt/hdd/YouTube`, external drive on Mac `/Volumes/Drive/YouTube` |
| `PUID` / `PGID` | Owner of saved files — uid/gid from the `id` command (keep 0 on Mac) | `1000` / `1000` |
| `TZ` | Time zone | `Asia/Seoul` |
| `CHITUBE_PASSWORD` | Web UI password. Empty = none. When set, the browser shows a login box (any user name) | `a-long-password` |
| `ALLOW_ORIGINS` | The address(es) you open, comma-separated. ① To open ChiTube on a domain name without a password — with no password it only opens on home addresses (an IP, `localhost`, a name without dots, `.local` …); anything else gets a 403 telling you to set a password ② If a reverse proxy rewrites the Host header and you see "request from another site was blocked" | `tube.example.com` |

To use an external drive on a Mac, add `/Volumes` under Docker Desktop → Settings → File sharing.

**Windows**: unzip `chitube-<ver>-windows.zip` and double-click **`시작.bat`** (start). `중지.bat` stops it. Settings and videos are kept.

### Synology (DSM 7.2+)

1. Install **Container Manager** from Package Center.
2. In **File Station**, create a `docker/chitube` folder and upload the whole project folder.
   - The empty `config/` and `downloads/` folders must be there too. Synology doesn't create missing folders, so you'd get `Bind mount failed: '.../config' does not exist`. If they were skipped during upload, create them in File Station.
3. **Container Manager → Project → Create**
   - Path: `docker/chitube` (the folder with the compose file)
   - Source: "Use existing docker-compose.yml" → Next → Done (the first build takes a few minutes)
4. Open `http://<NAS>:8945`

> ⚠ **Keep PUID/PGID in `.env` at the default 0.** Synology creates the `config` and `downloads` folders as root, so changing PUID to e.g. 1026 makes the container restart forever with `unable to open database file`.

- Saving to another shared folder or USB: set `DOWNLOAD_DIR=/volume1/video/YouTube` in `.env` (USB: `/volumeUSB1/usbshare/YouTube`). Create the folder in File Station first.
- Only if you want files owned by your account: over SSH run `sudo chown -R 1026:100 <config folder> <save folder>`, then set `PUID=1026`, `PGID=100` in `.env` (your own `id` values).

### Portainer

ChiTube builds its own image, so the Web editor alone won't work.

**Option A — Repository (recommended)**

1. Stacks → **Add stack** → name `chitube`
2. Build method: **Repository** → Repository URL `https://github.com/aodrha03/chitube`, reference `refs/heads/main`, Compose path `docker-compose.yml`
3. (Optional) Environment variables `DOWNLOAD_DIR`, `PUID`, `PGID`
4. **Deploy the stack** — to update later: **Pull and redeploy**

**Option B — Build the image on the server, then a stack**

```sh
cd chitube
docker build -t chitube:latest .
```

Stacks → Add stack → paste into the Web editor (use real server paths):

```yaml
services:
  youtube:
    image: chitube:latest
    container_name: chitube
    ports:
      - "8945:8000"
    environment:
      - TZ=Asia/Seoul
      - PUID=0
      - PGID=0
      - CHITUBE_PASSWORD=          # web UI password (empty = none)
    volumes:
      - /opt/chitube/config:/config
      - /mnt/hdd/YouTube:/downloads
      - /:/host                      # to use absolute server paths as save locations
    restart: unless-stopped
```

---

## 2. Tour of the UI

<p align="center"><img src="images/english.png" alt="Videos page" width="90%"></p>

There are three menus. The **address bar** at the top stays on every page.

| Menu | What it does |
|---|---|
| **Videos** | In progress → Waiting → Problems → Downloaded, all on one page. Downloaded videos can be filtered by YouTube / Chzzk, searched and sorted |
| **Subscribe** | Your subscribed channels: show videos, check now, edit |
| **Settings** | Login, resolution and save folder, more settings (folded), status, statistics (count, size, per channel), download audit, maintenance (backup, logs, find duplicates) — split into three tabs: **Settings** (download, login, more settings in five groups) / **Overview** (status, statistics, audit, recent activity) / **Maintenance** (backup, clean up, files for problem reports). When you change a value, a **Save · Undo** bar appears at the bottom |

- The **notice strip** under the address bar shows only what needs attention: YouTube block pause, new errors, free space, updates.
- Red dot = YouTube, green dot = Chzzk. The left edge of the address bar takes the same colour when you paste an address.
- **English / 한국어** at the top right switches the UI language (remembered in the browser). Log and error messages written by the server stay in Korean.
- The UI follows your device's light / dark setting.

## 3. Downloading · Subscriptions

### Download now

Paste an address into the address bar and press **Download**. YouTube videos, Shorts, live streams and playlists, and Chzzk replays and live streams all work.

- The **resolution** box next to it changes the resolution for this download only (otherwise the default from Settings is used).
- If YouTube is blocking and ChiTube is resting, it asks once more before downloading.

### Subscriptions

Paste a channel (or playlist) address and press **Subscribe**, then choose in the window:

| Option | Meaning |
|---|---|
| What to download | YouTube: videos · Shorts · live / Chzzk: replays · live |
| Resolution · Save folder | Empty = default from Settings |
| Check every | 30 min – 1 day (default 6 h). Chzzk live is checked every 10 s regardless |
| Title words · minimum length | Only when the title contains / skip when it contains (comma-separated), skip if shorter than N minutes |
| Also download everything already uploaded | Oldest first. YouTube downloads are spread over days by the daily limit |

Afterwards use **Edit** on the Subscribe page to change options, turn a subscription off/on, download all existing videos, or unsubscribe. Unsubscribing keeps downloaded files and removes only videos still waiting.

### Video window

Click a video to open it.

- Play in the browser, **Save to my computer** (the file exactly as stored on the server), open the original page
- **Retry**: the existing file is replaced only after the new download succeeds. (A finished live recording cannot be downloaded again.)
- **Remove from list** keeps the file. **Delete files too** removes the video, thumbnail, subtitles and .nfo (cannot be undone). Either way, subscriptions won't download a removed video again (pasting its address does; to forget, use Settings → Maintenance → Removed-video memory → Clear).
- The **Waiting** row shows why it is waiting (pause between videos, daily limit, free space) and how long it will take; **Pause downloads** stops new videos from starting (running downloads and live recordings continue) and **Resume** picks up again
- While downloading or recording: **Preview** (last 10 s) and **Cancel / Stop**
- If saved, unfold **Chat** (scrolls with the video; click a time to jump), **Comments** and **Change history** (titles and thumbnails the uploader changed) below
- Settings → Maintenance → **Find duplicates** groups videos with almost the same length and title, and the recording and replay of the same broadcast. Ones that only differ by number ("Ep 1 / Ep 2") are left out; you choose what to delete
- To keep YouTube **top comments** too: Settings → Download → Also save → Save YouTube comments (Top 20 / 100 / 500, off by default)

Unfold **Waiting** to see the order and use **Move to front**. **Problems** lists failed or cancelled videos (Retry all · Remove all).

## 4. Live recording

- Paste a live address to record from now on, or subscribe to a channel with **Live** checked to record automatically when it goes live (Chzzk within 10 s, YouTube at each subscription check).
- **Stop** saves what was recorded so far.
- Streams are saved **in the quality received**. When recording ends the file is only moved into an mp4 container (no re-encoding, so it finishes quickly).
- If a recording breaks it **continues in a new file within seconds**, and when the stream ends the parts are **joined into one file automatically**. If not, use **Join parts into one file** in the video window. Parts with different formats (resolution, codec) are left as they are.
- For Chzzk, a stream whose recording was cut also gets its **replay downloaded** to fill the gap. Replays of fully recorded streams are not downloaded again.
- Restarting the server keeps what was recorded and continues in a new part if the stream is still live.
- The **chat is saved** while recording (Settings → Download → Also save → Save chat: When recording live (default) · Also for past broadcasts (replays) · Off). Joined parts get their chat joined too. YouTube replay chat takes many requests, so it is fetched only with "Also for past broadcasts".
- Chat, comments and old thumbnails live in the config folder `config/extra`, not next to the video, so Plex/Jellyfin folders stay clean. They are removed with the video.

### Copying or moving a file while recording

**Do not copy or move a file that is still downloading or recording — on any OS.** The recording can stall, or ChiTube may not find the file to save it as mp4. Use **Preview** in the video window to check a recording, and copy files after they appear under **Downloaded**. (If a recording stalls, ChiTube saves it after 45 s and continues in a new file, but the stalled time is missing.)

## 5. Login (members-only · age-restricted videos)

Only needed for members-only and age-restricted videos. **Settings → Login**.

1. **Log in with browser** → a browser running on the server opens inside the window. Log in as usual (2-step verification works)
2. When finished, press **Done · save login** below the window (closing the window without it saves nothing)
3. **Test login** checks that it really works

- If the browser window doesn't work in your environment, use **Paste cookies** with the contents of a `cookies.txt` exported from your own browser.
- Login data is stored only in `config/`. When it gets old (default 14 days) the notice strip reminds you to log in again.
- You can only download videos your account is allowed to watch.

## 6. Resolution · Subtitles · Chapters

ChiTube 2.0 **saves videos as downloaded**. It does not re-encode to save space.

### Resolution

Settings → Download, separately for YouTube and Chzzk (default 1080p). **Best available** is the highest resolution offered. If a video doesn't have the chosen resolution, the highest one below it is used.

Order of precedence: Settings default → per subscription → the value chosen in the address bar.

### Subtitles

Settings → Download → Also save → Subtitles: all (manual subtitles, or auto-generated in the original language if none) / manual only / none. Saved next to the video as e.g. `.ko.srt`.

### Chapters · Sponsor segments

- YouTube chapters (timestamps like `00:00 Intro` in the description) are embedded into the file.
- Settings → More settings → Other → **Sponsor segments as chapters** looks segments up on [SponsorBlock](https://sponsor.ajay.app) and only **marks** them as chapters; nothing is cut. When on, part of the video ID (a hash) is sent to the SponsorBlock server.

## 7. Save location · Plex · Jellyfin

### Save location

- Starting with `/` means that path on the server as-is (e.g. `/volume1/video/YouTube`) — thanks to `- /:/host` in the compose file.
- Anything else (e.g. `YouTube`) is inside the download folder (`DOWNLOAD_DIR`).
- If Synology refuses the `/:/host` mount, change that line to just the volume you use, like `- /volume1:/host/volume1`.
- When free space drops below the setting (default 20 GB), new downloads/recordings to that disk pause and resume automatically once space is available.

### Folder structure

```
YouTube/Channel/poster.jpg, tvshow.nfo
YouTube/Channel/Season 2026/Channel - s2026e101801 - 2026-10-18 - Title [videoID]/
    Channel - s2026e101801 - 2026-10-18 - Title [videoID].mp4   (+ .jpg .nfo .ko.srt)

Chzzk/Streamer/2026-10-20 - Title/2026-10-20 - Title [ID].mp4   (+ .jpg)
```

Season = upload year, episode = month+day + index within the day. Turn off Settings → Download → Also save → **A folder per video** to save directly into the season folder (applies to videos downloaded afterwards).

### Plex · Jellyfin (tested with Plex 1.43 · Jellyfin 12.2)

Add the **save folder** (default `YouTube`) as the library folder. If you add the top of the download folder, a folder like `YouTube` gets picked up as a show.

- **Plex**: Add library → **TV Shows** → Advanced → scanner **Plex TV Series**, agent **Personal Media**
- **Jellyfin**: Add library → content type **Shows** → turn **off** all metadata downloaders (TheMovieDb etc.; the .nfo files are enough)

| File | Contents | Plex | Jellyfin |
|---|---|---|---|
| `….mp4` | Video + title · description · air date · channel tags | ✅ | ✅ |
| `….nfo` | Title · description · air date · season/episode · length · video ID | — | ✅ |
| `….jpg` | Episode thumbnail | ✅ | ✅ |
| `….ko.srt` | Subtitles (per language) | ✅ | ✅ |
| `Channel/poster.jpg` | Show poster (channel avatar) | ✅ | ✅ |
| `Channel/tvshow.nfo` | Show info | — | ✅ |

## 8. Notices · Automatic audit

### Notice strip

| Notice | Meaning · what to do |
|---|---|
| YouTube blocked for a while | Resting automatically (default 1 hour). **Resume now** lifts it, at the risk of a longer block |
| New errors | Failed videos. **Mark as seen** hides the notice; the videos stay under **Problems** |
| Free space · risky settings | The disk is running low, or a risky setting such as 2+ concurrent YouTube downloads |
| Old login · update | Log in again / update in Settings |

Settings → Overview → **Status** shows free space, YouTube downloads in the last 24 h and software versions. Unfold **Recent activity** for the latest log lines.

### Download audit (default: twice a day, 4 AM · 4 PM)

ChiTube checks and repairs by itself. See the result under Settings → Overview → Download audit, or run it with **Audit now**. Change the hours in Settings → More settings → Subscription checks · Audit → Audit hours (empty = off).

| Item | What it is |
|---|---|
| Missed | Compares the latest 30 videos of each subscription and queues the ones missing (videos from before you subscribed and removed videos are excluded) |
| File problems | Files that disappeared, changed size, or can't be read |
| Retried · Gave up | Failed videos are retried; after several attempts (3 immediately + 3 at audits) they are marked as given up |
| Source removed | Videos that disappeared from the channel (deleted, private) are marked **Source gone**. The downloaded file is kept |
| Quality upgrade | YouTube videos downloaded in the last 7 days below the chosen quality are re-downloaded once a higher quality exists (once a day per video, up to 3 times, 10 per audit; turn off in More settings) |
| Thumbnail changed | If the thumbnail of a YouTube video downloaded in the last 30 days changes, it is replaced and the old one is kept under "Change history" in the video window |

## 9. Avoiding YouTube blocks

ChiTube keeps the request rate low. The defaults are safe. (Chzzk doesn't block, so it downloads faster.)

| Setting | YouTube default | Chzzk default |
|---|---|---|
| Concurrent downloads | 1 (2+ risks blocks) | 2 (each replay split into 8 connections) |
| Concurrent live recordings | 2 | 5 |
| Max per 24 h | 100 | Unlimited |
| Wait between videos | 15–45 s (random) | None |

- On a block signal ("not a bot", 429…), **YouTube downloads and checks pause for 1 hour** (configurable). A banner explains it, and you can resume at your own risk.
- Logging in to YouTube in Settings or lowering concurrency reduces blocks.

## 10. Backup · Updates

### Backup · Restore

Settings → Maintenance → Backup → **Download backup** / **Restore**. Use it when moving servers or reinstalling. Logins and the list of downloaded videos are not included (existing subscriptions are skipped on restore).

### Updates

ChiTube checks for new versions every 12 hours and tells you in the notice strip.

| What | How |
|---|---|
| yt-dlp · deno (when YouTube changes and downloads fail) | Settings → Overview → Status → **Restart to update**. If live recordings are running you can have it update automatically when they finish |
| ChiTube itself | Settings → Overview → Status → **Get the new version** → download the file for your platform from the release page, overwrite, then `docker compose up -d --build` (Synology: stop project → build → start · Portainer: Re-pull & redeploy). Settings and the DB stay in `config/` |

## 11. Troubleshooting

| Symptom | Fix |
|---|---|
| A problem you can't explain | Settings → Maintenance → **Diagnostic file** (logs, status, settings and running jobs in one file; cookies, logins and URL tokens are masked) — send just this file when asking for help. Logs only: **Log file** (also in `config/logs/`) |
| Network/server errors (timeouts, 503…) | Retried automatically after 1 → 5 → 15 minutes, then again at audits |
| Synology: `Bind mount failed: ... does not exist` | Create empty `config/` and `downloads/` folders in the project folder |
| `unable to open database file`, container keeps restarting | Set PUID/PGID in `.env` back to 0, or fix the folder owner (the log shows `[Permission error]`) |
| YouTube "confirm you're not a bot" · repeated failures | ChiTube is resting automatically. Wait, or log in to YouTube and keep concurrent downloads at 1 |
| "Members only" · "Age verification required" | [Log in](#5-login-members-only--age-restricted-videos) with that account |
| Chzzk "adult verification required" | Log in with an age-verified Naver account and retry |
| Won't play in the browser | Videos are saved as downloaded, so depending on the format (AV1, VP9, H.265…) your browser may not play it. Use **Save to my computer**, or watch with Plex, Jellyfin or VLC |
| New downloads stopped | Check for a free-space notice → free up space or lower the minimum free space in Settings → More settings |

View logs (server terminal):

```sh
docker compose logs -f
```

## 12. Upgrading from 1.x to 2.0

Overwrite with the new files and rebuild. Downloaded videos, subscriptions and logins carry over.

- **Compression and encoding are gone.** Quality presets (H.265 · H.264 · AV1), compress-while-downloading, compress-while-recording, Encode (re-compress) and graphics card settings were all removed; videos are saved as downloaded. Videos you already compressed stay as they are.
- If you used the **Original** quality, the resolution becomes **Best available**. With any other preset, your maximum resolution is kept and only the compression stops (files are larger than before → check your free space).
- The graphics card lines (`device_cgroup_rules`) were removed from `docker-compose.yml`. Leaving them in your own compose file does no harm.
- Removed from the UI: CPU/GPU display and per-channel usage on the status tab, stream-time heatmap, recording quality check (frozen video, silence), multi-select bulk actions, and the "organize into per-video folders" button.
