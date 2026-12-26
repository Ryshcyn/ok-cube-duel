"""3000-turn fixed-seed benchmark comparing legacy heuristic vs V3 exact DP solver."""
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ok_cube_duel"))

from engine.battle_solver import BattleSolver
from engine.dp_solver import DpTableBank
from engine.models import ActionType, BattlePhase, BattleState, CoreBadgeArchetype, RolledDie
from engine.rules_loader import RulesRepository
from engine.scoring import ScoringEngine


def sim_turns(solver: BattleSolver, badge: CoreBadgeArchetype, level: int, turns: int = 3000, seed: int = 1) -> float:
    rng = random.Random(seed)
    total = 0
    for _ in range(turns):
        t = 0
        n = 6
        hot = False
        while True:
            pips = [rng.randint(1, 6) for _ in range(n)]
            dice = [RolledDie(index=i, pip=p, center=(0.3 + i * 0.05, 0.45)) for i, p in enumerate(pips)]
            st = BattleState(
                phase=BattlePhase.PLAYER_SELECT,
                player_hp=3000,
                enemy_hp=99999,
                turn_score=t,
                active_dice=dice,
                core_badge=badge,
                core_badge_level=level,
                hot_dice_triggered=hot,
            )
            dec = solver.decide(st)
            if dec.action == ActionType.WAIT:
                t = 0
                break
            t = dec.expected_turn_score
            n -= len(dec.select_indices)
            if dec.action == ActionType.SETTLE:
                break
            if n == 0:
                if badge == CoreBadgeArchetype.DEEP_ROCK and level >= 3:
                    t += 450
                n = 6
                hot = True
        total += t
    return total / turns


def main() -> None:
    rules = RulesRepository()
    scoring = ScoringEngine(rules)
    dp = DpTableBank.get_default()

    print("Check Resonance L3 R(t, k) on [1, 2, 3, 4, 4, 6]:")
    for label, g, k in [("单1 (+100, k=5)", 100, 5), ("对子4 (+250, k=4)", 250, 4), ("单1+对子4 (+300, k=3)", 300, 3)]:
        print(f"  {label}: R={dp.roll_ev(g, k, CoreBadgeArchetype.RESONANCE, 3):.1f}")

    turns = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
    print(f"\n=== Benchmark ({turns} turns/badge, seed=1) ===")
    for badge, lv in [
        (CoreBadgeArchetype.FATE, 1),
        (CoreBadgeArchetype.RESONANCE, 3),
        (CoreBadgeArchetype.DANCE, 3),
        (CoreBadgeArchetype.DEEP_ROCK, 3),
    ]:
        t0 = time.perf_counter()
        old_bal = sim_turns(BattleSolver(scoring, "balanced", use_dp=False), badge, lv, turns)
        old_agg = sim_turns(BattleSolver(scoring, "aggressive", use_dp=False), badge, lv, turns)
        dp_bal = sim_turns(BattleSolver(scoring, "balanced", use_dp=True), badge, lv, turns)
        dp_agg = sim_turns(BattleSolver(scoring, "aggressive", use_dp=True), badge, lv, turns)
        dt = time.perf_counter() - t0
        gain = (dp_bal - old_agg) / old_agg * 100.0
        print(
            f"  {badge.value:10s} L{lv} | Legacy bal={old_bal:6.1f} agg={old_agg:6.1f} | "
            f"DP bal={dp_bal:6.1f} agg={dp_agg:6.1f} | vs legacy-agg: {gain:+5.1f}% ({dt:.1f}s)"
        )


if __name__ == "__main__":
    main()
