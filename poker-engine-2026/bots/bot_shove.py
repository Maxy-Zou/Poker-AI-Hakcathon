"""Bot: Preflop Shove

Goes all-in every hand preflop. Once a safe chip lead is built,
switches to folding/checking every hand to protect the lead.
"""
from bots.base_bot import BasePokerBot
from bots.foundation.constants import RAISE, CHECK, CALL, PREFLOP


class ShoveBot(BasePokerBot):
    NURSE_MULTIPLIER = 2  # Fold when bankroll > remaining_hands * 2

    def __name__(self):
        return "ShoveBot"

    def decide_action(self, state, equity):
        # Preflop: always shove all-in
        if state.street == PREFLOP:
            return (RAISE, state.max_raise)

        # Postflop (only reached if opponent called all-in): check through
        if state.continue_cost == 0:
            return (CHECK, 0)
        return (CALL, 0)
