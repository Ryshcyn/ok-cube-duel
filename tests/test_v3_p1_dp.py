"""V3 P1 tests: Exact Bellman DP value tables, thresholds, level scaling, and runtime latency."""
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ok_cube_duel"))

from engine.battle_solver import BattleSolver
from engine.dp_solver import DpTableBank
from engine.models import ActionType, BattlePhase, BattleState, CoreBadgeArchetype, RolledDie
from engine.rules_loader import RulesRepository
from engine.scoring import ScoringEngine


def _dice(pips):
    return [RolledDie(index=i, pip=p, center=(0.35 + i * 0.05, 0.45)) for i, p in enumerate(pips)]


class TestV3P1DpSolver(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = RulesRepository()
        cls.scoring = ScoringEngine(cls.rules)
        cls.dp = DpTableBank.get_default()
        cls.solver = BattleSolver(cls.scoring, risk_profile="balanced", use_dp=True)

    def test_dp_table_loaded_and_exact_bust_probs(self):
        self.assertTrue(self.dp.loaded)
        # Resonance k=5, k=6 have 0% bust
        self.assertEqual(self.dp.bust_prob(5, CoreBadgeArchetype.RESONANCE, 3), 0.0)
        self.assertEqual(self.dp.bust_prob(6, CoreBadgeArchetype.RESONANCE, 3), 0.0)
        self.assertAlmostEqual(self.dp.bust_prob(3, CoreBadgeArchetype.RESONANCE, 3), 1.0 / 9.0, places=2)
        # Dance k=2 is 16/36 = 0.4444
        self.assertAlmostEqual(self.dp.bust_prob(2, CoreBadgeArchetype.DANCE, 3), 16.0 / 36.0, places=2)

    def test_dp_optimal_thresholds_and_resonance_push(self):
        # Resonance L3 with 2 dice left and 600 banked should REROLL (optimal settle is >=750!)
        act, _, _ = self.solver.evaluate_reroll_vs_settle(
            projected_score=600,
            remaining_dice=2,
            core_badge=CoreBadgeArchetype.RESONANCE,
            core_badge_level=3,
        )
        self.assertEqual(act, ActionType.REROLL)
        # Resonance L3 with 2 dice left and 800 banked should SETTLE
        act2, _, _ = self.solver.evaluate_reroll_vs_settle(
            projected_score=800,
            remaining_dice=2,
            core_badge=CoreBadgeArchetype.RESONANCE,
            core_badge_level=3,
        )
        self.assertEqual(act2, ActionType.SETTLE)

    def test_deep_rock_l3_hot_dice_pushes_reroll_harder_than_l1(self):
        # At projected=450, 1 die left: Deep Rock L1 settles (>=375), Deep Rock L3 rerolls for +450 Hot Dice (<625)!
        act_l1, _, _ = self.solver.evaluate_reroll_vs_settle(
            projected_score=450,
            remaining_dice=1,
            core_badge=CoreBadgeArchetype.DEEP_ROCK,
            core_badge_level=1,
        )
        act_l3, _, _ = self.solver.evaluate_reroll_vs_settle(
            projected_score=450,
            remaining_dice=1,
            core_badge=CoreBadgeArchetype.DEEP_ROCK,
            core_badge_level=3,
        )
        self.assertEqual(act_l1, ActionType.SETTLE)
        self.assertEqual(act_l3, ActionType.REROLL)

    def test_flame_blazing_pushes_continuation_ev(self):
        ev_norm = self.dp.roll_ev(400, 3, CoreBadgeArchetype.FLAME, 3, blazing_state=False)
        ev_blaze = self.dp.roll_ev(400, 3, CoreBadgeArchetype.FLAME, 3, blazing_state=True)
        self.assertGreater(ev_blaze, ev_norm + 150.0)
        ev_norm6 = self.dp.roll_ev(0, 6, CoreBadgeArchetype.FLAME, 3, blazing_state=False)
        ev_blaze6 = self.dp.roll_ev(0, 6, CoreBadgeArchetype.FLAME, 3, blazing_state=True)
        self.assertGreater(ev_blaze6, ev_norm6 + 500.0)

    def test_decision_latency_under_5ms(self):
        st = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=3000,
            enemy_hp=3000,
            turn_score=200,
            active_dice=_dice([1, 2, 3, 4, 5, 6]),
            core_badge=CoreBadgeArchetype.RESONANCE,
            core_badge_level=3,
        )
        # Warmup + measure 20 calls
        self.solver.decide(st)
        t0 = time.perf_counter()
        for _ in range(20):
            self.solver.decide(st)
        avg_ms = (time.perf_counter() - t0) * 1000.0 / 20.0
        self.assertLess(avg_ms, 5.0, f"DP decide() too slow: {avg_ms:.2f}ms")


if __name__ == "__main__":
    unittest.main(verbosity=2)
