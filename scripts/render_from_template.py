#!/usr/bin/env python3
"""
从口播模版一键跑完全流程（与 pipeline_06 相同逻辑）：

  1. MiniMax voice_clone（复刻）或复用缓存 / 已有 voice_id
  2. 各镜 T2A → minimax/voice/<stem>_sNNN.mp3，并写入 scenes[].audio
  3. 写出 scene/.<stem>.minimax.pipeline.json
  4. 调用 pipeline_07_render_video 成片（字幕 / 角标 / BGM 等按模版）

用法（建议在 video-work 根目录执行）：

  python3 scripts/render_from_template.py scene/pipeline_scene_template.json5

  python3 scripts/render_from_template.py scene/pipeline_scene_template.json5 --voice-id 已有音色ID
  python3 scripts/render_from_template.py scene/pipeline_scene_template.json5 --skip-render
  python3 scripts/render_from_template.py scene/pipeline_scene_template.json5 --no-minimax-cache

依赖与说明见 scripts/minimax/pipeline_06_minimax_tts_render.py、account/minimax.env、requirements.txt。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

VIDEO_WORK = Path(__file__).resolve().parent.parent
SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from minimax.pipeline_06_minimax_tts_render import run


def resolve_template_path(arg: str) -> Path:
    """支持：绝对路径、相对当前工作目录、相对 video-work 根目录。"""
    p = Path(arg).expanduser()
    if p.is_file():
        return p.resolve()
    q = VIDEO_WORK / arg
    if q.is_file():
        return q.resolve()
    raise SystemExit(
        f"找不到模版文件: {arg!r}\n"
        f"  已尝试: {p.resolve()}\n"
        f"  与: {q.resolve()}\n"
        "  请在 video-work 下执行，或传入绝对路径。"
    )


def main() -> None:
    ap = argparse.ArgumentParser(
        description="模版驱动全流程：MiniMax 声音复刻 + 分镜 T2A + 成片渲染",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="等价命令: python3 scripts/minimax/pipeline_06_minimax_tts_render.py <模版> [选项]",
    )
    ap.add_argument(
        "template",
        metavar="TEMPLATE",
        help="JSON / JSON5 口播模版路径（须含 scenes[] 与根级 output_name、canvas 等）",
    )
    ap.add_argument(
        "--skip-render",
        action="store_true",
        help="只生成旁白 MP3 与 .minimax.pipeline.json，不调用 pipeline_07",
    )
    ap.add_argument(
        "--voice-id",
        type=str,
        default=None,
        metavar="ID",
        help="已有 MiniMax voice_id 时跳过 voice_clone，仅 T2A",
    )
    ap.add_argument(
        "--no-minimax-cache",
        action="store_true",
        help="不复用复刻/T2A 缓存，强制请求 MiniMax API",
    )
    ns = ap.parse_args()

    cfg_path = resolve_template_path(ns.template)

    argv_for_cache: list[str] = []
    if ns.no_minimax_cache:
        argv_for_cache.append("--no-minimax-cache")

    run(
        cfg_path,
        skip_render=ns.skip_render,
        reuse_voice_id=ns.voice_id,
        argv=argv_for_cache,
    )


if __name__ == "__main__":
    main()
