#!/usr/bin/env python3
"""生成口播小窗外壳 PNG（矢量绘制）：3:4 竖版圆角主框 + 底部底标「六郎 Talk」。

默认输出 ``face/narration_pip_shell.png``（按最外框 tight 裁切，保留 alpha）。

用法（video-work 根目录）::

    python3 scripts/render/generate_narration_pip_shell.py
"""
from __future__ import annotations

import argparse
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFont

VIDEO_WORK = Path(__file__).resolve().parents[2]
DEFAULT_OUT = VIDEO_WORK / "face" / "narration_pip_shell.png"
DEFAULT_CLIP_MASK_OUT = VIDEO_WORK / "face" / "narration_pip_clip_mask.png"
DEFAULT_WIDTH = 768
DEFAULT_ASPECT = (3, 4)

FRAME_RGBA = (255, 255, 255, 255)
INNER_LINE_RGBA = (32, 34, 38, 210)
BADGE_STROKE_RGBA = (32, 34, 38, 255)
TEXT_RGBA = (16, 17, 20, 255)
LABEL = "六郎 Talk"

_FONT_CANDIDATES = (
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
)


def _load_font(size_px: int, *, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in _FONT_CANDIDATES:
        p = Path(path)
        if not p.is_file():
            continue
        try:
            index = 1 if bold and "PingFang" in p.name else 0
            return ImageFont.truetype(str(p), size=size_px, index=index)
        except OSError:
            try:
                return ImageFont.truetype(str(p), size=size_px)
            except OSError:
                continue
    return ImageFont.load_default()


def _layout(w: int, h: int) -> dict[str, int]:
    """按画布宽 ``w`` 比例布局；``h`` 为外框总高（3:4 竖版）。"""
    w = int(w)
    h = int(h)
    bw = max(14, int(round(w * 0.0215)))
    pad = max(4, bw // 3)
    corner_r = max(52, int(round(w * 0.072)))
    hairline = max(2, int(round(w * 0.0022)))
    badge_w = max(180, int(round(w * 0.40)))
    badge_h = max(52, int(round(w * 0.078)))
    badge_r = max(12, int(round(badge_h * 0.38)))
    notch_w = max(10, int(round(w * 0.014)))
    notch_d = max(6, int(round(w * 0.008)))
    badge_cx = w // 2
    bot_outer = h - pad
    badge_hb = bot_outer
    badge_ht = badge_hb - badge_h
    badge_cy = (badge_ht + badge_hb) // 2
    connector_y = badge_ht + max(2, bw // 3)
    return {
        "w": w,
        "h": h,
        "bw": bw,
        "pad": pad,
        "corner_r": corner_r,
        "hairline": hairline,
        "badge_w": badge_w,
        "badge_h": badge_h,
        "badge_r": badge_r,
        "notch_w": notch_w,
        "notch_d": notch_d,
        "badge_cx": badge_cx,
        "badge_ht": badge_ht,
        "badge_hb": badge_hb,
        "badge_cy": badge_cy,
        "connector_y": connector_y,
        "bot_outer": bot_outer,
    }


def outer_frame_crop_box(L: dict[str, int]) -> tuple[int, int, int, int]:
    """最外层圆角框外接矩形（PIL crop：right/bottom 不含）。"""
    pad = L["pad"]
    w, h = L["w"], L["h"]
    return pad, pad, w - pad, h - pad


def crop_to_outer_frame(img: Image.Image, L: dict[str, int]) -> Image.Image:
    """按最外框尺寸裁切，保留 RGBA/L 的 alpha。"""
    return img.crop(outer_frame_crop_box(L))


def clip_mask_from_shell(
    shell: Image.Image,
    *,
    alpha_cutoff: int = 127,
) -> Image.Image:
    """从 shell PNG 推导内窗裁切蒙版（白=视频可见，黑=隐藏）。

    自中心对低 alpha 区域 flood-fill，与 shell 透明内窗一致（含圆角、底标缺口）。
    """
    rgba = shell.convert("RGBA")
    w, h = rgba.size
    alpha = np.array(rgba)[:, :, 3]
    cx, cy = w // 2, h // 2
    if alpha[cy, cx] > alpha_cutoff:
        raise ValueError(f"shell 中心 ({cx},{cy}) 不在透明内窗内，无法推导蒙版")

    visited = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque([(cx, cy)])
    visited[cy, cx] = True
    while q:
        x, y = q.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if (
                0 <= nx < w
                and 0 <= ny < h
                and not visited[ny, nx]
                and alpha[ny, nx] <= alpha_cutoff
            ):
                visited[ny, nx] = True
                q.append((nx, ny))

    mask = np.zeros((h, w), dtype=np.uint8)
    mask[visited] = 255
    return Image.fromarray(mask, mode="L")


def _inner_window_mask(L: dict[str, int]) -> Image.Image:
    """内窗裁切蒙版：内圆角矩形为白，其余为黑（供 FFmpeg alphamerge）。"""
    w, h = L["w"], L["h"]
    pad, bw, corner_r = L["pad"], L["bw"], L["corner_r"]
    mask = Image.new("L", (w, h), 0)
    inner = (pad + bw, pad + bw, w - pad - bw - 1, h - pad - bw - 1)
    ir = max(6, corner_r - bw)
    ImageDraw.Draw(mask).rounded_rectangle(inner, radius=ir, fill=255)
    return mask


def _frame_ring_mask(L: dict[str, int]) -> Image.Image:
    w, h = L["w"], L["h"]
    pad, bw, corner_r = L["pad"], L["bw"], L["corner_r"]
    badge_cx, badge_w, connector_y = L["badge_cx"], L["badge_w"], L["connector_y"]

    mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(mask)
    outer = (pad, pad, w - pad - 1, h - pad - 1)
    inner = (pad + bw, pad + bw, w - pad - bw - 1, h - pad - bw - 1)
    ir = max(6, corner_r - bw)
    md.rounded_rectangle(outer, radius=corner_r, fill=255)
    hole = Image.new("L", (w, h), 0)
    ImageDraw.Draw(hole).rounded_rectangle(inner, radius=ir, fill=255)
    ring = ImageChops.subtract(mask, hole)

    wl, wr = badge_cx - badge_w // 2, badge_cx + badge_w // 2
    y0 = max(pad, connector_y - bw // 2)
    y1 = min(h - pad - 1, connector_y + bw // 2)
    ld = ImageDraw.Draw(ring)
    lx1, lx2 = pad + bw, wl
    rx1, rx2 = wr, w - pad - bw - 1
    if lx2 > lx1:
        ld.rectangle((lx1, y0, lx2, y1), fill=255)
    if rx2 > rx1:
        ld.rectangle((rx1, y0, rx2, y1), fill=255)
    return ring


def _inner_hairline_mask(L: dict[str, int]) -> Image.Image:
    w, h = L["w"], L["h"]
    pad, bw, corner_r, hairline = L["pad"], L["bw"], L["corner_r"], L["hairline"]
    inner = pad + bw
    ir = max(6, corner_r - bw)
    outer_line = (inner, inner, w - inner - 1, h - inner - 1)
    inner_line = (
        inner + hairline,
        inner + hairline,
        w - inner - hairline - 1,
        h - inner - hairline - 1,
    )
    ir2 = max(4, ir - hairline)
    m1 = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m1).rounded_rectangle(outer_line, radius=ir, fill=255)
    m2 = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m2).rounded_rectangle(inner_line, radius=ir2, fill=255)
    line = ImageChops.subtract(m1, m2)

    badge_cx, badge_w = L["badge_cx"], L["badge_w"]
    wl, wr = badge_cx - badge_w // 2, badge_cx + badge_w // 2
    cy = L["connector_y"]
    gap = max(4, hairline * 2)
    ImageDraw.Draw(line).rectangle((wl - gap, cy - gap, wr + gap, h), fill=0)
    return line


def _badge_mask(L: dict[str, int]) -> Image.Image:
    w, h = L["w"], L["h"]
    cx, cy = L["badge_cx"], L["badge_cy"]
    bw_b, bh, r = L["badge_w"], L["badge_h"], L["badge_r"]
    nw, nd = L["notch_w"], L["notch_d"]
    wl, wr = cx - bw_b // 2, cx + bw_b // 2
    ht, hb = cy - bh // 2, cy + bh // 2
    if hb > L["badge_hb"]:
        shift = hb - L["badge_hb"]
        ht -= shift
        hb -= shift
        cy -= shift

    mask = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(mask)
    d.rounded_rectangle((wl, ht, wr, hb), radius=r, fill=255)
    for anchor, sign in ((wl, 1), (wr, -1)):
        d.polygon(
            [
                (anchor, ht),
                (anchor + sign * nw, ht),
                (anchor + sign * (nw // 2), ht + nd),
            ],
            fill=0,
        )
    return mask


def _badge_stroke_mask(L: dict[str, int], stroke: int) -> Image.Image:
    outer = _badge_mask(L)
    L_in = {**L, "badge_w": L["badge_w"] - stroke * 2, "badge_h": L["badge_h"] - stroke * 2}
    inner = _badge_mask(L_in)
    return ImageChops.subtract(outer, inner)


def render_clip_mask_l(width: int = DEFAULT_WIDTH, height: int | None = None) -> Image.Image:
    w = int(width)
    h = int(height if height is not None else round(w * DEFAULT_ASPECT[1] / DEFAULT_ASPECT[0]))
    return _inner_window_mask(_layout(w, h))


def render_shell_rgba(width: int = DEFAULT_WIDTH, height: int | None = None) -> Image.Image:
    w = int(width)
    h = int(height if height is not None else round(w * DEFAULT_ASPECT[1] / DEFAULT_ASPECT[0]))
    L = _layout(w, h)

    rgba = Image.new("RGBA", (w, h), (0, 0, 0, 0))

    ring = _frame_ring_mask(L)
    frame_px = Image.new("RGBA", (w, h), FRAME_RGBA)
    rgba = Image.composite(frame_px, rgba, ring)

    hair = _inner_hairline_mask(L)
    hair_px = Image.new("RGBA", (w, h), INNER_LINE_RGBA)
    rgba = Image.composite(hair_px, rgba, hair)

    badge = _badge_mask(L)
    badge_px = Image.new("RGBA", (w, h), FRAME_RGBA)
    rgba = Image.composite(badge_px, rgba, badge)

    stroke_w = max(2, int(round(w * 0.0024)))
    bstroke = _badge_stroke_mask(L, stroke_w)
    stroke_px = Image.new("RGBA", (w, h), BADGE_STROKE_RGBA)
    rgba = Image.composite(stroke_px, rgba, bstroke)

    font_size = max(22, int(round(L["badge_h"] * 0.44)))
    font = _load_font(font_size)
    td = ImageDraw.Draw(rgba)
    bbox = td.textbbox((0, 0), LABEL, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx = L["badge_cx"] - tw // 2 - bbox[0]
    ty = L["badge_cy"] - th // 2 - bbox[1] - max(0, int(round(w * 0.002)))
    td.text((tx, ty), LABEL, font=font, fill=TEXT_RGBA)

    return rgba


def main() -> None:
    ap = argparse.ArgumentParser(description="生成口播小窗外壳 PNG（3:4 竖版圆角框 + 底标）")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument(
        "--clip-mask-out",
        type=Path,
        default=DEFAULT_CLIP_MASK_OUT,
        help="内窗裁切蒙版 PNG（灰度，白=可见）",
    )
    ap.add_argument(
        "--from-shell",
        type=Path,
        default=None,
        help="仅从已有 shell PNG 推导并写入 clip mask（不重新绘制 shell）",
    )
    ap.add_argument("--width", type=int, default=DEFAULT_WIDTH)
    ap.add_argument("--supersample", type=int, default=2)
    ap.add_argument(
        "--no-crop",
        action="store_true",
        help="shell 保留画布四边透明边距（不裁至最外框）",
    )
    args = ap.parse_args()
    mask_out = args.clip_mask_out.resolve()
    mask_out.parent.mkdir(parents=True, exist_ok=True)

    if args.from_shell is not None:
        shell_path = args.from_shell.resolve()
        if not shell_path.is_file():
            raise SystemExit(f"shell 不存在: {shell_path}")
        shell_img = Image.open(shell_path)
        mask_out_img = clip_mask_from_shell(shell_img)
        mask_out_img.save(mask_out, optimize=True)
        cw, ch = shell_img.size
        print(f"已从 {shell_path} 推导蒙版 → {mask_out} ({cw}x{ch})")
        return

    ss = max(1, int(args.supersample))
    base_w = int(args.width)
    base_h = int(round(base_w * DEFAULT_ASPECT[1] / DEFAULT_ASPECT[0]))
    hi_w = base_w * ss
    hi_h = base_h * ss
    shell_hi = render_shell_rgba(hi_w, hi_h)
    L_base = _layout(base_w, base_h)
    if ss > 1:
        shell_hi = shell_hi.resize((base_w, base_h), Image.Resampling.LANCZOS)
    shell_out = shell_hi if args.no_crop else crop_to_outer_frame(shell_hi, L_base)
    mask_out_img = clip_mask_from_shell(shell_out)
    out = args.out.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    shell_out.save(out, optimize=True)
    mask_out_img.save(mask_out, optimize=True)
    cw, ch = shell_out.size
    crop_note = "全画布" if args.no_crop else "最外框裁切"
    print(f"已写入 {out} ({cw}x{ch}，{crop_note})")
    print(f"已写入 {mask_out} ({cw}x{ch}，由 shell 推导内窗蒙版)")


if __name__ == "__main__":
    main()
