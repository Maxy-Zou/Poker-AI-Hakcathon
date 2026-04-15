"""Discard optimizer with weighted equity and board texture bonuses."""

from submission.foundation.equity import compute_equity_exact, build_weight_fn
from submission.foundation.board_texture import analyze_board_texture
from submission.foundation.constants import card_rank, card_suit


def optimize_discard(my_cards, community_cards, opp_discarded):
    """Find best 2 cards to keep from 5 using weighted equity + board bonuses.

    Returns (keep_idx_1, keep_idx_2, best_score).
    Indices are positions in the my_cards list (0-4).
    """
    assert len(my_cards) == 5, f"Expected 5 cards, got {len(my_cards)}"

    dead_cards = list(opp_discarded)
    weight_fn = build_weight_fn(opp_discarded, community_cards)
    texture = analyze_board_texture(community_cards)

    best_score = -1.0
    best_keep = (0, 1)

    for i in range(5):
        for j in range(i + 1, 5):
            keep = [my_cards[i], my_cards[j]]
            discards = [my_cards[k] for k in range(5) if k != i and k != j]
            eq = compute_equity_exact(
                keep, community_cards, dead_cards + discards, weight_fn=weight_fn
            )
            bonus = _board_bonus(keep, texture)
            score = eq + bonus

            if score > best_score:
                best_score = score
                best_keep = (i, j)

    return best_keep[0], best_keep[1], best_score


def _board_bonus(keep, texture):
    """Small heuristic bonuses for board-connected keeps."""
    bonus = 0.0
    r0, r1 = card_rank(keep[0]), card_rank(keep[1])
    s0, s1 = card_suit(keep[0]), card_suit(keep[1])

    # Pair bonus
    if r0 == r1:
        bonus += 0.03

    # Flush suit matching
    if texture["flush_suit"] is not None:
        fs = texture["flush_suit"]
        if s0 == fs and s1 == fs:
            bonus += 0.04
        elif s0 == fs or s1 == fs:
            bonus += 0.02

    # Straight connectivity
    if texture["has_straight_draw"]:
        conn_ranks = texture["connected_ranks"]
        for r in (r0, r1):
            for cr in conn_ranks:
                if abs(r - cr) <= 2:
                    bonus += 0.01
                    break

    return bonus
