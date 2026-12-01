# Morgue

A local reference board for videos and photos. A morgue is the archive a newspaper keeps its clippings in. This one keeps the films and pictures you want to come back to before a shoot or an edit.

It runs on your Mac. Files stay on your disk or on an external drive. There is no account and nothing is uploaded.

![Morgue: the wall view with the filter rail on the left](docs/hero.jpg)

<sub>The films and photos in this picture are generated stand-ins, not real references.</sub>

## What it does

- **Wall, stacks, colour.** Three ways through the library: everything newest first, piles by category, format, mood, collection, creator or month, and a chart that places every reference by its main colours.
- **Every film taken apart.** Cuts are detected, one keyframe per shot is kept, and a strip under the player shows the colour of the film through time with every cut marked. Click the strip or a keyframe to jump there.
- **Search that finds things a year later.** Title, category, tags, keywords in two languages, colours, shot notes and descriptions are all searched. `-word` excludes. Every filter is one click in the left rail.
- **Filed by Claude.** With the included skill, Claude looks at the keyframes and writes category, tags, a short description and a note on what is worth stealing. You say "add this to Morgue".
- **Local or external drive.** Index, posters and keyframes always stay on the Mac. The heavy originals can live on an SSD. When it is unplugged you can still browse and search.

## Install

**The app.** Download `Morgue-<version>-mac.zip` from [Releases](https://github.com/fabi-wi/morgue/releases), unzip it and move Morgue to Applications. The download is built for Apple Silicon Macs (macOS 12.3 or later). On an Intel Mac, build it yourself, see below. The app is not notarised by Apple, so the first start needs a right-click on the app and "Open". If macOS still refuses, run `xattr -dr com.apple.quarantine /Applications/Morgue.app` once.

On first start Morgue creates `~/Movies/Morgue` with the library, an inbox and the tool. File, Choose Library Folder moves it elsewhere.

**ffmpeg** is needed for filing: `brew install ffmpeg`.

**The Claude skill** (optional, needs Claude Code):

```
/plugin marketplace add fabi-wi/morgue
/plugin install morgue@morgue
```

Then drop a file into `~/Movies/Morgue/inbox` and say "add what is in the Morgue inbox".

## Filing without Claude

```
cd ~/Movies/Morgue
python3 tools/morgue.py add ~/Downloads/some-film.mp4 --url https://example.com/source
```

That stores the original and computes keyframes, cuts, palette and colour strip. Category, tags and description stay empty until you merge them in with `python3 tools/morgue.py annotate <id> analysis.json`. The fields are described in [`plugin/skills/morgue/SKILL.md`](plugin/skills/morgue/SKILL.md).

Other commands: `list`, `taxonomy`, `check`, `refresh`, `move`, `set-ssd`, `remove`. Run `python3 tools/morgue.py --help`.

## In a browser instead

`~/Movies/Morgue/Morgue.html` is the same app as one file. Open it in Chrome. No server needed.

## Keys

`/` search, `1` `2` `3` switch views. In a reference: arrow keys for previous and next, `,` and `.` step through shots, space plays, Esc closes.

## Build it yourself

Needs the Xcode command line tools and python3.

```
macos/build.sh            # dist/Morgue.app and dist/Morgue.html
macos/build.sh install    # also copies the app to /Applications
macos/build.sh zip        # also makes the zip for a release
```

Layout:

```
app/        the interface (one HTML file, fonts are embedded at build time)
macos/      the Mac wrapper: a window around the interface, about 250 lines of Swift
tools/      morgue.py, the library tool (python3 standard library + ffmpeg)
plugin/     the Claude skill
```

## A note on what you file

Morgue is for your own reference. The films and photos you keep in it belong to the people who made them. Do not publish your library.

## Credits

Morgue started as a rebuild of the photo timeline app by Simon Rosbach, and its look, the stacks and the colour chart come from there. See [CREDITS.md](CREDITS.md).

MIT licence.
