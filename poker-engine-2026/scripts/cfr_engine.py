"""External Sampling MCCFR with CFR+ for the 27-card poker variant.

Trains a near-Nash equilibrium strategy via self-play.
The game tree uses card abstraction (equity buckets) and action abstraction
(fold, check/call, raise-half-pot, all-in).

Usage:
    python scripts/cfr_engine.py --iterations 10000000 --buckets 30 \
        --output submission/foundation/tables/cfr_strategy.json
"""

import argparse
import json
import os
import random
import sys
import time
from collections import defaultdict

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from submission.foundation.precompute import get_seven_table, _B

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DECK_SIZE = 27
MAX_BET = 100
SB_AMOUNT = 1
BB_AMOUNT = 2

# Abstract actions
A_FOLD = 0
A_CHECK_CALL = 1
A_RAISE_HALF = 2
A_ALL_IN = 3
NUM_ACTIONS = 4

ACTION_CHARS = ['f', 'c', 'r', 'a']

# ---------------------------------------------------------------------------
# Fast 7-card hand rank lookup
# ---------------------------------------------------------------------------

_tbl = None
_B_ref = _B


def _rank7(cards):
    """O(1) hand rank for 7 cards. Lower = better."""
    s = sorted(cards)
    B = _B_ref
    return _tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]


def _rank5_from7(two_hole, five_board):
    """Hand rank for 2 hole + 5 board."""
    return _rank7(list(two_hole) + list(five_board))


# ---------------------------------------------------------------------------
# Card Abstraction: equity bucketing
# ---------------------------------------------------------------------------

def compute_equity_river(my_cards, board, remaining):
    """Exact equity on river (5 community cards known)."""
    s = sorted(list(my_cards) + list(board))
    B = _B_ref
    my_rank = _tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                    + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]

    wins = 0.0
    ties = 0.0
    total = 0.0
    n = len(remaining)
    for i in range(n):
        for j in range(i + 1, n):
            s = sorted([remaining[i], remaining[j]] + list(board))
            opp_rank = _tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                            + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]
            if my_rank < opp_rank:
                wins += 1.0
            elif my_rank == opp_rank:
                ties += 1.0
            total += 1.0

    return (wins + ties * 0.5) / total if total > 0 else 0.5


def compute_equity_mc(my_cards, board, remaining, board_needed, num_sims=200):
    """Monte Carlo equity for flop/turn (samples runouts + opponent hands)."""
    total_needed = 2 + board_needed
    if len(remaining) < total_needed:
        return 0.5

    B = _B_ref
    comm = list(board)
    mc = list(my_cards)
    wins = 0
    ties = 0

    for _ in range(num_sims):
        sample = random.sample(remaining, total_needed)
        fb = comm + sample[2:]
        s = sorted(mc + fb)
        my_rank = _tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                        + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]
        s = sorted(sample[:2] + fb)
        opp_rank = _tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                        + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]
        if my_rank < opp_rank:
            wins += 1
        elif my_rank == opp_rank:
            ties += 1

    return (wins + ties * 0.5) / num_sims if num_sims > 0 else 0.5


def equity_to_bucket(equity, num_buckets):
    """Map equity float [0,1] to bucket id [0, num_buckets-1]."""
    return min(int(equity * num_buckets), num_buckets - 1)


# ---------------------------------------------------------------------------
# Optimal discard (fast version for training)
# ---------------------------------------------------------------------------

def best_discard(five_cards, board):
    """Pick best 2 cards to keep from 5, given the full 5-card board.

    Returns (card1, card2) — the two cards to keep.
    """
    B = _B_ref
    best_rank = 65535
    best_keep = (five_cards[0], five_cards[1])
    for i in range(5):
        for j in range(i + 1, 5):
            s = sorted([five_cards[i], five_cards[j]] + list(board))
            rank = _tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                        + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]
            if rank < best_rank:
                best_rank = rank
                best_keep = (five_cards[i], five_cards[j])
    return best_keep


# ---------------------------------------------------------------------------
# Game State for CFR traversal
# ---------------------------------------------------------------------------

class CFRGameState:
    """Lightweight game state for CFR training.

    Faithfully replicates gym_env.py rules.
    """
    __slots__ = ['street', 'bets', 'player_cards', 'community_cards',
                 'discard_done', 'acting_player', 'history',
                 'sb_player', 'min_raise', 'last_street_bet',
                 'terminal', 'winner', 'num_buckets', '_bucket_cache']

    def __init__(self, cards, num_buckets, sb_player=0):
        self.street = 0
        self.bets = [SB_AMOUNT, BB_AMOUNT]
        # Deal: 5 cards each + 5 community
        self.player_cards = [list(cards[:5]), list(cards[5:10])]
        self.community_cards = list(cards[10:15])
        self.discard_done = [False, False]
        self.acting_player = sb_player  # SB acts first preflop
        self.sb_player = sb_player
        self.history = ""
        self.min_raise = BB_AMOUNT
        self.last_street_bet = 0
        self.terminal = False
        self.winner = None
        self.num_buckets = num_buckets
        self._bucket_cache = None

    def copy(self):
        s = CFRGameState.__new__(CFRGameState)
        s.street = self.street
        s.bets = list(self.bets)
        s.player_cards = [list(self.player_cards[0]), list(self.player_cards[1])]
        s.community_cards = list(self.community_cards)
        s.discard_done = list(self.discard_done)
        s.acting_player = self.acting_player
        s.sb_player = self.sb_player
        s.history = self.history
        s.min_raise = self.min_raise
        s.last_street_bet = self.last_street_bet
        s.terminal = self.terminal
        s.winner = self.winner
        s.num_buckets = self.num_buckets
        s._bucket_cache = self._bucket_cache  # Shared reference (read-only)
        return s

    def visible_community(self):
        if self.street == 0:
            return []
        return self.community_cards[:self.street + 2]

    def get_legal_abstract_actions(self):
        """Return list of legal abstract action indices."""
        p = self.acting_player
        opp = 1 - p

        # Check if discard phase
        if self.street == 1 and not self.discard_done[p]:
            return []  # Discard is handled automatically, not an action choice

        actions = []

        can_check = self.bets[p] >= self.bets[opp]
        can_call = self.bets[p] < self.bets[opp]
        max_raise_amt = MAX_BET - max(self.bets)
        can_raise = max_raise_amt > 0 and max_raise_amt >= self.min_raise

        # FOLD: only if facing a bet
        if can_call:
            actions.append(A_FOLD)

        # CHECK or CALL
        actions.append(A_CHECK_CALL)

        # RAISE_HALF and ALL_IN
        if can_raise:
            actions.append(A_RAISE_HALF)
            actions.append(A_ALL_IN)

        return actions

    def _compute_raise_amount(self, abstract_action):
        """Convert abstract raise to concrete amount."""
        pot = self.bets[0] + self.bets[1]
        max_raise_amt = MAX_BET - max(self.bets)

        if abstract_action == A_RAISE_HALF:
            amt = max(pot // 2, self.min_raise)
            return min(amt, max_raise_amt)
        elif abstract_action == A_ALL_IN:
            return max_raise_amt
        return 0

    def apply_action(self, abstract_action):
        """Apply abstract action, return new state."""
        new_state = self.copy()
        p = new_state.acting_player
        opp = 1 - p

        new_state.history += ACTION_CHARS[abstract_action]

        if abstract_action == A_FOLD:
            new_state.terminal = True
            new_state.winner = opp
            return new_state

        if abstract_action == A_CHECK_CALL:
            if new_state.bets[p] < new_state.bets[opp]:
                # Call
                new_state.bets[p] = new_state.bets[opp]
                # Check if this ends the street
                if not (new_state.street == 0
                        and p == new_state.sb_player
                        and new_state.bets[p] == BB_AMOUNT):
                    new_state._next_street()
                    return new_state
            else:
                # Check
                # Street ends when last-to-act checks
                if new_state.street == 0 and p != new_state.sb_player:
                    # BB checks preflop -> next street
                    new_state._next_street()
                    return new_state
                elif new_state.street >= 1 and p == new_state.sb_player:
                    # SB checks post-flop -> next street
                    new_state._next_street()
                    return new_state

            # Otherwise, switch acting player
            new_state.acting_player = opp
            return new_state

        # RAISE_HALF or ALL_IN
        raise_amt = new_state._compute_raise_amount(abstract_action)
        new_state.bets[p] = new_state.bets[opp] + raise_amt

        # Update min_raise
        raise_so_far = new_state.bets[opp] - new_state.last_street_bet
        max_raise_remaining = MAX_BET - max(new_state.bets)
        new_state.min_raise = min(raise_so_far + raise_amt, max_raise_remaining)

        new_state.acting_player = opp
        return new_state

    def _next_street(self):
        """Advance to next street."""
        self.street += 1
        self.min_raise = BB_AMOUNT
        self.last_street_bet = self.bets[0]  # bets should be equal
        self.history += "/"

        # On flop (street 1), do discard phase first
        if self.street == 1:
            self._do_discards()

        if self.street > 3:
            # Showdown
            self.terminal = True
            self.winner = self._determine_winner()
            return

        # Post-flop: BB acts first
        self.acting_player = 1 - self.sb_player

    def _do_discards(self):
        """Both players optimally discard on the flop."""
        board = self.community_cards  # Full 5-card board known for discard optimization
        for p in range(2):
            if not self.discard_done[p] and len(self.player_cards[p]) == 5:
                keep = best_discard(self.player_cards[p], board)
                self.player_cards[p] = list(keep)
                self.discard_done[p] = True

    def _determine_winner(self):
        """Determine winner at showdown. Returns 0, 1, or -1 (tie)."""
        board = self.community_cards
        r0 = _rank5_from7(self.player_cards[0], board)
        r1 = _rank5_from7(self.player_cards[1], board)
        if r0 < r1:
            return 0
        elif r1 < r0:
            return 1
        return -1

    def payoff(self, player):
        """Return payoff for player (chips won/lost)."""
        if self.winner == player:
            return min(self.bets)
        elif self.winner == 1 - player:
            return -min(self.bets)
        else:
            # Tie
            return 0

    def precompute_buckets(self):
        """Precompute equity buckets for all streets for both players.

        Called once per deal. Uses the SAME equity computation as runtime
        to ensure bucket assignments match between training and play.
        """
        B = _B_ref
        board = self.community_cards  # Full 5-card board

        # After discard, each player keeps best 2 from 5
        kept = [None, None]
        for p in range(2):
            if len(self.player_cards[p]) == 5:
                kept[p] = list(best_discard(self.player_cards[p], board))
            else:
                kept[p] = list(self.player_cards[p])

        self._bucket_cache = [[0] * 4, [0] * 4]

        for p in range(2):
            five = self.player_cards[p]  # Original 5 cards
            two = kept[p]  # Best 2 to keep

            # Dead cards: only what THIS player knows (their own 5 cards)
            own_dead = set(five)

            # Street 0 (Preflop): MC equity matching runtime preflop_equity()
            # Simulates: random board, both players keep best 2 from 5
            pool = [c for c in range(DECK_SIZE) if c not in own_dead]
            wins = 0
            ties = 0
            num_sims = 80  # Slightly less than runtime (100) for speed
            for _ in range(num_sims):
                if len(pool) < 10:
                    break
                sample = random.sample(pool, 10)
                opp_5 = sample[:5]
                sim_board = sample[5:]
                hero_keep = best_discard(five, sim_board)
                opp_keep = best_discard(opp_5, sim_board)
                s = sorted(list(hero_keep) + sim_board)
                my_rank = _tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                               + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]
                s = sorted(list(opp_keep) + sim_board)
                opp_rank = _tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                                + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]
                if my_rank < opp_rank:
                    wins += 1
                elif my_rank == opp_rank:
                    ties += 1
            equity = (wins + ties * 0.5) / num_sims if num_sims > 0 else 0.5
            self._bucket_cache[p][0] = equity_to_bucket(equity, self.num_buckets)

            # Streets 1-3: exact equity using only VISIBLE community cards
            for street in range(1, 4):
                num_comm = street + 2  # 3, 4, or 5
                visible = board[:num_comm]
                remaining = [c for c in range(DECK_SIZE)
                             if c not in own_dead and c not in set(visible)]
                n = len(remaining)
                board_needed = 5 - num_comm

                s = sorted(two + board)  # Use full board for my rank cache
                if board_needed == 0:
                    # River: exact enumeration over opponent hands only
                    s = sorted(two + visible)
                    my_rank = _tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                                   + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]
                    wins = 0.0
                    ties = 0.0
                    total = 0.0
                    for i in range(n):
                        for j in range(i + 1, n):
                            s = sorted([remaining[i], remaining[j]] + visible)
                            opp_rank = _tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                                           + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]
                            if my_rank < opp_rank:
                                wins += 1.0
                            elif my_rank == opp_rank:
                                ties += 1.0
                            total += 1.0
                    equity = (wins + ties * 0.5) / total if total > 0 else 0.5

                elif board_needed == 1:
                    # Turn: enumerate opp hands × 1 river card
                    wins = 0.0
                    ties = 0.0
                    total = 0.0
                    for i in range(n):
                        for j in range(i + 1, n):
                            for k in range(n):
                                if k == i or k == j:
                                    continue
                                fb = list(visible) + [remaining[k]]
                                s = sorted(two + fb)
                                my_rank = _tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                                               + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]
                                s = sorted([remaining[i], remaining[j]] + fb)
                                opp_rank = _tbl[B[s[0]][1] + B[s[1]][2] + B[s[2]][3] + B[s[3]][4]
                                               + B[s[4]][5] + B[s[5]][6] + B[s[6]][7]]
                                if my_rank < opp_rank:
                                    wins += 1.0
                                elif my_rank == opp_rank:
                                    ties += 1.0
                                total += 1.0
                    equity = (wins + ties * 0.5) / total if total > 0 else 0.5

                else:
                    # Flop: MC sampling for speed (exact is O(n^4))
                    equity = compute_equity_mc(two, visible, remaining, board_needed, num_sims=150)

                self._bucket_cache[p][street] = equity_to_bucket(equity, self.num_buckets)

    def get_bucket(self, player):
        """Look up precomputed bucket for player at current street."""
        return self._bucket_cache[player][self.street]

    def infoset_key(self):
        """Build information set key for acting player."""
        p = self.acting_player
        pos = "SB" if p == self.sb_player else "BB"
        bucket = self.get_bucket(p)
        return f"{pos}:{self.street}:{bucket}:{self.history}"


# ---------------------------------------------------------------------------
# MCCFR Trainer
# ---------------------------------------------------------------------------

class MCCFRTrainer:
    """External Sampling MCCFR with CFR+ regret updates."""

    def __init__(self, num_buckets=30):
        self.num_buckets = num_buckets
        # regret_sum[infoset_key] = [regret_per_action]
        self.regret_sum = defaultdict(lambda: [0.0] * NUM_ACTIONS)
        # strategy_sum[infoset_key] = [cumulative_strategy_per_action]
        self.strategy_sum = defaultdict(lambda: [0.0] * NUM_ACTIONS)
        self.iterations = 0

    def get_strategy(self, infoset_key, legal_actions):
        """Compute current strategy via regret matching."""
        regrets = self.regret_sum[infoset_key]
        strategy = [0.0] * NUM_ACTIONS
        normalizing_sum = 0.0

        for a in legal_actions:
            strategy[a] = max(regrets[a], 0.0)
            normalizing_sum += strategy[a]

        if normalizing_sum > 0:
            for a in legal_actions:
                strategy[a] /= normalizing_sum
        else:
            # Uniform over legal actions
            prob = 1.0 / len(legal_actions)
            for a in legal_actions:
                strategy[a] = prob

        return strategy

    def cfr_traverse(self, state, traverser, depth=0):
        """External sampling MCCFR traversal.

        Returns the counterfactual value for the traverser.
        """
        if state.terminal:
            return state.payoff(traverser)

        # Safety: cap recursion depth (game should never go this deep)
        if depth > 100:
            return 0.0

        acting = state.acting_player
        legal_actions = state.get_legal_abstract_actions()

        if not legal_actions:
            # This shouldn't happen in a well-formed game tree
            return 0.0

        infoset_key = state.infoset_key()
        strategy = self.get_strategy(infoset_key, legal_actions)

        if acting == traverser:
            # Traverse all actions for the traverser
            action_values = [0.0] * NUM_ACTIONS
            for a in legal_actions:
                next_state = state.apply_action(a)
                action_values[a] = self.cfr_traverse(next_state, traverser, depth + 1)

            # Compute node value
            node_value = sum(strategy[a] * action_values[a] for a in legal_actions)

            # Update regrets (CFR+: clamp to 0)
            for a in legal_actions:
                regret = action_values[a] - node_value
                self.regret_sum[infoset_key][a] = max(
                    self.regret_sum[infoset_key][a] + regret, 0.0
                )

            # Accumulate strategy
            for a in legal_actions:
                self.strategy_sum[infoset_key][a] += strategy[a]

            return node_value

        else:
            # Sample one action for opponent (external sampling)
            r = random.random()
            cumulative = 0.0
            chosen_action = legal_actions[-1]
            for a in legal_actions:
                cumulative += strategy[a]
                if r < cumulative:
                    chosen_action = a
                    break

            next_state = state.apply_action(chosen_action)
            return self.cfr_traverse(next_state, traverser, depth + 1)

    def train(self, num_iterations, checkpoint_interval=100000, output_path=None):
        """Run MCCFR training loop."""
        start_time = time.time()

        for i in range(1, num_iterations + 1):
            # Shuffle deck
            cards = list(range(DECK_SIZE))
            random.shuffle(cards)

            # Alternate SB position each iteration
            sb_player = i % 2

            state = CFRGameState(cards, self.num_buckets, sb_player)
            state.precompute_buckets()

            # Traverse for both players
            for traverser in range(2):
                self.cfr_traverse(state, traverser)

            self.iterations = i

            if i % checkpoint_interval == 0:
                elapsed = time.time() - start_time
                n_infosets = len(self.strategy_sum)
                iters_per_sec = i / elapsed if elapsed > 0 else 0
                print(f"  Iteration {i:,} | {n_infosets:,} info sets | "
                      f"{iters_per_sec:,.0f} iter/s | {elapsed:.1f}s elapsed")

                if output_path:
                    self.save_strategy(output_path + f".checkpoint_{i}")

        elapsed = time.time() - start_time
        print(f"\nTraining complete: {num_iterations:,} iterations in {elapsed:.1f}s")
        print(f"  Info sets: {len(self.strategy_sum):,}")
        print(f"  Avg iter/s: {num_iterations / elapsed:,.0f}")

    def get_average_strategy(self):
        """Extract the average strategy (Nash approximation)."""
        avg_strategy = {}

        for key, cumulative in self.strategy_sum.items():
            total = sum(cumulative)
            if total > 0:
                probs = [c / total for c in cumulative]
            else:
                probs = [0.0] * NUM_ACTIONS
            avg_strategy[key] = probs

        return avg_strategy

    def save_strategy(self, path):
        """Save average strategy as JSON."""
        strategy = self.get_average_strategy()
        os.makedirs(os.path.dirname(path) if os.path.dirname(path) else '.', exist_ok=True)
        with open(path, 'w') as f:
            json.dump(strategy, f)
        print(f"  Strategy saved to {path} ({len(strategy)} info sets)")

    def print_stats(self):
        """Print strategy statistics."""
        strategy = self.get_average_strategy()
        print(f"\n--- Strategy Stats ---")
        print(f"Total info sets: {len(strategy)}")

        # Count by position and street
        by_street = defaultdict(int)
        for key in strategy:
            parts = key.split(':')
            if len(parts) >= 2:
                by_street[int(parts[1])] += 1

        street_names = {0: 'Preflop', 1: 'Flop', 2: 'Turn', 3: 'River'}
        for s in sorted(by_street):
            print(f"  {street_names.get(s, f'Street {s}')}: {by_street[s]} info sets")

        # Sample some strategies
        print(f"\nSample strategies:")
        samples = list(strategy.items())[:10]
        for key, probs in samples:
            action_labels = ['fold', 'cc', 'raise', 'allin']
            probs_str = ' '.join(f'{action_labels[i]}={p:.2f}' for i, p in enumerate(probs) if p > 0.001)
            print(f"  {key}: {probs_str}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    global _tbl

    parser = argparse.ArgumentParser(description='MCCFR Training for Poker')
    parser.add_argument('--iterations', type=int, default=1000000,
                        help='Number of training iterations')
    parser.add_argument('--buckets', type=int, default=30,
                        help='Number of equity buckets per street')
    parser.add_argument('--output', type=str,
                        default='submission/foundation/tables/cfr_strategy.json',
                        help='Output path for strategy file')
    parser.add_argument('--checkpoint-interval', type=int, default=100000,
                        help='Checkpoint every N iterations')
    args = parser.parse_args()

    print("Loading hand rank tables...")
    _tbl = get_seven_table()
    print(f"  7-card table loaded ({len(_tbl)} entries)")

    print(f"\nStarting MCCFR training:")
    print(f"  Iterations: {args.iterations:,}")
    print(f"  Buckets: {args.buckets}")
    print(f"  Output: {args.output}")

    trainer = MCCFRTrainer(num_buckets=args.buckets)
    trainer.train(args.iterations,
                  checkpoint_interval=args.checkpoint_interval,
                  output_path=args.output)

    trainer.save_strategy(args.output)
    trainer.print_stats()


if __name__ == '__main__':
    main()
