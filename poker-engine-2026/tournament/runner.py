"""Tournament runner: round-robin between all 6 bots."""
import importlib
import itertools
import json
import logging
import multiprocessing
import os
import sys
import time

from match import run_api_match
from tournament.config import BOTS, MATCHES_PER_PAIR, RESULTS_DIR
from tournament.elo import create_ratings, update_elo
from tournament.report import generate_report

# Reset match.py global state before each match
import match as match_module


def load_bot_class(class_path):
    module_path, class_name = class_path.rsplit(".", 1)
    module = importlib.import_module(module_path)
    return getattr(module, class_name)


def run_single_match(bot_a, bot_b, match_num, logger):
    """Run a single match between two bots. Returns chip differential."""
    port_a = bot_a["port"] + match_num * 100
    port_b = bot_b["port"] + match_num * 100

    cls_a = load_bot_class(bot_a["class_path"])
    cls_b = load_bot_class(bot_b["class_path"])

    proc_a = multiprocessing.Process(
        target=cls_a.run,
        args=(False, port_a),
        kwargs={"player_id": bot_a["name"]},
    )
    proc_b = multiprocessing.Process(
        target=cls_b.run,
        args=(False, port_b),
        kwargs={"player_id": bot_b["name"]},
    )

    proc_a.start()
    proc_b.start()
    time.sleep(1.5)  # Wait for servers to start

    csv_path = os.path.join(
        RESULTS_DIR, f"{bot_a['name']}_vs_{bot_b['name']}_m{match_num}.csv"
    )

    # Reset global state in match module
    match_module.bankrolls = [0, 0]
    match_module.time_used_0 = 0.0
    match_module.time_used_1 = 0.0
    match_module.failure_tracker = match_module.AgentFailureTracker()

    try:
        result = run_api_match(
            f"http://localhost:{port_a}",
            f"http://localhost:{port_b}",
            logger,
            csv_path=csv_path,
            team_0_name=bot_a["name"],
            team_1_name=bot_b["name"],
        )
    except Exception as e:
        logger.error(f"Match error {bot_a['name']} vs {bot_b['name']}: {e}")
        result = {"status": "error", "bot0_reward": 0, "bot1_reward": 0}
    finally:
        proc_a.terminate()
        proc_b.terminate()
        proc_a.join(timeout=5)
        proc_b.join(timeout=5)

    return result


def run_tournament(matches_per_pair=None):
    """Run full round-robin tournament."""
    if matches_per_pair is None:
        matches_per_pair = MATCHES_PER_PAIR

    os.makedirs(RESULTS_DIR, exist_ok=True)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
    )
    logger = logging.getLogger("tournament")

    bot_names = [b["name"] for b in BOTS]
    ratings = create_ratings(bot_names)
    all_results = []

    # Load any existing progress
    progress_path = os.path.join(RESULTS_DIR, "progress.json")
    completed_matchups = set()
    if os.path.exists(progress_path):
        with open(progress_path) as f:
            saved = json.load(f)
            all_results = saved.get("results", [])
            completed_matchups = set(saved.get("completed", []))
            ratings = saved.get("ratings", ratings)
        logger.info(f"Resumed: {len(completed_matchups)} matchups already done")

    pairs = list(itertools.combinations(range(len(BOTS)), 2))
    total_matches = len(pairs) * matches_per_pair
    completed = len(all_results)

    logger.info(f"Tournament: {len(BOTS)} bots, {len(pairs)} pairs, "
                f"{matches_per_pair} matches each = {total_matches} total")

    for pair_idx, (i, j) in enumerate(pairs):
        bot_a, bot_b = BOTS[i], BOTS[j]
        pair_key = f"{bot_a['name']}_vs_{bot_b['name']}"

        if pair_key in completed_matchups:
            continue

        logger.info(f"\n--- Matchup {pair_idx+1}/{len(pairs)}: "
                    f"{bot_a['name']} vs {bot_b['name']} ---")

        for m in range(matches_per_pair):
            completed += 1
            eta_matches = total_matches - completed
            logger.info(f"  Match {m+1}/{matches_per_pair} "
                        f"(overall {completed}/{total_matches}, ~{eta_matches} remaining)")

            result = run_single_match(bot_a, bot_b, m, logger)

            chips_a = result.get("bot0_reward", 0)
            chips_b = result.get("bot1_reward", 0)

            match_record = {
                "bot_a": bot_a["name"],
                "bot_b": bot_b["name"],
                "match_num": m,
                "chips_a": chips_a,
                "chips_b": chips_b,
                "status": result.get("status", "unknown"),
            }
            all_results.append(match_record)

            # Update ELO
            if chips_a > chips_b:
                score = 1.0
            elif chips_b > chips_a:
                score = 0.0
            else:
                score = 0.5

            ratings[bot_a["name"]], ratings[bot_b["name"]] = update_elo(
                ratings[bot_a["name"]], ratings[bot_b["name"]], score
            )

            logger.info(f"    Result: {bot_a['name']} {chips_a:+d} / "
                        f"{bot_b['name']} {chips_b:+d} | "
                        f"ELO: {ratings[bot_a['name']]:.0f} / {ratings[bot_b['name']]:.0f}")

        completed_matchups.add(pair_key)

        # Save progress after each matchup
        with open(progress_path, "w") as f:
            json.dump({
                "results": all_results,
                "completed": list(completed_matchups),
                "ratings": ratings,
            }, f, indent=2)

    # Generate final report
    generate_report(ratings, all_results, bot_names)
    return ratings, all_results


if __name__ == "__main__":
    matches = int(sys.argv[1]) if len(sys.argv) > 1 else None
    run_tournament(matches)
