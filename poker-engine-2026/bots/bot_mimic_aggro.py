"""Training Bot: Mimics aggressive tournament opponents (PING/pokeorpoker style).

Low fold rate, high aggression, large raises. Used for scrimmage testing.
Based on observed stats: fold rate ~5-15%, avg raise 20-37, aggression > 2.0.
"""
import random

from bots.base_bot import BasePokerBot
from bots.foundation.constants import RAISE, CALL, CHECK, FOLD


class MimicAggroBot(BasePokerBot):
    PLAY_THRESHOLD = 0.40
    STRONG_THRESHOLD = 0.55
    MONSTER_THRESHOLD = 0.70

    def __name__(self):
        return "MimicAggroBot"

    def decide_action(self, state, equity):
        pot = state.pot_size

        # Almost never folds — plays 90%+ hands
        if equity > self.MONSTER_THRESHOLD:
            return (RAISE, max(int(pot * 1.0), 20))

        if equity > self.STRONG_THRESHOLD:
            if state.continue_cost == 0:
                return (RAISE, max(int(pot * 0.80), 15))
            return (RAISE, max(int(pot * 0.75), 12))

        if equity > self.PLAY_THRESHOLD:
            if state.continue_cost == 0:
                # Frequent raises with marginal hands
                if random.random() < 0.60:
                    return (RAISE, max(int(pot * 0.60), 10))
                return (CHECK, 0)
            if equity >= state.pot_odds:
                return (CALL, 0)
            # Still calls light ~30% of the time
            if random.random() < 0.30:
                return (CALL, 0)
            return (FOLD, 0)

        # Weak hand: still aggressive
        if state.continue_cost == 0:
            if random.random() < 0.25:
                return (RAISE, max(int(pot * 0.50), 8))
            return (CHECK, 0)
        # Low fold rate even with weak hands
        if random.random() < 0.15:
            return (CALL, 0)
        return (FOLD, 0)
