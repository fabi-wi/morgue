#!/usr/bin/env python3
"""
morgue.py - library tool for Morgue, the local reference board.

Needs: python3 (standard library only) and an ffmpeg binary.

  add <file>        take a video or image into the library: store the original,
                    cut keyframes, poster, contact sheet, colour palette,
                    colour barcode and cut rhythm. Prints JSON for the next step.
  annotate <id> <analysis.json | ->
                    merge the written analysis (title, category, tags ...) into
                    the item and rebuild the index.
  refresh <id>      cut keyframes, poster, palette and colour strip again
                    (--frames N for more or fewer, --poster SECONDS, --scene X)
  index             rebuild library/index.js from library/items/*.json
  taxonomy          print the categories and tags already in use, with counts
  list              one line per item
  check             report missing files and items that still lack an analysis
  move <id> --to ssd|local
  set-ssd <folder>  where originals on the external drive live
  remove <id>       take an item out of the library (moved to _removed/, not deleted)

The library folder is the parent of this tools/ folder unless --root is given.
"""
import argparse
import datetime
import json
import math
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path
from urllib.parse import urlparse

IMAGE_EXT = {"jpg", "jpeg", "png", "webp", "heic", "heif", "avif", "tif", "tiff", "bmp", "gif"}
TAG_GROUPS = ["subject", "setting", "mood", "light", "grade", "camera", "edit", "type", "sound", "use"]
MAX_FRAMES = 24
MIN_FRAMES = 6
MARKER = "_morgue.png"
PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c6360000002000001e221bc330000000049454e44ae426082"
)

ROOT = Path(__file__).resolve().parent.parent


# ------------------------------------------------------------------ paths
def lib():
    return ROOT / "library"


def ensure_dirs():
    for d in ("items", "thumbs", "frames", "media"):
        (lib() / d).mkdir(parents=True, exist_ok=True)
    (ROOT / "inbox").mkdir(exist_ok=True)


def load_config():
    p = ROOT / "config.json"
    if p.exists():
        return json.loads(p.read_text("utf-8"))
    return {"ssd_media": ""}


def save_config(cfg):
    (ROOT / "config.json").write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", "utf-8")


def media_dir(location, cfg=None):
    if location == "ssd":
        cfg = cfg or load_config()
        if not cfg.get("ssd_media"):
            die("No SSD folder set. Run: morgue.py set-ssd /Volumes/<drive>/Morgue/media")
        return Path(cfg["ssd_media"])
    return lib() / "media"


def die(msg):
    print("morgue: " + msg, file=sys.stderr)
    sys.exit(1)


# ------------------------------------------------------------------ ffmpeg
_FFMPEG = None


def ffmpeg():
    global _FFMPEG
    if _FFMPEG:
        return _FFMPEG
    cand = [shutil.which("ffmpeg"), "/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg"]
    for c in cand:
        if c and os.path.exists(c):
            _FFMPEG = c
            return c
    try:
        import imageio_ffmpeg  # pip install imageio-ffmpeg

        _FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
        return _FFMPEG
    except Exception:
        die("ffmpeg not found. Install it (brew install ffmpeg) or: pip install imageio-ffmpeg")


def run(args, binary=False):
    p = subprocess.run([ffmpeg(), "-hide_banner", "-nostdin"] + args, capture_output=True)
    err = p.stderr.decode("utf-8", "replace")
    return (p.stdout if binary else p.stdout.decode("utf-8", "replace")), err, p.returncode


def probe(path):
    _, err, _ = run(["-i", str(path)])
    info = {"w": 0, "h": 0, "duration": 0.0, "fps": 0.0, "audio": False, "vcodec": "", "rotate": 0}
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", err)
    if m:
        info["duration"] = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
    for line in err.splitlines():
        if "Video:" in line and not info["w"]:
            m = re.search(r"Video:\s*(\w+)", line)
            info["vcodec"] = m[1] if m else ""
            m = re.search(r"[,\s](\d{2,5})x(\d{2,5})[\s,\[]", line + " ")
            if m:
                info["w"], info["h"] = int(m[1]), int(m[2])
            m = re.search(r"([\d.]+)\s*fps", line)
            if m:
                info["fps"] = float(m[1])
        if "Audio:" in line:
            info["audio"] = True
        m = re.search(r"rotation of (-?[\d.]+) degrees", line) or re.search(r"rotate\s*:\s*(-?\d+)", line)
        if m:
            info["rotate"] = int(abs(float(m[1]))) % 360
    if not info["w"]:
        die("ffmpeg could not read " + str(path))
    return info


def raw_rgb(args, w, h):
    """Run ffmpeg and return a list of frames, each a list of (r,g,b)."""
    out, _, _ = run(args + ["-f", "rawvideo", "-pix_fmt", "rgb24", "-"], binary=True)
    n = w * h * 3
    frames = []
    for i in range(0, len(out) - n + 1, n):
        chunk = out[i : i + n]
        frames.append([(chunk[j], chunk[j + 1], chunk[j + 2]) for j in range(0, n, 3)])
    return frames


# ------------------------------------------------------------------ colour
def hexof(c):
    return "#%02x%02x%02x" % tuple(int(round(max(0, min(255, v)))) for v in c)


def hsl(c):
    r, g, b = [v / 255 for v in c]
    mx, mn = max(r, g, b), min(r, g, b)
    l = (mx + mn) / 2
    if mx == mn:
        return 0.0, 0.0, l
    d = mx - mn
    s = d / (2 - mx - mn) if l > 0.5 else d / (mx + mn)
    if mx == r:
        h = ((g - b) / d) % 6
    elif mx == g:
        h = (b - r) / d + 2
    else:
        h = (r - g) / d + 4
    return h * 60, s, l


def chroma(c):
    return (max(c) - min(c)) / 255.0


def colour_name(c):
    h, _, l = hsl(c)
    ch = chroma(c)
    if l < 0.09:
        return "black"
    if ch < 0.09:
        return "black" if l < 0.16 else "white" if l > 0.84 else "grey"
    if h < 15 or h >= 345:
        return "red" if ch > 0.35 else "brown" if l < 0.55 else "pink"
    if h < 45:
        if l > 0.72 and ch < 0.3:
            return "beige"
        return "brown" if (l < 0.36 or ch < 0.3) else "orange"
    if h < 68:
        if l > 0.7 and ch < 0.3:
            return "beige"
        return "olive" if l < 0.4 else "yellow"
    if h < 160:
        return "green"
    if h < 195:
        return "teal"
    if h < 255:
        return "blue"
    if h < 290:
        return "purple"
    return "pink"


def median_cut(pixels, n=6):
    boxes = [pixels]

    def span(b, ch):
        vals = [p[ch] for p in b]
        return max(vals) - min(vals)

    while len(boxes) < n:
        bi, best = -1, -1.0
        for i, b in enumerate(boxes):
            if len(b) < 2:
                continue
            score = max(span(b, 0), span(b, 1), span(b, 2)) * math.sqrt(len(b))
            if score > best:
                best, bi = score, i
        if bi < 0:
            break
        b = boxes.pop(bi)
        ch = max(range(3), key=lambda c: span(b, c))
        b.sort(key=lambda p: p[ch])
        m = len(b) // 2
        boxes += [b[:m], b[m:]]
    cents = [[sum(p[c] for p in b) / len(b) for c in range(3)] for b in boxes if b]
    allpx = [p for b in boxes for p in b]
    counts = [0] * len(cents)
    for _ in range(4):
        sums = [[0.0, 0.0, 0.0] for _ in cents]
        counts = [0] * len(cents)
        for p in allpx:
            bi, bd = 0, 1e12
            for i, c in enumerate(cents):
                d = (p[0] - c[0]) ** 2 + (p[1] - c[1]) ** 2 + (p[2] - c[2]) ** 2
                if d < bd:
                    bd, bi = d, i
            counts[bi] += 1
            sm = sums[bi]
            sm[0] += p[0]; sm[1] += p[1]; sm[2] += p[2]
        cents = [[sums[i][c] / counts[i] for c in range(3)] if counts[i] else cents[i] for i in range(len(cents))]
    total = float(sum(counts)) or 1.0
    out = [[cents[i], counts[i] / total] for i in range(len(cents)) if counts[i]]
    # merge near-identical colours
    merged = []
    for avg, share in sorted(out, key=lambda x: -x[1]):
        for m in merged:
            if sum((m[0][c] - avg[c]) ** 2 for c in range(3)) < 26 ** 2:
                t = m[1] + share
                m[0] = [(m[0][c] * m[1] + avg[c] * share) / t for c in range(3)]
                m[1] = t
                break
        else:
            merged.append([avg, share])
    merged.sort(key=lambda x: -x[1])
    return merged


def analyse_colour(pixels):
    if len(pixels) > 16000:
        step = len(pixels) // 16000 + 1
        pixels = pixels[::step]
    pal = median_cut(list(pixels), 7)
    palette = [{"hex": hexof(c), "share": round(s, 3)} for c, s in pal]
    # dominant: the most present colour that actually has colour in it
    best, bestscore = pal[0][0], -1
    for c, s in pal:
        l = hsl(c)[2]
        w = s * (0.3 + chroma(c) * 2.2)
        if l < 0.07 or l > 0.95:
            w *= 0.15
        if w > bestscore:
            best, bestscore = c, w
    names = []
    for c, s in pal:
        if s >= 0.07:
            nm = colour_name(c)
            if nm not in names:
                names.append(nm)
    # accent: a saturated colour that covers little area but carries the picture (a jacket, a light)
    strong = [(int(hsl(p)[0] // 10) % 36, p) for p in pixels if chroma(p) > 0.38 and 0.18 < hsl(p)[2] < 0.85]
    if len(strong) >= max(10, 0.006 * len(pixels)):
        counts = [0] * 36
        for k, _ in strong:
            counts[k] += 1
        start = max(range(36), key=lambda i: sum(counts[(i + j) % 36] for j in range(5)))  # densest 50 degrees of hue
        window = {(start + j) % 36 for j in range(5)}
        grp = [p for k, p in strong if k in window]
        avg = [sum(p[c] for p in grp) / len(grp) for c in range(3)]
        if len(grp) >= 0.006 * len(pixels) and all(sum((avg[c] - q[c]) ** 2 for c in range(3)) > 45 ** 2 for q, _ in pal):
            palette.append({"hex": hexof(avg), "share": round(len(grp) / len(pixels), 3), "accent": True})
            nm = colour_name(avg)
            if nm not in names:
                names.append(nm)
    ml = sum(hsl(c)[2] * s for c, s in pal)
    ms = sum(chroma(c) * s for c, s in pal)
    tone = ["dark" if ml < 0.3 else "bright" if ml > 0.64 else "midtone"]
    if ms < 0.045:
        tone.append("black and white")
    else:
        tone.append("muted" if ms < 0.2 else "saturated" if ms > 0.42 else "natural")
        warm = sum(s * chroma(c) for c, s in pal if hsl(c)[0] < 75 or hsl(c)[0] > 320)
        cool = sum(s * chroma(c) for c, s in pal if 150 < hsl(c)[0] < 280)
        if warm > cool * 1.4:
            tone.append("warm")
        elif cool > warm * 1.4:
            tone.append("cool")
    return palette, hexof(best), names, tone


# ------------------------------------------------------------------ helpers
def slug(s, n=48):
    s = s.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()
    return s[:n].strip("-") or "untitled"


def aspect_label(w, h):
    r = w / h
    for name, v in (("9:16", 9 / 16), ("4:5", 0.8), ("1:1", 1), ("4:3", 4 / 3), ("3:2", 1.5), ("16:9", 16 / 9),
                    ("1.85:1", 1.85), ("2:1", 2.0), ("2.39:1", 2.39), ("3:4", 0.75), ("2:3", 2 / 3)):
        if abs(r - v) / v < 0.035:
            return name
    return "%.2f:1" % r


def length_label(d):
    if d < 20:
        return "under 20 s"
    if d < 60:
        return "under 1 min"
    if d < 180:
        return "1 to 3 min"
    if d < 600:
        return "3 to 10 min"
    return "over 10 min"


def platform_of(url):
    host = urlparse(url).netloc.lower().replace("www.", "")
    for key, name in (("instagram", "Instagram"), ("youtu", "YouTube"), ("vimeo", "Vimeo"), ("tiktok", "TikTok"),
                      ("pinterest", "Pinterest"), ("behance", "Behance"), ("are.na", "Are.na"),
                      ("x.com", "X"), ("twitter", "X"), ("linkedin", "LinkedIn"), ("facebook", "Facebook")):
        if key in host:
            return name
    return host


def items():
    out = []
    for p in sorted((lib() / "items").glob("*.json")):
        out.append(json.loads(p.read_text("utf-8")))
    return out


def load_item(item_id):
    p = lib() / "items" / (item_id + ".json")
    if not p.exists():
        # allow "42" or "0042"
        if item_id.isdigit():
            p = lib() / "items" / ("m%04d.json" % int(item_id))
    if not p.exists():
        die("no item " + item_id)
    return json.loads(p.read_text("utf-8"))


def save_item(it):
    (lib() / "items" / (it["id"] + ".json")).write_text(json.dumps(it, indent=1, ensure_ascii=False) + "\n", "utf-8")


def tc(t):
    return "%d:%02d" % (int(t) // 60, int(t) % 60)


# ------------------------------------------------------------------ add
def pick_times(cuts, dur, maxf):
    """Keyframe times: the middle of each shot, long shots sampled more than once,
    then thinned so the frames spread evenly over the running time."""
    edges = [0.0] + cuts + [dur]
    spacing = dur / maxf
    cand = []
    for i in range(len(edges) - 1):
        a, b = edges[i], edges[i + 1]
        k = max(1, int(round((b - a) / max(spacing * 1.5, 8.0))))  # only long takes get more than one frame
        cand += [a + (b - a) * (j + 0.5) / k for j in range(k)]
    cand.sort()
    if len(cand) > maxf:
        picked, used = [], set()
        for i in range(maxf):
            target = dur * (i + 0.5) / maxf
            j = min((j for j in range(len(cand)) if j not in used), key=lambda j: abs(cand[j] - target))
            used.add(j)
            picked.append(cand[j])
        cand = sorted(picked)
    if len(cand) < MIN_FRAMES:
        cand = sorted(cand + [dur * (i + 0.5) / MIN_FRAMES for i in range(MIN_FRAMES)])
    times = []
    for t in cand:
        if not times or t - times[-1] > min(0.4, dur / 12):
            times.append(round(t, 2))
    return times


def find_cuts(sc, dur, strong=0.28, barcode=None):
    """Cuts from per-frame change scores. The score is an absolute difference, so cuts
    in dark footage score low. A frame therefore also counts as a cut when its score,
    measured against how bright the picture is at that moment, is high and it clearly
    stands out from the second around it."""
    luma = []
    for hx in barcode or []:
        r, g, b = int(hx[1:3], 16), int(hx[3:5], 16), int(hx[5:7], 16)
        luma.append((0.3 * r + 0.59 * g + 0.11 * b) / 255.0)
    cuts = []
    vals = [v for _, v in sc]
    for i, (t, v) in enumerate(sc):
        if t <= 0.25 or t >= dur - 0.2:
            continue
        if v < max(vals[max(0, i - 3): i + 4]):
            continue  # not the peak of its neighbourhood
        ok = v >= strong
        if not ok and luma and v >= 0.04:
            k = min(len(luma) - 1, int(t / dur * len(luma)))
            lo = min(luma[max(0, k - 1): k + 2])
            near = sorted(vals[max(0, i - 12): i] + vals[i + 1: i + 13])
            med = near[len(near) // 2] if near else 0.0
            ok = v / max(lo, 0.08) >= 0.42 and v >= med * 4 + 0.03
        if ok and (not cuts or t - cuts[-1] > 0.3):
            cuts.append(round(t, 2))
    return cuts


def derive(src, iid, kind, scene="0.28", poster=None, nframes=None):
    """Everything that is computed from the picture itself."""
    info = probe(src)
    fdir = lib() / "frames" / iid
    fdir.mkdir(parents=True, exist_ok=True)
    thumb = lib() / "thumbs" / (iid + ".jpg")
    frames, cuts, barcode, pixels = [], [], [], []
    dur = info["duration"] if kind == "video" else 0.0

    if kind == "video":
        # 1) one decode for both: the cuts, and the average colour through time (the barcode)
        n = 120
        rate = min(12.0, n / max(dur, 0.5))
        graph = ("[0:v]fps=12,scale=320:-2,split[a][b];"
                 "[a]select='gte(scene,0)',metadata=print[s];"
                 "[b]fps=%.5f,scale=1:1:flags=area[c]" % rate)
        out, err, _ = run(["-i", str(src), "-an", "-filter_complex", graph,
                           "-map", "[s]", "-f", "null", os.devnull,
                           "-map", "[c]", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], binary=True)
        barcode = [hexof((out[i], out[i + 1], out[i + 2])) for i in range(0, len(out) - 2, 3)][: n + 8]
        sc = [(float(t), float(v)) for t, v in
              re.findall(r"pts_time:([\d.]+)\s*\n[^\n]*lavfi\.scene_score=([\d.]+)", err)]
        cuts = find_cuts(sc, dur, float(scene), barcode)
        # 2) keyframes. Longer films get more of them
        maxf = nframes or (MAX_FRAMES if dur < 120 else 36 if dur < 360 else 48)
        times = pick_times(cuts, dur, maxf)
        old = sorted(fdir.glob("[0-9][0-9].jpg"))
        for i, t in enumerate(times, 1):
            out = fdir / ("%02d.jpg" % i)
            run(["-ss", "%.2f" % t, "-i", str(src), "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "4", "-y", str(out)])
            if out.exists():
                frames.append({"t": t, "file": "frames/%s/%02d.jpg" % (iid, i), "note": ""})
        if not frames:
            die("could not cut frames from " + str(src))
        stale = [p for p in old if int(p.stem) > len(times)]  # left over from an earlier, longer set
        if stale:
            hold = ROOT / "_removed" / (iid + "-old-frames")
            hold.mkdir(parents=True, exist_ok=True)
            for p in stale:
                p.rename(hold / p.name)
        # 3) pixels of every keyframe -> palette and poster choice
        per = raw_rgb(["-start_number", "1", "-i", str(fdir / "%02d.jpg"), "-vf", "scale=48:48"], 48, 48)
        best_i, best_v = 0, -1.0
        for i, px in enumerate(per):
            pixels += px
            lum = [0.3 * p[0] + 0.59 * p[1] + 0.11 * p[2] for p in px]
            mean = sum(lum) / len(lum)
            var = sum((v - mean) ** 2 for v in lum) / len(lum)
            sat = sum(max(p) - min(p) for p in px) / len(px)
            score = var + sat * 12
            if score > best_v:
                best_v, best_i = score, i
        poster_t = frames[min(best_i, len(frames) - 1)]["t"] if poster is None else poster
        run(["-ss", "%.2f" % poster_t, "-i", str(src), "-frames:v", "1", "-vf",
             "scale='min(800,iw)':-2", "-q:v", "3", "-y", str(thumb)])
        # 4) contact sheet, for reading the film at a glance (left to right, top to bottom)
        ncol = 8 if len(frames) > 30 else 6 if len(frames) > 12 else 4 if len(frames) > 6 else 3
        nrow = math.ceil(len(frames) / ncol)
        run(["-start_number", "1", "-i", str(fdir / "%02d.jpg"), "-vf",
             "scale=%d:-2,tile=%dx%d:padding=6:margin=6:color=white" % (300 if ncol == 8 else 360, ncol, nrow),
             "-frames:v", "1", "-q:v", "4", "-y", str(fdir / "sheet.jpg")])
    else:
        run(["-i", str(src), "-frames:v", "1", "-vf", "scale='min(1000,iw)':-2", "-q:v", "3", "-y", str(thumb)])
        if not thumb.exists():
            die("could not read image " + str(src))
        per = raw_rgb(["-i", str(thumb), "-vf", "scale=96:96"], 96, 96)
        pixels = per[0] if per else [(128, 128, 128)]

    tinfo = probe(thumb)
    w, h = info["w"], info["h"]
    if (tinfo["w"] > tinfo["h"]) != (w > h) and w != h:
        w, h = h, w  # rotated by metadata
    palette, dominant, names, tone = analyse_colour(pixels)
    shots = len(cuts) + 1 if kind == "video" else 0
    return {
        "thumb": "thumbs/%s.jpg" % iid, "thumb_w": tinfo["w"], "thumb_h": tinfo["h"],
        "frames": frames, "cuts": cuts, "shots": shots,
        "asl": round(dur / shots, 2) if shots else 0, "barcode": barcode,
        "palette": palette, "dominant": dominant,
        "auto": {"colours": names, "tone": tone,
                 "orientation": "vertical" if h > w * 1.1 else "horizontal" if w > h * 1.1 else "square",
                 "aspect": aspect_label(w, h), "length": length_label(dur) if kind == "video" else ""},
    }, info, w, h, dur


def report(it, stored=""):
    fdir = lib() / "frames" / it["id"]
    print(json.dumps({
        "id": it["id"], "kind": it["kind"], "stored": stored,
        "look_at": str(fdir / "sheet.jpg") if it["kind"] == "video" else str(lib() / it["thumb"]),
        "frames": [{"i": i + 1, "t": tc(f["t"])} for i, f in enumerate(it["frames"])],
        "duration": it["media"]["duration"], "size": "%dx%d" % (it["media"]["w"], it["media"]["h"]),
        "aspect": it["auto"]["aspect"], "shots": it["shots"], "average_shot_length": it["asl"],
        "audio": it["media"]["audio"], "colours": it["auto"]["colours"], "tone": it["auto"]["tone"],
        "next": "Look at the sheet, write the analysis, then: morgue.py annotate %s analysis.json" % it["id"],
    }, indent=1))


def cmd_add(a):
    ensure_dirs()
    src = Path(a.file).expanduser()
    if not src.exists():
        die("file not found: " + str(src))
    cfg = load_config()
    ext = src.suffix.lower().lstrip(".")
    kind = "link" if a.link_only else ("image" if ext in IMAGE_EXT else "video")
    if kind == "link" and ext not in IMAGE_EXT:
        die("--link-only takes a screenshot or poster image")
    location = "none" if a.link_only else ("ssd" if a.ssd else "local")
    no = max([it["no"] for it in items()] + [0]) + 1
    iid = "m%04d" % no
    d, info, w, h, dur = derive(src, iid, "image" if kind == "link" else kind, a.scene, a.poster, a.frames)

    mfile, stored = "", ""
    if location != "none":
        mfile = "%04d-%s.%s" % (no, slug(src.stem, 40), ext)
        if a.no_store:
            stored = "NOT STORED, put the original at media/" + mfile
        else:
            mdir = media_dir(location, cfg)
            mdir.mkdir(parents=True, exist_ok=True)
            dst = mdir / mfile
            if a.move:
                try:
                    shutil.move(str(src), str(dst))
                except PermissionError:
                    pass  # copied, but the source could not be removed
                if not dst.exists():
                    shutil.copy2(str(src), str(dst))
            else:
                shutil.copy2(str(src), str(dst))
            try:
                os.chmod(str(dst), 0o644)
            except OSError:
                pass
            if location == "ssd":
                (mdir / MARKER).write_bytes(PNG_1PX)
            stored = str(dst)

    it = {
        "id": iid, "no": no, "added": datetime.date.today().isoformat(), "kind": kind, "status": "raw",
        "title": a.title or src.stem, "category": "", "format": "", "summary": "", "why": "",
        "creator": "", "client": "", "year": None,
        "source": {"url": a.url or "", "platform": platform_of(a.url) if a.url else "", "handle": ""},
        "media": {"file": mfile, "location": location, "w": w, "h": h, "duration": round(dur, 2),
                  "fps": info["fps"] if kind == "video" else 0,
                  "size": (dst.stat().st_size if (mfile and not a.no_store) else src.stat().st_size) if location != "none" else 0,
                  "audio": info["audio"], "ext": ext, "codec": info["vcodec"], "original_name": src.name},
        "tags": {g: [] for g in TAG_GROUPS}, "keywords": [], "collections": [],
    }
    it.update(d)
    save_item(it)
    cmd_index(None, quiet=True)
    report(it, stored)


def cmd_refresh(a):
    """Cut the keyframes, poster, palette and colour strip again from the stored original."""
    it = load_item(a.id)
    m = it["media"]
    if m["location"] == "none":
        die("this item has no original file")
    src = media_dir(m["location"]) / m["file"]
    if not src.exists():
        die("original not reachable: " + str(src))
    notes = [f for f in it["frames"] if f.get("note")]
    d, info, w, h, dur = derive(src, it["id"], it["kind"], a.scene, a.poster, a.frames)
    # shot notes follow their shot if a frame at (almost) the same time still exists
    for f in notes:
        near = min(d["frames"], key=lambda x: abs(x["t"] - f["t"]), default=None)
        if near and abs(near["t"] - f["t"]) < 0.6:
            near["note"] = f["note"]
    it.update(d)
    save_item(it)
    cmd_index(None, quiet=True)
    report(it, str(src))


# ------------------------------------------------------------------ annotate
def cmd_annotate(a):
    it = load_item(a.id)
    raw = sys.stdin.read() if a.analysis == "-" else Path(a.analysis).read_text("utf-8")
    an = json.loads(raw)
    for k in ("title", "category", "format", "summary", "why", "creator", "client", "year"):
        if k in an and an[k] not in (None, ""):
            it[k] = an[k]
    if "source" in an:
        it["source"].update({k: v for k, v in an["source"].items() if v})
        if it["source"].get("url") and not it["source"].get("platform"):
            it["source"]["platform"] = platform_of(it["source"]["url"])
    if "tags" in an:
        for g, vals in an["tags"].items():
            cur = it["tags"].setdefault(g, [])
            if a.replace:
                cur.clear()
            for v in vals:
                v = v.strip().lower()
                if v and v not in cur:
                    cur.append(v)
    for k in ("keywords", "collections"):
        if k in an:
            if a.replace:
                it[k] = []
            for v in an[k]:
                v = v.strip() if k == "collections" else v.strip().lower()
                if v and v not in it[k]:
                    it[k].append(v)
    for i, note in (an.get("frame_notes") or {}).items():
        i = int(i)
        if 1 <= i <= len(it["frames"]):
            it["frames"][i - 1]["note"] = note
    it["status"] = "done"
    # give the original a readable file name
    m = it["media"]
    if m["file"] and m["location"] != "none":
        try:
            mdir = media_dir(m["location"])
            new = "%04d-%s.%s" % (it["no"], slug(it["title"], 60), m["ext"])
            if new != m["file"] and (mdir / m["file"]).exists() and not (mdir / new).exists():
                (mdir / m["file"]).rename(mdir / new)
                m["file"] = new
        except SystemExit:
            pass
    save_item(it)
    cmd_index(None, quiet=True)
    print("annotated %s  %s  [%s]" % (it["id"], it["title"], it["category"]))


# ------------------------------------------------------------------ index
def cmd_index(a, quiet=False):
    ensure_dirs()
    cfg = load_config()
    its = sorted(items(), key=lambda x: -x["no"])
    ssd = cfg.get("ssd_media", "")
    data = {
        "version": 1,
        "generated": datetime.datetime.now().isoformat(timespec="seconds"),
        "ssd_media": Path(ssd).as_uri() if ssd else "",
        "ssd_path": ssd,
        "tag_groups": TAG_GROUPS,
        "items": its,
    }
    js = "window.MORGUE = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n"
    (lib() / "index.js").write_text(js, "utf-8")
    if not quiet:
        print("index rebuilt: %d items" % len(its))


# ------------------------------------------------------------------ small commands
def cmd_taxonomy(a):
    its = items()
    out = {"categories": {}, "formats": {}, "collections": {}, "tags": {g: {} for g in TAG_GROUPS}}
    for it in its:
        for key, field in (("categories", "category"), ("formats", "format")):
            if it.get(field):
                out[key][it[field]] = out[key].get(it[field], 0) + 1
        for c in it.get("collections", []):
            out["collections"][c] = out["collections"].get(c, 0) + 1
        for g, vals in it.get("tags", {}).items():
            for v in vals:
                out["tags"].setdefault(g, {})[v] = out["tags"].get(g, {}).get(v, 0) + 1
    srt = lambda d: dict(sorted(d.items(), key=lambda kv: (-kv[1], kv[0])))
    out = {k: (srt(v) if k != "tags" else {g: srt(t) for g, t in v.items()}) for k, v in out.items()}
    print(json.dumps(out, indent=1, ensure_ascii=False))


def cmd_list(a):
    for it in sorted(items(), key=lambda x: x["no"]):
        m = it["media"]
        print("%s  %-5s %-4s %-24s %s%s" % (it["id"], it["kind"], m["location"], (it["category"] or "-")[:24], it["title"],
                                         "" if it["status"] == "done" else "   (no analysis yet)"))


def cmd_check(a):
    cfg = load_config()
    ssd_ok = bool(cfg.get("ssd_media")) and Path(cfg["ssd_media"]).exists()
    problems = 0
    for it in items():
        m = it["media"]
        if not (lib() / it["thumb"]).exists():
            print("%s  missing poster" % it["id"]); problems += 1
        for f in it["frames"]:
            if not (lib() / f["file"]).exists():
                print("%s  missing %s" % (it["id"], f["file"])); problems += 1
        if m["location"] == "local" and not (lib() / "media" / m["file"]).exists():
            print("%s  missing original %s" % (it["id"], m["file"])); problems += 1
        if m["location"] == "ssd" and ssd_ok and not (Path(cfg["ssd_media"]) / m["file"]).exists():
            print("%s  missing original on SSD %s" % (it["id"], m["file"])); problems += 1
        if it["status"] != "done":
            print("%s  no analysis yet" % it["id"]); problems += 1
    n = len(items())
    print("%d items, %d problems%s" % (n, problems, "" if ssd_ok or not cfg.get("ssd_media") else "  (SSD not connected, originals there not checked)"))


def cmd_set_ssd(a):
    p = Path(a.folder).expanduser()
    p.mkdir(parents=True, exist_ok=True)
    (p / MARKER).write_bytes(PNG_1PX)
    cfg = load_config()
    cfg["ssd_media"] = str(p)
    save_config(cfg)
    cmd_index(None, quiet=True)
    print("SSD originals folder: " + str(p))


def cmd_move(a):
    it = load_item(a.id)
    m = it["media"]
    if m["location"] == a.to:
        print("already on " + a.to); return
    if m["location"] == "none":
        die("this item has no original file")
    src = media_dir(m["location"]) / m["file"]
    dst_dir = media_dir(a.to)
    if not src.exists():
        die("original not reachable: " + str(src))
    dst_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(src), str(dst_dir / m["file"]))
    if a.to == "ssd":
        (dst_dir / MARKER).write_bytes(PNG_1PX)
    try:
        src.unlink()
    except OSError:
        hold = src.parent / "_to_delete"
        hold.mkdir(exist_ok=True)
        src.rename(hold / src.name)
        print("could not delete the old copy, parked it in " + str(hold))
    m["location"] = a.to
    save_item(it)
    cmd_index(None, quiet=True)
    print("%s now on %s" % (it["id"], a.to))


def cmd_remove(a):
    it = load_item(a.id)
    hold = ROOT / "_removed" / it["id"]
    hold.mkdir(parents=True, exist_ok=True)
    moves = [(lib() / "items" / (it["id"] + ".json")), (lib() / it["thumb"]), (lib() / "frames" / it["id"])]
    m = it["media"]
    if m["location"] == "local":
        moves.append(lib() / "media" / m["file"])
    for p in moves:
        if p.exists():
            p.rename(hold / p.name)
    cmd_index(None, quiet=True)
    print("removed %s, parked in %s%s" % (it["id"], hold, "  (original stays on the SSD)" if m["location"] == "ssd" else ""))


def main():
    global ROOT
    ap = argparse.ArgumentParser(description="Morgue library tool")
    ap.add_argument("--root", help="Morgue folder (default: parent of tools/)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("add"); s.add_argument("file")
    s.add_argument("--url", help="where it came from")
    s.add_argument("--title", help="working title")
    s.add_argument("--ssd", action="store_true", help="store the original on the external drive")
    s.add_argument("--move", action="store_true", help="move instead of copy (for files from inbox/)")
    s.add_argument("--link-only", action="store_true", help="keep only poster and link, no original (file = a screenshot)")
    s.add_argument("--no-store", action="store_true", help="do not copy the original; it is moved into media/ by hand")
    s.add_argument("--poster", type=float, help="poster time in seconds")
    s.add_argument("--frames", type=int, help="how many keyframes at most")
    s.add_argument("--scene", default="0.28", help="cut detection threshold")
    s.set_defaults(fn=cmd_add)
    s = sub.add_parser("refresh"); s.add_argument("id")
    s.add_argument("--poster", type=float, help="poster time in seconds")
    s.add_argument("--frames", type=int, help="how many keyframes at most")
    s.add_argument("--scene", default="0.28", help="cut detection threshold")
    s.set_defaults(fn=cmd_refresh)
    s = sub.add_parser("annotate"); s.add_argument("id"); s.add_argument("analysis")
    s.add_argument("--replace", action="store_true", help="replace tags and keywords instead of adding")
    s.set_defaults(fn=cmd_annotate)
    sub.add_parser("index").set_defaults(fn=cmd_index)
    sub.add_parser("taxonomy").set_defaults(fn=cmd_taxonomy)
    sub.add_parser("list").set_defaults(fn=cmd_list)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    s = sub.add_parser("set-ssd"); s.add_argument("folder"); s.set_defaults(fn=cmd_set_ssd)
    s = sub.add_parser("move"); s.add_argument("id"); s.add_argument("--to", choices=["ssd", "local"], required=True)
    s.set_defaults(fn=cmd_move)
    s = sub.add_parser("remove"); s.add_argument("id"); s.set_defaults(fn=cmd_remove)
    a = ap.parse_args()
    if a.root:
        ROOT = Path(a.root).expanduser().resolve()
    a.fn(a)


if __name__ == "__main__":
    main()
