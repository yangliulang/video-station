#!/usr/bin/env python3
"""把定稿口播稿写入 scene JSON5 的 scenes[].text / tts_text。

默认目标是 scene/test.json5。

**默认增量 patch（保护 T2A 缓存）**：
  口播段落数与现有分镜数一致时，只改文字有变化的分镜；
  未改动的分镜原样保留（含 audio / hotwords / hooks / render_continue 等），
  以便 MiniMax T2A 等按旁白指纹走缓存。

用法（在 video-work/ 下）：

  # 预览：哪些镜会改、哪些会保留
  python3 scripts/topic/replace_spoken_into_scene.py \\
    --spoken ../RemationCat/spoken/2026-07-25_标题/2026-07-25_标题.md \\
    --dry-run

  # 正式增量写入（先备份）
  python3 scripts/topic/replace_spoken_into_scene.py \\
    --spoken ../RemationCat/spoken/2026-07-25_标题/2026-07-25_标题.md \\
    --scene scene/test.json5 \\
    --backup

  # 整篇重建分镜（会丢掉未改镜上的缓存友好字段；新片首写可用）
  python3 scripts/topic/replace_spoken_into_scene.py \\
    --spoken ... --rebuild --backup

分段规则：
  1. 若口播含 ### Scene 001 标题，按该标题拆
  2. 否则按空行段落拆（RemationCat spoken/ 默认写法）
  3. 可选 --max-chars 再把过长段落切小；--merge-short 合并过短段落

MiniMax 行内注音（如 GOAL(ɡoʊl)、MemOS(ˈmɛmoʊs)）：
字幕 text 自动剥掉括号注音；tts_text 保留 GOAL 类注音，但剥掉 MemOS(…)
（避免 IPA 被连读两遍）。MemOS 正确注音应走 pronunciation_dict。
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from datetime import date as date_cls
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parents[1]
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SCRIPTS_DIR / "common"))

from load_json_config import dump_json_config, load_json_config  # noqa: E402

SCENE_HEADER_RE = re.compile(
    r"^###\s*Scene\s+0*(\d+)\s*$", re.MULTILINE | re.IGNORECASE
)
# MiniMax 行内发音：词后英文小括号内的 IPA / 拼音注音（字幕需剥掉）
PRONUNCIATION_RE = re.compile(
    r"(GOAL|MemOS)\("
    r"[^)]+"
    r"\)"
)
DEFAULT_SCENE = ROOT / "scene" / "test.json5"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="将定稿口播稿写入 scene JSON5（默认只 patch 有改动的分镜）。"
    )
    parser.add_argument(
        "--spoken",
        required=True,
        help="口播稿路径（.md）。支持空行分段或 ### Scene NNN。",
    )
    parser.add_argument(
        "--scene",
        default=str(DEFAULT_SCENE),
        help=f"目标 scene JSON5，默认 {DEFAULT_SCENE}",
    )
    parser.add_argument(
        "--output-name",
        help="覆盖根级 output_name；默认不改（patch）；--rebuild 时从口播文件名推断",
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=0,
        help="单镜最大字数；>0 时按句号切分过长段落。默认 0 表示不切。",
    )
    parser.add_argument(
        "--merge-short",
        type=int,
        default=0,
        help="短于该字数的段落并入下一段；默认 0 表示不合并。",
    )
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="整篇重建 scenes[]（旧默认行为）。分镜数变化时也须用此选项。",
    )
    parser.add_argument(
        "--keep-extra-fields",
        action="store_true",
        help="仅 --rebuild：按序号保留旧分镜除 text/tts_text/render_* 外的字段。",
    )
    parser.add_argument(
        "--backup",
        action="store_true",
        help="写盘前把目标复制为 *.bak.json5",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只打印将改/将留的分镜，不写文件。",
    )
    return parser.parse_args()


def collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def strip_pronunciation(text: str) -> str:
    """字幕用：剥掉 MiniMax 行内注音，保留词面。"""
    return PRONUNCIATION_RE.sub(r"\1", text)


def tts_pronunciation_text(text: str) -> str:
    """
    供 TTS 的注音稿。

    MiniMax 正确注音应走 pronunciation_dict.tone（如 MemOS/(ˈmɛmoʊs)），
    行内 MemOS(ˈmɛmoʊs) 会被当成「词 + 再读一遍 IPA」，听起来像念了两遍。
    因此 MemOS 的行内 IPA 在送 TTS 前剥掉；GOAL(ɡoʊl) 等其它注音仍保留。
    """
    return re.sub(r"MemOS\([^)]*\)", "MemOS", text)


def narration_pair(block: str) -> tuple[str, str | None]:
    """返回 (字幕 text, 可选 tts_text)。有注音时 tts_text 为 TTS 安全稿。"""
    clean = strip_pronunciation(block)
    tts = tts_pronunciation_text(block)
    if tts != clean:
        return clean, tts
    if clean != block:
        # 仅 MemOS 注音被剥掉后与字幕相同，无需单独 tts_text
        return clean, None
    return clean, None


def parse_spoken_blocks(text: str) -> tuple[str, list[str]]:
    """解析口播：返回 (标题推断, 分镜正文列表)。"""
    text = text.replace("\r\n", "\n").strip()
    if not text:
        return "", []

    title = ""
    lines = text.splitlines()
    if lines:
        first = lines[0].strip()
        if first.startswith("#"):
            title = first.lstrip("#").strip()

    matches = list(SCENE_HEADER_RE.finditer(text))
    if matches:
        blocks: list[str] = []
        for idx, m in enumerate(matches):
            start = m.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
            chunk = collapse_ws(text[start:end])
            if chunk:
                blocks.append(chunk)
        if blocks:
            return title or derive_title_from_blocks(blocks), blocks

    body = text
    if title:
        n = text.find("\n")
        body = text[n + 1 :] if n != -1 else ""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", body) if p.strip()]
    cleaned: list[str] = []
    for p in paragraphs:
        if p.lstrip().startswith("#"):
            continue
        # 灰色引用块（> 参考图 / 剪辑备注）不进 TTS
        if all(
            line.lstrip().startswith(">")
            for line in p.splitlines()
            if line.strip()
        ):
            continue
        one = collapse_ws(p)
        if one:
            cleaned.append(one)
    if not cleaned:
        fallback = collapse_ws(body)
        if fallback:
            cleaned = [fallback]
    return title or derive_title_from_blocks(cleaned), cleaned


def derive_title_from_blocks(blocks: list[str]) -> str:
    if not blocks:
        return "未命名主题"
    first = blocks[0]
    clause = re.split(r"[。！？!?]", first)[0].strip()
    return clause[:40] if clause else first[:40]


def split_long_block(block: str, max_chars: int) -> list[str]:
    if max_chars <= 0 or len(block) <= max_chars:
        return [block]
    sentences = [s.strip() for s in re.split(r"(?<=[。！？!?])", block) if s.strip()]
    if not sentences:
        return [block]
    out: list[str] = []
    buf = ""
    for sent in sentences:
        candidate = f"{buf}{sent}" if buf else sent
        if buf and len(candidate) > max_chars:
            out.append(buf)
            buf = sent
        else:
            buf = candidate
    if buf:
        out.append(buf)
    return out or [block]


def merge_short_blocks(blocks: list[str], min_chars: int) -> list[str]:
    if min_chars <= 0 or len(blocks) <= 1:
        return blocks
    merged: list[str] = []
    i = 0
    while i < len(blocks):
        cur = blocks[i]
        while i + 1 < len(blocks) and len(cur) < min_chars:
            i += 1
            cur = f"{cur}{blocks[i]}"
        merged.append(cur)
        i += 1
    return merged


def infer_output_name(spoken_path: Path, title: str) -> str:
    stem = spoken_path.stem
    m = re.match(r"^(\d{4}-\d{2}-\d{2})_(.+)$", stem)
    if m:
        date_str, topic = m.group(1), m.group(2).strip()
        return f"{date_str}/{topic}/video.mp4"
    date_str = date_cls.today().isoformat()
    topic = title.strip() or stem
    topic = re.sub(r"^(\d{4}-\d{2}-\d{2})_", "", topic)
    return f"{date_str}/{topic}/video.mp4"


def scene_narration_keys(scene: dict[str, Any]) -> tuple[str, str | None]:
    """现有分镜的 (text, tts_text|None)，用于与口播对比。"""
    text = str(scene.get("text") or "").strip()
    raw_tts = scene.get("tts_text")
    if isinstance(raw_tts, str) and raw_tts.strip():
        tts = raw_tts.strip()
        if tts == text:
            return text, None
        return text, tts
    return text, None


def apply_narration(scene: dict[str, Any], text: str, tts_text: str | None) -> dict[str, Any]:
    """只改旁白字段；其它键原样保留。"""
    out = dict(scene)
    out["text"] = text
    if tts_text is not None:
        out["tts_text"] = tts_text
    else:
        out.pop("tts_text", None)
    return out


def patch_scenes(
    blocks: list[str],
    old_scenes: list,
) -> tuple[list[dict[str, Any]], list[int], list[int]]:
    """按序号增量更新。返回 (scenes, changed_1based, kept_1based)。"""
    if len(blocks) != len(old_scenes):
        raise ValueError(
            f"口播段落数 {len(blocks)} 与现有分镜数 {len(old_scenes)} 不一致；"
            "请先调整分段，或改用 --rebuild 整篇重建。"
        )
    scenes: list[dict[str, Any]] = []
    changed: list[int] = []
    kept: list[int] = []
    for idx, block in enumerate(blocks):
        text, tts = narration_pair(block)
        old = old_scenes[idx] if isinstance(old_scenes[idx], dict) else {}
        old_text, old_tts = scene_narration_keys(old)
        if old_text == text and old_tts == tts:
            scenes.append(dict(old))
            kept.append(idx + 1)
            continue
        scenes.append(apply_narration(old, text, tts))
        changed.append(idx + 1)
    return scenes, changed, kept


def rebuild_scenes(
    blocks: list[str],
    old_scenes: list,
    *,
    keep_extra_fields: bool,
) -> list[dict[str, Any]]:
    scenes: list[dict[str, Any]] = []
    for idx, block in enumerate(blocks):
        text, tts = narration_pair(block)
        if keep_extra_fields and idx < len(old_scenes) and isinstance(old_scenes[idx], dict):
            preserved = {
                k: v
                for k, v in old_scenes[idx].items()
                if k
                not in {
                    "text",
                    "tts_text",
                    "render_continue",
                    "render_break",
                }
            }
            scene = apply_narration(preserved, text, tts)
        else:
            scene = apply_narration({}, text, tts)
        scenes.append(scene)
    return scenes


def main() -> int:
    args = parse_args()
    spoken_path = Path(args.spoken).expanduser().resolve()
    scene_path = Path(args.scene).expanduser()
    if not scene_path.is_absolute():
        scene_path = (ROOT / scene_path).resolve()

    if not spoken_path.is_file():
        print(f"口播稿不存在: {spoken_path}", file=sys.stderr)
        return 1
    if not scene_path.is_file():
        print(f"scene 文件不存在: {scene_path}", file=sys.stderr)
        return 1

    title, blocks = parse_spoken_blocks(spoken_path.read_text(encoding="utf-8"))
    if not blocks:
        print("口播稿解析后没有可用段落。", file=sys.stderr)
        return 1

    if args.merge_short > 0:
        blocks = merge_short_blocks(blocks, args.merge_short)
    if args.max_chars > 0:
        expanded: list[str] = []
        for block in blocks:
            expanded.extend(split_long_block(block, args.max_chars))
        blocks = expanded

    cfg = load_json_config(scene_path)
    old_scenes = cfg.get("scenes") if isinstance(cfg.get("scenes"), list) else []

    changed: list[int] = []
    kept: list[int] = []
    mode = "rebuild" if args.rebuild else "patch"

    if args.rebuild:
        new_scenes = rebuild_scenes(
            blocks,
            old_scenes,
            keep_extra_fields=args.keep_extra_fields,
        )
        changed = list(range(1, len(new_scenes) + 1))
        if args.output_name:
            cfg["output_name"] = args.output_name
        else:
            cfg["output_name"] = infer_output_name(spoken_path, title)
    else:
        try:
            new_scenes, changed, kept = patch_scenes(blocks, old_scenes)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            print("提示: 分镜结构变了时用 --rebuild；局部改字请保持空行分段与镜数一致。", file=sys.stderr)
            return 1
        if args.output_name:
            cfg["output_name"] = args.output_name
        # patch 默认不改 output_name，避免无旁白改动也动根配置

    cfg["scenes"] = new_scenes

    print(f"口播: {spoken_path}")
    print(f"目标: {scene_path}")
    print(f"模式: {mode}")
    print(f"标题推断: {title or '(无)'}")
    print(f"output_name: {cfg.get('output_name', '')}")
    print(f"分镜数: {len(old_scenes)} → {len(new_scenes)}")
    print(f"将改: {len(changed)} 镜  {changed if changed else '(无)'}")
    if mode == "patch":
        print(f"保留: {len(kept)} 镜（旁白未变，可继续走缓存）")
    print()
    for i, sc in enumerate(new_scenes, start=1):
        text = str(sc.get("text") or "")
        mark = "改" if i in changed else "留"
        tts_flag = " +tts" if sc.get("tts_text") else ""
        print(
            f"[{i:02d}|{mark}] {len(text):4d}字{tts_flag}  "
            f"{text[:48]}{'…' if len(text) > 48 else ''}"
        )

    if args.dry_run:
        print("\n(--dry-run) 未写入文件。")
        return 0

    if not changed and mode == "patch":
        print("\n旁白无变化，跳过写盘。")
        return 0

    if args.backup:
        bak = scene_path.with_suffix(".bak.json5")
        shutil.copy2(scene_path, bak)
        print(f"\n已备份: {bak}")

    dump_json_config(scene_path, cfg)
    print(f"\n已写入: {scene_path}")
    if mode == "patch":
        print(f"仅更新了分镜: {changed}")
    else:
        print("已整篇重建 scenes[]。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
