"""Compile real-game 0-9 digit crops into `ok_cube_duel/data/digit_bank.npz` (V3 P1.5).

Uses filled-stroke binary mask + Sobel edge magnitude at 16x24 so the same templates match
BOTH green-outlined Turn Score digits AND solid white HP digits, with dedicated upper-half
3-vs-5 separation.
"""
import sys
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES_DIR = ROOT / "ok_cube_duel" / "assets" / "templates" / "digits"
OUT_PATH = ROOT / "ok_cube_duel" / "data" / "digit_bank.npz"

TMPL_W = 16
TMPL_H = 24


def _largest_component_mask(binary: np.ndarray) -> np.ndarray:
    """Keep only the largest 4-connected foreground component (strips neighbor slivers & specks)."""
    h, w = binary.shape
    visited = np.zeros((h, w), dtype=bool)
    best_pixels = []
    for y in range(h):
        for x in range(w):
            if not binary[y, x] or visited[y, x]:
                continue
            q = deque([(y, x)])
            visited[y, x] = True
            pixels = []
            while q:
                cy, cx = q.popleft()
                pixels.append((cy, cx))
                for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                    if 0 <= ny < h and 0 <= nx < w and binary[ny, nx] and not visited[ny, nx]:
                        visited[ny, nx] = True
                        q.append((ny, nx))
            if len(pixels) > len(best_pixels):
                best_pixels = pixels
    out = np.zeros((h, w), dtype=np.uint8)
    for py, px in best_pixels:
        out[py, px] = 255
    return out


def _grad_mag(img: np.ndarray) -> np.ndarray:
    gx = np.abs(np.diff(img, axis=1, prepend=img[:, :1]))
    gy = np.abs(np.diff(img, axis=0, prepend=img[:1, :]))
    return np.hypot(gx, gy).astype(np.float32)


def extract_normalized_digit(rgb_or_bgr: np.ndarray) -> tuple:
    """Convert a single-digit crop into normalized (16x24 mask float32, 16x24 edge float32, aspect)."""
    max_ch = rgb_or_bgr.max(axis=2).astype(np.float32) if rgb_or_bgr.ndim == 3 else rgb_or_bgr.astype(np.float32)
    bg = float(np.percentile(max_ch, 20))
    fg_peak = float(np.percentile(max_ch, 98))
    thr = bg + max(22.0, (fg_peak - bg) * 0.24)
    binary = max_ch >= thr
    comp = _largest_component_mask(binary)
    ys, xs = np.where(comp > 0)
    if len(ys) == 0:
        return np.zeros((TMPL_H, TMPL_W), dtype=np.float32), np.zeros((TMPL_H, TMPL_W), dtype=np.float32), 0.5
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    tight = comp[y0:y1, x0:x1]
    aspect = float(x1 - x0) / float(max(1, y1 - y0))
    pil = Image.fromarray(tight).resize((TMPL_W, TMPL_H), Image.BILINEAR)
    mask_f = np.asarray(pil, dtype=np.float32) / 255.0
    edge_f = _grad_mag(mask_f)
    return mask_f, edge_f, aspect


def main() -> None:
    masks = np.zeros((10, TMPL_H, TMPL_W), dtype=np.float32)
    edges = np.zeros((10, TMPL_H, TMPL_W), dtype=np.float32)
    aspects = np.zeros(10, dtype=np.float32)

    for d in range(10):
        p = TEMPLATES_DIR / f"digit_{d}.png"
        if not p.exists():
            raise FileNotFoundError(f"Missing digit template: {p}")
        arr = np.asarray(Image.open(p).convert("RGB"))
        m, e, asp = extract_normalized_digit(arr)
        masks[d] = m
        edges[d] = e
        aspects[d] = asp
        print(f"  digit_{d}: aspect={asp:.3f}, fill={m.mean():.3f}")

    # Verify 3 vs 5 separation on upper half (rows 0..11)
    u3, u5 = masks[3, :11, :].ravel(), masks[5, :11, :].ravel()
    u3z, u5z = u3 - u3.mean(), u5 - u5.mean()
    corr_3_5_upper = float(np.dot(u3z, u5z) / (np.linalg.norm(u3z) * np.linalg.norm(u5z) + 1e-6))
    print(f"\nUpper-half (rows 0..10) 3-vs-5 correlation: {corr_3_5_upper:+.3f} (lower = stronger separation)")

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(OUT_PATH, masks=masks, edges=edges, aspects=aspects)
    print(f"Saved {OUT_PATH} ({OUT_PATH.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
