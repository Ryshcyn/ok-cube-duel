"""Train a lightweight 29-class 3D Dice Neural Network (pure numpy MLP) exported to ok_cube_duel/data/dice_net.npz.

Architecture: 96-dim material/spatial/HSV/crack feature vector -> Linear(128) -> ReLU -> Linear(64) -> ReLU -> Linear(29) -> Softmax.
Zero runtime dependencies beyond numpy (<0.3ms/die inference inside OK-WW).
"""
import json
import struct
import sys
from pathlib import Path
from typing import List, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ok_cube_duel"))
sys.path.insert(0, str(ROOT / "scripts"))

from build_icon_bank import read_png_rgba, resize_rgba, tight_crop_rgba


def extract_dice_features(patch_bgr: np.ndarray) -> np.ndarray:
    """Extract a 96-dim lighting- & pip-robust material/color/spatial descriptor from a BGR die crop."""
    if patch_bgr.size == 0 or patch_bgr.ndim != 3:
        return np.zeros(96, dtype=np.float32)

    # Resize to 24x24 RGB in [0, 1]
    h, w = patch_bgr.shape[:2]
    ys = np.linspace(0, h - 1, 24).astype(np.int32)
    xs = np.linspace(0, w - 1, 24).astype(np.int32)
    rgb = patch_bgr[np.ix_(ys, xs)][:, :, ::-1].astype(np.float32) / 255.0

    # Focus on inner 20x20 to avoid outer background/aura border contamination
    inner = rgb[2:22, 2:22, :]
    r, g, b = inner[:, :, 0], inner[:, :, 1], inner[:, :, 2]

    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    diff = mx - mn
    sat = np.where(mx > 1e-6, diff / (mx + 1e-6), 0.0)
    val = mx

    hue = np.zeros_like(mx)
    nz = diff > 1e-5
    rm = nz & (mx == r)
    gm = nz & (mx == g) & (~rm)
    bm = nz & (~rm) & (~gm)
    hue[rm] = ((g[rm] - b[rm]) / diff[rm]) % 6.0
    hue[gm] = ((b[gm] - r[gm]) / diff[gm]) + 2.0
    hue[bm] = ((r[bm] - g[bm]) / diff[bm]) + 4.0
    hue = (hue / 6.0) % 1.0

    # 1. Global RGB percentiles (25%, 50%, 75%) -> 9 dims (median is immune to pip dots!)
    flat_rgb = inner.reshape(-1, 3)
    p25 = np.percentile(flat_rgb, 25, axis=0)
    p50 = np.percentile(flat_rgb, 50, axis=0)
    p75 = np.percentile(flat_rgb, 75, axis=0)

    # 2. Chromaticity & contrast stats -> 9 dims
    mean_rgb = flat_rgb.mean(axis=0)
    std_rgb = flat_rgb.std(axis=0)
    chroma = mean_rgb / (mean_rgb.sum() + 1e-5)

    # 3. 3x3 spatial RGB grid (mean of each block on inner 18x18) -> 27 dims
    g18 = inner[1:19, 1:19, :].reshape(3, 6, 3, 6, 3).mean(axis=(1, 3)).reshape(-1)

    # 4. HSV histograms (16 hue weighted by sat + 6 sat + 6 val) -> 28 dims
    valid = val > 0.06
    if not np.any(valid):
        valid = np.ones_like(val, dtype=bool)
    h_hist, _ = np.histogram(hue[valid], bins=16, range=(0.0, 1.0), weights=sat[valid])
    s_hist, _ = np.histogram(sat[valid], bins=6, range=(0.0, 1.0))
    v_hist, _ = np.histogram(val[valid], bins=6, range=(0.0, 1.0))
    h_hist = h_hist / (h_hist.sum() + 1e-6)
    s_hist = s_hist / (s_hist.sum() + 1e-6)
    v_hist = v_hist / (v_hist.sum() + 1e-6)

    # 5. Hue-unweighted + bright/dark/gold/purple/blue material ratios -> 23 dims
    h_unw, _ = np.histogram(hue[valid], bins=12, range=(0.0, 1.0))
    h_unw = h_unw / (h_unw.sum() + 1e-6)
    dark_ratio = float(np.mean(val < 0.28))
    bright_ratio = float(np.mean(val > 0.72))
    low_sat_ratio = float(np.mean(sat < 0.18))
    high_sat_ratio = float(np.mean(sat > 0.45))
    gold_ratio = float(np.mean((r > 0.52) & (g > 0.36) & ((r - b) > 0.18)))
    yellow_ratio = float(np.mean((r > 0.55) & (g > 0.48) & ((r - b) > 0.20)))
    blue_ratio = float(np.mean((b > 0.35) & ((b - r) > 0.08)))
    green_ratio = float(np.mean((g > 0.35) & ((g - r) > 0.05) & ((g - b) > 0.02)))
    red_ratio = float(np.mean((r > 0.48) & ((r - g) > 0.12) & ((r - b) > 0.12)))
    purple_ratio = float(np.mean((b > 0.42) & (r > 0.35) & ((b - g) > 0.08)))
    edge_strength = float(np.mean(np.abs(np.diff(val, axis=1))) + np.mean(np.abs(np.diff(val, axis=0))))

    special = np.array([
        dark_ratio, bright_ratio, low_sat_ratio, high_sat_ratio,
        gold_ratio, yellow_ratio, blue_ratio, green_ratio,
        red_ratio, purple_ratio, edge_strength,
    ], dtype=np.float32)

    feat = np.concatenate([p25, p50, p75, mean_rgb, std_rgb, chroma, g18, h_hist, s_hist, v_hist, h_unw, special])
    return feat.astype(np.float32)


def _augment_icon_to_3d_bgr(rgba: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Simulate a 3D battle-board die crop from an unpacked 2D IconItem RGBA texture."""
    # Take the top/front face region of the 3D icon (avoid transparent corners)
    h, w = rgba.shape[:2]
    # Random crop window inside foreground
    x0 = int(rng.uniform(0.08, 0.24) * w)
    y0 = int(rng.uniform(0.08, 0.24) * h)
    x1 = int(rng.uniform(0.76, 0.92) * w)
    y1 = int(rng.uniform(0.76, 0.92) * h)
    sub = rgba[y0:y1, x0:x1]
    sub = resize_rgba(sub, 24)
    rgb = sub[:, :, :3].astype(np.float32)
    alpha = (sub[:, :, 3:4].astype(np.float32) / 255.0)

    # Composite over warm wooden board background (typical board RGB ~(95, 72, 52))
    bg = np.array([
        rng.uniform(60, 125),
        rng.uniform(45, 95),
        rng.uniform(35, 75),
    ], dtype=np.float32)
    img = rgb * alpha + bg * (1.0 - alpha)

    # 3D lighting: brightness, contrast, warm/cool tint, slight gamma
    gain = rng.uniform(0.78, 1.18)
    bias = rng.uniform(-16.0, 16.0)
    tint = np.array([rng.uniform(0.92, 1.08), rng.uniform(0.94, 1.05), rng.uniform(0.90, 1.08)], dtype=np.float32)
    img = img * gain * tint + bias

    # Simulate 1..6 pip dot occlusions (random small dark or bright spots)
    if rng.random() < 0.70:
        n_dots = int(rng.integers(1, 7))
        dot_bright = rng.random() < 0.5
        dot_col = rng.uniform(195, 245) if dot_bright else rng.uniform(15, 55)
        for _ in range(n_dots):
            dy = int(rng.integers(4, 20))
            dx = int(rng.integers(4, 20))
            img[dy - 1 : dy + 2, dx - 1 : dx + 2] = dot_col

    # Simulate purple enemy debuff aura on border (20% of samples)
    if rng.random() < 0.20:
        aura = np.array([175.0, 75.0, 210.0], dtype=np.float32)
        strength = rng.uniform(0.15, 0.40)
        img[:3, :] = img[:3, :] * (1 - strength) + aura * strength
        img[-3:, :] = img[-3:, :] * (1 - strength) + aura * strength
        img[:, :3] = img[:, :3] * (1 - strength) + aura * strength
        img[:, -3:] = img[:, -3:] * (1 - strength) + aura * strength

    # Gaussian sensor/compression noise
    img += rng.normal(0.0, rng.uniform(1.0, 6.0), size=img.shape).astype(np.float32)
    img = np.clip(img, 0, 255).astype(np.uint8)
    return img[:, :, ::-1]  # RGB -> BGR


def _read_bmp(path: Path) -> np.ndarray:
    data = path.read_bytes()
    off = struct.unpack_from("<I", data, 10)[0]
    w, h = struct.unpack_from("<ii", data, 18)
    bpp = struct.unpack_from("<H", data, 28)[0]
    s = ((w * (bpp // 8) + 3) // 4) * 4
    arr = np.frombuffer(data, dtype=np.uint8, offset=off)[: abs(h) * s].reshape(abs(h), s)[:, : w * (bpp // 8)].reshape(abs(h), w, bpp // 8)
    return arr[::-1, :, :3].copy() if h > 0 else arr[:, :, :3].copy()


def _collect_real_board_samples(icon_names: List[str], rules: dict) -> Tuple[List[np.ndarray], List[int]]:
    """Harvest labeled real 3D die crops from verified gameplay frames (with small jitter augmentation)."""
    name_to_idx = {nm: i for i, nm in enumerate(icon_names)}
    id_to_idx = {}
    for d in rules["dice"]:
        if d.get("icon_file") in name_to_idx:
            id_to_idx[d["id"]] = name_to_idx[d["icon_file"]]

    real_sources = [
        # 实机3 f_0087: 暗绿(38), 翠蓝(33), 靛青(07), 深黄(35), 暗绿(38), 暗金(09)
        (
            Path(r"C:\Users\sme-g\.gemini\antigravity\brain\f0086e9b-b5e9-4b73-8ac1-ab077c01bed4\scratch\eval_shiji3\raw\f_0087.bmp"),
            [(0.368, 0.45, 80893038), (0.421, 0.45, 80893033), (0.474, 0.45, 80893007),
             (0.527, 0.45, 80893035), (0.580, 0.45, 80893038), (0.632, 0.45, 80893009)],
        ),
        # 烂局 lj_030: 乌木(12), 黑曜(10), 暗金(09), 黑曜(10), 铸铁(11), 铅灰(39)
        (
            Path(r"C:\Users\sme-g\.gemini\antigravity\brain\f0086e9b-b5e9-4b73-8ac1-ab077c01bed4\scratch\frames_lanju\lj_030.bmp"),
            [(0.368, 0.45, 80893012), (0.421, 0.45, 80893010), (0.474, 0.45, 80893009),
             (0.527, 0.45, 80893010), (0.580, 0.45, 80893011), (0.632, 0.45, 80893039)],
        ),
        # 挑战详情 2D hexagons: 暗金(09), 黑曜(10), 黑曜(10), 铸铁(11), 乌木(12), 铅灰(39)
        (
            Path(r"d:\ok-ww\github\ok-cube-duel\dist\eval_shiji3\challenge_6dice.bmp"),
            [(0.172, 0.610, 80893009), (0.207, 0.610, 80893010), (0.243, 0.610, 80893010),
             (0.279, 0.610, 80893011), (0.315, 0.610, 80893012), (0.351, 0.610, 80893039)],
        ),
    ]

    feats, labels = [], []
    for path, items in real_sources:
        if not path.exists():
            continue
        fr = _read_bmp(path)
        h, w = fr.shape[:2]
        is_2d = "challenge" in path.name
        rx, ry = (0.014, 0.025) if is_2d else (0.020, 0.032)
        for cx, cy, did in items:
            if did not in id_to_idx:
                continue
            cls = id_to_idx[did]
            for dx in (-0.002, 0.0, 0.002):
                for dy in (-0.003, 0.0, 0.003):
                    x1, y1 = max(0, int((cx + dx - rx) * w)), max(0, int((cy + dy - ry) * h))
                    x2, y2 = min(w, int((cx + dx + rx) * w)), min(h, int((cy + dy + ry) * h))
                    feats.append(extract_dice_features(fr[y1:y2, x1:x2]))
                    labels.append(cls)
    return feats, labels


def train():
    dataset_dir = Path(r"D:\GitHub\DiceGame_Dataset")
    rules = json.loads((ROOT / "ok_cube_duel" / "data" / "fatedice_rules.json").read_text(encoding="utf-8"))
    bank = np.load(ROOT / "ok_cube_duel" / "data" / "icon_bank.npz", allow_pickle=False)
    icon_names = [str(x) for x in bank["dice_icon_names"]]
    n_classes = len(icon_names)

    rng = np.random.default_rng(42)
    X_list, y_list = [], []

    print(f"Generating 3D-augmented dataset for {n_classes} dice classes...")
    samples_per_class = 260
    for cls_idx, icon_name in enumerate(icon_names):
        png = dataset_dir / "images" / "IconItem" / f"{icon_name}.png"
        rgba = tight_crop_rgba(read_png_rgba(png))
        # Clean icon sample
        clean_bgr = resize_rgba(rgba, 24)[:, :, :3][:, :, ::-1]
        X_list.append(extract_dice_features(clean_bgr))
        y_list.append(cls_idx)
        for _ in range(samples_per_class):
            aug_bgr = _augment_icon_to_3d_bgr(rgba, rng)
            X_list.append(extract_dice_features(aug_bgr))
            y_list.append(cls_idx)

    # Mix in real board crops (weighted 4x so the network adapts to real 3D lighting)
    real_X, real_y = _collect_real_board_samples(icon_names, rules)
    print(f"Added {len(real_X)} real gameplay crops (x4 weight).")
    for _ in range(4):
        X_list.extend(real_X)
        y_list.extend(real_y)

    X = np.stack(X_list, axis=0).astype(np.float32)
    y = np.array(y_list, dtype=np.int32)

    # Standardize features
    feat_mean = X.mean(axis=0)
    feat_std = X.std(axis=0) + 1e-5
    Xn = (X - feat_mean) / feat_std

    # Shuffle & 90/10 split
    perm = rng.permutation(len(Xn))
    Xn, y = Xn[perm], y[perm]
    split = int(0.90 * len(Xn))
    X_tr, y_tr = Xn[:split], y[:split]
    X_va, y_va = Xn[split:], y[split:]

    # 3-layer MLP: 96 -> 128 -> 64 -> 29 (He init)
    D, H1, H2, C = Xn.shape[1], 128, 64, n_classes
    W1 = (rng.standard_normal((D, H1)) * np.sqrt(2.0 / D)).astype(np.float32)
    b1 = np.zeros(H1, dtype=np.float32)
    W2 = (rng.standard_normal((H1, H2)) * np.sqrt(2.0 / H1)).astype(np.float32)
    b2 = np.zeros(H2, dtype=np.float32)
    W3 = (rng.standard_normal((H2, C)) * np.sqrt(2.0 / H2)).astype(np.float32)
    b3 = np.zeros(C, dtype=np.float32)

    params = [W1, b1, W2, b2, W3, b3]
    m_adam = [np.zeros_like(p) for p in params]
    v_adam = [np.zeros_like(p) for p in params]

    lr = 0.003
    wd = 1e-4
    batch_size = 128
    epochs = 45
    t_step = 0

    for ep in range(1, epochs + 1):
        idx = rng.permutation(len(X_tr))
        for start in range(0, len(X_tr), batch_size):
            b_idx = idx[start : start + batch_size]
            xb, yb = X_tr[b_idx], y_tr[b_idx]
            B = len(xb)

            # Forward
            z1 = xb @ W1 + b1
            a1 = np.maximum(0.0, z1)
            z2 = a1 @ W2 + b2
            a2 = np.maximum(0.0, z2)
            logits = a2 @ W3 + b3
            logits -= logits.max(axis=1, keepdims=True)
            exp_l = np.exp(logits)
            probs = exp_l / exp_l.sum(axis=1, keepdims=True)

            # Backward
            dlogits = probs
            dlogits[np.arange(B), yb] -= 1.0
            dlogits /= B

            dW3 = a2.T @ dlogits + wd * W3
            db3 = dlogits.sum(axis=0)
            da2 = dlogits @ W3.T
            dz2 = da2 * (z2 > 0)

            dW2 = a1.T @ dz2 + wd * W2
            db2 = dz2.sum(axis=0)
            da1 = dz2 @ W2.T
            dz1 = da1 * (z1 > 0)

            dW1 = xb.T @ dz1 + wd * W1
            db1 = dz1.sum(axis=0)

            t_step += 1
            cur_lr = lr * (0.5 * (1.0 + np.cos(np.pi * ep / epochs)))
            for p, g, m, v in zip(params, [dW1, db1, dW2, db2, dW3, db3], m_adam, v_adam):
                m[:] = 0.9 * m + 0.1 * g
                v[:] = 0.999 * v + 0.001 * (g * g)
                m_hat = m / (1.0 - 0.9 ** t_step)
                v_hat = v / (1.0 - 0.999 ** t_step)
                p -= cur_lr * m_hat / (np.sqrt(v_hat) + 1e-8)

        if ep in (1, 15, 30, epochs):
            va_logits = np.maximum(0.0, np.maximum(0.0, X_va @ W1 + b1) @ W2 + b2) @ W3 + b3
            va_acc = float(np.mean(va_logits.argmax(axis=1) == y_va))
            print(f"Epoch {ep:2d}/{epochs}: val_acc={va_acc * 100:.2f}%")

    out_path = ROOT / "ok_cube_duel" / "data" / "dice_net.npz"
    np.savez_compressed(
        out_path,
        icon_names=np.array(icon_names),
        feat_mean=feat_mean.astype(np.float32),
        feat_std=feat_std.astype(np.float32),
        W1=W1.astype(np.float16),
        b1=b1.astype(np.float32),
        W2=W2.astype(np.float16),
        b2=b2.astype(np.float32),
        W3=W3.astype(np.float16),
        b3=b3.astype(np.float32),
    )
    print(f"Saved trained DiceNet to {out_path} ({out_path.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    train()
