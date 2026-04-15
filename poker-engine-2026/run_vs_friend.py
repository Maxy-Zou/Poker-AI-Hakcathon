"""Run your hybrid bot against all of your friend's Poker-AI-Competition bots.

Usage:
    python run_vs_friend.py [num_hands] [num_matches]

    num_hands:   hands per match (default: 1000)
    num_matches: matches per opponent (default: 1)
"""
import importlib
import logging
import multiprocessing
import os
import sys
import time

from match import run_api_match

MY_BOT_PATH = "submission.player.PlayerAgent"
MY_PORT = 8000
OPP_PORT = 8001

FRIEND_BOTS = [
    "ProbBot",
    "SmartDiscard",
    "Aggressive",
    "Tight",
    "RangeAware",
    "CFRBot",
    "CFRAggressive",
]


def load_class(class_path):
    module_path, class_name = class_path.rsplit(".", 1)
    module = importlib.import_module(module_path)
    return getattr(module, class_name)


def run_single_match(my_class, opp_bot_name, match_idx, num_hands, logger):
    """Spawn both bots as processes, run match, return result dict."""
    my_port = MY_PORT + match_idx * 100
    opp_port = OPP_PORT + match_idx * 100

    # Set friend bot name via environment before forking
    os.environ["FRIEND_BOT_NAME"] = opp_bot_name

    from friend_adapter import FriendBotAdapter
    FriendBotAdapter.BOT_NAME = opp_bot_name

    p_my = multiprocessing.Process(
        target=my_class.run, args=(False, my_port),
        kwargs={"player_id": "hybrid"},
    )
    p_opp = multiprocessing.Process(
        target=FriendBotAdapter.run, args=(False, opp_port),
        kwargs={"player_id": opp_bot_name},
    )

    p_my.start()
    p_opp.start()

    # Brief pause for servers to start
    time.sleep(2)

    csv_path = f"./results/vs_friend_{opp_bot_name}_m{match_idx}.csv"
    result = run_api_match(
        f"http://localhost:{my_port}",
        f"http://localhost:{opp_port}",
        logger,
        num_hands=num_hands,
        csv_path=csv_path,
        team_0_name="Hybrid",
        team_1_name=opp_bot_name,
    )

    p_my.terminate()
    p_opp.terminate()
    p_my.join(timeout=5)
    p_opp.join(timeout=5)

    return result


def main():
    num_hands = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    num_matches = int(sys.argv[2]) if len(sys.argv) > 2 else 1

    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
    logger = logging.getLogger("tournament_vs_friend")

    os.makedirs("results", exist_ok=True)

    my_class = load_class(MY_BOT_PATH)

    print(f"\n{'='*60}")
    print(f"  HYBRID vs FRIEND'S BOTS  ({num_hands} hands x {num_matches} match(es))")
    print(f"{'='*60}\n")

    all_results = {}

    for bot_name in FRIEND_BOTS:
        bot_wins = 0
        bot_chips = 0

        for m in range(num_matches):
            match_num = FRIEND_BOTS.index(bot_name) * num_matches + m
            logger.info(f"Starting: Hybrid vs {bot_name} (match {m+1}/{num_matches})")

            result = run_single_match(my_class, bot_name, match_num, num_hands, logger)

            my_reward = result.get("bot0_reward", 0)
            status = result.get("status", "unknown")
            my_time = result.get("bot0_time_used", 0)
            opp_time = result.get("bot1_time_used", 0)

            if my_reward > 0:
                bot_wins += 1
            bot_chips += my_reward

            logger.info(
                f"  {bot_name} match {m+1}: {my_reward:+d} chips | "
                f"Time: {my_time:.0f}s vs {opp_time:.0f}s | Status: {status}"
            )

        all_results[bot_name] = {"wins": bot_wins, "total": num_matches, "chips": bot_chips}

    # Print summary
    print(f"\n{'='*60}")
    print(f"  FINAL RESULTS")
    print(f"{'='*60}")
    print(f"{'Opponent':<18} {'Record':>8} {'Chips':>10} {'Avg/Match':>10}")
    print(f"{'-'*18} {'-'*8} {'-'*10} {'-'*10}")

    total_wins = 0
    total_matches = 0
    total_chips = 0

    for bot_name, res in all_results.items():
        w, t, c = res["wins"], res["total"], res["chips"]
        avg = c / t if t > 0 else 0
        record = f"{w}-{t - w}"
        print(f"{bot_name:<18} {record:>8} {c:>+10d} {avg:>+10.0f}")
        total_wins += w
        total_matches += t
        total_chips += c

    print(f"{'-'*18} {'-'*8} {'-'*10} {'-'*10}")
    print(f"{'TOTAL':<18} {f'{total_wins}-{total_matches - total_wins}':>8} {total_chips:>+10d} {total_chips / max(total_matches, 1):>+10.0f}")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
