#!/usr/bin/env python3
"""
Move Mixkit assets from a staging tree into audio/<tag>/ using manifest tags.

Staging is either:
  - audio/library/vendor_mixkit/ (legacy) with manifest.json, sfx/, ambient_sfx/, music/, or
  - audio/_incoming/ after pipeline_01_library_mixkit_download + pipeline_03_library_mixkit_organize.

Tag folders and manifest.json live under `video-work/audio/` (this script lives in `video-work/scripts/library/`).

Duplicate basename across sfx/ambient is deduped (one file, merged tags).
Primary folder = alphabetically first Mixkit tag.

Run from anywhere. Safe to re-run when staging is empty (no-op on moves).
"""

from __future__ import annotations

import json
import shutil
import sys
from collections import defaultdict
from pathlib import Path

VIDEO_WORK = Path(__file__).resolve().parents[2]
AUDIO_ROOT = VIDEO_WORK / "audio"
LIBRARY = AUDIO_ROOT / "library"
VENDOR = LIBRARY / "vendor_mixkit"
OUT = AUDIO_ROOT
INCOMING = AUDIO_ROOT / "_incoming"


def primary_tag(tags: list[str]) -> str:
    if not tags:
        return "uncategorized"
    return sorted(tags)[0]


def path_sort_key(p: str) -> tuple[int, str]:
    if p.startswith("ambient_sfx/"):
        return (0, p)
    if p.startswith("sfx/"):
        return (1, p)
    if p.startswith("music/"):
        return (2, p)
    return (3, p)


def pick_source(staging: Path, paths: list[str]) -> Path | None:
    for rel in sorted((p for p in paths if p), key=path_sort_key):
        cand = staging / rel
        if cand.is_file():
            return cand
    return None


def infer_loose_folder(name: str) -> str:
    n = name.lower()
    if name.endswith(".mp3"):
        return "music"
    if "glitch" in n:
        return "glitch"
    if any(k in n for k in ("ambience", "ambient", "atmosphere")):
        return "ambience"
    if "drone" in n or "bed" in n:
        return "ambience"
    return "uncategorized"


def main() -> None:
    staging: Path
    if (VENDOR / "manifest.json").is_file():
        staging = VENDOR
    elif (INCOMING / "manifest.json").is_file():
        staging = INCOMING
    else:
        print(
            "No manifest at video-work/audio/library/vendor_mixkit/manifest.json or "
            "video-work/audio/_incoming/manifest.json — nothing to classify.",
            file=sys.stderr,
        )
        sys.exit(1)

    manifest_path = staging / "manifest.json"
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    by_file: dict[str, dict] = defaultdict(lambda: {"tags": set(), "paths": [], "entries": []})
    for e in raw:
        fn = e.get("filename") or ""
        if not fn:
            continue
        g = by_file[fn]
        rel = (e.get("path") or "").replace("\\", "/")
        g["paths"].append(rel)
        g["entries"].append(e)
        for t in e.get("tags") or []:
            g["tags"].add(t)

    OUT.mkdir(parents=True, exist_ok=True)
    INCOMING.mkdir(parents=True, exist_ok=True)
    for sub in ("sfx", "ambient_sfx", "music"):
        (INCOMING / sub).mkdir(parents=True, exist_ok=True)

    moved = 0
    for fn, data in sorted(by_file.items()):
        tags = sorted(data["tags"])
        tag = primary_tag(tags)
        dest_dir = OUT / tag
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = OUT / tag / fn

        rels = [p for p in data["paths"] if p]
        src = pick_source(staging, rels)
        if src is None:
            if (OUT / tag / fn).is_file():
                continue
            print(f"[skip] no file on disk for staging entry: {fn}")
            continue
        if dest.exists() and dest.samefile(src):
            continue
        if dest.exists():
            print(f"[warn] target exists, skip move: {dest}")
            continue
        shutil.move(str(src), str(dest))
        moved += 1

        for p in rels:
            other = staging / p
            if other.is_file() and other.resolve() != dest.resolve():
                other.unlink()

    for pattern in ("mixkit-*.wav", "mixkit-*.mp3"):
        for f in AUDIO_ROOT.glob(pattern):
            if not f.is_file():
                continue
            already = [p for p in OUT.rglob(f.name) if p.is_file()]
            if already:
                if f.resolve() not in {p.resolve() for p in already}:
                    f.unlink()
                    print(f"[dedupe] removed duplicate at library root: {f.name}")
                continue
            tag = infer_loose_folder(f.name)
            dest_dir = OUT / tag
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = dest_dir / f.name
            if dest.exists():
                f.unlink()
                print(f"[dedupe] removed duplicate at library root: {f.name}")
                continue
            shutil.move(str(f), str(dest))
            moved += 1
            print(f"[root] {f.name} -> {tag}/")

    lic = staging / "SOURCE_AND_LICENSE.txt"
    if lic.is_file():
        shutil.copy2(lic, OUT / "SOURCE_AND_LICENSE.txt")

    batch_manifest: list[dict] = []
    for fn, data in sorted(by_file.items()):
        tags = sorted(data["tags"])
        tag = primary_tag(tags)
        dest = OUT / tag / fn
        if not dest.is_file():
            continue
        kinds = [e.get("kind", "") for e in data["entries"]]
        kind = "ambient_sfx" if "ambient_sfx" in kinds else (kinds[0] if kinds else "sfx")
        e0 = data["entries"][0]
        batch_manifest.append(
            {
                "id": e0.get("id"),
                "kind": kind,
                "title": e0.get("title", ""),
                "slug": e0.get("slug", ""),
                "filename": fn,
                "path": f"{tag}/{fn}".replace("\\", "/"),
                "tags": tags,
                "primary_tag": tag,
            }
        )

    out_manifest_path = OUT / "manifest.json"
    if staging == INCOMING and out_manifest_path.is_file():
        prev = json.loads(out_manifest_path.read_text(encoding="utf-8"))
        by_fn = {e["filename"]: e for e in prev}
        for e in batch_manifest:
            by_fn[e["filename"]] = e
        final = sorted(by_fn.values(), key=lambda x: (x.get("primary_tag", ""), x["filename"]))
    else:
        final = sorted(batch_manifest, key=lambda x: (x["primary_tag"], x["filename"]))

    out_manifest_path.write_text(
        json.dumps(final, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    if staging == VENDOR and VENDOR.is_dir():
        shutil.rmtree(VENDOR, ignore_errors=False)
        print(f"Done. Moved/merged {moved} file(s) into {OUT}. Removed {VENDOR}.")
    elif staging == INCOMING:
        for sub in ("sfx", "ambient_sfx", "music"):
            d = INCOMING / sub
            if d.is_dir():
                for f in list(d.iterdir()):
                    if f.is_file():
                        f.unlink(missing_ok=True)
        (INCOMING / "manifest.json").unlink(missing_ok=True)
        print(f"Done. Moved/merged {moved} file(s) into {OUT}. Cleared {INCOMING} staging.")
    else:
        print(f"Done. Moved/merged {moved} file(s) into {OUT}.")


if __name__ == "__main__":
    main()
