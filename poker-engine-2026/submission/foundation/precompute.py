"""Precomputed hand rank tables for the 27-card deck.

The small deck enables exact equity via exhaustive enumeration.
Two tables make hand evaluation O(1):

- 5-card table: C(27,5) = 80,730 entries (every 5-card hand rank)
- 7-card table: C(27,7) = 888,030 entries (best 5-of-7 hand rank)

Tables stored as array.array('H') indexed by combinatorial rank.
Generated once by scripts/generate_tables.py, loaded from disk at runtime.
"""

import array
import os
from itertools import combinations

DECK_SIZE = 27
FIVE_COUNT = 80730    # C(27,5)
SEVEN_COUNT = 888030  # C(27,7)

# Binomial coefficients: _B[n][k] = C(n, k) for n in [0,27], k in [0,7]
_B = [[0] * 8 for _ in range(28)]
for _n in range(28):
    _B[_n][0] = 1
    for _k in range(1, min(_n + 1, 8)):
        _B[_n][_k] = _B[_n - 1][_k - 1] + _B[_n - 1][_k]

# 21 five-element keep patterns from a 7-element set (indices to keep)
_KEEP_5_FROM_7 = [
    tuple(k for k in range(7) if k != i and k != j)
    for i in range(7) for j in range(i + 1, 7)
]

_TABLE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tables')
_five_tbl = None
_seven_tbl = None


def _load(filename, expected):
    """Load binary table from disk. Returns None if missing or wrong size."""
    path = os.path.join(_TABLE_DIR, filename)
    if not os.path.exists(path):
        return None
    tbl = array.array('H')
    with open(path, 'rb') as f:
        tbl.frombytes(f.read())
    return tbl if len(tbl) == expected else None


def _build_five():
    """Build rank table for all C(27,5)=80,730 five-card hands via Treys."""
    from gym_env import PokerEnv, WrappedEval
    ev = WrappedEval()
    to_c = PokerEnv.int_to_card
    tbl = array.array('H', [0] * FIVE_COUNT)
    B = _B
    for combo in combinations(range(DECK_SIZE), 5):
        hand = [to_c(combo[0]), to_c(combo[1])]
        board = [to_c(combo[2]), to_c(combo[3]), to_c(combo[4])]
        idx = B[combo[0]][1] + B[combo[1]][2] + B[combo[2]][3] + B[combo[3]][4] + B[combo[4]][5]
        tbl[idx] = ev.evaluate(hand, board)
    return tbl


def _build_seven():
    """Build 7-card table from 5-card table: best 5-of-7 for each combo."""
    five = get_five_table()
    tbl = array.array('H', [65535] * SEVEN_COUNT)
    B = _B
    keeps = _KEEP_5_FROM_7
    for combo in combinations(range(DECK_SIZE), 7):
        best = 65535
        for kp in keeps:
            sub = (combo[kp[0]], combo[kp[1]], combo[kp[2]], combo[kp[3]], combo[kp[4]])
            r = five[B[sub[0]][1] + B[sub[1]][2] + B[sub[2]][3] + B[sub[3]][4] + B[sub[4]][5]]
            if r < best:
                best = r
        idx = (B[combo[0]][1] + B[combo[1]][2] + B[combo[2]][3] + B[combo[3]][4]
               + B[combo[4]][5] + B[combo[5]][6] + B[combo[6]][7])
        tbl[idx] = best
    return tbl


def get_five_table():
    """Get the 5-card hand rank table (lazy-loaded from disk, fallback to build)."""
    global _five_tbl
    if _five_tbl is None:
        _five_tbl = _load('five_card_ranks.bin', FIVE_COUNT)
        if _five_tbl is None:
            _five_tbl = _build_five()
    return _five_tbl


def get_seven_table():
    """Get the 7-card hand rank table (lazy-loaded from disk, fallback to build)."""
    global _seven_tbl
    if _seven_tbl is None:
        _seven_tbl = _load('seven_card_ranks.bin', SEVEN_COUNT)
        if _seven_tbl is None:
            _seven_tbl = _build_seven()
    return _seven_tbl


def rank7(cards):
    """Hand rank for any 7 cards (2 hand + 5 board). Lower = better."""
    tbl = get_seven_table()
    s = sorted(cards)
    B = _B
    return tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
               + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]


def save_tables(directory=None):
    """Save both tables to disk as binary files."""
    d = directory or _TABLE_DIR
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, 'five_card_ranks.bin'), 'wb') as f:
        f.write(get_five_table().tobytes())
    with open(os.path.join(d, 'seven_card_ranks.bin'), 'wb') as f:
        f.write(get_seven_table().tobytes())
