"""Bot 2: Loose-Aggressive (LAG)

Plays ~70% of hands with constant aggression and bluffs.
Hard to read, puts constant pressure on opponents.
"""
import random

from bots.base_bot import BasePokerBot
from bots.foundation.constants import RAISE, CALL, CHECK, FOLD


class LAGBot(BasePokerBot):
    PLAY_THRESHOLD = 0.30
    BLUFF_FREQ = 0.25
    CBET_FREQ = 0.80

    def __name__(self):
        return "LAGBot"

    def __init__(self, stream=True):
        super().__init__(stream)
        self._raised_preflop = False
        self._last_hand = -1

    def decide_action(self, state, equity):
        pot = state.pot_size

        # Track preflop raising per hand
        hand = self._hand_number
        if hand != self._last_hand:
            self._raised_preflop = False
            self._last_hand = hand

        # Strong hand: raise with variable sizing
        if equity > 0.65:
            sizing = random.uniform(0.60, 1.0)
            raise_amt = int(pot * sizing)
            if state.street == 0:
                self._raised_preflop = True
            return (RAISE, raise_amt)

        # Continuation bet on flop if we raised preflop
        if state.street == 1 and self._raised_preflop and state.continue_cost == 0:
            if random.random() < self.CBET_FREQ:
                raise_amt = int(pot * 0.55)
                return (RAISE, raise_amt)

        # Medium hand: play aggressively
        if equity > 0.45:
            if state.continue_cost == 0:
                raise_amt = int(pot * random.uniform(0.45, 0.70))
                return (RAISE, raise_amt)
            if equity >= state.pot_odds:
                return (CALL, 0)
            return (FOLD, 0)

        # Playable hand: call cheap or bluff
        if equity > self.PLAY_THRESHOLD:
            if state.continue_cost == 0:
                # Semi-bluff sometimes
                if random.random() < 0.35:
                    raise_amt = int(pot * 0.50)
                    return (RAISE, raise_amt)
                return (CHECK, 0)
            if equity >= state.pot_odds:
                return (CALL, 0)
            return (FOLD, 0)

        # Weak hand: bluff or check/fold
        if state.continue_cost == 0:
            if random.random() < self.BLUFF_FREQ:
                raise_amt = int(pot * random.uniform(0.55, 0.85))
                return (RAISE, raise_amt)
            return (CHECK, 0)

        # Facing a bet with weak hand: occasionally bluff-raise
        if random.random() < 0.08:
            raise_amt = int(pot * 0.75)
            return (RAISE, raise_amt)

        return (FOLD, 0)
