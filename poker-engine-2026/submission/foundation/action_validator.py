from submission.foundation.constants import FOLD, RAISE, CHECK, CALL, DISCARD


def validate_action(action_type, raise_amount, keep1, keep2, state):
    """Validate action and return safe (action_type, raise_amount, keep1, keep2).

    Fallback chain prevents accidental folds from invalid actions.
    """
    valid = state.valid_actions

    if action_type == DISCARD and valid[DISCARD]:
        k1, k2 = int(keep1), int(keep2)
        if k1 == k2 or not (0 <= k1 <= 4) or not (0 <= k2 <= 4):
            k1, k2 = 0, 1
        return (DISCARD, 0, k1, k2)

    if action_type == RAISE and valid[RAISE]:
        amt = int(raise_amount)
        amt = max(amt, state.min_raise)
        amt = min(amt, state.max_raise)
        if amt >= state.min_raise:
            return (RAISE, amt, 0, 0)

    if action_type == CALL and valid[CALL]:
        return (CALL, 0, 0, 0)

    if action_type == CHECK and valid[CHECK]:
        return (CHECK, 0, 0, 0)

    if action_type == FOLD and valid[FOLD]:
        return (FOLD, 0, 0, 0)

    # Fallback: CHECK > CALL > FOLD (never accidentally fold)
    if valid[CHECK]:
        return (CHECK, 0, 0, 0)
    if valid[CALL]:
        return (CALL, 0, 0, 0)
    return (FOLD, 0, 0, 0)
