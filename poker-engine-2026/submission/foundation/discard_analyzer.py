"""Discard pattern analysis for early opponent classification.

Tracks what opponents discard to infer sophistication and hand strength
from hand 1, before betting stats become reliable.
"""

from submission.foundation.constants import card_rank


class DiscardProfile:
    """Tracks opponent discard patterns across a match."""

    def __init__(self):
        self._total_discards = 0
        self._rank_sum = 0.0
        self._pair_discard_count = 0
        self._discard_events = 0

    def observe(self, opp_discarded):
        """Record opponent's discarded cards (list of card ints)."""
        if len(opp_discarded) != 3:
            return
        self._discard_events += 1
        ranks = [card_rank(c) for c in opp_discarded]
        self._rank_sum += sum(ranks)
        self._total_discards += len(ranks)

        # Check if discarded cards contain a pair
        if len(set(ranks)) < len(ranks):
            self._pair_discard_count += 1

    @property
    def avg_discard_rank(self):
        """Average rank of discarded cards (0-8 scale). Lower = keeping high cards."""
        if self._total_discards < 3:
            return 4.0  # neutral default
        return self._rank_sum / self._total_discards

    @property
    def pair_discard_freq(self):
        """How often they discard pairs (high = they have better than pairs)."""
        if self._discard_events < 3:
            return 0.0
        return self._pair_discard_count / self._discard_events

    @property
    def has_data(self):
        return self._discard_events >= 2

    @property
    def events(self):
        return self._discard_events
