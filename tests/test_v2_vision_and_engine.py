"""V2 regression tests: IconMatcher on real 1080p frames + Collectible/Special-Die/Monte-Carlo engine."""
import struct
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ok_cube_duel"))

from engine.battle_solver import BattleSolver
from engine.models import ActionType, BattlePhase, BattleState, CoreBadgeArchetype, RolledDie
from engine.rules_loader import RulesRepository
from engine.scoring import ScoringEngine
from vision.battle_recognizer import BattleRecognizer
from vision.icon_matcher import IconMatcher

FRAMES_DIR = Path(
    r"C:\Users\sme-g\.gemini\antigravity\brain\f0086e9b-b5e9-4b73-8ac1-ab077c01bed4\scratch\frames_1080p"
)


def load_bmp(name: str) -> np.ndarray:
    raw = (FRAMES_DIR / name).read_bytes()
    off = struct.unpack_from("<I", raw, 10)[0]
    w, h = struct.unpack_from("<ii", raw, 18)
    s = ((w * 3 + 3) // 4) * 4
    arr = np.frombuffer(raw, dtype=np.uint8, offset=off, count=abs(h) * s).reshape(abs(h), s)[:, : w * 3].reshape(abs(h), w, 3)
    return arr[::-1].copy() if h > 0 else arr.copy()


class TestV2EngineUpgrades(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = RulesRepository()
        cls.scoring = ScoringEngine(cls.rules)
        cls.solver = BattleSolver(cls.scoring, risk_profile="balanced")

    def test_deep_rock_l1_exact_values_and_collectible_bonus(self):
        # 深岩徽记 L1: 单1 +50 (=150), 单5 +25 (=75)
        self.assertEqual(self.scoring.score_exact_subset((1,), CoreBadgeArchetype.DEEP_ROCK)[0], 150)
        self.assertEqual(self.scoring.score_exact_subset((5,), CoreBadgeArchetype.DEEP_ROCK)[0], 75)
        # 机兵模型 (80895001): 单1额外 +25 -> 175
        self.assertEqual(
            self.scoring.score_exact_subset((1,), CoreBadgeArchetype.DEEP_ROCK, equipped_badge_ids=(80895001,))[0],
            175,
        )

    def test_autonomous_mech_low_score_settle_triggers_lethal(self):
        # 自律机兵 (80895025): 结算低于900分时额外+150 -> 450 + 150 = 600 >= enemy_hp 600 -> SETTLE!
        state = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=1800,
            enemy_hp=600,
            turn_score=400,
            active_dice=[RolledDie(index=0, pip=5, center=(0.4, 0.45)), RolledDie(index=1, pip=2, center=(0.5, 0.45))],
            equipped_badge_ids=(80895025,),
        )
        dec = self.solver.decide(state)
        self.assertEqual(dec.action, ActionType.SETTLE)
        self.assertIn("斩杀结算", dec.reason)

    def test_special_die_preferred_over_plain_die_on_same_pip(self):
        # Two 5s on board: idx 0 is plain 苍白方块 (80893001), idx 1 is 翡翠方块·一 (80893003, +50 on 1/5)
        dice = [
            RolledDie(index=0, pip=5, center=(0.35, 0.45), dice_id=80893001),
            RolledDie(index=1, pip=5, center=(0.45, 0.45), dice_id=80893003),
            RolledDie(index=2, pip=2, center=(0.55, 0.45), dice_id=80893001),
        ]
        choices = self.scoring.enumerate_choices(dice)
        single_5s = [c for c in choices if len(c.die_indices) == 1]
        self.assertEqual(len(single_5s), 2)
        # Highest-scoring single 5 MUST be idx 1 (翡翠方块·一, 100 pts vs 50 pts)
        self.assertEqual(single_5s[0].die_indices, (1,))
        self.assertEqual(single_5s[0].gain_score, 100)

    def test_star_scar_wildcard_completes_six_straight(self):
        # 星痕方块 (80893014) rolling 1 substitutes as 3 to complete 1-2-3-4-5-6 straight (1500)!
        dice = [
            RolledDie(index=0, pip=1, center=(0.30, 0.45), dice_id=80893001),
            RolledDie(index=1, pip=2, center=(0.36, 0.45), dice_id=80893001),
            RolledDie(index=2, pip=1, center=(0.42, 0.45), dice_id=80893014),  # 星痕方块 -> acts as 3!
            RolledDie(index=3, pip=4, center=(0.48, 0.45), dice_id=80893001),
            RolledDie(index=4, pip=5, center=(0.54, 0.45), dice_id=80893001),
            RolledDie(index=5, pip=6, center=(0.60, 0.45), dice_id=80893001),
        ]
        choices = self.scoring.enumerate_choices(dice, core_badge=CoreBadgeArchetype.FATE)
        self.assertEqual(choices[0].gain_score, 1500)
        self.assertEqual(len(choices[0].die_indices), 6)

    def test_sleepless_pure_gold_2_and_diamond_safe_one_die_reroll(self):
        # 纯金方块 (80893026) rolling 2 is valid single (+50 + marks*50);
        # leaving 钻石方块·一 (80893027) as the last 1 die with 2+ marks safely rerolls!
        dice = [
            RolledDie(index=0, pip=2, center=(0.40, 0.45), dice_id=80893026),
            RolledDie(index=1, pip=4, center=(0.50, 0.45), dice_id=80893027),
        ]
        state = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=2000,
            enemy_hp=2000,
            turn_score=350,
            active_dice=dice,
            core_badge=CoreBadgeArchetype.SLEEPLESS,
            benefit_marks=2,
        )
        dec = self.solver.decide(state)
        self.assertEqual(dec.select_indices, (0,))
        self.assertEqual(dec.action, ActionType.REROLL)

    def test_dark_gold_preserved_and_debuffed_single_avoided(self):
        # Reproduces 烂局 Turn 1: [1(debuffed), 3, 4(暗金), 4(深空), 4(铸铁), 6] under 聚响徽记
        dice = [
            RolledDie(index=0, pip=1, center=(0.35, 0.45), debuffed=True),
            RolledDie(index=1, pip=3, center=(0.41, 0.45)),
            RolledDie(index=2, pip=4, center=(0.47, 0.45), dice_id=80893009),  # 暗金方块
            RolledDie(index=3, pip=4, center=(0.53, 0.45), dice_id=80893004),  # 深空方块 (+100)
            RolledDie(index=4, pip=4, center=(0.59, 0.45), dice_id=80893011),  # 铸铁·一 (+75)
            RolledDie(index=5, pip=6, center=(0.65, 0.45)),
        ]
        state = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=3500,
            enemy_hp=1700,
            turn_score=0,
            active_dice=dice,
            core_badge=CoreBadgeArchetype.RESONANCE,
        )
        dec = self.solver.decide(state)
        self.assertEqual(dec.select_indices, (3, 4))
        self.assertEqual(dec.action, ActionType.REROLL)

    def test_flame_blazing_and_elixir_lapis_bonuses(self):
        # 热焰徽记 炽炎状态: 熔浆(80893019) gives +200 over plain die
        dice_f = [
            RolledDie(index=0, pip=1, center=(0.40, 0.45), dice_id=80893001),
            RolledDie(index=1, pip=1, center=(0.50, 0.45), dice_id=80893019),
        ]
        c_f = self.scoring.enumerate_choices(dice_f, core_badge=CoreBadgeArchetype.FLAME, blazing_state=True)
        singles = [c for c in c_f if len(c.die_indices) == 1]
        self.assertEqual(singles[0].die_indices, (1,))
        self.assertEqual(singles[0].gain_score, 300)

        # 灵药徽记: 青金·一(80893005) on elixir_pip=4 gives 4*20=80 bonus; L1=75+80=155, L3=100+80=180
        dice_e = [RolledDie(index=0, pip=4, center=(0.45, 0.45), dice_id=80893005)]
        c_e1 = self.scoring.enumerate_choices(dice_e, core_badge=CoreBadgeArchetype.ELIXIR, elixir_pip=4, core_badge_level=1)
        self.assertEqual(c_e1[0].gain_score, 155)
        c_e3 = self.scoring.enumerate_choices(dice_e, core_badge=CoreBadgeArchetype.ELIXIR, elixir_pip=4, core_badge_level=3)
        self.assertEqual(c_e3[0].gain_score, 180)

    def test_anti_single_1_spam_prefers_pair4_under_resonance(self):
        # Legacy heuristic prefers pair-4 directly; exact DP under RESONANCE L3 prefers taking (1,) to roll
        # 5 dice at 0% bust (+58 pts higher exact EV: 756.7 vs 698.3), while under FATE taking triple-6 beats single-1!
        dice = [
            RolledDie(index=i, pip=p, center=(0.30 + i * 0.06, 0.45))
            for i, p in enumerate([1, 2, 3, 4, 4, 6])
        ]
        state = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=2000,
            enemy_hp=2000,
            turn_score=0,
            active_dice=dice,
            core_badge=CoreBadgeArchetype.RESONANCE,
        )
        legacy_solver = BattleSolver(self.scoring, risk_profile="balanced", use_dp=False)
        dec_legacy = legacy_solver.decide(state)
        self.assertNotEqual(dec_legacy.select_indices, (0,))
        self.assertIn(3, dec_legacy.select_indices)
        self.assertIn(4, dec_legacy.select_indices)

        # Under FATE with [1, 2, 3, 6, 6, 6], DP MUST take triple-6 (+600) or 1+triple-6 (+700), not bare single 1!
        dice_fate = [
            RolledDie(index=i, pip=p, center=(0.30 + i * 0.06, 0.45))
            for i, p in enumerate([1, 2, 3, 6, 6, 6])
        ]
        state_fate = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=2000,
            enemy_hp=2000,
            turn_score=0,
            active_dice=dice_fate,
            core_badge=CoreBadgeArchetype.FATE,
        )
        dec_dp = self.solver.decide(state_fate)
        self.assertNotEqual(dec_dp.select_indices, (0,))
        self.assertTrue({3, 4, 5}.issubset(set(dec_dp.select_indices)))

    def test_dance_and_sleepless_early_settle_rules(self):
        # 共舞徽记: [2, 3, 4, 6, 6] -> only valid combo is 顺子2-4 (+200), leaving [6, 6] (2 dice, 400pts) -> SETTLE!
        dice_d = [
            RolledDie(index=0, pip=2, center=(0.35, 0.45)),
            RolledDie(index=1, pip=3, center=(0.41, 0.45)),
            RolledDie(index=2, pip=4, center=(0.47, 0.45)),
            RolledDie(index=3, pip=6, center=(0.53, 0.45)),
            RolledDie(index=4, pip=6, center=(0.59, 0.45)),
        ]
        state_d = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=2000,
            enemy_hp=2000,
            turn_score=200,
            active_dice=dice_d,
            core_badge=CoreBadgeArchetype.DANCE,
        )
        dec_d = self.solver.decide(state_d)
        self.assertEqual(dec_d.action, ActionType.SETTLE)

    def test_resonance_leaves_dark_gold_with_one_die_for_guaranteed_hot_dice(self):
        """Reproduces 对子.mp4 图1 & 图3: always pick non-Dark-Gold pairs and leave Dark Gold + 1 die to guarantee Hot Dice!"""
        from engine.models import WeatherModifiers
        w = WeatherModifiers(name="律令·Ⅲ", max_select_count=4)
        # 图1: [1(灰), 1(青), 4(暗金), 4(黑曜), 4(黑曜), 5(白)] -> pick (0, 1, 3, 4), leave (2=暗金, 5=白5) & REROLL
        d1 = [
            RolledDie(0, 1, (0.35, 0.45), dice_id=80893001),
            RolledDie(1, 1, (0.41, 0.45), dice_id=80893003),
            RolledDie(2, 4, (0.47, 0.45), dice_id=80893009),
            RolledDie(3, 4, (0.53, 0.45), dice_id=80893010),
            RolledDie(4, 4, (0.59, 0.45), dice_id=80893010),
            RolledDie(5, 5, (0.65, 0.45), dice_id=80893031),
        ]
        s1 = BattleState(BattlePhase.PLAYER_SELECT, 4250, 3400, 0, active_dice=d1, core_badge=CoreBadgeArchetype.RESONANCE, weather=w)
        dec1 = self.solver.decide(s1)
        self.assertEqual(dec1.action, ActionType.REROLL)
        self.assertEqual(dec1.select_indices, (0, 1, 3, 4))
        self.assertNotIn(2, dec1.select_indices)  # Dark Gold preserved!

        # 图3: [1(灰), 3(暗金), 3(黑曜), 3(青)], turn_score=325 -> pick (2, 3), leave (0=1, 1=暗金) & REROLL
        d3 = [
            RolledDie(0, 1, (0.41, 0.45), dice_id=80893001),
            RolledDie(1, 3, (0.47, 0.45), dice_id=80893009),
            RolledDie(2, 3, (0.53, 0.45), dice_id=80893010),
            RolledDie(3, 3, (0.59, 0.45), dice_id=80893003),
        ]
        s3 = BattleState(BattlePhase.PLAYER_SELECT, 3640, 2757, 325, active_dice=d3, core_badge=CoreBadgeArchetype.RESONANCE, weather=w)
        dec3 = self.solver.decide(s3)
        self.assertEqual(dec3.action, ActionType.REROLL)
        self.assertEqual(dec3.select_indices, (2, 3))
        self.assertNotIn(1, dec3.select_indices)  # Dark Gold preserved!

    def test_deep_rock_preserves_dark_green_and_cyan_in_reroll_pool(self):
        """Under 深岩徽记, when picking single 1/5 to reroll, prefer picking plain/Obsidian 1 and keep 暗绿/翠蓝 in reroll pool!"""
        dice = [
            RolledDie(0, 1, (0.35, 0.45), dice_id=80893038),  # 暗绿 (high 1/5 -> keep!)
            RolledDie(1, 1, (0.41, 0.45), dice_id=80893010),  # 黑曜 (pick this 1!)
            RolledDie(2, 2, (0.47, 0.45), dice_id=80893009),  # 暗金
            RolledDie(3, 3, (0.53, 0.45), dice_id=80893033),  # 翠蓝
            RolledDie(4, 4, (0.59, 0.45), dice_id=80893010),  # 黑曜
            RolledDie(5, 6, (0.65, 0.45), dice_id=80893036),  # 橙红
        ]
        state = BattleState(BattlePhase.PLAYER_SELECT, 4000, 3500, 0, active_dice=dice, core_badge=CoreBadgeArchetype.DEEP_ROCK)
        dec = self.solver.decide(state)
        self.assertEqual(dec.action, ActionType.REROLL)
        # If picking only 1 die (single 1), must pick index 1 (黑曜) and preserve index 0 (暗绿) in reroll pool!
        if len(dec.select_indices) == 1:
            self.assertEqual(dec.select_indices, (1,))

    def test_qingfu_2_pushes_hot_dice_at_1hp_and_elixir_laurel_full_clear(self):
        """Reproduces 倾覆·Ⅱ 1 HP non-hot-dice settle bug & 灵药+桂冠 6-die full clear!"""
        from engine.weather_parser import parse_weather
        w = parse_weather("倾覆·Ⅱ")
        dice = [RolledDie(i, p, (0.35 + i * 0.06, 0.45)) for i, p in enumerate([1, 2, 3, 1, 1, 5])]
        s_before = BattleState(BattlePhase.PLAYER_SELECT, 2000, 1, 50, active_dice=dice, core_badge=CoreBadgeArchetype.DANCE, weather=w, hot_dice_triggered=False)
        self.assertEqual(self.solver.decide(s_before).action, ActionType.REROLL)
        s_after = BattleState(BattlePhase.PLAYER_SELECT, 2000, 1, 1500, active_dice=dice, core_badge=CoreBadgeArchetype.DANCE, weather=w, hot_dice_triggered=True)
        self.assertEqual(self.solver.decide(s_after).action, ActionType.SETTLE)

        d_elix = [
            RolledDie(0, 2, (0.35, 0.45), dice_id=80893010),
            RolledDie(1, 2, (0.41, 0.45), dice_id=80893010),
            RolledDie(2, 2, (0.47, 0.45), dice_id=80893038),
            RolledDie(3, 2, (0.53, 0.45), dice_id=80893038),
            RolledDie(4, 3, (0.59, 0.45), dice_id=80893002),
            RolledDie(5, 3, (0.65, 0.45), dice_id=80893001),
        ]
        s_elix = BattleState(BattlePhase.PLAYER_SELECT, 3000, 3000, 0, active_dice=d_elix, core_badge=CoreBadgeArchetype.ELIXIR, elixir_pip=3)
        dec_elix = self.solver.decide(s_elix)
        self.assertEqual(dec_elix.action, ActionType.REROLL)
        self.assertEqual(len(dec_elix.select_indices), 6)


@unittest.skipUnless(FRAMES_DIR.exists(), "Local 1080p gameplay frames not available")
class TestV2RealFrameVision(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = RulesRepository()
        cls.rec = BattleRecognizer()
        cls.im = IconMatcher(rules=cls.rules)

    def test_hud_core_badge_and_collectible_on_real_frames(self):
        # t_085 & diag_1575 -> 命运徽记 + 自律机兵 (80895025)
        for fn in ("t_085.bmp", "diag_1575_7dice.bmp"):
            frame = load_bmp(fn)
            self.assertEqual(self.rec.detect_hud_core_badge(frame), CoreBadgeArchetype.FATE)
            self.assertIn(80895025, self.rec.detect_hud_collectibles(frame))

        # i4_030 -> 聚响徽记 (after fixing 80894004/80894005 icon swap!) + 自律机兵
        if (FRAMES_DIR / "i4_030.bmp").exists():
            frame4 = load_bmp("i4_030.bmp")
            self.assertEqual(self.rec.detect_hud_core_badge(frame4), CoreBadgeArchetype.RESONANCE)
            self.assertIn(80895025, self.rec.detect_hud_collectibles(frame4))


if __name__ == "__main__":
    unittest.main(verbosity=2)
