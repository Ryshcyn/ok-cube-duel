"""Unit & integration tests for special effect (特殊效果) parsing, rules, and mid-battle inspection."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ok_cube_duel"))
sys.path.insert(0, str(ROOT / "tests"))

import test_tasks_integration  # installs fake ok module

from CubeDuelBattleTask import CubeDuelBattleTask
from engine.battle_solver import BattleSolver
from engine.models import ActionType, BattlePhase, BattleState, RolledDie
from engine.scoring import ScoringEngine
from engine.weather_parser import parse_weather
from vision.regions import BattleRegions


def _dice(pips):
    return [RolledDie(index=i, pip=p, center=(0.3 + i * 0.08, 0.45)) for i, p in enumerate(pips)]


def _k(rect):
    return (round(rect[0], 2), round(rect[1], 2), round(rect[2], 2), round(rect[3], 2))


class TestWeatherRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scoring = ScoringEngine()
        cls.solver = BattleSolver(cls.scoring, risk_profile="balanced")

    def test_qinfu_1_min_select_two(self):
        w = parse_weather("倾覆·Ⅰ", "每次选取方块的数量必须大于1，若投掷后仅1枚可以选取，则空掷。")
        self.assertEqual(w.min_select_count, 2)
        # Only a single 1 available -> must return empty (bust), NOT single die
        choices = self.scoring.enumerate_choices(_dice([1, 2, 3, 4, 6]), weather=w)
        self.assertEqual(choices, [])
        # Two scoring dice (1 and 5) -> must select both (>=2)
        choices2 = self.scoring.enumerate_choices(_dice([1, 5, 2, 3, 4, 6]), weather=w)
        self.assertTrue(all(len(c.die_indices) >= 2 for c in choices2))

    def test_lvling_3_max_select_four(self):
        w = parse_weather("律令·Ⅲ", "每次选取的方块数量不能多于4枚。")
        self.assertEqual(w.max_select_count, 4)
        # 1-6 straight cannot be selected as 6 dice; must pick <= 4 dice (e.g. 1 and 5)
        choices = self.scoring.enumerate_choices(_dice([1, 2, 3, 4, 5, 6]), weather=w)
        self.assertTrue(len(choices) > 0)
        self.assertTrue(all(len(c.die_indices) <= 4 for c in choices))

    def test_fenran_5_min_settle_500(self):
        w = parse_weather("焚燃·Ⅴ", "若我方单回合内获得的分数小于500，则结算时，清空获得的所有分数。")
        self.assertEqual(w.min_settle_score, 500)
        # Even with 1 die left and 400 score, settling gives 0 -> must REROLL!
        state = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=1800,
            enemy_hp=1600,
            turn_score=350,
            active_dice=_dice([5, 2]),
            weather=w,
        )
        dec = self.solver.decide(state)
        self.assertEqual(dec.action, ActionType.REROLL)

    def test_fengrao_4_single_die_2_or_6(self):
        w = parse_weather("丰饶·IV", "在剩余1枚方块时投掷，若投掷出2或6点，可以作为单方块选取且不会触发空掷。")
        self.assertEqual(w.single_die_extra_pips, (2, 6))
        state = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=1800,
            enemy_hp=1600,
            turn_score=400,
            active_dice=_dice([6]),
            weather=w,
        )
        dec = self.solver.decide(state)
        self.assertEqual(dec.select_indices, (0,))
        self.assertEqual(dec.action, ActionType.REROLL)

    def test_battle_start_popup_parses_weather(self):
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)
        task._ocr_map = {
            _k(BattleRegions.POPUP_CONTINUE_HINT): "点击任意空白处继续",
            _k(BattleRegions.WEATHER_POPUP_NAME): "律令·Ⅲ",
            _k(BattleRegions.WEATHER_POPUP_DESC): "每次选取的方块数量不能多于4枚。",
        }
        self.assertTrue(task.run())
        self.assertTrue(task._weather_inspected)
        self.assertEqual(task._weather.max_select_count, 4)
        self.assertEqual(task.clicks, [(0.5, 0.927)])

    def test_mid_battle_toggle_clicks_top_left_weather_icon(self):
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)
        task.enable()
        task._ocr_map = {
            _k(BattleRegions.SETTLE_BTN): "投掷",
            _k(BattleRegions.WEATHER_ICON_LABEL): "特殊效果",
            _k(BattleRegions.WEATHER_PANEL_WIDE): "焚燃·Ⅴ 若我方单回合内获得的分数小于500，则结算时，清空获得的所有分数。",
        }
        self.assertTrue(task.run())
        self.assertTrue(task._weather_inspected)
        self.assertEqual(task._weather.min_settle_score, 500)
        # Clicked top-left weather icon (0.095, 0.055), then clicked blank area (0.5, 0.927) to close
        self.assertEqual(task.clicks, [(0.095, 0.055), (0.5, 0.927)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
