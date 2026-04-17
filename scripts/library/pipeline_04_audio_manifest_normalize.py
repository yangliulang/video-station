#!/usr/bin/env python3
"""
Normalize audio library manifest JSON files (same schema everywhere under ``audio/``):

  - Set ``path`` to the canonical relative path ``{primary_tag}/{filename}`` (under ``audio/``),
    so you can grep / search the manifest the same as before; it is derived, not hand-maintained.
  - Set ``zh_note`` for Coverr tracks from slug→中文说明表。
  - Fix known bad zh_note (see ``MIXKIT_ZH_FIX_BY_ID``).

Scans ``video-work/audio/`` recursively for ``manifest.json`` files that look like
library manifests (JSON array of objects with ``filename`` + ``tags``/``primary_tag``).

Idempotent.

Run: python3 scripts/library/pipeline_04_audio_manifest_normalize.py
Run one file: python3 ... --manifest audio/manifest.json
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

VIDEO_WORK = Path(__file__).resolve().parents[2]
AUDIO_ROOT = VIDEO_WORK / "audio"

# Coverr slug（与 manifest 中 slug 一致）→ 中文短说明（不含书名号前缀，脚本会加「【配乐】」）
COVERR_ZH_BY_SLUG: dict[str, str] = {
    "the-unbeatable-empire-jfcySK": "无敌帝国",
    "16-powerful-trailer-CKUcLB": "强劲预告片氛围",
    "when-all-hope-is-gone-7Pu0cn": "希望殆尽",
    "learning-to-fly-again-qspAvZ": "再度学飞",
    "coverrco-heavenly-feelings-HNh74G": "天国般的感觉",
    "particles-oTmPGA": "微粒漂浮",
    "enchanted-land-07XNvc": "魔法之地",
    "09-the-color-of-space-HGrgoz": "太空之色",
    "left-behind-Qe9qNf": "被留下的人",
    "song-3-pop-1-mix-1-fjpG5p": "流行混音小品 3",
    "whispers-in-the-attic-LXVdMK": "阁楼低语",
    "song-13-battle-cry-cinematic-4-mix-1-5j7mW3": "战吼·电影感混音",
    "02-times-of-fantasy-QY7qN1": "奇幻时光",
    "a-look-at-the-sky-xEdhi6": "仰望天空",
    "at-the-gates-of-hell-bSa9DR": "地狱之门",
    "song-14-castle-on-the-hill-cinematic-5-mix-1-trNr5S": "山上城堡·电影感",
    "walk-in-the-park-fmDUlp": "公园漫步",
    "glory-after-battle-Tz4BMr": "战后荣光",
    "song-12-monolith-ambient-4-mix-2-ozGFbG": "巨石·氛围混音",
    "a-piano-for-travel-OgNcjz": "旅途钢琴",
    "08-intensive-care-XTxHvq": "重症监护",
    "land-of-elves-FPgXhN": "精灵之地",
    "monster-attack-Y0iLl7": "怪物来袭",
    "song-4-cinematic-1-mix-1-WAWxZE": "电影感混音 4",
    "mysterious-chest-xAZMyv": "神秘宝箱",
    "close-to-apocalypse-fSQ82z": "濒临末日",
    "psychopath-QmAJXt": "冷血偏执",
    "15-garden-adventures-CDB7Gw": "花园奇遇",
    "high-your-love-tE8Qzo": "炽热之爱",
    "deep-peace-CSTeWp": "深层宁静",
    "epic-battle-WFaokC": "史诗战斗",
    "02-discover-JK3DMw": "发现之旅",
    "song-1-ambient-1-mix-1-OCpc63": "氛围混音 1",
    "throne-of-blood-tsouNm": "血王座",
    "love-is-like-jazz-hs6Rze": "爱如爵士",
    "enjoying-life-crdownload-wav-6GlXEb": "享受生活",
    "rainforest-KFDBZE": "雨林",
    "14-war-of-the-future-v7nXa9": "未来之战",
    "a-hero-s-adventure-7GHPkx": "英雄历险",
    "alien-world-54lwuH": "异星世界",
    "coverrco-fall-MQhure": "深秋",
    "flowers--GDagBX": "花",
    "song-11-medieval-cinematic-3-mix-1-D1OMTh": "中世纪·电影感混音",
    "01-our-world-6UwFNM": "我们的世界",
    "movies-are-my-life-aL0u4I": "电影人生",
    "what-awaits-in-the-dark-2kG5h0": "黑暗中等待之物",
    "15-lies-that-are-not-forgotten-eJTPoD": "未曾忘却的谎言",
    "transcendental-discovery-gFJHBb": "超验发现",
    "moonshine-l8iMYu": "月光私酿",
    "08-cinematic-visions-wdPqT9": "电影感幻景",
    "an-alliance-for-war-KegNtv": "战争同盟",
    "10-the-final-scene-BiU7PD": "终幕",
    "sundance-vTvUXb": "日光之舞",
    "murder-in-london-ODG82Z": "伦敦谜案",
    "inside-the-temple-xBE3V3": "神殿深处",
    "03-jungle-expedition-IJWG38": "丛林远征",
    "prepare-for-battle-ZzZzsJ": "备战",
    "sad-memories-rf02ZC": "伤感回忆",
    "cosmic-exploration-xhr2OR": "宇宙探索",
    "18-relaxing-MHnlgl": "放松舒缓",
    "night-on-mars-gZU82s": "火星之夜",
    "14-tension-scene-Q9JhvP": "紧张场景",
    "09-the-last-epic-legend-4nML53": "最后的史诗传说",
    "running-to-survive-bWQneF": "奔命求生",
    "virtual-grid--qZ3KLa": "虚拟网格",
    "sorcery-pgYsqX": "巫术",
    "the-elven-forest-tLqTQ2": "精灵森林",
    "dark-entries-n4GG3j": "黑暗入口",
    "tension-evjLX6": "张力铺垫",
    "the-slain-dragon-oXRcIn": "屠龙之后",
    "the-town-festival-koMhs4": "小镇节庆",
    "last-time-i-saw-her-dxAISt": "最后一次见她",
    "08-lotus-flower-mDp10e": "莲花",
    "song-6-farewell-cinematic-2-mix-1-MHBDqL": "告别·电影感混音",
    "23-disturbing-night-99YEKG": "不安之夜",
}

# id → 修正后的 zh_note（整条替换）
MIXKIT_ZH_FIX_BY_ID: dict[int | str, str] = {
    902: "【音效】科幻水滴哔哔声",
}


def _is_hash_like_segment(seg: str) -> bool:
    if not seg or len(seg) < 4 or len(seg) > 12:
        return False
    if not re.match(r"^[a-zA-Z0-9]+$", seg):
        return False
    if any(ch.isdigit() for ch in seg):
        return True
    if any(ch.isupper() for ch in seg) and any(ch.islower() for ch in seg) and len(seg) >= 5:
        return True
    if seg.isalpha() and seg.isupper() and 5 <= len(seg) <= 8:
        return True
    return False


def _normalize_hyphens(s: str) -> str:
    s = re.sub(r"-+", "-", s.strip())
    return s.strip("-")


def _strip_trailing_hash_segments(slug: str) -> str:
    slug = _normalize_hyphens(slug)
    if not slug:
        return ""
    parts = [p for p in slug.split("-") if p != ""]
    while len(parts) > 1 and _is_hash_like_segment(parts[-1]):
        parts.pop()
    return "-".join(parts)


def coverr_slug_norm(slug: str) -> str:
    """Match legacy dict keys to cleaned slugs (after pipeline_05 rename)."""
    s = _strip_trailing_hash_segments(slug.strip())
    s = re.sub(r"^coverrco-", "", s, flags=re.I)
    s = re.sub(r"^\d{1,2}-", "", s)
    return _normalize_hyphens(s)


def canonical_relpath(entry: dict) -> str | None:
    """Relative path under ``audio/``: ``primary_tag/filename``."""
    fn = entry.get("filename")
    if not isinstance(fn, str) or not fn.strip():
        return None
    pt = entry.get("primary_tag")
    tags = entry.get("tags") or []
    if not pt:
        if isinstance(tags, list) and tags:
            pt = sorted(str(t) for t in tags)[0]
        else:
            pt = "uncategorized"
    return f"{pt}/{fn}".replace("\\", "/")


def coverr_zh_note(slug: str) -> str:
    s = slug.strip()
    core = COVERR_ZH_BY_SLUG.get(s)
    if not core:
        sn = coverr_slug_norm(s)
        for k, v in COVERR_ZH_BY_SLUG.items():
            if coverr_slug_norm(k) == sn:
                core = v
                break
    if not core:
        tail = _strip_trailing_hash_segments(s)
        tail = re.sub(r"^coverrco-", "", tail, flags=re.I)
        tail = re.sub(r"^\d{1,2}-", "", tail)
        core = _normalize_hyphens(tail).replace("-", " ").strip() or s[:40]
    return f"【配乐】{core}"


def normalize_entry(e: dict) -> dict:
    out = dict(e)
    rp = canonical_relpath(out)
    if rp:
        out["path"] = rp
    # Coverr
    if out.get("kind") == "coverr_music":
        slug = str(out.get("slug") or "")
        out["zh_note"] = coverr_zh_note(slug)
    # 已知 Mixkit 错译修正
    eid = out.get("id")
    if eid in MIXKIT_ZH_FIX_BY_ID:
        out["zh_note"] = MIXKIT_ZH_FIX_BY_ID[eid]
    return out


def is_audio_library_manifest(data: object) -> bool:
    if not isinstance(data, list) or not data:
        return False
    e0 = data[0]
    if not isinstance(e0, dict) or "filename" not in e0:
        return False
    return "tags" in e0 or "primary_tag" in e0


def discover_manifests(scan_root: Path) -> list[Path]:
    """All ``manifest.json`` under scan_root that parse as library manifests."""
    out: list[Path] = []
    if not scan_root.is_dir():
        return out
    for p in sorted(scan_root.rglob("manifest.json")):
        if not p.is_file():
            continue
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if is_audio_library_manifest(raw):
            out.append(p)
    return out


def process_file(manifest_path: Path) -> tuple[int, int, int]:
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"Not a JSON array: {manifest_path}")
    out = [normalize_entry(dict(e)) if isinstance(e, dict) else e for e in raw]
    manifest_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    n_cov = sum(1 for e in out if isinstance(e, dict) and e.get("kind") == "coverr_music")
    n_with_path = sum(1 for e in out if isinstance(e, dict) and e.get("path"))
    return len(out), n_with_path, n_cov


def main() -> None:
    ap = argparse.ArgumentParser(description="Normalize audio library manifest.json files.")
    ap.add_argument(
        "--root",
        type=Path,
        default=AUDIO_ROOT,
        help=f"Scan this tree for manifest.json (default: {AUDIO_ROOT})",
    )
    ap.add_argument(
        "--manifest",
        type=Path,
        action="append",
        default=[],
        metavar="PATH",
        help="Extra manifest to process (repeatable). Paths relative to CWD are resolved.",
    )
    args = ap.parse_args()
    scan_root = args.root.resolve()
    paths: list[Path] = []
    paths.extend(discover_manifests(scan_root))
    for m in args.manifest:
        p = m if m.is_absolute() else Path.cwd() / m
        p = p.resolve()
        if p.is_file() and p not in paths:
            paths.append(p)

    if not paths:
        raise SystemExit(f"No library manifest.json found under {scan_root}")

    total = 0
    for p in paths:
        try:
            n_ent, n_with_path, n_cov = process_file(p)
        except (OSError, json.JSONDecodeError, ValueError) as e:
            print(f"[skip] {p}: {e}")
            continue
        try:
            rel = p.relative_to(VIDEO_WORK)
        except ValueError:
            rel = p
        print(
            f"OK {rel}: entries={n_ent}, with path= primary_tag/filename: {n_with_path}, coverr zh_note rows={n_cov}"
        )
        total += 1
    print(f"Done. Processed {total} file(s).")


if __name__ == "__main__":
    main()
