"""Integration tests for CubeDuelBattleTask, CubeDuelLoadoutTask, and OK-WW plugin manifest."""
import json
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN_DIR = ROOT / "ok_cube_duel"
OK_WW_WORKING = Path(r"D:\ok-ww\data\apps\ok-ww\working")


def _install_fake_ok_module():
    """Provide minimal ok.BaseTask / ok.TriggerTask stubs when running outside OK-WW GUI."""
    if "ok" in sys.modules:
        return
    ok_mod = types.ModuleType("ok")

    class _StubTask:
        def __init__(self, *args, **kwargs):
            self.default_config = {}
            self.config = {}
            self.config_type = {}
            self.clicks = []
            self.logs = []
            self.infos = {}
            self.frame = None
            self._ocr_map = {}

        def click_relative(self, x, y, after_sleep=0.0):
            self.clicks.append((round(x, 3), round(y, 3)))

        def sleep(self, sec):
            pass

        def log_info(self, msg):
            self.logs.append(("INFO", msg))

        def log_error(self, msg):
            self.logs.append(("ERROR", msg))

        def info_set(self, k, v):
            self.infos[k] = v

        def enable(self):
            pass

        def ocr(self, x1, y1, x2, y2):
            key = (round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2))
            txt = self._ocr_map.get(key, "")
            if not txt:
                return []
            box = types.SimpleNamespace(name=txt, x=int(x1 * 1920), width=50)
            return [box]

    ok_mod.BaseTask = _StubTask
    ok_mod.TriggerTask = _StubTask
    sys.modules["ok"] = ok_mod


_install_fake_ok_module()
sys.path.insert(0, str(PLUGIN_DIR))

from CubeDuelBattleTask import CubeDuelBattleTask
from engine.models import ActionType, BattlePhase, BattleState, CoreBadgeArchetype, RolledDie
from vision.regions import BattleRegions


def _k(rect):
    return (round(rect[0], 2), round(rect[1], 2), round(rect[2], 2), round(rect[3], 2))


class TestPluginManifestAndTasks(unittest.TestCase):
    def test_manifest_structure(self):
        manifest = json.loads((PLUGIN_DIR / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["file_name"], "ok_cube_duel")
        self.assertEqual(len(manifest["tasks"]), 1)
        for mod_name, cls_name in manifest["tasks"]:
            self.assertTrue((PLUGIN_DIR / f"{mod_name}.py").exists())
            self.assertTrue(cls_name.isidentifier())

    def test_battle_task_full_lifecycle(self):
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)

        # 1. Out of battle (挑战详情) -> returns False, no clicks
        task._ocr_map = {_k(BattleRegions.CHALLENGE_START_BTN): "开始挑战"}
        self.assertFalse(task.run())
        self.assertEqual(task.clicks, [])

        # 2. Player Roll -> clicks 投掷 (0.82, 0.84)
        task._ocr_map = {
            _k(BattleRegions.SETTLE_BTN): "投掷",
            _k(BattleRegions.SPEED_BTN): "2.0X",
            _k(BattleRegions.PLAYER_HP): "1800",
            _k(BattleRegions.ENEMY_HP): "1600",
        }
        self.assertTrue(task.run())
        self.assertIn((0.82, 0.84), task.clicks)

        # 3. Player Select (lethal 1-6 straight vs 400 HP) -> selects 6 dice & clicks 结算
        task.clicks.clear()
        task._ocr_map = {
            _k(BattleRegions.SELECT_PROMPT): "选择需要计分的方块",
            _k(BattleRegions.REROLL_BTN): "重投",
            _k(BattleRegions.SETTLE_BTN): "结算",
            _k(BattleRegions.SPEED_BTN): "2.0X",
            _k(BattleRegions.PLAYER_HP): "1175",
            _k(BattleRegions.ENEMY_HP): "400",
            _k(BattleRegions.TURN_SCORE_VALUE): "1500",
        }
        fake_dice = [
            RolledDie(index=i, pip=i + 1, center=(0.35 + i * 0.05, 0.45), selected=False)
            for i in range(6)
        ]
        orig_read = task._recognizer.read_battle_state
        task._recognizer.read_battle_state = lambda t, core_badge=CoreBadgeArchetype.FATE, **kwargs: BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=1175,
            enemy_hp=400,
            turn_score=0,
            active_dice=fake_dice,
            core_badge=core_badge,
            is_speed_2x=True,
        )
        try:
            self.assertTrue(task.run())
        finally:
            task._recognizer.read_battle_state = orig_read
        # 6 dice clicks + 1 settle click at (0.82, 0.84)
        self.assertEqual(len(task.clicks), 7)
        self.assertEqual(task.clicks[-1], (0.82, 0.84))

        # 4. Victory screen -> auto-clicks 确定 (0.718, 0.9)
        task.clicks.clear()
        task._ocr_map = {
            _k(BattleRegions.VICTORY_BANNER): "获胜奖励",
            _k(BattleRegions.RESULT_CONFIRM_BTN): "确定",
        }
        self.assertTrue(task.run())
        self.assertEqual(task.clicks, [(0.718, 0.9)])
        self.assertFalse(task._in_battle)

    def test_popups_victory_next_and_mid_battle_enable(self):
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)

        # Special effect popup -> clicks blank area to continue
        task._ocr_map = {_k(BattleRegions.POPUP_CONTINUE_HINT): "点击任意空白处继续"}
        self.assertTrue(task.run())
        self.assertEqual(task.clicks, [(0.5, 0.927)])

        # Tutorial modal -> clicks top-right X
        task.clicks.clear()
        task._ocr_map = {_k(BattleRegions.TUTORIAL_LEFT_PANEL): "玩法说明 基本操作"}
        self.assertTrue(task.run())
        self.assertEqual(task.clicks, [(0.945, 0.06)])

        # Victory Step 1 (数据回顾 -> 下一步)
        task.clicks.clear()
        task._ocr_map = {
            _k(BattleRegions.VICTORY_NEXT_BTN): "下一步",
            _k(BattleRegions.VICTORY_STATS_HEADER): "数据回顾",
        }
        self.assertTrue(task.run())
        self.assertEqual(task.clicks, [(0.75, 0.747)])

        # Mid-battle re-enable cleanly resets watchdog/state
        task._in_battle = True
        task._no_combo_since = 123.0
        task.enable()
        self.assertFalse(task._in_battle)
        self.assertEqual(task._no_combo_since, 0.0)

    def test_issue4_resonance_badge_self_healing_recovery(self):
        """Reproduces 实机问题4: [1, 2, 4, 4, 4, 5] under 聚响徽记 when task assumed 命运徽记."""
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)
        task._detected_core_badge = CoreBadgeArchetype.FATE

        dice = [
            RolledDie(index=i, pip=p, center=(0.35 + i * 0.05, 0.45), selected=False)
            for i, p in enumerate([1, 2, 4, 4, 4, 5])
        ]
        state = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=2050,
            enemy_hp=2350,
            turn_score=0,
            active_dice=dice,
            core_badge=CoreBadgeArchetype.FATE,
        )
        # First OCR call (after clicking 1,4,4,4,5) returns "0" (invalid under 聚响徽记);
        # Second OCR call (after self-healing unclicks 1 extra 4 -> 1,4,4,5) returns "350"!
        ocr_scores = iter(["0", "350"])
        orig_ocr = task.ocr

        def fake_ocr(x1, y1, x2, y2):
            if (round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2)) == _k(BattleRegions.TURN_SCORE_VALUE):
                val = next(ocr_scores, "350")
                return [types.SimpleNamespace(name=val, x=900, width=60)]
            return orig_ocr(x1, y1, x2, y2)

        task.ocr = fake_ocr
        solver = task._get_solver()
        decision = solver.decide(state)
        self.assertEqual(decision.select_indices, (0, 2, 3, 4, 5))

        task._execute_select_and_act(state, decision)
        self.assertEqual(task._detected_core_badge, CoreBadgeArchetype.RESONANCE)
        # Final click must be REROLL (0.705, 0.84) or SETTLE (0.82, 0.84) — NOT stuck!
        self.assertIn(task.clicks[-1], [(0.705, 0.84), (0.82, 0.84)])

    def test_nonzero_live_score_settles_even_if_pre_ocr_was_higher(self):
        """Reproduces 19:17:58 deadlock: pre-click OCR misread 300 as 500, selecting [对子4] gave live=465."""
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)
        task._detected_core_badge = CoreBadgeArchetype.RESONANCE

        dice = [
            RolledDie(index=0, pip=4, center=(0.40, 0.45), selected=True),
            RolledDie(index=1, pip=4, center=(0.50, 0.45), selected=True),
            RolledDie(index=2, pip=4, center=(0.60, 0.45), selected=False),
        ]
        state = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=2500,
            enemy_hp=1800,
            turn_score=500,  # OCR misread 300 as 500 (or already-selected 465 == 465)
            active_dice=dice,
            core_badge=CoreBadgeArchetype.RESONANCE,
        )
        task._ocr_map = {_k(BattleRegions.TURN_SCORE_VALUE): "465"}
        solver = task._get_solver()
        decision = solver.decide(state)
        self.assertEqual(decision.select_indices, (0, 1))
        self.assertEqual(decision.action, ActionType.SETTLE)

        task._execute_select_and_act(state, decision)
        # Must NOT try 3rd die (三条4) and MUST immediately click SETTLE (0.82, 0.84)!
        self.assertEqual(task.clicks, [(0.82, 0.84)])

    def test_hud_confirmed_badge_never_overwritten_and_no_combo_hint_detected(self):
        """Reproduces 19:48 diag: HUD confirmed RESONANCE must not flip to FATE; NO_COMBO_HINT catches invalid reroll."""
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)
        task._detected_core_badge = CoreBadgeArchetype.RESONANCE
        task._hud_core_badge_confirmed = True

        dice = [
            RolledDie(index=i, pip=p, center=(0.35 + i * 0.06, 0.45), selected=False)
            for i, p in enumerate([4, 5, 6, 6, 6])
        ]
        state = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=2075,
            enemy_hp=1325,
            turn_score=100,
            active_dice=dice,
            core_badge=CoreBadgeArchetype.RESONANCE,
        )
        # Simulate momentary OCR=0 -> must NOT overwrite HUD-confirmed RESONANCE to FATE!
        task._ocr_map = {_k(BattleRegions.TURN_SCORE_VALUE): "0"}
        decision = task._get_solver().decide(state)
        task._execute_select_and_act(state, decision)
        self.assertEqual(task._detected_core_badge, CoreBadgeArchetype.RESONANCE)

        # Simulate NO_COMBO_HINT ("当前未选中任何得分组合") with banked turn_score=100 -> must NOT spam SETTLE!
        task.clicks.clear()
        task._ocr_map = {
            _k(BattleRegions.TURN_SCORE_VALUE): "100",
            _k(BattleRegions.NO_COMBO_HINT): "当前未选中任何得分组合",
        }
        task._execute_select_and_act(state, decision)
        self.assertNotIn((0.82, 0.84), task.clicks)

    def test_2319_dance_misclassification_and_triple4_fallback_recovery(self):
        """Reproduces 23:20 deadlock: misclassified DANCE on [2, 4, 4, 4] with banked=900 must recover via FATE [3个4]!"""
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)
        task._detected_core_badge = CoreBadgeArchetype.DANCE
        task._hud_core_badge_confirmed = False

        dice = [
            RolledDie(index=i, pip=p, center=(0.40 + i * 0.06, 0.45), selected=False)
            for i, p in enumerate([2, 4, 4, 4])
        ]
        state = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=2500,
            enemy_hp=2000,
            turn_score=900,
            active_dice=dice,
            core_badge=CoreBadgeArchetype.DANCE,
        )
        # Under FATE [3个4] adds +400 -> live_score becomes 1300!
        task._ocr_map = {_k(BattleRegions.TURN_SCORE_VALUE): "1300"}
        ok = task._try_fallback_recovery(state, task._get_solver())
        self.assertTrue(ok)
        self.assertEqual(task._detected_core_badge, CoreBadgeArchetype.FATE)
        # Clicked all three 4s + settled/rerolled (not stuck picking pair-4!)
        self.assertEqual(len(task.clicks), 4)

    def test_inspect_hud_by_clicking_reads_badge_level_and_collectibles(self):
        """Regression test for v1.0.6 AttributeError: inspect_hud_by_clicking must use self._icon_matcher.rules."""
        import numpy as np
        task = CubeDuelBattleTask()
        task.frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._ocr_map = {
            _k(BattleRegions.HUD_TOOLTIP_TITLE_ROI): "深岩徽记",
            _k(BattleRegions.HUD_TOOLTIP_BODY_ROI): "徽记效果 等级3 单方块1基础分数增加50点",
        }
        cb, lv, badges = task._recognizer.inspect_hud_by_clicking(task, task._actuator)
        self.assertEqual(cb, CoreBadgeArchetype.DEEP_ROCK)
        self.assertEqual(lv, 3)
        self.assertEqual(badges, ())
        # Must click Core Badge icon AND blank close area
        self.assertEqual(task.clicks[0], (0.1, 0.822))
        self.assertEqual(task.clicks[-1], (0.5, 0.35))


if __name__ == "__main__":
    unittest.main(verbosity=2)
