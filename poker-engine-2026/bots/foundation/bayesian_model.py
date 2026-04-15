"""Bayesian opponent adaptation for fast convergence.

Uses archetype priors from tournament data to make informed decisions
from hand 1, instead of waiting 30 hands for hard classification.
"""

ARCHETYPES = {
    "foldy": {"prior": 0.21, "vpip": 0.35, "ftb": 0.55, "agg": 0.8},
    "balanced": {"prior": 0.36, "vpip": 0.55, "ftb": 0.40, "agg": 1.2},
    "maniac": {"prior": 0.14, "vpip": 0.80, "ftb": 0.15, "agg": 2.5},
    "aggressive": {"prior": 0.16, "vpip": 0.65, "ftb": 0.25, "agg": 1.8},
    "hyper_aggro": {"prior": 0.05, "vpip": 0.90, "ftb": 0.10, "agg": 3.0},
    "trapper": {"prior": 0.08, "vpip": 0.50, "ftb": 0.35, "agg": 1.0},
}


class BayesianOpponentModel:
    """Bayesian posterior over opponent archetypes."""

    def __init__(self):
        self._posteriors = {name: arch["prior"] for name, arch in ARCHETYPES.items()}
        self._action_count = 0

    def update(self, action_name, street, facing_bet, after_check=False):
        """Update posteriors based on observed action."""
        self._action_count += 1

        for name, arch in ARCHETYPES.items():
            likelihood = _action_likelihood(action_name, street, facing_bet, arch)
            # Boost trapper likelihood when RAISE follows CHECK
            if name == "trapper" and action_name == "RAISE" and after_check:
                likelihood *= 1.5
            self._posteriors[name] *= likelihood

        self._normalize()

    def update_discard(self, avg_rank, has_pair):
        """Update posteriors based on discard patterns."""
        for name in self._posteriors:
            if avg_rank < 3.5:
                # Low discard rank = keeping high cards = aggressive/hyper_aggro
                if name in ("maniac", "hyper_aggro", "aggressive"):
                    self._posteriors[name] *= 1.3
                elif name == "foldy":
                    self._posteriors[name] *= 0.7
            elif avg_rank > 5.0:
                # High discard rank = keeping only premium
                if name == "foldy":
                    self._posteriors[name] *= 1.3
                elif name in ("maniac", "hyper_aggro"):
                    self._posteriors[name] *= 0.7
            if has_pair:
                # Discarding pairs = has better than pairs = strong/tight
                if name in ("balanced", "aggressive"):
                    self._posteriors[name] *= 1.2

        self._normalize()

    def _normalize(self):
        """Normalize posteriors to sum to 1."""
        total = sum(self._posteriors.values())
        if total > 0:
            for name in self._posteriors:
                self._posteriors[name] /= total
        else:
            n = len(self._posteriors)
            for name in self._posteriors:
                self._posteriors[name] = 1.0 / n

    def get_effective_stats(self):
        """Posterior-weighted fold_to_bet, aggression, vpip."""
        ftb = sum(self._posteriors[n] * ARCHETYPES[n]["ftb"] for n in ARCHETYPES)
        agg = sum(self._posteriors[n] * ARCHETYPES[n]["agg"] for n in ARCHETYPES)
        vpip = sum(self._posteriors[n] * ARCHETYPES[n]["vpip"] for n in ARCHETYPES)
        return {"fold_to_bet": ftb, "aggression": agg, "vpip": vpip}

    def get_dominant_archetype(self):
        """Return the most likely archetype name."""
        return max(self._posteriors, key=self._posteriors.get)

    @property
    def confidence(self):
        """How concentrated the posterior is (0=uniform, 1=certain)."""
        n = len(self._posteriors)
        if n <= 1:
            return 1.0
        max_p = max(self._posteriors.values())
        return max(0.0, (max_p - 1.0 / n) / (1.0 - 1.0 / n))

    @property
    def action_count(self):
        return self._action_count


def _action_likelihood(action_name, street, facing_bet, archetype):
    """P(action | archetype) — simple model based on archetype stats."""
    vpip = archetype["vpip"]
    ftb = archetype["ftb"]
    agg = archetype["agg"]
    agg_rate = agg / (1.0 + agg)

    if action_name == "FOLD":
        if facing_bet:
            return max(ftb, 0.05)
        return max(1.0 - vpip, 0.05)

    if action_name == "CHECK":
        return max(1.0 - agg_rate, 0.10)

    if action_name == "CALL":
        if facing_bet:
            return max((1.0 - ftb) * (1.0 - agg_rate), 0.05)
        return max(vpip * (1.0 - agg_rate), 0.05)

    if action_name == "RAISE":
        if street == 0:
            return max(vpip * agg_rate, 0.05)
        return max(agg_rate, 0.05)

    return 0.25
