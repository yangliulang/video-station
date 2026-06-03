"""钩子叠层（drawtext / overlay）入场与出场动效。

配置（经 ``hooks_defaults`` 与 ``scenes[].hooks.<id>`` 合并后读取）：

- ``hook_enter`` / ``hook_exit``：预设 id（同义键 ``enter_preset`` / ``exit_preset``、
  ``hook_enter_preset`` / ``hook_exit_preset``）。
- ``hook_anim_duration_sec``：入场/出场动画时长秒（默认约 0.35；过短窗口会自动压缩）。
- 可选 ``hook_enter_duration_sec`` / ``hook_exit_duration_sec`` 分别覆盖。

预设（不区分大小写，部分含别名）：

- ``none``：无额外动效。
- ``fade_in`` / ``fade``（用于 enter 时等同 fade_in）：淡入。
- ``fade_out`` / ``fade``（用于 exit 时等同 fade_out）：**唯一**在离场时使用透明度渐隐；其余离场预设仅做位移动画等，结束时直接切离（不透明渐隐）。
- ``slide_up``（``fade_up`` / ``fade-in-up``）：自下而上滑入；exit 时对称用 ``slide_down``。
- ``slide_down`` / ``slide_left`` / ``slide_right``。
- ``zoom_in``：媒体叠层由小放大（约 35%→100%）；纯文字时退化为淡入。
- ``pop_in``（``pop`` / ``bounce_in``）：弹入（淡入 + 轻微弹跳位移）。
- ``pop_out``（``bounce_out``）：弹出离场（文字在收尾窗内对称弹跳，**不**做透明度渐隐；**仅用于** ``hook_exit``；写入入场时视为 ``fade_in``）。``pop_out_soft`` / ``pop_out_strong`` 为幅度更小 / 更大。
- ``paste``（``sticker`` / ``tap_down``）：贴纸式快速落下（偏文字；媒体仅淡入）。
- ``paste_soft``：更轻的贴纸落下（位移更小）。
- ``slide_*_light`` / ``slide_*_wide``：同向滑动，位移幅度约 **0.58×** / **1.42×**（``*`` 为 ``up``/``down``/``left``/``right``）。
- ``zoom_out``：离场时缩小（入场写此键时视为 ``fade_in``）；媒体用缩放渐小至时间窗结束；纯文字无缩放，仅 ``fade_out`` 可配透明度渐隐离场。
- ``pop_in_soft`` / ``pop_in_strong``：弹入幅度更小 / 更大。

媒体轨在 ``overlay`` 前对辅助视频链追加 ``fade`` / ``scale``（离场 ``fade`` 仅 ``fade_out``）；文字轨用 ``drawtext`` 的 ``alpha``（入场淡入等；离场渐隐仅 ``fade_out``）与 ``x``/``y`` 表达式。

**与前序钩子时间重叠时错位**：若某钩在画面上的结束时刻晚于后一钩的开始时刻，后一钩整体在垂直方向叠加像素偏移，减少与仍在显示的前序叠层挤在同一中心点。默认开启；可写 ``hook_stack_avoid_overlap: false`` 关闭。可选 ``hook_stack_step_px``（像素，约 24～200）覆盖默认步长（随画布高度估算）。``media_fill_canvas: true`` 的全幅钩**不做**垂直错位（须贴 ``(0,0)`` 盖住下层，图片窗结束后前序钩可继续显示）。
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
    ("fade_out", "淡出（离场渐隐）"),
    ("slide_up", "上滑入 / 下滑出"),
    ("slide_down", "下滑入 / 上滑出"),
    ("slide_left", "左滑入 / 右滑出"),
    ("slide_right", "右滑入 / 左滑出"),
    ("slide_up_light", "上滑入（轻）"),
    ("slide_down_light", "下滑入（轻）"),
    ("slide_left_light", "左滑入（轻）"),
    ("slide_right_light", "右滑入（轻）"),
    ("slide_up_wide", "上滑入（幅度大）"),
    ("slide_down_wide", "下滑入（幅度大）"),
    ("slide_left_wide", "左滑入（幅度大）"),
    ("slide_right_wide", "右滑入（幅度大）"),
    ("zoom_in", "缩放弹入（媒体为主）"),
    ("zoom_out", "缩小离场（媒体缩放 / 文字淡出）"),
    ("pop_in", "弹入"),
    ("pop_in_soft", "轻弹入"),
    ("pop_in_strong", "强弹入"),
    ("pop_out", "弹出（离场）"),
    ("pop_out_soft", "轻弹出（离场）"),
    ("pop_out_strong", "强弹出（离场）"),
    ("paste", "贴纸落下"),
    ("paste_soft", "轻贴纸落下"),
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
        "soft_paste": "paste_soft",
        "gentle_paste": "paste_soft",
        "soft_pop": "pop_in_soft",
        "strong_pop": "pop_in_strong",
        "bounce_out": "pop_out",
        "pop_out_bounce": "pop_out",
        "soft_pop_out": "pop_out_soft",
        "strong_pop_out": "pop_out_strong",
        "shrink_out": "zoom_out",
        "scale_out": "zoom_out",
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


_ALLOWED = frozenset(
    {
        "none",
        "fade_in",
        "fade_out",
        "slide_up",
        "slide_down",
        "slide_left",
        "slide_right",
        "slide_up_light",
        "slide_down_light",
        "slide_left_light",
        "slide_right_light",
        "slide_up_wide",
        "slide_down_wide",
        "slide_left_wide",
        "slide_right_wide",
        "zoom_in",
        "zoom_out",
        "pop_in",
        "pop_in_soft",
        "pop_in_strong",
        "pop_out",
        "pop_out_soft",
        "pop_out_strong",
        "paste",
        "paste_soft",
    }
)


_SLIDE_LIGHT_MULT = 0.58
_SLIDE_WIDE_MULT = 1.42


def _slide_kind_parse(kind: str) -> tuple[str, float]:
    """解析 ``slide_up_wide`` 等为 (基底 slide_*, 位移倍率)。"""
    if not kind or kind == "none":
        return "none", 1.0
    for suf, mult in (("_light", _SLIDE_LIGHT_MULT), ("_wide", _SLIDE_WIDE_MULT)):
        if kind.endswith(suf):
            base = kind[: -len(suf)]
            if base in ("slide_up", "slide_down", "slide_left", "slide_right"):
                return base, mult
            return "none", 1.0
    if kind in ("slide_up", "slide_down", "slide_left", "slide_right"):
        return kind, 1.0
    return "none", 1.0


def _slide_kind_active(kind: str) -> bool:
    return _slide_kind_parse(kind)[0] != "none"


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
    if enter == "zoom_out":
        enter = "fade_in"
    if enter in ("pop_out", "pop_out_soft", "pop_out_strong"):
        enter = "fade_in"
    for p in (enter, exit_):
        if p not in _ALLOWED and p != "none":
            enter, exit_ = "none", "none"
            break
    return HookMotionPlan(enter, exit_, d_in, d_out)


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
    *,
    fill_canvas: bool = False,
) -> str:
    """接在 scale / setpts 之后的滤镜片段（无前导逗号）。

    ``fill_canvas`` 为真时不做 zoom 缩至 0.35 等，避免全幅铺底时动画期间露出底层画面。
    """
    di, do = clamp_motion_durations(win_dur, plan.d_in, plan.d_out)
    pe = plan.enter
    px = plan.exit_p
    slide_ent = _slide_kind_active(pe)
    # ``fill_canvas`` 全幅叠层须保持不透明，否则 fade_in 会透出下层仍在时间轴上的旧钩视频。
    need_fade_in = (not fill_canvas) and (
        slide_ent
        or pe
        in (
            "fade_in",
            "pop_in",
            "pop_in_soft",
            "pop_in_strong",
            "paste",
            "paste_soft",
            "zoom_in",
        )
    )
    # 离场透明度渐隐：仅 ``fade_out``；滑动/缩放/弹等离场保持不透明，过渡结束即切离。
    need_fade_out = (not fill_canvas) and px == "fade_out"
    # zoom_in：入场的「出现感」主要靠缩放，不对入场叠 fade
    if pe == "zoom_in":
        need_fade_in = False
    if pe == "none" and px == "none":
        return ""
    zoom_chain: list[str] = []
    zin = pe == "zoom_in"
    zout = px in ("zoom_in", "zoom_out")
    if (zin or zout) and not fill_canvas:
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
    *,
    fill_canvas: bool = False,
) -> tuple[str, str]:
    """返回 overlay 的 x、y 表达式（含基础居中 + 位移）；``enter_kind``/``exit_kind`` 可为 ``slide_up_wide`` 等。"""
    en0 = en - do
    bx = "0" if fill_canvas else "(W-w)/2"
    by = "0" if fill_canvas else "(H-h)/2"
    dx = "0"
    dy = "0"
    be_in, m_in = _slide_kind_parse(enter_kind)
    be_ex, m_ex = _slide_kind_parse(exit_kind)

    # enter
    if be_in == "slide_up":
        dy = (
            f"if(between(t\\,{st:.6f}\\,{st + di:.6f})\\,"
            f"((H-h)/2)*{m_in:.4f}*max(0\\,1-(t-{st:.6f})/{di:.6f})\\,0)"
        )
    elif be_in == "slide_down":
        dy = (
            f"if(between(t\\,{st:.6f}\\,{st + di:.6f})\\,"
            f"-((H-h)/2)*{m_in:.4f}*max(0\\,1-(t-{st:.6f})/{di:.6f})\\,0)"
        )
    elif be_in == "slide_left":
        dx = (
            f"if(between(t\\,{st:.6f}\\,{st + di:.6f})\\,"
            f"((W-w)/2)*{m_in:.4f}*max(0\\,1-(t-{st:.6f})/{di:.6f})\\,0)"
        )
    elif be_in == "slide_right":
        dx = (
            f"if(between(t\\,{st:.6f}\\,{st + di:.6f})\\,"
            f"-((W-w)/2)*{m_in:.4f}*max(0\\,1-(t-{st:.6f})/{di:.6f})\\,0)"
        )

    # exit（与入场方向相反的「离开」更自然）
    ex_dx = "0"
    ex_dy = "0"
    if be_ex == "slide_up":
        ex_dy = (
            f"if(between(t\\,{en0:.6f}\\,{en:.6f})\\,"
            f"-((H-h)/2)*{m_ex:.4f}*min(1\\,max(0\\,(t-{en0:.6f})/{do:.6f}))\\,0)"
        )
    elif be_ex == "slide_down":
        ex_dy = (
            f"if(between(t\\,{en0:.6f}\\,{en:.6f})\\,"
            f"((H-h)/2)*{m_ex:.4f}*min(1\\,max(0\\,(t-{en0:.6f})/{do:.6f}))\\,0)"
        )
    elif be_ex == "slide_left":
        ex_dx = (
            f"if(between(t\\,{en0:.6f}\\,{en:.6f})\\,"
            f"-((W-w)/2)*{m_ex:.4f}*min(1\\,max(0\\,(t-{en0:.6f})/{do:.6f}))\\,0)"
        )
    elif be_ex == "slide_right":
        ex_dx = (
            f"if(between(t\\,{en0:.6f}\\,{en:.6f})\\,"
            f"((W-w)/2)*{m_ex:.4f}*min(1\\,max(0\\,(t-{en0:.6f})/{do:.6f}))\\,0)"
        )

    x_e = f"{bx}+({dx})+({ex_dx})"
    y_e = f"{by}+({dy})+({ex_dy})"
    return x_e, y_e


def hook_media_overlay_xy(
    st: float,
    en: float,
    win_dur: float,
    plan: HookMotionPlan,
    *,
    fill_canvas: bool = False,
) -> tuple[str, str]:
    if fill_canvas:
        return "0", "0"
    di, do = clamp_motion_durations(win_dur, plan.d_in, plan.d_out)
    ex = plan.enter
    xo = plan.exit_p
    if _slide_kind_active(ex) or _slide_kind_active(xo):
        return _slide_delta_overlay(st, en, di, do, ex, xo, fill_canvas=fill_canvas)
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
    be_in, mv_in = _slide_kind_parse(enter_kind)
    be_ex, mv_ex = _slide_kind_parse(exit_kind)
    off_in = 28.0 * mv_in
    off_ex = 28.0 * mv_ex
    parts: list[str] = [f"({base_y})"]
    if be_in == "slide_up":
        parts.append(
            f"+if(lt(t\\,{st:.3f})\\,{off_in:.3f}\\,"
            f"if(lt(t\\,{st + di:.3f})\\,(1-(t-{st:.3f})/{di:.3f})*{off_in:.3f}\\,0))"
        )
    elif be_in == "slide_down":
        parts.append(
            f"-if(lt(t\\,{st:.3f})\\,{off_in:.3f}\\,"
            f"if(lt(t\\,{st + di:.3f})\\,(1-(t-{st:.3f})/{di:.3f})*{off_in:.3f}\\,0))"
        )
    if be_ex == "slide_up":
        parts.append(
            f"-if(gt(t\\,{en0:.3f})\\,"
            f"if(lt(t\\,{en:.3f})\\,(t-{en0:.3f})/{do:.3f}*{off_ex:.3f}\\,0)\\,0)"
        )
    elif be_ex == "slide_down":
        parts.append(
            f"+if(gt(t\\,{en0:.3f})\\,"
            f"if(lt(t\\,{en:.3f})\\,(t-{en0:.3f})/{do:.3f}*{off_ex:.3f}\\,0)\\,0)"
        )
    return "".join(parts)


def _text_pop_y(st: float, di: float, base_y: str, amp: float = 16.0) -> str:
    return (
        f"({base_y})-"
        f"if(lt(t\\,{st:.3f})\\,0\\,"
        f"if(lt(t\\,{st + di:.3f})\\,"
        f"(sin((t-{st:.3f})/{di:.3f}*PI))*{amp:.3f}\\,0))"
    )


def _text_pop_out_y(en0: float, en: float, do: float, amp: float = 16.0) -> str:
    """离场窗内与弹入同形的竖向弹跳（接在已有 ``y`` 表达式后）。"""
    return (
        f"-if(gt(t\\,{en0:.3f})\\,"
        f"if(lt(t\\,{en:.3f})\\,"
        f"(sin((t-{en0:.3f})/{do:.3f}*PI))*{amp:.3f}\\,0)\\,0)"
    )


def _text_paste_y(st: float, d: float, base_y: str, drop: float = 18.0) -> str:
    return (
        f"({base_y})-"
        f"if(lt(t\\,{st:.3f})\\,{drop:.3f}\\,"
        f"if(lt(t\\,{st + d:.3f})\\,(1-(t-{st:.3f})/{d:.3f})*{drop:.3f}\\,0))"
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

    if _slide_kind_active(ex) or ex in (
        "fade_in",
        "pop_in",
        "pop_in_soft",
        "pop_in_strong",
        "paste",
        "paste_soft",
        "zoom_in",
    ):
        _chain_alpha(
            f"if(lt(t\\,{st:.3f})\\,0\\,"
            f"if(lt(t\\,{st + di:.3f})\\,(t-{st:.3f})/{di:.3f}\\,1))"
        )
    if xo == "fade_out":
        _chain_alpha(
            f"if(gt(t\\,{en0:.3f})\\,"
            f"if(lt(t\\,{en:.3f})\\,({en:.3f}-t)/{do:.3f}\\,0)\\,1)"
        )

    y_out = y_base
    x_out = x_base

    slide_v = {"slide_up", "slide_down"}
    slide_h = {"slide_left", "slide_right"}
    be_v_in, _ = _slide_kind_parse(ex)
    be_v_out, _ = _slide_kind_parse(xo)
    if be_v_in in slide_v or be_v_out in slide_v:
        y_out = _text_slide_offset_v(st, en, di, do, y_base, ex, xo)
    be_in_h, mh_in = _slide_kind_parse(ex)
    be_xo_h, mh_ex = _slide_kind_parse(xo)
    off_base = 36.0
    x_parts: list[str] = [f"({x_base})"]
    if be_in_h == "slide_right":
        oi = off_base * mh_in
        x_parts.append(
            f"+if(lt(t\\,{st:.3f})\\,{oi:.3f}\\,"
            f"if(lt(t\\,{st + di:.3f})\\,(1-(t-{st:.3f})/{di:.3f})*{oi:.3f}\\,0))"
        )
    elif be_in_h == "slide_left":
        oi = off_base * mh_in
        x_parts.append(
            f"-if(lt(t\\,{st:.3f})\\,{oi:.3f}\\,"
            f"if(lt(t\\,{st + di:.3f})\\,(1-(t-{st:.3f})/{di:.3f})*{oi:.3f}\\,0))"
        )
    if be_xo_h == "slide_right":
        oe = off_base * mh_ex
        x_parts.append(
            f"+if(gt(t\\,{en0:.3f})\\,"
            f"if(lt(t\\,{en:.3f})\\,(t-{en0:.3f})/{do:.3f}*{oe:.3f}\\,0)\\,0)"
        )
    elif be_xo_h == "slide_left":
        oe = off_base * mh_ex
        x_parts.append(
            f"-if(gt(t\\,{en0:.3f})\\,"
            f"if(lt(t\\,{en:.3f})\\,(t-{en0:.3f})/{do:.3f}*{oe:.3f}\\,0)\\,0)"
        )
    if be_in_h in slide_h or be_xo_h in slide_h:
        x_out = "".join(x_parts)

    if ex == "pop_in":
        y_out = _text_pop_y(st, di, y_out, 16.0)
    elif ex == "pop_in_soft":
        y_out = _text_pop_y(st, di, y_out, 9.0)
    elif ex == "pop_in_strong":
        y_out = _text_pop_y(st, di, y_out, 24.0)
    elif ex == "paste":
        y_out = _text_paste_y(st, di, y_base, 18.0)
        a_d = min(max(0.1, di), 0.18)
        _chain_alpha(
            f"if(lt(t\\,{st:.3f})\\,0\\,"
            f"if(lt(t\\,{st + a_d:.3f})\\,(t-{st:.3f})/{a_d:.3f}\\,1))"
        )
    elif ex == "paste_soft":
        y_out = _text_paste_y(st, di, y_base, 11.0)
        a_d = min(max(0.1, di), 0.15)
        _chain_alpha(
            f"if(lt(t\\,{st:.3f})\\,0\\,"
            f"if(lt(t\\,{st + a_d:.3f})\\,(t-{st:.3f})/{a_d:.3f}\\,1))"
        )

    if xo == "pop_out":
        y_out = f"({y_out}){_text_pop_out_y(en0, en, do, 16.0)}"
    elif xo == "pop_out_soft":
        y_out = f"({y_out}){_text_pop_out_y(en0, en, do, 9.0)}"
    elif xo == "pop_out_strong":
        y_out = f"({y_out}){_text_pop_out_y(en0, en, do, 24.0)}"

    return alpha, x_out, y_out
