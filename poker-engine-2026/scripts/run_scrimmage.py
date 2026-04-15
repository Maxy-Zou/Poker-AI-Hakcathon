"""Run improved hybrid against all bots (internal + mimic training bots).

Reports W/L and chips per matchup. Follows run_vs_friend.py structure
but runs internal bot-vs-bot matches directly (no HTTP API needed).

Usage:
    python scripts/run_scrimmage.py [num_hands]

Default: 500 hands per match.
"""
import importlib
import json
import logging
import os
import sys

# Add project root to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import match
from match import run_api_match
import multiprocessing
import time

MY_BOT_MODULE = "submission.player"
MY_BOT_CLASS = "PlayerAgent"
MY_PORT = 8000
OPP_PORT = 8001

# Internal bots to test against
INTERNAL_BOTS = {
    "TAG": ("bots.bot_tag", "TAGBot"),
    "LAG": ("bots.bot_lag", "LAGBot"),
    "CallingStation": ("bots.bot_calling_station", "CallingStationBot"),
    "Adaptive": ("bots.bot_adaptive", "AdaptiveBot"),
    "GTO": ("bots.bot_gto", "GTOBot"),
    "Trapper": ("bots.bot_trapper", "TrapperBot"),
    "MimicAggro": ("bots.bot_mimic_aggro", "MimicAggroBot"),
    "MimicPassive": ("bots.bot_mimic_passive", "MimicPassiveBot"),
}


def _run_mimic_bot(profile, stream, port, player_id="opponent"):
    """Worker function for tournament mimic bots (multiprocessing-friendly).

    Creates a TournamentMimicBot with the given profile dict in the subprocess.
    Uses a local subclass so Agent.run()'s cls(stream) picks up the profile.
    """
    from bots.bot_tournament_mimic import TournamentMimicBot

    _profile = profile

    class _MimicWithProfile(TournamentMimicBot):
        def __init__(self, stream=True):
            super().__init__(profile=_profile, stream=stream)

    _MimicWithProfile.run(stream, port, player_id=player_id)


def load_tournament_profiles():
    """Load tournament opponent profiles from JSON. Returns list of (name, profile)."""
    profiles_path = os.path.join("results", "tournament_opponent_profiles.json")
    if not os.path.exists(profiles_path):
        return []

    with open(profiles_path) as f:
        data = json.load(f)

    profiles = []

    for name, arch in data.get("archetypes", {}).items():
        profile = {
            "name": name,
            "vpip": arch["vpip"],
            "fold_to_bet": arch["fold_to_bet"],
            "aggression_factor": arch["aggression_factor"],
            "avg_raise_size": arch["avg_raise_size"],
            "river_fold_to_bet": arch.get("river_fold_to_bet", arch["fold_to_bet"]),
        }
        profiles.append((f"T:{name[:20]}", profile))

    for nem in data.get("nemeses", []):
        profile = {
            "name": nem["name"],
            "vpip": nem["vpip"],
            "fold_to_bet": nem["fold_to_bet"],
            "aggression_factor": nem["aggression_factor"],
            "avg_raise_size": nem["avg_raise_size"],
            "river_fold_to_bet": nem.get("river_fold_to_bet", nem["fold_to_bet"]),
        }
        safe_name = nem["name"].replace(" ", "_")[:20]
        profiles.append((f"N:{safe_name}", profile))

    return profiles


def load_class(module_path, class_name):
    module = importlib.import_module(module_path)
    return getattr(module, class_name)


def run_single_match(my_class, opp_class, match_idx, num_hands, logger):
    """Run a single match between two bot classes via API."""
    my_port = MY_PORT + match_idx * 100
    opp_port = OPP_PORT + match_idx * 100

    p_my = multiprocessing.Process(
        target=my_class.run, args=(False, my_port),
        kwargs={"player_id": "hybrid"},
    )
    p_opp = multiprocessing.Process(
        target=opp_class.run, args=(False, opp_port),
        kwargs={"player_id": "opponent"},
    )

    p_my.start()
    p_opp.start()
    time.sleep(2)

    csv_path = f"./results/scrimmage_{opp_class.__name__}.csv"
    result = run_api_match(
        f"http://localhost:{my_port}",
        f"http://localhost:{opp_port}",
        logger,
        num_hands=num_hands,
        csv_path=csv_path,
        team_0_name="Hybrid",
        team_1_name=opp_class.__name__,
    )

    p_my.terminate()
    p_opp.terminate()
    p_my.join(timeout=5)
    p_opp.join(timeout=5)

    return result


def main():
    num_hands = int(sys.argv[1]) if len(sys.argv) > 1 else 500

    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
    logger = logging.getLogger("scrimmage")

    os.makedirs("results", exist_ok=True)

    # Load our hybrid bot
    my_class = load_class(MY_BOT_MODULE, MY_BOT_CLASS)

    print(f"\n{'='*60}")
    print(f"  SCRIMMAGE: Hybrid vs All Bots ({num_hands} hands each)")
    print(f"{'='*60}\n")

    all_results = {}
    idx = 0

    # Run against internal bots
    for name, (mod, cls) in INTERNAL_BOTS.items():
        logger.info(f"Starting: Hybrid vs {name}")
        opp_class = load_class(mod, cls)

        match.time_used_0 = 0.0
        match.time_used_1 = 0.0
        match.bankrolls = [0, 0]

        result = run_single_match(my_class, opp_class, idx, num_hands, logger)
        idx += 1

        my_reward = result.get("bot0_reward", 0)
        status = result.get("status", "unknown")
        match_result = result.get("result", "invalid")

        all_results[name] = {
            "chips": my_reward,
            "win": match_result == "win" or (match_result not in ("win", "loss", "tie") and my_reward > 0),
            "status": status,
        }

        logger.info(f"  {name}: {my_reward:+d} chips | Status: {status} | Result: {match_result}")

    # Run against tournament-profile bots (if profiles exist)
    tournament_profiles = load_tournament_profiles()
    if tournament_profiles:
        print(f"\n  Running against {len(tournament_profiles)} tournament-profile bots...\n")
        for name, profile in tournament_profiles:
            logger.info(f"Starting: Hybrid vs {name}")

            match.time_used_0 = 0.0
            match.time_used_1 = 0.0
            match.bankrolls = [0, 0]

            my_port = MY_PORT + idx * 100
            opp_port = OPP_PORT + idx * 100

            p_my = multiprocessing.Process(
                target=my_class.run, args=(False, my_port),
                kwargs={"player_id": "hybrid"},
            )
            p_opp = multiprocessing.Process(
                target=_run_mimic_bot,
                args=(profile, False, opp_port),
                kwargs={"player_id": "opponent"},
            )

            p_my.start()
            p_opp.start()
            time.sleep(2)

            csv_path = f"./results/scrimmage_{name}.csv"
            result = run_api_match(
                f"http://localhost:{my_port}",
                f"http://localhost:{opp_port}",
                logger,
                num_hands=num_hands,
                csv_path=csv_path,
                team_0_name="Hybrid",
                team_1_name=name,
            )

            p_my.terminate()
            p_opp.terminate()
            p_my.join(timeout=5)
            p_opp.join(timeout=5)

            idx += 1

            my_reward = result.get("bot0_reward", 0)
            status = result.get("status", "unknown")
            match_result = result.get("result", "invalid")

            all_results[name] = {
                "chips": my_reward,
                "win": match_result == "win" or (match_result not in ("win", "loss", "tie") and my_reward > 0),
                "status": status,
            }

            logger.info(f"  {name}: {my_reward:+d} chips | Status: {status} | Result: {match_result}")

    # Print summary
    print(f"\n{'='*60}")
    print(f"  SCRIMMAGE RESULTS")
    print(f"{'='*60}")
    print(f"{'Opponent':<18} {'Result':>8} {'Chips':>10}")
    print(f"{'-'*18} {'-'*8} {'-'*10}")

    total_wins = 0
    total_chips = 0

    for name, res in all_results.items():
        result_str = "WIN" if res["win"] else "LOSS"
        print(f"{name:<18} {result_str:>8} {res['chips']:>+10d}")
        total_wins += 1 if res["win"] else 0
        total_chips += res["chips"]

    print(f"{'-'*18} {'-'*8} {'-'*10}")
    print(f"{'TOTAL':<18} {f'{total_wins}-{len(all_results) - total_wins}':>8} {total_chips:>+10d}")
    print(f"{'='*60}")

    target_met = total_wins >= 6
    print(f"\nTarget (6+ wins): {'MET' if target_met else 'NOT MET'}")


if __name__ == "__main__":
    main()
