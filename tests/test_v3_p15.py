"""V3 P1.5 tests: Dedicated 0-9 DigitRecognizer (3 vs 5 accuracy), lean OCR pipeline, and 2-frame debounce."""
import struct
import sys
import types
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ok_cube_duel"))
sys.path.insert(0, str(ROOT / "tests"))

import test_tasks_integration  # installs fake ok module

from CubeDuelBattleTask import CubeDuelBattleTask
from engine.models import BattlePhase, BattleState, CoreBadgeArchetype, RolledDie
from vision.digit_recognizer import DigitRecognizer
from vision.regions import BattleRegions

FRAMES_DIR = Path(
    r"C:\Users\sme-g\.gemini\antigravity\brain\f0086e9b-b5e9-4b73-8ac1-ab077c01bed4\scratch\frames_1080p"
)


def _k(rect):
    return (round(rect[0], 2), round(rect[1], 2), round(rect[2], 2), round(rect[3], 2))


def _load_bmp(name: str) -> np.ndarray:
    raw = (FRAMES_DIR / name).read_bytes()
    off = struct.unpack_from("<I", raw, 10)[0]
    w, h = struct.unpack_from("<ii", raw, 18)
    s = ((w * 3 + 3) // 4) * 4
    arr = np.frombuffer(raw, dtype=np.uint8, offset=off, count=abs(h) * s).reshape(abs(h), s)[:, : w * 3].reshape(abs(h), w, 3)
    return arr[::-1].copy() if h > 0 else arr.copy()


class TestV3P15DigitAndPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dr = DigitRecognizer()

    def test_all_10_real_digit_templates_recognized_100pct(self):
        self.assertTrue(self.dr.loaded)
        tmpl_dir = ROOT / "ok_cube_duel" / "assets" / "templates" / "digits"
        for d in range(10):
            arr_bgr = np.asarray(Image.open(tmpl_dir / f"digit_{d}.png").convert("RGB"))[:, :, ::-1]
            val, conf = self.dr.read_int_from_patch(arr_bgr, min_conf=0.45)
            self.assertEqual(val, d, f"Digit {d} misread as {val} (conf={conf:.3f})")
            self.assertGreater(conf, 0.75)

    def test_battle_preview_reads_3283_and_0(self):
        preview = ROOT / "docs" / "images" / "battle-preview.jpg"
        if not preview.exists():
            self.skipTest("battle-preview.jpg not present")
        bgr = np.asarray(Image.open(preview).convert("RGB"))[:, :, ::-1]
        score, _ = self.dr.read_int(bgr, BattleRegions.TURN_SCORE_VALUE)
        php, _ = self.dr.read_int(bgr, BattleRegions.PLAYER_HP, ignore_left_icon=True)
        self.assertEqual(score, 0)
        self.assertEqual(php, 3283)

    @unittest.skipUnless(FRAMES_DIR.exists(), "Local 1080p frames not available")
    def test_real_1080p_frames_exact_score_and_hp_zero_3_5_error(self):
        expected = [
            ("t_085.bmp", 200, 1800, 1600),
            ("t_115.bmp", 550, 1525, 1600),
            ("t_155.bmp", 350, 1175, 900),
            ("t_185.bmp", 0, 1175, 400),
            ("t_195.bmp", 1000, 1175, 400),
            ("t_305.bmp", 550, 1800, 1600),
            ("t_425.bmp", 275, 1050, 2900),
            ("diag_1575_7dice.bmp", 1575, 1800, 1600),
            ("i4_030.bmp", 0, 2050, 2350),
        ]
        for fn, exp_score, exp_php, exp_ehp in expected:
            if not (FRAMES_DIR / fn).exists():
                continue
            with self.subTest(frame=fn):
                bgr = _load_bmp(fn)
                sc, _ = self.dr.read_int(bgr, BattleRegions.TURN_SCORE_VALUE)
                php, _ = self.dr.read_int(bgr, BattleRegions.PLAYER_HP, ignore_left_icon=True)
                ehp, _ = self.dr.read_int(bgr, BattleRegions.ENEMY_HP, ignore_left_icon=True)
                self.assertEqual(sc, exp_score)
                self.assertEqual(php, exp_php)
                self.assertEqual(ehp, exp_ehp)

    def test_lean_pipeline_ocr_count_under_10(self):
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)
        task._in_battle = True
        task._weather_inspected = True
        task._hud_inspected = True
        task._hud_core_badge_confirmed = True
        task._ocr_map = {
            _k(BattleRegions.SELECT_PROMPT): "选择需要计分的方块",
            _k(BattleRegions.SPEED_BTN): "2.0X",
            _k(BattleRegions.PLAYER_HP): "1800",
            _k(BattleRegions.ENEMY_HP): "1600",
            _k(BattleRegions.TURN_SCORE_VALUE): "0",
        }
        ocr_calls = [0]
        orig_ocr = task.ocr

        def counting_ocr(x1, y1, x2, y2):
            ocr_calls[0] += 1
            return orig_ocr(x1, y1, x2, y2)

        task.ocr = counting_ocr
        phase = task._recognizer.detect_phase(task)
        self.assertEqual(phase, BattlePhase.PLAYER_SELECT)
        self.assertLessEqual(ocr_calls[0], 4)
        # Reusing phase in read_battle_state should keep total OCR <= 10 (even without DigitRecognizer frame!)
        task._recognizer.read_battle_state(task, phase=phase)
        self.assertLessEqual(ocr_calls[0], 10)

    def test_two_frame_board_debounce_on_real_frame(self):
        task = CubeDuelBattleTask()
        task.config = dict(task.default_config)
        task._in_battle = True
        task._weather_inspected = True
        task._hud_inspected = True
        task._hud_core_badge_confirmed = True
        task.frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._ocr_map = {
            _k(BattleRegions.SELECT_PROMPT): "选择需要计分的方块",
            _k(BattleRegions.SPEED_BTN): "2.0X",
            _k(BattleRegions.TURN_SCORE_VALUE): "1500",
        }
        fake_dice = [RolledDie(i, i + 1, (0.35 + i * 0.05, 0.45)) for i in range(6)]
        task._recognizer.read_battle_state = lambda t, **kw: BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=2000,
            enemy_hp=400,
            turn_score=0,
            active_dice=fake_dice,
            is_speed_2x=True,
        )
        # Frame 1: debounced -> NO dice clicked yet!
        task.run()
        self.assertEqual(task.clicks, [])
        # Frame 2 (identical pips): confirmed -> clicks 6 dice + settle!
        task.run()
        self.assertEqual(len(task.clicks), 7)


if __name__ == "__main__":
    unittest.main(verbosity=2)
