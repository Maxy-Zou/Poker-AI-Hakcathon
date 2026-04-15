"""Bot 1: Tight-Aggressive (TAG)

Plays only strong hands (~35%), raise-or-fold mentality.
Predictable but hard to exploit due to strong hand selection.
"""
from bots.base_bot import BasePokerBot
from bots.foundation.constants import RAISE, CALL, CHECK, FOLD


class TAGBot(BasePokerBot):

    PLAY_THRESHOLD = 0.55
    STRONG_THRESHOLD = 0.70
    MONSTER_THRESHOLD = 0.80

    def __name__(self):
        return "TAGBot"

    def decide_action(self, state, equity):
        pot = state.pot_size

        # Monster hand: raise big
        if equity > self.MONSTER_THRESHOLD:
            raise_amt = int(pot * 0.85)
            return (RAISE, raise_amt)

        # Strong hand: standard raise
        if equity > self.STRONG_THRESHOLD:
            raise_amt = int(pot * 0.65)
            return (RAISE, raise_amt)

        # Playable hand: call if pot odds are right, small raise if no bet to face
        if equity > self.PLAY_THRESHOLD:
            if state.continue_cost == 0:
                raise_amt = int(pot * 0.50)
                return (RAISE, raise_amt)
            if equity >= state.pot_odds + 0.05:
                return (CALL, 0)
            return (FOLD, 0)

        # Weak hand: check or fold
        if state.continue_cost == 0:
            return (CHECK, 0)
        return (FOLD, 0)
