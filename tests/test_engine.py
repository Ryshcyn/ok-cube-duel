"""Unit tests & Monte Carlo simulation for FateDice pure-logic engine (M2)."""
import random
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
)
from engine.rules_loader import RulesRepository
from engine.scoring import ScoringEngine


def make_dice(pips):
    return [RolledDie(index=i, pip=p, center=(0.3 + i * 0.08, 0.45)) for i, p in enumerate(pips)]


class TestScoringEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = RulesRepository()
        cls.scoring = ScoringEngine(cls.rules)

    def test_standard_combos(self):
        self.assertEqual(self.scoring.score_exact_subset((1,))[0], 100)
        self.assertEqual(self.scoring.score_exact_subset((5,))[0], 50)
        self.assertIsNone(self.scoring.score_exact_subset((2,)))
        self.assertEqual(self.scoring.score_exact_subset((1, 2, 3, 4, 5, 6))[0], 1500)
        self.assertEqual(self.scoring.score_exact_subset((1, 2, 3, 4, 5))[0], 500)
        self.assertEqual(self.scoring.score_exact_subset((2, 3, 4, 5, 6))[0], 750)
        self.assertEqual(self.scoring.score_exact_subset((2, 2, 4, 4, 6, 6))[0], 1000)
        self.assertEqual(self.scoring.score_exact_subset((1, 1, 1))[0], 1000)
        self.assertEqual(self.scoring.score_exact_subset((4, 4, 4, 4))[0], 800)
        self.assertEqual(self.scoring.score_exact_subset((1, 4, 4, 4, 5))[0], 550)

    def test_resonance_pairs_and_disabled_triples(self):
        # 聚响徽记: pairs score (+50 pure-pair L3 bonus), triples disabled
        res_pair = self.scoring.score_exact_subset((4, 4), CoreBadgeArchetype.RESONANCE)
        self.assertIsNotNone(res_pair)
        self.assertEqual(res_pair[0], 250)
        # Triple 4 cannot form exact subset under Resonance (3rd 4 is dead)
        self.assertIsNone(self.scoring.score_exact_subset((4, 4, 4), CoreBadgeArchetype.RESONANCE))

    def test_dance_three_straight_and_disabled_triples(self):
        # 共舞 L2+: 3-straight (2,3,4) = 200 * 1.20 = 240
        res_st = self.scoring.score_exact_subset((2, 3, 4), CoreBadgeArchetype.DANCE)
        self.assertIsNotNone(res_st)
        self.assertEqual(res_st[0], 240)
        self.assertIsNone(self.scoring.score_exact_subset((3, 3, 3), CoreBadgeArchetype.DANCE))

    def test_deep_rock_single_bonus(self):
        self.assertEqual(self.scoring.score_exact_subset((1,), CoreBadgeArchetype.DEEP_ROCK)[0], 150)
        self.assertEqual(self.scoring.score_exact_subset((5,), CoreBadgeArchetype.DEEP_ROCK)[0], 75)


class TestBattleSolver(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = RulesRepository()
        cls.scoring = ScoringEngine(cls.rules)
        cls.solver = BattleSolver(cls.scoring, risk_profile="balanced")

    def test_lethal_always_settles(self):
        state = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=1200,
            enemy_hp=400,
            turn_score=0,
            active_dice=make_dice([1, 2, 3, 4, 5, 6]),
        )
        decision = self.solver.decide(state)
        self.assertEqual(decision.action, ActionType.SETTLE)
        self.assertGreaterEqual(decision.expected_turn_score, 400)

    def test_hot_dice_rerolls_when_non_lethal(self):
        state = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=1800,
            enemy_hp=3400,
            turn_score=0,
            active_dice=make_dice([1, 2, 3, 4, 5, 6]),
        )
        decision = self.solver.decide(state)
        self.assertEqual(decision.action, ActionType.REROLL)
        self.assertEqual(len(decision.select_indices), 6)

    def test_one_die_left_high_score_settles(self):
        state = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=1800,
            enemy_hp=2000,
            turn_score=450,
            active_dice=make_dice([5, 2]),
        )
        decision = self.solver.decide(state)
        self.assertEqual(decision.action, ActionType.SETTLE)
        self.assertEqual(decision.select_indices, (0,))

    def test_bust_returns_wait(self):
        state = BattleState(
            phase=BattlePhase.PLAYER_SELECT,
            player_hp=1800,
            enemy_hp=1600,
            turn_score=200,
            active_dice=make_dice([2, 3, 4, 6]),
        )
        decision = self.solver.decide(state)
        self.assertEqual(decision.action, ActionType.WAIT)

    def test_monte_carlo_average_turn_score(self):
        rng = random.Random(42)
        total_score = 0
        turns = 500
        for _ in range(turns):
            rem = 6
            turn_score = 0
            while True:
                pips = [rng.randint(1, 6) for _ in range(rem)]
                state = BattleState(
                    phase=BattlePhase.PLAYER_SELECT,
                    player_hp=1800,
                    enemy_hp=2000,
                    turn_score=turn_score,
                    active_dice=make_dice(pips),
                )
                decision = self.solver.decide(state)
                if decision.action == ActionType.WAIT:
                    turn_score = 0
                    break
                turn_score = decision.expected_turn_score
                if decision.action == ActionType.SETTLE:
                    break
                rem = rem - len(decision.select_indices)
                if rem == 0:
                    rem = 6
            total_score += turn_score
        avg = total_score / turns
        # Standard Farkle EV with good play is ~450-650+ points/turn
        self.assertGreater(avg, 450.0, f"Expected avg turn score > 450, got {avg:.1f}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
