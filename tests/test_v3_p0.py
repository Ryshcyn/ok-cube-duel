"""V3 P0 regression tests: B1-B8 bug fixes, R3/R4/R7/R8/R9-a/R10 guards, and remaining_dice_pool tracking."""
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ok_cube_duel"))
sys.path.insert(0, str(ROOT / "tests"))

import test_tasks_integration  # installs fake ok module

from CubeDuelBattleTask import CubeDuelBattleTask, is_3_5_digit_confusion
from engine.battle_solver import BattleSolver
from engine.models import (
    ActionType,
    BattlePhase,
    BattleState,
    CoreBadgeArchetype,
    RolledDie,
    TurnTrackers,
    WeatherModifiers,
)
from engine.rules_loader import RulesRepository
from engine.scoring import ScoringEngine
from engine.weather_parser import parse_weather
from vision.regions import BattleRegions


def _k(rect):
    return (round(rect[0], 2), round(rect[1], 2), round(rect[2], 2), round(rect[3], 2))


def _dice(pips, ids=None):
    ids = ids or [None] * len(pips)
    return [
        RolledDie(index=i, pip=p, center=(0.35 + i * 0.05, 0.45), dice_id=ids[i])
        for i, p in enumerate(pips)
    ]


class TestV3P0EngineFixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = RulesRepository()
        cls.scoring = ScoringEngine(cls.rules)
        cls.solver = BattleSolver(cls.scoring, risk_profile="balanced")

    def test_b1_b2_dance_six_straight_and_level_gating(self):
        # L1: 1500 (no +20%, no L3)
        self.assertEqual(
            self.scoring.score_exact_subset((1, 2, 3, 4, 5, 6), CoreBadgeArchetype.DANCE, core_badge_level=1)[0],
            1500,
        )
        # L2: 1500 * 1.2 = 1800
        self.assertEqual(
            self.scoring.score_exact_subset((1, 2, 3, 4, 5, 6), CoreBadgeArchetype.DANCE, core_badge_level=2)[0],
            1800,
        )
        # L3 (unused): 1800 * 1.2 = 2160
        self.assertEqual(
            self.scoring.score_exact_subset((1, 2, 3, 4, 5, 6), CoreBadgeArchetype.DANCE, core_badge_level=3)[0],
            2160,
        )
        # L3 (already used this turn): 1800
        tr = TurnTrackers(dance_l3_used=True)
        self.assertEqual(
            self.scoring.score_exact_subset(
                (1, 2, 3, 4, 5, 6), CoreBadgeArchetype.DANCE, core_badge_level=3, turn_trackers=tr
            )[0],
            1800,
        )

    def test_b2_resonance_and_deep_rock_level_gating(self):
        # 聚响 L1: (4,4) -> 200; L2: (2,2,4,4) -> (100+200)*1.1=330; L3: +50 -> 380
        self.assertEqual(
            self.scoring.score_exact_subset((4, 4), CoreBadgeArchetype.RESONANCE, core_badge_level=1)[0],
            200,
        )
        self.assertEqual(
            self.scoring.score_exact_subset((2, 2, 4, 4), CoreBadgeArchetype.RESONANCE, core_badge_level=1)[0],
            300,
        )
        self.assertEqual(
            self.scoring.score_exact_subset((2, 2, 4, 4), CoreBadgeArchetype.RESONANCE, core_badge_level=2)[0],
            330,
        )
        self.assertEqual(
            self.scoring.score_exact_subset((2, 2, 4, 4), CoreBadgeArchetype.RESONANCE, core_badge_level=3)[0],
            380,
        )
        # 深岩 L1 vs L2 on 4-of-a-kind (4,4,4,4): 800 vs 960
        self.assertEqual(
            self.scoring.score_exact_subset((4, 4, 4, 4), CoreBadgeArchetype.DEEP_ROCK, core_badge_level=1)[0],
            800,
        )
        self.assertEqual(
            self.scoring.score_exact_subset((4, 4, 4, 4), CoreBadgeArchetype.DEEP_ROCK, core_badge_level=2)[0],
            960,
        )

    def test_b3_portable_fuel_first_triple_only(self):
        # 便携燃料 (80895010): +120 once on first of-a-kind, NOT doubled on two triples (2,2,2,3,3,3)
        sc_first = self.scoring.score_exact_subset(
            (2, 2, 2, 3, 3, 3), CoreBadgeArchetype.FATE, equipped_badge_ids=(80895010,)
        )[0]
        self.assertEqual(sc_first, 200 + 300 + 120)
        # Already used this turn -> no +120
        tr = TurnTrackers(first_triple_used=True)
        sc_second = self.scoring.score_exact_subset(
            (4, 4, 4), CoreBadgeArchetype.FATE, equipped_badge_ids=(80895010,), turn_trackers=tr
        )[0]
        self.assertEqual(sc_second, 400)

    def test_b4_b5_lethal_with_eff_settle_and_dance_bust_prob(self):
        self.assertAlmostEqual(self.solver._bust_prob(2, CoreBadgeArchetype.DANCE), 0.4444, places=4)
        self.assertEqual(self.solver._bust_prob(5, CoreBadgeArchetype.RESONANCE), 0.0)
        # 自律机兵 (+150 when <900): projected 500 -> eff_settle 650 >= enemy_hp 620 -> lethal SETTLE even with Dark Gold left!
        dice = _dice([4, 4, 2, 6], [80893001, 80893001, 80893009, 80893001])
        st = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=2000,
            enemy_hp=620,
            turn_score=250,
            active_dice=dice,
            core_badge=CoreBadgeArchetype.RESONANCE,
            equipped_badge_ids=(80895025,),
        )
        dec = self.solver.decide(st)
        self.assertEqual(dec.action, ActionType.SETTLE)
        self.assertIn("斩杀", dec.reason)


class TestV3P0TaskGuards(unittest.TestCase):
    def test_r3_non_weather_popup_never_clears_existing_weather(self):
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)
        # 1. Start popup parses 律令·Ⅲ
        task._ocr_map = {
            _k(BattleRegions.POPUP_CONTINUE_HINT): "点击任意空白处继续",
            _k(BattleRegions.WEATHER_POPUP_NAME): "律令·Ⅲ",
            _k(BattleRegions.WEATHER_POPUP_DESC): "每次选取的方块数量不能多于4枚。",
        }
        self.assertTrue(task.run())
        self.assertEqual(task._weather.max_select_count, 4)

        # 2. Mid-battle generic popup (no weather text) -> must preserve 律令·Ⅲ!
        task._ocr_map = {
            _k(BattleRegions.POPUP_CONTINUE_HINT): "点击任意空白处继续",
            _k(BattleRegions.WEATHER_POPUP_NAME): "",
            _k(BattleRegions.WEATHER_POPUP_DESC): "",
        }
        self.assertTrue(task.run())
        self.assertEqual(task._weather.max_select_count, 4)
        self.assertEqual(task._weather.name, "律令·Ⅲ")

    def test_r4_hud_click_attempts_capped(self):
        import numpy as np
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)
        task.frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._in_battle = True
        task._weather_inspected = True
        task._ocr_map = {_k(BattleRegions.SETTLE_BTN): "投掷", _k(BattleRegions.SPEED_BTN): "2.0X"}
        calls = [0]

        def fake_inspect(t, act):
            calls[0] += 1
            return None, 1, ()

        task._recognizer.inspect_hud_by_clicking = fake_inspect
        for _ in range(5):
            task.run()
        self.assertEqual(calls[0], 2)

    def test_b6_b7_turn_increment_after_bust_and_no_blind_benefit_marks(self):
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)
        task._detected_core_badge = CoreBadgeArchetype.SLEEPLESS
        task._hud_inspected = True
        task._hud_core_badge_confirmed = True
        task._weather_inspected = True

        # Turn 1 ROLL
        task._ocr_map = {_k(BattleRegions.SETTLE_BTN): "投掷", _k(BattleRegions.SPEED_BTN): "2.0X"}
        task.run()
        self.assertEqual(task._turn_number, 1)

        # Enemy turn (after player busted without settling!)
        task._ocr_map = {_k(BattleRegions.ENEMY_TURN_SCORE_LABEL): "本回合得分"}
        task.run()

        # Turn 2 ROLL -> turn_number MUST become 2!
        task._ocr_map = {_k(BattleRegions.SETTLE_BTN): "投掷", _k(BattleRegions.SPEED_BTN): "2.0X"}
        task.run()
        self.assertEqual(task._turn_number, 2)
        self.assertEqual(task._benefit_marks, 0)

    def test_r10_remaining_dice_pool_subtraction_and_hot_dice_reset(self):
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)
        pool = (80893009, 80893010, 80893010, 80893038, 80893001, 80893001)
        task._session_dice_pool = pool
        task._remaining_dice_pool = list(pool)

        # Select index 0 (暗金 80893009) and index 4 (苍白 80893001) on a REROLL
        dice = _dice([1, 2, 3, 4, 5, 6], list(pool))
        state = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=2000,
            enemy_hp=3000,
            turn_score=0,
            active_dice=dice,
        )
        task._subtract_from_remaining_pool(state, {0, 4})
        self.assertEqual(task._remaining_dice_pool, [80893010, 80893010, 80893038, 80893001])
        self.assertNotIn(80893009, task._remaining_dice_pool)

    def test_r9a_3_5_confusion_guards(self):
        self.assertTrue(is_3_5_digit_confusion(350, 550))
        self.assertTrue(is_3_5_digit_confusion(1300, 1500))
        self.assertTrue(is_3_5_digit_confusion(33, 55))
        self.assertFalse(is_3_5_digit_confusion(350, 450))
        self.assertFalse(is_3_5_digit_confusion(350, 350))

        # Guard 1: enemy_hp sudden single-frame 550 -> 350 jump within same turn is rejected!
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)
        self.assertEqual(task._sanitize_enemy_hp(550, BattlePhase.PLAYER_ROLL), 550)
        self.assertEqual(task._sanitize_enemy_hp(350, BattlePhase.PLAYER_SELECT), 550)
        # Confirmed on 2nd consecutive frame -> accepted
        self.assertEqual(task._sanitize_enemy_hp(350, BattlePhase.PLAYER_SELECT), 350)

        # Guard 2: expected score 350, OCR misreads 550 vs enemy_hp 450 -> must NOT falsely lethal-settle!
        task2 = CubeDuelBattleTask()
        task2.config = dict(task2.default_config)
        task2._ocr_map = {_k(BattleRegions.TURN_SCORE_VALUE): "550"}
        dice = _dice([1, 2, 3, 4, 6])
        state = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=2000,
            enemy_hp=450,
            turn_score=250,
            active_dice=dice,
        )
        from engine.models import BattleDecision
        dec = BattleDecision(
            action=ActionType.REROLL,
            select_indices=(0,),
            expected_turn_score=350,
            reason="选[单1](+100) -> 继续重投",
        )
        task2._execute_select_and_act(state, dec)
        # Must click REROLL (0.705, 0.84), NOT SETTLE (0.82, 0.84)!
        self.assertEqual(task2.clicks[-1], (0.705, 0.84))

    def test_missed_click_on_planned_hot_dice_retries_and_aborts_reroll(self):
        """Reproduces 13:05:24 bug: planned 5-die Hot Dice [2,3,4,5,6], click #5 dropped -> MUST NOT click REROLL!"""
        import numpy as np
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)
        task.frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._ocr_map = {_k(BattleRegions.TURN_SCORE_VALUE): "1773"}
        dice = _dice([2, 3, 4, 5, 6])
        state = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=6005,
            enemy_hp=3382,
            turn_score=1315,
            active_dice=dice,
            core_badge=CoreBadgeArchetype.DANCE,
        )
        # Simulate die #4 (pip=6) failing to highlight even after clicks
        post_dice_4_only = [
            RolledDie(i, p, (0.35 + i * 0.05, 0.45), selected=(i < 4))
            for i, p in enumerate([2, 3, 4, 5, 6])
        ]
        task._recognizer.detect_pips_from_frame = lambda frame, **kw: post_dice_4_only
        from engine.models import BattleDecision
        dec = BattleDecision(
            action=ActionType.REROLL,
            select_indices=(0, 1, 2, 3, 4),
            expected_turn_score=1945,
            reason="选[顺子2-6](+630) -> DP全消连击重投",
        )
        ok = task._execute_select_and_act(state, dec)
        self.assertFalse(ok)
        # Must NEVER click REROLL (0.705, 0.84) when die #4 was not highlighted!
        self.assertNotIn((0.705, 0.84), task.clicks)


if __name__ == "__main__":
    unittest.main(verbosity=2)