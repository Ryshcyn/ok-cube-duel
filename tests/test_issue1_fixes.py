"""Regression tests for Issue #1 fixes (contributed by @TKTYNB):
1. Diamond mask on coral-red detection ignores warm brown wood grain outside the badge.
2. Green selection ring detection [0.504, 0.516] excludes unselected green 3D die bottom edge (~0.502).
3. Star-die (星痕方块 80893014) red-invalid fallback re-solves treating the 1 as a normal pip 1.
"""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ok_cube_duel"))
sys.path.insert(0, str(ROOT / "tests"))

import test_tasks_integration  # installs fake ok module

from CubeDuelBattleTask import CubeDuelBattleTask
from engine.models import CoreBadgeArchetype, RolledDie
from vision.battle_recognizer import BattleRecognizer
from vision.regions import BattleRegions


def _k(rect):
    return (round(rect[0], 2), round(rect[1], 2), round(rect[2], 2), round(rect[3], 2))


class TestIssue1Fixes(unittest.TestCase):
    def _check_badge_on_warm_wood(self, border_bgr, expected_selected, expected_invalid):
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        _, y1, _, y2 = BattleRegions.PIP_BAND
        cy = (int(1080 * y1) + int(1080 * y2)) // 2
        patch = frame[cy - 28 : cy + 28, 960 - 28 : 960 + 28]
        y, x = np.ogrid[-28:28, -28:28]
        d = np.abs(y) + np.abs(x)
        # Warm reddish-brown wood in the 4 square corners outside the diamond (passes raw red thresholds!)
        patch[d >= 42] = (70, 98, 190)
        patch[(d >= 23) & (d <= 27)] = border_bgr
        die = RolledDie(index=0, pip=3, center=(0.5, BattleRegions.DICE_ROW_Y))
        self.assertEqual(BattleRecognizer._is_badge_highlighted(patch), expected_selected)
        self.assertEqual(BattleRecognizer.has_red_invalid_selection(frame, [die]), expected_invalid)

    def test_gray_badge_on_warm_wood_is_not_flagged_red(self):
        self._check_badge_on_warm_wood((162, 162, 162), expected_selected=False, expected_invalid=False)

    def test_true_coral_red_badge_still_detected(self):
        self._check_badge_on_warm_wood((96, 90, 254), expected_selected=True, expected_invalid=True)

    def test_true_cyan_green_badge_still_detected(self):
        self._check_badge_on_warm_wood((183, 235, 60), expected_selected=True, expected_invalid=False)

    def test_unselected_green_die_bottom_edge_does_not_trigger_ring_highlight(self):
        frame = np.full((1080, 1920, 3), 40, dtype=np.uint8)
        cx = 0.63
        x1, x2 = int((cx - 0.022) * 1920), int((cx + 0.022) * 1920)
        # Paint bright green 3D die body extending down to y=0.502 (above ring window 0.504..0.516)
        frame[int(0.44 * 1080) : int(0.503 * 1080), x1:x2] = (70, 190, 80)  # BGR green
        self.assertFalse(BattleRecognizer._is_die_ring_highlighted(frame, cx))

        # Now paint the actual glowing selection ring at y=0.506..0.515 -> must detect True!
        frame[int(0.506 * 1080) : int(0.515 * 1080), x1:x2] = (90, 230, 80)
        self.assertTrue(BattleRecognizer._is_die_ring_highlighted(frame, cx))

    def test_star_die_red_invalid_selection_falls_back_to_plain_one(self):
        # Board [1(星痕), 3, 4, 4] under DANCE Lv3: planned straight [0, 1, 2] (1-as-5 -> 3-4-5)
        # If game rejects it with red border while [0, 1, 2] are selected, must re-solve treating #0 as plain 1 -> pick (0,)!
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)
        task.config["策略风格"] = "激进"
        task._in_battle = True
        task._weather_inspected = True
        task._hud_inspected = True
        task._hud_core_badge_confirmed = True
        task._detected_core_badge = CoreBadgeArchetype.DANCE
        task._detected_core_badge_level = 3
        task._pending_board_sig = (1, 3, 4, 4)
        task.frame = np.zeros((1080, 1920, 3), dtype=np.uint8)

        dice_red = [
            RolledDie(0, 1, (0.40, BattleRegions.DICE_ROW_Y), selected=True, dice_id=80893014),
            RolledDie(1, 3, (0.47, BattleRegions.DICE_ROW_Y), selected=True, dice_id=80893001),
            RolledDie(2, 4, (0.54, BattleRegions.DICE_ROW_Y), selected=True, dice_id=80893001),
            RolledDie(3, 4, (0.61, BattleRegions.DICE_ROW_Y), selected=False, dice_id=80893001),
        ]
        task._ocr_map = {
            _k(BattleRegions.SELECT_PROMPT): "选择需要计分的方块",
            _k(BattleRegions.SPEED_BTN): "2.0X",
            _k(BattleRegions.PLAYER_HP): "3000",
            _k(BattleRegions.ENEMY_HP): "3000",
            _k(BattleRegions.TURN_SCORE_VALUE): "150",
            _k(BattleRegions.NO_COMBO_HINT): "",
        }

        with patch.object(task._recognizer, "detect_pips_from_frame", return_value=dice_red), \
             patch.object(task._recognizer, "has_red_invalid_selection", return_value=True), \
             patch.object(task, "_execute_select_and_act", return_value=True) as mock_exec:
            self.assertTrue(task.run())
            self.assertTrue(mock_exec.called)
            _, chosen_dec = mock_exec.call_args[0][:2]
            self.assertEqual(chosen_dec.select_indices, (0,))


if __name__ == "__main__":
    unittest.main(verbosity=2)
