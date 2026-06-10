---
name: screen-recording-segmenter
description: >-
  Segments a long screen-recording (e.g. an Apple keynote / 发布会录屏) into
  fine, shot-level clips and separates product/UI/demo footage from
  host/presenter narration, producing clips that START on the product. Also
  supports trimming and building a short product montage. Use when the user
  wants to 切片/分段/截取 a 录屏视频, extract 功能演示 vs 主持人口述 片段, build a
  product cutaway library, or asks for clips that begin on the product画面
  rather than on a talking head.
disable-model-invocation: true
---

# Screen Recording Segmenter

Turn a long screen recording into a clean library of clips. The defining goal:
**every product clip must START on the product (UI / device / title card), not
on a presenter.** Naive single-pass cutting fails this; the reliable method is
shot-level cutting + visual classification.

`scripts/vidseg.py` automates the mechanical steps. The one step that needs a
human-in-the-loop is **classification** (reading contact sheets) — auto skin/
color heuristics are unreliable here (see Gotchas).

## Workflow

```
- [ ] 0. (optional) trim unwanted head seconds
- [ ] 1. scene-cut detection -> scenes.txt
- [ ] 2. extract frames every 5s (cheap thumbnails for classifying)
- [ ] 3. build shot list (vidseg shots)
- [ ] 4. build labeled contact sheets of ALL shots (vidseg sheets)
- [ ] 5. READ the sheets; classify each shot index as Product or Host
- [ ] 6. write product shot indices to products.txt
- [ ] 7. (optional) write chapters.tsv for topic naming/grouping
- [ ] 8. cut product clips (vidseg cut)
- [ ] 9. verify FIRST frames (vidseg verify); move host-starts to a backup folder
```

Always run ffmpeg things from the project; quote paths with spaces.

### 0. Trim head (optional)
```bash
ffmpeg -hide_banner -y -ss <sec> -i "in.mp4" -map 0 -c copy \
  -avoid_negative_ts make_zero "in_trimmed.mp4"
```

### 1. Scene-cut detection
```bash
ffmpeg -hide_banner -i "SRC.mp4" \
  -filter_complex "select='gt(scene,0.3)',metadata=print:file=scenes.txt" \
  -an -f null -
```
Threshold 0.3–0.4. This over-detects inside UI animations; step 3 merges tiny
shots.

### 2. Extract 5s frames (analysis thumbnails)
```bash
mkdir -p frames5
ffmpeg -hide_banner -y -i "SRC.mp4" -vf "fps=1/5,scale=386:-1" -q:v 3 \
  frames5/frame_%04d.jpg
```

### 3. Build shot list
```bash
python3 scripts/vidseg.py shots --scenes scenes.txt --src "SRC.mp4" \
  --min 1.5 --out shots.json
```
Merges shots shorter than `--min` into the previous one.

### 4. Contact sheets of every shot
```bash
python3 scripts/vidseg.py sheets --shots shots.json --frames frames5 \
  --interval 5 --out-prefix shots_
```
Produces `shots_01.jpg ...`, ~56 shots/sheet, each thumbnail labeled with its
**shot index** and `mm:ss`.

### 5. Classify (READ the sheets)
Read each `shots_NN.jpg` and decide per shot:
- **Product** = screen recording UI, device close-up, app/feature title card,
  diagram/graphic, Genmoji/portrait/photo content, product logo card.
- **Host** = presenter (stage / outdoors / room), ambient nature/ cityscape
  B-roll, lifestyle shots, music-video/outro performers.
- **Device-in-hand that OPENS on the presenter** → treat as Host (it does not
  start on product). Ask the user if they want these kept.

### 6. products.txt
Write the Product shot indices, whitespace/comma/newline separated:
```
0 9 17 18 22 36 39 40 45 ...
```

### 7. chapters.tsv (optional, for naming + grouping)
Tab-separated `start<TAB>end<TAB>topic`. `topic` becomes the subfolder AND the
filename prefix. Derive ranges from a coarse pass (see reference.md). Example:
```
1957.5	2317.2	Siri与AI
2317.2	2852.3	Siri与AI
3988.1	4090.7	Siri与AI
```
Without it, clips land in `clips/` named `seg_<mmss>.mp4`.

### 8. Cut product clips (each starts on product)
```bash
python3 scripts/vidseg.py cut --src "SRC.mp4" --shots shots.json \
  --products products.txt --chapters chapters.tsv --out 产品镜头 \
  --max 10 --min 2.5
```
Merges consecutive product shots, splits runs >`--max`s at shot boundaries,
drops <`--min`s, re-encodes to 1920×1080 / 30fps, drops audio by default
(`--keep-audio` to keep). Names `<topic>_<mmss>.mp4` in subfolder `<topic>`.

### 9. Verify first frames + remove host-starts
```bash
python3 scripts/vidseg.py verify --dir 产品镜头
```
Builds `_verify_<folder>.jpg` per subfolder with a big **index** on each
first-frame. Read them; any clip that still opens on a person is a residual
host-start. Move those to a backup (don't hard-delete):
```bash
mkdir -p 产品镜头/_弃用
mv "产品镜头/<folder>/<name>.mp4" 产品镜头/_弃用/
```

## Gotchas (learned the hard way)
- **`ffmpeg` eats stdin** in `while read` loops → pass `-nostdin`. `vidseg.py`
  drives ffmpeg from python to sidestep this entirely.
- **Trailing-newline-less lists** in `while read` silently drop the last item.
- **No `drawtext` filter** in many ffmpeg builds → label images with Pillow
  (vidseg does this), not ffmpeg.
- **Auto classification is unreliable**: skin-tone flags Genmoji portraits,
  album art, food webpages as "host"; Apple-Park bokeh is too desaturated to
  detect as foliage. Always classify by eye via the contact sheets.
- **Screen recordings often have no audio track** → montages/clips are silent.
- **Concat needs uniform format** → normalize with
  `scale=W:H:force_original_aspect_ratio=decrease,pad=...,setsar=1,fps=N`.

## Optional: short product montage
Pick clean product timestamps, extract normalized snippets, concat:
```bash
ffmpeg -nostdin -hide_banner -loglevel error -y -ss <t> -t <d> -i "SRC.mp4" \
  -an -vf "scale=1920:1080:force_original_aspect_ratio=decrease,\
pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30" \
  -c:v libx264 -preset veryfast -crf 18 -pix_fmt yuv420p part00.mp4
# repeat, then: printf "file '%s'\n" part*.mp4 > list.txt
ffmpeg -nostdin -y -f concat -safe 0 -i list.txt -c copy montage.mp4
```
Lead with a hero title card, end on a hero shot, accelerate cuts in the middle.

## Additional resources
- For the full reference walkthrough and tuning, see [reference.md](reference.md)
