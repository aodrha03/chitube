# Changelog

[한국어](CHANGELOG.md) · **English**

Versioning: major = big changes, minor = new features, patch = bug fixes only. The current version is shown next to the title in the web UI. The pre-release 0.x development history is only in the [Korean changelog](CHANGELOG.md).

## v2.6.1 — 2026-12-30
Picking and watching downloaded videos is easier, and the phone screens are tidier. There is nothing new to turn on; settings, videos and subscriptions carry over.
### New (videos)
- Filter by **Unwatched only, Hide Shorts and year**. They combine; click again to clear
- **Select**: pick several downloaded videos and add them to a list or mark them as watched at once
- **Preview**: on a computer, rest the mouse on a card and eight scenes of the video play silently
- **Playback shortcuts** on the watch page: Space or K play, ← → 5 s, J L 10 s, M mute, F full screen, < > speed, 0–9 position. Press **?** for the list
### New (songs)
- **Lyrics**: songs with saved subtitles show lyrics that follow along in the opened player. Click a line to jump there
- **Sleep timer**: stop in 15 min, 30 min or 1 hour, or when this song ends
### New (posts)
- Click a photo to see it **large with the text beside it** and step through (it used to open the original in a new tab)
- **Photos only**: posts with photos as a grid
- **Posts in the calendar**: "Posts N" on the day they went up; click the day to read them (only posts whose exact day is known)
- Posts older than the latest 200 are read again from start to end **once a month**, so edits are not missed
### New (other)
- **Brightness**: Follow device, Light or Dark at the top of Settings (remembered per device)
- **When space runs out**: Settings → Overview shows, under free space, in how many days new downloads would stop at the pace of the last 30 days
- **Add to Home Screen** on a phone now uses the ChiTube icon
### Improved
- Lists use smaller images, so pages with many cards open lightly (saved originals are untouched)
- **New posts** on Home are shorter
- Phone: the address box is one line outside Home (it expands when you paste an address), the streamer name sits below the banner, subscription buttons moved into **⋯**, and the two buttons of the waiting row sit side by side
- Click anywhere on a subscription row to open that channel's videos
### Fixed
- With Posts turned on for many subscriptions, **Settings → Status** listed every channel on its own line. It is now one combined line that expands per channel; channels being read or failing stay visible
- Unsubscribing and subscribing again could wrongly mark posts older than the latest 200 as **removed from YouTube** (YouTube only shows the latest 200)

## v2.6.0 — 2026-12-30
Streamer pages show the channel banner (moving ones too) and description, you can correct the song list yourself, plus a tidier first Songs page and Posts tab, and thumbnails in their original quality. Settings, videos and subscriptions carry over.
### New
- **Channel banner and description**: streamer pages show the banner, description and links, like YouTube. Click the description for the full text, all links and the join date
  - YouTube's **moving banners** are saved too: cut from the video you already have, or, if you don't have it, only those 30 seconds or so are downloaded
  - Checked every three days per subscription. When a banner or description changes, **the earlier one is kept**. Chzzk has descriptions only (no banners)
- **Correct the song list**: **⋯ → Not a song** for things that are not songs, **Manage → Mark as a song** on the watch page for songs that were missed. The songs folder follows (the video in the channel folder stays), and automatic checks never undo your choice. Songs sung on stream can be fixed line by line or for the whole stream
- The first Songs page looked like a different site → it now keeps the same menu and address bar as Home, with the banner as a rounded card. The picture is stretched less, so it is sharper
- The Songs pages are now titled **ChiTube Music**
- **Posts looked like one long page** → each post is now its own card, with a heading for every month. Photos are small and side by side (click for the original), and posts longer than four lines are folded with **Show more**
- Page numbers, ten posts at a time, replace the ever-growing **Load more**
- There was no way to see how far posts had been saved → **Settings → Status** and the channel's **Posts** tab now show posts read, photos saved, the next check and why a check failed
### Fixed
- **Sharper thumbnails**: YouTube thumbnails were compressed a second time when saved → the original (1280×720) is now kept as is. Existing videos are switched over during the audits, 500 at a time; if the picture has changed since, the earlier one is kept too
  - Videos stuck at 640×480 get the large picture if YouTube has it. Live Chzzk thumbnails use the largest size, and thumbnails made from a video frame go up to 1080p
- The **Save to my computer** button is now just **Save**
- On the watch page, only the last one or two buttons dropped to a second line when space ran short → the six buttons now move as one group
- Buttons at the very bottom of a page could be stuck behind the mini player

## v2.5.0 — 2026-12-30
Save posts of the channels you subscribe to, gather subscriptions into groups, and a tidier Songs page. Settings, videos and subscriptions carry over.
### New
- **Saved posts** (YouTube): turn on **Posts** under Edit subscription to save text, photos (original size), polls and attached videos, including old posts. New posts are checked twice a day. Off by default
  - Read them in the **Posts** tab of the streamer page; pick a month, search, or show only **Source gone**. Attached videos you already have play right away
  - Saved text and photos stay when the original is deleted. When a post is edited, the earlier text is kept too
  - YouTube does not give exact dates for posts ("2 months ago"): posts made after you turn it on show the day, older ones show "around October 2026" or "around 2025"
  - Photos go to the `게시글` folder inside the channel folder. Comments and Chzzk posts are not saved
- **Subscription groups**: pick channels on the Subscribe page to make a group and see their videos, Shorts, live streams, songs, posts and calendar in one place. A channel can be in several groups; deleting a group keeps the subscriptions and videos. Groups are part of the settings backup
- **Songs by artist**: an artist row on the Songs page. Open one to hear only their songs, or add them all to a playlist
- **Most played · Recently played**: two automatic playlists on the Songs page. Counts plays in the Songs player from 2.5.0 on (one play after 30 seconds or half the song)
- **New posts** on Home (from the last seven days), and search now finds posts too
### Improved (watch page)
- **Save a clip**: the chosen part shows as an orange band on the timeline, with its length. Until you pick the end, the band follows the playhead. If the order is wrong or the clip is over an hour, it says so
- Clips had no sound in KakaoTalk and on iPhones → the audio is now stored as AAC, which plays everywhere. The picture is copied as is
### Improved (Songs)
- **New look for the Songs pages**: the newest songs appear large at the top (picture and title take turns), with buttons to play or shuffle everything. Playlist covers show one large picture and three small ones instead of a diagonal cut
- **Opened player**: the song's picture glows softly in the background and the video grows with the window. On desktop the player bar stays in the same place at the bottom, opened or not (title left, buttons centre, time and volume right)
- The large picture on playlists, All songs and artist pages now slowly cycles through the thumbnails of the songs in it (a single picture when your device is set to reduce motion)
- Song lengths are shown, and lists can be sorted by recently added, upload date, title or artist
- Play straight from a playlist cover; press the current song again to pause
- Three repeat modes: all, one, off (stop after the last song)
- Time, shuffle and repeat in the bottom bar on desktop; title and buttons on two lines in the phone player
- Remove songs from the queue, and jump to an artist's songs from ⋯

## v2.4.1 — 2026-12-30
Saved chat now survives replacing the whole folder during an update. Settings, videos and subscriptions carry over.
### Fixed
- Chat, comments and transcripts were lost when the `config` folder was gone → copies are now also kept in `.chitube-backup/extra` in the download folder, and missing files are restored at start-up. The copies are refreshed every hour and at shutdown
  - **Keep your `config` folder for this one update to 2.4.1.** The copies are first made after 2.4.1 starts
  - Chat that is already gone cannot be brought back

## v2.4.0 — 2026-12-30
A place just for songs. Make playlists from the songs you pick, and find every song in both the channel folder and the songs folder. Settings, videos and subscriptions carry over.
### New
- **Songs menu**: a page only for your downloaded songs, with new songs, your playlists and search in one place
  - **Playlists**: type a name, tick the songs you want, done. Add more later, drag to reorder, remove or rename; deleting a playlist keeps the song files
  - **Player bar**: stays at the bottom while you use other pages. Open it to watch the **video** or listen to **audio only**, and switch in the middle without a break. Shuffle, repeat one, play next, full screen, media keys and the phone's lock-screen buttons work. Reopening the page picks up the same song at the same spot
  - **Automatic playlists**: **Sung on stream** (from the song timelines in comments) and **Only left here** (the original is gone), shown only when there is something in them
  - The song buttons on the Videos page are gone; use the Songs menu. Your playlists and collections stay on Home
- **Songs in both places**: with Songs turned on, a channel's songs go to the **channel folder** like any other video, and once more to the **songs folder**. They are downloaded once, and on the same disk they take space only once. Collaborations found on other channels go to the songs folder only
  - Songs you already have only in the songs folder are filled into the channel folder at the next daily song check, without downloading again
  - If one of the two files disappears, the audit restores it from the other. **Delete with file** removes both
- **Videos downloaded by others are listed**: videos that another person or program saved into your folders are recognised, added to the list and not downloaded again, so they can fill in missing ones
  - With `[videoID]` in the name they are found anywhere in the save folders, otherwise inside a channel folder. Files are not moved or renamed
- **Detailed Docker log** (`docker compose logs -f`, in Korean): versions, settings, logins and folders at start-up; quality, speed, time and path of each download; progress; subscription checks; what was done in the web UI; failed requests; yt-dlp warnings. Cookies and URL tokens are masked
### Fixed
- New songs caught by a subscription filter (title words, minimum length) were not downloaded → they now go to the songs folder

## v2.3.2 — 2026-12-26
Listen to your songs as a playlist, and get a channel's older songs too. Settings, videos and subscriptions carry over.
### New
- **Song playlist**: choose **Songs** on the Videos page, or open the Songs tab of a streamer, and use **Play all** or **Shuffle**. The list sits next to the player with previous, next, shuffle and repeat one. Type an artist in the search box first to play only that artist
  - It keeps going to the next song in the mini player while you use other pages, starts over at the end, and skips songs the browser cannot open
  - Songs played this way do not pile up under Continue watching
- **Subscriptions with Songs turned on get older songs too**: song videos on the channel (covers, MVs…) are looked up once across the whole channel, whatever **What to download** says (other videos still follow it). Before, only official releases went back in time. They wait behind new uploads and follow the daily limit
### Fixed
- On phones the last button of the watch page fell onto a line of its own → the row is tighter and fills the width

## v2.3.1 — 2026-12-25
Fixes subscriptions downloading older videos nobody asked for. Settings, videos and subscriptions carry over.
### Fixed
- **Subscriptions not set to download everything still fetched older videos** (YouTube and Chzzk): the first check took the latest 15 per tab, and since 2.1.2 the daily audit filled in the whole channel → **What to download** in the subscription dialog now decides
  - **Only videos uploaded after subscribing** (default): videos already there when you subscribe are not downloaded. Live streams are recorded as they happen
  - **Everything already uploaded too (newest first)**: all videos, newest first (it used to be oldest first), with gaps filled by the daily audit. Live streams are recorded as well
  - It can be changed later with **Edit**; switching back removes older videos still waiting
- **After updating, every existing subscription is set to "Only videos uploaded after subscribing".** To let the audit refill old videos you deleted by mistake, switch that subscription to everything (listed videos whose file is missing are downloaded again either way, as before)
- **Switching "everything" on and off again**: a channel listing still being read no longer queues older videos after you switched back
- **"Shorter than the original" mark** (2.3.0): writing it rewrote all of the video's details and could undo a change made at the same moment → only that field is written
- A check interval outside the list showed as "10080min" → "7d"
### Other
- The settings backup includes this choice per subscription
- New test: the backup recording running alongside the main one (stopping one leaves the other running)

## v2.3.0 — 2026-12-25
Wider integrity checks: program files and downloaded videos are compared with their originals and differences are reported. Nothing is changed automatically. Settings, videos and subscriptions carry over.
### New
- **Program file check**: each release lists a fingerprint per file (`app/manifest.json`), compared with the installed files at start-up. A file missed while overwriting, damaged in transit or edited by hand is named in the notice line and under Settings → Overview → Status → **Program files** (copy the release files over again to clear it)
- **Videos shorter than the original**: the lengths in the channel listing the audit already reads are compared with your downloads — no extra requests to YouTube. This also covers videos imported from a folder, which had no reference before. More than 10 seconds and 3% shorter is listed under **File problems** as "shorter than the original"; re-downloading is your decision (the uploader may have lengthened the original). Live recordings are not compared
- **The updater checks the version it downloaded**: `sh update.sh` stops without changing anything when the downloaded version differs from the requested one (a tag on the wrong commit)
- **Re-downloads are recorded**: a file replaced by Download again (old length → new length), and lost files queued again by the audit, appear in the summary

## v2.2.0 — 2026-12-24
Fixes found by going through every page with the Safari engine (iPhone, iPad, Mac), plus a one-line updater. Settings, videos and subscriptions carry over.
### New
- **One-line update — `sh update.sh`** (Linux · macOS): run it in the ChiTube folder; it downloads the new version, replaces **the program files only** and rebuilds. `config/`, `downloads/` and `.env` are never touched, and the previous program files are kept in `.update-backup/`. If the new version does not build, the previous files are put back and the running ChiTube is left alone. It asks first while a live stream is being recorded (`-y` skips the question). Give a version to get that one (`sh update.sh 2.1.3`, also for going back). It exists so that nobody has to delete the folder and unpack a fresh copy — and lose the downloaded videos with it
  - Versions up to 2.1.3 do not have the file. The first time only: `curl -fsSL https://raw.githubusercontent.com/aodrha03/chitube/main/update.sh | sh` (or overwrite with the new files as before)
  - Windows, the Synology UI and Portainer update as before (overwrite and rebuild)
- **A note when a video cannot be played**: a format the browser cannot open left just a black player → the watch page now says why (AV1 · VP9 · HEVC) and what to do. Most YouTube videos are AV1, and Safari (iPhone, iPad, Mac) plays AV1 only on recent devices that can decode it — open it in Chrome or Edge on a computer, or use **Save to my computer** and play it in an app such as VLC
### Fixed
- **Calendar: videos landed on the previous day**: YouTube's upload date is a UTC date, so anything uploaded between midnight and 9 a.m. Korean time was filed under the day before → the day in the server time zone (`TZ` in `.env`) is now stored at download time and used by the calendar, the "upload date" sort and the "Uploaded" line in the video dialog and on the watch page. Applies to videos downloaded with 2.2.0 or later (the upload time of older ones is unknown). File names and nfo dates are unchanged; for recordings the "Uploaded" line now shows the same day as the calendar (the day the recording started)
- **Settings labels were crushed at in-between widths (about 570–930px, e.g. iPad portrait)**: with two columns the label column shrank to 41px, or 0px when narrower, so labels broke after a letter or two or vanished → two columns only when each is wide enough
- **English UI on phones**: the top menu broke inside words ("Subs·cribe", "Setti·ngs") and took two lines (→ a small label under each icon) / the resolution select was cut off (→ a row of its own) / "Recording" was clipped in the calendar (→ REC)
- **Calendar on phones**: the length of recordings over 10 hours (12:30:00) was clipped at both ends / lengths and scheduled times were clipped on the narrowest screens (320px)
- **Safari on iPhone**: tapping an input with text smaller than 16px (search, sort, settings, subscription dialog — 35 kinds) zooms the page and leaves it zoomed → inputs use 16px on phone widths / tall dialogs could extend under the address bar → sized to the visible height / videos and scene previews inside a dialog went fullscreen or did not start → they play in place
### Other
- The nine README screenshots were retaken with the current UI (demo data)
- New test `app/test_update.py`: runs `update.sh` against a fake GitHub and a fake docker (from the repository folder: `python3 app/test_update.py sh dash bash` — offline, needs only curl and tar). `test_live.py` gained the upload-day case (⑨)
- UI check: every page with the Safari engine (WebKit) and Chrome at iPhone (320 · 375 · 393 · 440px), iPad (portrait · landscape) and desktop sizes, Korean and English, light and dark, with a tool that measures horizontal overflow, clipped text, words broken mid-word and page errors. Playback per codec (H.264 · VP9 · AV1 · HEVC with AAC · Opus) was checked in both engines

## v2.1.3 — 2026-12-23
Fixes for problems found by going through 2.1.2 end to end, on a real server and in the code. No new features. Settings, videos and subscriptions carry over.
### Fixed (UI)
- **Comments were invisible** (2.1.1–2.1.2): on the watch page and in the video dialog only the author and date showed. The style of the new × button on Continue watching also hit the comment text → it now applies only to the button on the card
- **The streamer page jumped to the top** on **More** and when coming back from a video → the list is fetched first and drawn in one go. Switching tabs quickly could also leave the previous tab's videos under the new one
- **Clearing the watch history while playing stopped the position from being saved** (2.1.1) → clearing while playing means you are still watching, so saving continues
- **Messages shown while a dialog was open were hidden behind it** (already subscribed, merging, errors) → shown above the dialog
- **Login buttons in Settings** (Log in with browser, Paste cookies, Check login, Log out) also saved the settings you were editing
- **Merge parts**: merging from the dialog of part 2 ended with "Not Found", and the video dialog popped open by itself minutes after you had closed it
- **Calendar**: the main calendar and each streamer's Calendar tab shared the selected month and day / every click on a day fetched the whole month again / a month with only scheduled streams said "No broadcasts" / months with more than 1,500 items showed empty early days
- **English UI**: two translations of the same word overwrote each other ("checked" on the error note button, "Manage" as the settings tab, lower-case "cut" tag) / "Videos N" was clipped in the calendar on phones
- Fold titles in the audit result stopped at 300 (now the real count) · **Mini player** closed the video when it was opened from Watch together · late responses could pull you to another page
### Fixed (downloads · audit)
- **"Source gone" on videos that still exist**: videos imported from a folder get their kind by guess, so past streams came in as "videos" and vertical streams as "Shorts", and were then marked gone because they were not in that tab's listing (on a real server: a channel with 855 listed = 855 downloaded still had marks) → the audit first matches the kind to the YouTube tab (Videos · Shorts · Live). Imported videos that no listing has shown yet are only judged by an audit that read all three tabs to the end. Wrong marks are cleared at the next whole-channel compare, and past streams move to the Live tab and the calendar
- **New uploads waited behind the backlog** (2.1.2): after the whole-channel compare queued hundreds of old videos, a video uploaded later was at the end of the queue (days later with a daily limit of 100) → backlog items (whole-channel compare, Download all existing videos, lost files) are downloaded after new uploads. What 2.1.2 already queued is moved back once, at the first start after updating
- **Re-download replaced the old file with a worse one**: the old file was deleted even when the new one failed the length check or could not be checked, and a video trimmed by the uploader in the meantime replaced the full one (also through the automatic quality upgrade) → if the new file is shorter than the old one or could not be checked, the old file is kept and you are told
- **Scheduled streams never reached the calendar**: they were dropped where the channel listing is read, before the code that records them
- **Lost files** (2.1.2): a file you only moved inside the library was treated as lost and downloaded again → the audit reads the folder first and fixes the path / a file that comes back after being queued again (disk re-mounted) now completes the job — before, a video whose source was gone stayed "error" although the file was there
- **Videos queued while the folder was being read** were fetched again afterwards · the "wait until the folder is read" hold started after the workers, so a few downloads began first
- **A subscription deleted or switched off during an audit** still had its channel queued
- A day when YouTube was blocking was recorded as "whole channels compared", so the compare was skipped that day · an error while preparing the audit left audits and YouTube subscription checks stopped until restart
- **Merging parts while the background re-save was running** could overwrite the merged file with part 1 only (the other parts already deleted) → parts being merged are not re-saved or deleted
- **A recording whose save was cancelled** stayed as raw MPEG-TS and was never re-saved
- **"Delete cut recordings after the replay"** (setting): they were deleted even when the replay was shorter than the recordings or had a length warning → not in that case
- Chzzk: when the replay's start time could not be looked up it was downloaded as "not recorded" → decided again at the next check
- Songs: single-track entries used up the daily album slots · vertical videos in the songs folder came in as Shorts
- Find duplicates: pairs across a 10-second boundary were missed depending on their order
### Fixed (list backup · start-up)
- **An empty list overwrote the good backup of the day**: starting once with the wrong downloads folder creates an empty list, and stopping wrote it over the backup → a never-used empty list (no videos, subscriptions, settings or removed entries) is not backed up, and starting with such a list restores from the backup in the downloads folder (same as when there is no list). A list you emptied on purpose is left alone
- A backup file damaged in the middle stopped ChiTube from starting → it is skipped · when restoring, the newest date is tried first (before: the downloads-folder copies first)
- **A folder value with a NUL character** from an imported settings backup stopped ChiTube from starting
- **One file with a broken (non-UTF-8) name** stopped the folder scan and made the status screen fail
### Fixed (security)
- **The wrong-password delay did not slow guessing**: parallel guesses let the right one through at once, and guesses sent as a cookie were not delayed at all → every attempt, right or wrong, is checked one at a time and wrong ones are answered after 1 second (logged-in browsers are not affected). The login cookie is now made with a key only the server knows (`config/auth.key`) — the old cookie could be computed from the password alone, which left a way to guess through forged cookies. Servers with a password ask you to log in once more after updating
- The diagnostics file did not hide login cookies and headers passed to ffmpeg

## v2.1.2 — 2026-12-23
Downloads videos you deleted by mistake again by itself, adds a Shorts tab to the streamer page and uploads to the calendar. Settings, videos and subscriptions carry over.
### Added
- **Deleted videos come back by themselves (whole-channel compare)**: once a day (the first audit of the day) and when you press **Audit now**, the download audit compares every video of each subscribed channel with the YouTube / Chzzk listing and queues everything your server does not have. Before, it only looked at the latest 30 and only took videos newer than the oldest one you had, so deleted older videos never came back. Videos you removed in the UI and videos caught by the subscription's title filters are not downloaded. The 30-minute subscription check and the other audits of the day still look at the latest ones only (listing whole channels often raises the risk of YouTube blocking)
- **Behaviour change — subscribing now downloads the whole channel**: even without ticking "Also download everything already uploaded", older videos arrive from the next day's audit (YouTube follows the daily limit). Ticking it just starts right away. If you had subscriptions meant for new videos only, older videos will be queued at the first audit after updating — use the subscription's title filters or take them out of the queue
- **Lost files are downloaded again**: videos and songs that are in the list but whose file is gone are queued again at the audit (before, they were only reported as "file missing" and you had to press each one). Tried even when marked "source gone". Finished live recordings cannot be recorded again, so they are only reported. If more than half of your files are missing, ChiTube assumes the disk is not mounted, downloads nothing and tells you. To delete a video on purpose, delete it in ChiTube so it is not downloaded again
- **Shorts tab on the streamer page**: Shorts used to be mixed into the Videos tab (Videos · Shorts · Live · Songs · Calendar)
- **Uploads on the calendar**: the calendar only drew live streams and recordings → each day now also shows "Videos N" for the videos, Shorts and songs uploaded that day, and clicking the day lists them under the streams. Older videos imported from the folder appear on their upload date. Same on the streamer page's Calendar tab
- **Whole releases tab**: the song finder only looked at the latest 30 releases of a channel → all of them (new albums are still opened 10 a day)
### Fixed
- **Find duplicates grouped a song with its instrumental (Inst.) version**: titles were compared with the text in brackets removed → a word for another version (instrumental, remix, acoustic, "ver.") on one side only now means a different video. Finding is also about twice as fast
- **On phones, a recording's length (2:30:33) stuck out of its calendar cell** → narrow screens show only the length in the cell (the name is in the day list), and the month summary moves to its own line

## v2.1.1 — 2026-12-23
Lets you fix the watch history by hand, and fixes problems found on a server freshly installed with 2.1.0. Settings, videos and subscriptions carry over.
### Added
- **Mark as watched · Clear watch history**: two buttons in the info box on the watch page. **Mark as watched** takes the video out of Continue watching and it starts from the beginning next time. **Clear watch history** removes both the saved position and the watched mark of that video. On the home page, the × on a **Continue watching** card clears it right there. Video files are not touched
- Watched videos carry a **Watched** tag on their card
### Fixed
- **A subscription's "Videos" (streamer page) showed only some of the videos**: videos read in from the folder, and videos of a channel you unsubscribed from and subscribed to again, were not linked to the subscription, so only the few dozen seen by recent checks appeared (on a real server: 0 of one channel's 799 videos) → they are linked to the subscription with the same channel name. This runs on every folder scan, when a subscription is added and when a backup is restored; after updating, videos already in the list are linked within the hour. If two subscriptions on the same site share a name, nothing is linked
- **Deleting the config folder and installing again left the list empty**: since 2.1.0 a copy of the list backup is also kept in `.chitube-backup/` in the download folder, but it was only used when the list was corrupt → it is now used when there is no list at all (list, subscriptions, settings, watch history and bookmarks carry over; videos downloaded after the backup are read back from the folder). Logins and saved chat and comments live only in `config/`, so it is still best to keep `config/` when updating. A list backup is now also written on shutdown, so the list continues from just before the stop (it used to be once a day)
- **Downloads started before the folder had been read**: after a fresh install, most videos that subscription checks put in the queue are already in the folder, but they were started one by one before the folder scan finished — each existing video was checked again (YouTube requests per video) and one was even downloaded again and overwritten (on a real server: a 21 GB video) → new downloads wait until the folder has been read (the queue line says so; live recording is not affected; after start-up the first scan is waited for at most 10 minutes). Once it is read, videos that are in the folder become done with that file
- **Shorts read in from the folder came in as ordinary videos** → portrait YouTube videos of three minutes or less are treated as Shorts (already imported ones are corrected too)
- **The streamer page opened on an empty tab**: a channel with only songs opened on "Videos 0" and looked empty → it opens on the first tab that has videos
- **A large library took hours to appear in the list**: once a folder scan hit its per-pass limit (300 on its own, 5,000 from the Read again button), the rest was only picked up 300 per hour → the scan now continues right away until nothing is left. This shows up after a fresh install pointed at an existing video folder (on a real server it had stopped at 5,300 of about 6,700)

## v2.1.0 — 2026-12-23
Keeps recordings from being missed or lost, fixes problems by itself, and has new screens for watching and finding what you saved. Settings, videos and subscriptions carry over.
### Added (protecting recordings)
- **See whether a recording is keeping up with real time**: the row shows "recorded length · in real time", or "N min missing" when it falls behind. The **Recording report** in the video window shows recorded / elapsed / gaps, and after the recording a bar marks where and how long each gap was (click a time to jump there). File length hides gaps, so ChiTube reads the video timestamps inside the recording file
- **The original recording is deleted only after the copy is verified**: after copying into an mp4, ChiTube checks that ① the recording was read to the end ② the new file opens ③ it is as long as what was recorded. If any check fails the recording file is kept and the video window says so (before, the file was replaced even when the copy ended early)
- **Recordings that could not be converted are retried**: when space is short or a temporary error occurs, the recording file is kept and converted later, once an hour (three tries; waiting for space does not count)
- **Free space is checked first**: the conversion needs as much room again as the recording; if there is not enough it does not start, and the log warns while still recording. Same for joining parts
- **Recover cut-off recordings · recognise videos you put in the folders**: the download folders are read every hour (and right after start), and video files that are not in the list are added — videos from another ChiTube, recordings that ended with an error but are still in the folder (they are converted too), and files for entries that were waiting or failed. A moved file only gets its path corrected. Only ChiTube-style file names, only files unchanged for two minutes, and nothing you removed from the list yourself. Run it at once with Settings → Maintenance → **Re-read folders**
- **Continuing a recording no longer waits for the save**: when a recording ends (cut off, or the stream went down and came back) the next part starts recording before the previous part is converted to mp4. Before, the conversion had to finish first, so after hours of recording several minutes of the stream were missed. A part that is only being converted does not use a recording slot, and parts are joined once the conversion is done
- **A short internet outage no longer ends the recording for good**: if ChiTube cannot check whether the stream is still live after a recording ends (internet or Chzzk down), it keeps checking (up to three hours) and continues recording once it can. Before, it gave up after about ten seconds and never recorded the rest of that stream, even when the connection came back. The same applies when the server boots before the router after a power cut, and the check continues if ChiTube itself restarts while waiting. While YouTube is blocking requests it checks only once every ten minutes
- **Gaps inside a recording are filled from the replay too** (Chzzk): a recording with more than ten seconds missing inside one file now counts as cut, so its replay is downloaded. Before, only split recordings and the 90% length rule were considered, so a recording missing several minutes still counted as complete. The replay is downloaded only when it is longer than the recording (a gap caused on the streamer's side is missing from the replay too)
- **Continuations start 30 seconds back** (Chzzk): a part recorded after an interruption starts at the oldest point the stream still offers (usually 30 seconds). If recording resumed quickly it overlaps the end of the previous part; the whole overlap is verified frame by frame in the new part, then trimmed from the previous part when the parts are merged, so a short interruption (the recorder crashed and restarted) leaves no gap (checked on real streams: 24 s and 20 s of overlap, zero gap). After longer interruptions about 20 seconds less is missing. If the overlap cannot be pinned to one place (a frozen picture), nothing is trimmed — it errs towards a repeat, never a loss. When the previous part is shorter than 40 seconds, or ChiTube restarted in between (so the overlap could not be trimmed), the continuation starts as before
- **Backup recording** (Chzzk): tick **Backup recording** on a subscription to record each of its live streams a second time, separately (the title ends with '(예비)', the ID in the file name with `-b`). It continues and merges on its own and is not counted against the recording limit, so it never pushes another stream's recording out. It uses twice the storage and bandwidth and is never deleted for you. Both recordings share one server and one connection, so a power cut or an outage hits both — what it protects against is one connection stalling or one recorder dying
- **Regular downloads give way when a recording falls behind**: no new download starts and running ones slow down until the recording has caught up
- **Test recording** (Settings → Maintenance → Checks): records a live channel for one minute, saves and verifies it — to make sure the server records properly before an important stream (the test file is deleted afterwards)
- **Title or category changes become chapters** (Chzzk): click a chapter in the video window to jump there; Plex and VLC show them too. Kept when parts are joined
### Added (new screens)
- **Home**: recording now (in real time or not, how much is captured), next broadcast, continue watching, new videos and "on this day" on one page. Five menus: Home · Videos · Subscribe · Calendar · Settings
- **Watch page**: a video opens as a page instead of a window — large player, chat and "up next" on the right, title, streamer, description and comments below. Deleting, retrying and the like are behind **Manage**
- **Stream map** (seek bar for long streams): the whole stream as one strip — a wave where chat was busiest, red hatching where the recording has gaps, boxes where the title or category changed. Click to jump there, hover to preview the scene. Speed button
- **Mini player**: leave the watch page while playing and the video keeps playing in a corner (Back · Close)
- **Streamer page**: **Show videos** on a subscription → that person's videos, live streams, songs, calendar and "source gone". Chzzk and YouTube subscriptions with the same name share one page
- **Calendar**: recordings and past live streams on the day they aired; click a day for its list. Recordings that were cut are marked in red
- **Upcoming broadcasts** (YouTube): scheduled streams and premieres of subscribed channels appear as "Next broadcast" on Home and in the calendar; 30 minutes before the start, storage and login are checked and problems show in the notice strip. Chzzk does not publish schedules, so this is YouTube only
- **Source gone**: videos whose original disappeared but that are still on your server (a filter on Videos and a tab on the streamer page)
- **Search from the address bar**: type words instead of an address to search your videos
- Every page has its own address, so **Back** works (e.g. `#/watch/12`)
### Added (finding and collecting)
- **Search down to the scene**: when your words appear in a chapter, a bookmark note, saved chat or comments, they show up as **Scenes found** above your videos; click one to play from that moment (search used to cover titles and channels only)
- **Song list** (singing streams): when a saved comment holds a fan-written timeline (three or more "time + song name" lines), the watch page shows it as a song list and the stream map marks each song with ♪. Click a time to jump to the song. Only for videos whose YouTube comments were saved
- **Bookmarks**: the **Bookmark** button on the watch page saves the current moment with a note. Shown under the video, on the stream map, and the latest ones on Home
- **Save a clip**: press **From here · To here** to download just that part as an mp4 (up to one hour · not re-encoded, so it is fast but the start may move a few seconds earlier · nothing is kept on the server)
- **Playlists**: **Add to list** adds a video, and **Add to list** next to a song adds only that song (start to end). Plays in order and moves on where each song ends
- **Collections**: put part 1 and part 2 of a concert, or a stream that ran over several days, in one collection and the other parts appear at the top of Up next
- **Watch together** (collabs): when other streams were recorded at the same time, **Watch together** plays up to four side by side, aligned by when each recording started; nudge with −1s / +1s if they drift. The calendar also shows the button on days with two or more recordings
- Lists, collections and bookmarks only point at videos; deleting them never deletes a video file
- **Search what was said + subtitles** (transcription · off by default): turn on Settings → Download → Also save → **Transcribe speech** and ChiTube turns the speech of your videos into text, used for **Speech** hits in search and a **Transcript** subtitle track on the watch page. It works through the newest videos first, one at a time, at the lowest priority, and pauses while a recording falls behind. The first time, it downloads the program (260 MB) and a model (Fast 145 MB · Accurate 480 MB) into the config folder — nothing is downloaded unless you turn it on. Measured on a laptop with 4 CPU cores: Fast runs 22× real time and Accurate 6.6× (about an hour for a six-hour stream); a server may be slower. Even Accurate gets some words wrong (treat it as a search aid)
### Added (fixing itself)
- **Automatic yt-dlp rollback**: on start ChiTube checks that it loads with the new yt-dlp; if not it goes back to the last version that worked (that version is skipped until a fixed one appears). Before, it could fail to start at all. When it starts but downloads fail, use Settings → Overview → **Go back to the previous yt-dlp** (pin) / **Unpin**
- **Freeze guard**: if ChiTube does not answer for five minutes (30 while recording) it restarts itself; downloads resume and recordings continue in a new part
- **Automatic backup of the download list**: the database (list, subscriptions, settings) is saved once a day to `config/backup/` and `.chitube-backup/` in the download folder (last 7 files). If the database is damaged on start, the newest backup is restored and the damaged file is kept — before, ChiTube would not start
- **File fingerprints** (finding silently damaged files): ChiTube fingerprints the content of each downloaded file; if a later pass finds the content changed while size and date did not, it is treated as a disk error and reported in the log and under File problems in the download audit. Files that cannot be read to the end are reported too. The file is never touched (re-downloading is up to you). Reads 10 minutes per hour at up to 30 MB/s and pauses while a recording is falling behind — a few TB take a few weeks per pass. Settings → Overview → Status shows how many files were checked
- **Summary** (Settings → Overview): yesterday's and today's recordings, downloads and problems, and what was fixed automatically in the last 7 days
### Added (collecting)
- **Songs in their own folder**: turn on **Songs** for a YouTube subscription and that artist's songs are downloaded to the songs folder (default `Music/<artist>/`) — ① the channel's "Releases" tab ② song videos on the channel (cover / MV … in the title, 1–15 min) ③ songs the artist took part in on other channels (searched by name; only verified channels or ones you subscribe to, and only if YouTube's category is Music). Searched once a day. Filter with **Songs** above the downloaded videos
### Fixed
- **Joining parts accepted a result up to 5% short**: the parts are deleted afterwards, so a six-hour stream could lose 18 minutes unnoticed → at most 3 seconds per part
- **Recording length was measured before the mp4 copy**: a copy that was cut short still counted as "the whole stream was recorded", so the replay could be skipped → measured on the saved file
- When stopping a recording, 'q' is written only if the program's standard input is a pipe (opening a regular file for writing would empty it)
- **Recordings kept after a cut had no streamer name**: the details were written only when a recording finished, so the card just said 'Chzzk' → written when the recording starts
- The log said 'stream ended' when the stream state could not be checked → logged as cut off
- **Audio-only recordings could not be converted to mp4**: the conversion failed for lack of a video stream and the recording stayed flagged
- One broken line in a chat file made the whole chat of that broadcast fail to open → only that line is skipped
- **If ChiTube restarted while a cut recording was being converted**, that recording dropped out of the list (the file stayed in the folder) and the same stream was recorded again from scratch → the file path is stored before converting
- The error a switched-off router causes (No route to host) was not treated as temporary, so the download stayed failed instead of being retried shortly after
- The audit wrote back the whole video record it had read at the start, which could overwrite changes made meanwhile → only the changed fields are written
### Changed
- YouTube **scheduled streams and premieres** are no longer added to the list before they start (before, each check added them, failed to download them and removed them again)
- **Show videos** on a subscription opens the streamer page instead of filtering the Videos page
- **The download audit no longer holds up subscription checks**: it runs on its own, and only files downloaded in the last 30 days are opened one by one (older files are checked for existence and size). Before, subscription checks stood still during the audit (26 minutes for 6,000 videos), so a YouTube stream starting then was noticed late
- On start, file ownership of the download folder is fixed only when the top folder's owner differs, not for every file every time (tens of thousands of files delayed the start)
- In the calendar and "on this day", recordings made by ChiTube are dated by when the recording started (a YouTube stream that began after midnight no longer lands on the day before)
- Settings → Overview shows one line when no password is set
- Release files are **Linux and Windows only** (on Synology or Portainer take the Linux one and follow `docs/install/`)
- Tests are `test_main.py`, `test_210.py` and `test_live.py` (run separately, the same way). `test_live.py` starts a fake stream and a file server inside the container and runs a recording and a download end to end with the real yt-dlp and ffmpeg (no internet, about two minutes)
- The video window remembers where you stopped and **continues from there** next time (a video watched to the end starts over)

## v2.0.2 — 2026-12-21
Fixes live recordings that were cut short or ended with an error when the stream ended. **Update if you record live streams.** Settings, videos and subscriptions carry over.
### Fixed (live recording)
- **When a stream ended, hours of recording could be left with only the first ~20 minutes and no error, or a large recording ended with a "Starting second pass" error**: while the finished file was being converted to mp4, the stall check took that for a stalled recording and stopped the converting program instead of the recorder (more likely on servers with slow disks) → only the recording program is stopped, and the stall check stops once the recording has ended
- **A fully recorded stream could end as "Error" with its file cut off from the list**: after recording, the file was rewritten to mp4 twice (once by yt-dlp, once by ChiTube); if the first step failed, hours of recording were left as an error card with the file only in the folder → the first step is removed. Saving a large recording also takes about half as long
- **"Download again" on the error card of a Chzzk stream that had ended recorded whatever stream was live now, under the old title** → it records again only if the same stream (same stream number or start time) is still on; otherwise it tells you to use the replay address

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
A big cleanup: the UI was rebuilt from scratch and the compression/encoding features, which failed too often, were removed. Downloaded videos, subscriptions and logins carry over.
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
