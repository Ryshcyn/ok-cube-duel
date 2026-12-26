"""V3 P3 tests: High-impact Collectibles (含虫琥珀, 愚人之船, 钥匙, 奇偶套, 激励之手) and Weather DP."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ok_cube_duel"))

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
from engine.weather_parser import parse_weather


def _dice(pips):
    return [RolledDie(index=i, pip=p, center=(0.35 + i * 0.05, 0.45)) for i, p in enumerate(pips)]


class TestV3P3CollectiblesAndWeather(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = RulesRepository()
        cls.scoring = ScoringEngine(cls.rules)
        cls.solver = BattleSolver(cls.scoring, risk_profile="balanced", use_dp=True)

    def test_insect_amber_boosts_settle_at_three_remaining_dice(self):
        # 含虫琥珀 (80895014): 结算时正好剩3骰 +150 -> projected 350 becomes eff_settle 500!
        eff, _, _ = self.solver._settle_effective_score(350, (80895014,), remaining_dice=3)
        self.assertEqual(eff, 500)
        eff_2, _, _ = self.solver._settle_effective_score(350, (80895014,), remaining_dice=2)
        self.assertEqual(eff_2, 350)
        # With 含虫琥珀, 3 dice left and 350 score settles immediately (500 > R(350, 3))!
        act_no, _, _ = self.solver.evaluate_reroll_vs_settle(350, 3, CoreBadgeArchetype.FATE)
        act_amber, _, _ = self.solver.evaluate_reroll_vs_settle(
            350, 3, CoreBadgeArchetype.FATE, equipped_badge_ids=(80895014,)
        )
        self.assertEqual(act_no, ActionType.REROLL)
        self.assertEqual(act_amber, ActionType.SETTLE)

    def test_ship_of_fools_flips_one_die_to_reroll(self):
        # 愚人之船 (80895020): 剩1骰投掷 +450 (once per battle) -> flips 400 score from SETTLE to REROLL!
        act_no, _, _ = self.solver.evaluate_reroll_vs_settle(400, 1, CoreBadgeArchetype.FATE)
        act_fool, _, _ = self.solver.evaluate_reroll_vs_settle(
            400, 1, CoreBadgeArchetype.FATE, equipped_badge_ids=(80895020,)
        )
        act_used, _, _ = self.solver.evaluate_reroll_vs_settle(
            400,
            1,
            CoreBadgeArchetype.FATE,
            equipped_badge_ids=(80895020,),
            turn_trackers=TurnTrackers(fool_ship_used_in_battle=True),
        )
        self.assertEqual(act_no, ActionType.SETTLE)
        self.assertEqual(act_fool, ActionType.REROLL)
        self.assertEqual(act_used, ActionType.SETTLE)

    def test_keys_crystal_hand_and_parity_collectibles(self):
        # 赤红钥匙 (80895006): <=2 dice +100 (1/turn)
        self.assertEqual(self.scoring.score_exact_subset((1,), equipped_badge_ids=(80895006,))[0], 200)
        self.assertEqual(
            self.scoring.score_exact_subset(
                (1,), equipped_badge_ids=(80895006,), turn_trackers=TurnTrackers(first_2minus_used=True)
            )[0],
            100,
        )
        # 澈电晶体 (80895013): exactly 3 dice +100
        self.assertEqual(self.scoring.score_exact_subset((2, 2, 2), equipped_badge_ids=(80895013,))[0], 300)
        # 激励之手 (80895012): exactly 2 single dice -> +30% -> (100+50)*1.3 = 195
        self.assertEqual(self.scoring.score_exact_subset((1, 5), equipped_badge_ids=(80895012,))[0], 195)
        # 奇偶结算三件套
        mask_odd = (1 << 1) | (1 << 5)
        mask_even = (1 << 4)
        mask_both = mask_odd | mask_even
        self.assertEqual(self.solver._settle_effective_score(300, (80895007,), picked_pips_mask=mask_both)[0], 400)
        self.assertEqual(self.solver._settle_effective_score(300, (80895008,), picked_pips_mask=mask_odd)[0], 420)
        self.assertEqual(self.solver._settle_effective_score(300, (80895009,), picked_pips_mask=mask_even)[0], 500)

    def test_weather_fenran3_and_lvling7_dp(self):
        # 焚燃·Ⅲ (30% score halved on reroll) lowers continuation EV significantly
        w3 = parse_weather("焚燃·Ⅲ")
        _, ev_clean, _ = self.solver.evaluate_reroll_vs_settle(600, 4, CoreBadgeArchetype.FATE)
        _, ev_halve, _ = self.solver.evaluate_reroll_vs_settle(600, 4, CoreBadgeArchetype.FATE, weather=w3)
        self.assertLess(ev_halve, ev_clean - 60.0)

        # 律令·Ⅶ (damage cap): high score settles instead of risking bust, and doesn't claim lethal above cap
        w7 = parse_weather("律令·Ⅶ")
        act, _, _ = self.solver.evaluate_reroll_vs_settle(
            1700, 3, CoreBadgeArchetype.RESONANCE, enemy_hp=2500, weather=w7
        )
        self.assertEqual(act, ActionType.SETTLE)


if __name__ == "__main__":
    unittest.main(verbosity=2)
