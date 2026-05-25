#!/usr/bin/env python3
"""生成口播小窗外壳 PNG（矢量绘制）：圆角主框 + 底部一体化底标「六郎 Talk」。

造型参照 ``face/小窗.png``：厚白边、内圈细线、底中圆角牌匾与框底贯通。

默认输出 ``face/narration_pip_shell.png``。

用法（video-work 根目录）::

    python3 scripts/render/generate_narration_pip_shell.py
"""
from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont

VIDEO_WORK = Path(__file__).resolve().parents[2]
DEFAULT_OUT = VIDEO_WORK / "face" / "narration_pip_shell.png"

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


def _layout(size: int) -> dict[str, int]:
    s = int(size)
    bw = max(14, int(round(s * 0.0215)))
    pad = max(4, bw // 3)
    corner_r = max(52, int(round(s * 0.072)))
    hairline = max(2, int(round(s * 0.0022)))
    badge_w = max(180, int(round(s * 0.40)))
    badge_h = max(52, int(round(s * 0.078)))
    badge_r = max(12, int(round(badge_h * 0.38)))
    notch_w = max(10, int(round(s * 0.014)))
    notch_d = max(6, int(round(s * 0.008)))
    badge_cx = s // 2
    bot_outer = s - pad
    badge_hb = bot_outer
    badge_ht = badge_hb - badge_h
    badge_cy = (badge_ht + badge_hb) // 2
    connector_y = badge_ht + max(2, bw // 3)
    return {
        "s": s,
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


def _frame_ring_mask(L: dict[str, int]) -> Image.Image:
    s, pad, bw, corner_r = L["s"], L["pad"], L["bw"], L["corner_r"]
    badge_cx, badge_w, connector_y = L["badge_cx"], L["badge_w"], L["connector_y"]

    mask = Image.new("L", (s, s), 0)
    md = ImageDraw.Draw(mask)
    outer = (pad, pad, s - pad - 1, s - pad - 1)
    inner = (pad + bw, pad + bw, s - pad - bw - 1, s - pad - bw - 1)
    ir = max(6, corner_r - bw)
    md.rounded_rectangle(outer, radius=corner_r, fill=255)
    hole = Image.new("L", (s, s), 0)
    ImageDraw.Draw(hole).rounded_rectangle(inner, radius=ir, fill=255)
    ring = ImageChops.subtract(mask, hole)

    wl, wr = badge_cx - badge_w // 2, badge_cx + badge_w // 2
    y0 = max(pad, connector_y - bw // 2)
    y1 = min(s - pad - 1, connector_y + bw // 2)
    ld = ImageDraw.Draw(ring)
    lx1, lx2 = pad + bw, wl
    rx1, rx2 = wr, s - pad - bw - 1
    if lx2 > lx1:
        ld.rectangle((lx1, y0, lx2, y1), fill=255)
    if rx2 > rx1:
        ld.rectangle((rx1, y0, rx2, y1), fill=255)
    return ring


def _inner_hairline_mask(L: dict[str, int]) -> Image.Image:
    s, pad, bw, corner_r, hairline = (
        L["s"],
        L["pad"],
        L["bw"],
        L["corner_r"],
        L["hairline"],
    )
    inner = pad + bw
    ir = max(6, corner_r - bw)
    outer_line = (inner, inner, s - inner - 1, s - inner - 1)
    inner_line = (
        inner + hairline,
        inner + hairline,
        s - inner - hairline - 1,
        s - inner - hairline - 1,
    )
    ir2 = max(4, ir - hairline)
    m1 = Image.new("L", (s, s), 0)
    ImageDraw.Draw(m1).rounded_rectangle(outer_line, radius=ir, fill=255)
    m2 = Image.new("L", (s, s), 0)
    ImageDraw.Draw(m2).rounded_rectangle(inner_line, radius=ir2, fill=255)
    line = ImageChops.subtract(m1, m2)

    badge_cx, badge_w = L["badge_cx"], L["badge_w"]
    wl, wr = badge_cx - badge_w // 2, badge_cx + badge_w // 2
    cy = L["connector_y"]
    gap = max(4, hairline * 2)
    ImageDraw.Draw(line).rectangle((wl - gap, cy - gap, wr + gap, s), fill=0)
    return line


def _badge_mask(L: dict[str, int]) -> Image.Image:
    s = L["s"]
    cx, cy = L["badge_cx"], L["badge_cy"]
    w, h, r = L["badge_w"], L["badge_h"], L["badge_r"]
    nw, nd = L["notch_w"], L["notch_d"]
    wl, wr = cx - w // 2, cx + w // 2
    ht, hb = cy - h // 2, cy + h // 2
    if hb > L["badge_hb"]:
        shift = hb - L["badge_hb"]
        ht -= shift
        hb -= shift
        cy -= shift

    mask = Image.new("L", (s, s), 0)
    d = ImageDraw.Draw(mask)
    d.rounded_rectangle((wl, ht, wr, hb), radius=r, fill=255)
  # 顶角与主框衔接的内凹切角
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


def render_shell_rgba(size: int = 1024) -> Image.Image:
    L = _layout(size)
    s = L["s"]

    rgba = Image.new("RGBA", (s, s), (0, 0, 0, 0))

    ring = _frame_ring_mask(L)
    frame_px = Image.new("RGBA", (s, s), FRAME_RGBA)
    rgba = Image.composite(frame_px, rgba, ring)

    hair = _inner_hairline_mask(L)
    hair_px = Image.new("RGBA", (s, s), INNER_LINE_RGBA)
    rgba = Image.composite(hair_px, rgba, hair)

    badge = _badge_mask(L)
    badge_px = Image.new("RGBA", (s, s), FRAME_RGBA)
    rgba = Image.composite(badge_px, rgba, badge)

    stroke_w = max(2, int(round(s * 0.0024)))
    bstroke = _badge_stroke_mask(L, stroke_w)
    stroke_px = Image.new("RGBA", (s, s), BADGE_STROKE_RGBA)
    rgba = Image.composite(stroke_px, rgba, bstroke)

    font_size = max(22, int(round(L["badge_h"] * 0.44)))
    font = _load_font(font_size)
    td = ImageDraw.Draw(rgba)
    bbox = td.textbbox((0, 0), LABEL, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx = L["badge_cx"] - tw // 2 - bbox[0]
    ty = L["badge_cy"] - th // 2 - bbox[1] - max(0, int(round(s * 0.002)))
    td.text((tx, ty), LABEL, font=font, fill=TEXT_RGBA)

    return rgba


def render_shell_svg(size: int = 1024) -> str:
    L = _layout(size)
    s = L["s"]
    pad, bw, corner_r = L["pad"], L["bw"], L["corner_r"]
    inner = pad + bw
    ir = max(6, corner_r - bw)
    cx = L["badge_cx"]
    wl, wr = cx - L["badge_w"] // 2, cx + L["badge_w"] // 2
    ht, hb = L["badge_ht"], L["badge_hb"]
    br = L["badge_r"]
    cy = L["connector_y"]
    y0, y1 = cy - bw // 2, cy + bw // 2
    stroke = max(2, int(round(s * 0.0024)))

    return f'''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{s}" height="{s}" viewBox="0 0 {s} {s}">
  <defs>
    <mask id="ring">
      <rect width="{s}" height="{s}" fill="white"/>
      <rect x="{inner}" y="{inner}" width="{s - 2 * inner}" height="{s - 2 * inner}" rx="{ir}" fill="black"/>
    </mask>
  </defs>
  <rect x="{pad}" y="{pad}" width="{s - 2 * pad}" height="{s - 2 * pad}" rx="{corner_r}" fill="#fff" mask="url(#ring)"/>
  <rect x="{inner}" y="{y0}" width="{max(0, wl - inner)}" height="{max(1, y1 - y0)}" fill="#fff"/>
  <rect x="{wr}" y="{y0}" width="{max(0, s - inner - wr)}" height="{max(1, y1 - y0)}" fill="#fff"/>
  <rect x="{wl}" y="{ht}" width="{wr - wl}" height="{hb - ht}" rx="{br}" fill="#fff" stroke="#202226" stroke-width="{stroke}"/>
  <text x="{cx}" y="{L['badge_cy']}" text-anchor="middle" dominant-baseline="middle"
        font-family="PingFang SC, Noto Sans SC, sans-serif" font-size="{max(22, int(L['badge_h'] * 0.44))}"
        font-weight="600" fill="#101114">{LABEL}</text>
</svg>
'''


def main() -> None:
    ap = argparse.ArgumentParser(description="生成口播小窗外壳 PNG（圆角框 + 底标）")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--svg-out", type=Path, default=VIDEO_WORK / "face" / "narration_pip_shell.svg")
    ap.add_argument("--size", type=int, default=1024)
    ap.add_argument("--supersample", type=int, default=2)
    ap.add_argument("--no-svg", action="store_true")
    args = ap.parse_args()
    ss = max(1, int(args.supersample))
    base = int(args.size)
    hi = base * ss
    img = render_shell_rgba(hi)
    if ss > 1:
        img = img.resize((base, base), Image.Resampling.LANCZOS)
    out = args.out.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, optimize=True)
    print(f"已写入 {out} ({base}x{base})")
    if not args.no_svg:
        svg_out = args.svg_out.resolve()
        svg_out.write_text(render_shell_svg(base), encoding="utf-8")
        print(f"已写入 {svg_out}")


if __name__ == "__main__":
    main()
