#!/usr/bin/env python3
"""Convert a 4:3 Douyin cover to 3:4 portrait layout."""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont


W, H = 1080, 1440
YELLOW = (255, 214, 0)
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
TEAL = (18, 52, 68)
TEAL_LIGHT = (28, 78, 98)


def load_font(size: int) -> ImageFont.FreeTypeFont:
    candidates = [
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/STHeiti Light.ttc",
    ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size, index=0)
    return ImageFont.load_default()


def draw_text_with_stroke(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int],
    stroke: int = 3,
    stroke_fill: tuple[int, int, int] = BLACK,
) -> None:
    draw.text(xy, text, font=font, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)


def rounded_rect(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    radius: int,
    fill: tuple[int, int, int, int],
) -> None:
    draw.rounded_rectangle(box, radius=radius, fill=fill)


def make_gradient_bg() -> Image.Image:
    canvas = Image.new("RGB", (W, H), TEAL)
    draw = ImageDraw.Draw(canvas)
    for y in range(H):
        t = y / H
        r = int(TEAL[0] * (1 - t) + TEAL_LIGHT[0] * t * 0.35)
        g = int(TEAL[1] * (1 - t) + TEAL_LIGHT[1] * t * 0.35)
        b = int(TEAL[2] * (1 - t) + TEAL_LIGHT[2] * t * 0.35)
        draw.line([(0, y), (W, y)], fill=(r, g, b))

    # Diagonal accent like original
    accent = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    adraw = ImageDraw.Draw(accent)
    adraw.polygon([(W, 0), (W, int(H * 0.55)), (int(W * 0.35), 0)], fill=(40, 110, 130, 90))
    canvas = Image.alpha_composite(canvas.convert("RGBA"), accent).convert("RGB")
    return canvas


def extract_portrait(src: Image.Image) -> Image.Image:
    """Crop person area, avoiding baked-in headline overlays."""
    sw, sh = src.size
    left = int(sw * 0.26)
    right = int(sw * 0.90)
    top = int(sh * 0.34)
    bottom = sh
    return src.crop((left, top, right, bottom))


def place_portrait(canvas: Image.Image, portrait: Image.Image) -> None:
    target_w = int(W * 0.96)
    scale = target_w / portrait.width
    target_h = int(portrait.height * scale)
    portrait = portrait.resize((target_w, target_h), Image.LANCZOS)
    x = (W - target_w) // 2
    y = 390
    canvas.paste(portrait, (x, y))


def draw_brush_band(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    color: tuple[int, int, int],
) -> None:
    draw.rectangle(box, fill=color)
    x0, y0, x1, y1 = box
    draw.polygon(
        [(x0 - 10, y0 + 10), (x0 + 22, y0 - 8), (x0 + 44, y0 + 12), (x0 + 10, y0 + 20)],
        fill=color,
    )
    draw.polygon(
        [(x1 + 10, y1 - 10), (x1 - 22, y1 + 8), (x1 - 44, y1 - 12), (x1 - 10, y1 - 20)],
        fill=color,
    )


def draw_torn_paper(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int]) -> None:
    x0, y0, x1, y1 = box
    draw.rectangle(box, fill=WHITE)
    teeth = 14
    step = (x1 - x0) / teeth
    points_top = [(x0, y0)]
    for i in range(teeth):
        px = x0 + i * step
        points_top.append((px + step * 0.5, y0 - (7 if i % 2 == 0 else 3)))
        points_top.append((px + step, y0))
    draw.polygon(points_top, fill=WHITE)


def draw_stamp(
    draw: ImageDraw.ImageDraw,
    center: tuple[int, int],
    text_lines: list[str],
    font: ImageFont.FreeTypeFont,
) -> None:
    cx, cy = center
    r = 88
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=YELLOW, width=5)
    draw.ellipse((cx - r + 10, cy - r + 10, cx + r - 10, cy + r - 10), outline=YELLOW, width=3)
    line_h = 32
    total_h = line_h * len(text_lines)
    y = cy - total_h // 2 + 6
    for line in text_lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        tw = bbox[2] - bbox[0]
        draw.text((cx - tw // 2, y), line, font=font, fill=YELLOW)
        y += line_h


def draw_info_box(
    base: Image.Image,
    box: tuple[int, int, int, int],
    icon: str,
    line1: str,
    line2: str,
    font_title: ImageFont.FreeTypeFont,
    font_body: ImageFont.FreeTypeFont,
) -> None:
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    rounded_rect(odraw, box, 18, (0, 0, 0, 185))
    base.alpha_composite(overlay)

    draw = ImageDraw.Draw(base)
    x0, y0, _, _ = box
    draw.text((x0 + 24, y0 + 18), icon, font=font_title, fill=YELLOW)
    draw.text((x0 + 78, y0 + 16), line1, font=font_title, fill=WHITE)
    draw.text((x0 + 78, y0 + 58), line2, font=font_body, fill=(220, 220, 220))


def compose_cover(src_path: Path, out_path: Path) -> None:
    src = Image.open(src_path).convert("RGB")
    portrait = extract_portrait(src)

    canvas = make_gradient_bg().convert("RGBA")
    place_portrait(canvas, portrait)

    # Soft shadow under portrait for depth
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow)
    sdraw.ellipse((120, 980, 960, 1120), fill=(0, 0, 0, 80))
    shadow = shadow.filter(ImageFilter.GaussianBlur(24))
    canvas = Image.alpha_composite(canvas, shadow)

    draw = ImageDraw.Draw(canvas)
    font_xl = load_font(76)
    font_lg = load_font(56)
    font_md = load_font(40)
    font_sm = load_font(32)
    font_stamp = load_font(28)

    # Top headline block
    draw_text_with_stroke(draw, (44, 48), "搭AI知识库", font_lg, WHITE, stroke=2)
    draw_brush_band(draw, (38, 128, 780, 214), BLACK)
    draw.text((52, 136), "一上线就乱编？", font=font_xl, fill=YELLOW)
    draw_torn_paper(draw, (38, 228, 840, 308))
    draw.text((54, 238), "问题不在模型！", font=font_lg, fill=BLACK)

    draw_stamp(draw, (910, 148), ["99%的人", "第一步就", "做错了！"], font_stamp)

    # Middle callout over chest area
    draw.polygon([(32, 332), (1048, 308), (1048, 384), (32, 408)], fill=BLACK)
    draw.text((68, 324), ">>>", font=font_md, fill=YELLOW)
    draw.text((166, 320), "别再把文档", font=font_md, fill=WHITE)
    draw.text((166, 368), "直接丢向量库了！", font=font_md, fill=YELLOW)

    draw_info_box(
        canvas,
        (48, 1010, 1032, 1138),
        "📄",
        "Demo问什么都能答",
        "一上线就开始乱编",
        font_md,
        font_sm,
    )
    draw_info_box(
        canvas,
        (48, 1158, 1032, 1286),
        "🗄",
        "以为丢文档+大模型=RAG?",
        "这才是99%的坑",
        font_md,
        font_sm,
    )

    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 1310, W, H), fill=YELLOW)
    cx, cy = 66, 1368
    draw.ellipse((cx - 28, cy - 28, cx + 28, cy + 28), outline=BLACK, width=4)
    draw.ellipse((cx - 16, cy - 16, cx + 16, cy + 16), outline=BLACK, width=3)
    draw.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), fill=BLACK)
    draw.text((112, 1348), "真正的RAG，从第一步就要做对！", font=font_md, fill=BLACK)

    vignette = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    vdraw = ImageDraw.Draw(vignette)
    vdraw.rectangle((0, 0, W, 340), fill=(0, 0, 0, 55))
    vdraw.rectangle((0, 960, W, H), fill=(0, 0, 0, 75))
    canvas = Image.alpha_composite(canvas, vignette)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_path, quality=95, subsampling=0)
    print(f"Saved {out_path} ({W}x{H})")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("src")
    parser.add_argument("-o", "--output", required=True)
    args = parser.parse_args()
    compose_cover(Path(args.src), Path(args.output))


if __name__ == "__main__":
    main()
