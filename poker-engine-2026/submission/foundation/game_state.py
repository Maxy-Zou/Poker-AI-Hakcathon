from dataclasses import dataclass
from typing import List

from submission.foundation.constants import DISCARD


@dataclass(frozen=True)
class GameState:
    street: int
    my_cards: List[int]
    community_cards: List[int]
    my_bet: int
    opp_bet: int
    my_discarded: List[int]
    opp_discarded: List[int]
    min_raise: int
    max_raise: int
    valid_actions: List[int]
    pot_size: int
    blind_position: int
    opp_last_action: str
    time_left: float
    continue_cost: int
    pot_odds: float
    is_discard_phase: bool

    @staticmethod
    def from_observation(obs, info=None):
        my_cards = [int(c) for c in obs["my_cards"] if int(c) != -1]
        community_cards = [int(c) for c in obs["community_cards"] if int(c) != -1]
        my_discarded = [int(c) for c in obs.get("my_discarded_cards", []) if int(c) != -1]
        opp_discarded = [int(c) for c in obs.get("opp_discarded_cards", []) if int(c) != -1]

        my_bet = int(obs["my_bet"])
        opp_bet = int(obs["opp_bet"])
        min_raise = int(obs["min_raise"])
        max_raise = int(obs["max_raise"])
        pot_size = int(obs["pot_size"])
        valid_actions = [int(v) for v in obs["valid_actions"]]

        continue_cost = max(0, opp_bet - my_bet)
        pot_odds = continue_cost / (continue_cost + pot_size) if continue_cost > 0 else 0.0
        is_discard = bool(valid_actions[DISCARD])

        return GameState(
            street=int(obs["street"]),
            my_cards=my_cards,
            community_cards=community_cards,
            my_bet=my_bet,
            opp_bet=opp_bet,
            my_discarded=my_discarded,
            opp_discarded=opp_discarded,
            min_raise=min_raise,
            max_raise=max_raise,
            valid_actions=valid_actions,
            pot_size=pot_size,
            blind_position=int(obs.get("blind_position", 0)),
            opp_last_action=str(obs.get("opp_last_action", "None")),
            time_left=float(obs.get("time_left", 500.0)),
            continue_cost=continue_cost,
            pot_odds=pot_odds,
            is_discard_phase=is_discard,
        )
