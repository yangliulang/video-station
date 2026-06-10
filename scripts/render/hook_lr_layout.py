"""口播人物左右分栏叠字板式（drawtext 多行）。

用户在钩内正文用 ``||`` 分隔左右栏，换行分隔各行，例如::

    核心观点
    非常重要||一定要
    记住这点

配置键 ``hook_lr_layout_preset`` 选用下列预设之一；与单条居中 ``text``/``y`` 互斥，
启用后由本模块展开为多段 ``drawtext``。"""

from __future__ import annotations

import re
from typing import Any

HOOK_LR_LAYOUT_PRESET_LABELS: tuple[tuple[str, str], ...] = (
    ("lr_big_emphasis", "样式1 · 左右大字强调"),
    ("lr_segmented", "样式2 · 左右分段信息"),
    ("lr_grouped_points", "样式3 · 左右分组要点"),
    ("lr_contrast", "样式4 · 左右对比"),
    ("lr_steps", "样式5 · 左右步骤流程"),
    ("lr_summary", "样式6 · 左右结论总结"),
)


def normalize_hook_lr_layout_preset(raw: Any) -> str:
    s = str(raw or "").strip().lower().replace("-", "_")
    if not s or s in ("none", "off", "false"):
        return ""
    aliases = {
        "big": "lr_big_emphasis",
        "style1": "lr_big_emphasis",
        "segment": "lr_segmented",
        "style2": "lr_segmented",
        "points": "lr_grouped_points",
        "style3": "lr_grouped_points",
        "compare": "lr_contrast",
        "contrast": "lr_contrast",
        "style4": "lr_contrast",
        "steps": "lr_steps",
        "style5": "lr_steps",
        "summary": "lr_summary",
        "style6": "lr_summary",
    }
    if s in aliases:
        return aliases[s]
    known = {a for a, _ in HOOK_LR_LAYOUT_PRESET_LABELS}
    return s if s in known else ""


def parse_lr_hook_sides(text: str) -> tuple[list[str], list[str]]:
    """``||`` 分左右；否则按行对半切到左右。"""
    raw = (
        str(text or "")
        .replace("\r\n", "\n")
        .replace("\\r\\n", "\n")
        .replace("\\n", "\n")
        .strip()
    )
    if not raw:
        return [], []
    if "||" in raw:
        left_s, right_s = raw.split("||", 1)
    else:
        lines = [ln.strip() for ln in raw.split("\n") if ln.strip()]
        return lines, []
    left = [ln.strip() for ln in left_s.split("\n") if ln.strip()]
    right = [ln.strip() for ln in right_s.split("\n") if ln.strip()]
    return left, right


def _lines_nonempty(lines: list[str]) -> list[str]:
    return [str(x).strip() for x in lines if str(x).strip()]


def _strip_list_prefix(line: str) -> str:
    return re.sub(r"^[\d０-９]+[.．、)\）]\s*", "", str(line).strip())


def _scale_px(canvas_h: int, ratio: float, *, floor: int = 18, cap: int = 220) -> int:
    return max(floor, min(cap, int(float(canvas_h) * ratio * (4.0 / 3.0))))


def _block_y_start(
    _canvas_h: int, line_count: int, line_h_ratio: float, *, anchor: str = "center"
) -> float:
    """返回首行顶部 y 比例（乘 ``h-text_h`` 前的系数，或配合固定行高估算）。"""
    gap = line_h_ratio * 1.22
    block = max(0.0, float(line_count - 1) * gap + line_h_ratio)
    if anchor == "top":
        return 0.14
    if anchor == "upper":
        return max(0.12, 0.22 - block * 0.04)
    # center
    return max(0.08, 0.50 - block / 2.0)


def _y_expr(canvas_h: int, line_idx: int, y0_ratio: float, line_h_ratio: float) -> str:
    step = line_h_ratio
    y_frac = y0_ratio + float(line_idx) * step
    return f"(h-text_h)*{y_frac:.4f}"


def _line_h_ratio(
    canvas_h: int, ratio_1080: float, *font_sizes: int, leading: float = 1.28
) -> float:
    """固定板式节奏的行顶间距。

    取「板式固定节奏」与「当前最大字号所需安全行高」两者较大值。
    这样右侧文字被压小后不会单独变紧，但大字号也不会互相压住。
    """
    max_fs = max([float(x) for x in font_sizes if x], default=0.0)
    auto = (max_fs * float(leading) / float(canvas_h)) if max_fs > 0 else 0.0
    return max(0.045, min(0.24, max(float(ratio_1080), auto)))


def _x_left(align: str) -> str:
    return "w*0.05"


def _x_right(align: str) -> str:
    return "w*0.70"


def _visual_text_units(text: str) -> float:
    """粗估文字视觉宽度；CJK 约 1em，ASCII/数字约 0.58em。"""
    units = 0.0
    for ch in str(text or ""):
        if ch.isspace():
            units += 0.35
        elif ord(ch) < 128:
            units += 0.58
        else:
            units += 1.0
    return max(1.0, units)


def _fit_font_size(text: str, desired: int, *, side: str, canvas_w: int) -> int:
    """按左右文字区可用宽度压字号，避免 drawtext 超出画面。"""
    # 与 _x_left/_x_right 保持一致：左右栏都留一点安全边距。
    zone_ratio = 0.34 if side == "left" else 0.27
    max_px = max(80.0, float(canvas_w) * zone_ratio)
    units = _visual_text_units(text)
    cap = int(max_px / units)
    return max(18, min(int(desired), cap))


def _layer(
    text: str,
    *,
    x: str,
    y: str,
    font_size: int,
    cfg_h: dict[str, Any],
) -> dict[str, Any]:
    return {
        "text": text,
        "x": x,
        "y": y,
        "font_size": font_size,
        "font_color": "white",
        "border_w": 0,
        "box": False,
    }


def build_lr_layout_layers(
    preset_key: str,
    content: str,
    cfg_h: dict[str, Any],
    *,
    canvas_h: int,
    canvas_w: int | None = None,
) -> list[dict[str, Any]]:
    """由钩内/叠层文案生成多段 drawtext 参数（不含 textfile 路径）。"""
    pk = normalize_hook_lr_layout_preset(preset_key)
    if not pk:
        return []
    ch = max(480, min(4096, int(canvas_h)))
    cw = max(640, min(8192, int(canvas_w or round(ch * 16.0 / 9.0))))
    left, right = parse_lr_hook_sides(content)
    left = _lines_nonempty(left)
    right = _lines_nonempty(right)
    if not left and not right:
        return []
    layers: list[dict[str, Any]] = []

    if pk == "lr_big_emphasis":
        fs = _scale_px(ch, 0.105)
        lh = _line_h_ratio(ch, 0.115, fs)
        for i, ln in enumerate(left):
            layers.append(
                _layer(
                    ln,
                    x=_x_left("center"),
                    y=_y_expr(ch, i, _block_y_start(ch, len(left), lh), lh),
                    font_size=_fit_font_size(ln, fs, side="left", canvas_w=cw),
                    cfg_h=cfg_h,
                )
            )
        for i, ln in enumerate(right):
            layers.append(
                _layer(
                    ln,
                    x=_x_right("center"),
                    y=_y_expr(ch, i, _block_y_start(ch, len(right), lh), lh),
                    font_size=_fit_font_size(ln, fs, side="right", canvas_w=cw),
                    cfg_h=cfg_h,
                )
            )
        return layers

    if pk == "lr_segmented":
        fs_h = _scale_px(ch, 0.032)
        fs_b = _scale_px(ch, 0.070)
        lh_h, lh_b = _line_h_ratio(ch, 0.052, fs_h), _line_h_ratio(ch, 0.096, fs_b)
        y0 = _block_y_start(ch, max(len(left), len(right), 1), lh_b, anchor="upper")

        def _seg_side(lines: list[str], x_fn: str) -> None:
            if not lines:
                return
            head, body = lines[0], lines[1:]
            layers.append(
                _layer(
                    head,
                    x=x_fn,
                    y=_y_expr(ch, 0, y0, lh_h),
                    font_size=_fit_font_size(
                        head,
                        fs_h,
                        side="right" if x_fn == _x_right("center") else "left",
                        canvas_w=cw,
                    ),
                    cfg_h=cfg_h,
                )
            )
            for i, ln in enumerate(body):
                layers.append(
                    _layer(
                        ln,
                        x=x_fn,
                        y=_y_expr(ch, i, y0 + lh_h * 1.18, lh_b),
                        font_size=_fit_font_size(
                            ln,
                            fs_b,
                            side="right" if x_fn == _x_right("center") else "left",
                            canvas_w=cw,
                        ),
                        cfg_h=cfg_h,
                    )
                )

        _seg_side(left, _x_left("center"))
        _seg_side(right, _x_right("center"))
        return layers

    if pk == "lr_grouped_points":
        fs_h = _scale_px(ch, 0.058)
        fs_i = _scale_px(ch, 0.044)
        lh_h, lh_i = _line_h_ratio(ch, 0.070, fs_h), _line_h_ratio(ch, 0.060, fs_i)
        y0 = _block_y_start(ch, max(len(left), len(right), 1), lh_i, anchor="upper")

        def _grp(lines: list[str], x_fn: str) -> None:
            if not lines:
                return
            layers.append(
                _layer(
                    lines[0],
                    x=x_fn,
                    y=_y_expr(ch, 0, y0, lh_h),
                    font_size=_fit_font_size(
                        lines[0],
                        fs_h,
                        side="right" if x_fn == _x_right("left") else "left",
                        canvas_w=cw,
                    ),
                    cfg_h=cfg_h,
                )
            )
            for i, ln in enumerate(lines[1:]):
                body = _strip_list_prefix(ln)
                if not re.match(r"^[\d０-９]", ln):
                    body = f"{i + 1}. {body}"
                layers.append(
                    _layer(
                        body,
                        x=x_fn,
                        y=_y_expr(ch, i, y0 + lh_h * 1.08, lh_i),
                        font_size=_fit_font_size(
                            body,
                            fs_i,
                            side="right" if x_fn == _x_right("left") else "left",
                            canvas_w=cw,
                        ),
                        cfg_h=cfg_h,
                    )
                )

        _grp(left, _x_left("left"))
        _grp(right, _x_right("left"))
        return layers

    if pk == "lr_contrast":
        fs_label = _scale_px(ch, 0.056)
        fs_body = _scale_px(ch, 0.074)
        lh = _line_h_ratio(ch, 0.098, fs_label, fs_body)
        for i, ln in enumerate(left):
            layers.append(
                _layer(
                    ln,
                    x=_x_left("center"),
                    y=_y_expr(ch, i, _block_y_start(ch, len(left), lh), lh),
                    font_size=_fit_font_size(
                        ln, fs_label if i == 0 else fs_body, side="left", canvas_w=cw
                    ),
                    cfg_h=cfg_h,
                )
            )
        for i, ln in enumerate(right):
            layers.append(
                _layer(
                    ln,
                    x=_x_right("center"),
                    y=_y_expr(ch, i, _block_y_start(ch, len(right), lh), lh),
                    font_size=_fit_font_size(
                        ln,
                        fs_label if i == 0 else fs_body,
                        side="right",
                        canvas_w=cw,
                    ),
                    cfg_h=cfg_h,
                )
            )
        return layers

    if pk == "lr_steps":
        fs_step = _scale_px(ch, 0.050)
        fs_r = _scale_px(ch, 0.076)
        lh_l, lh_r = _line_h_ratio(ch, 0.070, fs_step), _line_h_ratio(ch, 0.100, fs_r)
        y0_l = _block_y_start(ch, len(left), lh_l)
        for i, ln in enumerate(left):
            clean = _strip_list_prefix(ln)
            num = f"{i + 1:02d}"
            layers.append(
                _layer(
                    f"{num}  {clean}",
                    x=_x_left("left"),
                    y=_y_expr(ch, i, y0_l, lh_l),
                    font_size=_fit_font_size(
                        f"{num}  {clean}", fs_step, side="left", canvas_w=cw
                    ),
                    cfg_h=cfg_h,
                )
            )
        y0_r = _block_y_start(ch, len(right), lh_r)
        for i, ln in enumerate(right):
            layers.append(
                _layer(
                    ln,
                    x=_x_right("center"),
                    y=_y_expr(ch, i, y0_r, lh_r),
                    font_size=_fit_font_size(ln, fs_r, side="right", canvas_w=cw),
                    cfg_h=cfg_h,
                )
            )
        return layers

    if pk == "lr_summary":
        fs_l = _scale_px(ch, 0.076)
        fs_r = _scale_px(ch, 0.046)
        lh_l = lh_r = _line_h_ratio(ch, 0.100, fs_l, fs_r)
        y0_l = _block_y_start(ch, len(left), lh_l)
        for i, ln in enumerate(left):
            layers.append(
                _layer(
                    ln,
                    x=_x_left("center"),
                    y=_y_expr(ch, i, y0_l, lh_l),
                    font_size=_fit_font_size(ln, fs_l, side="left", canvas_w=cw),
                    cfg_h=cfg_h,
                )
            )
        y0_r = _block_y_start(ch, len(right), lh_r)
        for i, ln in enumerate(right):
            body = _strip_list_prefix(ln)
            if not re.match(r"^[\d０-９]", ln):
                body = f"{i + 1}. {body}"
            layers.append(
                _layer(
                    body,
                    x=_x_right("left"),
                    y=_y_expr(ch, i, y0_r, lh_r),
                    font_size=_fit_font_size(body, fs_r, side="right", canvas_w=cw),
                    cfg_h=cfg_h,
                )
            )
        return layers

    return layers


def hook_cfg_uses_lr_layout(cfg_h: dict[str, Any]) -> bool:
    return bool(normalize_hook_lr_layout_preset(cfg_h.get("hook_lr_layout_preset")))
