"""Offline 1080p pip recognition regression test against extracted gameplay keyframes (M3)."""
import struct
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ok_cube_duel.engine.battle_solver import BattleSolver
from ok_cube_duel.engine.models import ActionType, BattlePhase, BattleState
from ok_cube_duel.vision.battle_recognizer import BattleRecognizer

FRAMES_DIR = Path(
    r"C:\Users\sme-g\.gemini\antigravity\brain\f0086e9b-b5e9-4b73-8ac1-ab077c01bed4\scratch\frames_1080p"
)


def load_1080p_bgr(name: str) -> np.ndarray:
    raw = (FRAMES_DIR / name.replace(".png", ".bmp")).read_bytes()
    offset = struct.unpack_from("<I", raw, 10)[0]
    w, h = struct.unpack_from("<ii", raw, 18)
    abs_h = abs(h)
    row_stride = ((w * 3 + 3) // 4) * 4
    arr = np.frombuffer(raw, dtype=np.uint8, offset=offset, count=abs_h * row_stride)
    arr = arr.reshape(abs_h, row_stride)[:, : w * 3].reshape(abs_h, w, 3)
    return arr[::-1].copy() if h > 0 else arr.copy()


@unittest.skipUnless(FRAMES_DIR.exists(), "Local 1080p gameplay frames not available")
class TestOfflinePipRecognition(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rec = BattleRecognizer(pip_threshold=0.72)

    def test_all_6_pip_templates_loaded(self):
        for p in range(1, 7):
            self.assertIn(p, self.rec._pip_templates)
            self.assertGreaterEqual(len(self.rec._pip_templates[p]), 1)

    def test_1080p_keyframes_exact_pip_sequence(self):
        cases = [
            ("t_085.png", [1, 2, 5, 5, 5, 6], [0, 3, 4]),
            ("t_115.png", [1, 2, 4, 4, 4, 5], [0, 2, 3, 4, 5]),
            ("t_155.png", [3, 5], [1]),
            ("t_185.png", [3, 3, 4, 4, 6, 6], []),
            ("t_195.png", [2, 2, 5, 5, 5, 6], [0, 1]),
            ("t_305.png", [1, 2, 3, 4, 4, 4], [0, 3, 4, 5]),
            ("t_425.png", [2, 2, 2, 3, 3, 5], [0, 1, 2, 5]),
            ("t_045.png", [], []),
        ]
        for fname, expected_pips, expected_sel in cases:
            with self.subTest(frame=fname):
                frame = load_1080p_bgr(fname)
                dice = self.rec.detect_pips_from_frame(frame)
                got_pips = [d.pip for d in dice]
                got_sel = [d.index for d in dice if d.selected]
                print(f"  {fname}: pips={got_pips} sel={got_sel}")
                self.assertEqual(got_pips, expected_pips)
                self.assertEqual(got_sel, expected_sel)

    def test_7_dice_1575_diagnostic_frame_lethal(self):
        bmp_path = FRAMES_DIR / "diag_1575_7dice.bmp"
        if not bmp_path.exists():
            self.skipTest("diag_1575_7dice.bmp not present")
        frame = load_1080p_bgr("diag_1575_7dice.bmp")
        dice = self.rec.detect_pips_from_frame(frame)
        self.assertEqual([d.pip for d in dice], [2, 2, 3, 3, 3, 4, 6])
        solver = BattleSolver()
        state = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=1800,
            enemy_hp=1600,
            turn_score=1575,
            active_dice=dice,
        )
        decision = solver.decide(state)
        self.assertEqual(decision.action, ActionType.SETTLE)
        self.assertEqual(decision.select_indices, (2, 3, 4))
        self.assertEqual(decision.expected_turn_score, 1875)


if __name__ == "__main__":
    unittest.main(verbosity=2)
