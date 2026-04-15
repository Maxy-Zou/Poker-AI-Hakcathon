"""Equity computation with post-discard opponent weighting.

Uses precomputed 7-card rank tables for O(1) hand ranking.
The 27-card deck enables exact enumeration on all post-flop streets.

Key improvement: build_weight_fn uses rational-discard analysis —
for each candidate opponent hand (c1, c2), check whether keeping
(c1, c2) from their original 5 was optimal given the flop.
preflop_equity simulates opponent also picking best 2 from 5.
"""

import random

from submission.foundation.constants import DECK_SIZE, card_rank, card_suit
from submission.foundation.precompute import get_five_table, get_seven_table, _B


def build_weight_fn(opp_discards, community_cards):
    """Weight function using rational discard analysis.

    For each candidate opponent hand (c1, c2), their original 5 cards
    were {c1, c2, d1, d2, d3}. We check if (c1, c2) was the best keep
    from those 5 given the flop, using the 5-card lookup table.

    Returns a weight(c1, c2) closure, or None if discards not visible.
    """
    if len(opp_discards) != 3:
        return None

    flop = list(community_cards[:3])
    if len(flop) < 3:
        return None

    five_tbl = get_five_table()
    B = _B
    d_list = list(opp_discards)
    _cache = {}

    def _rank5(cards):
        s = sorted(cards)
        return five_tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3]
                        + B[s[3]][4] + B[s[4]][5]]

    def weight(c1, c2):
        key = (min(c1, c2), max(c1, c2))
        if key in _cache:
            return _cache[key]

        # Opponent's original 5 cards
        five = [c1, c2] + d_list

        # Rank of keeping (c1, c2) with the flop (lower = better)
        kept_rank = _rank5([c1, c2] + flop)

        # Count how many alternative keeps from these 5 are strictly better
        better_count = 0
        for i in range(5):
            for j in range(i + 1, 5):
                ki, kj = five[i], five[j]
                if (ki == c1 and kj == c2) or (ki == c2 and kj == c1):
                    continue
                alt_rank = _rank5([ki, kj] + flop)
                if alt_rank < kept_rank:
                    better_count += 1

        # Base weight: how close to optimal this keep was
        if better_count == 0:
            w = 1.0    # Best or tied-best keep
        elif better_count == 1:
            w = 0.25   # 2nd best
        elif better_count == 2:
            w = 0.08   # 3rd best
        else:
            w = 0.02   # Very unlikely

        # Draw boosters: rational players keep draws over marginal made hands
        s1, s2 = c1 // 9, c2 // 9
        if s1 == s2:  # Suited pair of cards
            board_suit_count = sum(1 for bc in flop if bc // 9 == s1)
            if board_suit_count >= 2:
                w = max(w, 0.5)  # Flush draw is always reasonable

        # Pair boost: pairs are always a reasonable keep
        r1, r2 = c1 % 9, c2 % 9
        if r1 == r2:
            w = max(w, 0.35)

        _cache[key] = w
        return w

    return weight


def infer_discard_weights(opp_discarded):
    """Backward-compatible alias for build_weight_fn (no community cards)."""
    return build_weight_fn(opp_discarded, [])


def compute_equity_exact(my_cards, community_cards, dead_cards, weight_fn=None):
    """Exact equity via exhaustive enumeration over opponent hands and runouts.

    Works on flop (3 community), turn (4), or river (5).
    Uses precomputed 7-card lookup table for O(1) hand ranking.
    """
    tbl = get_seven_table()
    B = _B

    known = set(my_cards) | set(community_cards) | set(dead_cards)
    remaining = [c for c in range(DECK_SIZE) if c not in known]
    board_needed = 5 - len(community_cards)
    n = len(remaining)

    if n < 2 + board_needed:
        return 0.5

    comm = list(community_cards)
    mc = list(my_cards)
    wins = 0.0
    ties = 0.0
    total_w = 0.0

    if board_needed == 0:
        # River: enumerate opponent hands only
        s = sorted(mc + comm)
        my_rank = tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                       + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]

        for i in range(n):
            for j in range(i + 1, n):
                w = weight_fn(remaining[i], remaining[j]) if weight_fn else 1.0
                if w <= 0:
                    continue
                s = sorted([remaining[i], remaining[j]] + comm)
                opp_rank = tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                               + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]
                if my_rank < opp_rank:
                    wins += w
                elif my_rank == opp_rank:
                    ties += w
                total_w += w

    elif board_needed == 1:
        # Turn: cache my_rank per river card
        my_rank_by_river = [0] * n
        for k in range(n):
            fb = comm + [remaining[k]]
            s = sorted(mc + fb)
            my_rank_by_river[k] = tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                                       + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]

        for i in range(n):
            for j in range(i + 1, n):
                w = weight_fn(remaining[i], remaining[j]) if weight_fn else 1.0
                if w <= 0:
                    continue
                oc1, oc2 = remaining[i], remaining[j]
                for k in range(n):
                    if k == i or k == j:
                        continue
                    my_rank = my_rank_by_river[k]
                    fb = comm + [remaining[k]]
                    s = sorted([oc1, oc2] + fb)
                    opp_rank = tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                                   + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]
                    if my_rank < opp_rank:
                        wins += w
                    elif my_rank == opp_rank:
                        ties += w
                    total_w += w

    elif board_needed == 2:
        # Flop: cache my_rank per (turn, river) runout
        my_rank_cache = {}
        for m in range(n):
            for p in range(m + 1, n):
                fb = comm + [remaining[m], remaining[p]]
                s = sorted(mc + fb)
                my_rank_cache[(m, p)] = tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                                             + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]

        for i in range(n):
            for j in range(i + 1, n):
                w = weight_fn(remaining[i], remaining[j]) if weight_fn else 1.0
                if w <= 0:
                    continue
                oc1, oc2 = remaining[i], remaining[j]
                for m in range(n):
                    if m == i or m == j:
                        continue
                    for p in range(m + 1, n):
                        if p == i or p == j:
                            continue
                        my_rank = my_rank_cache[(m, p)]
                        fb = comm + [remaining[m], remaining[p]]
                        s = sorted([oc1, oc2] + fb)
                        opp_rank = tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                                       + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]
                        if my_rank < opp_rank:
                            wins += w
                        elif my_rank == opp_rank:
                            ties += w
                        total_w += w

    if total_w == 0:
        return 0.5
    return (wins + ties * 0.5) / total_w


def compute_equity_mc(my_cards, community_cards, dead_cards, num_sims=1000):
    """Monte Carlo equity with table-accelerated hand ranking.

    Used as fallback when exact enumeration is too expensive.
    """
    tbl = get_seven_table()
    B = _B

    known = set(my_cards) | set(community_cards) | set(dead_cards)
    remaining = [c for c in range(DECK_SIZE) if c not in known]
    board_needed = 5 - len(community_cards)
    total_needed = 2 + board_needed

    if total_needed > len(remaining):
        return 0.5

    comm = list(community_cards)
    mc = list(my_cards)
    wins = 0
    ties = 0

    for _ in range(num_sims):
        sample = random.sample(remaining, total_needed)
        fb = comm + sample[2:]

        s = sorted(mc + fb)
        my_rank = tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                       + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]
        s = sorted(sample[:2] + fb)
        opp_rank = tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                       + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]

        if my_rank < opp_rank:
            wins += 1
        elif my_rank == opp_rank:
            ties += 1

    return (wins + ties * 0.5) / num_sims if num_sims > 0 else 0.5


def _pick_best_keep(five_cards, board, tbl, B):
    """From 5 cards, keep the best 2 considering the full board.

    Tests all C(5,2)=10 combos. Returns list of 2 cards.
    """
    best_rank = 65535
    best_c1, best_c2 = five_cards[0], five_cards[1]
    for i in range(5):
        for j in range(i + 1, 5):
            s = sorted([five_cards[i], five_cards[j]] + list(board))
            rank = tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                       + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]
            if rank < best_rank:
                best_rank = rank
                best_c1, best_c2 = five_cards[i], five_cards[j]
    return [best_c1, best_c2]


def preflop_equity(my_cards, num_sims=500):
    """Preflop equity: both sides keep best 2 from 5 after seeing the board.

    Simulates opponent self-selection (fixes equity miscalibration).
    500 sims x ~22 table lookups = ~11K lookups (~25ms).
    """
    tbl = get_seven_table()
    B = _B

    my_set = set(my_cards)
    pool = [c for c in range(DECK_SIZE) if c not in my_set]

    wins = 0
    ties = 0

    for _ in range(num_sims):
        sample = random.sample(pool, 10)
        opp_5 = sample[:5]
        board = sample[5:]

        hero_keep = _pick_best_keep(my_cards, board, tbl, B)
        opp_keep = _pick_best_keep(opp_5, board, tbl, B)

        s = sorted(hero_keep + board)
        my_rank = tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                       + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]
        s = sorted(opp_keep + board)
        opp_rank = tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                       + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]

        if my_rank < opp_rank:
            wins += 1
        elif my_rank == opp_rank:
            ties += 1

    return (wins + ties * 0.5) / num_sims if num_sims > 0 else 0.5
