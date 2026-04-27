"""钩子叠层（drawtext / overlay）入场与出场动效。

配置（经 ``hooks_defaults`` 与 ``scenes[].hooks.<id>`` 合并后读取）：

- ``hook_enter`` / ``hook_exit``：预设 id（同义键 ``enter_preset`` / ``exit_preset``、
  ``hook_enter_preset`` / ``hook_exit_preset``）。
- ``hook_anim_duration_sec``：入场/出场动画时长秒（默认约 0.35；过短窗口会自动压缩）。
- 可选 ``hook_enter_duration_sec`` / ``hook_exit_duration_sec`` 分别覆盖。

预设（不区分大小写，部分含别名）：

- ``none``：无额外动效。
- ``fade_in`` / ``fade``（用于 enter 时等同 fade_in）：淡入。
- ``fade_out`` / ``fade``（用于 exit 时等同 fade_out）：淡出。
- ``slide_up``（``fade_up`` / ``fade-in-up``）：自下而上滑入；exit 时对称用 ``slide_down``。
- ``slide_down`` / ``slide_left`` / ``slide_right``。
- ``zoom_in``：媒体叠层由小放大（约 35%→100%）；纯文字时退化为淡入。
- ``pop_in``（``pop`` / ``bounce_in``）：弹入（淡入 + 轻微弹跳位移）。
- ``paste``（``sticker`` / ``tap_down``）：贴纸式快速落下（偏文字；媒体仅淡入）。

媒体轨在 ``overlay`` 前对辅助视频链追加 ``fade`` / ``scale``；文字轨使用 ``drawtext`` 的 ``alpha`` 与 ``x``/``y`` 表达式。

**与前序钩子时间重叠时错位**：若某钩在画面上的结束时刻晚于后一钩的开始时刻，后一钩整体在垂直方向叠加像素偏移，减少与仍在显示的前序叠层挤在同一中心点。默认开启；可写 ``hook_stack_avoid_overlap: false`` 关闭。可选 ``hook_stack_step_px``（像素，约 24～200）覆盖默认步长（随画布高度估算）。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

# 与 ``pipeline_07_render_video.is_image_file`` 一致，避免循环 import
_HOOK_IMAGE_EXTS = frozenset(
    {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg"}
)

# 对外展示用（Web / 文档）
HOOK_MOTION_PRESETS: tuple[tuple[str, str], ...] = (
    ("none", "无"),
    ("fade_in", "淡入"),
    ("fade_out", "淡出"),
    ("slide_up", "上滑入 / 下滑出"),
    ("slide_down", "下滑入 / 上滑出"),
    ("slide_left", "左滑入 / 右滑出"),
    ("slide_right", "右滑入 / 左滑出"),
    ("zoom_in", "缩放弹入（媒体为主）"),
    ("pop_in", "弹入"),
    ("paste", "贴纸落下"),
)


def _parse_duration(cfg: dict[str, Any], key: str, default: float) -> float:
    v = cfg.get(key)
    if v is None:
        return default
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _norm_preset(raw: Any) -> str:
    s = str(raw or "").strip().lower()
    if not s or s in ("none", "off", "false", "0"):
        return "none"
    aliases = {
        "fade": "fade",  # resolved per enter/exit slot
        "fadein": "fade_in",
        "fade-in": "fade_in",
        "fadeout": "fade_out",
        "fade-out": "fade_out",
        "fade_up": "slide_up",
        "fade-in-up": "slide_up",
        "fadeinup": "slide_up",
        "scale_in": "zoom_in",
        "zoom": "zoom_in",
        "pop": "pop_in",
        "bounce_in": "pop_in",
        "bounce": "pop_in",
        "sticker": "paste",
        "sticker_tap": "paste",
        "tap_down": "paste",
    }
    return aliases.get(s, s)


def _resolve_slot_preset(raw: Any, *, is_enter: bool) -> str:
    p = _norm_preset(raw)
    if p == "fade":
        return "fade_in" if is_enter else "fade_out"
    return p


@dataclass(frozen=True)
class HookMotionPlan:
    enter: str
    exit_p: str
    d_in: float
    d_out: float


def resolve_hook_motion_from_cfg(cfg_h: dict[str, Any]) -> HookMotionPlan:
    if not isinstance(cfg_h, dict):
        return HookMotionPlan("none", "none", 0.35, 0.35)
    raw_e = (
        cfg_h.get("hook_enter")
        or cfg_h.get("hook_enter_preset")
        or cfg_h.get("enter_preset")
    )
    raw_x = (
        cfg_h.get("hook_exit")
        or cfg_h.get("hook_exit_preset")
        or cfg_h.get("exit_preset")
    )
    enter = _resolve_slot_preset(raw_e, is_enter=True)
    exit_ = _resolve_slot_preset(raw_x, is_enter=False)
    d_default = max(0.08, min(2.0, _parse_duration(cfg_h, "hook_anim_duration_sec", 0.35)))
    d_in = max(0.08, min(2.0, _parse_duration(cfg_h, "hook_enter_duration_sec", d_default)))
    d_out = max(0.08, min(2.0, _parse_duration(cfg_h, "hook_exit_duration_sec", d_default)))
    for p in (enter, exit_):
        if p not in _ALLOWED and p != "none":
            enter, exit_ = "none", "none"
            break
    return HookMotionPlan(enter, exit_, d_in, d_out)


_ALLOWED = frozenset(
    {
        "none",
        "fade_in",
        "fade_out",
        "slide_up",
        "slide_down",
        "slide_left",
        "slide_right",
        "zoom_in",
        "pop_in",
        "paste",
    }
)


def _hook_path_is_image(p: Path) -> bool:
    return p.suffix.lower() in _HOOK_IMAGE_EXTS


def hook_overlay_plan_entry_has_visual(
    hk: dict[str, Any],
    root: Path,
    duration: float,
) -> bool:
    """与 ``append_scene_hooks_to_visual_bundle`` 一致：是否会产生可见叠层（用于重叠计数）。"""
    if not isinstance(hk, dict):
        return False
    try:
        st = float(hk.get("start", 0.0))
        en = min(float(duration), float(hk.get("end", 0.0)))
    except (TypeError, ValueError):
        return False
    if en <= st + 1e-3:
        return False
    raw_cfg = hk.get("cfg")
    cfg_h: dict[str, Any] = raw_cfg if isinstance(raw_cfg, dict) else {}
    inner = str(hk.get("inner", ""))
    disp = str(cfg_h.get("text", inner)).strip()
    if disp:
        return True
    root = Path(root).resolve()
    vkey = str(cfg_h.get("video", cfg_h.get("path", ""))).strip()
    ikey = str(cfg_h.get("image", cfg_h.get("img", ""))).strip()
    if vkey:
        vp = (root / vkey).resolve()
        if vp.is_file() and not _hook_path_is_image(vp):
            return True
    if ikey:
        ip = (root / ikey).resolve()
        if ip.is_file() and _hook_path_is_image(ip):
            return True
    return False


def hook_overlay_stack_depth(
    plan: list[dict[str, Any]],
    index: int,
    st: float,
    duration: float,
    root: Path,
) -> int:
    """本钩在 ``st`` 开始时，之前已安排且仍在画面上的叠层数量（仅计实际会绘制的条目）。"""
    tol = 1e-6
    depth = 0
    for k in range(max(0, int(index))):
        hk = plan[k]
        if not isinstance(hk, dict):
            continue
        if not hook_overlay_plan_entry_has_visual(hk, root, duration):
            continue
        try:
            st_k = float(hk.get("start", 0.0))
            en_k = min(float(duration), float(hk.get("end", 0.0)))
        except (TypeError, ValueError):
            continue
        if en_k <= st_k + 1e-3:
            continue
        # 与 enable=between(t,st,en) 一致：已开始且未结束的时刻
        if st_k <= st + tol and st + tol < en_k:
            depth += 1
    return depth


def hook_stack_shift_enabled(cfg_h: dict[str, Any]) -> bool:
    """默认开启垂直错位；显式 ``hook_stack_avoid_overlap: false`` 等则关闭。"""
    if not isinstance(cfg_h, dict):
        return True
    v = cfg_h.get("hook_stack_avoid_overlap")
    if v is None:
        return True
    if v is False or v == 0:
        return False
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("0", "false", "no", "off"):
            return False
        if s in ("1", "true", "yes", "on"):
            return True
    return bool(v)


def hook_stack_vertical_shift_px(
    depth: int,
    canvas_h: int,
    cfg_h: dict[str, Any],
) -> float:
    """交替上下错位：depth 1 向下、2 向上、3 再向下…，降低总位移、减少出画。"""
    if depth <= 0 or not hook_stack_shift_enabled(cfg_h):
        return 0.0
    raw = cfg_h.get("hook_stack_step_px") if isinstance(cfg_h, dict) else None
    if raw is not None:
        try:
            step = float(raw)
        except (TypeError, ValueError):
            step = 0.0
        step = max(24.0, min(200.0, step))
    else:
        step = max(56.0, min(120.0, float(canvas_h) * 0.072))
    slot = (depth + 1) // 2
    sign = 1.0 if depth % 2 == 1 else -1.0
    return sign * float(slot) * step


def hook_expr_add_py_offset(expr: str, delta_py: float) -> str:
    """在 FFmpeg 表达式外以常量像素平移（用于 overlay / drawtext 的 x 或 y）。"""
    if abs(float(delta_py)) < 1e-6:
        return expr
    return f"({expr})+{delta_py:.4f}"


def clamp_motion_durations(win_dur: float, d_in: float, d_out: float) -> tuple[float, float]:
    """避免淡入淡出与缩放窗口重叠过多。"""
    w = max(0.12, float(win_dur))
    cap = max(0.06, w * 0.5 - 0.02)
    return (min(d_in, cap), min(d_out, cap))


def hook_media_chain_suffix(
    st: float,
    en: float,
    win_dur: float,
    plan: HookMotionPlan,
) -> str:
    """接在 scale / setpts 之后的滤镜片段（无前导逗号）。"""
    di, do = clamp_motion_durations(win_dur, plan.d_in, plan.d_out)
    need_fade_in = plan.enter in ("fade_in", "slide_up", "slide_down", "slide_left", "slide_right", "pop_in", "paste", "zoom_in")
    need_fade_out = plan.exit_p in (
        "fade_out",
        "slide_up",
        "slide_down",
        "slide_left",
        "slide_right",
        "pop_in",
        "paste",
        "zoom_in",
    )
    # zoom_in：入场的「出现感」主要靠缩放，仍可对出场做淡出
    if plan.enter == "zoom_in":
        need_fade_in = False
    if plan.exit_p == "zoom_in":
        need_fade_out = True
    if plan.enter == "fade_in":
        need_fade_in = True
    if plan.exit_p == "fade_out":
        need_fade_out = True
    if plan.enter == "none" and plan.exit_p == "none":
        return ""
    zoom_chain: list[str] = []
    zin = plan.enter == "zoom_in"
    zout = plan.exit_p == "zoom_in"
    if zin or zout:
        if zin and not zout:
            z_e = (
                f"if(between(t\\,{st:.6f}\\,{st + di:.6f})\\,"
                f"(0.35+0.65*min(1\\,max(0\\,(t-{st:.6f})/{di:.6f})))\\,1)"
            )
        elif zout and not zin:
            z_e = (
                f"if(between(t\\,{en - do:.6f}\\,{en:.6f})\\,"
                f"(0.35+0.65*min(1\\,max(0\\,(en-t)/{do:.6f})))\\,1)"
            )
        else:
            z_e = (
                f"if(between(t\\,{st:.6f}\\,{st + di:.6f})\\,"
                f"(0.35+0.65*min(1\\,max(0\\,(t-{st:.6f})/{di:.6f})))\\,"
                f"if(between(t\\,{en - do:.6f}\\,{en:.6f})\\,"
                f"(0.35+0.65*min(1\\,max(0\\,(en-t)/{do:.6f})))\\,1))"
            )
        zoom_chain.append(f"scale=w=iw*{z_e}:h=-2:eval=frame")
    fade_chain: list[str] = []
    if need_fade_in:
        fade_chain.append(f"fade=t=in:st={st:.6f}:d={di:.6f}:alpha=1")
    if need_fade_out:
        fade_chain.append(f"fade=t=out:st={en - do:.6f}:d={do:.6f}:alpha=1")
    return ",".join(zoom_chain + fade_chain)


def _slide_delta_overlay(
    st: float,
    en: float,
    di: float,
    do: float,
    enter_kind: str,
    exit_kind: str,
) -> tuple[str, str]:
    """返回 overlay 的 x、y 表达式（含基础居中 + 位移）。"""
    en0 = en - do
    bx = "(W-w)/2"
    by = "(H-h)/2"
    dx = "0"
    dy = "0"

    # enter
    if enter_kind == "slide_up":
        dy = (
            f"if(between(t\\,{st:.6f}\\,{st + di:.6f})\\,"
            f"((H-h)/2)*max(0\\,1-(t-{st:.6f})/{di:.6f})\\,0)"
        )
    elif enter_kind == "slide_down":
        dy = (
            f"if(between(t\\,{st:.6f}\\,{st + di:.6f})\\,"
            f"-((H-h)/2)*max(0\\,1-(t-{st:.6f})/{di:.6f})\\,0)"
        )
    elif enter_kind == "slide_left":
        dx = (
            f"if(between(t\\,{st:.6f}\\,{st + di:.6f})\\,"
            f"((W-w)/2)*max(0\\,1-(t-{st:.6f})/{di:.6f})\\,0)"
        )
    elif enter_kind == "slide_right":
        dx = (
            f"if(between(t\\,{st:.6f}\\,{st + di:.6f})\\,"
            f"-((W-w)/2)*max(0\\,1-(t-{st:.6f})/{di:.6f})\\,0)"
        )

    # exit（与入场方向相反的「离开」更自然）
    ex_dx = "0"
    ex_dy = "0"
    if exit_kind == "slide_up":
        ex_dy = (
            f"if(between(t\\,{en0:.6f}\\,{en:.6f})\\,"
            f"-((H-h)/2)*min(1\\,max(0\\,(t-{en0:.6f})/{do:.6f}))\\,0)"
        )
    elif exit_kind == "slide_down":
        ex_dy = (
            f"if(between(t\\,{en0:.6f}\\,{en:.6f})\\,"
            f"((H-h)/2)*min(1\\,max(0\\,(t-{en0:.6f})/{do:.6f}))\\,0)"
        )
    elif exit_kind == "slide_left":
        ex_dx = (
            f"if(between(t\\,{en0:.6f}\\,{en:.6f})\\,"
            f"-((W-w)/2)*min(1\\,max(0\\,(t-{en0:.6f})/{do:.6f}))\\,0)"
        )
    elif exit_kind == "slide_right":
        ex_dx = (
            f"if(between(t\\,{en0:.6f}\\,{en:.6f})\\,"
            f"((W-w)/2)*min(1\\,max(0\\,(t-{en0:.6f})/{do:.6f}))\\,0)"
        )

    x_e = f"{bx}+({dx})+({ex_dx})"
    y_e = f"{by}+({dy})+({ex_dy})"
    return x_e, y_e


def hook_media_overlay_xy(
    st: float,
    en: float,
    win_dur: float,
    plan: HookMotionPlan,
) -> tuple[str, str]:
    di, do = clamp_motion_durations(win_dur, plan.d_in, plan.d_out)
    ex = plan.enter
    xo = plan.exit_p
    slide_e = {"slide_up", "slide_down", "slide_left", "slide_right"}
    if ex in slide_e or xo in slide_e:
        return _slide_delta_overlay(
            st,
            en,
            di,
            do,
            ex if ex in slide_e else "none",
            xo if xo in slide_e else "none",
        )
    return "(W-w)/2", "(H-h)/2"


def _text_slide_offset_v(
    st: float,
    en: float,
    di: float,
    do: float,
    base_y: str,
    enter_kind: str,
    exit_kind: str,
) -> str:
    en0 = en - do
    off = 28.0
    parts: list[str] = [f"({base_y})"]
    if enter_kind == "slide_up":
        parts.append(
            f"+if(lt(t\\,{st:.3f})\\,{off:.3f}\\,"
            f"if(lt(t\\,{st + di:.3f})\\,(1-(t-{st:.3f})/{di:.3f})*{off:.3f}\\,0))"
        )
    elif enter_kind == "slide_down":
        parts.append(
            f"-if(lt(t\\,{st:.3f})\\,{off:.3f}\\,"
            f"if(lt(t\\,{st + di:.3f})\\,(1-(t-{st:.3f})/{di:.3f})*{off:.3f}\\,0))"
        )
    if exit_kind == "slide_up":
        parts.append(
            f"-if(gt(t\\,{en0:.3f})\\,"
            f"if(lt(t\\,{en:.3f})\\,(t-{en0:.3f})/{do:.3f}*{off:.3f}\\,0)\\,0)"
        )
    elif exit_kind == "slide_down":
        parts.append(
            f"+if(gt(t\\,{en0:.3f})\\,"
            f"if(lt(t\\,{en:.3f})\\,(t-{en0:.3f})/{do:.3f}*{off:.3f}\\,0)\\,0)"
        )
    return "".join(parts)


def _text_pop_y(st: float, di: float, base_y: str) -> str:
    return (
        f"({base_y})-"
        f"if(lt(t\\,{st:.3f})\\,0\\,"
        f"if(lt(t\\,{st + di:.3f})\\,"
        f"(sin((t-{st:.3f})/{di:.3f}*PI))*16\\,0))"
    )


def _text_paste_y(st: float, d: float, base_y: str) -> str:
    return (
        f"({base_y})-"
        f"if(lt(t\\,{st:.3f})\\,18\\,"
        f"if(lt(t\\,{st + d:.3f})\\,(1-(t-{st:.3f})/{d:.3f})*18\\,0))"
    )


def hook_drawtext_motion(
    st: float,
    en: float,
    win_dur: float,
    plan: HookMotionPlan,
    y_base: str,
    x_base: str,
) -> tuple[str | None, str, str]:
    """返回 (alpha 表达式或 None, x 表达式, y 表达式)。"""
    di, do = clamp_motion_durations(win_dur, plan.d_in, plan.d_out)
    en0 = en - do
    ex = plan.enter
    xo = plan.exit_p
    alpha: str | None = None

    def _chain_alpha(a: str) -> None:
        nonlocal alpha
        if alpha is None:
            alpha = a
        else:
            alpha = f"({alpha})*({a})"

    enter_fade_presets = (
        "fade_in",
        "slide_up",
        "slide_down",
        "slide_left",
        "slide_right",
        "pop_in",
        "zoom_in",
    )
    if ex in enter_fade_presets:
        _chain_alpha(
            f"if(lt(t\\,{st:.3f})\\,0\\,"
            f"if(lt(t\\,{st + di:.3f})\\,(t-{st:.3f})/{di:.3f}\\,1))"
        )
    if xo in (
        "fade_out",
        "slide_up",
        "slide_down",
        "slide_left",
        "slide_right",
        "pop_in",
        "paste",
        "zoom_in",
    ):
        _chain_alpha(
            f"if(gt(t\\,{en0:.3f})\\,"
            f"if(lt(t\\,{en:.3f})\\,({en:.3f}-t)/{do:.3f}\\,0)\\,1)"
        )

    y_out = y_base
    x_out = x_base

    slide_v = {"slide_up", "slide_down"}
    slide_h = {"slide_left", "slide_right"}
    if ex in slide_v or xo in slide_v:
        y_out = _text_slide_offset_v(
            st,
            en,
            di,
            do,
            y_base,
            ex if ex in slide_v else "none",
            xo if xo in slide_v else "none",
        )
    off = 36.0
    x_parts: list[str] = [f"({x_base})"]
    if ex == "slide_right":
        x_parts.append(
            f"+if(lt(t\\,{st:.3f})\\,{off:.3f}\\,"
            f"if(lt(t\\,{st + di:.3f})\\,(1-(t-{st:.3f})/{di:.3f})*{off:.3f}\\,0))"
        )
    elif ex == "slide_left":
        x_parts.append(
            f"-if(lt(t\\,{st:.3f})\\,{off:.3f}\\,"
            f"if(lt(t\\,{st + di:.3f})\\,(1-(t-{st:.3f})/{di:.3f})*{off:.3f}\\,0))"
        )
    if xo == "slide_right":
        x_parts.append(
            f"+if(gt(t\\,{en0:.3f})\\,"
            f"if(lt(t\\,{en:.3f})\\,(t-{en0:.3f})/{do:.3f}*{off:.3f}\\,0)\\,0)"
        )
    elif xo == "slide_left":
        x_parts.append(
            f"-if(gt(t\\,{en0:.3f})\\,"
            f"if(lt(t\\,{en:.3f})\\,(t-{en0:.3f})/{do:.3f}*{off:.3f}\\,0)\\,0)"
        )
    if ex in slide_h or xo in slide_h:
        x_out = "".join(x_parts)

    if ex == "pop_in":
        y_out = _text_pop_y(st, di, y_out)
    elif ex == "paste":
        y_out = _text_paste_y(st, di, y_base)
        a_d = min(max(0.1, di), 0.18)
        _chain_alpha(
            f"if(lt(t\\,{st:.3f})\\,0\\,"
            f"if(lt(t\\,{st + a_d:.3f})\\,(t-{st:.3f})/{a_d:.3f}\\,1))"
        )

    return alpha, x_out, y_out
