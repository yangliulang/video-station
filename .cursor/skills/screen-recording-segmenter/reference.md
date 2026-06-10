# Reference: Screen Recording Segmenter

Detailed notes, tuning, and the coarse-chapter pass used for naming/grouping.

## Two passes, two purposes

1. **Coarse pass (chapters)** — optional, for naming/grouping. Sample frames
   every 20s into contact sheets, skim them, and write a handful of chapter
   ranges (`start end topic`) into `chapters.tsv`. ~30–50 chapters is plenty.
   This is the same idea as the fine pass but at low resolution, only to label
   regions like `Siri与AI`, `家庭与安全`, `系统与App`, `开场与结尾`.

   ```bash
   mkdir -p frames20
   ffmpeg -hide_banner -y -i "SRC.mp4" -vf "fps=1/20,scale=386:-1" -q:v 3 \
     frames20/frame_%04d.jpg
   python3 scripts/vidseg.py sheets --shots shots.json --frames frames20 \
     --interval 20 --out-prefix overview_ --per 25 --cols 5
   ```

2. **Fine pass (shots)** — the real deliverable. Scene-cut → shots →
   per-shot contact sheets → classify → cut. Covered in SKILL.md.

## Classification quick rules

| Looks like | Class |
|------------|-------|
| App UI / settings / Safari page / Mail / Messages screen | Product |
| Device close-up or device-in-hand where the screen fills the frame | Product |
| Feature/title card ("Liquid Glass", "On-screen awareness"), diagrams | Product |
| Genmoji / Image Playground portrait, edited photo, album art | Product |
| App-icon grids, product logo cards | Product |
| Presenter on stage / outdoors / in a room (talking) | Host |
| Device-in-hand but the shot OPENS on the presenter | Host |
| Nature / cityscape / lifestyle B-roll, outro performers | Host |

When unsure, prefer Host (keeps the library strictly "starts on product").

## Tuning

- `shots --min`: 1.5–2.5s. Larger merges away micro-cuts from UI animation.
- `cut --max`: target max clip length (split point). 8–12s for punchy cutaways.
- `cut --min`: drop clips shorter than this (2.5s default).
- Scene threshold: 0.3 catches more cuts (more shots to classify); 0.4 fewer.
- Output size/fps via `--w --h --fps`; vertical 9:16 → `--w 1080 --h 1920`
  (the pad keeps it letterboxed; for true vertical crop, change the vf).

## Typical result sizes (76-min keynote example)

- ~540 scene cuts → ~450 shots after `--min 1.5`.
- ~half are product → ~140 raw product clips.
- After moving host-starts (device-in-hand that open on presenter, etc.) →
  ~90 clips that strictly start on product.

## Deliverable layout

```
产品镜头/
├── Siri与AI/        <topic>_<mmss>.mp4
├── 家庭与安全/
├── 系统与App/
├── 开场与结尾/
├── _弃用_开头是主持人/   moved residual host-starts (backup, not deleted)
└── _verify_<folder>.jpg  first-frame index sheets
```

## Single-product cue clips (variant)

If the user wants one ~5s clip per named product (to flash while narrating that
product), find a continuous clean window per product by sampling 7 frames
across a candidate 5s span, verify no presenter appears, then cut that window.
Prefer windows of pure UI ("Suggestions in Mail", an app grid, a title card).

## Cleanup

Remove scratch dirs when done: `frames5/ frames20/ shots_*.jpg overview_*.jpg
scenes.txt shots.json products.txt`. Keep the `产品镜头/` library and the
`_verify_*.jpg` sheets.
