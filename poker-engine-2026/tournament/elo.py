from tournament.config import BASE_ELO, ELO_K


def expected_score(rating_a, rating_b):
    return 1.0 / (1.0 + 10 ** ((rating_b - rating_a) / 400.0))


def update_elo(rating_a, rating_b, score_a):
    """Update ELO ratings after a match.

    score_a: 1.0 for win, 0.0 for loss, 0.5 for tie.
    Returns (new_rating_a, new_rating_b).
    """
    ea = expected_score(rating_a, rating_b)
    eb = 1.0 - ea
    score_b = 1.0 - score_a

    new_a = rating_a + ELO_K * (score_a - ea)
    new_b = rating_b + ELO_K * (score_b - eb)
    return round(new_a, 1), round(new_b, 1)


def create_ratings(bot_names):
    """Initialize ELO ratings for all bots."""
    return {name: float(BASE_ELO) for name in bot_names}
