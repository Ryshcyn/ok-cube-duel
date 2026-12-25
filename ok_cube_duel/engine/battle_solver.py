"""Expected-value and risk-aware BattleSolver for FateDice (Farkle-style) combat."""
from typing import Dict, Optional, Tuple

from .models import (
    ActionType,
    BattleDecision,
    BattlePhase,
    BattleState,
    ComboChoice,
    CoreBadgeArchetype,
    WeatherModifiers,
)
from .scoring import ScoringEngine

# Exact Farkle bust probability P(bust | k fair 6-sided dice) for standard rules:
# k=1: 4/6 = 0.6667, k=2: 16/36 = 0.4444, k=3: 60/216 = 0.2778,
# k=4: 204/1296 = 0.1574, k=5: 600/7776 = 0.0772, k=6: 1080/46656 = 0.0231
STANDARD_BUST_PROB: Dict[int, float] = {
    1: 0.6667,
    2: 0.4444,
    3: 0.2778,
    4: 0.1574,
    5: 0.0772,
    6: 0.0231,
}

# Calibrated per-roll expected score gain (tighter k=4..5 margin prevents "single-1 spam" over real pairs/triples)
STANDARD_NEXT_ROLL_EV: Dict[int, float] = {
    1: 75.0,
    2: 130.0,
    3: 195.0,
    4: 270.0,
    5: 350.0,
    6: 560.0,
}

# Risk profile multipliers on continuation EV:
# <1.0 = more conservative (settle earlier), >1.0 = more aggressive (reroll more)
RISK_PROFILE_FACTOR: Dict[str, float] = {
    "conservative": 0.85,
    "balanced": 1.00,
    "aggressive": 1.18,
}

# Safety bank thresholds per risk profile when rolling 1 or 2 dice
SETTLE_FLOOR: Dict[str, int] = {
    "conservative": 250,
    "balanced": 350,
    "aggressive": 500,
}


class BattleSolver:
    """Decides which dice subset to select and whether to REROLL or SETTLE."""

    def __init__(self, scoring_engine: Optional[ScoringEngine] = None, risk_profile: str = "balanced"):
        self.scoring = scoring_engine or ScoringEngine()
        self.risk_profile = risk_profile if risk_profile in RISK_PROFILE_FACTOR else "balanced"

    def _bust_prob(self, k: int, core_badge: CoreBadgeArchetype) -> float:
        k = max(1, min(6, k))
        base = STANDARD_BUST_PROB[k]
        if core_badge == CoreBadgeArchetype.RESONANCE:
            # Pairs score -> significantly lower bust prob for k >= 2
            return max(0.01, base * (0.78 if k >= 2 else 1.0))
        if core_badge == CoreBadgeArchetype.DANCE:
            # 3-straights score, triples disabled -> k=2 is MUCH riskier than standard!
            if k == 2:
                return 0.52
            return max(0.01, base * (0.86 if k >= 3 else 1.0))
        return base

    def _next_ev(self, k: int, core_badge: CoreBadgeArchetype) -> float:
        k = max(1, min(6, k))
        base = STANDARD_NEXT_ROLL_EV[k]
        if core_badge == CoreBadgeArchetype.DEEP_ROCK:
            return base * 1.20
        if core_badge == CoreBadgeArchetype.RESONANCE:
            return base * 1.12
        if core_badge == CoreBadgeArchetype.DANCE:
            return base * (0.82 if k <= 2 else 1.12)
        return base

    def _settle_effective_score(self, projected_score: int, equipped_badge_ids: Tuple[int, ...]) -> Tuple[int, int, float]:
        """Compute (effective_settle_score, hot_dice_bonus, bust_keep_ratio) from equipped Collectibles."""
        bonus = 0
        hot_bonus = 0
        bust_keep = 0.0
        for b_id in equipped_badge_ids or ():
            b = self.scoring.rules.badges.get(b_id)
            if not b or not b.effect_spec:
                continue
            es = b.effect_spec
            if es.settle_low_threshold > 0 and projected_score < es.settle_low_threshold:
                bonus += es.settle_low_bonus
            if es.settle_high_threshold > 0 and projected_score > es.settle_high_threshold:
                bonus += int(round(projected_score * es.settle_high_mult))
            hot_bonus += es.hot_dice_bonus
            bust_keep = max(bust_keep, es.bust_keep_ratio)
        return projected_score + bonus, hot_bonus, bust_keep

    def evaluate_reroll_vs_settle(
        self,
        projected_score: int,
        remaining_dice: int,
        core_badge: CoreBadgeArchetype,
        enemy_hp: Optional[int] = None,
        player_hp: Optional[int] = None,
        weather: Optional[WeatherModifiers] = None,
        equipped_badge_ids: Tuple[int, ...] = (),
        hot_dice_triggered: bool = False,
    ) -> Tuple[ActionType, float, str]:
        """Compare settling `projected_score` now vs rerolling `remaining_dice`."""
        w = weather or WeatherModifiers()
        eff_settle, hot_bonus, bust_keep = self._settle_effective_score(projected_score, equipped_badge_ids)
        hot_kill_blocked = w.require_hot_dice_to_kill and (not hot_dice_triggered)

        # 1. Lethal strike always settles immediately (unless 倾覆·Ⅱ requires Hot Dice first!)
        if (
            not hot_kill_blocked
            and enemy_hp is not None
            and enemy_hp > 0
            and eff_settle >= enemy_hp
            and projected_score >= w.min_settle_score
        ):
            return (
                ActionType.SETTLE,
                float(eff_settle),
                f"斩杀结算 ({eff_settle} >= 敌方HP {enemy_hp})",
            )

        # 1b. 倾覆·Ⅱ (需连击斩杀): when enemy is already at/below lethal range (e.g. 1 HP) and Hot Dice
        # has NOT been triggered this turn, settling deals 0 kill progress -> MUST keep rerolling for Hot Dice!
        if hot_kill_blocked and enemy_hp is not None and enemy_hp > 0 and eff_settle >= enemy_hp:
            if remaining_dice == 0:
                return (
                    ActionType.REROLL,
                    float(eff_settle + 1200.0),
                    f"倾覆·Ⅱ 触发全消连击解锁斩杀！(当前{projected_score}, 敌方HP {enemy_hp})",
                )
            # Strongly favor pushing toward 0 remaining dice (Hot Dice) instead of settling at 1 HP
            push_ev = float(eff_settle + 420.0 - remaining_dice * 45.0)
            return (
                ActionType.REROLL,
                push_ev,
                f"倾覆·Ⅱ 未连击无法斩杀(敌方HP {enemy_hp})，继续重投冲全消连击 (剩{remaining_dice}骰)",
            )

        # 1c. 律令·Ⅶ (单次伤害封顶): stop risking bust once turn score is already huge
        if w.damage_cap_active and eff_settle >= 1600 and remaining_dice >= 1 and projected_score >= w.min_settle_score:
            return (ActionType.SETTLE, float(eff_settle), f"律令·Ⅶ 单次伤害封顶，高分稳健结算 ({eff_settle})")

        # 2. Hot Dice (all dice scored -> fresh roll!)
        if remaining_dice == 0:
            p_bust = self._bust_prob(6, core_badge)
            next_ev = self._next_ev(6, core_badge)
            hot_total = projected_score + hot_bonus
            ev_reroll = (1.0 - p_bust) * (hot_total + next_ev) + p_bust * (hot_total * bust_keep)
            if w.reroll_halve_risk:
                ev_reroll = (1.0 - p_bust) * (hot_total * 0.85 + next_ev)
            if eff_settle >= 2200 and self.risk_profile == "conservative":
                return (ActionType.SETTLE, float(eff_settle), f"保守模式高分止盈 ({eff_settle})")
            return (ActionType.REROLL, ev_reroll, f"全消连击重投 (当前{projected_score}, 期望{ev_reroll:.0f})")

        # 3. Standard EV comparison for remaining_dice >= 1
        p_bust = self._bust_prob(remaining_dice, core_badge)
        next_ev = self._next_ev(remaining_dice, core_badge)
        risk_mult = RISK_PROFILE_FACTOR[self.risk_profile]

        # Weather risk adjustments
        if w.high_bust_penalty:
            risk_mult *= 0.72
        if w.reroll_halve_risk:
            risk_mult *= 0.75
        if w.select_self_damage:
            risk_mult *= 0.80

        if player_hp is not None and enemy_hp is not None and player_hp <= 450 and enemy_hp > player_hp + 400:
            risk_mult *= 1.15

        carry_score = projected_score * 0.85 if w.reroll_halve_risk else float(projected_score)
        bust_cost = 500.0 * p_bust if w.high_bust_penalty else 0.0
        bust_salvage = p_bust * (projected_score * bust_keep)
        ev_reroll = (1.0 - p_bust) * (carry_score + next_ev * risk_mult) + bust_salvage - bust_cost
        ev_settle = 0.0 if projected_score < w.min_settle_score else float(eff_settle)

        if ev_settle <= 0.0:
            reason = (
                f"未达最低结算分({projected_score} < {w.min_settle_score})，必须继续重投"
                if w.min_settle_score > 0
                else "得分为0，继续重投"
            )
            return (ActionType.REROLL, ev_reroll, reason)

        if remaining_dice == 1 and eff_settle >= max(SETTLE_FLOOR[self.risk_profile], w.min_settle_score):
            return (ActionType.SETTLE, ev_settle, f"剩1骰高空掷风险，止盈结算 ({eff_settle})")

        if ev_reroll > ev_settle:
            return (
                ActionType.REROLL,
                ev_reroll,
                f"剩{remaining_dice}骰重投期望更高 ({ev_reroll:.0f} > 结算{eff_settle})",
            )
        return (
            ActionType.SETTLE,
            ev_settle,
            f"剩{remaining_dice}骰结算更优 ({eff_settle} >= 重投期望{ev_reroll:.0f})",
        )

    def decide(self, state: BattleState) -> BattleDecision:
        if state.phase == BattlePhase.PLAYER_ROLL:
            return BattleDecision(action=ActionType.ROLL, reason="我方回合初始投掷")

        if state.phase != BattlePhase.PLAYER_SELECT:
            return BattleDecision(action=ActionType.WAIT, reason=f"非操作阶段: {state.phase.value}")

        w = state.weather or WeatherModifiers()
        choices = self.scoring.enumerate_choices(
            state.active_dice,
            core_badge=state.core_badge,
            elixir_pip=state.elixir_pip,
            weather=w,
            equipped_badge_ids=state.equipped_badge_ids,
            blazing_state=state.blazing_state,
            benefit_marks=state.benefit_marks,
            player_hp=state.player_hp,
        )
        if not choices:
            return BattleDecision(action=ActionType.WAIT, reason="当前无合法得分组合（等待空掷判定）")

        best_decision: Optional[BattleDecision] = None
        best_value = -1e9

        # Anti-"single-1 spam": outside 深岩徽记, if a clean multi-die combo exists (pair/triple/straight),
        # penalize bare single-die 单1/单5 picks so we bank real combos instead of gambling on 1 extra die!
        min_strong_gain = 100 if state.core_badge == CoreBadgeArchetype.RESONANCE else 200
        has_clean_strong_combo = any(
            len(c.die_indices) >= 2
            and c.gain_score >= min_strong_gain
            and not any(state.active_dice[i].debuffed or (state.active_dice[i].pip in w.penalized_pips) for i in c.die_indices)
            for c in choices
        )

        for choice in choices:
            projected = state.turn_score + choice.gain_score
            picked_set = set(choice.die_indices)
            rem_dice = [d for d in state.active_dice if d.index not in picked_set]
            rem_ids = [d.dice_id for d in rem_dice if d.dice_id]
            dark_gold_active_in_rem = (not state.hot_dice_triggered) and (80893009 in rem_ids)

            # Special-die 1-die zero-bust guarantee:
            # 钻石方块·一 (80893027, benefit_marks>=2) or 深黄方块 (80893035, pip in 1/5) -> safe 1-die reroll!
            safe_one_die = (
                choice.remaining_dice == 1
                and (
                    (80893027 in rem_ids and state.benefit_marks >= 2)
                    or any(d.dice_id == 80893035 and d.pip in (1, 5) for d in rem_dice)
                )
            )
            # 聚响徽记 + 暗金方块 (80893009, before Hot Dice):
            # Leaving Dark Gold + 1 other die (remaining_dice == 2) GUARANTEES a pair -> 0% bust + 100% Hot Dice!
            guaranteed_dg_hot_dice = (
                state.core_badge == CoreBadgeArchetype.RESONANCE
                and choice.remaining_dice == 2
                and dark_gold_active_in_rem
            )
            # Leaving Dark Gold + >=2 other dice (remaining_dice >= 3) under RESONANCE -> 0% bust (guaranteed pair)!
            guaranteed_dg_no_bust = (
                state.core_badge == CoreBadgeArchetype.RESONANCE
                and choice.remaining_dice >= 3
                and dark_gold_active_in_rem
            )
            # 聚响徽记 + >=2 黑曜方块 left at remaining_dice == 2 -> ~50%+ direct pair Hot Dice, very low bust!
            obsidian_pair_two_dice = (
                state.core_badge == CoreBadgeArchetype.RESONANCE
                and choice.remaining_dice == 2
                and rem_ids.count(80893010) >= 2
            )

            eff_remaining = 3 if safe_one_die else choice.remaining_dice

            action, value, reason = self.evaluate_reroll_vs_settle(
                projected_score=projected,
                remaining_dice=eff_remaining,
                core_badge=state.core_badge,
                enemy_hp=state.enemy_hp,
                player_hp=state.player_hp,
                weather=w,
                equipped_badge_ids=state.equipped_badge_ids,
                hot_dice_triggered=state.hot_dice_triggered,
            )
            is_lethal = (
                (not (w.require_hot_dice_to_kill and not state.hot_dice_triggered))
                and state.enemy_hp is not None
                and state.enemy_hp > 0
                and projected >= state.enemy_hp
                and projected >= w.min_settle_score
            )
            if guaranteed_dg_hot_dice and not is_lethal:
                # 0% bust + guaranteed pair (~250 with L3) + guaranteed 6-dice Hot Dice (~550)
                dg_ev = float(projected + 250 + 550 * RISK_PROFILE_FACTOR[self.risk_profile])
                if w.reroll_halve_risk:
                    dg_ev = float(projected * 0.85 + 250 + 400)
                action = ActionType.REROLL
                value = dg_ev
                reason = f"留暗金+1骰必出对子触发全消连击 (当前{projected}, 期望{dg_ev:.0f})"
            elif guaranteed_dg_no_bust and not is_lethal:
                # 0% bust because Dark Gold guarantees at least 1 pair
                next_ev = self._next_ev(choice.remaining_dice, state.core_badge) * RISK_PROFILE_FACTOR[self.risk_profile]
                dg_ev = float((projected * 0.85 if w.reroll_halve_risk else projected) + next_ev)
                if dg_ev > value:
                    action = ActionType.REROLL
                    value = dg_ev
                    reason = f"留暗金剩{choice.remaining_dice}骰保底出对重投 (当前{projected}, 期望{dg_ev:.0f})"
            elif obsidian_pair_two_dice and not is_lethal and not w.high_bust_penalty:
                # 2 Obsidian dice: ~50% direct pair Hot Dice + 1/5 fallback -> bust ~0.16, strong Hot Dice upside
                obs_ev = 0.84 * (projected + 340.0 * RISK_PROFILE_FACTOR[self.risk_profile])
                if obs_ev > float(projected):
                    action = ActionType.REROLL
                    value = obs_ev
                    reason = f"留双黑曜剩2骰高概率出对连击 (期望{obs_ev:.0f} > 结算{projected})"
            elif safe_one_die and action == ActionType.SETTLE and not is_lethal:
                action = ActionType.REROLL
                value = float(projected + 180)
                reason = f"剩1骰必出计分点(钻石/深黄保底)，安全重投连击 (当前{projected})"

            # Per-badge tactical settle refinements:
            if state.core_badge == CoreBadgeArchetype.SLEEPLESS and state.benefit_marks < 2:
                if action == ActionType.REROLL and choice.remaining_dice <= 2 and projected >= 250 and not safe_one_die:
                    action = ActionType.SETTLE
                    value = float(projected)
                    reason = f"不夜前期稳健结算叠收益标记 ({projected})"
            if state.core_badge == CoreBadgeArchetype.RESONANCE and choice.remaining_dice == 2 and projected >= 550:
                if 80893009 not in rem_ids and rem_ids.count(80893010) < 2 and action == ActionType.REROLL:
                    action = ActionType.SETTLE
                    value = float(projected)
                    reason = f"聚响剩2普通骰高分落袋 ({projected})"
            if state.core_badge == CoreBadgeArchetype.DANCE and choice.remaining_dice == 2 and projected >= 300:
                if rem_ids.count(80893015) < 2 and rem_ids.count(80893017) < 2 and 80893036 not in rem_ids and action == ActionType.REROLL:
                    action = ActionType.SETTLE
                    value = float(projected)
                    reason = f"共舞剩2骰高空掷风险，提前止盈 ({projected})"

            # Self-damage penalties from 焚燃·Ⅷ (pick 1 -> -300 HP) & 倾覆·Ⅶ (pick even -> -444 HP)
            penalty = 0.0
            picked_n = len(choice.die_indices)
            if w.avoid_select_one and picked_n == 1:
                penalty += 260.0
            if w.avoid_even_select and picked_n % 2 == 0:
                penalty += 380.0
            if w.avoid_pair_triple_damage and any(
                lbl.startswith(("对子", "三对", "3个", "4个", "5个", "6个")) for lbl in choice.combo_labels
            ):
                penalty += 180.0
            # Avoid picking enemy-debuffed (purple aura / 衡平·X penalized) dice when clean high-value combos exist
            if any(state.active_dice[i].debuffed or (state.active_dice[i].pip in w.penalized_pips) for i in choice.die_indices):
                penalty += 90.0
            # Anti-"single-1 spam": don't throw away a clean >=200pt pair/triple/straight just to pick bare 单1/单5
            if (
                has_clean_strong_combo
                and state.core_badge != CoreBadgeArchetype.DEEP_ROCK
                and picked_n == 1
                and choice.gain_score <= 110
                and choice.remaining_dice > 0
            ):
                penalty += 120.0

            # Weather: prefer Hot Dice (未触发连击降低结算 / 丰饶·X)
            hot_bonus = 0.0
            if w.prefer_hot_dice and choice.remaining_dice == 0:
                hot_bonus += 160.0
            # Weather: reduced-score turns (律令·Ⅺ odd turns / 丰饶·XII first 2 turns) -> favor safer bank
            if (w.odd_turn_penalty and state.turn_number % 2 == 1) or (w.early_turns_penalty and state.turn_number <= 2):
                if action == ActionType.REROLL and choice.remaining_dice in (1, 2) and projected >= 250:
                    action = ActionType.SETTLE
                    reason = f"减益回合保守止盈 ({projected})"

            # Strategic reroll-pool preservation bonuses for special dice left unselected
            reroll_synergy = 0.0
            if action == ActionType.REROLL and choice.remaining_dice >= 1:
                if choice.remaining_dice >= 2 and dark_gold_active_in_rem:  # 暗金方块: 重投复制随机点数
                    reroll_synergy += 180.0 if state.core_badge == CoreBadgeArchetype.RESONANCE else 95.0
                # Standard-triple badges (深岩/命运/灵药/热焰/不夜): leaving 暗金 + 2x 黑曜 (3 dice)
                # gives very high 3-of-a-kind Hot Dice probability (50% Obsidian match + Dark Gold copy)!
                if (
                    state.core_badge not in (CoreBadgeArchetype.RESONANCE, CoreBadgeArchetype.DANCE)
                    and choice.remaining_dice == 3
                    and dark_gold_active_in_rem
                    and rem_ids.count(80893010) >= 2
                ):
                    reroll_synergy += 160.0
                if choice.remaining_dice >= 2 and 80893014 in rem_ids:  # 星痕方块: 1点万能
                    reroll_synergy += 60.0
                if 80893038 in rem_ids:  # 暗绿方块: 高1/5率降低空掷风险 (深岩流核心留骰!)
                    w_dg = 85.0 if state.core_badge == CoreBadgeArchetype.DEEP_ROCK else 40.0
                    reroll_synergy += w_dg * rem_ids.count(80893038)
                if 80893033 in rem_ids and state.core_badge == CoreBadgeArchetype.DEEP_ROCK:  # 翠蓝方块: 高奇数(1/3/5)
                    reroll_synergy += 55.0 * rem_ids.count(80893033)
                # Turn 2 burst window under 律令·Ⅺ (odd turns penalized) + 气泡陷阱 (80895027, first 2 turns +10%)
                if w.odd_turn_penalty and state.turn_number == 2 and 80895027 in (state.equipped_badge_ids or ()):
                    reroll_synergy += 65.0
                if any(d.dice_id == 80893035 and d.pip in (1, 5) for d in rem_dice):  # 深黄方块锁1/5
                    reroll_synergy += 70.0
                if state.core_badge == CoreBadgeArchetype.RESONANCE and rem_ids.count(80893010) >= 2:  # 双黑曜50%同点
                    reroll_synergy += 95.0
                if state.core_badge == CoreBadgeArchetype.DANCE and (rem_ids.count(80893015) >= 2 or rem_ids.count(80893017) >= 2):
                    reroll_synergy += 80.0  # 双紫晶相邻/不同点
                if state.core_badge == CoreBadgeArchetype.ELIXIR and state.elixir_pip is not None and 80893002 in rem_ids:
                    reroll_synergy += 85.0  # 桂冠必出灵药点
                if state.core_badge == CoreBadgeArchetype.DANCE and 80893036 in rem_ids:  # 橙红必不同点
                    reroll_synergy += 25.0

            # Tie-breaker: prefer higher immediate gain and fewer remaining dice
            tie_score = (value - penalty + hot_bonus + reroll_synergy) + choice.gain_score * 1e-4 - choice.remaining_dice * 1e-3
            if tie_score > best_value:
                best_value = tie_score
                labels = "+".join(choice.combo_labels)
                best_decision = BattleDecision(
                    action=action,
                    select_indices=choice.die_indices,
                    expected_turn_score=projected,
                    reason=f"选[{labels}](+{choice.gain_score}) -> {reason}",
                )

        assert best_decision is not None
        return best_decision
