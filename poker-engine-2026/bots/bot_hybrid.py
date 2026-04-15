"""Bot: Hybrid (TAG + Exploitative + Bayesian)

Win-rate maximizing strategy with recalibrated equity thresholds,
Bayesian opponent modeling, board texture awareness, and mixed strategies.
"""

from bots.base_bot import BasePokerBot
from bots.foundation.constants import RAISE, CALL, CHECK, FOLD, card_suit
from bots.foundation.board_texture import analyze_board_texture
from bots.foundation.bayesian_model import BayesianOpponentModel


class HybridBot(BasePokerBot):
    PLAY_THRESHOLD = 0.45
    STRONG_THRESHOLD = 0.55
    MONSTER_THRESHOLD = 0.70
    PREFLOP_OFFSET = 0.05
    WARMUP_HANDS = 20
    RECLASSIFY_INTERVAL = 25

    def __name__(self):
        return "HybridBot"

    def __init__(self, stream=True):
        super().__init__(stream)
        self._opponent_type = "balanced"
        self._last_classified = 0
        self._mode = "normal"
        self._bet_size_mult = 1.0
        self._investment_cap = 35
        self._bluff_mult = 1.0
        self._bayesian = BayesianOpponentModel()
        self._last_bayes_key = None
        self._passive_foldy = False
        self._last_discard_events = 0

    def _classify_opponent(self):
        opp = self.opponent
        if opp.hands_played < self.WARMUP_HANDS:
            return self._bayesian.get_dominant_archetype()
        if opp.check_raise_freq > 0.12:
            return "trapper"
        if opp.vpip > 0.85 and opp.aggression_factor > 2.0 and opp.fold_to_bet < 0.20:
            return "hyper_aggro"
        if opp.vpip > 0.80 and opp.aggression_factor > 2.0:
            return "shover"
        if opp.aggression_factor > 2.5 and opp.fold_to_bet < 0.15:
            return "maniac"
        if opp.fold_to_bet > 0.42:
            return "foldy"
        if opp.fold_to_bet < 0.25 and opp.aggression_factor < 0.8:
            return "station"
        if opp.vpip > 0.85 and opp.fold_to_bet < 0.15:
            return "station"
        if opp.aggression_factor > 1.5 and opp.vpip > 0.50:
            return "aggressive"
        return "balanced"

    def _should_mix(self, state, action_name, mix_rate):
        seed = hash((self._hand_number, state.street, state.pot_size,
                     tuple(state.my_cards), action_name))
        return (seed % 1000) < int(mix_rate * 1000)

    def _compute_mode(self):
        remaining = max(self.TOTAL_HANDS - self._hand_number, 1)
        lead_ratio = self.bankroll / remaining
        if lead_ratio > 0.5:
            return "protect", +0.04, +0.04, 0.60, 0.0, 15
        elif lead_ratio > 0.15:
            return "cautious", +0.02, +0.02, 0.80, 0.5, 25
        elif lead_ratio >= -0.3:
            return "normal", 0.0, 0.0, 1.0, 1.0, 35
        elif lead_ratio >= -1.0:
            return "catchup", -0.04, -0.04, 1.20, 1.0, 40
        else:
            return "desperation", -0.08, -0.06, 1.50, 1.0, 45

    def _get_blended_stats(self):
        bayes = self._bayesian.get_effective_stats()
        if self.opponent.hands_played < self.WARMUP_HANDS:
            return bayes
        hard = {
            "fold_to_bet": self.opponent.fold_to_bet,
            "aggression": self.opponent.aggression_factor,
            "vpip": self.opponent.vpip,
        }
        return {k: 0.7 * hard[k] + 0.3 * bayes[k] for k in hard}

    def decide_action(self, state, equity):
        if state.opp_last_action not in ("None", ""):
            key = (self._hand_number, state.street, state.pot_size, state.opp_last_action)
            if key != self._last_bayes_key:
                facing = state.my_bet > state.opp_bet
                after_check = self.opponent._last_was_check
                self._bayesian.update(state.opp_last_action, state.street, facing,
                                      after_check=after_check)
                self._last_bayes_key = key

        if self.discard_profile.has_data:
            dp = self.discard_profile
            dp_key = dp.events
            if not hasattr(self, '_last_discard_events') or dp_key != self._last_discard_events:
                self._bayesian.update_discard(dp.avg_discard_rank,
                                              dp.pair_discard_freq > 0.3)
                self._last_discard_events = dp_key

        hands = self.opponent.hands_played
        if hands >= self.WARMUP_HANDS:
            if hands - self._last_classified >= self.RECLASSIFY_INTERVAL:
                self._opponent_type = self._classify_opponent()
                self._last_classified = hands
        else:
            self._opponent_type = self._bayesian.get_dominant_archetype()

        mode_result = self._compute_mode()
        mode, play_adj, strong_adj = mode_result[0], mode_result[1], mode_result[2]
        self._bet_size_mult = mode_result[3]
        self._bluff_mult = mode_result[4]
        self._investment_cap = mode_result[5]
        self._mode = mode

        if self.opponent.hands_played < self.WARMUP_HANDS:
            self._investment_cap = min(self._investment_cap, 25)

        otype = self._opponent_type
        pot = state.pot_size
        bsm = self._bet_size_mult
        texture = analyze_board_texture(state.community_cards) if state.street >= 1 else None

        preflop_bump = self.PREFLOP_OFFSET if state.street == 0 else 0.0
        play_thresh = self.PLAY_THRESHOLD + preflop_bump + play_adj
        strong_thresh = self.STRONG_THRESHOLD + preflop_bump + strong_adj

        strong_size = 0.40
        bluff_freq = 0.0
        bluff_size = 0.35
        check_back_strong = 0.0
        monster_check = 0.0
        call_bonus = 0.0

        if otype == "trapper":
            check_back_strong = 0.35
            call_bonus = 0.0
        elif otype == "foldy":
            play_thresh = 0.35 + preflop_bump + play_adj
            bluff_freq = 0.25
            bluff_size = 0.30
            if self.opponent.aggression_factor < 0.6:
                self._passive_foldy = True
            else:
                self._passive_foldy = False
        elif otype == "station":
            play_thresh = 0.50 + preflop_bump + play_adj
            strong_thresh = 0.50 + preflop_bump + strong_adj
            strong_size = 0.75
            bluff_freq = 0.0
            call_bonus = 0.0
        elif otype == "aggressive":
            monster_check = 0.40
            call_bonus = 0.05
        elif otype == "hyper_aggro":
            play_thresh = 0.40 + preflop_bump + play_adj
            call_bonus = 0.15
            monster_check = 0.40
            bluff_freq = 0.0
            strong_size = 0.50
        elif otype == "maniac":
            play_thresh = 0.48 + preflop_bump + play_adj
            call_bonus = 0.10
            bluff_freq = 0.0
        elif otype == "shover":
            play_thresh = 0.58 + preflop_bump + play_adj
            strong_thresh = 0.62 + preflop_bump + strong_adj
            bluff_freq = 0.0
            call_bonus = 0.0
        elif otype == "balanced":
            bluff_freq = 0.15

        bluff_freq *= self._bluff_mult

        if texture is not None:
            play_thresh, strong_size, bluff_freq = self._apply_texture(
                texture, state, play_thresh, strong_size, bluff_freq
            )

        if state.blind_position == 0:
            if state.street == 0:
                sb_adj = -0.15 if self._mode in ("catchup", "desperation") else -0.12
                play_thresh += sb_adj
                strong_thresh += sb_adj
        else:
            if state.street == 0:
                call_bonus += 0.10
            else:
                play_thresh += 0.03
                strong_thresh += 0.02

        if state.street == 0 and state.blind_position == 0:
            pf_ftb = self.opponent.preflop_fold_to_raise
            if pf_ftb > 0.40 and otype not in ("trapper", "shover", "maniac"):
                steal_bonus = min((pf_ftb - 0.35) * 0.6, 0.30) * self._bluff_mult
                bluff_freq = max(bluff_freq, steal_bonus)
                if pf_ftb > 0.55:
                    play_thresh -= 0.03

        # Re-raise defense (post-flop only)
        if state.my_bet > 0 and state.continue_cost > 0 and state.street >= 1:
            play_thresh += 0.04
            strong_thresh += 0.04

        # Bet size reading
        if state.continue_cost > 0 and pot > 0:
            bet_ratio = state.continue_cost / pot
            if bet_ratio > 0.60:
                play_thresh += 0.02
                strong_thresh += 0.02

        if (state.blind_position == 0 and state.street == 0
                and state.continue_cost <= 1):
            limp_thresh = play_thresh - 0.08
            if equity > limp_thresh and equity <= play_thresh:
                return (CALL, 0)

        if state.my_bet > self._investment_cap and equity < self.MONSTER_THRESHOLD:
            if state.street == 3:
                return self._river_action(state, equity, otype, pot)
            if state.continue_cost == 0:
                return (CHECK, 0)
            cap_call_thresh = max(state.pot_odds + 0.03, 0.45)
            if equity >= cap_call_thresh:
                return (CALL, 0)
            return (FOLD, 0)

        if state.street == 3:
            return self._river_action(state, equity, otype, pot)

        if state.street == 2:
            bluff_freq *= 0.5

        # --- Monster hand ---
        if equity > self.MONSTER_THRESHOLD:
            if state.continue_cost == 0:
                if state.blind_position == 1 and state.street >= 1:
                    trap_rate = max(monster_check, 0.50)
                else:
                    trap_rate = monster_check if monster_check > 0 else 0.20
                if self._should_mix(state, "monster_trap", trap_rate):
                    return (CHECK, 0)
            size_seed = hash((self._hand_number, state.street, "monster_size"))
            size_pct = 0.45 + (size_seed % 21) * 0.01
            raise_amt = max(int(pot * size_pct * bsm), 8)
            return self._preflop_open_adjust(state, RAISE, raise_amt)

        # --- Strong hand ---
        if equity > strong_thresh:
            is_open = (state.continue_cost == 0
                       or (state.street == 0 and state.continue_cost <= 1))
            if is_open:
                if (state.blind_position == 0
                        and self._should_mix(state, "strong_slowplay", 0.20)):
                    return (CHECK, 0)
                if (check_back_strong > 0
                        and state.opp_last_action == "CHECK"
                        and self._mode in ("protect", "cautious", "normal")):
                    return (CHECK, 0)
                raise_amt = max(int(pot * strong_size * bsm), 6)
                return self._preflop_open_adjust(state, RAISE, raise_amt)

            if otype == "trapper":
                if equity >= 0.62:
                    return (CALL, 0)
                return (FOLD, 0)
            if otype == "station":
                if equity >= 0.62:
                    return (CALL, 0)
                return (FOLD, 0)
            if otype == "foldy" and getattr(self, '_passive_foldy', False):
                if state.opp_last_action == "RAISE" and equity < 0.65:
                    return (FOLD, 0)
            if self.opponent.aggression_factor < 0.8 and otype not in ("aggressive", "hyper_aggro", "maniac"):
                if equity >= 0.60:
                    return (CALL, 0)
                return (FOLD, 0)
            raise_amt = max(int(pot * strong_size * bsm), 6)
            return self._preflop_open_adjust(state, RAISE, raise_amt)

        # --- Playable hand ---
        if equity > play_thresh:
            is_open = (state.continue_cost == 0
                       or (state.street == 0 and state.continue_cost <= 1))
            if is_open:
                if state.street >= 1 and pot > 30 and self._mode == "protect":
                    return (CHECK, 0)
                if state.street == 2 and self._mode == "protect":
                    return (CHECK, 0)
                if (otype == "trapper" and state.street >= 1
                        and state.opp_last_action == "CHECK"):
                    return (CHECK, 0)
                raise_amt = max(int(pot * 0.35 * bsm), 4)
                return self._preflop_open_adjust(state, RAISE, raise_amt)
            if otype == "trapper":
                if equity >= 0.60:
                    return (CALL, 0)
                return (FOLD, 0)
            if otype == "station":
                if equity >= 0.55:
                    return (CALL, 0)
                return (FOLD, 0)
            if self.opponent.aggression_factor < 0.8 and otype not in ("aggressive", "hyper_aggro", "maniac"):
                if equity >= state.pot_odds + 0.10:
                    return (CALL, 0)
                return (FOLD, 0)
            if equity >= state.pot_odds + 0.05 - call_bonus:
                return (CALL, 0)
            return (FOLD, 0)

        # --- Weak hand ---
        if state.continue_cost == 0:
            if bluff_freq > 0 and self._mode in ("catchup", "desperation", "normal"):
                if self._should_mix(state, "bluff", bluff_freq):
                    if state.street == 0:
                        return (RAISE, max(state.min_raise, 2))
                    raise_amt = max(int(pot * bluff_size * bsm), 3)
                    return self._preflop_open_adjust(state, RAISE, raise_amt)
            return (CHECK, 0)

        if otype == "hyper_aggro":
            floor = max(state.pot_odds - 0.18, 0.28)
            if equity >= floor:
                return (CALL, 0)
            return (FOLD, 0)
        if call_bonus > 0 and equity >= state.pot_odds - call_bonus:
            return (CALL, 0)
        return (FOLD, 0)

    def _apply_texture(self, texture, state, play_thresh, strong_size, bluff_freq):
        my_suits = [card_suit(c) for c in state.my_cards]
        fs = texture["flush_suit"]
        if fs is not None and texture["flush_count"] >= 2:
            if fs in my_suits:
                play_thresh -= 0.05
                strong_size += 0.10
            else:
                play_thresh += 0.03
        if texture["paired_ranks"]:
            bluff_freq *= 0.5
        if fs is None and not texture["has_straight_draw"] and not texture["paired_ranks"]:
            bluff_freq *= 1.3
        return play_thresh, strong_size, bluff_freq

    def _preflop_open_adjust(self, state, action, raise_amt):
        if action == RAISE and state.street == 0 and state.continue_cost <= 1:
            raise_amt = max(raise_amt, 4)
        return (action, raise_amt)

    def _river_action(self, state, equity, otype, pot):
        bsm = self._bet_size_mult
        river_ftb = self.opponent.river_fold_to_bet

        if otype == "station":
            bet_thresh, bet_size = 0.55, 0.70
            call_thresh, big_call_thresh = 0.62, 0.70
            can_bluff = False
        elif otype == "foldy":
            bet_thresh, bet_size = 0.48, 0.35
            call_thresh, big_call_thresh = 0.58, 0.65
            can_bluff = True
        elif otype == "trapper":
            bet_thresh, bet_size = 0.55, 0.35
            call_thresh, big_call_thresh = 0.62, 0.70
            can_bluff = False
        elif otype in ("aggressive", "hyper_aggro", "maniac"):
            bet_thresh, bet_size = 0.55, 0.40
            call_thresh, big_call_thresh = 0.45, 0.52
            can_bluff = False
        else:
            bet_thresh, bet_size = 0.53, 0.35
            call_thresh, big_call_thresh = 0.50, 0.58
            can_bluff = river_ftb > 0.50

        if river_ftb > 0.55 and otype != "station":
            bet_thresh -= 0.03
        elif river_ftb < 0.20:
            bet_thresh += 0.03

        if state.continue_cost > 0 and self.opponent.aggression_factor < 0.8:
            call_thresh += 0.08
            big_call_thresh += 0.08

        if state.continue_cost > 0 and pot > 0:
            if state.continue_cost / pot > 0.60:
                call_thresh += 0.04
                big_call_thresh += 0.04

        if equity > self.MONSTER_THRESHOLD:
            if state.continue_cost == 0:
                size_seed = hash((self._hand_number, 3, "river_monster"))
                size_pct = 0.45 + (size_seed % 21) * 0.01
                if otype == "station":
                    size_pct += 0.15
                raise_amt = max(int(pot * size_pct * bsm), 8)
                return (RAISE, raise_amt)
            return (CALL, 0)

        if equity > bet_thresh:
            if state.continue_cost == 0:
                if self._mode == "protect" and equity < 0.62:
                    return (CHECK, 0)
                raise_amt = max(int(pot * bet_size * bsm), 4)
                return (RAISE, raise_amt)
            if equity >= call_thresh:
                return (CALL, 0)
            return (FOLD, 0)

        if equity > self.PLAY_THRESHOLD:
            if state.continue_cost == 0:
                return (CHECK, 0)
            thresh = big_call_thresh if (pot > 0 and state.continue_cost > int(pot * 0.40)) else call_thresh
            if equity >= thresh:
                return (CALL, 0)
            return (FOLD, 0)

        if state.continue_cost == 0:
            if (can_bluff and self._mode not in ("protect", "cautious") and pot >= 10):
                bluff_rate = min(river_ftb - 0.35, 0.35) if river_ftb > 0.35 else 0.0
                if otype == "foldy":
                    bluff_rate = max(bluff_rate, 0.25)
                if bluff_rate > 0 and self._should_mix(state, "river_bluff", bluff_rate):
                    raise_amt = max(int(pot * 0.30 * bsm), 4)
                    return (RAISE, raise_amt)
            return (CHECK, 0)
        return (FOLD, 0)
