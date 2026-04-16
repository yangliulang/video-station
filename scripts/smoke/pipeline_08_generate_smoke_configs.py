#!/usr/bin/env python3
"""
从 scene/pipeline_scene_template.json5 派生冒烟配置（完整根键 + 仅替换 output / render.workers / scenes 等）。

模板变更后请执行：
  python3 scripts/smoke/pipeline_08_generate_smoke_configs.py

依赖：pip install json5

生成：
  scene/_tts_text_smoke.json
  scene/_bridge_smoke.json
"""
from __future__ import annotations

import sys
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_SCRIPTS / "common"))

from load_json_config import dump_json_config, load_json_config

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "scene" / "pipeline_scene_template.json5"


def load_template() -> dict:
    return load_json_config(TEMPLATE)


def ensure_runnable_background(t: dict) -> None:
    """本地仓库用现成素材，避免模板中 debug 路径未检出时 background 预检失败。"""
    bg = t.setdefault("background", {})
    if isinstance(bg, dict):
        bg["image"] = "material/2026-4-7/640.webp"


def write_tts_text_smoke() -> None:
    t = load_template()
    ensure_runnable_background(t)
    t["output_name"] = "tts-text-smoke/tts_text_smoke.mp4"
    t["render"] = {**t.get("render", {}), "workers": 1}
    t["scenes"] = [
        {
            "text": "tts_text 冒烟：字幕保留 NASA 与 2025-2029。",
            "tts_text": "本镜冒烟测试，旁白朗读美国国家航空航天局与二零二五年到二零二九年。",
            "image": "material/2026-4-7/640.webp",
        }
    ]
    out = ROOT / "scene" / "_tts_text_smoke.json"
    dump_json_config(out, t)
    print("wrote", out.relative_to(ROOT))


def write_bridge_smoke() -> None:
    t = load_template()
    ensure_runnable_background(t)
    t["output_name"] = "bridge-smoke/bridge_smoke.mp4"
    t["render"] = {**t.get("render", {}), "workers": 1}
    t["scenes"] = [
        {
            "text": "第一段口播结束。",
            "image": "material/2026-4-7/640.webp",
            "gap_after_sec": 0,
            "bridge_after": {
                "video": "material/bridge_test_2s.mp4",
                "use_video_audio": False,
                "fade_seconds": 0,
                "subtitle": "过渡段字幕示例（与分镜同样断句烧录）",
            },
        },
        {
            "text": "过渡之后是第二段口播。",
            "image": "material/2026-4-7/640 (1).webp",
        },
    ]
    out = ROOT / "scene" / "_bridge_smoke.json"
    dump_json_config(out, t)
    print("wrote", out.relative_to(ROOT))


def main() -> None:
    write_tts_text_smoke()
    write_bridge_smoke()


if __name__ == "__main__":
    main()
