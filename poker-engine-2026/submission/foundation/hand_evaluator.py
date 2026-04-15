from gym_env import WrappedEval, PokerEnv

_evaluator = None


def get_evaluator():
    global _evaluator
    if _evaluator is None:
        _evaluator = WrappedEval()
    return _evaluator


def evaluate_hand(hand_ints, board_ints):
    """Evaluate a 2-card hand against a 5-card board. Lower rank = better."""
    ev = get_evaluator()
    hand = [PokerEnv.int_to_card(c) for c in hand_ints]
    board = [PokerEnv.int_to_card(c) for c in board_ints]
    return ev.evaluate(hand, board)
