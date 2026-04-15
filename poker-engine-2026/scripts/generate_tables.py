#!/usr/bin/env python3
"""Generate precomputed hand rank tables for the 27-card poker deck.

Creates two binary files per location (bots/ and submission/):
  five_card_ranks.bin  — C(27,5) = 80,730 entries (161 KB)
  seven_card_ranks.bin — C(27,7) = 888,030 entries (1.78 MB)

Run once during development. Tables are loaded by the bot at runtime.

Usage:
    cd poker-engine-2026
    source pokerenv/bin/activate
    python scripts/generate_tables.py
"""

import os
import sys
import time

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bots.foundation.precompute import (
    get_five_table, get_seven_table, save_tables,
    FIVE_COUNT, SEVEN_COUNT, _B, rank7,
)


def validate_tables():
    """Spot-check precomputed tables against the Treys evaluator."""
    from gym_env import PokerEnv, WrappedEval
    import random

    ev = WrappedEval()
    to_c = PokerEnv.int_to_card
    errors = 0

    # Test 100 random 7-card hands
    all_cards = list(range(27))
    for _ in range(100):
        cards = random.sample(all_cards, 7)
        hand = [to_c(cards[0]), to_c(cards[1])]
        board = [to_c(c) for c in cards[2:]]
        expected = ev.evaluate(hand, board)
        got = rank7(cards)
        if got != expected:
            errors += 1
            print(f"  MISMATCH: cards={cards} expected={expected} got={got}")

    return errors


def main():
    print("Generating precomputed hand rank tables...")
    print(f"  5-card table: {FIVE_COUNT:,} entries")
    print(f"  7-card table: {SEVEN_COUNT:,} entries")
    print()

    # Build 5-card table
    t0 = time.time()
    five = get_five_table()
    t1 = time.time()
    print(f"5-card table built in {t1 - t0:.1f}s ({len(five):,} entries, {len(five) * 2:,} bytes)")

    # Build 7-card table
    t0 = time.time()
    seven = get_seven_table()
    t1 = time.time()
    print(f"7-card table built in {t1 - t0:.1f}s ({len(seven):,} entries, {len(seven) * 2:,} bytes)")
    print()

    # Validate
    print("Validating against Treys evaluator (100 random hands)...")
    errors = validate_tables()
    if errors:
        print(f"  FAILED: {errors} mismatches!")
        sys.exit(1)
    print("  All checks passed.")
    print()

    # Save to both locations
    bots_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            'bots', 'foundation', 'tables')
    sub_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           'submission', 'foundation', 'tables')

    save_tables(bots_dir)
    print(f"Saved to {bots_dir}")

    save_tables(sub_dir)
    print(f"Saved to {sub_dir}")

    print()
    print("Done! Tables are ready for use.")


if __name__ == '__main__':
    main()
