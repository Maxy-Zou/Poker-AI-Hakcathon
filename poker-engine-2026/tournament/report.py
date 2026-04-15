import json
import os

from tournament.config import RESULTS_DIR


def generate_report(ratings, match_results, bot_names):
    """Generate tournament summary report."""
    os.makedirs(RESULTS_DIR, exist_ok=True)

    # Head-to-head matrix
    h2h = {a: {b: {"wins": 0, "losses": 0, "chips": 0} for b in bot_names} for a in bot_names}

    for result in match_results:
        a, b = result["bot_a"], result["bot_b"]
        chips_a = result["chips_a"]
        chips_b = result["chips_b"]

        h2h[a][b]["chips"] += chips_a
        h2h[b][a]["chips"] += chips_b

        if chips_a > chips_b:
            h2h[a][b]["wins"] += 1
            h2h[b][a]["losses"] += 1
        elif chips_b > chips_a:
            h2h[a][b]["losses"] += 1
            h2h[b][a]["wins"] += 1

    # Rankings
    ranked = sorted(ratings.items(), key=lambda x: x[1], reverse=True)

    # Console output
    print("\n" + "=" * 70)
    print("TOURNAMENT RESULTS")
    print("=" * 70)

    print("\nFinal ELO Rankings:")
    print(f"{'Rank':<6}{'Bot':<20}{'ELO':<10}")
    print("-" * 36)
    for i, (name, elo) in enumerate(ranked, 1):
        print(f"{i:<6}{name:<20}{elo:<10.1f}")

    print("\nHead-to-Head Win/Loss Matrix:")
    header = f"{'':>15}" + "".join(f"{n:>15}" for n in bot_names)
    print(header)
    print("-" * len(header))
    for a in bot_names:
        row = f"{a:>15}"
        for b in bot_names:
            if a == b:
                row += f"{'---':>15}"
            else:
                w = h2h[a][b]["wins"]
                l = h2h[a][b]["losses"]
                c = h2h[a][b]["chips"]
                row += f"{f'{w}W/{l}L ({c:+d})':>15}"
        print(row)

    # Per-bot stats
    print("\nPer-Bot Statistics:")
    for name, elo in ranked:
        total_wins = sum(h2h[name][b]["wins"] for b in bot_names if b != name)
        total_losses = sum(h2h[name][b]["losses"] for b in bot_names if b != name)
        total_chips = sum(h2h[name][b]["chips"] for b in bot_names if b != name)
        total_matches = total_wins + total_losses
        win_rate = total_wins / total_matches * 100 if total_matches > 0 else 0

        best_matchup = max(
            ((b, h2h[name][b]["chips"]) for b in bot_names if b != name),
            key=lambda x: x[1],
        )
        worst_matchup = min(
            ((b, h2h[name][b]["chips"]) for b in bot_names if b != name),
            key=lambda x: x[1],
        )

        print(f"\n  {name} (ELO: {elo:.1f})")
        print(f"    Record: {total_wins}W / {total_losses}L ({win_rate:.1f}%)")
        print(f"    Total chips: {total_chips:+d}")
        print(f"    Best matchup: vs {best_matchup[0]} ({best_matchup[1]:+d} chips)")
        print(f"    Worst matchup: vs {worst_matchup[0]} ({worst_matchup[1]:+d} chips)")

    # Save JSON
    report_data = {
        "rankings": [{"rank": i + 1, "name": n, "elo": e} for i, (n, e) in enumerate(ranked)],
        "head_to_head": h2h,
        "match_results": match_results,
    }

    report_path = os.path.join(RESULTS_DIR, "tournament_report.json")
    with open(report_path, "w") as f:
        json.dump(report_data, f, indent=2)

    print(f"\nDetailed report saved to {report_path}")
    return report_data
