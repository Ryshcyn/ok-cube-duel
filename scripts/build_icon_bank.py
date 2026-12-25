"""Build lightweight ok_cube_duel/data/icon_bank.npz from D:\\GitHub\\DiceGame_Dataset\\images."""
import argparse
import json
import struct
import zlib
from pathlib import Path

import numpy as np


def read_png_rgba(path: Path) -> np.ndarray:
    """Pure-stdlib 8-bit PNG decoder returning (H, W, 4) uint8 RGBA."""
    raw = path.read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"Not a PNG: {path}")
    pos = 8
    idat = bytearray()
    w = h = color_type = 0
    while pos < len(raw):
        length = struct.unpack(">I", raw[pos : pos + 4])[0]
        ctype = raw[pos + 4 : pos + 8]
        chunk = raw[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            w, h, _, color_type = struct.unpack(">IIBB", chunk[:10])
        elif ctype == b"IDAT":
            idat.extend(chunk)
        elif ctype == b"IEND":
            break
    if color_type == 6:
        bpp = 4
    elif color_type == 2:
        bpp = 3
    elif color_type == 4:
        bpp = 2
    else:
        bpp = 1
    data = zlib.decompress(bytes(idat))
    stride = w * bpp
    out = np.zeros((h, w, bpp), dtype=np.uint8)
    rows = np.frombuffer(data, dtype=np.uint8).reshape(h, stride + 1)
    for y in range(h):
        ftype = int(rows[y, 0])
        row = rows[y, 1:].copy()
        if ftype == 1:
            for i in range(bpp, stride):
                row[i] = (int(row[i]) + int(row[i - bpp])) & 0xFF
        elif ftype == 2 and y > 0:
            row = ((row.astype(np.uint16) + out[y - 1].reshape(-1)) & 0xFF).astype(np.uint8)
        elif ftype == 3:
            up = out[y - 1].reshape(-1) if y > 0 else np.zeros(stride, dtype=np.uint8)
            for i in range(stride):
                left = int(row[i - bpp]) if i >= bpp else 0
                row[i] = (int(row[i]) + ((left + int(up[i])) >> 1)) & 0xFF
        elif ftype == 4:
            up = out[y - 1].reshape(-1) if y > 0 else np.zeros(stride, dtype=np.uint8)
            for i in range(stride):
                a = int(row[i - bpp]) if i >= bpp else 0
                b = int(up[i])
                c = int(up[i - bpp]) if (y > 0 and i >= bpp) else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[i] = (int(row[i]) + pr) & 0xFF
        out[y] = row.reshape(w, bpp)

    if bpp == 4:
        return out
    rgba = np.full((h, w, 4), 255, dtype=np.uint8)
    if bpp == 3:
        rgba[:, :, :3] = out
    elif bpp == 2:
        rgba[:, :, 0] = rgba[:, :, 1] = rgba[:, :, 2] = out[:, :, 0]
        rgba[:, :, 3] = out[:, :, 1]
    else:
        rgba[:, :, 0] = rgba[:, :, 1] = rgba[:, :, 2] = out[:, :, 0]
    return rgba


def tight_crop_rgba(img: np.ndarray, alpha_thresh: int = 32) -> np.ndarray:
    """Crop RGBA image tightly to its non-transparent foreground bounding box."""
    ys, xs = np.where(img[:, :, 3] > alpha_thresh)
    if ys.size == 0 or xs.size == 0:
        return img
    return img[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]


def resize_rgba(img: np.ndarray, size: int) -> np.ndarray:
    """Fast bilinear resize of (H, W, 4) uint8 to (size, size, 4) uint8 using pure numpy."""
    h, w, c = img.shape
    ys = np.linspace(0, h - 1, size)
    xs = np.linspace(0, w - 1, size)
    y0 = np.floor(ys).astype(np.int32)
    x0 = np.floor(xs).astype(np.int32)
    y1 = np.minimum(y0 + 1, h - 1)
    x1 = np.minimum(x0 + 1, w - 1)
    wy = (ys - y0)[:, None, None]
    wx = (xs - x0)[None, :, None]
    top = img[y0][:, x0] * (1.0 - wx) + img[y0][:, x1] * wx
    bot = img[y1][:, x0] * (1.0 - wx) + img[y1][:, x1] * wx
    res = top * (1.0 - wy) + bot * wy
    return np.clip(res, 0, 255).astype(np.uint8)


def rgb_to_hsv_hist(rgba: np.ndarray) -> np.ndarray:
    """Compute a 24-bin material signature from foreground pixels (excluding white/black pip dots):
    [16 hue bins (weighted by saturation), 4 sat bins, 4 val bins]."""
    mask = rgba[:, :, 3] > 180
    rgb = rgba[:, :, :3].astype(np.float32) / 255.0
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    diff = mx - mn
    sat = np.where(mx > 1e-6, diff / (mx + 1e-6), 0.0)
    val = mx

    # Compute hue in [0, 1)
    hue = np.zeros_like(mx)
    nz = diff > 1e-5
    r_m = nz & (mx == r)
    g_m = nz & (mx == g) & (~r_m)
    b_m = nz & (~r_m) & (~g_m)
    hue[r_m] = ((g[r_m] - b[r_m]) / diff[r_m]) % 6.0
    hue[g_m] = ((b[g_m] - r[g_m]) / diff[g_m]) + 2.0
    hue[b_m] = ((r[b_m] - g[b_m]) / diff[b_m]) + 4.0
    hue = (hue / 6.0) % 1.0

    # Keep opaque interior pixels
    h_vals = hue[mask]
    s_vals = sat[mask]
    v_vals = val[mask]
    if h_vals.size == 0:
        return np.zeros(24, dtype=np.float32)

    h_hist, _ = np.histogram(h_vals, bins=16, range=(0.0, 1.0), weights=s_vals)
    s_hist, _ = np.histogram(s_vals, bins=4, range=(0.0, 1.0))
    v_hist, _ = np.histogram(v_vals, bins=4, range=(0.0, 1.0))
    vec = np.concatenate([
        h_hist / (h_hist.sum() + 1e-6),
        s_hist / (s_hist.sum() + 1e-6),
        v_hist / (v_hist.sum() + 1e-6),
    ]).astype(np.float32)
    return vec


def build_icon_bank(dataset_dir: Path, rules_path: Path, out_path: Path) -> None:
    rules = json.loads(rules_path.read_text(encoding="utf-8"))
    img_root = dataset_dir / "images"

    # 1. Core Badges (7 player badges, prefer sharp 256x256 IconBadge256, tight-cropped to 48x48)
    cb_ids, cb_grays, cb_masks = [], [], []
    for cb in rules["core_badges"]:
        if cb["archetype"] == "enemy_only" or not cb.get("icon_file"):
            continue
        # Prefer sharp 256x256 IconBadge256 (icon_file may already be T_IconDiceBadge256_N)
        icon_file = cb["icon_file"]
        png256 = img_root / "IconBadge256" / f"{icon_file}.png"
        if not png256.exists():
            idx_suffix = icon_file.replace("T_IconDiceBadgeBig", "")
            png256 = img_root / "IconBadge256" / f"T_IconDiceBadge256_{idx_suffix}.png"
        png = png256 if png256.exists() else (img_root / "IconBadge" / f"{icon_file}.png")
        if not png.exists():
            continue
        rgba = resize_rgba(tight_crop_rgba(read_png_rgba(png)), 48)
        gray = (0.299 * rgba[:, :, 0] + 0.587 * rgba[:, :, 1] + 0.114 * rgba[:, :, 2]).astype(np.uint8)
        mask = (rgba[:, :, 3] > 128).astype(np.uint8)
        cb_ids.append(cb["id"])
        cb_grays.append(gray)
        cb_masks.append(mask)

    # 2. Collectibles / Badges (47 badges, tight-cropped to 36x36 gray + RGB + mask)
    b_ids, b_grays, b_rgbs, b_masks = [], [], [], []
    for b in rules["badges"]:
        if not b.get("icon_file"):
            continue
        png = img_root / "IconBadge" / f"{b['icon_file']}.png"
        if not png.exists():
            continue
        rgba = resize_rgba(tight_crop_rgba(read_png_rgba(png)), 36)
        gray = (0.299 * rgba[:, :, 0] + 0.587 * rgba[:, :, 1] + 0.114 * rgba[:, :, 2]).astype(np.uint8)
        mask = (rgba[:, :, 3] > 128).astype(np.uint8)
        b_ids.append(b["id"])
        b_grays.append(gray)
        b_rgbs.append(rgba[:, :, :3])
        b_masks.append(mask)

    # 3. Dice (29 unique IconItem files -> tight-cropped 48x48 RGB + mask + 24-dim HSV material signature)
    seen_icons = {}
    d_icon_names, d_rgbs, d_masks, d_hists = [], [], [], []
    for d in rules["dice"]:
        icon = d.get("icon_file", "")
        if not icon or icon in seen_icons:
            continue
        png = img_root / "IconItem" / f"{icon}.png"
        if not png.exists():
            continue
        rgba = resize_rgba(tight_crop_rgba(read_png_rgba(png)), 48)
        mask = (rgba[:, :, 3] > 128).astype(np.uint8)
        hist = rgb_to_hsv_hist(rgba)
        seen_icons[icon] = len(d_icon_names)
        d_icon_names.append(icon)
        d_rgbs.append(rgba[:, :, :3])
        d_masks.append(mask)
        d_hists.append(hist)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        out_path,
        core_badge_ids=np.array(cb_ids, dtype=np.int32),
        core_badge_grays=np.stack(cb_grays, axis=0),
        core_badge_masks=np.stack(cb_masks, axis=0),
        badge_ids=np.array(b_ids, dtype=np.int32),
        badge_grays=np.stack(b_grays, axis=0),
        badge_rgbs=np.stack(b_rgbs, axis=0),
        badge_masks=np.stack(b_masks, axis=0),
        dice_icon_names=np.array(d_icon_names),
        dice_rgbs=np.stack(d_rgbs, axis=0),
        dice_masks=np.stack(d_masks, axis=0),
        dice_hists=np.stack(d_hists, axis=0),
    )
    print(
        f"Built {out_path} ({out_path.stat().st_size / 1024:.1f} KB): "
        f"{len(cb_ids)} core badges, {len(b_ids)} collectibles, {len(d_icon_names)} unique dice icons"
    )


def main():
    parser = argparse.ArgumentParser(description="Build compressed icon_bank.npz for ok_cube_duel")
    parser.add_argument("--dataset", type=Path, default=Path(r"D:\GitHub\DiceGame_Dataset"))
    parser.add_argument("--rules", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    build_icon_bank(args.dataset, args.rules, args.out)


if __name__ == "__main__":
    main()
