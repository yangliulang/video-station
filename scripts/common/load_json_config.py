"""读取项目配置：标准 JSON 或 JSON5（.json5 / .jsonc，需 pip install json5）。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

try:
    from term_style import style_dim, style_heading
except ImportError:
    def style_heading(s: str) -> str:
        return s

    def style_dim(s: str) -> str:
        return s


def scene_skips_render_continue(sc: Any) -> bool:
    """为 true 时该分镜不参与 MiniMax T2A/复刻与 pipeline_07 音画时间线（整镜跳过）。"""
    return isinstance(sc, dict) and bool(sc.get("render_continue"))


def truncate_scenes_at_render_break(cfg: dict) -> str | None:
    """若某分镜含 `render_break: true`，则只保留从首镜到该镜（含）的分镜，并移除键 `render_break`。

    用于调试/分段成片：`scripts/minimax/pipeline_06_minimax_tts_render.py` 与
    `scripts/render/pipeline_07_render_video.py` 在加载配置后均会调用，其下分镜不参与
    MiniMax 复刻/T2A，也不进入 FFmpeg 成片。

    多镜同时标记时以**最先出现**的分镜为准（最小下标）。
    """
    scenes = cfg.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        return None
    for i, sc in enumerate(scenes):
        if not isinstance(sc, dict):
            continue
        if sc.get("render_break"):
            n = len(scenes)
            cfg["scenes"] = scenes[: i + 1]
            for s in cfg["scenes"]:
                if isinstance(s, dict):
                    s.pop("render_break", None)
            line1 = style_heading("── 配置 ── render_break ─────────────────────────────────")
            line2 = style_dim(f"  保留分镜 0..{i}（共 {i + 1} 条），原稿 {n} 条已截断")
            line3 = style_dim("  后续分镜不参与 MiniMax / 本机 TTS / 成片")
            return f"\n{line1}\n{line2}\n{line3}\n"
    return None


def load_json_config(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8")
    suf = path.suffix.lower()
    if suf in (".json5", ".jsonc"):
        try:
            import json5
        except ImportError as exc:
            raise SystemExit(
                "读取 JSON5 需要安装依赖：pip install json5\n"
                f"文件: {path}"
            ) from exc
        return json5.loads(raw)
    return json.loads(raw)


def dump_json_config(path: Path, data: Any, *, indent: int = 2) -> None:
    """将配置写成严格 JSON（所有键带双引号），与 VS Code / JSON 校验器兼容。

    机器生成的 `.json` / `.json5` 应使用本函数；勿用 `json5.dumps`，其默认输出无引号键易触发
    「属性键必须带双引号」类诊断。含注释的手写 JSON5 源文件请勿用本函数覆盖。"""
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=indent) + "\n",
        encoding="utf-8",
    )
