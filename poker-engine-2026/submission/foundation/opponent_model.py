"""Opponent profiling with per-street tracking, sizing buckets, and decay."""


class OpponentProfile:
    """Tracks opponent tendencies across a match."""

    def __init__(self):
        self.hands_played = 0
        self.vpip_count = 0
        self.pfr_count = 0
        self.fold_to_bet_count = 0
        self.bet_faced_count = 0
        self.raise_count = 0
        self.call_count = 0
        self.check_count = 0
        self.check_raise_count = 0
        self._last_was_check = False
        self._hand_vpip_recorded = False
        self.raise_amount_sum = 0
        self.raise_amount_count = 0
        self.river_fold_count = 0
        self.river_bet_faced_count = 0
        self.preflop_fold_to_raise_count = 0.0
        self.preflop_raise_faced_count = 0.0

        # Per-street tracking
        self.street_raise_count = [0.0, 0.0, 0.0, 0.0]
        self.street_action_count = [0.0, 0.0, 0.0, 0.0]
        self.street_fold_count = [0.0, 0.0, 0.0, 0.0]
        self.street_bet_faced_count = [0.0, 0.0, 0.0, 0.0]

        # Sizing buckets: small <0.4, medium 0.4-0.7, large >0.7 pot
        self.small_bet_count = 0.0
        self.medium_bet_count = 0.0
        self.large_bet_count = 0.0

        # Decay tracking
        self._hands_since_decay = 0
        self._vpip_denom = 0.0

    @property
    def vpip(self):
        if self.hands_played < 10:
            return 0.50
        if self._vpip_denom < 1:
            return 0.50
        return self.vpip_count / self._vpip_denom

    @property
    def pfr(self):
        if self.hands_played < 10:
            return 0.25
        if self._vpip_denom < 1:
            return 0.25
        return self.pfr_count / self._vpip_denom

    @property
    def fold_to_bet(self):
        if self.bet_faced_count < 10:
            return 0.40
        return self.fold_to_bet_count / self.bet_faced_count

    @property
    def aggression_factor(self):
        if self.call_count < 5:
            return 1.0
        return self.raise_count / max(self.call_count, 1)

    @property
    def check_raise_freq(self):
        if self.check_count < 10:
            return 0.10
        return self.check_raise_count / max(self.check_count, 1)

    @property
    def avg_raise_size(self):
        if self.raise_amount_count < 5:
            return 10.0
        return self.raise_amount_sum / self.raise_amount_count

    @property
    def river_fold_to_bet(self):
        if self.river_bet_faced_count < 5:
            return 0.40
        return self.river_fold_count / self.river_bet_faced_count

    @property
    def preflop_fold_to_raise(self):
        if self.preflop_raise_faced_count < 5:
            return 0.45
        return self.preflop_fold_to_raise_count / self.preflop_raise_faced_count

    def street_aggression(self, street):
        """Aggression rate on a specific street."""
        s = min(street, 3)
        if self.street_action_count[s] < 5:
            return 1.0
        return self.street_raise_count[s] / max(self.street_action_count[s], 1)

    def street_fold_rate(self, street):
        """Fold rate on a specific street."""
        s = min(street, 3)
        if self.street_bet_faced_count[s] < 5:
            return 0.40
        return self.street_fold_count[s] / max(self.street_bet_faced_count[s], 1)

    @property
    def bet_sizing_tendency(self):
        """Returns 'small', 'medium', or 'large' based on most common sizing."""
        total = self.small_bet_count + self.medium_bet_count + self.large_bet_count
        if total < 5:
            return "medium"
        counts = {
            "small": self.small_bet_count,
            "medium": self.medium_bet_count,
            "large": self.large_bet_count,
        }
        return max(counts, key=counts.get)

    def new_hand(self):
        self.hands_played += 1
        self._vpip_denom += 1
        self._last_was_check = False
        self._hand_vpip_recorded = False

        # Exponential decay every 100 hands
        self._hands_since_decay += 1
        if self._hands_since_decay >= 100:
            self._apply_decay()
            self._hands_since_decay = 0

    def _apply_decay(self):
        """Multiply all counters by 0.8 to weight recent play more."""
        decay = 0.8
        self.vpip_count *= decay
        self.pfr_count *= decay
        self._vpip_denom *= decay
        self.fold_to_bet_count *= decay
        self.bet_faced_count *= decay
        self.raise_count *= decay
        self.call_count *= decay
        self.check_count *= decay
        self.check_raise_count *= decay
        self.raise_amount_sum *= decay
        self.raise_amount_count *= decay
        self.river_fold_count *= decay
        self.river_bet_faced_count *= decay
        self.preflop_fold_to_raise_count *= decay
        self.preflop_raise_faced_count *= decay
        self.small_bet_count *= decay
        self.medium_bet_count *= decay
        self.large_bet_count *= decay
        for s in range(4):
            self.street_raise_count[s] *= decay
            self.street_action_count[s] *= decay
            self.street_fold_count[s] *= decay
            self.street_bet_faced_count[s] *= decay

    def observe_action(self, action_name, street, facing_bet, raise_amount=0, pot_size=0):
        """Update profile based on observed opponent action."""
        s = min(street, 3)
        self.street_action_count[s] += 1

        if action_name == "RAISE":
            self.raise_count += 1
            self.street_raise_count[s] += 1
            if raise_amount > 0:
                self.raise_amount_sum += raise_amount
                self.raise_amount_count += 1
                # Sizing bucket
                if pot_size > 0:
                    ratio = raise_amount / pot_size
                    if ratio < 0.4:
                        self.small_bet_count += 1
                    elif ratio <= 0.7:
                        self.medium_bet_count += 1
                    else:
                        self.large_bet_count += 1
            if street == 0:
                self.pfr_count += 1
            if not self._hand_vpip_recorded:
                self.vpip_count += 1
                self._hand_vpip_recorded = True
            if self._last_was_check:
                self.check_raise_count += 1
        elif action_name == "CALL":
            self.call_count += 1
            if not self._hand_vpip_recorded:
                self.vpip_count += 1
                self._hand_vpip_recorded = True
        elif action_name == "CHECK":
            self.check_count += 1
            self._last_was_check = True
            return
        elif action_name == "FOLD":
            self.street_fold_count[s] += 1
            if facing_bet:
                self.fold_to_bet_count += 1
                if street == 3:
                    self.river_fold_count += 1
                if street == 0:
                    self.preflop_fold_to_raise_count += 1

        if facing_bet:
            self.bet_faced_count += 1
            self.street_bet_faced_count[s] += 1
            if street == 3:
                self.river_bet_faced_count += 1
            if street == 0:
                self.preflop_raise_faced_count += 1

        self._last_was_check = False
