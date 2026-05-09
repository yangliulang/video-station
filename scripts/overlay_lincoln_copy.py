#!/usr/bin/env python3
"""Overlay Lincoln marketing copy on the highway image."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SRC = Path(
    "/Users/yangyong/.cursor/projects/Users-yangyong-Desktop-video-work/assets/lincoln-highway-speed.png"
)
OUT = SRC.with_name("lincoln-highway-speed-with-copy.png")

# macOS font candidates: English wordmark + Chinese tagline
FONTS_EN = [
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/Library/Fonts/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]
FONTS_ZH = [
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
]


def load_font(paths: list[str], size: int) -> ImageFont.FreeTypeFont:
    for p in paths:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                continue
    return ImageFont.load_default()


def main() -> None:
    img = Image.open(SRC).convert("RGBA")
    w, h = img.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw_ov = ImageDraw.Draw(overlay)

    # Subtle top gradient for legibility
    for y in range(int(h * 0.22)):
        a = int(120 * (1 - y / (h * 0.22)))
        draw_ov.rectangle([0, y, w, y + 1], fill=(10, 12, 18, a))
    img = Image.alpha_composite(img, overlay)
    draw = ImageDraw.Draw(img)

    font_en = load_font(FONTS_EN, max(48, w // 22))
    font_zh = load_font(FONTS_ZH, max(26, w // 38))

    line1 = "LINCOLN"
    line2 = "静谧之旅 · 纵擎向前"

    # Measure
    bbox1 = draw.textbbox((0, 0), line1, font=font_en)
    tw1 = bbox1[2] - bbox1[0]
    th1 = bbox1[3] - bbox1[1]
    bbox2 = draw.textbbox((0, 0), line2, font=font_zh)
    tw2 = bbox2[2] - bbox2[0]
    th2 = bbox2[3] - bbox2[1]

    margin_x = int(w * 0.06)
    margin_y = int(h * 0.06)
    x1 = margin_x
    y1 = margin_y
    x2 = margin_x
    y2 = y1 + th1 + int(h * 0.022)

    # Text shadow + light fill (luxury contrast)
    shadow = (0, 0, 0,200)
    fill = (248, 246, 242, 255)
    for dx, dy in ((2, 2), (3, 3)):
        draw.text((x1 + dx, y1 + dy), line1, font=font_en, fill=shadow)
        draw.text((x2 + dx, y2 + dy), line2, font=font_zh, fill=shadow)
    draw.text((x1, y1), line1, font=font_en, fill=fill)
    draw.text((x2, y2), line2, font=font_zh, fill=fill)

    # Thin accent line under wordmark
    line_y = y2 + th2 + int(h * 0.018)
    draw.rectangle(
        [margin_x, line_y, margin_x + int(min(tw1, tw2) * 1.05), line_y + max(2, h // 360)],
        fill=(201, 169, 120, 255),
    )

    out = img.convert("RGB")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out.save(OUT, "PNG", optimize=True)
    print(OUT)


if __name__ == "__main__":
    main()
