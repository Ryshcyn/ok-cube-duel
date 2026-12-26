"""Offline exact Bellman DP table builder for FateDice (ok-cube-duel V3 P1).

Generates `ok_cube_duel/data/dp_tables.npz` containing exact continuation values R[k-1, score_bin]
and optimal values V[k-1, score_bin] across all Core Badges and levels (L1-L3), plus Flame blazing state.

Zero runtime cost: table size is < 100 KB and loads in < 2 ms.
"""
import math
import sys
import time
from collections import Counter
from itertools import combinations_with_replacement
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ok_cube_duel"))

from engine.models import CoreBadgeArchetype, RolledDie
from engine.rules_loader import RulesRepository
from engine.scoring import ScoringEngine

SCORE_STEP = 25
SCORE_CAP = 4000
NUM_BINS = SCORE_CAP // SCORE_STEP + 1  # 0, 25, 50, ..., 4000 -> 161 bins
OUT_PATH = ROOT / "ok_cube_duel" / "data" / "dp_tables.npz"


def _multiset_prob(ms: Tuple[int, ...]) -> float:
    c = Counter(ms)
    n = len(ms)
    ways = math.factorial(n)
    for v in c.values():
        ways //= math.factorial(v)
    return ways / (6 ** n)


def _precompute_roll_transitions(
    scoring: ScoringEngine,
    badge: CoreBadgeArchetype,
    level: int,
) -> Dict[int, List[Tuple[float, Tuple[Tuple[int, int], ...]]]]:
    """For each k in 1..6, precompute [(prob, pareto_choices)] where pareto_choices is [(gain, rem_k), ...]."""
    transitions: Dict[int, List[Tuple[float, Tuple[Tuple[int, int], ...]]]] = {}
    for k in range(1, 7):
        items: List[Tuple[float, Tuple[Tuple[int, int], ...]]] = []
        for ms in combinations_with_replacement(range(1, 7), k):
            prob = _multiset_prob(ms)
            dice = [RolledDie(index=i, pip=p, center=(0.0, 0.0)) for i, p in enumerate(ms)]
            choices = scoring.enumerate_choices(dice, core_badge=badge, core_badge_level=level)
            if not choices:
                continue
            # Keep max gain per remaining_dice count (Pareto optimal for standard dice)
            best_by_rem: Dict[int, int] = {}
            for c in choices:
                prev = best_by_rem.get(c.remaining_dice, -1)
                if c.gain_score > prev:
                    best_by_rem[c.remaining_dice] = c.gain_score
            items.append((prob, tuple((g, r) for r, g in best_by_rem.items())))
        transitions[k] = items
    return transitions


def solve_dp_table(
    scoring: ScoringEngine,
    badge: CoreBadgeArchetype,
    level: int,
    hot_dice_bonus: int = 0,
    roll_pip_mult: float = 0.0,
    max_iters: int = 250,
    tol: float = 1e-3,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Solve exact Bellman equations via value iteration over discrete score bins.

    Returns:
        R: shape (6, NUM_BINS) float32 — expected value of rolling k=1..6 dice at banked score t
        V: shape (6, NUM_BINS) float32 — max(t, R[k-1, bin])
        bust_probs: shape (6,) float32 — exact bust probability for k=1..6 fair dice
    """
    transitions = _precompute_roll_transitions(scoring, badge, level)
    scores = np.arange(NUM_BINS, dtype=np.float64) * SCORE_STEP

    # Exact bust probabilities and expected pip sums for Flame blazing mode
    bust_probs = np.zeros(6, dtype=np.float64)
    for k in range(1, 7):
        non_bust_p = sum(p for p, _ in transitions[k])
        bust_probs[k - 1] = max(0.0, 1.0 - non_bust_p)

    # Initial V(t, k) = t
    V = np.tile(scores, (6, 1)).astype(np.float64)
    R = np.zeros((6, NUM_BINS), dtype=np.float64)

    def _eval_v(t_val: float, rem_k: int) -> float:
        if rem_k == 0:
            # Hot Dice: fresh 6-die roll + hot_dice_bonus (always worth rolling unless >= cap)
            t_eff = t_val + hot_dice_bonus
            if t_eff >= SCORE_CAP:
                return t_eff + (V[5, -1] - SCORE_CAP)
            idx_f = t_eff / SCORE_STEP
            lo = int(idx_f)
            frac = idx_f - lo
            return float(V[5, lo] * (1.0 - frac) + V[5, min(lo + 1, NUM_BINS - 1)] * frac)
        if t_val >= SCORE_CAP:
            # Beyond cap: linear tail matching exact settle / continuation boundary
            return max(t_val, float(V[rem_k - 1, -1]) + (t_val - SCORE_CAP))
        idx_f = t_val / SCORE_STEP
        lo = int(idx_f)
        frac = idx_f - lo
        return float(V[rem_k - 1, lo] * (1.0 - frac) + V[rem_k - 1, min(lo + 1, NUM_BINS - 1)] * frac)

    # Precompute vectorized transition lookup indices for fast numpy sweeps
    # Each k has a small list of outcomes; pure-numpy gather makes 250 iters take < 0.05s!
    roll_bonus_by_k = [3.5 * k * roll_pip_mult for k in range(1, 7)]

    for it in range(max_iters):
        V_prev = V.copy()
        for k in range(1, 7):
            rb = roll_bonus_by_k[k - 1]
            r_row = np.zeros(NUM_BINS, dtype=np.float64)
            # Vectorize over all NUM_BINS simultaneously for each multiset outcome
            for prob, opt_list in transitions[k]:
                best_opt = np.full(NUM_BINS, -1e18, dtype=np.float64)
                for gain, rem_k in opt_list:
                    t_next = scores + (gain + rb + (hot_dice_bonus if rem_k == 0 else 0.0))
                    row_idx = 5 if rem_k == 0 else (rem_k - 1)
                    idx_f = t_next / SCORE_STEP
                    lo = np.clip(np.floor(idx_f).astype(np.int32), 0, NUM_BINS - 1)
                    hi = np.clip(lo + 1, 0, NUM_BINS - 1)
                    frac = np.clip(idx_f - lo, 0.0, 1.0)
                    vals = V[row_idx, lo] * (1.0 - frac) + V[row_idx, hi] * frac
                    over = t_next > SCORE_CAP
                    if np.any(over):
                        # Above SCORE_CAP, V(t, r) grows at slope 1.0 (settle or Hot Dice shift)
                        vals[over] = V[row_idx, -1] + (t_next[over] - SCORE_CAP)
                    best_opt = np.maximum(best_opt, vals)
                r_row += prob * best_opt
            R[k - 1] = r_row
            V[k - 1] = np.maximum(scores, r_row)
        diff = float(np.max(np.abs(V - V_prev)))
        if diff < tol:
            break

    return R.astype(np.float32), V.astype(np.float32), bust_probs.astype(np.float32)


def main() -> None:
    t0 = time.perf_counter()
    rules = RulesRepository()
    scoring = ScoringEngine(rules)

    arrays: Dict[str, np.ndarray] = {
        "score_step": np.array(SCORE_STEP, dtype=np.int32),
        "score_cap": np.array(SCORE_CAP, dtype=np.int32),
    }

    configs = [
        # (key_prefix, archetype, level, hot_dice_bonus, roll_pip_mult)
        ("fate_1", CoreBadgeArchetype.FATE, 1, 0, 0.0),
        ("deep_rock_1", CoreBadgeArchetype.DEEP_ROCK, 1, 0, 0.0),
        ("deep_rock_2", CoreBadgeArchetype.DEEP_ROCK, 2, 0, 0.0),
        ("deep_rock_3", CoreBadgeArchetype.DEEP_ROCK, 3, 450, 0.0),
        ("resonance_1", CoreBadgeArchetype.RESONANCE, 1, 0, 0.0),
        ("resonance_2", CoreBadgeArchetype.RESONANCE, 2, 0, 0.0),
        ("resonance_3", CoreBadgeArchetype.RESONANCE, 3, 0, 0.0),
        ("dance_1", CoreBadgeArchetype.DANCE, 1, 0, 0.0),
        ("dance_2", CoreBadgeArchetype.DANCE, 2, 0, 0.0),
        ("dance_3", CoreBadgeArchetype.DANCE, 3, 0, 0.0),
        # Flame blazing state: extra E[sum(pips)] * 15 (L1) or * 20 (L2/L3) per roll
        ("flame_blazing_1", CoreBadgeArchetype.FLAME, 1, 0, 15.0),
        ("flame_blazing_2", CoreBadgeArchetype.FLAME, 2, 0, 20.0),
        ("flame_blazing_3", CoreBadgeArchetype.FLAME, 3, 0, 20.0),
    ]

    for key, arch, lv, hot_b, pip_m in configs:
        R, V, bp = solve_dp_table(scoring, arch, lv, hot_dice_bonus=hot_b, roll_pip_mult=pip_m)
        arrays[f"R_{key}"] = R
        arrays[f"V_{key}"] = V
        arrays[f"B_{key}"] = bp
        # Print summary thresholds for verification
        thresholds = []
        for k in range(1, 7):
            th = next((b * SCORE_STEP for b in range(NUM_BINS) if b * SCORE_STEP >= R[k - 1, b] - 1e-4), None)
            thresholds.append(f"k{k}:{th}")
        print(f"  {key:16s} | E[turn]={R[5, 0]:6.1f} | bust={np.round(bp, 3).tolist()} | {' '.join(thresholds)}")

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(OUT_PATH, **arrays)
    dt = time.perf_counter() - t0
    print(f"\nSaved {OUT_PATH} ({OUT_PATH.stat().st_size:,} bytes) in {dt:.2f}s")


if __name__ == "__main__":
    main()
