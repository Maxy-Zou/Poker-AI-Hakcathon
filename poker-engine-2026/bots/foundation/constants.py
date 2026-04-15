from gym_env import PokerEnv

DECK_SIZE = 27
NUM_RANKS = 9
NUM_SUITS = 3
RANKS = "23456789A"
SUITS = "dhs"

ActionType = PokerEnv.ActionType
int_to_card = PokerEnv.int_to_card
int_card_to_str = PokerEnv.int_card_to_str

FOLD = ActionType.FOLD.value
RAISE = ActionType.RAISE.value
CHECK = ActionType.CHECK.value
CALL = ActionType.CALL.value
DISCARD = ActionType.DISCARD.value

PREFLOP = 0
FLOP = 1
TURN = 2
RIVER = 3

MAX_BET = PokerEnv.MAX_PLAYER_BET


def card_rank(card_int):
    """Rank index 0-8 (2=0, 3=1, ..., 9=7, A=8)."""
    return int(card_int) % NUM_RANKS


def card_suit(card_int):
    """Suit index 0-2 (d=0, h=1, s=2)."""
    return int(card_int) // NUM_RANKS
