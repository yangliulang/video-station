#!/usr/bin/env python3
"""
Batch-download free Mixkit sound effects and background music tracks.

License: Mixkit SFX & music are royalty-free for commercial and personal use.
See: https://mixkit.co/license/#sfxFree and https://mixkit.co/license/#musicFree

Assets are fetched from Mixkit's public CDN URLs exposed on their download pages.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (compatible; OpenClawVideoWork/1.0; +local batch)"

# Prefer curl for HTTPS: some Python installs lack CA bundles (SSL verify fails).
def _curl_get(url: str, timeout: float = 45.0) -> str:
    r = subprocess.run(
        [
            "curl",
            "-fsSL",
            "--max-time",
            str(int(timeout)),
            "-A",
            UA,
            url,
        ],
        capture_output=True,
        text=True,
        errors="replace",
    )
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or f"curl exit {r.returncode}")
    return r.stdout


def _curl_download(url: str, dest: Path, timeout: float = 120.0) -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    r = subprocess.run(
        [
            "curl",
            "-fSL",
            "--max-time",
            str(int(timeout)),
            "-A",
            UA,
            "-o",
            str(tmp),
            url,
        ],
        capture_output=True,
        text=True,
        errors="replace",
    )
    if r.returncode != 0:
        tmp.unlink(missing_ok=True)
        return False
    tmp.replace(dest)
    return True

SFX_CATEGORY_SLUGS = [
    "notification",
    "ambience",
    "ambient",
    "click",
    "whoosh",
    "interface",
    "positive",
    "negative",
    "game",
    "cinematic",
    "abstract",
    "pop",
    "alert",
    "success",
    "error",
    "transition",
    "sci-fi",
    "magic",
    "horror",
    "funny",
    "technology",
    "static",
    "swoosh",
    "explosion",
    "fire",
    "water",
    "wind",
    "urban",
    "nature",
    "machine",
    "retro",
    "musical",
    "win",
    "lose",
    "arcade",
    "beep",
    "bell",
    "buzz",
    "camera",
    "cartoon",
    "crowd",
    "door",
    "drum",
    "emergency",
    "footsteps",
    "glitch",
    "impact",
    "laser",
    "mechanical",
    "metal",
    "movement",
    "percussion",
    "phone",
    "piano",
    "radio",
    "rise",
    "robot",
    "scratch",
    "siren",
    "space",
    "sports",
    "sword",
    "tension",
    "vehicle",
    "voice",
    "weapon",
    "wood",
    "zap",
    # 打字机按键/回车等短音效（与 Mixkit 分类页 slug 一致）
    "typewriter",
]

MUSIC_TAG_SLUGS = [
    "background",
    "ambient",
    "cinematic",
    "corporate",
    "electronic",
    "acoustic",
    "happy",
    "sad",
    "dramatic",
    "motivational",
    "relaxing",
    "energetic",
    "inspiring",
    "dark",
    "uplifting",
    "calm",
    "epic",
    "lofi",
    "jazz",
    "rock",
    "pop",
    "house",
    "techno",
    "piano",
    "guitar",
    "strings",
    "percussion",
    "world",
    "vintage",
    "futuristic",
    # Extra tags useful as BGM / beds (404s are skipped)
    "documentary",
    "minimal",
    "chill",
    "meditation",
    "dreamy",
    "atmospheric",
    "suspense",
    "soundtrack",
    "orchestral",
    "beats",
    "hip-hop",
    "folk",
    "classical",
    "solo",
    "instrumental",
    "soft",
    "slow",
    "beautiful",
    "melancholic",
]

# Long / atmospheric SFX (ambience beds) — not short UI “dings”.
BACKGROUND_SFX_SLUGS = [
    "ambience",
    "ambient",
    "wind",
    "water",
    "nature",
    "urban",
    "forest",
    "rain",
    "ocean",
    "thunder",
    "fire",
    "space",
    "horror",
    "drone",
    "cinematic",
    "tension",
    "static",
    "machine",
    "mechanical",
    "glitch",
]


def http_get(url: str, timeout: float = 45.0) -> str:
    try:
        return _curl_get(url, timeout=timeout)
    except Exception:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", errors="replace")


def collect_sfx_ids(slugs: list[str] | None = None, label: str = "sfx") -> set[int]:
    ids: set[int] = set()
    pat = re.compile(r"/free-sound-effects/download/(\d+)/")
    use = slugs if slugs is not None else SFX_CATEGORY_SLUGS
    for slug in use:
        url = f"https://mixkit.co/free-sound-effects/{slug}/"
        try:
            html = http_get(url)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                print(f"[{label}] skip 404 category: {slug}", flush=True)
            else:
                print(f"[{label}] skip {slug}: HTTP {e.code}", flush=True)
            time.sleep(0.25)
            continue
        except Exception as e:
            print(f"[{label}] skip {slug}: {e}", flush=True)
            time.sleep(0.25)
            continue
        n = 0
        for m in pat.finditer(html):
            ids.add(int(m.group(1)))
            n += 1
        print(f"[{label}] {slug}: {n} links on page, cumulative unique {len(ids)}", flush=True)
        time.sleep(0.35)
    return ids


def collect_music_ids() -> set[int]:
    ids: set[int] = set()
    pat = re.compile(r"/free-stock-music/download/(\d+)/")
    for tag in MUSIC_TAG_SLUGS:
        url = f"https://mixkit.co/free-stock-music/tag/{tag}/"
        try:
            html = http_get(url)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                print(f"[music] skip 404 tag: {tag}", flush=True)
            else:
                print(f"[music] skip {tag}: HTTP {e.code}", flush=True)
            time.sleep(0.25)
            continue
        except Exception as e:
            print(f"[music] skip {tag}: {e}", flush=True)
            time.sleep(0.25)
            continue
        n = 0
        for m in pat.finditer(html):
            ids.add(int(m.group(1)))
            n += 1
        print(f"[music] {tag}: {n} links on page, cumulative unique {len(ids)}", flush=True)
        time.sleep(0.35)
    return ids


def download_file(url: str, dest: Path, timeout: float = 120.0) -> bool:
    if _curl_download(url, dest, timeout=timeout):
        return True
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r, tmp.open("wb") as f:
            while True:
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                f.write(chunk)
        tmp.replace(dest)
        return True
    except Exception:
        tmp.unlink(missing_ok=True)
        return False


def main() -> None:
    ap = argparse.ArgumentParser(description="Download Mixkit SFX + music into library folders.")
    ap.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "audio" / "_incoming",
        help="Output root (default: video-work/audio/_incoming; then organize + classify)",
    )
    ap.add_argument("--skip-sfx", action="store_true", help="Skip full short-SFX crawl (keeps 提示音规模不变)")
    ap.add_argument(
        "--sfx-slugs",
        nargs="*",
        default=None,
        metavar="SLUG",
        help=(
            "只抓取这些 Mixkit SFX 分类页（URL 中 free-sound-effects/<slug>/），例如：typewriter click。"
            "不传则使用内置全部分类列表。"
        ),
    )
    ap.add_argument(
        "--ambient-sfx",
        action="store_true",
        help="Download only ambience/atmosphere SFX into ambient_sfx/ (beds, wind, rain, etc.)",
    )
    ap.add_argument("--skip-music", action="store_true")
    ap.add_argument("--sleep", type=float, default=0.15, help="Seconds between CDN requests")
    args = ap.parse_args()

    root: Path = args.root
    root.mkdir(parents=True, exist_ok=True)
    sfx_dir = root / "sfx"
    ambient_dir = root / "ambient_sfx"
    music_dir = root / "music"
    lic = root / "SOURCE_AND_LICENSE.txt"
    lic.write_text(
        "Mixkit — free stock sound effects and music\n"
        "https://mixkit.co/\n\n"
        "SFX license: https://mixkit.co/license/#sfxFree\n"
        "Music license: https://mixkit.co/license/#musicFree\n\n"
        "Files in this folder were downloaded from Mixkit CDN for local offline use.\n"
        "Staging subfolders: sfx/, ambient_sfx/, music/ — run pipeline_02_library_mixkit_classify.py to place files under audio/<tag>/.\n",
        encoding="utf-8",
    )

    if not args.skip_sfx:
        sfx_use = args.sfx_slugs if args.sfx_slugs is not None else None
        if sfx_use is not None and len(sfx_use) == 0:
            raise SystemExit("--sfx-slugs 需要至少一个 slug，例如：--sfx-slugs typewriter")
        sfx_ids = sorted(collect_sfx_ids(sfx_use, label="sfx"))
        print(f"\n[sfx] downloading {len(sfx_ids)} unique wav files -> {sfx_dir}", flush=True)
        ok = fail = 0
        for i, sid in enumerate(sfx_ids, 1):
            dest = sfx_dir / f"mixkit-sfx-{sid}.wav"
            if dest.exists() and dest.stat().st_size > 0:
                ok += 1
                continue
            url = f"https://assets.mixkit.co/active_storage/sfx/{sid}/{sid}.wav"
            if download_file(url, dest):
                ok += 1
            else:
                fail += 1
                print(f"  [fail] sfx id={sid}", flush=True)
            if i % 50 == 0:
                print(f"  ... progress {i}/{len(sfx_ids)} (ok={ok} fail={fail})", flush=True)
            time.sleep(args.sleep)
        print(f"[sfx] done ok={ok} fail={fail}", flush=True)

    if args.ambient_sfx:
        amb_ids = sorted(collect_sfx_ids(BACKGROUND_SFX_SLUGS, label="ambient"))
        print(
            f"\n[ambient_sfx] downloading {len(amb_ids)} unique wav files -> {ambient_dir}",
            flush=True,
        )
        ok = fail = 0
        for i, sid in enumerate(amb_ids, 1):
            dest = ambient_dir / f"mixkit-ambient-{sid}.wav"
            if dest.exists() and dest.stat().st_size > 0:
                ok += 1
                continue
            url = f"https://assets.mixkit.co/active_storage/sfx/{sid}/{sid}.wav"
            if download_file(url, dest):
                ok += 1
            else:
                fail += 1
                print(f"  [fail] ambient sfx id={sid}", flush=True)
            if i % 40 == 0:
                print(f"  ... progress {i}/{len(amb_ids)} (ok={ok} fail={fail})", flush=True)
            time.sleep(args.sleep)
        print(f"[ambient_sfx] done ok={ok} fail={fail}", flush=True)

    if not args.skip_music:
        music_ids = sorted(collect_music_ids())
        print(f"\n[music] downloading {len(music_ids)} unique mp3 files -> {music_dir}", flush=True)
        ok = fail = 0
        for i, mid in enumerate(music_ids, 1):
            dest = music_dir / f"mixkit-music-{mid}.mp3"
            if dest.exists() and dest.stat().st_size > 0:
                ok += 1
                continue
            url = f"https://assets.mixkit.co/music/{mid}/{mid}.mp3"
            if download_file(url, dest):
                ok += 1
            else:
                fail += 1
                print(f"  [fail] music id={mid}", flush=True)
            if i % 30 == 0:
                print(f"  ... progress {i}/{len(music_ids)} (ok={ok} fail={fail})", flush=True)
            time.sleep(args.sleep)
        print(f"[music] done ok={ok} fail={fail}", flush=True)

    print(f"\nOutput: {root}")


if __name__ == "__main__":
    main()
