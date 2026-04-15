"""Bundle a chosen bot + foundation into submission/ for tournament upload.

Usage:
    python prepare_submission.py [bot_name]

Bot names: tag, lag, calling_station, adaptive, gto, trapper, hybrid
Default: adaptive
"""
import os
import re
import shutil
import sys

BOT_FILES = {
    "tag": "bots/bot_tag.py",
    "lag": "bots/bot_lag.py",
    "calling_station": "bots/bot_calling_station.py",
    "adaptive": "bots/bot_adaptive.py",
    "gto": "bots/bot_gto.py",
    "trapper": "bots/bot_trapper.py",
    "hybrid": "bots/bot_hybrid.py",
}

BOT_CLASSES = {
    "tag": "TAGBot",
    "lag": "LAGBot",
    "calling_station": "CallingStationBot",
    "adaptive": "AdaptiveBot",
    "gto": "GTOBot",
    "trapper": "TrapperBot",
    "hybrid": "HybridBot",
}

FOUNDATION_FILES = [
    "constants.py",
    "game_state.py",
    "hand_evaluator.py",
    "equity.py",
    "discard_optimizer.py",
    "action_validator.py",
    "opponent_model.py",
]


def rewrite_imports(content):
    """Rewrite bots.foundation.* imports to submission.foundation.*"""
    content = content.replace("from bots.foundation.", "from submission.foundation.")
    content = content.replace("from bots.base_bot", "from submission.base_bot")
    return content


def main():
    bot_name = sys.argv[1] if len(sys.argv) > 1 else "adaptive"
    if bot_name not in BOT_FILES:
        print(f"Unknown bot: {bot_name}. Choose from: {', '.join(BOT_FILES.keys())}")
        sys.exit(1)

    sub_dir = "submission"
    found_dir = os.path.join(sub_dir, "foundation")

    # Clean and recreate
    if os.path.exists(found_dir):
        shutil.rmtree(found_dir)
    os.makedirs(found_dir, exist_ok=True)

    # Copy foundation files with rewritten imports
    for fname in FOUNDATION_FILES:
        src = os.path.join("bots", "foundation", fname)
        with open(src) as f:
            content = rewrite_imports(f.read())
        with open(os.path.join(found_dir, fname), "w") as f:
            f.write(content)

    # Foundation __init__.py
    with open(os.path.join(found_dir, "__init__.py"), "w") as f:
        f.write("")

    # Copy base_bot with rewritten imports
    with open("bots/base_bot.py") as f:
        base_content = rewrite_imports(f.read())
    with open(os.path.join(sub_dir, "base_bot.py"), "w") as f:
        f.write(base_content)

    # Read bot file and extract the class
    with open(BOT_FILES[bot_name]) as f:
        bot_content = f.read()

    bot_content = rewrite_imports(bot_content)
    bot_class = BOT_CLASSES[bot_name]

    # Build player.py that re-exports the bot as PlayerAgent
    player_py = f'''"""Tournament submission: {bot_name} strategy."""
{bot_content}

# Re-export as PlayerAgent for tournament compatibility
from submission.base_bot import BasePokerBot  # noqa: ensure base_bot is loadable


class PlayerAgent({bot_class}):
    def __name__(self):
        return "PlayerAgent"
'''

    with open(os.path.join(sub_dir, "player.py"), "w") as f:
        f.write(player_py)

    # Ensure submission __init__.py exists
    init_path = os.path.join(sub_dir, "__init__.py")
    if not os.path.exists(init_path):
        with open(init_path, "w") as f:
            f.write("")

    print(f"Submission prepared: {bot_name} ({bot_class}) -> submission/player.py")
    print(f"Files: player.py, base_bot.py, foundation/({', '.join(FOUNDATION_FILES)})")


if __name__ == "__main__":
    main()
