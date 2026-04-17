#!/usr/bin/env python3
"""
Rename Coverr files to: ``coverr-{clean-slug}.mp3`` (no embedded Coverr object id, no API hash tail).

Cleaning rules match ``pipeline_04_audio_manifest_normalize.coverr_slug_norm`` / legacy ``zh`` lookup.

  python3 scripts/library/pipeline_05_coverr_standardize_names.py          # dry-run
  python3 scripts/library/pipeline_05_coverr_standardize_names.py --apply
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

VIDEO_WORK = Path(__file__).resolve().parents[2]
AUDIO = VIDEO_WORK / "audio"
COVER_DIR = AUDIO / "coverr"
MANIFEST = AUDIO / "manifest.json"
_LIB = Path(__file__).resolve().parent

import pipeline_04_audio_manifest_normalize as p4


def is_hash_like_segment(seg: str) -> bool:
    if not seg or len(seg) < 4 or len(seg) > 12:
        return False
    if not re.match(r"^[a-zA-Z0-9]+$", seg):
        return False
    if any(ch.isdigit() for ch in seg):
        return True
    if any(ch.isupper() for ch in seg) and any(ch.islower() for ch in seg) and len(seg) >= 5:
        return True
    # 全大写短串（如 KFDBZE）多为 CDN / 素材 id
    if seg.isalpha() and seg.isupper() and 5 <= len(seg) <= 8:
        return True
    return False


def normalize_hyphens(s: str) -> str:
    s = re.sub(r"-+", "-", s.strip())
    return s.strip("-")


def strip_trailing_hash_segments(slug: str) -> str:
    slug = normalize_hyphens(slug)
    if not slug:
        return ""
    parts = [p for p in slug.split("-") if p != ""]
    while len(parts) > 1 and is_hash_like_segment(parts[-1]):
        parts.pop()
    return "-".join(parts)


def clean_coverr_rest(rest: str) -> str:
    s = strip_trailing_hash_segments(rest)
    s = re.sub(r"^coverrco-", "", s, flags=re.I)
    s = re.sub(r"^\d{1,2}-", "", s)
    return normalize_hyphens(s)


def first_segment_is_coverr_object_id(seg: str) -> bool:
    """Coverr object id：8～24 位字母数字，非纯小写单词。"""
    if not 8 <= len(seg) <= 24:
        return False
    if not re.match(r"^[A-Za-z0-9]+$", seg):
        return False
    if seg.islower() and seg.isalpha():
        return False
    if any(ch.isdigit() for ch in seg):
        return True
    if any(ch.isupper() for ch in seg) and any(ch.islower() for ch in seg):
        return True
    return len(seg) >= 11


def split_coverr_stem(stem: str) -> tuple[str | None, str]:
    """``stem`` = basename without .mp3（不含 coverr- 前缀）。有旧版 id 时返回 (id, rest)，否则 (None, stem)。"""
    parts = stem.split("-", 1)
    if len(parts) < 2:
        return None, stem
    a, b = parts
    if first_segment_is_coverr_object_id(a):
        return a, b
    return None, stem


def title_from_slug(slug: str) -> str:
    if not slug:
        return ""
    return " ".join(
        (w[:1].upper() + w[1:]) if w else "" for w in slug.replace("-", " ").split()
    )


def plan_renames() -> list[dict]:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    rows: list[dict] = []
    for ent in manifest:
        if ent.get("kind") != "coverr_music":
            continue
        fn = str(ent.get("filename") or "")
        if not fn.lower().endswith(".mp3") or not fn.lower().startswith("coverr-"):
            continue
        stem = fn[7:-4]  # after "coverr-" before ".mp3"
        cid, rest = split_coverr_stem(stem)
        blob = rest if cid else stem
        clean = clean_coverr_rest(blob)
        if not clean:
            clean = f"track-{(cid or 'x')[:8]}"
        rows.append(
            {
                "old_filename": fn,
                "coverr_id": cid or str(ent.get("id") or ""),
                "clean_slug": clean,
                "entry": ent,
            }
        )

    by_base: defaultdict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_base[r["clean_slug"]].append(r)

    for clean, group in by_base.items():
        if len(group) < 2:
            continue
        for r in group:
            short = r["coverr_id"][:6]
            r["clean_slug"] = f"{clean}-{short}"

    for r in rows:
        r["new_filename"] = f"coverr-{r['clean_slug']}.mp3"

    rows = [r for r in rows if r["old_filename"] != r["new_filename"]]
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description="Standardize Coverr filenames + manifest.")
    ap.add_argument("--apply", action="store_true", help="Rename files and write manifest")
    args = ap.parse_args()

    plan = plan_renames()
    print(f"Planned renames: {len(plan)}", flush=True)
    for r in plan[:15]:
        print(f"  {r['old_filename']}\n    -> {r['new_filename']}", flush=True)
    if len(plan) > 15:
        print(f"  ... +{len(plan) - 15} more", flush=True)

    if not args.apply:
        print("\nDry-run. Re-run with --apply.", flush=True)
        return

    for r in plan:
        old_p = COVER_DIR / r["old_filename"]
        new_p = COVER_DIR / r["new_filename"]
        if not old_p.is_file():
            print(f"[skip] missing: {old_p.name}", flush=True)
            continue
        if new_p.exists() and old_p.resolve() != new_p.resolve():
            print(f"[skip] exists: {new_p.name}", flush=True)
            continue
        if old_p.resolve() != new_p.resolve():
            shutil.move(str(old_p), str(new_p))
            print(f"mv {old_p.name} -> {new_p.name}", flush=True)

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    old_by_fn = {r["old_filename"]: r for r in plan}

    def upd(e: dict) -> dict:
        if e.get("kind") != "coverr_music":
            return e
        fn = e.get("filename", "")
        r = old_by_fn.get(fn)
        if not r:
            return e
        e = dict(e)
        cs = r["clean_slug"]
        new_fn = r["new_filename"]
        e["filename"] = new_fn
        e["slug"] = cs
        e["title"] = title_from_slug(cs)
        e["path"] = f"coverr/{new_fn}".replace("\\", "/")
        e["zh_note"] = p4.coverr_zh_note(cs)
        return e

    out = [upd(dict(x)) for x in manifest]
    MANIFEST.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Updated {MANIFEST}", flush=True)

    subprocess.run(
        [
            sys.executable,
            str(_LIB / "pipeline_04_audio_manifest_normalize.py"),
            "--manifest",
            str(MANIFEST),
        ],
        check=False,
        cwd=str(VIDEO_WORK),
    )


if __name__ == "__main__":
    main()
