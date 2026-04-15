"""CFR strategy lookup for runtime use.

Loads a precomputed strategy table and provides action selection.
"""

import json
import os
import random

from submission.foundation.constants import FOLD, RAISE, CHECK, CALL

# Abstract action IDs (must match cfr_engine.py)
A_FOLD = 0
A_CHECK_CALL = 1
A_RAISE_HALF = 2
A_ALL_IN = 3

ACTION_CHARS = {
    'FOLD': 'f', 'RAISE': 'r', 'CALL': 'c', 'CHECK': 'c',
    'None': '', '': ''
}


def load_strategy(path=None):
    """Load CFR strategy from JSON file.

    Returns dict mapping infoset_key -> [prob_fold, prob_cc, prob_raise, prob_allin].
    """
    if path is None:
        path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            'tables', 'cfr_strategy.json'
        )

    if not os.path.exists(path):
        return {}

    with open(path, 'r') as f:
        return json.load(f)


def build_history_key(action_log):
    """Convert list of (street, action_name) tuples to CFR history string.

    action_log: list of action strings like 'RAISE', 'CHECK', 'CALL', 'FOLD'
    grouped by street using '/' separator.
    """
    return action_log  # History is built incrementally by the bot


def get_cfr_action(strategy, infoset_key, state):
    """Look up CFR strategy and return (action_type, raise_amount).

    Falls back to check/call if infoset not found.
    """
    probs = strategy.get(infoset_key)

    if probs is None:
        # Fallback: check if possible, else call
        if state.valid_actions[CHECK]:
            return (CHECK, 0)
        if state.valid_actions[CALL]:
            return (CALL, 0)
        return (FOLD, 0)

    # Get legal abstract actions
    legal = []
    can_call = state.continue_cost > 0
    can_check = not can_call
    can_raise = state.valid_actions[RAISE]

    if can_call:
        legal.append(A_FOLD)
    legal.append(A_CHECK_CALL)
    if can_raise:
        legal.append(A_RAISE_HALF)
        legal.append(A_ALL_IN)

    # Normalize probabilities over legal actions
    total = sum(probs[a] for a in legal)
    if total <= 0:
        # Uniform fallback
        total = len(legal)
        norm_probs = {a: 1.0 / total for a in legal}
    else:
        norm_probs = {a: probs[a] / total for a in legal}

    # Sample action
    r = random.random()
    cumulative = 0.0
    chosen = legal[-1]
    for a in legal:
        cumulative += norm_probs[a]
        if r < cumulative:
            chosen = a
            break

    # Map abstract action to concrete
    return _map_to_concrete(chosen, state)


def _map_to_concrete(abstract_action, state):
    """Convert abstract CFR action to (action_type, raise_amount)."""
    if abstract_action == A_FOLD:
        return (FOLD, 0)

    if abstract_action == A_CHECK_CALL:
        if state.continue_cost > 0:
            return (CALL, 0)
        return (CHECK, 0)

    if abstract_action == A_RAISE_HALF:
        amt = max(state.pot_size // 2, state.min_raise)
        amt = min(amt, state.max_raise)
        return (RAISE, amt)

    if abstract_action == A_ALL_IN:
        return (RAISE, state.max_raise)

    # Fallback
    return (CHECK, 0) if state.valid_actions[CHECK] else (CALL, 0)
