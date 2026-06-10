"""多段 overlay_segments 叠画：在时间窗内顺序入画、同框停留，常见于剪辑软件「递进字幕叠层」。

条件（管线在 ``finalize`` 前展开）：无显式 ``text``、无图视频叠层、``overlay_segments`` 至少 2 条；
若写 ``overlay_stack_preset``则选用预设，否则默认 ``stack_fade_center``。

音效：展开后仅在**首段**放行入场音效、仅在**末段**放行离场音效，避免连响。"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

# (id, 中文说明)
OVERLAY_STACK_PRESET_LABELS: tuple[tuple[str, str], ...] = (
    ("stack_fade_center", "经典居中·递进淡入（默认）"),
    ("stack_slide_lower_third", "下三分之一·自下而上递进"),
    ("stack_pop_highlight", "强调弹入·略偏中下"),
    ("stack_paste_cards", "贴纸拍下·轻描边"),
    ("stack_slide_banner_left", "左侧条幅·横向滑入"),
    ("stack_minimal_corner", "右上轻量·小字简报"),
    ("stack_kinetic_title", "动感大字·弹跳入画"),
    ("stack_soft_upper", "画面上部·柔和渐入"),
)


def normalized_overlay_segments(cfg_h: dict[str, Any]) -> list[str]:
    raw = cfg_h.get("overlay_segments")
    if not isinstance(raw, list):
        return []
    out = [str(x or "").strip() for x in raw]
    return [x for x in out if x]


def normalize_overlay_stack_preset_key(raw: Any) -> str:
    s = str(raw or "").strip().lower().replace("-", "_")
    if not s:
        return "stack_fade_center"
    aliases = {
        "center_fade": "stack_fade_center",
        "fade_stack": "stack_fade_center",
        "lower_third": "stack_slide_lower_third",
        "lower3": "stack_slide_lower_third",
        "pop": "stack_pop_highlight",
        "paste": "stack_paste_cards",
        "banner": "stack_slide_banner_left",
        "corner": "stack_minimal_corner",
        "kinetic": "stack_kinetic_title",
        "upper": "stack_soft_upper",
    }
    if s in aliases:
        return aliases[s]
    known = {a for a, _ in OVERLAY_STACK_PRESET_LABELS}
    if s in known:
        return s
    return "stack_fade_center"


_MEDIA_IMAGE_EXTS = frozenset(
    {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg"}
)


def _norm_cfg_rel_str_val(v: Any) -> str:
    if v is None or v is False:
        return ""
    s = str(v).strip()
    return "" if not s or s.lower() in ("none", "false") else s


def _hook_cfg_video_rel_local(cfg_h: dict[str, Any]) -> str:
    if not isinstance(cfg_h, dict):
        return ""
    if "video" in cfg_h:
        return _norm_cfg_rel_str_val(cfg_h.get("video"))
    if "path" in cfg_h:
        return _norm_cfg_rel_str_val(cfg_h.get("path"))
    return ""


def _hook_cfg_image_rel_local(cfg_h: dict[str, Any]) -> str:
    if not isinstance(cfg_h, dict):
        return ""
    if "image" in cfg_h:
        return _norm_cfg_rel_str_val(cfg_h.get("image"))
    if "img" in cfg_h:
        return _norm_cfg_rel_str_val(cfg_h.get("img"))
    return ""


def hook_cfg_eligible_for_overlay_segment_stack(
    cfg_h: dict[str, Any], root: Path, segments: list[str]
) -> bool:
    try:
        from hook_lr_layout import hook_cfg_uses_lr_layout

        if hook_cfg_uses_lr_layout(cfg_h):
            return False
    except ImportError:
        pass
    if cfg_h.get("_overlay_segments_expanded"):
        return False
    if len(segments) < 2:
        return False
    if str(cfg_h.get("text", "")).strip():
        return False
    root = Path(root).resolve()
    vkey = _hook_cfg_video_rel_local(cfg_h)
    ikey = _hook_cfg_image_rel_local(cfg_h)
    if vkey:
        vp = (root / vkey).resolve()
        if vp.is_file() and vp.suffix.lower() not in _MEDIA_IMAGE_EXTS:
            return False
    if ikey:
        ip = (root / ikey).resolve()
        if ip.is_file():
            return False
    return True


def overlay_segments_smart_window_sec(
    segments: list[str], preset_key: str, *, canvas_h: int
) -> float:
    """在 **未写** ``duration_sec`` 时拉高叠层总长：阅读 + 递进间隔 + 入画留白。"""
    n = len(segments)
    chars = sum(len(s) for s in segments)
    preset_key = normalize_overlay_stack_preset_key(preset_key)
    anim_slack = 0.92 if preset_key == "stack_kinetic_title" else 0.68
    if preset_key == "stack_paste_cards":
        anim_slack += 0.12
    stagger = max(0.0, float(n - 1) * 0.38)
    read = max(2.05, min(24.5, 0.92 + chars * 0.05 + float(n) * 0.55))
    h_boost = max(0.0, min(1.85, (float(canvas_h) / 1080.0 - 1.0) * 0.42))
    return max(1.5, read + stagger + anim_slack + h_boost)


def _staggered_segment_windows(
    t0: float, t1: float, n: int, preset_key: str
) -> list[tuple[float, float]]:
    """顺序入画；多条同框保留至窗末（常见于剪映递进保留）。"""
    win = max(0.12, float(t1) - float(t0))
    min_vis = max(0.72, min(2.85, win * (0.2 + min(8, n) * 0.028)))
    latest_start = float(t1) - min_vis
    if n <= 0:
        return []
    if latest_start <= float(t0) + 1e-6:
        return [(float(t0), float(t1))] * n
    gap_budget = latest_start - float(t0)
    if n <= 1:
        return [(float(t0), float(t1))]
    gap = gap_budget / float(n - 1)
    cap = {"stack_minimal_corner": 0.32, "stack_soft_upper": 0.42}.get(preset_key, 0.48)
    gap = max(0.12, min(float(cap), gap))
    out: list[tuple[float, float]] = []
    for i in range(n):
        st_i = float(t0) + min(gap_budget, gap * float(i))
        out.append((st_i, float(t1)))
    return out


def _base_fs(cfg_h: dict[str, Any], canvas_h: int) -> int:
    try:
        if cfg_h.get("font_size") is not None:
            return max(
                20, min(220, int(float(cfg_h["font_size"])))
            )
    except (TypeError, ValueError):
        pass
    return max(36, min(64, int(canvas_h * 0.072)))


_StyleFn = Callable[[int, int, dict[str, Any], int, str], dict[str, Any]]


def _style_soft_upper(i: int, n: int, base: dict[str, Any], fs: int, _pk: str) -> dict[str, Any]:
    return {
        "hook_enter": "fade_in",
        "hook_exit": "none",
        "hook_anim_duration_sec": max(0.22, min(0.52, 0.28 + 0.038 * float(i))),
        "font_color": "0xf2f7ff",
        "y": f"(h-text_h)*({0.12 + float(i) * min(0.068, 0.24 / max(2.0, float(n)))})",
        "font_size": max(34, min(58, int(fs * 0.88))),
        "border_w": 2,
        "box": True,
        "boxcolor": "black@0.38",
        "boxborderw": 10,
        "x": "(w-text_w)/2",
        "hook_stack_avoid_overlap": False,
    }


_PRESET_BUILDERS: dict[str, _StyleFn] = {}


def _reg(pk: str, fn: _StyleFn) -> None:
    _PRESET_BUILDERS[pk] = fn


def _style_fade_center(
    i: int, n: int, base: dict[str, Any], fs: int, _pk: str
) -> dict[str, Any]:
    palette = ("white", "0xffe8a8", "0xb8efff")
    col = palette[i % len(palette)]
    y_frac = max(0.34, min(0.56, 0.36 + float(i) * min(0.085, 0.52 / max(2.0, float(n)))))
    return {
        "hook_enter": "fade_in",
        "hook_exit": "none",
        "hook_anim_duration_sec": max(0.26, min(0.62, 0.32 + 0.036 * float(i))),
        "font_color": col,
        "font_size": max(42, min(78, fs + round(6 - min(6, abs(i - n // 2)) * 2))),
        "y": f"(h-text_h)*{y_frac:.4f}",
        "border_w": 3,
        "box": False,
        "x": "(w-text_w)/2",
    }


def _style_lower_third(
    i: int, n: int, base: dict[str, Any], fs: int, _pk: str
) -> dict[str, Any]:
    y_frac = max(0.68, min(0.82, 0.7 + float(i) * min(0.055, 0.22 / max(2.0, float(n)))))
    return {
        "hook_enter": "slide_up",
        "hook_exit": "none",
        "hook_anim_duration_sec": max(0.26, min(0.62, 0.34 + 0.035 * float(i))),
        "font_color": "0xf8fafc",
        "font_size": max(42, min(74, fs + round(8 - min(8, abs(i - n // 2)) * 2))),
        "y": f"(h-text_h)*{y_frac:.4f}",
        "border_w": 3,
        "box": True,
        "boxcolor": "black@0.58",
        "boxborderw": 14,
        "x": "(w-text_w)/2",
        "hook_stack_avoid_overlap": False,
    }


def _style_pop(
    i: int, n: int, base: dict[str, Any], fs: int, _pk: str
) -> dict[str, Any]:
    ys = ["(h-text_h)*0.45", "(h-text_h)*0.56", "(h-text_h)*0.64"]
    yexp = ys[i % len(ys)] if i < 3 else f"(h-text_h)*({0.50 + float(i % 4) * 0.068})"
    return {
        "hook_enter": "pop_in_soft" if i % 2 == 1 else "pop_in",
        "hook_exit": "none",
        "hook_anim_duration_sec": max(0.26, min(0.72, 0.36 + 0.052 * float(i))),
        "font_color": "0xfff7e6" if i % 2 else "white",
        "font_size": max(46, min(88, fs + 14 - min(i, n - i - 1) * 5)),
        "y": yexp,
        "border_w": 4,
        "box": False,
        "x": "(w-text_w)/2",
    }


def _style_paste_cards(
    i: int, n: int, base: dict[str, Any], fs: int, _pk: str
) -> dict[str, Any]:
    return {
        "hook_enter": "paste_soft",
        "hook_exit": "none",
        "hook_anim_duration_sec": max(0.22, min(0.48, 0.28 + 0.035 * float(i))),
        "font_color": "0x1a1530",
        "font_size": max(42, min(74, fs + 10)),
        "y": f"(h-text_h)*({0.44 + float(i) * min(0.072, 0.28 / max(2.0, float(n)))})",
        "border_w": 2,
        "box": True,
        "boxcolor": "white@0.88",
        "boxborderw": 14,
        "x": "(w-text_w)/2",
        "hook_stack_avoid_overlap": False,
    }


def _style_banner_left(
    i: int, n: int, base: dict[str, Any], fs: int, _pk: str
) -> dict[str, Any]:
    return {
        "hook_enter": "slide_right_wide",
        "hook_exit": "none",
        "hook_anim_duration_sec": max(0.26, min(0.62, 0.34 + 0.038 * float(i))),
        "font_color": "0xf2fbff",
        "font_size": max(42, min(76, fs + 12)),
        "y": f"(h-text_h)*({0.58 + float(i) * min(0.048, 0.18 / max(2.0, float(n)))})",
        "border_w": 3,
        "box": True,
        "boxcolor": "0x0ea5e9@0.48",
        "boxborderw": 14,
        "x": "(w-text_w)*0.06",
        "hook_stack_avoid_overlap": False,
    }


def _style_corner(
    i: int, n: int, base: dict[str, Any], fs: int, _pk: str
) -> dict[str, Any]:
    return {
        "hook_enter": "fade_in",
        "hook_exit": "none",
        "hook_anim_duration_sec": max(0.22, min(0.45, 0.28 + 0.026 * float(i))),
        "font_color": "0xe2e8f0",
        "font_size": max(34, min(54, fs - round(14 - min(i, n - i) * 4))),
        "y": f"(h-text_h)*({0.10 + float(i) * min(0.068, 0.24 / max(2.0, float(n)))})",
        "border_w": 2,
        "box": False,
        "x": "(w*0.96-text_w)",
        "hook_stack_avoid_overlap": False,
    }


def _style_kinetic(
    i: int, n: int, base: dict[str, Any], fs: int, _pk: str
) -> dict[str, Any]:
    return {
        "hook_enter": "pop_in_strong",
        "hook_exit": "none",
        "hook_anim_duration_sec": max(0.32, min(0.76, 0.42 + 0.058 * float(i))),
        "font_color": "0xfff5f5",
        "font_size": max(54, min(102, fs + 26 - abs(i - n // 2) * 12)),
        "y": "(h-text_h)*0.50",
        "border_w": 5,
        "box": False,
        "x": "(w-text_w)/2",
    }


_reg("stack_fade_center", _style_fade_center)
_reg("stack_slide_lower_third", _style_lower_third)
_reg("stack_pop_highlight", _style_pop)
_reg("stack_paste_cards", _style_paste_cards)
_reg("stack_slide_banner_left", _style_banner_left)
_reg("stack_minimal_corner", _style_corner)
_reg("stack_kinetic_title", _style_kinetic)
_reg("stack_soft_upper", _style_soft_upper)


def build_segment_style_overlay(
    preset_key: str, segment_index: int, segment_count: int, cfg_h: dict[str, Any], canvas_h: int
) -> dict[str, Any]:
    pk = normalize_overlay_stack_preset_key(preset_key)
    fn = _PRESET_BUILDERS.get(pk, _style_fade_center)
    fs0 = _base_fs(cfg_h, canvas_h)
    style = dict(fn(segment_index, segment_count, cfg_h, fs0, pk))
    return style


def expand_hook_overlay_segment_plan(
    plan: list[dict[str, Any]], duration: float, root: Path, canvas_h: int
) -> None:
    d = float(duration)
    canvas_h = max(480, min(4096, int(canvas_h)))
    out: list[dict[str, Any]] = []
    for hk in plan:
        if not isinstance(hk, dict):
            continue
        raw_cfg = hk.get("cfg")
        cfg_h: dict[str, Any] = raw_cfg if isinstance(raw_cfg, dict) else {}
        segs = normalized_overlay_segments(cfg_h)
        if not hook_cfg_eligible_for_overlay_segment_stack(cfg_h, root, segs):
            out.append(hk)
            continue
        pk = normalize_overlay_stack_preset_key(cfg_h.get("overlay_stack_preset"))
        windows = _staggered_segment_windows(
            float(hk.get("start", 0.0)),
            float(hk["end"]),
            len(segs),
            pk,
        )
        n = len(segs)
        hid = str(hk.get("id", "")).strip()
        for i, (seg_text, (st_i, en_i)) in enumerate(zip(segs, windows)):
            en_i = min(d, en_i)
            if en_i <= st_i + 1e-4:
                continue
            base = dict(cfg_h)
            base.pop("overlay_segments", None)
            base.pop("overlay_stack_preset", None)
            style = build_segment_style_overlay(pk, i, n, base, canvas_h)
            merged: dict[str, Any] = {**base, **style}
            merged["_overlay_segments_expanded"] = True
            merged["_overlay_segment_index"] = i
            merged["_overlay_segment_count"] = n
            if i > 0:
                merged.pop("is_clear_before_hooks", None)
            merged["_suppress_hook_enter_sfx"] = i > 0
            merged["_suppress_hook_exit_sfx"] = i < n - 1
            out.append(
                {
                    "id": hid,
                    "inner": seg_text,
                    "start": float(st_i),
                    "end": float(en_i),
                    "cfg": merged,
                }
            )
    plan[:] = out
