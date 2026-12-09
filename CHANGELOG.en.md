# Changelog

[한국어](CHANGELOG.md) · **English**

Versioning: major = big changes, minor = new features, patch = bug fixes only. The current version is shown next to the title in the web UI. The pre-release 0.x development history is only in the [Korean changelog](CHANGELOG.md).

## v2.0.1 — 2026-12-08
Fixes the speed and thumbnail shown while downloading, plus the bugs and security holes found in a full review. Settings, videos and subscriptions carry over.
### Added
- **The Waiting row says why it is waiting and how long it will take**: "Next YouTube video in 20 s · at 100 a day, about 3 days"; also when the daily limit is reached or free space is low
- **Pause downloads / Resume** button on the Waiting row: no new video is started; running downloads and live recordings continue
- **Statistics** (Settings): number and size of downloaded videos — overall, last 7/30/90 days and per day on average — with daily bars (YouTube and Chzzk, by count or size) and the 10 channels using the most space. Hover or tap a bar for that day's numbers
- **Live chat is saved**: while a Chzzk or YouTube live stream is recorded, its chat is saved too (on by default). In the video window open "Chat" and it scrolls along with the video; click a time to jump there. When split recordings are joined, the chat is joined too. Settings → "Save chat" can also fetch the chat of past broadcasts (replays) or turn it off (YouTube replay chat takes many requests, so it is off by default)
- **Quality upgrade**: a freshly uploaded YouTube video sometimes only has low quality while HD is still processing → during the audit, videos downloaded in the last 7 days below the chosen quality are re-downloaded once a higher quality exists (once a day per video, up to 3 times, at most 10 per audit)
- **Title and thumbnail change history**: when the uploader changes a title (noticed at subscription checks) or a thumbnail (noticed at the audit), the old one is kept (the thumbnail is replaced and the old one is shown under "Change history" in the video window)
- **Save YouTube comments**: Settings → "Save YouTube comments" keeps the top 20 / 100 / 500 comments (off by default); see them under "Comments" in the video window
- **Find duplicates** (Settings → Maintenance): groups videos with almost the same length and title, and the recording and replay of the same broadcast. Series that only differ by number ("Ep 1 / Ep 2") are left out; you choose what to delete
- Chat, comments and old thumbnails are stored in the config folder (`config/extra`), not next to the video, so Plex/Jellyfin folders stay clean. They are removed when the video is removed from the list
- A **total speed** next to In progress when several videos download at once
- The "about N hours of recording" free-space notice only appears if you record live streams (it used to show all the time); "6 h 0 min" → "6 h"
### Fixed (in-progress display)
- **The numbers shown while downloading belonged to the subtitle file, not the video**: on a fast line you briefly saw something like "13 KB · 423 KB/s" and then it was done → while subtitles download it only says "Downloading subtitles"; the numbers are the video's
- **The speed was not live**: it was the average since the download started, so it barely moved when the line slowed down or sped up → the speed of **the last few seconds**, and the time left is computed from it
- **Progress dropped back to 0% when the audio started after the video** → one line for **video + audio together** (downloaded / total · speed · time left)
- **Videos added from a subscription, channel or playlist had no thumbnail while downloading** (the file was already saved, the page just did not show it) → shown while waiting and downloading; videos queued by an older version get it when they start
- The in-progress row was redrawn every 2 s, making the thumbnail flicker → only the changed text and bar are updated
- "Starting" stayed up for a long time → it now says what is happening (checking video info · downloading subtitles · starting download) and, after the download, the size and the step (joining video and audio …)
- The video dialog shows the thumbnail for waiting and downloading videos too
- **The download audit restores missing thumbnails of downloaded videos** (original URL → for YouTube the URL built from the video ID → otherwise a frame of the video); the audit result shows "thumbnails restored N"
- **Chzzk replays: if there is no quality near the chosen resolution, the next one up is used**: Chzzk replays often only have 1080 / 720 / 144p, so choosing 360p downloaded 144p (256×144) → now 720p
- Chzzk replay download speed only appeared after 6 s (never for short replays) → checked every second
- A non-existent Chzzk channel address created a "(unknown)" subscription → "Chzzk channel not found"
- The length of live recordings was not stored, so their cards showed no length
- "Cancel all / Remove all" took over 40 s for 10,000 waiting videos → about a second
- When the 2-second refresh was slow (very large libraries) the Problems and Waiting lists could stay empty
- With 2 or more YouTube downloads at once, several started at the same moment → they now start one by one, spaced by the pause
- Linking an existing video to a subscription was counted as a "new video / broadcast started"
- Nonsense requests (huge numbers, thousands of nested brackets, broken characters) get "bad request (400)" instead of "server error (500)"; lists or objects sent as settings were stored as text → rejected
- In Safari (iPhone, iPad, Mac) drop-downs were drawn 23 px tall and hard to tap; long error messages filled the notice strip and problem rows → two lines; Korean text broke in the middle of words
### Fixed (avoiding YouTube blocks)
- **"Pause between videos" (15–45 s by default) was not honoured**: only the worker that had just finished paused, another one picked up the next video within 5 s, so videos were downloaded back to back (risky when hundreds are queued) → the next YouTube video starts only when the pause is over. **Downloading a whole channel is now slower — that is intended**
- A Chzzk "too many requests (429)" made that video retry in a tight loop and paused unrelated YouTube downloads as "blocked" → the YouTube block signal only applies to YouTube
- **A download audit that failed midway restarted from scratch every 30 s** (asking YouTube about every subscription each time) → the audit is recorded even when it fails and runs again at the next hour; a file check that times out on a slow NAS only skips that file
- A second recording of the same YouTube live stream was created while the first one was resting because of a block
### Fixed (downloads and recordings)
- **After deleting a subscription and adding a new one, the deleted channel's videos were attached to the new channel** (subscription numbers are reused → mixed lists, the new channel's save folder, false "Source gone" marks)
- **Cancelling a video waiting for "Retry", or deleting its subscription, left the downloaded files renamed to `.keep`** (gone from Plex) → the files are restored and the video stays "done"
- **A cancel pressed before the recorder had started lingered, and a later "Stop" then deleted the recording**. A quick double press on "Stop" turned the second press into a forced kill
- **Downloaded videos with `.saving.` or `.merging.` in the title could be deleted at every start** (mistaken for temp files)
- An empty playlist or channel tab was queued as "one video" that then tried to download the whole list; a channel-tab address queued as a video now fails with a clear message instead
- Videos of a playlist subscription were falsely marked "Source gone" by the audit (it only looked at the first 30 entries)
- The same channel entered as `…/@name` and `…/@name/videos` created two subscriptions; subscribing again said "Subscribed" → "Already subscribed"
- A file check that failed for a moment counted as "damaged", deleting a good file and downloading it again → checked twice
- A failed retry that kept the old file counted towards the daily limit; a manual retry now also resets the automatic retry counter
- Chzzk: a second recording of the same broadcast after its broadcast number changed, the just-started retry overlapping with another recorder, 50 back-to-back attempts when a recording could not start (now backs off), auto-join skipped after a restart or after a manual stop, and joining twice at once on a double press
- On a slow NAS a timed-out length check turned hours of recording into an "error" detached from its file; a single file that could not be deleted (locked, permissions) no longer derails the job state
- Letters, or digit-like characters such as `²`, in resolution and number fields made that video or subscription fail forever
- Errors that only showed "500" now show the reason and are logged; a worker thread that dies is logged too (and lands in the diagnostics file)
### Security
- **Without a password ChiTube could be driven through "DNS rebinding"**: a malicious site that points its own domain at your server's home IP was treated as the same site → with no password ChiTube **only opens on home addresses** (an IP, `localhost`, a name without dots, `.local` …). To use a domain name set `CHITUBE_PASSWORD` (recommended) or list the address in `ALLOW_ORIGINS`
- Downloaded files opened in the browser cannot run scripts; anything that is not video or audio is download-only
- Logging out or resetting logins also deletes the workers' copies of the login cookies; tokens in URLs are masked in the diagnostics log; wrong passwords can no longer be tried in parallel; channel pictures are fetched over https only
- At most two previews are built at a time
### Fixed (UI)
- **Settings page tidied up**: the long single page is split into three tabs (**Settings · Overview · Maintenance**). Each row has the name on the left and the control on the right; more settings are grouped in five (parallel downloads · avoiding YouTube blocks · live recording · subscription checks and audit · other) with shorter labels. Changing a value shows a **Save · Undo** bar at the bottom, so you no longer scroll down to save. Each maintenance button has a one-line description. Tabs also move with the arrow keys
- "Show more" stopped at 300 downloaded videos; "Cancel all / Retry all / Remove all" only handled the first 300
- Selecting text inside a dialog and releasing the mouse outside closed it (losing pasted cookies)
- On phones, rows with several buttons (login, subscriptions) were cut off or hid the name → buttons wrap to the next line
- An older response briefly overwrote the list right after changing a filter; a closed dialog reopened when a late response arrived
- A stored resolution or check interval that is not in the list was silently replaced when you opened and saved the dialog
- An invalid value inside the folded "More settings" made Save do nothing → the section opens and shows it; pause and free-space fields accept decimals
- The filter of a deleted subscription stayed on, the page kept the old code after an update (it reloads itself now), failed rows kept a progress bar, and editing the address (`#/settings`) or going back did nothing
- Rows can be opened with the keyboard (Enter); the search box and sort have labels; muted text is a little darker in the light theme
### Verified
- With real YouTube videos: overall progress, live speed, time left and thumbnail while downloading; the 20 s pause between videos; resuming after a restart; preview; cancel, retry and remove
- With real Chzzk: a replay download and a cancelled one (parts cleaned up); a live recording, preview while recording, **a restart while recording → recording kept and continued in a new part**, stop → parts joined automatically; a subscribed channel that is live is recorded within 10 s. A real YouTube live recording, stopped and saved
- Subscriptions with title filters and per-subscription folders, removed videos not downloaded again, download all existing videos, backup → delete → restore, pasting cookies and logging out, the login browser opened and closed, low disk → paused → resumed, restart to update, password mode (parallel wrong passwords, cookie, cross-site requests)
- About 5,700 odd inputs to every API → no server errors. With 20,000 videos and 40 subscriptions: response times (most lists around 0.05 s), 30 clients at once, 400 jobs through the real workers with random actions (concurrency limits and pauses respected, nothing stuck)
- Chromium and Safari engines on desktop, laptop, tablet, phone and a 320 px phone, light and dark, every page and dialog: no overflow, off-screen, clipped text, low contrast, tiny tap targets or console errors
- The whole self-test passes (a check was added for each fix); the UI was driven in a browser on desktop, phone, dark and English with no overflow or console errors

## v2.0.0 — 2026-11-27
A big cleanup: the UI was rebuilt from scratch and the compression/encoding features, which failed too often, were removed. Downloaded videos, subscriptions and logins carry over. → [Upgrading from 1.x to 2.0](docs/MANUAL.en.md#12-upgrading-from-1x-to-20)
### Changed
- **New UI**: three menus — **Videos · Subscribe · Settings** — instead of the YouTube / Chzzk / Status / Settings / About tabs and their sub-tabs
  - One **address bar** at the top for downloading and subscribing, on every page. Its edge turns red for YouTube and green for Chzzk addresses
  - **Videos**: In progress → Waiting → Problems → Downloaded on a single page (no status filter tabs); YouTube and Chzzk videos in one list with a filter
  - **Settings**: only login, resolution and save folder up front; everything else folded under "More settings". Status, download audit and maintenance moved here
  - Only what needs attention (YouTube block, new errors, free space, updates) appears in a notice strip under the address bar
  - Light by default, dark when the device is in dark mode; fits phones
- **Saved as downloaded**: videos and streams are no longer re-encoded. Size is controlled by **resolution** only (best available · 4K – 360p), per platform, per subscription or per download
- Finished live recordings are only **moved into an mp4 container** (video and audio untouched → seconds to minutes). A restart during saving no longer loses the recording
### Security
- **Closed a hole that let other websites drive ChiTube through your browser**: just opening a malicious page while ChiTube was running let it reset logins, restart the app or cancel downloads, and attach to the "Log in with browser" window to control a logged-in account → only requests from ChiTube's own page are accepted (verified with real requests: 403)
- **Optional password**: set `CHITUBE_PASSWORD` in `.env` and the UI, the API and the login browser all require it. Empty = no password, as before
- Security headers (no framing by other sites; the page only runs and connects to your own server), the "Original page" link only accepts http(s), login cookie files are owner-only even while being written
- Download and subscribe only accept http(s) addresses; channel pictures only https (a backup file can no longer point at a path on the server)
### Fixed (downloads)
- **One deleted Chzzk channel stopped live detection for the channels after it**: a failed check (404, network) aborted the round and restarted from the top, so channels later in the list were never recorded → each channel is checked independently
- **Pasting the address of a cancelled or failed video did nothing** ("Already in the list") → it is queued again, with the resolution you picked
- **A single video address could be "subscribed"** (leaving a subscription that never checks anything) → only channel and playlist addresses
- A failed Chzzk lookup showed only "500" → shows the reason. Chzzk errors were labelled "YouTube lookup failed". Same for Chzzk "Test login"
- Removing the server-root mount (`/:/host`) while using an absolute save folder left the page stuck on "Lost connection to the server"
- **Progress froze while a video's dialog was open** → the numbers and bar now update every 2 s, and the dialog switches to the player when the download finishes
- The resolution picked in the address bar was not carried into the Subscribe dialog; the page sometimes opened scrolled down
### Look
- Two-colour mark (YouTube red, Chzzk mint) and a soft background; the address bar takes the colour of the site it recognised (button included); menu icons
- Downloaded cards show **length and channel** and lift on hover. Progress bars use the site colour; recordings show a REC badge and a moving bar
- Letter avatars for subscriptions, login status chips, a free-space bar, an empty-state picture, a small pop when dialogs open (off with reduced motion)
### Removed
- **All compression/encoding**: quality presets (H.265 · H.264 · AV1 · custom), compress while downloading, compress while recording, Encode (re-compress), re-encode when merging parts, compression slots, encoder speed and audio bitrate
- **Everything about graphics cards**: Intel Quick Sync / NVIDIA detection and settings, the speed benchmark, load protection. Intel drivers were dropped from the image and `device_cgroup_rules` from the compose file
- CPU/memory/GPU usage and per-channel disk usage on the status page, the stream-time heatmap, the recording quality check (frozen video, silence), multi-select bulk actions (Cancel all waiting and Retry/Remove all problems remain), and "organize existing videos into per-video folders"
- Translation of server log and error messages in the English UI (only the interface is translated)
### Migrated automatically
- Settings and subscriptions that used the "Original" quality get the **Best available** resolution (they were downloaded without a resolution limit before). Other presets keep their maximum resolution and simply stop compressing → files are larger than before, so check your free space
- Videos you already compressed are untouched. Old compression temp files (`.compressing.`) are cleaned up at startup
### Verified
- Real YouTube videos (default resolution and 360p) saved in the codec they were served in (AV1); a real YouTube live stream recorded, stopped from the UI and saved as mp4 (H.264 untouched) in 4 seconds; Save to my computer
- The whole self-test passes (compression tests removed, a "recording → mp4 without re-encoding" test added); 12 screenshots checked (desktop, phone, dark, English — no horizontal overflow, no console errors)

## v1.9.5 — 2026-10-29
Found while testing recording, stop, restart, cancel and replays on a real server without a graphics card (Xeon 4 cores · Ubuntu 26.04 · VM).
### Fixed
- **Chzzk replays and video downloads were extremely slow on CPU-only servers** (measured: an 11 h replay at 30 KB/s, over a day to finish): "Compress while downloading" ran on the CPU, tying the download speed to the encoder, and the video URL tends to expire meanwhile. Compressing while downloading now only uses a graphics card; CPU-only servers download the original first (the same replay at 11 MB/s+) and compress it afterwards. A failed GPU attempt also falls back to this instead of CPU streaming.
- **"Zombie processes will not be re-parented to Tini" warning at startup**: compose's `init: true` and the image's tini overlapped so leftover child processes weren't reaped → tini is registered as subreaper (applies after rebuilding).
- **Intel Quick Sync unavailable reason showed only "Error parsing global options: Input/output error"**: when a VM display device (VMware etc.) shows up as /dev/dri → "not an Intel GPU (VM display device / other vendor) → compressing on CPU".
### Verified (no problem)
- Stop recording once → saved within 3 s · cancel pressed three times during a recording → recording kept · container restart during a recording → part kept, recording continues within 10 s · cancelling CPU compression, compress-while-downloading and aria2c replay downloads each takes one click and under 1 s · server-based defaults (4 cores → 1 concurrent compression, preset faster).

## v1.9.4 — 2026-10-29
### Added
- **Download audit results per platform**: YouTube / Chzzk buttons above the results show the numbers (missed videos, files OK, retried, gave up) and lists (file problems, source gone, gave up, per channel) for each platform separately; your choice is remembered in this browser (they used to be mixed, making it hard to see where a problem was).
### Fixed
- **Cancelling a download or compression needed two or more clicks**: cancel sent ffmpeg / aria2c a "finish up and exit" signal, so an ffmpeg compressing while downloading flushed its encoder and aria2c (Chzzk replays) closed its connections, taking minutes (only the second signal stopped them at once) → they are now stopped immediately (the partial file is deleted anyway; recordings still use "stop and save").
- **"Downloading" with no progress after the download finished**: big videos (tens of GB) spend minutes to tens of minutes merging video/audio and adding title/chapters (mp4 finalizing) with no progress shown → the card now says e.g. "Downloaded · adding title and chapters".
- **Chzzk replay download speed jumped between 0 and 2 MB/s**: it was computed every 3 s from pieces that only grow when a piece completes → now an average over about 15 s.

## v1.9.3 — 2026-10-29
### Fixed
- **A "Not live (the broadcast ended)" error card appeared when a broadcast ended**: Chzzk keeps reporting "live" for a few seconds after the end, so ChiTube took it as a cut and started a new part (-p2…) that failed at once → such a part with nothing recorded is now removed instead of shown as an error, and the previous part is treated as a normal end (the wrong "cut" mark is cleared). Compression of the finished recording continues as usual.
- **Parts were not auto-merged in that case**: the phantom part took over the end-of-broadcast handling → the previous part now decides and merges.
### Cleanup
- Duplicate code merged (no behavior change): reading one job field (7 places), checking a video codec (2), capturing thread stacks for diagnostics and stall snapshots (2) now share helpers; finishing a recording probes the codec once instead of twice; a redundant DB update at the end of cancel was removed.

## v1.9.2 — 2026-10-28
### Improved
- **Diagnostics precise enough to find the cause**: the "Download diagnostics" zip now also contains —
  - `processes.txt`: every running ffmpeg / aria2c with state (running · waiting on network/disk), kernel wait point, CPU time, memory, run time and command line → tells "working" from "stuck" at a glance
  - `threads.txt`: the code line each program thread is on right now (with job numbers) → where a stuck job is waiting
  - `state.json`: live progress, cancel/stop requests, compression slots, how long the watchdog has seen no progress
  - `stall-<date>.log`: processes and threads captured **right before** the watchdog cleaned up a stall → the cause of past stalls too (kept 7 days)
  - `jobs_active.json` gains compression errors, file-check warnings, sizes, encoder and next retry time
  - Cookies, auth headers and URL tokens are masked

## v1.9.1 — 2026-10-28
### Fixed
- **Big videos were cut as "stalled" after downloading and re-downloaded from scratch over and over** (real case: the same video 3–4 times, every 20 min): the mp4 finalizing step (moving the moov atom) of 30 GB+ files shows no progress, so the watchdog took it as stuck → an ffmpeg that is using CPU now counts as progress.
- **CPU compression of long streams was force-stopped after 30 min and saved as "compression failed → original"** (10 real cases): a 10 h+ stream compressed on the CPU doesn't move 0.1 % in 30 min → same fix; a truly stuck ffmpeg is still cleaned up.

## v1.9.0 — 2026-10-28
### Added
- **Defaults tuned to the server**: at startup ChiTube looks at CPU cores, memory and the graphics card and adjusts the defaults — with a graphics card, live recordings are compressed on the GPU while recording; CPU-only servers get a concurrent-compression count based on core count, weak CPUs a slightly faster preset, small NAS boxes fewer concurrent Chzzk downloads/recordings. Values you saved in Settings always win (the log shows "서버 사양 → 기본 설정").
- **CPU model and per-core usage**: the CPU row on the status page shows the CPU model; expand "Per-core usage" for a bar per core (collapsed by default).
### Fixed
- **Stopping a recording needed two clicks**: a recording compressed while recording could ignore the stop signal and hang → if it hasn't ended within 10 s it is force-stopped and everything recorded so far is saved; clicking again stops it immediately.
- **Cancelling a recording again deleted it** (real case: the stop was slow, a second click was treated as "cancel download and delete", leaving 0 files): cancelling a recording now always means stop and save, and cancelling while the finished recording is being remuxed to mp4 keeps the recording. The card shows "Saving recording" meanwhile.
- **Cancelling compression could hang**: cancellation was only noticed when ffmpeg printed output → now checked every 0.5 s regardless.

## v1.8.0 — 2026-10-28
### Added
- **The download audit reliably covers Chzzk**: during a YouTube block the audit was skipped or stopped midway, so Chzzk channels weren't compared either → only YouTube is skipped; Chzzk is always audited. "Per YouTuber" is now "Per channel" with a YouTube · Chzzk tag.
- **Chzzk subscription checks continue during a YouTube block** (they used to pause with YouTube; live watching always continued).
- **ⓘ About tab** (next to Settings): author, repository, license (MIT), changelog link, the 15 open-source projects used with their licenses and purpose, plus the trademark and usage notice.

### Fixed
- **Chzzk thumbnails showed a gray "…" image**: replays without a thumbnail URL (age-restricted, processing…) fell back to a YouTube thumbnail URL, which returned YouTube's "no thumbnail" image → the saved thumbnail file is used, otherwise blank.
- The compression device name ("엔비디아" etc.) stayed in Korean in the English UI.
### Cleanup
- Removed unused or duplicate parts: the "check all" API the UI never called, two "re-download" APIs doing the same thing merged into one, the audit's file-length check now uses the shared helper, 21 duplicate or obsolete English translations, unused styles (no behavior change).

## v1.7.3 — 2026-10-28
### Fixed
- **Channels you had downloaded and then deleted could not be downloaded again via subscription or "download all existing videos"** (1.7.1): the removed-video memory also applied to actions you started yourself and survived deleting the subscription → it now applies only to automatic checks and audits, is cleared when the subscription is deleted, and Settings → Manage has "Clear removed-video list".
### Changed
- **Database optimization**: indexes on frequently searched columns (faster lists, queue and audits with many videos), plus one VACUUM · ANALYZE on the first start of a new version.
- Silenced the pip update / root warnings printed at startup (harmless).
- **Stopping / rebooting ends recordings cleanly and exits right away**: `init: true` and a 30 s stop grace period in compose (it used to wait until Docker force-killed it — one cause of slow Ubuntu reboots).
- The audit's per-channel comparison shows "skipped (removed by you) N".
### Fixed (more)
- **Replays stayed skipped after you deleted the live recording**: the "recorded live, skip the replay" decision was cached until restart → decided from current records every time.
- **"Check now" / "Check all" re-downloaded removed videos** (introduced earlier in this 1.7.3) → only a new subscription's first check and "download all existing videos" ignore the removed list.
- English UI: ~30 more translations for dialogs, alerts, progress messages and Status hints.
- **The Status page was sluggish with many videos**: the audit API sent the last 7 results in full and re-checked every problem file every 2 s (10,000 videos: 3.4 s, ~1 MB) → latest result only, re-check every 15 s, lists capped at 300 (totals sent separately) — 0.03 s, 42 KB.
- **Pressing "merge parts" twice could merge the same parts concurrently and corrupt the file** (same-format merges weren't marked as in progress).

## v1.7.2 — 2026-10-28
### Fixed (found by running real recordings and downloads in the UI)
- **YouTube block messages in Korean weren't recognized**, so ChiTube kept sending requests while blocked → now pauses for 1 hour.
- **Live preview always failed during recording** (AAC audio in MPEG-TS needed conversion for mp4).
- **The recording before a restart disappeared from the list** → kept as Done (marked cut) and continued as a new part (-p2).
- **Cut recording parts were left as raw MPEG-TS** (only the last part was processed, so auto-merge failed) → every part is processed per settings.
- **Compressed mp4 files were treated as "original"** when the output had the same name, so the video info was wrong and encoded files' size wasn't updated (audits then flagged them as possibly damaged).
- **The recording quality check flagged static scenes as frozen** (1.6.0; 12 false positives → 0) and misplaced real freezes → uses reference frames.
- Some notices and log lines were half Korean in the English UI.

## v1.7.1 — 2026-10-28
### Fixed
- **Deleted videos were downloaded again** by subscription checks and audits while still in the channel's latest list → removed videos are remembered and skipped (pasting the URL downloads it again).
- **Buttons sometimes didn't react**: the Status page, filter chips, page numbers, subscription buttons, update buttons and the "resume" button were recreated every 2 s, so a click during a refresh was lost → redrawn only when the content changes.
- **Deleting a subscription kept downloading its queued videos** (e.g. hundreds from "download all existing videos") → queued videos are removed from the queue (downloaded files and running downloads stay).
- Bulk actions showed nothing on failure, and the result message was cut off.

## v1.7.0 — 2026-10-28
### Added
- **Shows which device is compressing**: cards and the video info show the actual device, e.g. "Compressing · NVIDIA", "Compressing while downloading · CPU", "Compressing while recording · Intel Quick Sync" — for every kind of compression.
- **Delete with files**: from the video info window or the selection bar, removes the entry together with the video file, thumbnail, subtitles and .nfo (and the empty per-video folder). Videos still downloading, encoding or merging are skipped; the channel poster stays. "Remove from list" still keeps the file.
### Changed
- **"Compress later" is now "Encode"** (re-compress downloaded videos at a quality you pick).

## v1.6.2 — 2026-10-27
### Fixed
- **New downloads stopped while many "compress later" jobs were queued** (1.2.3): the "too many waiting compressions" guard counted compress-later jobs, so queuing 100 of them stopped new downloads for hours → only freshly downloaded originals count.
- **Load protection could postpone compression forever** (1.5.0): with a live stream compressing on the CPU the CPU stays above 95%, so compression kept waiting and downloads could stop too → postponed for at most 30 minutes.
- **New streams of a channel were picked up late for a minute after its recording finished compressing** (1.2.0): "just finished recording" now uses when the recording ended, not when the job (incl. compression) finished.
- The watchdog remembered a job as "cleaned up" even when there was nothing to stop, misclassifying later failures as temporary (1.4.0).
- Log files piled up beyond 7 days on long-running servers (1.4.0) → pruned every minute.
- **The post-download check could delete good files** (1.4.0): a timeout on a slow NAS counted as "unplayable", and videos whose YouTube-reported length differs slightly (e.g. live replays) were deleted and re-downloaded repeatedly, possibly losing the video → files are deleted only when they truly can't be opened; a length difference is just noted in the video info.
- **Merged recordings kept the quality check of the first part only** (1.6.0), sometimes running during the merge → the merged file is checked again.
- **Re-encoding merges ignored the compression slots and GPU yielding** → they now wait for a slot and use the CPU while a live stream is compressed on the GPU.

## v1.6.1 — 2026-10-27
### Changed
- **English documentation**: English README, user manual, per-platform install guides and changelog (`*.en.md`); release zips include `INSTALL.en.md`. English messages in the Windows `시작.bat` / `중지.bat`, `.env.example`, `docker-compose.yml` and the permission-error message.
- Removed the self-test instruction from the manual (running it on a live server could delete saved login info).

## v1.6.0 — 2026-10-27
### Added
- **Recording quality check**: after a live recording ends, it's scanned in the background (low priority) for frozen video and silence longer than 10 s; times and lengths are shown in the video info window. Only keyframes are decoded, so multi-hour recordings are checked quickly.
- **GPU auto-tuning**: at startup a 1080p60 sample is compressed on the GPU to measure its speed, and the default for "Live streams compressed on the GPU at once" is set to fit the card (30% headroom). Shown under Status → Hardware acceleration. A value you saved yourself wins; if it's higher than the measurement, "Settings to check" tells you.

## v1.5.0 — 2026-10-27
### Added
- **Fill recording gaps with the replay** (on by default): Chzzk streams whose recording was interrupted even once also get the replay downloaded, so you have a complete copy. Live-only subscriptions get just that stream's replay. The interrupted recording can be kept (default) or deleted afterwards.
- **Updates wait for recordings**: pressing update while recording lets you choose "when all recordings end" or "now". Compression of recordings cut by a restart continues after the restart at the same quality.
- **Download diagnostics** (Status → Recent activity): logs, status, settings and active jobs in one file (no login info or cookies).
- **Settings to check** (top of the Status page): too many GPU live compressions, too many CPU compressions for the core count, YouTube concurrency ≥ 2, minimum free space 0, less than ~48 h of free space for original recordings, a very long stall limit.
- **Load protection**: while recording, if the CPU or GPU encoder has been at 95%+ for 3 minutes, new compressions wait.

## v1.4.0 — 2026-10-27
### Added (recording & download reliability)
- **Watchdog**: every minute all running jobs are checked; with no progress at all (recording 3 min · download 20 min · compression 30 min) the job is cleaned up — recordings saved and continued, downloads retried. Jobs left "downloading" without a worker go back to the queue.
- **Immediate retry for temporary errors**: timeouts, dropped connections, server 5xx… are retried after 1 → 5 → 15 minutes instead of waiting for the twice-daily audit.
- **File check right after download**: checks that the file opens and its length matches; broken files are deleted and retried.
- **Log files**: 7 days in `config/logs/`, "Download log file" under Status → Recent activity.
- **Recording stall limit setting** (Settings → Common, default 45 s, was 90 s).
### Changed
- **Database in WAL mode**: far fewer "database is locked" errors with many simultaneous jobs (not on Windows Docker Desktop).
- **Default for compressing live streams while recording = Off (compress after recording)** for new installs — recording the original is the most stable. Saved settings are kept.
- Automatic retry limit 3 → 6 (3 quick retries + 3 at audits).

## v1.3.0 — 2026-10-27
### Added
- **Live streams compressed on the GPU at once** (Settings → Common, default 3): the GPU encoder is shared, so too many simultaneous live compressions make all of them fall behind and stall. Streams above the limit are recorded as original and compressed after the stream ends.
### Changed
- Compressing a finished recording also moves off the GPU to the CPU while another stream is being compressed on the GPU.

## v1.2.6 — 2026-10-27
### Fixed
- **A cut-off live recording restarted from scratch when logged in**: a recording killed after stalling was treated as a login failure and recorded again in the same job, leaving the earlier part as an unlisted `.part` file. Now the recording is kept and continues in a new file.
- **Progress display and stall detection stopped for a restarted recording**: the progress file was shared per job, so cleanup of the previous attempt deleted the new one (the real cause of the "hundreds of GB/s" display and a 3-hour stall).

## v1.2.5 — 2026-10-27
### Fixed
- **Live recordings stuck forever**: the progress watcher thread could die on errors like "database is locked", taking stall detection with it. It now keeps running.
- **Live recordings stalling because other compressions shared the GPU** (measured: RTX A400 encoder at 100%) → while a stream is compressed on the GPU, other compressions use the CPU at low priority.
- **Recording speed shown as hundreds of GB/s**: speed is now measured over the last 3 seconds.

## v1.2.4 — 2026-10-27
### Changed
- **Cancelling during compression keeps the downloaded original** and marks the video Done (was "Cancelled" with the file left in the folder). The button now says "Cancel compression".
### Fixed
- Decimal values (e.g. 1.5) in integer settings made worker threads fail every 30 s (possible via backup restore).
- Originally-recorded (only remuxed) videos showed "NONE CRF …" as if compressed.
- Streams longer than 24 h showed the wrong length (26 h → 02:00:00).
- "Preview" button shown for videos being compressed later.
- Videos saved as original after a failed compression are marked in the video info.

## v1.2.3 — 2026-10-27
### Fixed
- **Originals piling up and filling the disk when compression is slow** (1.2.0): new downloads pause when the compression queue reaches twice the concurrent-compression limit (live recordings never pause).
- **Compression failures left a downloaded original as "Error"** and the audit re-downloaded and failed again → kept as original (can compress later).
- **Live recording stopped when the title changed to a filter's excluded word** (1.1.0): continuations ignore filters.
- **Replay downloaded twice while the recording was still compressing**.
- Login cookie copies piling up in the temp folder (1.2.0).

## v1.2.2 — 2026-10-27
### Fixed
- **Compression could hang forever at "Compressing"** when ffmpeg wrote lots of error output (e.g. damaged recordings).
- **Videos waiting to compress ended up uncompressed after a restart/update** → compressed if the file's codec differs from the setting.
- **Recordings waiting to compress became errors after a restart** and disappeared from the list → kept as Done (can compress later).
- **No continuation when the Chzzk status check failed once** → retried 3 times, 5 s apart.
- A thumbnail timeout marked a finished recording as Error (1.1.0).
- Re-download/remove while "compress later" was running; the "compress later" confirm closing the info window on cancel.

## v1.2.1 — 2026-10-27
### Fixed
- New streams of a channel weren't recorded while its previous recording was compressing (1.2.0).
- Continuation parts could still land in a new folder named after the new title.
- Finished recordings left as MPEG-TS when compression didn't make them smaller.
- All compressions converted to 8-bit (1.1.2) — resolution locking now applies only to live recordings.
- Rare 30-second worker stalls when many downloads/compressions ran at once.

## v1.2.0 — 2026-10-27
### Added
- **Compress later** for videos downloaded as original, recordings and replays (video info window, or select several).
- **Compression method per platform**: "Compression method" and "Compress live streams while recording" set separately for YouTube and Chzzk.
- **Concurrent compressions separate from downloads (per platform)**: compression runs in its own slots, so the next video downloads while compressing; waiting videos show "Waiting to compress".
### Fixed
- **A title change during a stream created an extra folder and stopped the recording**: Chzzk recordings are now identified by channel; continuation parts use the first part's folder and name.
- **Cancel/remove did nothing on items that had errors**: a late progress update made them look "recording".

## v1.1.2 — 2026-10-25
### Fixed
- Chzzk replay preview always showed the first 10 s.
- A stream that ended left the recording as an error → treated as a normal end.
- Recording while compressing failed when the stream's resolution/audio format changed.
- Continuations no longer show as red errors.
- 1–2 Chzzk replays missing from subscriptions (partially recorded streams).
- "Check now" / "Audit now" reacting up to a minute late.
- UI responsiveness: no overlapping refreshes, only changed cards are redrawn.

## v1.1.1 — 2026-10-23
### Changed
- "Usage by channel" on the Status page is collapsed by default.

## v1.1.0 — 2026-10-23
### Added
- Auto-merge split recordings when the stream ends · recording thumbnails · subscription filters (title include/exclude, min length) · YouTube chapters · SponsorBlock segment marking (off by default, never cuts) · stream time pattern · usage by channel.

## v1.0.3 — 2026-10-23
### Added
- New-version notice from GitHub releases · "Source gone" tag for videos removed from a channel (files are kept).
### Changed
- Faster H.265 compression on 2–3 core devices.

## v1.0.2 — 2026-10-23
### Changed
- Status shows the runtime environment, and why hardware acceleration is unavailable for that environment · guidance not to copy files while recording.

## v1.0.1 — 2026-10-23
### Fixed
- A recording "jumping" once at stream start · recordings stuck after copying the file (stall detection) · recordings kept even when the file is locked.

## v1.0.0 — 2026-10-23 · first public release

- **YouTube**: videos · Shorts · live · playlists, channel/playlist subscriptions, members-only videos (login)
- **Chzzk**: replays · live, channel subscriptions, live checked every 10 s → automatic recording, age-restricted videos (login)
- **Compression while downloading**: H.265 · H.264 · AV1 presets or original, Intel Quick Sync · NVIDIA automatically (CPU otherwise)
- **Live recording**: continues after cuts with an interruption log, merge parts, live preview, recorded streams don't download the replay again
- **Plex · Jellyfin**: channel = show · year = season · episode numbers, thumbnails · subtitles (.srt) · .nfo · channel poster
- **Runs unattended**: audits twice a day, pauses on YouTube block signals and low disk space, never deletes downloads
- **Convenience**: search · sort · multi-select, settings & subscription backup/restore, hide errors, Korean / English UI, yt-dlp update from the web UI
- **Install**: one Docker setup for Synology · Linux · macOS · Windows · Portainer; per-platform release files, Windows via `시작.bat`
