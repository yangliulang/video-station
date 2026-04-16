#!/usr/bin/env python3
"""Remove bottom-right light watermark: tall ROI, row-wise bg, texture fill from rows above text."""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("input", type=Path)
    ap.add_argument("-o", "--output", type=Path, default=None)
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()
    out = args.output or args.input

    im = Image.open(args.input).convert("RGBA")
    arr = np.array(im)
    h, w = arr.shape[:2]

    # Tall ROI so watermark + shadow is fully inside; wide enough for full string
    roi_h = min(max(200, int(h * 0.24)), h - 8)
    roi_w = min(max(540, int(w * 0.22)), w - 8)
    y0 = h - roi_h
    x0 = w - roi_w
    roi = arr[y0:, x0:, :3].astype(np.float32)
    rh, rw = roi.shape[:2]

    ref_w = max(55, rw // 3)

    # Row-wise background from left reference strip (handles vertical gradient)
    bg_rows = np.array(
        [np.median(roi[yy, :ref_w].reshape(-1, 3), axis=0) for yy in range(rh)],
        dtype=np.float32,
    )
    d = np.abs(roi - bg_rows[:, None, :]).max(axis=2)

    # 仅在 ROI **底部条带 + 最右侧** 检测（水印不会在画面上半；避免吃到耳机/标题边缘）
    x_text0 = int(rw * 0.56)
    y_band0 = int(rh * 0.58)
    mask = np.zeros((rh, rw), dtype=bool)
    mask[y_band0:, x_text0:] = d[y_band0:, x_text0:] > 8.0

    if mask.sum() < 80:
        mask = np.zeros((rh, rw), dtype=bool)
        mask[int(rh * 0.55) :, int(rw * 0.56) :] = True
    else:
        mask = ndimage.binary_dilation(mask, iterations=3)
        mask = ndimage.binary_closing(mask, iterations=2)
        ys, xs = np.where(mask)
        pad_x = 16
        pad_top = 58
        pad_bot = 18
        y1 = max(0, ys.min() - pad_top)
        y2 = min(rh - 1, ys.max() + pad_bot)
        x1 = max(0, xs.min() - pad_x)
        x2 = min(rw - 1, xs.max() + pad_x)
        mask.fill(False)
        mask[y1 : y2 + 1, x1 : x2 + 1] = True

    if args.dry:
        ys, xs = np.where(mask)
        print(
            f"ROI y0={y0} rh={rh} x0={x0} rw={rw} "
            f"box x={x0+xs.min()}..{x0+xs.max()} y={y0+ys.min()}..{y0+ys.max()} "
            f"pixels={mask.sum()}"
        )
        return

    fill = roi.copy()
    ys, _ = np.where(mask)
    y_top = int(ys.min())

    above = roi[:y_top, :] if y_top > 0 else None
    if above is not None and above.size >= 400:
        pool = above.reshape(-1, 3)
    else:
        pool = roi[:, :ref_w].reshape(-1, 3)
    rng = np.random.default_rng(42)
    npx = int(mask.sum())
    idx = rng.integers(0, len(pool), size=npx)
    flat_idx = np.flatnonzero(mask)
    fill.reshape(-1, 3)[flat_idx] = pool[idx]

    m3 = np.stack([mask, mask, mask], axis=-1).astype(np.float32)
    sm = ndimage.gaussian_filter(fill, sigma=(0.55, 0.55, 0))
    fill = np.where(m3 > 0.5, sm, roi)

    arr[y0:, x0:, :3] = np.clip(np.round(fill), 0, 255).astype(np.uint8)

    # 第二道：整块右下角保险区（「豆包AI生成」整体偏左，易落在主检测框外）
    _safety_corner_patch(arr)

    Image.fromarray(arr, "RGBA").save(out, optimize=True)
    print(f"written: {out}")


def _safety_corner_patch(arr: np.ndarray) -> None:
    """右下角：用**正左侧同高条带**水平克隆填充（亮度/颗粒与背景连续，避免灰块矩形）。

    左缘与未修图区域做短距离 alpha 融合，减轻竖向接缝。
    """
    h, w = arr.shape[:2]
    sw = min(580, int(w * 0.22))
    sh = min(125, int(h * 0.09))
    sx0 = max(0, w - sw)
    sy0 = max(0, h - sh)
    if sx0 < sw + 4:
        sw = max(120, min(sw, sx0 - 8))
        sx0 = max(0, w - sw)
    donor = arr[sy0:h, sx0 - sw : sx0, :3].astype(np.float32)
    patch = arr[sy0:h, sx0:w, :3].astype(np.float32)
    if donor.shape[1] != patch.shape[1] or donor.shape[0] != patch.shape[0]:
        return
    out = donor.copy()
    # 左缘若干列：与 sx0-1 列渐变融合，避免一条硬边
    edge = min(10, sw // 4)
    left_col = arr[sy0:h, sx0 - 1, :3].astype(np.float32)
    for i in range(edge):
        t = float(i + 1) / float(edge + 1)
        out[:, i, :] = (1.0 - t) * left_col + t * out[:, i, :]
    arr[sy0:h, sx0:w, :3] = np.clip(np.round(out), 0, 255).astype(np.uint8)


if __name__ == "__main__":
    main()
