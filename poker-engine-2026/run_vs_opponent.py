"""Run your submission bot against an opponent's submission bot.

Usage:
    python run_vs_opponent.py [num_hands] [num_matches]

    num_hands:   hands per match (default: 1000)
    num_matches: how many matches to run (default: 1)

Setup:
    1. Copy your friend's submission/ folder contents into opponent/
       - opponent/player.py        (must contain PlayerAgent class)
       - opponent/base_bot.py
       - opponent/foundation/      (all foundation .py files)
       - opponent/__init__.py      (already created)
       - opponent/foundation/__init__.py (already created)

    2. Their player.py imports will need to reference 'opponent.foundation'
       and 'opponent.base_bot' instead of 'submission.foundation' / 'submission.base_bot'.
       This script handles that rewriting automatically.
"""
import importlib
import logging
import multiprocessing
import os
import re
import sys

from match import run_api_match

MY_BOT = "submission.player.PlayerAgent"
OPP_BOT = "opponent.player.PlayerAgent"
MY_PORT = 8000
OPP_PORT = 8001


def rewrite_opponent_imports():
    """Rewrite submission.* imports in opponent/ files to opponent.*"""
    opp_dir = os.path.join(os.path.dirname(__file__), "opponent")
    for root, _dirs, files in os.walk(opp_dir):
        for fname in files:
            if not fname.endswith(".py"):
                continue
            fpath = os.path.join(root, fname)
            with open(fpath) as f:
                content = f.read()
            updated = content.replace("from submission.", "from opponent.")
            updated = updated.replace("import submission.", "import opponent.")
            if updated != content:
                with open(fpath, "w") as f:
                    f.write(updated)


def load_agent_class(class_path):
    module_path, class_name = class_path.rsplit(".", 1)
    module = importlib.import_module(module_path)
    return getattr(module, class_name)


def run_match(my_class, opp_class, match_num, num_hands, logger):
    """Run a single match, return (my_reward, opp_reward)."""
    my_port = MY_PORT + match_num * 100
    opp_port = OPP_PORT + match_num * 100

    p_my = multiprocessing.Process(
        target=my_class.run, args=(True, my_port),
        kwargs={"player_id": "my_bot"},
    )
    p_opp = multiprocessing.Process(
        target=opp_class.run, args=(True, opp_port),
        kwargs={"player_id": "opp_bot"},
    )

    p_my.start()
    p_opp.start()

    csv_path = f"./results/vs_opponent_match_{match_num}.csv"
    result = run_api_match(
        f"http://localhost:{my_port}",
        f"http://localhost:{opp_port}",
        logger,
        num_hands=num_hands,
        csv_path=csv_path,
        team_0_name="MyBot",
        team_1_name="Opponent",
    )

    p_my.terminate()
    p_opp.terminate()
    p_my.join()
    p_opp.join()

    return result


def main():
    num_hands = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    num_matches = int(sys.argv[2]) if len(sys.argv) > 2 else 1

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
    )
    logger = logging.getLogger(__name__)

    # Ensure results dir exists
    os.makedirs("results", exist_ok=True)

    # Check opponent files exist
    if not os.path.exists("opponent/player.py"):
        print("ERROR: opponent/player.py not found.")
        print("Copy your friend's submission/ contents into opponent/")
        print("See this script's docstring for details.")
        sys.exit(1)

    # Rewrite imports so opponent/ is self-contained
    rewrite_opponent_imports()

    my_class = load_agent_class(MY_BOT)
    opp_class = load_agent_class(OPP_BOT)

    logger.info(f"Running {num_matches} match(es) of {num_hands} hands each")
    logger.info(f"MyBot: {MY_BOT} | Opponent: {OPP_BOT}")

    total_my = 0
    total_opp = 0
    wins = 0

    for i in range(num_matches):
        logger.info(f"--- Match {i + 1}/{num_matches} ---")
        result = run_match(my_class, opp_class, i, num_hands, logger)

        my_reward = result.get("bot0_reward", 0)
        opp_reward = result.get("bot1_reward", 0)
        total_my += my_reward
        total_opp += opp_reward
        if my_reward > 0:
            wins += 1

        logger.info(
            f"Match {i + 1}: MyBot {my_reward:+d} | Opponent {opp_reward:+d} | "
            f"Time: {result.get('bot0_time_used', 0):.0f}s vs {result.get('bot1_time_used', 0):.0f}s"
        )

    print("\n" + "=" * 50)
    print(f"RESULTS: {num_matches} match(es), {num_hands} hands each")
    print(f"  Record: {wins}-{num_matches - wins}")
    print(f"  Total chips: MyBot {total_my:+d} | Opponent {total_opp:+d}")
    print(f"  Avg chips/match: MyBot {total_my / num_matches:+.0f}")
    print("=" * 50)


if __name__ == "__main__":
    main()
