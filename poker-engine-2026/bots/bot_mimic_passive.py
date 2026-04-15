"""Training Bot: Mimics passive tournament opponents (Captain Cooked/GradientAscent style).

High fold rate, small bets when they bet. Used for scrimmage testing.
Based on observed stats: fold rate ~50-60%, avg raise 5-12, aggression < 1.0.
"""
from bots.base_bot import BasePokerBot
from bots.foundation.constants import RAISE, CALL, CHECK, FOLD


class MimicPassiveBot(BasePokerBot):
    PLAY_THRESHOLD = 0.60
    STRONG_THRESHOLD = 0.75
    MONSTER_THRESHOLD = 0.85

    def __name__(self):
        return "MimicPassiveBot"

    def decide_action(self, state, equity):
        pot = state.pot_size

        # Only plays strong hands
        if equity > self.MONSTER_THRESHOLD:
            return (RAISE, max(int(pot * 0.50), 5))

        if equity > self.STRONG_THRESHOLD:
            if state.continue_cost == 0:
                return (RAISE, max(int(pot * 0.40), 3))
            if equity >= state.pot_odds + 0.05:
                return (CALL, 0)
            return (FOLD, 0)

        if equity > self.PLAY_THRESHOLD:
            if state.continue_cost == 0:
                return (CHECK, 0)
            if equity >= state.pot_odds + 0.10:
                return (CALL, 0)
            return (FOLD, 0)

        # Weak hand: almost always folds
        if state.continue_cost == 0:
            return (CHECK, 0)
        return (FOLD, 0)
