"""Board texture analyzer for the 27-card (9-rank, 3-suit) deck."""

from submission.foundation.constants import card_rank, card_suit


def analyze_board_texture(community_cards):
    """Analyze community cards for texture patterns.

    Returns dict with flush_suit, flush_count, paired_ranks,
    has_straight_draw, connected_ranks, monotone, high_board.
    """
    if not community_cards:
        return {
            "flush_suit": None,
            "flush_count": 0,
            "paired_ranks": [],
            "has_straight_draw": False,
            "connected_ranks": [],
            "monotone": False,
            "high_board": False,
        }

    ranks = [card_rank(c) for c in community_cards]
    suits = [card_suit(c) for c in community_cards]

    # Flush analysis
    suit_counts = [0, 0, 0]
    for s in suits:
        suit_counts[s] += 1
    max_suit_count = max(suit_counts)
    flush_suit = suit_counts.index(max_suit_count) if max_suit_count >= 2 else None

    # Paired ranks
    rank_counts = {}
    for r in ranks:
        rank_counts[r] = rank_counts.get(r, 0) + 1
    paired_ranks = [r for r, cnt in rank_counts.items() if cnt >= 2]

    # Straight draw: 2+ board cards within 4 ranks
    sorted_ranks = sorted(set(ranks))
    has_straight_draw = _board_has_straight_draw(sorted_ranks)

    # Monotone: all same suit
    monotone = len(set(suits)) == 1 and len(community_cards) >= 3

    # High board: average rank > 5 (roughly card '7'+)
    avg_rank = sum(ranks) / len(ranks)

    return {
        "flush_suit": flush_suit,
        "flush_count": max_suit_count,
        "paired_ranks": paired_ranks,
        "has_straight_draw": has_straight_draw,
        "connected_ranks": sorted_ranks,
        "monotone": monotone,
        "high_board": avg_rank > 5,
    }


def _board_has_straight_draw(sorted_ranks):
    """Check if board has 2+ ranks within a span of 4 (straight draw potential)."""
    n = len(sorted_ranks)
    if n < 2:
        return False
    for i in range(n):
        count = 1
        for j in range(i + 1, n):
            if sorted_ranks[j] - sorted_ranks[i] <= 4:
                count += 1
            else:
                break
        if count >= 3:
            return True
    return False
