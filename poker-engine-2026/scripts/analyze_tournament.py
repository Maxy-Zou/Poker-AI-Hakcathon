"""Analyze tournament match files to identify leaks and opponent profiles.

Parses match CSV files from /Games/ directory and produces:
- Per-match summary (W/L, chips, fold rates, aggression)
- Per-street chip deltas (where are we bleeding?)
- Opponent behavioral profiles
- Showdown win rate analysis

Usage:
    python scripts/analyze_tournament.py [games_dir]

Default games_dir: ../Games/
"""
import csv
import os
import sys
from collections import defaultdict


def parse_match_file(filepath):
    """Parse a single match CSV file. Returns list of action dicts."""
    actions = []
    team_names = ("Team 0", "Team 1")

    with open(filepath) as f:
        # Read comment header for team names
        first_line = f.readline().strip()
        if first_line.startswith("#"):
            parts = first_line.replace("# ", "").split(", ")
            if len(parts) == 2:
                team_names = tuple(p.split(": ", 1)[1] for p in parts)

        reader = csv.DictReader(f)
        for row in reader:
            actions.append(row)

    return actions, team_names


def analyze_match(actions, team_names):
    """Compute stats for a single match."""
    t0_name, t1_name = team_names

    # Per-hand tracking
    hands = defaultdict(list)
    for a in actions:
        hands[int(a["hand_number"])].append(a)

    num_hands = len(hands)

    # Per-team stats
    stats = {}
    for team_id, name in enumerate(team_names):
        team_key = str(team_id)
        fold_count = 0
        raise_count = 0
        call_count = 0
        check_count = 0
        raise_sizes = []
        total_actions = 0

        for a in actions:
            if a["active_team"] != team_key:
                continue
            action = a["action_type"]
            total_actions += 1
            if action == "FOLD":
                fold_count += 1
            elif action == "RAISE":
                raise_count += 1
                amt = int(a["action_amount"])
                if amt > 0:
                    raise_sizes.append(amt)
            elif action == "CALL":
                call_count += 1
            elif action == "CHECK":
                check_count += 1

        stats[name] = {
            "total_actions": total_actions,
            "fold_count": fold_count,
            "raise_count": raise_count,
            "call_count": call_count,
            "check_count": check_count,
            "fold_rate": fold_count / max(total_actions, 1),
            "aggression": raise_count / max(call_count, 1),
            "avg_raise": sum(raise_sizes) / max(len(raise_sizes), 1),
        }

    # Final bankrolls from last action
    last_action = actions[-1] if actions else {}
    t0_bankroll = int(last_action.get("team_0_bankroll", 0))
    t1_bankroll = int(last_action.get("team_1_bankroll", 0))

    # Per-street chip deltas for team 0
    street_deltas = defaultdict(int)
    for hand_num, hand_actions in hands.items():
        last = hand_actions[-1]
        t0_bet = int(last.get("team_0_bet", 0))
        t1_bet = int(last.get("team_1_bet", 0))
        street = last.get("street", "Unknown")
        # If team 0 folded, they lost their bet
        if last["action_type"] == "FOLD":
            if last["active_team"] == "0":
                street_deltas[street] -= t0_bet
            else:
                street_deltas[street] += t1_bet

    return {
        "num_hands": num_hands,
        "team_names": team_names,
        "t0_bankroll": t0_bankroll,
        "t1_bankroll": t1_bankroll,
        "stats": stats,
        "street_deltas": dict(street_deltas),
    }


def print_match_summary(filepath, result):
    """Print summary for a single match."""
    t0_name, t1_name = result["team_names"]
    t0_bank = result["t0_bankroll"]
    winner = t0_name if t0_bank > 0 else t1_name
    outcome = "WIN" if t0_bank > 0 else "LOSS"

    print(f"\n{'='*60}")
    print(f"  {os.path.basename(filepath)}")
    print(f"  {t0_name} vs {t1_name} | {result['num_hands']} hands")
    print(f"  Result: {outcome} ({t0_bank:+d} chips)")
    print(f"{'='*60}")

    for name, s in result["stats"].items():
        print(f"\n  {name}:")
        print(f"    Fold rate:    {s['fold_rate']:.1%}")
        print(f"    Aggression:   {s['aggression']:.2f}")
        print(f"    Avg raise:    {s['avg_raise']:.1f}")
        print(f"    Actions:      {s['total_actions']} "
              f"(R:{s['raise_count']} C:{s['call_count']} "
              f"Ch:{s['check_count']} F:{s['fold_count']})")

    if result["street_deltas"]:
        print(f"\n  Street deltas (team 0 perspective):")
        for street, delta in sorted(result["street_deltas"].items()):
            print(f"    {street}: {delta:+d}")


def main():
    games_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(__file__), "..", "..", "Games"
    )
    games_dir = os.path.abspath(games_dir)

    if not os.path.isdir(games_dir):
        print(f"Games directory not found: {games_dir}")
        sys.exit(1)

    match_files = sorted(
        f for f in os.listdir(games_dir) if f.endswith(".txt") or f.endswith(".csv")
    )

    if not match_files:
        print(f"No match files found in {games_dir}")
        sys.exit(1)

    print(f"\nAnalyzing {len(match_files)} matches from {games_dir}")

    all_results = []
    total_chips = 0
    total_wins = 0

    for fname in match_files:
        filepath = os.path.join(games_dir, fname)
        try:
            actions, team_names = parse_match_file(filepath)
            result = analyze_match(actions, team_names)
            print_match_summary(filepath, result)
            all_results.append(result)
            total_chips += result["t0_bankroll"]
            if result["t0_bankroll"] > 0:
                total_wins += 1
        except Exception as e:
            print(f"\n  ERROR parsing {fname}: {e}")

    # Overall summary
    print(f"\n{'='*60}")
    print(f"  OVERALL SUMMARY")
    print(f"{'='*60}")
    print(f"  Record: {total_wins}-{len(all_results) - total_wins}")
    print(f"  Total chips: {total_chips:+d}")
    print(f"  Avg chips/match: {total_chips / max(len(all_results), 1):+.0f}")


if __name__ == "__main__":
    main()
