from agents.agent import Agent
from submission.foundation.game_state import GameState
from submission.foundation.hand_evaluator import get_evaluator
from submission.foundation.equity import compute_equity_exact, preflop_equity, build_weight_fn
from submission.foundation.discard_optimizer import optimize_discard
from submission.foundation.action_validator import validate_action
from submission.foundation.opponent_model import OpponentProfile
from submission.foundation.discard_analyzer import DiscardProfile
from submission.foundation.constants import DISCARD, FOLD, CHECK


class BasePokerBot(Agent):
    """Shared bot template. Subclasses override decide_action()."""

    TOTAL_HANDS = 1000
    NURSE_MULTIPLIER = 1.5

    def __init__(self, stream=True):
        super().__init__(stream)
        self.evaluator = get_evaluator()
        self.opponent = OpponentProfile()
        self.discard_profile = DiscardProfile()
        self._hand_number = -1
        self._acted_this_hand = False
        self.bankroll = 0

    def act(self, observation, reward, terminated, truncated, info):
        try:
            if reward != 0:
                self.bankroll += int(reward)

            state = GameState.from_observation(observation, info)

            # Track new hands
            hand_num = info.get("hand_number", 0)
            if hand_num != self._hand_number:
                self._hand_number = hand_num
                self.opponent.new_hand()
                self._acted_this_hand = False

            # Update opponent model from their last action
            if state.opp_last_action not in ("None", ""):
                facing_bet = state.my_bet > state.opp_bet
                raise_amt = state.opp_bet if state.opp_last_action == "RAISE" else 0
                self.opponent.observe_action(
                    state.opp_last_action, state.street, facing_bet,
                    raise_amount=raise_amt, pot_size=state.pot_size
                )

            # Track opponent discard patterns
            if len(state.opp_discarded) == 3:
                self.discard_profile.observe(state.opp_discarded)

            # Nurse the lead: when victory is guaranteed, fold/check every hand
            remaining = max(self.TOTAL_HANDS - self._hand_number, 1)
            if self.bankroll > remaining * self.NURSE_MULTIPLIER:
                if state.is_discard_phase:
                    return (DISCARD, 0, 0, 1)
                if state.valid_actions[FOLD]:
                    return (FOLD, 0, 0, 0)
                return (CHECK, 0, 0, 0)

            # Discard phase
            if state.is_discard_phase:
                keep1, keep2, _eq = optimize_discard(
                    state.my_cards, state.community_cards, state.opp_discarded
                )
                return validate_action(DISCARD, 0, keep1, keep2, state)

            # Compute equity for betting decisions
            time_left = state.time_left

            if len(state.my_cards) > 2:
                # Preflop with 5 cards: adaptive sims based on time budget
                if time_left < 50:
                    equity = preflop_equity(state.my_cards, num_sims=100)
                elif time_left < 150:
                    equity = preflop_equity(state.my_cards, num_sims=250)
                else:
                    equity = preflop_equity(state.my_cards)
            else:
                # Post-flop (flop/turn/river): exact enumeration with weights
                dead_cards = state.my_discarded + state.opp_discarded
                weight_fn = build_weight_fn(state.opp_discarded, state.community_cards)
                equity = compute_equity_exact(
                    state.my_cards, state.community_cards, dead_cards, weight_fn=weight_fn
                )

            # Delegate to subclass
            action_type, raise_amount = self.decide_action(state, equity)
            self._acted_this_hand = True
            return validate_action(action_type, raise_amount, 0, 0, state)

        except Exception as e:
            self.logger.error(f"Error in act: {e}")
            return (FOLD, 0, 0, 0)

    def observe(self, observation, reward, terminated, truncated, info):
        try:
            if terminated and reward != 0:
                self.bankroll += int(reward)
            opp_action = str(observation.get("opp_last_action", "None"))
            if opp_action not in ("None", ""):
                street = int(observation.get("street", 0))
                my_bet = int(observation.get("my_bet", 0))
                opp_bet = int(observation.get("opp_bet", 0))
                pot_size = int(observation.get("pot_size", 0))
                facing_bet = my_bet > opp_bet
                raise_amt = opp_bet if opp_action == "RAISE" else 0
                self.opponent.observe_action(
                    opp_action, street, facing_bet,
                    raise_amount=raise_amt, pot_size=pot_size
                )
        except Exception:
            pass

    def decide_action(self, state, equity):
        """Override in subclass. Returns (action_type_int, raise_amount)."""
        raise NotImplementedError
