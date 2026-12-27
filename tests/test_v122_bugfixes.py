"""Regression tests for v1.2.2 bugfixes:
1. Selection highlight HDR/green-ring resilience, score-based closed-loop confirmation, and turn_score double-count guard.
2. 1-slot collectible HUD probing never double/triple-clicks the centered hex, and duplicate badge IDs never stack effects.
3. Settle-time percentage modifiers (丰饶·XII -30%/-20%, 律令·Ⅺ -15%, 40110 -40%, live 结算 pill) prevent false lethal settle.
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
from engine.battle_solver import BattleSolver, compute_net_settle_multiplier
from engine.models import (
    ActionType,
    BattlePhase,
    BattleState,
    CoreBadgeArchetype,
    RolledDie,
)
from engine.rules_loader import RulesRepository
from engine.scoring import ScoringEngine
from engine.weather_parser import parse_weather
from vision.battle_recognizer import BattleRecognizer
from vision.regions import BattleRegions


def _k(rect):
    return (round(rect[0], 2), round(rect[1], 2), round(rect[2], 2), round(rect[3], 2))


def _dice(pips, selected=False):
    return [
        RolledDie(index=i, pip=p, center=(0.37 + i * 0.053, 0.45), selected=selected)
        for i, p in enumerate(pips)
    ]


class TestV122Bugfixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = RulesRepository()
        cls.scoring = ScoringEngine(cls.rules)
        cls.solver = BattleSolver(cls.scoring, risk_profile="aggressive", use_dp=True)

    # --- Bug 1: Selection verification & turn_score double-counting ---

    def test_die_ring_highlight_detects_hdr_washed_out_green_ring(self):
        rec = BattleRecognizer()
        # Blank dark board -> unselected
        dark_frame = np.full((1080, 1920, 3), 40, dtype=np.uint8)
        self.assertFalse(rec._is_die_ring_highlighted(dark_frame, 0.37))

        # Draw an HDR-washed-out green selection ring below the 3D die (BGR: B=195, G=235, R=212 -> g-r=23 < old 35!)
        hdr_frame = np.full((1080, 1920, 3), 140, dtype=np.uint8)
        x1, x2 = int(0.352 * 1920), int(0.388 * 1920)
        y1, y2 = int(0.502 * 1080), int(0.520 * 1080)
        hdr_frame[y1:y2, x1:x2] = (195, 235, 212)  # BGR
        self.assertTrue(rec._is_die_ring_highlighted(hdr_frame, 0.37))

    def test_already_selected_dice_with_visual_blindspot_does_not_double_count_or_toggle_off(self):
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)
        task.config["策略风格"] = "激进"
        task._in_battle = True
        task._weather_inspected = True
        task._hud_inspected = True
        task._hud_core_badge_confirmed = True
        task._detected_core_badge = CoreBadgeArchetype.DEEP_ROCK
        task._detected_core_badge_level = 3
        task._detected_badge_ids = (80895001, 80895002, 80895006)
        task._weather = parse_weather("焚燃·Ⅰ")
        task._joined_mid_turn = False
        task._turn_banked_score = 0
        task._pending_board_sig = (1, 1, 3, 3, 3, 3)  # bypass 2-frame debounce
        task.frame = np.zeros((1080, 1920, 3), dtype=np.uint8)

        # Simulate visual highlight failing (selected=False for all 6 dice) while UI 本回合得分 is ALREADY 1070!
        unhl_dice = _dice([1, 1, 3, 3, 3, 3], selected=False)
        task._ocr_map = {
            _k(BattleRegions.SELECT_PROMPT): "选择需要计分的方块",
            _k(BattleRegions.SPEED_BTN): "2.0X",
            _k(BattleRegions.PLAYER_HP): "5750",
            _k(BattleRegions.ENEMY_HP): "4000",
            _k(BattleRegions.TURN_SCORE_VALUE): "1070",
            _k(BattleRegions.NO_COMBO_HINT): "",
        }
        with patch.object(task._recognizer, "detect_pips_from_frame", return_value=unhl_dice):
            self.assertTrue(task.run())

        # Must NOT double-count 1070+1070=2140! Decision must show 当前1070!
        self.assertIn("当前1070", task.infos.get("当前决策", ""))
        self.assertNotIn("当前2140", task.infos.get("当前决策", ""))
        # Must NOT click any of the 6 dice (would toggle them OFF!); must click REROLL directly!
        self.assertEqual(task.clicks, [BattleRegions.REROLL_CLICK])

    def test_score_verified_closed_loop_prevents_selection_intercept_deadlock(self):
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)
        task.config["策略风格"] = "激进"
        task._detected_core_badge = CoreBadgeArchetype.DEEP_ROCK
        task._detected_core_badge_level = 3
        task._detected_badge_ids = (80895001, 80895002, 80895006)
        task._weather = parse_weather("焚燃·Ⅰ")
        task.frame = np.zeros((1080, 1920, 3), dtype=np.uint8)

        unhl_dice = _dice([1, 1, 3, 3, 3, 3], selected=False)
        state = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=5750,
            enemy_hp=4000,
            turn_score=0,
            active_dice=unhl_dice,
            core_badge=CoreBadgeArchetype.DEEP_ROCK,
            core_badge_level=3,
            equipped_badge_ids=(80895001, 80895002, 80895006),
            weather=task._weather,
        )
        decision = self.solver.decide(state)
        self.assertEqual(decision.action, ActionType.REROLL)
        self.assertEqual(decision.expected_turn_score, 1070)

        # After clicking 6 dice, UI score jumps to 1070, but visual highlight still returns [] (HDR blind spot)
        task._ocr_map = {
            _k(BattleRegions.TURN_SCORE_VALUE): "1070",
            _k(BattleRegions.NO_COMBO_HINT): "",
        }
        with patch.object(task._recognizer, "detect_pips_from_frame", return_value=unhl_dice):
            ok = task._execute_select_and_act(state, decision, raw_ui_turn_score=0)

        self.assertTrue(ok)
        # Clicked 6 dice once + REROLL once (total 7 clicks, ZERO wasted retries!)
        self.assertEqual(len(task.clicks), 7)
        self.assertEqual(task.clicks[-1], BattleRegions.REROLL_CLICK)

    # --- Bug 2: Single collectible 3x click & effect deduplication ---

    def test_single_collectible_safe_2slot_clicks_do_not_overlap_center_hex(self):
        c_x1, _, c_x2, _ = BattleRegions.PLAYER_BADGE_ROIS[0]
        for pt in BattleRegions.PLAYER_BADGE_2SLOT_SAFE_CLICKS:
            # Must sit strictly OUTSIDE 1-slot Center hex [0.0886, 0.1146]
            self.assertFalse(c_x1 <= pt[0] <= c_x2, f"2-slot click {pt} overlaps 1-slot center [{c_x1}, {c_x2}]!")
        # And each safe click must still sit strictly INSIDE its corresponding 2-slot hex!
        for roi2, pt in zip(BattleRegions.PLAYER_BADGE_ROIS_2, BattleRegions.PLAYER_BADGE_2SLOT_SAFE_CLICKS):
            self.assertTrue(roi2[0] < pt[0] < roi2[2], f"2-slot click {pt} outside 2-slot ROI {roi2}!")

    def test_single_collectible_opens_tooltip_only_once(self):
        rec = BattleRecognizer()
        task = CubeDuelBattleTask()
        task.frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        c_roi = BattleRegions.PLAYER_BADGE_ROIS[0]
        tooltip_opens = []

        class FakeActuator:
            def click_norm(self, t, pt, after_sleep=0.0):
                t.clicks.append(pt)
                # Only clicking inside core badge or the single centered collectible opens a tooltip!
                if abs(pt[0] - BattleRegions.HUD_CORE_BADGE_CLICK[0]) < 0.01 and abs(pt[1] - BattleRegions.HUD_CORE_BADGE_CLICK[1]) < 0.01:
                    t._ocr_map[_k(BattleRegions.HUD_TOOLTIP_TITLE_ROI)] = "深岩徽记"
                    t._ocr_map[_k(BattleRegions.HUD_TOOLTIP_BODY_ROI)] = "等级3"
                elif c_roi[0] <= pt[0] <= c_roi[2] and c_roi[1] <= pt[1] <= c_roi[3]:
                    tooltip_opens.append(pt)
                    t._ocr_map[_k(BattleRegions.HUD_TOOLTIP_TITLE_ROI)] = "机兵模型"
                else:
                    t._ocr_map[_k(BattleRegions.HUD_TOOLTIP_TITLE_ROI)] = ""

            def refresh_frame(self, t):
                pass

        cb, lv, badges = rec.inspect_hud_by_clicking(task, FakeActuator())
        self.assertEqual(cb, CoreBadgeArchetype.DEEP_ROCK)
        self.assertEqual(lv, 3)
        self.assertEqual(badges, (80895001,))
        self.assertEqual(len(tooltip_opens), 1, f"Single collectible should be opened once, got {tooltip_opens}")

    def test_duplicate_badge_ids_never_stack_scoring_effects(self):
        m1 = self.scoring._aggregate_badge_mods((80895001,))
        m3 = self.scoring._aggregate_badge_mods((80895001, 80895001, 80895001))
        self.assertEqual(m1, m3)

    # --- Bug 3: Settle-time percentage reduction (丰饶·XII / 律令·Ⅺ / live pill) ---

    def test_fengrao_12_settle_reduction_blocks_false_lethal_with_and_without_bubble_trap(self):
        w12 = parse_weather(
            "丰饶·XII",
            "生命阶段一：前两回合，所有「分数」降低30%。生命阶段二：「连击」时，恢复500点「生命值」。",
        )
        self.assertTrue(w12.early_turns_penalty)
        self.assertAlmostEqual(w12.early_turns_penalty_pct, 0.30)

        # Case A (Image 2): 丰饶·XII Turn 1, NO 气泡陷阱 -> settle_mult = 0.70
        # Raw score 1850 vs enemy HP 1800 -> actual damage = 1295 < 1800 -> MUST NOT settle as lethal!
        self.assertAlmostEqual(compute_net_settle_multiplier(weather=w12, turn_number=1), 0.70)
        act_a, _, reason_a = self.solver.evaluate_reroll_vs_settle(
            projected_score=1850,
            remaining_dice=0,  # full clear Hot Dice available!
            core_badge=CoreBadgeArchetype.DANCE,
            enemy_hp=1800,
            weather=w12,
            turn_number=1,
        )
        self.assertEqual(act_a, ActionType.REROLL)
        self.assertNotIn("斩杀结算", reason_a)

        # Case B (Image 3 & 4): 丰饶·XII Turn 1 WITH 气泡陷阱 (80895027, +10%) -> net -20% (0.80x)
        # Raw score 2080 vs enemy HP 1800 -> actual damage = 1664 < 1800 -> MUST NOT falsely declare lethal!
        self.assertAlmostEqual(
            compute_net_settle_multiplier(weather=w12, equipped_badge_ids=(80895027,), turn_number=1),
            0.80,
        )
        eff_b, _, _ = self.solver._settle_effective_score(
            2080, (80895027,), weather=w12, turn_number=1
        )
        self.assertEqual(eff_b, 1664)
        _, _, reason_b = self.solver.evaluate_reroll_vs_settle(
            projected_score=2080,
            remaining_dice=1,
            core_badge=CoreBadgeArchetype.DEEP_ROCK,
            enemy_hp=1800,
            weather=w12,
            equipped_badge_ids=(80895027,),
            turn_number=1,
        )
        self.assertNotIn("斩杀结算", reason_b)

        # Case C: True lethal under 丰饶·XII + 气泡陷阱 -> 2250 * 0.80 = 1800 >= 1800 -> settles cleanly!
        act_c, _, reason_c = self.solver.evaluate_reroll_vs_settle(
            projected_score=2250,
            remaining_dice=0,
            core_badge=CoreBadgeArchetype.DEEP_ROCK,
            enemy_hp=1800,
            weather=w12,
            equipped_badge_ids=(80895027,),
            turn_number=1,
        )
        self.assertEqual(act_c, ActionType.SETTLE)
        self.assertIn("斩杀结算", reason_c)

        # Case D: Turn 3 under 丰饶·XII -> penalty expired -> 1.00x -> 1850 kills 1800!
        self.assertAlmostEqual(compute_net_settle_multiplier(weather=w12, turn_number=3), 1.00)
        act_d, _, reason_d = self.solver.evaluate_reroll_vs_settle(
            projected_score=1850,
            remaining_dice=0,
            core_badge=CoreBadgeArchetype.DANCE,
            enemy_hp=1800,
            weather=w12,
            turn_number=3,
        )
        self.assertEqual(act_d, ActionType.SETTLE)
        self.assertIn("斩杀结算", reason_d)

    def test_live_settle_override_respects_settle_mod_pill(self):
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)
        task._weather = parse_weather("丰饶·XII")
        task._turn_number = 1
        task.frame = None  # skip image verification branch

        # Full-clear 1-6 straight (Hot Dice -> REROLL): even if raw live_score = 1850 >= enemy_hp = 1800,
        # with -30% pill (1295 < 1800) must NOT override REROLL to SETTLE!
        state = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=6500,
            enemy_hp=1800,
            turn_score=0,
            active_dice=_dice([1, 2, 3, 4, 5, 6], selected=False),
            core_badge=CoreBadgeArchetype.DANCE,
            core_badge_level=3,
            weather=task._weather,
            turn_number=1,
            settle_mod_pct=-0.30,
        )
        decision = self.solver.decide(state)
        self.assertEqual(decision.action, ActionType.REROLL)
        task._ocr_map = {
            _k(BattleRegions.TURN_SCORE_VALUE): "1850",
            _k(BattleRegions.NO_COMBO_HINT): "",
        }
        self.assertTrue(task._execute_select_and_act(state, decision))
        self.assertEqual(task.clicks[-1], BattleRegions.REROLL_CLICK)

    def test_read_settle_modifier_pct_ocr_parsing(self):
        rec = BattleRecognizer()
        task = CubeDuelBattleTask()
        task._ocr_map = {_k(BattleRegions.SETTLE_MOD_BADGE): "-30%"}
        self.assertAlmostEqual(rec.read_settle_modifier_pct(task), -0.30)
        task._ocr_map = {_k(BattleRegions.SETTLE_MOD_BADGE): "-20%"}
        self.assertAlmostEqual(rec.read_settle_modifier_pct(task), -0.20)
        task._ocr_map = {_k(BattleRegions.SETTLE_MOD_BADGE): "+10%"}
        self.assertAlmostEqual(rec.read_settle_modifier_pct(task), 0.10)
        task._ocr_map = {_k(BattleRegions.SETTLE_MOD_BADGE): ""}
        self.assertIsNone(rec.read_settle_modifier_pct(task))

    # --- v1.2.3 PC PostMessage / partial-board turn_score / stale toast / empty-SETTLE fixes ---

    def test_partial_board_mid_turn_never_wipes_banked_turn_score(self):
        # Reproduce 1-die center [5] with banked 675 even when select_count==0 & _joined_mid_turn==False!
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)
        task.config["策略风格"] = "激进"
        task._in_battle = True
        task._weather_inspected = True
        task._hud_inspected = True
        task._hud_core_badge_confirmed = True
        task._detected_core_badge = CoreBadgeArchetype.DEEP_ROCK
        task._detected_core_badge_level = 3
        task._detected_badge_ids = (80895001, 80895027, 80895003)
        task._joined_mid_turn = False
        task._turn_banked_score = 0
        task._pending_board_sig = (5,)
        task.frame = np.zeros((1080, 1920, 3), dtype=np.uint8)

        single_die_unhl = [RolledDie(0, 5, (0.5005, BattleRegions.DICE_ROW_Y), selected=False, dice_id=80893009)]
        single_die_hl = [RolledDie(0, 5, (0.5005, BattleRegions.DICE_ROW_Y), selected=True, dice_id=80893009)]
        task._ocr_map = {
            _k(BattleRegions.SELECT_PROMPT): "选择需要计分的方块",
            _k(BattleRegions.SPEED_BTN): "2.0X",
            _k(BattleRegions.PLAYER_HP): "5750",
            _k(BattleRegions.ENEMY_HP): "5200",
            _k(BattleRegions.TURN_SCORE_VALUE): "675",
            _k(BattleRegions.NO_COMBO_HINT): "当前未选中任何得分组合",  # stale fading toast!
        }

        call_n = {"i": 0, "id_flags": []}
        def _fake_detect(frame, equipped_dice_pool=(), include_dice_id=True):
            call_n["i"] += 1
            call_n["id_flags"].append(include_dice_id)
            if call_n["i"] == 1:
                return single_die_unhl
            # After clicking the middle die, score rises 675 -> 750 and die highlights!
            task._ocr_map[_k(BattleRegions.TURN_SCORE_VALUE)] = "750"
            return single_die_hl

        with patch.object(task._recognizer, "detect_pips_from_frame", side_effect=_fake_detect):
            self.assertTrue(task.run())

        # Must preserve banked 675 -> 675 + 75 = 750 (NOT wipe to 0 -> 75!)
        self.assertIn("当前750", task.infos.get("当前决策", ""))
        # Must NOT be blocked by stale "当前未选中任何得分组合" toast once score rose 675 -> 750!
        self.assertEqual(task.clicks[-1], BattleRegions.REROLL_CLICK)
        # First click targeted exact 3D die center (0.5005 rounded to 3 decimals by fake click_relative -> 0.5, 0.462)
        self.assertEqual(task.clicks[0], (0.5, 0.462))
        # Verification ran ONLY once (no duplicate final scan!) and skipped DiceNet 3D CNN (include_dice_id=False)!
        self.assertEqual(call_n["id_flags"], [True, False])

    def test_retry_shifts_y_coordinates_and_safety_gate_blocks_empty_settle(self):
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)
        task.frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        unhl = [
            RolledDie(0, 5, (0.45, BattleRegions.DICE_ROW_Y), selected=False),
            RolledDie(1, 2, (0.55, BattleRegions.DICE_ROW_Y), selected=False),
        ]
        state = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=3000,
            enemy_hp=3000,
            turn_score=800,
            active_dice=unhl,
            core_badge=CoreBadgeArchetype.FATE,
        )
        from engine.models import BattleDecision
        dec_settle = BattleDecision(
            action=ActionType.SETTLE,
            select_indices=(0,),
            expected_turn_score=850,
            reason="测试结算拦截",
        )
        task._ocr_map = {
            _k(BattleRegions.TURN_SCORE_VALUE): "800",
            _k(BattleRegions.NO_COMBO_HINT): "",
        }
        with patch.object(task._recognizer, "detect_pips_from_frame", return_value=unhl):
            ok = task._execute_select_and_act(state, dec_settle, raw_ui_turn_score=800)

        # Must intercept empty 0-die SETTLE instead of clicking 结算!
        self.assertFalse(ok)
        self.assertNotIn(BattleRegions.SETTLE_CLICK, task.clicks)
        # Verify initial click + 2 retries shifted Y: 0.462 -> 0.470 -> 0.452
        self.assertEqual(task.clicks, [(0.45, 0.462), (0.45, 0.470), (0.45, 0.452)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
