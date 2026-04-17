#!/usr/bin/env python3
"""
Rename Mixkit downloads to semantic filenames (English slug + id) and write manifest.json.

Titles are scraped from Mixkit list pages (same categories/tags as pipeline_01_library_mixkit_download.py).
"""

from __future__ import annotations

import argparse
import html
import json
import re
import subprocess
import time
import unicodedata
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
import sys

if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import pipeline_01_library_mixkit_download as mix_dl

UA = mix_dl.UA

ITEM_CARD_RE = re.compile(
    r'<div\s+class="item-grid-card[^"]*"[^>]*>'
    r"[\s\S]*?"
    r'data-audio-player-item-id-value="(\d+)"'
    r"[\s\S]*?"
    r'<h2 class="item-grid-card__title">\s*([\s\S]*?)\s*</h2>',
    re.IGNORECASE,
)

OLD_NAME_RE = re.compile(
    r"^mixkit-(?:sfx|ambient|music)-(\d+)\.(wav|mp3)$",
    re.IGNORECASE,
)

ID_TAIL_RE = re.compile(r"^mixkit-.+-(\d+)\.(wav|mp3)$", re.IGNORECASE)


def slug_from_semantic_filename(name: str) -> str | None:
    m = re.match(r"^mixkit-(.+)-(\d+)\.(wav|mp3)$", name, re.IGNORECASE)
    if not m:
        return None
    base = m.group(1).lower()
    if base in ("sfx", "ambient", "music"):
        return None
    return m.group(1)


def curl_get(url: str, timeout: float = 60.0) -> str:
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
        raise RuntimeError(r.stderr.strip() or f"curl failed {r.returncode} for {url}")
    return r.stdout


def slugify(title: str, max_len: int = 72) -> str:
    t = html.unescape(title.strip())
    t = unicodedata.normalize("NFKD", t)
    t = t.encode("ascii", "ignore").decode("ascii")
    t = t.lower()
    t = re.sub(r"[^a-z0-9]+", "-", t)
    t = re.sub(r"-+", "-", t).strip("-")
    if len(t) > max_len:
        t = t[:max_len].rstrip("-")
    return t or "untitled"


def parse_cards(page_html: str) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    for m in ITEM_CARD_RE.finditer(page_html):
        iid = int(m.group(1))
        title = re.sub(r"\s+", " ", m.group(2)).strip()
        if title:
            out.append((iid, title))
    return out


def build_sfx_metadata(
    slug_filter: list[str] | None = None,
) -> tuple[dict[int, str], dict[int, list[str]]]:
    titles: dict[int, str] = {}
    tags: dict[int, list[str]] = {}
    if slug_filter is not None:
        if len(slug_filter) == 0:
            raise SystemExit("--sfx-slugs 需要至少一个 slug，例如：--sfx-slugs typewriter click")
        slugs = list(dict.fromkeys(slug_filter))
    else:
        slugs = list(dict.fromkeys(mix_dl.SFX_CATEGORY_SLUGS + mix_dl.BACKGROUND_SFX_SLUGS))
    for slug in slugs:
        url = f"https://mixkit.co/free-sound-effects/{slug}/"
        try:
            html_page = curl_get(url)
        except Exception as e:
            print(f"[sfx] skip {slug}: {e}", flush=True)
            time.sleep(0.2)
            continue
        cards = parse_cards(html_page)
        for iid, title in cards:
            if iid not in titles or len(title) > len(titles[iid]):
                titles[iid] = title
            tags.setdefault(iid, []).append(slug)
        print(f"[sfx] {slug}: parsed {len(cards)} cards", flush=True)
        time.sleep(0.35)
    for iid in tags:
        tags[iid] = sorted(set(tags[iid]))
    return titles, tags


def build_music_metadata() -> tuple[dict[int, str], dict[int, list[str]]]:
    titles: dict[int, str] = {}
    tags: dict[int, list[str]] = {}
    for tag in mix_dl.MUSIC_TAG_SLUGS:
        url = f"https://mixkit.co/free-stock-music/tag/{tag}/"
        try:
            html_page = curl_get(url)
        except Exception as e:
            print(f"[music] skip {tag}: {e}", flush=True)
            time.sleep(0.2)
            continue
        cards = parse_cards(html_page)
        for iid, title in cards:
            if iid not in titles or len(title) > len(titles[iid]):
                titles[iid] = title
            tags.setdefault(iid, []).append(tag)
        print(f"[music] {tag}: parsed {len(cards)} cards", flush=True)
        time.sleep(0.35)
    for iid in tags:
        tags[iid] = sorted(set(tags[iid]))
    return titles, tags


def target_name(kind: str, iid: int, title: str | None) -> str:
    base = slugify(title) if title else "unknown"
    ext = ".mp3" if kind == "music" else ".wav"
    return f"mixkit-{base}-{iid}{ext}"


def file_mixkit_id(name: str) -> int | None:
    m = OLD_NAME_RE.match(name)
    if m:
        return int(m.group(1))
    m = ID_TAIL_RE.match(name)
    return int(m.group(1)) if m else None


def collect_legacy_files(root: Path) -> list[tuple[Path, str, int]]:
    """Files still named mixkit-sfx|ambient|music-{id}."""
    rows: list[tuple[Path, str, int]] = []
    for sub, kind in (
        (root / "sfx", "sfx"),
        (root / "ambient_sfx", "ambient"),
        (root / "music", "music"),
    ):
        if not sub.is_dir():
            continue
        for p in sub.iterdir():
            if not p.is_file():
                continue
            if p.name.endswith(".part"):
                continue
            m = OLD_NAME_RE.match(p.name)
            if m:
                rows.append((p, kind, int(m.group(1))))
    return rows


def collect_all_mixkit_files(root: Path) -> list[tuple[Path, str, int]]:
    """All mixkit-* audio files under sfx / ambient_sfx / music."""
    rows: list[tuple[Path, str, int]] = []
    for sub, kind in (
        (root / "sfx", "sfx"),
        (root / "ambient_sfx", "ambient"),
        (root / "music", "music"),
    ):
        if not sub.is_dir():
            continue
        for p in sorted(sub.iterdir()):
            if not p.is_file():
                continue
            if p.name.endswith(".part"):
                continue
            if not p.name.lower().startswith("mixkit-"):
                continue
            if p.suffix.lower() not in (".wav", ".mp3"):
                continue
            iid = file_mixkit_id(p.name)
            if iid is None:
                continue
            rows.append((p, kind, iid))
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description="Rename Mixkit files to slug-from-title + id.")
    ap.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "audio" / "_incoming",
        help="Mixkit staging dir: video-work/audio/_incoming (sfx / ambient_sfx / music)",
    )
    ap.add_argument(
        "--apply",
        action="store_true",
        help="Perform renames (default: dry-run, print summary only)",
    )
    ap.add_argument(
        "--sfx-slugs",
        nargs="*",
        default=None,
        metavar="SLUG",
        help="只抓取这些 SFX 分类页的标题/标签（与 pipeline_01 的 --sfx-slugs 一致）。"
        "建议打字机批次：--sfx-slugs typewriter click（click 优先作 primary_tag，与 audio/click 一致）。",
    )
    ap.add_argument(
        "--skip-music",
        action="store_true",
        help="不抓取音乐标签（仅整理 SFX 时可加，加快执行）。",
    )
    args = ap.parse_args()
    root: Path = args.root
    if not root.is_dir():
        raise SystemExit(f"Missing directory: {root}")

    print("Fetching Mixkit page metadata (this may take a few minutes)...", flush=True)
    sfx_titles, sfx_tags = build_sfx_metadata(args.sfx_slugs)
    if args.skip_music:
        music_titles, music_tags = {}, {}
    else:
        music_titles, music_tags = build_music_metadata()

    legacy = collect_legacy_files(root)
    if not legacy:
        print("No legacy mixkit-sfx|ambient|music-{id} files to rename.", flush=True)

    planned: list[tuple[Path, Path, int, str | None, str, list[str]]] = []
    for path, kind, iid in legacy:
        if kind == "music":
            title = music_titles.get(iid)
            tag_list = music_tags.get(iid, [])
            mkind = "music"
        else:
            title = sfx_titles.get(iid)
            tag_list = sfx_tags.get(iid, [])
            mkind = "ambient_sfx" if kind == "ambient" else "sfx"
        new_name = target_name("music" if kind == "music" else "sfx", iid, title)
        dest = path.parent / new_name
        planned.append((path, dest, iid, title, mkind, tag_list))

    # Resolve same-dir collisions (same slug+id should be identical path).
    seen_dest: dict[Path, Path] = {}
    for path, dest, iid, title, mkind, tag_list in planned:
        if dest in seen_dest and seen_dest[dest] != path:
            print(f"[warn] duplicate target {dest.name} from {path.name}", flush=True)
        seen_dest[dest] = path

    missing_title = sum(1 for _, _, _, t, _, _ in planned if not t)
    print(
        f"\nLegacy renames planned: {len(planned)}, missing title on Mixkit pages: {missing_title}",
        flush=True,
    )
    for path, dest, iid, title, mkind, tag_list in planned[:15]:
        print(f"  {path.name} -> {dest.name}", flush=True)
    if len(planned) > 15:
        print(f"  ... and {len(planned) - 15} more", flush=True)

    manifest: list[dict] = []
    all_files = collect_all_mixkit_files(root)
    # After --apply, paths on disk update; build manifest from planned renames + untouched files.
    rename_map = {p.resolve(): d.resolve() for p, d, *_ in planned}

    def manifest_path_for(p: Path) -> Path:
        return rename_map.get(p.resolve(), p.resolve())

    for path, kind, iid in all_files:
        final_path = manifest_path_for(path)
        if kind == "music":
            title = music_titles.get(iid)
            tag_list = music_tags.get(iid, [])
            mkind = "music"
        else:
            title = sfx_titles.get(iid)
            tag_list = sfx_tags.get(iid, [])
            mkind = "ambient_sfx" if kind == "ambient" else "sfx"
        slug_part = (
            slugify(title)
            if title
            else (slug_from_semantic_filename(final_path.name) or "unknown")
        )
        tag_list_sorted = sorted(set(tag_list))
        primary = tag_list_sorted[0] if tag_list_sorted else "uncategorized"
        manifest.append(
            {
                "id": iid,
                "kind": mkind,
                "title": title or "",
                "slug": slug_part,
                "filename": final_path.name,
                "tags": tag_list_sorted,
                "primary_tag": primary,
            }
        )

    manifest.sort(key=lambda x: (x["kind"], x.get("primary_tag", ""), x["filename"]))
    manifest_path = root / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\nWrote {manifest_path} ({len(manifest)} audio entries)", flush=True)

    if not args.apply:
        print("\nDry-run only. Re-run with --apply to rename files.", flush=True)
        return

    for path, dest, _, _, _, _ in planned:
        if path.resolve() == dest.resolve():
            continue
        if dest.exists() and dest != path:
            print(f"[skip] target exists: {dest}", flush=True)
            continue
        path.rename(dest)
        print(f"renamed: {path.name} -> {dest.name}", flush=True)

    print("\nDone.", flush=True)


if __name__ == "__main__":
    main()
