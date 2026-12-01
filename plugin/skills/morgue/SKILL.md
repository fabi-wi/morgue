---
name: morgue
description: File a video or photo into Morgue, the local reference board, and keep the library in order. Stores the original, cuts keyframes, looks at them and writes category, tags, keywords and a short description. Use when the user says "add this to Morgue", "file this reference", drops something into the Morgue inbox, or asks to retag, move, remove or find references.
---

# Morgue: how references get filed

Morgue is a local reference board for videos and photos that the user did not make themselves. It is a folder on their Mac plus an app that shows it. The user adds to it by saying something like "add this video to Morgue". This file describes what to do then.

## What Morgue is

A folder, by default `~/Movies/Morgue`. Nothing is online, there is no login.

```
Morgue/
  Morgue.html            the app as one file, for a browser. The Mac app shows the same thing
  config.json            where originals on an external drive live (optional)
  inbox/                 the user drops files here for filing
  library/
    index.js             generated, read by the app. Never edit by hand
    items/m0001.json     one record per reference, the source of truth
    thumbs/m0001.jpg     poster
    frames/m0001/        keyframes 01.jpg ... and sheet.jpg (contact sheet)
    media/               originals stored on the Mac
  tools/
    morgue.py            the library tool (python3 standard library + ffmpeg)
    HOW-TO-ADD.md        this text
```

Index, posters and keyframes always stay on the Mac, so search and browsing work without the external drive. Only the heavy originals can live there (`--ssd`, or `move`).

You need a shell that can reach the folder. In Claude Code on the Mac that is the normal shell. In a cloud session the folder has to be connected first; if it is not, ask the user to connect it. If the folder is not at `~/Movies/Morgue`, ask where it is. The Mac app (File, Show Library in Finder) shows it.

## Filing a reference

1. **Get the file.**
   - Attached to the chat, or a path the user gives: use it from there.
   - In `Morgue/inbox/`: use it with `--move`.
   - Only a link: keep the link as `--url` in any case. Download it only when the user asked for the file to be stored and a tool for it is at hand (`yt-dlp`). If that is not available or fails, do not hunt for workarounds: ask the user to save the file into `inbox/`, or file it link-only from a screenshot (`--link-only`).
   - Fetch the source page when there is a link, or search the title when there is none, for creator, client and year. Leave those empty when they are not stated. Never guess them, a logo on a car is not a client.

2. **Check what is already in use**, so categories and tags stay consistent:
   `python3 tools/morgue.py taxonomy`

3. **Take it in.** Run inside the Morgue folder:
   `python3 tools/morgue.py add <file> [--url <link>] [--move] [--ssd]`
   This stores the original, detects cuts, pulls keyframes (one per shot, long takes more, up to 24, 36 or 48 depending on length, spread evenly over the running time), builds poster, contact sheet, palette with an accent colour, colour strip, and prints JSON. ffmpeg is required: `which ffmpeg`, otherwise `brew install ffmpeg` or `pip install imageio-ffmpeg`. An eight-minute film takes about half a minute.
   If ffmpeg cannot be had where the folder is, do the step elsewhere: copy `tools/morgue.py`, `library/items/` and the file, run `add --root <copy> --no-store`, bring the new `items/`, `thumbs/`, `frames/` files back, move the original into `library/media/` under the file name the tool printed, then run `index` in the real folder.

4. **Look at it.** Open the image named in `look_at` (the contact sheet, frames in reading order, numbered from 1). Open single frames from `library/frames/<id>/` when the sheet is too small to judge. The tool's numbers (shots, average shot length, colours, tone) come for free, do not repeat them as tags. If the poster is a poor frame (a title card, a black frame, something untypical), fix it with `refresh <id> --poster <seconds>`.

5. **Write the analysis** as JSON and merge it:
   `python3 tools/morgue.py annotate <id> analysis.json`

6. **Verify** with `python3 tools/morgue.py check`, then tell the user in one or two lines what was filed (number, title, category). The Mac app reloads by itself, a browser tab needs a reload.

## The analysis

```json
{
  "title": "Short and specific, how the user would refer to it",
  "category": "Fashion film",
  "format": "reel 9:16",
  "creator": "", "client": "", "year": null,
  "source": {"url": "", "platform": "", "handle": ""},
  "summary": "Two or three sentences: what it is and what happens.",
  "why": "One or two sentences on what is worth stealing for a shoot or an edit.",
  "tags": {
    "subject": [], "setting": [], "mood": [], "light": [], "grade": [],
    "camera": [], "edit": [], "type": [], "sound": [], "use": []
  },
  "keywords": [],
  "collections": [],
  "frame_notes": {"1": "what this shot does", "4": "..."}
}
```

- **category**: exactly one genre label, sentence case. Reuse an existing one before inventing a new one. Examples: Fashion film, Ski film, Mountain film, Nature documentary, Commercial, Automotive, Brand film, Recruiting video, Event recap, Music video, Social reel, Fashion photo, Nature photo, Portrait, Interface demo, Title design.
- **format**: what kind of piece and shape, e.g. `reel 9:16`, `spot 16:9`, `short doc 16:9`, `film still 16:9`, `photo series`.
- **tags**: lowercase English, two to six per group, concrete words someone would type into search.
  - subject: who or what is in it. setting: where. mood: how it feels.
  - light: quality and source of light. grade: the look of the colour (the tool already files plain colour names).
  - camera: shot sizes, movement, lens feel. edit: pacing, transitions, structure.
  - type: titles, typography, graphics. sound: only what is known, see below.
  - use: what the user could lift from it (`opening shot`, `product reveal`, `interview setup`).
- **keywords**: synonyms, and the main terms in the user's own language if that is not English, so search finds it either way. Think of five ways the user might look for this in a year.
- **collections**: only when the user names a project or board.
- **frame_notes**: one line for the shots that matter, keyed by frame number.
- **sound**: you see frames and do not hear the audio. Fill `sound` only from what the user says or what is visible (subtitles, lip sync, a musician on screen). Otherwise leave it empty.

Describe what is visible. Do not identify private people from their faces; a name comes from the source page, a caption or the user.

## Other things the user may ask

| Request | Command |
|---|---|
| "Move 12 to the SSD" / "bring it back" | `morgue.py move m0012 --to ssd` / `--to local` |
| "My SSD is /Volumes/X" | `morgue.py set-ssd /Volumes/X/Morgue/media` |
| "Retag 7", "put 3, 8, 9 in a collection for project Y" | `annotate` again. It adds; `--replace` swaps tags and keywords |
| "More frames for 4", "different poster for 9" | `morgue.py refresh m0004 --frames 60`, `morgue.py refresh m0009 --poster 12.5`. Shot notes stay with their shot |
| Cuts look wrong (too many, too few) | `morgue.py refresh <id> --scene 0.35` (higher finds fewer) |
| "Remove 15" | `morgue.py remove m0015` (parks the files in `_removed/`, nothing is deleted) |
| "Find references for a moody ski spot" | read `library/index.js`, answer with numbers and titles |
| "What is in there?" | `morgue.py list`, `morgue.py taxonomy` |

The tool never deletes. It parks files in `_removed/` or `_to_delete/` and the user empties those.
