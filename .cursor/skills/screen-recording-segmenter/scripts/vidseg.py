#!/usr/bin/env python3
"""Screen-recording segmenter helper.

Subcommands:
  shots   detect shots from ffmpeg scene-cut output -> shots.json
  sheets  build index-labeled contact sheets of every shot (for visual classify)
  cut     cut product clips (start on product), merge/split, named by topic
  verify  build index-labeled FIRST-FRAME sheets per output folder

Why python (not a shell loop): ffmpeg eats stdin in `while read` loops and a
trailing-newline-less list silently drops its last item. Driving ffmpeg from
python via subprocess avoids both gotchas.

Requires: ffmpeg, ffprobe, Pillow (PIL).
"""
import argparse, json, re, subprocess, sys
from pathlib import Path


def run(cmd):
    return subprocess.run(cmd, check=False, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL)


def probe_duration(src):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nokey=1:noprint_wrappers=1", src],
        capture_output=True, text=True)
    return float(out.stdout.strip())


def font(size):
    from PIL import ImageFont
    for p in ("/System/Library/Fonts/Supplemental/Arial.ttf",
              "/System/Library/Fonts/PingFang.ttc",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def hms(t):
    t = int(round(t))
    return f"{t // 60:02d}:{t % 60:02d}"


# ---------------------------------------------------------------- shots
def cmd_shots(a):
    cuts = []
    for line in Path(a.scenes).read_text().splitlines():
        m = re.search(r"pts_time:([0-9.]+)", line)
        if m:
            cuts.append(float(m.group(1)))
    cuts = sorted(set(cuts))
    dur = a.dur if a.dur else probe_duration(a.src)
    bounds = sorted(set([0.0] + cuts + [dur]))
    raw = [(bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1)]
    shots = []
    for s, e in raw:
        if shots and (e - s) < a.min:
            shots[-1] = (shots[-1][0], e)
        else:
            shots.append((s, e))
    Path(a.out).write_text(json.dumps(shots))
    print(f"cuts={len(cuts)} shots={len(shots)} dur={dur:.1f}s -> {a.out}")


# ---------------------------------------------------------------- sheets
def frame_for(frames_dir, interval, t):
    idx = int(round(t / interval)) + 1
    fp = Path(frames_dir) / f"frame_{idx:04d}.jpg"
    if not fp.exists():
        # clamp to available range
        avail = sorted(Path(frames_dir).glob("frame_*.jpg"))
        if not avail:
            raise SystemExit(f"no frames in {frames_dir}")
        fp = avail[min(max(idx - 1, 0), len(avail) - 1)]
    return fp


def cmd_sheets(a):
    from PIL import Image, ImageDraw
    shots = json.loads(Path(a.shots).read_text())
    f = font(17)
    tw, th, cols, per = a.tw, a.th, a.cols, a.per
    nsheets = (len(shots) + per - 1) // per
    for s in range(nsheets):
        batch = shots[s * per:(s + 1) * per]
        rN = (len(batch) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * tw, rN * th), "white")
        for i, (st, en) in enumerate(batch):
            gi = s * per + i
            img = Image.open(frame_for(a.frames, a.interval, (st + en) / 2)
                             ).convert("RGB").resize((tw, th))
            d = ImageDraw.Draw(img)
            lab = f"{gi} {hms(st)}"
            d.rectangle([0, 0, tw, 20], fill=(0, 0, 0))
            d.text((3, 2), lab, fill=(0, 255, 0), font=f)
            sheet.paste(img, ((i % cols) * tw, (i // cols) * th))
        sheet.save(f"{a.out_prefix}{s + 1:02d}.jpg", quality=84)
    print(f"shots={len(shots)} sheets={nsheets} -> {a.out_prefix}NN.jpg")


# ---------------------------------------------------------------- cut
def load_chapters(path):
    chaps = []
    if path and Path(path).exists():
        for line in Path(path).read_text().splitlines():
            p = line.split("\t")
            if len(p) >= 3:
                chaps.append((float(p[0]), float(p[1]), p[2]))
    return chaps


def topic_of(chaps, t):
    for s, e, name in chaps:
        if s <= t < e:
            return name
    return "clips"


def cmd_cut(a):
    shots = json.loads(Path(a.shots).read_text())
    prod = set(int(x) for x in re.split(r"[\s,]+", Path(a.products).read_text().strip()) if x != "")
    chaps = load_chapters(a.chapters)

    # merge consecutive product shot indices that are contiguous in time
    segs, cur = [], None
    for i, (st, en) in enumerate(shots):
        if i in prod:
            if cur and cur[1] == i - 1 and abs(st - shots[cur[1]][1]) < 0.05:
                cur[1] = i
            else:
                if cur:
                    segs.append(cur)
                cur = [i, i]
        else:
            if cur:
                segs.append(cur); cur = None
    if cur:
        segs.append(cur)

    # split spans > max at shot boundaries; drop < min
    final = []
    for s, e in segs:
        a0 = s
        for j in range(s, e + 1):
            if shots[j][1] - shots[a0][0] >= a.max:
                final.append((a0, j)); a0 = j + 1
        if a0 <= e:
            final.append((a0, e))
    final = [(shots[s][0], shots[e][1]) for s, e in final
             if shots[e][1] - shots[s][0] >= a.min]

    out = Path(a.out); seen = {}
    vf = (f"scale={a.w}:{a.h}:force_original_aspect_ratio=decrease,"
          f"pad={a.w}:{a.h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={a.fps}")
    n = 0
    for st, en in final:
        topic = topic_of(chaps, st)
        d = out / topic; d.mkdir(parents=True, exist_ok=True)
        base = f"{topic}_{hms(st).replace(':','')}" if chaps else f"seg_{hms(st).replace(':','')}"
        seen[base] = seen.get(base, 0) + 1
        name = base if seen[base] == 1 else f"{base}_{seen[base]}"
        cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
               "-ss", f"{st:.3f}", "-t", f"{en - st:.3f}", "-i", a.src]
        if not a.keep_audio:
            cmd += ["-an"]
        cmd += ["-vf", vf, "-c:v", "libx264", "-preset", "veryfast",
                "-crf", str(a.crf), "-pix_fmt", "yuv420p", str(d / f"{name}.mp4")]
        run(cmd); n += 1
        print(f"[{n}/{len(final)}] {topic}/{name}")
    print(f"DONE product clips={n}")


# ---------------------------------------------------------------- verify
def cmd_verify(a):
    from PIL import Image, ImageDraw
    base = Path(a.dir)
    folders = [p for p in base.iterdir() if p.is_dir()] or [base]
    f = font(24)
    tmp = base / "_vtmp"; tmp.mkdir(exist_ok=True)
    for folder in folders:
        files = sorted(folder.glob("*.mp4"))
        if not files:
            continue
        tw, th, cols = a.tw, a.th, a.cols
        rN = max(1, (len(files) + cols - 1) // cols)
        sheet = Image.new("RGB", (cols * tw, rN * th), "black")
        for i, fp in enumerate(files):
            jp = tmp / f"{folder.name}_{i}.jpg"
            run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                 "-i", str(fp), "-frames:v", "1", "-vf", f"scale={tw}:{th}", str(jp)])
            img = Image.open(jp).convert("RGB"); d = ImageDraw.Draw(img)
            d.rectangle([0, 0, 46, 30], fill=(200, 0, 0))
            d.text((4, 1), str(i), fill=(255, 255, 255), font=f)
            sheet.paste(img, ((i % cols) * tw, (i // cols) * th))
        sheet.save(base / f"_verify_{folder.name}.jpg", quality=85)
        print(f"{folder.name}: {len(files)} -> _verify_{folder.name}.jpg")
    import shutil; shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("shots"); p.set_defaults(fn=cmd_shots)
    p.add_argument("--scenes", required=True)
    p.add_argument("--src"); p.add_argument("--dur", type=float)
    p.add_argument("--min", type=float, default=1.5)
    p.add_argument("--out", default="shots.json")

    p = sub.add_parser("sheets"); p.set_defaults(fn=cmd_sheets)
    p.add_argument("--shots", default="shots.json")
    p.add_argument("--frames", required=True)
    p.add_argument("--interval", type=float, default=5.0)
    p.add_argument("--out-prefix", default="shots_")
    p.add_argument("--tw", type=int, default=230); p.add_argument("--th", type=int, default=129)
    p.add_argument("--cols", type=int, default=7); p.add_argument("--per", type=int, default=56)

    p = sub.add_parser("cut"); p.set_defaults(fn=cmd_cut)
    p.add_argument("--src", required=True)
    p.add_argument("--shots", default="shots.json")
    p.add_argument("--products", required=True)
    p.add_argument("--chapters")
    p.add_argument("--out", default="产品镜头")
    p.add_argument("--max", type=float, default=10.0)
    p.add_argument("--min", type=float, default=2.5)
    p.add_argument("--w", type=int, default=1920); p.add_argument("--h", type=int, default=1080)
    p.add_argument("--fps", type=int, default=30); p.add_argument("--crf", type=int, default=20)
    p.add_argument("--keep-audio", action="store_true")

    p = sub.add_parser("verify"); p.set_defaults(fn=cmd_verify)
    p.add_argument("--dir", required=True)
    p.add_argument("--tw", type=int, default=200); p.add_argument("--th", type=int, default=112)
    p.add_argument("--cols", type=int, default=8)

    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
