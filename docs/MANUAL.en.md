# ChiTube User Manual

> For version 2.6.1. What changed in each version is in the [changelog](../CHANGELOG.en.md). All pictures use made-up data.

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

Stacks → Add stack → paste the contents of [portainer-stack.yml](install/portainer-stack.yml) into the **Web editor**, and change the left side of each `volumes` path to a real path on your server.

---

## 2. Tour of the UI

<p align="center"><img src="images/english.png" alt="Home page" width="90%"></p>

There are six menus. The **address bar** at the top stays on every page; type words instead of an address to search your videos.

| Menu | What it does |
|---|---|
| **Home** | Recording now (real time or not, how much is captured), next broadcast, new posts (last 7 days), continue watching, new videos (last 7 days), on this day, playlists · collections, bookmarks |
| **Videos** | In progress → Waiting → Problems → Downloaded, all on one page. Downloaded videos can be filtered by YouTube / Chzzk, **Unwatched only**, **Hide Shorts** or year, searched and sorted. Click **Select** and then several cards to add them to a list or mark them as watched at once. On a computer, rest the mouse on a card for a preview |
| **Songs** | Only your downloaded songs (ChiTube Music): your playlists, artists, new songs, search ([Listening to songs](#listening-to-songs)) |
| **Subscribe** | Your subscribed channels and groups. Click a row for that channel's videos (→ streamer page); the buttons are check now and edit |
| **Calendar** | Recordings and past live streams on the day they aired, plus "Videos N" for the videos, Shorts and songs and "Posts N" for the posts of that day (only posts whose exact day is known); click a day for its list (streams first, then videos). Scheduled YouTube streams are dashed. Days follow the server time zone (`TZ` in `.env`) |
| **Settings** | Three tabs: **Settings** (display brightness, download, login, more settings in five groups) / **Overview** (summary, status, statistics, audit, recent activity) / **Maintenance** (backup, clean up, files for problem reports). When you change a value, a **Save · Undo** bar appears at the bottom |

- The **notice strip** under the address bar shows only what needs attention: YouTube block pause, new errors, free space, updates.
- Red dot = YouTube, green dot = Chzzk. The left edge of the address bar takes the same colour when you paste an address.
- **Streamer page**: **Show videos** on a subscription, or the streamer's name on the watch page, opens that person's videos, Shorts, live streams, songs, posts, calendar and "source gone" as tabs. Chzzk and YouTube subscriptions with the same name share one page. At the top are the channel's banner, description and links (YouTube's moving banners too); click the description for the full text, all links, the join date and **earlier banners and descriptions**. It is checked every three days, so it appears a little while after updating or subscribing. Chzzk has descriptions only.
- **Next broadcast** shows YouTube scheduled streams and premieres only (Chzzk does not publish schedules). Storage and login are checked 30 minutes before the start, and you are told only if something is wrong.
- Every page has its own address, so the browser's Back button works.
- **English / 한국어** at the top right switches the UI language (remembered in the browser). Log and error messages written by the server stay in Korean.
- The UI follows your device's light / dark setting. **Brightness** at the top of Settings keeps it always light or always dark, per device.
- On a phone, use the browser's **Add to Home Screen** to open it like an app. Outside Home the address box is one line and expands when you paste an address; **Check now** and **Edit** of a subscription are inside **⋯**.

<details><summary>Select, calendar, settings and phone screens (Korean UI)</summary><img src="images/select.png" alt="Select"><img src="images/calendar.png" alt="Calendar"><img src="images/settings.png" alt="Settings"><img src="images/phone.png" alt="Phone"></details>

## 3. Downloading · Subscriptions

### Download now

Paste an address into the address bar and press **Download**. YouTube videos, Shorts, live streams and playlists, and Chzzk replays and live streams all work.

- The **resolution** box next to it changes the resolution for this download only (otherwise the default from Settings is used).
- If YouTube is blocking and ChiTube is resting, it asks once more before downloading.

### Subscriptions

Paste a channel (or playlist) address and press **Subscribe**, then choose in the window:

| Option | Meaning |
|---|---|
| What to download | YouTube: videos · Shorts · live · songs (releases) · posts / Chzzk: replays · live · backup recording |
| Artist name to find songs by | Used when Songs is on (comma-separated; empty = channel name) |
| Resolution · Save folder | Empty = default from Settings |
| Check every | 30 min – 1 day (default 6 h). Chzzk live is checked every 10 s regardless |
| Title words · minimum length | Only when the title contains / skip when it contains (comma-separated), skip if shorter than N minutes |
| What to download | **Only videos uploaded after subscribing** (default): videos already there are not downloaded / **Everything already uploaded too**: newest first, with gaps filled by the daily audit (YouTube spread over days by the daily limit). Live streams are recorded either way |

<p align="center"><img src="images/streamer.png" alt="Streamer page" width="90%"></p>

With **Posts** on, the channel's posts (text, photos, polls, attached videos) are saved, including old ones, and checked twice a day. Read them in the **Posts** tab of the streamer page, ten per page (click a photo to see it large with the text beside it and a link to the original, **Show more** for long posts, **Photos only** for a grid of posts with photos). Progress is shown at the top of that tab and under **Settings → Overview → Status**. Photos are in the `게시글` folder inside the channel folder. YouTube does not give exact dates, so old posts show e.g. "around 2025". Once a month everything is read again from start to end, so edited and deleted posts are marked. Comments and Chzzk posts are not saved.

Posts from the last seven days also show under **New posts** on Home, and the search box finds posts too.

<p align="center"><img src="images/posts.png" alt="A post photo with its text" width="90%"></p>

**Groups**: choose **New group** at the top of the Subscribe page, give it a name and pick channels to see their videos, live streams, songs, posts and calendar in one place. A channel can be in several groups, and deleting a group keeps the subscriptions and videos.

With **Songs** on, all of that artist's songs are downloaded and kept **in both the channel folder and the songs folder (default `Music/<artist>/`)**. They are found in three places:

1. the channel's "Releases" tab — officially released singles and albums
2. song videos on the channel — title contains a word such as cover / MV and the length is 1–15 minutes; the first time across the whole channel, whatever **What to download** says.
3. songs the artist took part in on other channels — searched by name, and kept only when the title contains both the name and a song word **and the uploader is a verified channel or one you subscribe to**. Just before downloading, ChiTube also checks that YouTube's category is Music

This adds requests to YouTube, so it runs once a day per subscription (**Check now** on the Subscribe page runs it at once). Change the folder under Settings → Download → **Folder for songs**.

- Each song is downloaded once. On the same disk the two files share their space (hard link); on different disks the file is copied.
- Only in the songs folder: collaborations (3), songs of subscriptions without **Videos**, and songs caught by a title or length filter.

Afterwards use **Edit** on the Subscribe page to change options, turn a subscription off/on, download all existing videos, or unsubscribe. Unsubscribing keeps downloaded files and removes only videos still waiting.

### Watch page

Click a downloaded video to open the watch page. (Videos that are downloading, waiting or failed still open in a window.)

- The **stream map** under the player shows the whole stream as one strip: the wave is how busy chat was, red hatching marks gaps in the recording, and the boxes below are title/category changes (chapters). Click to jump, hover to preview the scene. **Speed** and **Mini player** are on the right.
- **Playback shortcuts**: Space or K play / pause, ← → 5 s, J L 10 s, M mute, F full screen, < > speed, 0–9 jump to 0–90 %. ↑ ↓ change the volume after you click the video. Press **?**, or the **?** button under the video, for the list.
- **Mini player**: leave the page while the video is playing and it keeps playing in a corner. **Back** returns to the watch page, ✕ closes it. A paused video simply closes.
- **Chat** (follows the video) and **Up next** are on the right; date, quality, size, recording report, description and comments are below.
- Retry, remove, join parts and the details are in the window opened by **Manage**, described next.

**Finding and collecting** — the three buttons next to the title (Bookmark · Save a clip · Add to list) and the lists under the video.

| What you want | How |
| --- | --- |
| Mark this moment | **Bookmark** → a note (optional). Shown under the video and on the stream map; the latest ones gather on Home. Remove with ✕ |
| Download only this part | **Save a clip** → **From here** at the start, **To here** at the end → **Save**. Up to one hour; it is not re-encoded, so the start may move a few seconds earlier. Nothing is kept on the server |
| Find a song in a singing stream | When a saved comment holds a timeline (time + song name, three lines or more) a **Songs** list appears. Click a time to jump there. Only for videos saved with **Save YouTube comments** on (Settings → Download → Also save) |
| Collect favourites and play them in order | **Add to list** → pick a list, or type a new name and **Create and add**. **Add to list** next to a song adds only that song (start to end). Open a list under **Playlists · Collections** on Home and press **Play all** |
| Keep the parts of a concert together | In **Add to list**, create the list as a **Collection**. Other videos of the same collection appear at the top of Up next |
| Watch a collab from several views | When other streams were recorded at the same time, **Watch together** appears above Up next (and in the calendar's day list). Play or seek the first video and the others follow by recording time. Use **−1s · +1s** if they drift and **Sound** to unmute one |
| Search what was said · subtitles | Set Settings → Download → Also save → **Transcribe speech** to **Fast** or **Accurate**. Videos are transcribed one at a time, newest first (progress: **Transcript** under Settings → Overview → Status). Finished videos show **Speech** hits in search, and the watch page offers a **Transcript** subtitle track. The first time, it downloads 400–750 MB and uses the CPU for a long time (it pauses while a recording falls behind). Turn it off to stop; delete the `config/speech` folder to remove the download |
| Find a scene by a word | Type in the address bar or the search box: besides titles and channels it searches chapters, bookmark notes, saved chat and comments, and lists them as **Scenes found** (two characters or more) |

Deleting a list, a collection or a bookmark never deletes a video file. Deleting a video also removes its bookmarks and its places in lists.

### Listening to songs

The **Songs** menu holds only your downloaded songs. Tap one and a **player bar** appears at the bottom and keeps playing on every page.

<p align="center"><img src="images/songs.png" alt="Songs page" width="90%"></p>

| To do this | Do this |
| --- | --- |
| Start right away | **Play** on the large song at the top, or **Shuffle all songs** |
| Collect only the songs you want | **New playlist** → type a name, tick songs → **Create**. The **+** next to a song works too |
| Change a playlist | Open it → **Edit** → drag the handle to reorder, **×** to remove, change the name → **Done**. Song files are never deleted |
| Watch while listening | Tap the player bar to open it, and choose **video / audio only** at the top right (remembered). Use audio only to listen with the phone screen off |
| Choose what comes next | **···** next to a song → **Play next** |
| Songs you play most | They gather in the **Most played** and **Recently played** playlists (one play = 30 seconds or half the song) |
| Hear one artist | Pick them in the **Artists** row. **Add to playlist** adds all their songs, and the list on the right sets the order (recently added, upload date, title) |
| Change repeat | The repeat button in the player bar: all, one, off (on phones, in the opened player) |
| Songs sung on stream | The **Sung on stream** playlist lists each song on its own line: only videos whose title looks like a singing stream and whose saved comments hold a song timeline. Add missing ones from the song list on the watch page with **Add to list** |
| Something here is not a song | **⋯ → Not a song**. Only the file in the songs folder is removed; the video in the channel folder stays. For songs sung on stream, just that line goes |
| A song is missing | **Manage → Mark as a song** on the watch page (**Mark as a singing stream** for streams with a song timeline in the comments). Automatic checks never undo your choice |

- **Lyrics**: in the opened player, choose **Lyrics** (on a phone, the lines button at the top). Only songs with saved subtitles have them; click a line to jump there. Auto-generated subtitles can contain mistakes.
- **Sleep timer**: the moon button in the opened player stops the music in 15 min, 30 min or 1 hour, or when this song ends.

<p align="center"><img src="images/lyrics.png" alt="Lyrics" width="90%"></p>

<p align="center"><img src="images/playlist.png" alt="Playlist" width="90%"></p>

Keyboard: Space = play / pause, ← → = 5 seconds in the opened player, Esc = collapse.

### Video window (Manage)

<p align="center"><img src="images/detail.png" alt="Video window" width="90%"></p>

- Play in the browser, **Save** (the file exactly as stored on the server), open the original page
- It remembers where you stopped and **continues from there** next time (a video watched to the end starts over). The card shows how far you watched as a bar
- You can also fix the watch history by hand: in the info box on the watch page, **Mark as watched** (leaves Continue watching, starts over next time, and the card gets a **Watched** tag) and **Clear watch history** (removes the saved position and the watched mark). On the home page, the × on a **Continue watching** card clears it right there. Video files stay as they are
- **Retry**: the existing file is replaced only after the new download succeeds. If it fails, or the new file is shorter than the old one (trimmed by the uploader in the meantime, or incomplete), or the new file could not be checked, the old file is kept. (A finished live recording cannot be downloaded again.)
- **Remove from list** keeps the file. **Delete files too** removes the video, thumbnail, subtitles and .nfo (cannot be undone). Either way, subscriptions won't download a removed video again (pasting its address does; to forget, use Settings → Maintenance → Removed-video memory → Clear).
- The **Waiting** row shows why it is waiting (pause between videos, daily limit, free space) and how long it will take; **Pause downloads** stops new videos from starting (running downloads and live recordings continue) and **Resume** picks up again
- While downloading or recording: **Preview** (last 10 s) and **Cancel / Stop**
- If saved, unfold **Chat** (scrolls with the video; click a time to jump), **Comments** and **Change history** (titles and thumbnails the uploader changed) below
- Settings → Maintenance → **Find duplicates** groups videos with almost the same length and title, and the recording and replay of the same broadcast. Ones that only differ by number ("Ep 1 / Ep 2") and other versions of a song (instrumental, remix) are left out; you choose what to delete
- To keep YouTube **top comments** too: Settings → Download → Also save → Save YouTube comments (Top 20 / 100 / 500, off by default)

Unfold **Waiting** to see the order and use **Move to front**. **Problems** lists failed or cancelled videos (Retry all · Remove all).

## 4. Live recording

- Paste a live address to record from now on, or subscribe to a channel with **Live** checked to record automatically when it goes live (Chzzk within 10 s, YouTube at each subscription check).
- **Stop** saves what was recorded so far.
- Streams are saved **in the quality received**. When recording ends the file is only moved into an mp4 container (no re-encoding, so it finishes quickly).
- If a recording breaks it **continues in a new file within seconds**, and when the stream ends the parts are **joined into one file automatically**. If not, use **Join parts into one file** in the video window. Parts with different formats (resolution, codec) are left as they are.
- Continuing does not wait for the previous part to be converted to mp4: even after hours of recording the next part starts right away, and the previous part is converted in the background.
- For Chzzk, a continuation starts **about 30 seconds back** (the oldest point the stream still offers). If it overlaps the end of the previous part, the overlap is trimmed from the previous part when the parts are joined, so there is no gap. The log says "이어 녹화를 N초 앞에서부터 받음". If you keep the parts unjoined, the first seconds of the later part repeat the end of the earlier one.
- **Backup recording** (Chzzk): for a channel you must not lose, tick **Backup recording** when editing the subscription. Each live stream is then recorded a second time, separately: a second video whose title ends with **(예비)** appears (its file ID ends with `-b`), and it continues and joins on its own. It is not counted against the recording limit, so it never pushes another stream out. It uses twice the storage and bandwidth and is never deleted automatically — delete it yourself when you don't need it. It protects against one connection stalling or one recorder dying; a power cut or an internet outage hits both recordings.
- When a recording ends because of a **short internet outage**, ChiTube keeps checking whether the stream is still live (up to three hours) and continues recording once the connection is back (also if ChiTube itself restarts while waiting). The log notes that the stream state could not be checked and that it keeps trying. The same applies when the server boots before the router after a power cut.
- For Chzzk, a stream whose recording was cut also gets its **replay downloaded** to fill the gap. A recording that was not split but has more than ten seconds missing inside also counts as cut when the replay is longer than the recording. Replays of fully recorded streams are not downloaded again.
- Restarting the server keeps what was recorded and continues in a new part if the stream is still live.
- The **chat is saved** while recording (Settings → Download → Also save → Save chat: When recording live (default) · Also for past broadcasts (replays) · Off). Joined parts get their chat joined too. YouTube replay chat takes many requests, so it is fetched only with "Also for past broadcasts".
- Chat, comments and old thumbnails live in the config folder `config/extra`, not next to the video, so Plex/Jellyfin folders stay clean. A copy is kept in `.chitube-backup/extra` in the download folder. Both are removed with the video.
- While recording, the row shows **how much has been recorded and whether it is in real time**. ChiTube reads the video timestamps inside the recording file and compares what was actually captured with the time that has passed; if they drift apart by more than 30 s it shows "N min missing". The **Recording report** in the video window shows recorded / elapsed / gaps, and after the recording a bar marks where and how long each gap was (click a time to jump there).
- After copying the recording into an mp4, the original is deleted **only once the copy is verified** (the recording was read to the end, the new file opens, and it is as long as what was recorded). If that fails, or there is not enough space, the recording file is kept as it is, the video window says so, and ChiTube tries again every hour. That file plays in most players even though it is named `.mp4`.
- When the **title or category changes during a stream, that point becomes a chapter** (Chzzk). Click a chapter in the video window to jump there; Plex and VLC show them too.
- If a recording cannot keep up with real time (more than 20 s behind, or a gap just appeared), **regular downloads give way**: no new download starts and running ones slow down, until the recording has caught up. If ten minutes of giving way changes nothing (the stream itself is stuttering), ChiTube stops giving way for 30 minutes.
- Settings → Maintenance → Checks → **Test recording** records a live channel for one minute, saves it and verifies it — use it before an important stream to see that the server records properly (the test file is deleted afterwards).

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

ChiTube **saves videos as downloaded**. It does not re-encode to save space.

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

### Videos you put in the folders

Videos downloaded by another ChiTube and copied into the download folders are added to the list within an hour (a large library is read through to the end — about 20 minutes for 5,000 videos) — or at once with Settings → Maintenance → Clean up → **Re-read folders**.

- Videos saved by another person or program (mp4, mkv, webm, mov, m4v, ts) are recognised too. The nfo, thumbnail, subtitles and `.info.json` next to the file are used.
  - With `[videoID]` in the file name, it can be anywhere in the save folders.
  - Without it, the file must be **inside a channel folder** (`YouTube/<channel>/`, or a folder named like a subscription), so unrelated videos do not get mixed in.
  - A file whose video ID stays unknown is listed under its own name. When a subscription check finds a video with the same title and length, the two are linked and the video is **not downloaded again**. Until then there is no **Retry**, because the original address is unknown.
- If the file belongs to a video that is in the list but not downloaded yet (waiting or failed), that entry becomes done with this file. A moved file only gets its path corrected.
- **Recording files that were cut off from the list** (ended with an error but still in the folder) are added and converted to mp4.
- If a subscription has the same channel name, the videos are linked to it and show up under that subscription's **Videos**. Portrait YouTube videos of three minutes or less come in as Shorts.
- Only files unchanged for two minutes are read, so a file still being copied is left alone. Nothing is moved or deleted.
- A video you removed from the list while keeping its file is not added again on its own (**Re-read folders** does add it).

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

The **Summary** at the top of Settings → Overview shows yesterday's and today's recordings (length, cuts, ones that need a look), downloads and problems, and what ChiTube **fixed by itself** in the last 7 days (restart, yt-dlp rollback, list restore).

Settings → Overview → **Status** shows free space, YouTube downloads in the last 24 h and software versions. Unfold **Recent activity** for the latest log lines.

### Download audit (default: twice a day, 4 AM · 4 PM)

ChiTube checks and repairs by itself. See the result under Settings → Overview → Download audit, or run it with **Audit now**. Change the hours in Settings → More settings → Subscription checks · Audit → Audit hours (empty = off).

| Item | What it is |
|---|---|
| Missed | Once a day (the first audit of the day) and on **Audit now**, compares every video of each channel **set to download everything** and queues what your server does not have — videos deleted by mistake come back. Subscriptions set to **Only videos uploaded after subscribing** get only what is missing since then. This backlog is downloaded after newly uploaded videos. The other audits of the day look at the latest 30 only. Videos you removed in the UI and videos caught by the subscription's title filters are excluded |
| Lost files | The folder is read first, so files you only moved just get their path fixed; then videos and songs that are in the list but whose file is gone are downloaded again (finished live recordings can't be recorded again and are only reported). If more than half are missing, ChiTube assumes the disk is not mounted, downloads nothing and tells you. To delete on purpose, delete in ChiTube |
| File problems | Files that disappeared, changed size, or can't be read (only files from the last 30 days are opened one by one) |
| Program file check | At start-up the program files are compared with the release fingerprints (`app/manifest.json`). A missing or different file is named in the notice line and under Settings → Overview → Status → **Program files** → copy the release files over again and rebuild |
| Shorter than the original | The lengths in the channel listing read by the audit are compared with your downloads (no extra requests). More than 10 seconds and 3% shorter is listed under **File problems** — play it and use **Retry** if it is wrong. Live recordings are skipped; the file is left alone |
| File fingerprints | ChiTube fingerprints the content of downloaded files (10 minutes per hour, slowly). If a later pass finds different content while size and date are unchanged, the file is listed under File problems as **content changed** — a file the disk damaged silently. The file is kept as it is; play it, and use **Retry** if it is broken. Files that cannot be read to the end are listed too. Re-downloading or replacing the file clears the mark. Progress: **File fingerprints** under Settings → Overview → Status |
| Retried · Gave up | Failed videos are retried; after several attempts (3 immediately + 3 at audits) they are marked as given up |
| Source removed | Videos that disappeared from the channel (deleted, private) are marked **Source gone**. The downloaded file is kept. The kind (video · Short · live) is first matched to the YouTube tab — past streams imported from a folder start out as videos |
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

**The list of downloaded videos is backed up automatically.** Once a day, and every time ChiTube shuts down, the database (list, subscriptions, settings — no logins) is compressed into `config/backup/` and `.chitube-backup/` in the download folder; the last 7 files are kept, and the newest can be downloaded under Settings → Maintenance → Backup.

- If the database is damaged when ChiTube starts, it **restores the newest backup by itself** (the damaged file is kept as `config/app.db.broken-<date>`). Videos downloaded after that backup are read back from the download folders.
- **If the `config/` folder is gone** (deleted for a fresh install, or the whole folder was replaced while updating), ChiTube also starts from a backup in `.chitube-backup/` in the download folder when there is one. The list, subscriptions, settings, watch history, bookmarks and saved chat, comments and transcripts carry over (chat and the like are copied to `.chitube-backup/extra` every hour and at shutdown). **Logins live only in `config/` and do not carry over**, so keep `config/` when you update. To really start from nothing, delete `.chitube-backup/` too.
- To restore by hand: stop the container → unzip the backup (`chitube-<date>.db.gz`) to `config/app.db` → start again.

### Updates

ChiTube checks for new versions every 12 hours and tells you in the notice strip.

| What | How |
|---|---|
| yt-dlp · deno (when YouTube changes and downloads fail) | Settings → Overview → Status → **Restart to update**. If live recordings are running you can have it update automatically when they finish |
| ChiTube itself | **Linux · macOS**: run `sh update.sh` in the ChiTube folder — it downloads the new version, replaces the program files only and rebuilds (`config/`, `downloads/` and `.env` stay as they are; it asks first while recording, and puts the previous files back if the build fails — see the [Linux install guide](install/linux.en.md#update)). **Otherwise**: Settings → Overview → Status → **Get the new version** → download the file for your platform from the release page, **overwrite** (deleting the folder would delete your settings and videos too), then `docker compose up -d --build` (Synology: stop project → build → start · Portainer: Re-pull & redeploy). Settings and the DB stay in `config/` |

- **Automatic yt-dlp rollback**: if ChiTube cannot start with a new yt-dlp, it goes back to the last version that worked while starting, and notes it in the summary (that version is skipped; the next fixed release is used). If ChiTube starts but downloads fail, use Settings → Overview → Status → **Go back to the previous yt-dlp** (pins that version), then **Unpin** once it is fixed.
- **Freeze guard**: if ChiTube does not answer for five minutes (30 while recording) it restarts itself. Downloads resume and recordings continue in a new part. This needs `restart: unless-stopped` in the compose file.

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
| Won't play in the browser | Videos are saved as downloaded, so depending on the format (AV1, VP9, H.265…) your browser may not play it — the watch page then says so. Most YouTube videos are AV1, and Safari (iPhone, iPad, Mac) plays AV1 only on recent devices that can decode it. Open it in Chrome or Edge on a computer, or use **Save** and watch with VLC, Plex or Jellyfin |
| New downloads stopped | Check for a free-space notice → free up space or lower the minimum free space in Settings → More settings |

View logs (server terminal):

```sh
docker compose logs -f                      # live
docker compose logs --since 2h              # last two hours
docker compose logs | grep -E "실패|오류"     # problems only (failed | error)
```

Each line is `time [task] message`, in Korean: versions, settings, logins and folders at start-up; quality, speed, time and path of each download; progress; subscription checks; what was done in the web UI; failed requests; yt-dlp warnings. Cookies and URL tokens are masked.
