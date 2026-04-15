"""Bot 3: Smart Calling Station

Calls almost everything, rarely raises. Punishes bluffers
by never folding. Only raises with monster hands.
"""
from bots.base_bot import BasePokerBot
from bots.foundation.constants import RAISE, CALL, CHECK, FOLD


class CallingStationBot(BasePokerBot):
    FOLD_THRESHOLD = 0.15
    RAISE_THRESHOLD = 0.85

    def __name__(self):
        return "CallingStationBot"

    def decide_action(self, state, equity):
        pot = state.pot_size

        # Monster: raise for value
        if equity > self.RAISE_THRESHOLD:
            raise_amt = int(pot * 0.70)
            return (RAISE, raise_amt)

        # No bet to face: check (occasionally bet with decent hands)
        if state.continue_cost == 0:
            if equity > 0.70:
                raise_amt = int(pot * 0.50)
                return (RAISE, raise_amt)
            return (CHECK, 0)

        # Facing a bet: call unless truly terrible
        if equity > self.FOLD_THRESHOLD:
            return (CALL, 0)

        # Only fold absolute trash facing a large bet
        bet_fraction = state.continue_cost / max(pot, 1)
        if bet_fraction > 0.5 and equity < 0.12:
            return (FOLD, 0)

        return (CALL, 0)
