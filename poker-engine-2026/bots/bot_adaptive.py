"""Bot 4: Exploitative Adaptive

First 100 hands: balanced default play.
After 100 hands: reads OpponentProfile and adapts strategy.
Re-evaluates opponent profile every 50 hands.
"""
import random

from bots.base_bot import BasePokerBot
from bots.foundation.constants import RAISE, CALL, CHECK, FOLD


class AdaptiveBot(BasePokerBot):
    WARMUP_HANDS = 80

    def __name__(self):
        return "AdaptiveBot"

    def __init__(self, stream=True):
        super().__init__(stream)
        self._opponent_type = "unknown"

    def _classify_opponent(self):
        """Classify opponent based on observed stats."""
        opp = self.opponent
        if opp.hands_played < self.WARMUP_HANDS:
            return "unknown"
        if opp.vpip > 0.60:
            return "loose"
        if opp.fold_to_bet > 0.50:
            return "foldy"
        if opp.aggression_factor > 2.0:
            return "aggressive"
        if opp.aggression_factor < 0.5:
            return "passive"
        return "balanced"

    def decide_action(self, state, equity):
        # Reclassify periodically
        if self.opponent.hands_played % 50 == 0:
            self._opponent_type = self._classify_opponent()

        otype = self._opponent_type

        if otype == "unknown":
            return self._play_balanced(state, equity)
        elif otype == "loose":
            return self._play_vs_loose(state, equity)
        elif otype == "foldy":
            return self._play_vs_foldy(state, equity)
        elif otype == "aggressive":
            return self._play_vs_aggressive(state, equity)
        elif otype == "passive":
            return self._play_vs_passive(state, equity)
        else:
            return self._play_balanced(state, equity)

    def _play_balanced(self, state, equity):
        """Default balanced strategy."""
        pot = state.pot_size

        if equity > 0.75:
            return (RAISE, int(pot * 0.70))
        if equity > 0.55:
            if state.continue_cost == 0:
                return (RAISE, int(pot * 0.50))
            if equity >= state.pot_odds + 0.05:
                return (CALL, 0)
            return (FOLD, 0)
        if equity > 0.40:
            if state.continue_cost == 0:
                return (CHECK, 0)
            if equity >= state.pot_odds:
                return (CALL, 0)
            return (FOLD, 0)

        if state.continue_cost == 0:
            return (CHECK, 0)
        return (FOLD, 0)

    def _play_vs_loose(self, state, equity):
        """Vs loose: tighten up, value bet more with strong hands."""
        pot = state.pot_size

        if equity > 0.65:
            return (RAISE, int(pot * 0.80))
        if equity > 0.55:
            if state.continue_cost == 0:
                return (RAISE, int(pot * 0.55))
            return (CALL, 0)
        if equity > 0.40 and state.continue_cost == 0:
            return (CHECK, 0)
        if equity >= state.pot_odds and state.continue_cost > 0:
            return (CALL, 0)

        if state.continue_cost == 0:
            return (CHECK, 0)
        return (FOLD, 0)

    def _play_vs_foldy(self, state, equity):
        """Vs foldy: bluff more, steal pots."""
        pot = state.pot_size

        if equity > 0.60:
            return (RAISE, int(pot * 0.70))

        # Bluff frequently since they fold a lot
        if state.continue_cost == 0:
            if equity > 0.35 or random.random() < 0.35:
                return (RAISE, int(pot * 0.55))
            return (CHECK, 0)

        # Don't call them often - when they don't fold, they usually have it
        if equity > 0.55:
            return (CALL, 0)
        return (FOLD, 0)

    def _play_vs_aggressive(self, state, equity):
        """Vs aggressive: trap with strong hands, call down medium."""
        pot = state.pot_size

        # Trap: check strong hands to induce bets
        if equity > 0.80 and state.continue_cost == 0:
            return (CHECK, 0)

        if equity > 0.70:
            return (RAISE, int(pot * 0.65))

        # Call down with medium since they bluff a lot
        if equity > 0.40:
            if state.continue_cost > 0:
                return (CALL, 0)
            return (CHECK, 0)

        if state.continue_cost == 0:
            return (CHECK, 0)
        if equity >= state.pot_odds:
            return (CALL, 0)
        return (FOLD, 0)

    def _play_vs_passive(self, state, equity):
        """Vs passive: bet wide for value, they won't raise back."""
        pot = state.pot_size

        if equity > 0.50:
            raise_amt = int(pot * 0.65)
            return (RAISE, raise_amt)
        if equity > 0.35:
            if state.continue_cost == 0:
                return (RAISE, int(pot * 0.40))
            return (CALL, 0)

        if state.continue_cost == 0:
            return (CHECK, 0)
        return (FOLD, 0)
