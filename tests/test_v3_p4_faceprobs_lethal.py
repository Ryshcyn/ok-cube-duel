"""V3 P4 tests: Exact per-die face_probs enumeration, special reroll mechanics, lethal objective & comparison log."""
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ok_cube_duel"))

from engine.battle_solver import BattleSolver
from engine.dp_solver import DpTableBank, die_face_distribution, evaluate_remaining_dice_exact
from engine.models import ActionType, BattlePhase, BattleState, CoreBadgeArchetype, RolledDie
from engine.rules_loader import RulesRepository
from engine.scoring import ScoringEngine


class TestV3P4FaceProbsAndLethal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = RulesRepository()
        cls.scoring = ScoringEngine(cls.rules)
        cls.dp = DpTableBank.get_default()
        cls.solver = BattleSolver(cls.scoring, risk_profile="balanced", use_dp=True)

    def test_dark_green_vs_plain_same_pip_keeps_dark_green_via_exact_face_probs(self):
        # Verify 暗绿方块 (80893038) truly has higher P(1)+P(5) than plain 苍白 (80893001)
        d_plain = RolledDie(0, 5, (0.40, 0.45), dice_id=80893001)
        d_green = RolledDie(1, 5, (0.50, 0.45), dice_id=80893038)
        p_plain = die_face_distribution(d_plain, self.rules)
        p_green = die_face_distribution(d_green, self.rules)
        self.assertGreater(p_green[0] + p_green[4], p_plain[0] + p_plain[4])

        # Exact 2-die reroll EV keeping [暗绿, 苍白] vs [苍白, 苍白]
        d_other = RolledDie(2, 2, (0.60, 0.45), dice_id=80893001)
        ev_keep_green, bp_green, _ = evaluate_remaining_dice_exact(
            self.dp, self.scoring, [d_green, d_other], 150.0, CoreBadgeArchetype.DEEP_ROCK, 3
        )
        ev_keep_plain, bp_plain, _ = evaluate_remaining_dice_exact(
            self.dp, self.scoring, [d_plain, d_other], 150.0, CoreBadgeArchetype.DEEP_ROCK, 3
        )
        self.assertLess(bp_green, bp_plain)
        self.assertGreater(ev_keep_green, ev_keep_plain)

        # Board: [苍白(5), 暗绿(5), 苍白(2), 苍白(3)] under DEEP_ROCK L1 -> picking 1 die (leaving 3 dice) beats
        # picking both 5s (leaving 2 dice), and MUST pick idx 0 (苍白) to keep idx 1 (暗绿) in the reroll pool!
        d_extra = RolledDie(3, 3, (0.70, 0.45), dice_id=80893001)
        st = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=3000,
            enemy_hp=3000,
            turn_score=0,
            active_dice=[d_plain, d_green, d_other, d_extra],
            core_badge=CoreBadgeArchetype.DEEP_ROCK,
            core_badge_level=1,
        )
        dec = self.solver.decide(st)
        self.assertEqual(dec.select_indices, (0,))
        self.assertEqual(dec.action, ActionType.REROLL)
        self.assertIn("Top1", dec.alternatives_summary)
        self.assertIn("Top2", dec.alternatives_summary)

    def test_deep_yellow_locked_one_zero_bust_keeps_deep_yellow(self):
        # Board: [苍白(1), 深黄(1)] -> picking 苍白(1) leaves 深黄(1) with 0% bust!
        d_plain = RolledDie(0, 1, (0.40, 0.45), dice_id=80893001)
        d_yellow = RolledDie(1, 1, (0.50, 0.45), dice_id=80893035)
        ev_y, bp_y, _ = evaluate_remaining_dice_exact(
            self.dp, self.scoring, [d_yellow], 400.0, CoreBadgeArchetype.FATE, 1
        )
        self.assertEqual(bp_y, 0.0)
        self.assertGreater(ev_y, 900.0)

    def test_dark_gold_and_twin_obsidian_exact_bust_rates(self):
        # Resonance + Dark Gold + 1 plain die -> 0% bust!
        d_dg = RolledDie(0, 4, (0.40, 0.45), dice_id=80893009)
        d_p = RolledDie(1, 2, (0.50, 0.45), dice_id=80893001)
        ev_dg, bp_dg, _ = evaluate_remaining_dice_exact(
            self.dp, self.scoring, [d_dg, d_p], 300.0, CoreBadgeArchetype.RESONANCE, 3
        )
        self.assertAlmostEqual(bp_dg, 0.0, places=6)
        self.assertGreater(ev_dg, 1200.0)

        # Resonance + Twin Obsidian (2 dice) -> much lower bust than 0.3333!
        d_o1 = RolledDie(0, 3, (0.40, 0.45), dice_id=80893010)
        d_o2 = RolledDie(1, 6, (0.50, 0.45), dice_id=80893010)
        _, bp_obs, _ = evaluate_remaining_dice_exact(
            self.dp, self.scoring, [d_o1, d_o2], 300.0, CoreBadgeArchetype.RESONANCE, 3
        )
        self.assertLess(bp_obs, 0.22)

    def test_reachable_lethal_probability_and_latency(self):
        # Reachable lethal: enemy_hp=550, turn_score=350, board=[苍白(1), 苍白(2), 苍白(3)]
        # Picking (1,) -> projected=450, remaining=2 dice -> lethal on next roll if >=100 (any 1 or two 5s)
        dice = [
            RolledDie(0, 1, (0.40, 0.45), dice_id=80893001),
            RolledDie(1, 2, (0.50, 0.45), dice_id=80893001),
            RolledDie(2, 3, (0.60, 0.45), dice_id=80893001),
        ]
        st = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=500,
            enemy_hp=550,
            turn_score=350,
            active_dice=dice,
            core_badge=CoreBadgeArchetype.FATE,
            core_badge_level=1,
        )
        t0 = time.perf_counter()
        dec = self.solver.decide(st)
        ms = (time.perf_counter() - t0) * 1000.0
        self.assertEqual(dec.action, ActionType.REROLL)
        self.assertIn("斩杀率", dec.reason)
        self.assertLess(ms, 25.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
