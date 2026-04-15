"""Local testing: CFR-based strategy with Nash equilibrium baseline."""

from bots.base_bot import BasePokerBot
from bots.foundation.constants import RAISE, CALL, CHECK, FOLD
from bots.foundation.cfr_lookup import (
    load_strategy, get_cfr_action, A_FOLD, A_CHECK_CALL, A_RAISE_HALF, A_ALL_IN,
    ACTION_CHARS
)
from bots.foundation.equity import compute_equity_exact, preflop_equity, build_weight_fn
from bots.foundation.precompute import get_seven_table, _B

# Map concrete engine actions to CFR history chars
_ENGINE_TO_CHAR = {
    'FOLD': 'f', 'CHECK': 'c', 'CALL': 'c',
    'RAISE': 'r',  # Default; overridden for all-in
    'None': '', '': ''
}


class CFRBot(BasePokerBot):
    """Near-Nash equilibrium bot using precomputed CFR strategy."""

    NUM_BUCKETS = 30

    def __name__(self):
        return "CFRBot"

    def __init__(self, stream=True):
        super().__init__(stream)
        self._strategy = load_strategy()
        self._betting_history = ""
        self._current_street = -1
        self._last_hand = -1
        self._tbl = None
        self._B = _B

    def _ensure_table(self):
        if self._tbl is None:
            self._tbl = get_seven_table()

    def act(self, observation, reward, terminated, truncated, info):
        """Override act to track betting history before delegating to base."""
        try:
            if reward != 0:
                self.bankroll += int(reward)

            from bots.foundation.game_state import GameState
            state = GameState.from_observation(observation, info)

            # Track new hands: reset history
            hand_num = info.get("hand_number", 0)
            if hand_num != self._last_hand:
                self._last_hand = hand_num
                self._hand_number = hand_num
                self._betting_history = ""
                self._current_street = 0
                self.opponent.new_hand()
                self._acted_this_hand = False

            # Track street changes
            if state.street > self._current_street:
                if self._current_street >= 0:
                    self._betting_history += "/"
                self._current_street = state.street

            # Track opponent's action in history
            opp_action = state.opp_last_action
            if opp_action not in ("None", ""):
                # Update opponent model
                facing_bet = state.my_bet > state.opp_bet
                raise_amt = state.opp_bet if opp_action == "RAISE" else 0
                self.opponent.observe_action(
                    opp_action, state.street, facing_bet,
                    raise_amount=raise_amt, pot_size=state.pot_size
                )
                # Detect all-in raises
                if opp_action == "RAISE" and state.opp_bet >= 95:
                    self._betting_history += "a"
                elif opp_action == "RAISE":
                    self._betting_history += "r"
                else:
                    self._betting_history += _ENGINE_TO_CHAR.get(opp_action, "")

            # Track opponent discard patterns
            if len(state.opp_discarded) == 3:
                self.discard_profile.observe(state.opp_discarded)

            # Nurse the lead
            remaining = max(self.TOTAL_HANDS - self._hand_number, 1)
            if self.bankroll > remaining * self.NURSE_MULTIPLIER:
                if state.is_discard_phase:
                    from bots.foundation.constants import DISCARD
                    return (DISCARD, 0, 0, 1)
                if state.valid_actions[FOLD]:
                    return (FOLD, 0, 0, 0)
                return (CHECK, 0, 0, 0)

            # Discard phase
            if state.is_discard_phase:
                from bots.foundation.discard_optimizer import optimize_discard
                from bots.foundation.action_validator import validate_action
                from bots.foundation.constants import DISCARD
                keep1, keep2, _eq = optimize_discard(
                    state.my_cards, state.community_cards, state.opp_discarded
                )
                return validate_action(DISCARD, 0, keep1, keep2, state)

            # CFR decision
            action_type, raise_amount = self.decide_action(state, None)
            self._acted_this_hand = True

            # Record our action in history
            if action_type == FOLD:
                self._betting_history += "f"
            elif action_type in (CHECK, CALL):
                self._betting_history += "c"
            elif action_type == RAISE:
                if raise_amount >= state.max_raise * 0.9:
                    self._betting_history += "a"
                else:
                    self._betting_history += "r"

            from bots.foundation.action_validator import validate_action
            return validate_action(action_type, raise_amount, 0, 0, state)

        except Exception as e:
            self.logger.error(f"Error in act: {e}")
            return (FOLD, 0, 0, 0)

    def decide_action(self, state, equity_unused):
        """Use CFR strategy table for decisions."""
        self._ensure_table()

        if not self._strategy:
            return self._equity_fallback(state)

        bucket = self._get_bucket(state)
        pos = "SB" if state.blind_position == 0 else "BB"
        key = f"{pos}:{state.street}:{bucket}:{self._betting_history}"

        return get_cfr_action(self._strategy, key, state)

    def _get_bucket(self, state):
        """Compute equity bucket for current game state."""
        tbl = self._tbl
        B = self._B
        cards = state.my_cards
        comm = state.community_cards

        if len(cards) > 2:
            equity = preflop_equity(cards, num_sims=100)
        elif len(comm) == 5:
            known = set(cards) | set(comm)
            dead = state.my_discarded + state.opp_discarded
            known |= set(dead)
            remaining = [c for c in range(27) if c not in known]

            s = sorted(list(cards) + list(comm))
            my_rank = tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                          + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]

            wins = 0.0
            ties = 0.0
            total = 0.0
            n = len(remaining)
            for i in range(n):
                for j in range(i + 1, n):
                    s = sorted([remaining[i], remaining[j]] + list(comm))
                    opp_rank = tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                                   + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]
                    if my_rank < opp_rank:
                        wins += 1
                    elif my_rank == opp_rank:
                        ties += 1
                    total += 1

            equity = (wins + ties * 0.5) / total if total > 0 else 0.5
        else:
            dead = state.my_discarded + state.opp_discarded
            weight_fn = build_weight_fn(state.opp_discarded, state.community_cards)
            equity = compute_equity_exact(cards, comm, dead, weight_fn=weight_fn)

        return min(int(equity * self.NUM_BUCKETS), self.NUM_BUCKETS - 1)

    def _equity_fallback(self, state):
        """Simple equity-based fallback when no CFR strategy is loaded."""
        if len(state.my_cards) > 2:
            equity = preflop_equity(state.my_cards, num_sims=100)
        else:
            dead = state.my_discarded + state.opp_discarded
            weight_fn = build_weight_fn(state.opp_discarded, state.community_cards)
            equity = compute_equity_exact(
                state.my_cards, state.community_cards, dead, weight_fn=weight_fn
            )

        if equity > 0.65:
            raise_amt = max(int(state.pot_size * 0.5), state.min_raise)
            return (RAISE, min(raise_amt, state.max_raise))
        elif equity > 0.50:
            if state.continue_cost > 0:
                return (CALL, 0)
            raise_amt = max(int(state.pot_size * 0.33), state.min_raise)
            return (RAISE, min(raise_amt, state.max_raise))
        elif equity > 0.40 and state.continue_cost == 0:
            return (CHECK, 0)
        elif equity > state.pot_odds + 0.05 and state.continue_cost > 0:
            return (CALL, 0)
        elif state.continue_cost == 0:
            return (CHECK, 0)
        else:
            return (FOLD, 0)
