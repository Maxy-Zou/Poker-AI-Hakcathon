"""Bot 6: Trapper

Slow-plays strong hands, then springs check-raise traps.
Targets aggressive opponents who bet into checked pots.
Medium hands played straightforwardly.
"""
import random

from bots.base_bot import BasePokerBot
from bots.foundation.constants import RAISE, CALL, CHECK, FOLD, PREFLOP


class TrapperBot(BasePokerBot):
    MONSTER_THRESHOLD = 0.80
    STRONG_THRESHOLD = 0.65
    CHECK_RAISE_FREQ = 0.65
    TRAP_SPRING_SIZE = 0.90

    def __name__(self):
        return "TrapperBot"

    def __init__(self, stream=True):
        super().__init__(stream)
        self._slow_playing = False
        self._slow_play_hand = -1

    def decide_action(self, state, equity):
        pot = state.pot_size
        hand = self._hand_number

        # Reset slow-play tracking for new hand
        if hand != self._slow_play_hand:
            self._slow_playing = False
            self._slow_play_hand = hand

        # --- Monster hand: slow-play setup ---
        if equity > self.MONSTER_THRESHOLD:
            # Preflop: raise normally (don't slow-play preflop)
            if state.street == PREFLOP:
                return (RAISE, int(pot * 0.70))

            # No bet to face: CHECK to set the trap
            if state.continue_cost == 0:
                if not self._slow_playing and random.random() < self.CHECK_RAISE_FREQ:
                    self._slow_playing = True
                    return (CHECK, 0)
                # Already slow-played or decided not to: bet
                return (RAISE, int(pot * 0.70))

            # Facing a bet while slow-playing: SPRING THE TRAP
            if self._slow_playing:
                self._slow_playing = False
                raise_amt = int(pot * self.TRAP_SPRING_SIZE)
                return (RAISE, raise_amt)

            # Facing a bet without slow-play: re-raise big
            return (RAISE, int(pot * 0.85))

        # --- Strong hand: standard value betting ---
        if equity > self.STRONG_THRESHOLD:
            if state.continue_cost == 0:
                return (RAISE, int(pot * 0.60))
            if state.continue_cost > 0:
                # Call or raise depending on street
                if state.street >= 2 and random.random() < 0.40:
                    return (RAISE, int(pot * 0.65))
                return (CALL, 0)

        # --- Medium hand: straightforward ---
        if equity > 0.45:
            if state.continue_cost == 0:
                return (CHECK, 0)
            if equity >= state.pot_odds:
                return (CALL, 0)
            return (FOLD, 0)

        # --- Weak hand ---
        if state.continue_cost == 0:
            return (CHECK, 0)
        if equity >= state.pot_odds and state.pot_odds < 0.25:
            return (CALL, 0)
        return (FOLD, 0)
