"""Data-driven tournament mimic bot.

Takes a profile dict (from extract_opponent_profiles.py) and derives
equity thresholds from observed action frequencies. Follows BasePokerBot
pattern for scrimmage compatibility.
"""
import random

from bots.base_bot import BasePokerBot
from bots.foundation.constants import RAISE, CALL, CHECK, FOLD


class TournamentMimicBot(BasePokerBot):
    """Bot that mimics a tournament opponent profile."""

    def __init__(self, profile=None, stream=True):
        super().__init__(stream)
        self._profile = profile or {}
        self._name = self._profile.get("name", "TournamentMimic")

        # Derive thresholds from profile stats
        vpip = self._profile.get("vpip", 0.60)
        ftb = self._profile.get("fold_to_bet", 0.35)
        af = self._profile.get("aggression_factor", 1.0)
        avg_raise = self._profile.get("avg_raise_size", 10.0)

        # PLAY_THRESHOLD: lower vpip → higher threshold (tighter)
        # vpip 0.40 → thresh 0.72, vpip 0.80 → thresh 0.52
        self.PLAY_THRESHOLD = max(0.40, min(0.80, 1.0 - vpip * 0.5))

        # STRONG_THRESHOLD: offset from play by aggression factor
        # Higher aggression → lower gap (raises more with marginal hands)
        gap = max(0.05, 0.15 - af * 0.03)
        self.STRONG_THRESHOLD = self.PLAY_THRESHOLD + gap

        self.MONSTER_THRESHOLD = min(0.90, self.STRONG_THRESHOLD + 0.10)

        # Fold-to-bet determines calling frequency
        self._fold_pct = ftb
        self._aggression = af

        # Raise sizing from observed data
        self._base_raise = max(5, min(50, int(avg_raise)))

        # River fold rate
        self._river_ftb = self._profile.get("river_fold_to_bet", ftb)

    def __name__(self):
        return self._name

    def decide_action(self, state, equity):
        pot = state.pot_size

        # Monster hand
        if equity > self.MONSTER_THRESHOLD:
            if self._aggression > 1.5:
                # Aggressive: big raise
                raise_amt = max(self._base_raise, int(pot * 0.70))
                return (RAISE, raise_amt)
            else:
                # Passive: smaller raise or call
                if state.continue_cost == 0:
                    return (RAISE, max(self._base_raise, int(pot * 0.50)))
                return (CALL, 0)

        # Strong hand
        if equity > self.STRONG_THRESHOLD:
            if state.continue_cost == 0:
                if self._aggression > 1.0:
                    return (RAISE, max(int(pot * 0.45), self._base_raise // 2))
                return (CHECK, 0)
            # Facing a bet
            if random.random() < (1 - self._fold_pct * 0.5):
                if self._aggression > 1.5 and random.random() < 0.3:
                    return (RAISE, max(int(pot * 0.50), self._base_raise))
                return (CALL, 0)
            return (FOLD, 0)

        # Playable hand
        if equity > self.PLAY_THRESHOLD:
            if state.continue_cost == 0:
                if self._aggression > 1.5 and random.random() < 0.35:
                    return (RAISE, max(int(pot * 0.35), 5))
                return (CHECK, 0)
            # Call based on fold-to-bet rate
            if random.random() > self._fold_pct:
                return (CALL, 0)
            return (FOLD, 0)

        # Weak hand
        if state.continue_cost == 0:
            # Bluff based on aggression
            if self._aggression > 2.0 and random.random() < 0.20:
                return (RAISE, max(int(pot * 0.40), 8))
            if self._aggression > 1.0 and random.random() < 0.10:
                return (RAISE, max(int(pot * 0.30), 5))
            return (CHECK, 0)

        # Facing bet with weak hand - fold rate from profile
        if random.random() > self._fold_pct:
            return (CALL, 0)
        return (FOLD, 0)


def make_mimic_class(profile, class_name=None):
    """Create a mimic bot class pre-configured with a profile."""
    name = class_name or profile.get("name", "Mimic").replace(" ", "_")

    class ConfiguredMimic(TournamentMimicBot):
        def __init__(self, stream=True):
            super().__init__(profile=profile, stream=stream)

        def __name__(self):
            return name

    ConfiguredMimic.__name__ = name
    ConfiguredMimic.__qualname__ = name
    return ConfiguredMimic
