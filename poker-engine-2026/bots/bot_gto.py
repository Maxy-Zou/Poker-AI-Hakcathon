"""Bot 5: GTO-Balanced

Game-theory-informed strategy with balanced value/bluff ratios.
Consistent bet sizing makes it hard to read.
Hardest to exploit but doesn't maximally exploit opponents.
"""
import random

from bots.base_bot import BasePokerBot
from bots.foundation.constants import RAISE, CALL, CHECK, FOLD


class GTOBot(BasePokerBot):
    BET_SIZE_FRACTION = 0.67  # 2/3 pot consistently
    BLUFF_TO_VALUE_RATIO = 0.25  # 1 bluff per 3 value bets

    def __name__(self):
        return "GTOBot"

    def decide_action(self, state, equity):
        pot = state.pot_size
        raise_amt = int(pot * self.BET_SIZE_FRACTION)

        # Value betting range: strong hands
        if equity > 0.62:
            return (RAISE, raise_amt)

        # Bluffing range: select specific equity range for bluffs
        # Bluff with hands that have 30-42% equity (some outs/potential)
        if 0.30 <= equity <= 0.42:
            if random.random() < self.BLUFF_TO_VALUE_RATIO:
                return (RAISE, raise_amt)

        # Calling range: when pot odds justify
        if state.continue_cost > 0:
            if equity >= state.pot_odds:
                return (CALL, 0)
            # Defend against over-bluffing: call slightly wider
            if equity >= state.pot_odds - 0.05 and random.random() < 0.30:
                return (CALL, 0)
            return (FOLD, 0)

        # Check range: everything else when not facing a bet
        if equity > 0.48 and random.random() < 0.20:
            # Small percentage of check-raises with medium hands
            return (RAISE, raise_amt)

        return (CHECK, 0)
