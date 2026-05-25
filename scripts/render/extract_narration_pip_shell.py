#!/usr/bin/env python3
"""从 ``face/小窗.png`` 抠出口播小窗外壳（旧方案，易有脏边）。

**推荐**用矢量生成：``python3 scripts/render/generate_narration_pip_shell.py``

输出默认 ``face/narration_pip_shell.png``，供 ``pipeline_07`` 的 ``narration_pip`` 叠加。

用法（在 video-work 根目录）::

    python3 scripts/render/extract_narration_pip_shell.py
    python3 scripts/render/extract_narration_pip_shell.py --src face/小窗.png --out face/narration_pip_shell.png
"""
from __future__ import annotations

import argparse
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image

VIDEO_WORK = Path(__file__).resolve().parents[2]
DEFAULT_SRC = VIDEO_WORK / "face" / "小窗.png"
DEFAULT_OUT = VIDEO_WORK / "face" / "narration_pip_shell.png"


def _dilate(mask: np.ndarray, radius: int) -> np.ndarray:
    out = mask.copy()
    for _ in range(max(0, radius)):
        acc = out.copy()
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                acc |= np.roll(np.roll(out, dy, axis=0), dx, axis=1)
        out = acc
    return out


def extract_shell_rgba(arr: np.ndarray) -> np.ndarray:
    """输入 RGBA uint8，返回仅保留外框 + 底标文字的 RGBA。"""
    h, w = arr.shape[:2]
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    lum = (r.astype(np.int32) + g.astype(np.int32) + b.astype(np.int32)) // 3
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    chroma = mx - mn

    is_white = (lum >= 195) & (chroma <= 55)
    y_idx = np.arange(h)[:, None]
    badge_zone = y_idx >= int(h * 0.78)
    white_dil = _dilate(is_white, 4)
    is_logo_text = badge_zone & (lum <= 110) & (chroma <= 55) & white_dil

    outside = np.zeros((h, w), dtype=bool)

    def flood_outside(sy: int, sx: int) -> None:
        if outside[sy, sx] or is_white[sy, sx] or is_logo_text[sy, sx]:
            return
        q: deque[tuple[int, int]] = deque([(sy, sx)])
        outside[sy, sx] = True
        while q:
            y, x = q.popleft()
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ny, nx = y + dy, x + dx
                if ny < 0 or ny >= h or nx < 0 or nx >= w or outside[ny, nx]:
                    continue
                if is_white[ny, nx] or is_logo_text[ny, nx]:
                    continue
                if lum[ny, nx] >= 140:
                    continue
                outside[ny, nx] = True
                q.append((ny, nx))

    for pt in ((0, 0), (0, w - 1), (h - 1, 0), (h - 1, w - 1)):
        flood_outside(*pt)

    hole = np.zeros((h, w), dtype=bool)
    cy, cx = h // 2, w // 2
    seed: tuple[int, int] | None = None
    for rad in range(0, min(h, w) // 2):
        for dy in range(-rad, rad + 1, max(1, rad // 4 or 1)):
            for dx in range(-rad, rad + 1, max(1, rad // 4 or 1)):
                y, x = cy + dy, cx + dx
                if (
                    0 <= y < h
                    and 0 <= x < w
                    and not is_white[y, x]
                    and not is_logo_text[y, x]
                    and not outside[y, x]
                ):
                    seed = (y, x)
                    break
            if seed:
                break
        if seed:
            break
    if seed is None:
        raise RuntimeError("无法定位小窗中间区域种子点，请检查源图")

    q: deque[tuple[int, int]] = deque([seed])
    hole[seed[0], seed[1]] = True
    while q:
        y, x = q.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = y + dy, x + dx
            if ny < 0 or ny >= h or nx < 0 or nx >= w or hole[ny, nx]:
                continue
            if is_white[ny, nx] or is_logo_text[ny, nx] or outside[ny, nx]:
                continue
            if lum[ny, nx] >= 185 and chroma[ny, nx] < 75:
                continue
            hole[ny, nx] = True
            q.append((ny, nx))

    keep = (is_white | is_logo_text) & ~hole & ~outside
    alpha = np.where(keep, 255, 0).astype(np.uint8)
    return np.dstack([r, g, b, alpha])


def crop_to_opaque(rgba: np.ndarray, pad: int = 2) -> np.ndarray:
    ys, xs = np.where(rgba[:, :, 3] > 0)
    if ys.size == 0:
        return rgba
    y0 = max(0, int(ys.min()) - pad)
    y1 = min(rgba.shape[0], int(ys.max()) + 1 + pad)
    x0 = max(0, int(xs.min()) - pad)
    x1 = min(rgba.shape[1], int(xs.max()) + 1 + pad)
    return rgba[y0:y1, x0:x1]


def main() -> None:
    ap = argparse.ArgumentParser(description="抠出口播小窗外壳 PNG")
    ap.add_argument("--src", type=Path, default=DEFAULT_SRC)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--pad", type=int, default=2, help="裁切透明边后保留像素边距")
    args = ap.parse_args()
    src = args.src.resolve()
    out = args.out.resolve()
    if not src.is_file():
        raise SystemExit(f"源图不存在: {src}")

    raw = np.array(Image.open(src).convert("RGBA"), dtype=np.uint8)
    shell = extract_shell_rgba(raw)
    shell = crop_to_opaque(shell, pad=max(0, int(args.pad)))
    out.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(shell).save(out, optimize=True)
    print(f"已写入 {out} ({shell.shape[1]}x{shell.shape[0]})")


if __name__ == "__main__":
    main()
