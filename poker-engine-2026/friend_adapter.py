"""Adapter: wraps a Poker-AI-Competition PokerBot as a poker-engine-2026 Agent.

Handles card encoding translation, action type mapping, and info_set construction.

Card encodings:
  Engine:  card = rank_idx + suit_idx * 9   (ranks 2-9,A; suits d,h,s)
  Friend:  card = rank_idx * 3 + suit_idx   (ranks 2-9,A; suits c,d,s)
  Suit labels differ but indices are mapped 1:1 (preserves suit groupings).
"""
import os
import sys

# Add friend's codebase to import path
_FRIEND_DIR = os.path.join(os.path.dirname(__file__), "..", "Poker-AI-Competition")
if os.path.isdir(_FRIEND_DIR) and _FRIEND_DIR not in sys.path:
    sys.path.insert(0, os.path.abspath(_FRIEND_DIR))

from agents.agent import Agent
from engine.game_state import Phase, ActionType as FriendActionType, Action as FriendAction
from bot_factory import create_bot_by_name, BOT_NAMES

# Engine action constants
FOLD, RAISE, CHECK, CALL, DISCARD = 0, 1, 2, 3, 4
MAX_STACK = 100

# Street-to-Phase mapping (friend has no preflop bet phase; use FLOP_BET as fallback)
_STREET_TO_PHASE = {
    0: Phase.FLOP_BET,
    1: Phase.FLOP_BET,
    2: Phase.TURN_BET,
    3: Phase.RIVER_BET,
}


def _engine_to_friend(card):
    """Convert engine card int to friend card int."""
    rank = card % 9
    suit = card // 9
    return rank * 3 + suit


def _friend_to_engine(card):
    """Convert friend card int to engine card int."""
    rank = card // 3
    suit = card % 3
    return rank + suit * 9


class FriendBotAdapter(Agent):
    """Wraps a Poker-AI-Competition PokerBot for the poker-engine-2026 match runner."""

    # Set via class attribute before .run(), or override in subclass
    BOT_NAME = os.environ.get("FRIEND_BOT_NAME", "RangeAware")

    def __init__(self, stream=True):
        super().__init__(stream)
        self.bot = create_bot_by_name(self.BOT_NAME, seed=42)
        self._hand_number = -1
        self._prev_street = -1
        self._round_start_my_bet = 0
        self._round_start_opp_bet = 0

    def __name__(self):
        return f"Friend_{self.bot.name}"

    def act(self, observation, reward, terminated, truncated, info):
        try:
            hand_num = info.get("hand_number", 0)

            # New hand: call hand_start
            if hand_num != self._hand_number:
                self._hand_number = hand_num
                self._prev_street = -1
                self._round_start_my_bet = 0
                self._round_start_opp_bet = 0
                my_cards = [c for c in observation["my_cards"] if c != -1]
                self.bot.hand_start([_engine_to_friend(c) for c in my_cards])

            street = observation["street"]
            my_bet = observation["my_bet"]
            opp_bet = observation["opp_bet"]

            # Track round transitions for per-round bet calculation
            if street != self._prev_street:
                self._round_start_my_bet = my_bet
                self._round_start_opp_bet = opp_bet
                self._prev_street = street

            # Filter valid cards (remove -1 sentinels)
            my_cards = [c for c in observation["my_cards"] if c != -1]
            community = [c for c in observation["community_cards"] if c != -1]
            my_discards = [c for c in observation["my_discarded_cards"] if c != -1]
            opp_discards = [c for c in observation["opp_discarded_cards"] if c != -1]

            my_bet_round = my_bet - self._round_start_my_bet
            opp_bet_round = opp_bet - self._round_start_opp_bet

            # Build info_set for friend's bot
            info_set = {
                "hole_cards": [_engine_to_friend(c) for c in my_cards],
                "board": [_engine_to_friend(c) for c in community],
                "my_discards": [_engine_to_friend(c) for c in my_discards],
                "opp_discards": [_engine_to_friend(c) for c in opp_discards],
                "pot": observation["pot_size"],
                "my_stack": MAX_STACK - my_bet,
                "opp_stack": MAX_STACK - opp_bet,
                "my_bet_this_round": my_bet_round,
                "opp_bet_this_round": opp_bet_round,
                "current_bet": opp_bet_round,
                "valid_actions": self._map_valid_actions(observation["valid_actions"]),
                "max_pot_bet": observation["max_raise"],
                "action_history": [],
                "player": 0,
                "to_act": 0,
                "folded": [False, False],
                "dealer": observation.get("blind_position", 0),
                "phase": Phase.FLOP_DISCARD if observation["valid_actions"][DISCARD] else _STREET_TO_PHASE.get(street, Phase.FLOP_BET),
            }

            # --- Discard phase ---
            if observation["valid_actions"][DISCARD]:
                discards_friend = self.bot.choose_discard(info_set)
                # Map discarded cards back to engine encoding
                discards_engine = set(_friend_to_engine(c) for c in discards_friend)
                keep_indices = [i for i, c in enumerate(my_cards) if c not in discards_engine]
                if len(keep_indices) == 2:
                    return (DISCARD, 0, keep_indices[0], keep_indices[1])
                return (DISCARD, 0, 0, 1)

            # --- Preflop: auto-play (friend's framework has no preflop betting) ---
            if street == 0:
                valid = observation["valid_actions"]
                if valid[CHECK]:
                    return (CHECK, 0, 0, 0)
                if valid[CALL]:
                    return (CALL, 0, 0, 0)
                return (FOLD, 0, 0, 0)

            # --- Postflop betting: delegate to friend's bot ---
            action = self.bot.choose_action(info_set)
            return self._map_action_to_engine(action, observation)

        except Exception as e:
            self.logger.error(f"FriendAdapter error: {e}")
            import traceback
            self.logger.error(traceback.format_exc())
            return (FOLD, 0, 0, 0)

    def observe(self, observation, reward, terminated, truncated, info):
        if terminated:
            try:
                self.bot.notify_result({"reward": reward})
            except Exception:
                pass

    def _map_valid_actions(self, engine_valid):
        """Convert engine boolean array [fold,raise,check,call,discard] to friend ActionType list."""
        actions = []
        if engine_valid[0]:
            actions.append(FriendActionType.FOLD)
        if engine_valid[2]:
            actions.append(FriendActionType.CHECK)
        if engine_valid[3]:
            actions.append(FriendActionType.CALL)
        if engine_valid[1]:
            actions.append(FriendActionType.BET)
            actions.append(FriendActionType.RAISE)
            actions.append(FriendActionType.ALL_IN)
        return actions

    def _map_action_to_engine(self, friend_action, observation):
        """Convert friend Action to engine (action_type, raise_amount, 0, 0)."""
        at = friend_action.action_type
        amt = friend_action.amount

        if at == FriendActionType.FOLD:
            return (FOLD, 0, 0, 0)
        if at == FriendActionType.CHECK:
            return (CHECK, 0, 0, 0)
        if at == FriendActionType.CALL:
            return (CALL, 0, 0, 0)
        if at in (FriendActionType.BET, FriendActionType.RAISE):
            # Clamp to engine's min/max raise
            clamped = max(observation["min_raise"], min(amt, observation["max_raise"]))
            return (RAISE, clamped, 0, 0)
        if at == FriendActionType.ALL_IN:
            return (RAISE, observation["max_raise"], 0, 0)

        return (FOLD, 0, 0, 0)
