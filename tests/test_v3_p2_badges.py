"""V3 P2 tests: All 7 Core Badges level scaling, Elixir pip cap/templates, Flame energy, Sleepless first-roll 2."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ok_cube_duel"))
sys.path.insert(0, str(ROOT / "tests"))

import test_tasks_integration  # installs fake ok module

from engine.battle_solver import BattleSolver
from engine.models import (
    ActionType,
    BattlePhase,
    BattleState,
    CoreBadgeArchetype,
    RolledDie,
    TurnTrackers,
)
from engine.rules_loader import RulesRepository
from engine.scoring import ScoringEngine
from vision.battle_recognizer import BattleRecognizer


def _dice(pips):
    return [RolledDie(index=i, pip=p, center=(0.35 + i * 0.05, 0.45)) for i, p in enumerate(pips)]


class TestV3P2CoreBadges(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = RulesRepository()
        cls.scoring = ScoringEngine(cls.rules)
        cls.solver = BattleSolver(cls.scoring, risk_profile="balanced", use_dp=True)

    def test_elixir_templates_loaded_and_trigger_cap_by_level(self):
        rec = BattleRecognizer()
        for p in (2, 3, 4, 6):
            self.assertIn(p, rec._elixir_templates)

        # L1: max 3 triggers, 75 dmg; L3: max 4 triggers, 100 dmg
        tr3 = TurnTrackers(elixir_triggers_used=3)
        self.assertIsNone(
            self.scoring.score_exact_subset(
                (4,), CoreBadgeArchetype.ELIXIR, elixir_pip=4, core_badge_level=1, turn_trackers=tr3
            )
        )
        res_l3 = self.scoring.score_exact_subset(
            (4,), CoreBadgeArchetype.ELIXIR, elixir_pip=4, core_badge_level=3, turn_trackers=tr3
        )
        self.assertIsNotNone(res_l3)
        self.assertEqual(res_l3[0], 100)

        # Elixir pip inside a 3-of-a-kind also deals direct damage!
        res_combo = self.scoring.score_exact_subset(
            (4, 4, 4), CoreBadgeArchetype.ELIXIR, elixir_pip=4, core_badge_level=3
        )
        self.assertEqual(res_combo[0], 400 + 300)

        # Reproduces 13:44 bug: L3 has 4 triggers total; after using 3 triggers on Roll 1 ([6,6,6]),
        # on Roll 2 ([2,6,6]) ONLY 1 trigger remains -> picking ONE 6 is legal, picking TWO 6s is ILLEGAL!
        self.assertIsNotNone(
            self.scoring.score_exact_subset((6,), CoreBadgeArchetype.ELIXIR, elixir_pip=6, core_badge_level=3, turn_trackers=tr3)
        )
        self.assertIsNone(
            self.scoring.score_exact_subset((6, 6), CoreBadgeArchetype.ELIXIR, elixir_pip=6, core_badge_level=3, turn_trackers=tr3)
        )
        choices_266 = self.scoring.enumerate_choices(
            _dice([2, 6, 6]), core_badge=CoreBadgeArchetype.ELIXIR, elixir_pip=6, core_badge_level=3, turn_trackers=tr3
        )
        self.assertTrue(len(choices_266) >= 1)
        self.assertTrue(all(len(c.die_indices) == 1 for c in choices_266))

    def test_sleepless_first_roll_two_legality_and_l3_settle_damage(self):
        tr_first = TurnTrackers(is_first_roll_of_turn=True)
        tr_later = TurnTrackers(is_first_roll_of_turn=False)
        # With benefit_marks >= 3 and first roll of turn, single 2 scores 100!
        res = self.scoring.score_exact_subset(
            (2,), CoreBadgeArchetype.SLEEPLESS, benefit_marks=3, turn_trackers=tr_first
        )
        self.assertIsNotNone(res)
        self.assertEqual(res[0], 100)
        # On 2nd roll of turn, single 2 is no longer legal
        self.assertIsNone(
            self.scoring.score_exact_subset(
                (2,), CoreBadgeArchetype.SLEEPLESS, benefit_marks=3, turn_trackers=tr_later
            )
        )
        # Inside 3-of-a-kind (2,2,2) on first roll: 200 + 3*100 = 500
        res3 = self.scoring.score_exact_subset(
            (2, 2, 2), CoreBadgeArchetype.SLEEPLESS, benefit_marks=3, turn_trackers=tr_first
        )
        self.assertEqual(res3[0], 500)

        # L3 settle damage: +50 per benefit_mark -> projected 400 + 4*50 = 600 >= enemy_hp 580 -> lethal SETTLE!
        st = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=2000,
            enemy_hp=580,
            turn_score=300,
            active_dice=_dice([1, 3, 4]),
            core_badge=CoreBadgeArchetype.SLEEPLESS,
            core_badge_level=3,
            benefit_marks=4,
        )
        dec = self.solver.decide(st)
        self.assertEqual(dec.action, ActionType.SETTLE)
        self.assertIn("斩杀", dec.reason)

    def test_flame_blazing_rerolls_higher_than_normal(self):
        # At turn_score=400, 1 die left: normal FLAME settles, blazing FLAME L3 rerolls for blazing throw bonus!
        act_norm, _, _ = self.solver.evaluate_reroll_vs_settle(
            projected_score=450, remaining_dice=1, core_badge=CoreBadgeArchetype.FLAME, core_badge_level=3, blazing_state=False
        )
        act_blaze, _, _ = self.solver.evaluate_reroll_vs_settle(
            projected_score=450, remaining_dice=1, core_badge=CoreBadgeArchetype.FLAME, core_badge_level=3, blazing_state=True
        )
        self.assertEqual(act_norm, ActionType.SETTLE)
        self.assertEqual(act_blaze, ActionType.REROLL)


if __name__ == "__main__":
    unittest.main(verbosity=2)
