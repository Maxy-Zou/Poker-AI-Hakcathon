#!/usr/bin/env python3
"""Extract per-opponent action profiles from tournament CSVs.

Computes behavioral features for each opponent, clusters into archetypes,
and identifies top nemeses. Outputs JSON profiles for tournament mimic bots.

Usage:
    cd poker-engine-2026 && python scripts/extract_opponent_profiles.py
"""

import csv
import json
import os
import re
import sys
from collections import defaultdict

BOT_NAME = "AM Radio"
STREETS = ["Pre-Flop", "Flop", "Turn", "River"]


def parse_header(line):
    stripped = line.lstrip("# ").strip()
    m = re.match(r"Team 0: (.+), Team 1: (.+)", stripped)
    if not m:
        return None, None, -1
    t0, t1 = m.group(1), m.group(2)
    if t0 == BOT_NAME:
        return t0, t1, 0
    if t1 == BOT_NAME:
        return t0, t1, 1
    return t0, t1, -1


def analyze_opponent(csv_files):
    """Extract per-opponent behavioral stats from tournament CSVs."""
    opp_stats = defaultdict(lambda: {
        "matches": 0, "hands": 0, "total_delta": 0,
        "actions": {s: defaultdict(int) for s in STREETS},
        "action_totals": {s: 0 for s in STREETS},
        "vpip_hands": 0, "pfr_hands": 0,
        "fold_facing_bet": 0, "bets_faced": 0,
        "raise_amounts": [], "check_raise_count": 0,
        "check_count": 0,
        "river_fold_facing_bet": 0, "river_bets_faced": 0,
    })

    for fp in csv_files:
        try:
            with open(fp) as f:
                header = f.readline().strip()
                t0, t1, our_idx = parse_header(header)
                if our_idx == -1:
                    continue
                rows = list(csv.DictReader(f))
        except Exception:
            continue

        opponent = t1 if our_idx == 0 else t0
        opk = str(1 - our_idx)
        opp_bet_col = f"team_{1 - our_idx}_bet"
        our_bet_col = f"team_{our_idx}_bet"
        our_bank_col = f"team_{our_idx}_bankroll"
        stats = opp_stats[opponent]
        stats["matches"] += 1

        by_hand = defaultdict(list)
        for r in rows:
            by_hand[int(r["hand_number"])].append(r)

        hand_nums = sorted(by_hand)
        for i, hnum in enumerate(hand_nums):
            acts = by_hand[hnum]
            stats["hands"] += 1

            # Delta
            start_bank = int(acts[0][our_bank_col])
            if i + 1 < len(hand_nums):
                delta = int(by_hand[hand_nums[i + 1]][0][our_bank_col]) - start_bank
                stats["total_delta"] += delta

            # All non-discard actions to track action sequence
            game_acts = [a for a in acts if a["action_type"] != "DISCARD"]

            hand_vpip = False
            last_was_check = False
            # Track last action by each team to infer facing_bet
            last_action_by_team = {}

            for act in game_acts:
                action = act["action_type"]
                street = act["street"]
                team = act["active_team"]

                # Skip our actions (just track them for facing_bet inference)
                if team != opk:
                    last_action_by_team[team] = action
                    continue

                # Opponent is facing a bet if our last action was RAISE
                ok_str = str(our_idx)
                facing_bet = last_action_by_team.get(ok_str) == "RAISE"
                last_action_by_team[team] = action

                if action in ("FOLD", "CHECK", "CALL", "RAISE"):
                    stats["actions"][street][action] += 1
                    stats["action_totals"][street] += 1

                if action == "RAISE":
                    if street == "Pre-Flop":
                        stats["pfr_hands"] += 1
                    if not hand_vpip:
                        stats["vpip_hands"] += 1
                        hand_vpip = True
                    amt = int(act.get("action_amount", 0))
                    if amt > 0:
                        stats["raise_amounts"].append(amt)
                    if last_was_check:
                        stats["check_raise_count"] += 1
                elif action == "CALL":
                    if not hand_vpip:
                        stats["vpip_hands"] += 1
                        hand_vpip = True
                elif action == "CHECK":
                    stats["check_count"] += 1
                    last_was_check = True
                    continue
                elif action == "FOLD":
                    if facing_bet:
                        stats["fold_facing_bet"] += 1
                        if street == "River":
                            stats["river_fold_facing_bet"] += 1

                if facing_bet:
                    stats["bets_faced"] += 1
                    if street == "River":
                        stats["river_bets_faced"] += 1

                last_was_check = False

    return opp_stats


def compute_features(stats):
    """Compute behavioral features from raw stats."""
    h = max(stats["hands"], 1)
    bf = max(stats["bets_faced"], 1)
    rbf = max(stats["river_bets_faced"], 1)
    ck = max(stats["check_count"], 1)
    ra = stats["raise_amounts"]

    total_raises = sum(stats["actions"][s].get("RAISE", 0) for s in STREETS)
    total_calls = sum(stats["actions"][s].get("CALL", 0) for s in STREETS)

    return {
        "name": stats.get("_name", "unknown"),
        "matches": stats["matches"],
        "hands": stats["hands"],
        "our_delta": stats["total_delta"],
        "vpip": stats["vpip_hands"] / h,
        "pfr": stats["pfr_hands"] / h,
        "fold_to_bet": stats["fold_facing_bet"] / bf,
        "aggression_factor": total_raises / max(total_calls, 1),
        "check_raise_freq": stats["check_raise_count"] / ck,
        "avg_raise_size": sum(ra) / len(ra) if ra else 10.0,
        "river_fold_to_bet": stats["river_fold_facing_bet"] / rbf,
        "per_street": {},
    }


def add_per_street(features, stats):
    """Add per-street action breakdowns."""
    for st in STREETS:
        total = stats["action_totals"][st]
        if total == 0:
            continue
        acts = stats["actions"][st]
        features["per_street"][st] = {
            a: acts.get(a, 0) / total for a in ("FOLD", "CHECK", "CALL", "RAISE")
        }


def cluster_opponents(profiles, k=4):
    """Simple k-means clustering on behavioral features."""
    if len(profiles) < k:
        return {i: [p] for i, p in enumerate(profiles)}

    # Feature vectors: vpip, fold_to_bet, aggression_factor, avg_raise_size
    def fvec(p):
        return [
            p["vpip"],
            p["fold_to_bet"],
            min(p["aggression_factor"], 5.0) / 5.0,  # normalize
            min(p["avg_raise_size"], 50.0) / 50.0,
        ]

    import random
    random.seed(42)
    vectors = [fvec(p) for p in profiles]

    # Initialize centroids randomly
    indices = random.sample(range(len(profiles)), k)
    centroids = [vectors[i][:] for i in indices]

    for _ in range(20):
        clusters = defaultdict(list)
        for i, v in enumerate(vectors):
            dists = [sum((a - b) ** 2 for a, b in zip(v, c)) for c in centroids]
            clusters[dists.index(min(dists))].append(i)

        new_centroids = []
        for ci in range(k):
            members = clusters.get(ci, [])
            if not members:
                new_centroids.append(centroids[ci])
                continue
            dim = len(centroids[0])
            new_centroids.append([
                sum(vectors[m][d] for m in members) / len(members)
                for d in range(dim)
            ])
        centroids = new_centroids

    result = {}
    for ci, members in clusters.items():
        result[ci] = [profiles[m] for m in members]
    return result


def label_cluster(profiles):
    """Generate a descriptive label for a cluster based on avg features."""
    avg_vpip = sum(p["vpip"] for p in profiles) / len(profiles)
    avg_ftb = sum(p["fold_to_bet"] for p in profiles) / len(profiles)
    avg_agg = sum(p["aggression_factor"] for p in profiles) / len(profiles)

    if avg_agg > 2.0 and avg_ftb < 0.25:
        return "maniac"
    if avg_ftb > 0.45:
        return "foldy"
    if avg_vpip > 0.75 and avg_agg < 1.0:
        return "station"
    if avg_agg > 1.5:
        return "aggressive"
    return "balanced"


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.join(script_dir, "..")
    results_dir = os.path.join(base_dir, "results")
    os.makedirs(results_dir, exist_ok=True)

    csv_dirs = [
        os.path.join(results_dir, "tournament_csvs"),
        os.path.join(results_dir, "v5_tournament_csvs"),
        os.path.join(results_dir, "v6_tournament_csvs"),
    ]

    csv_files = []
    for d in csv_dirs:
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.endswith(".csv"):
                    csv_files.append(os.path.join(d, f))

    print(f"Processing {len(csv_files)} tournament CSV files...", file=sys.stderr)

    opp_stats = analyze_opponent(csv_files)
    print(f"Found {len(opp_stats)} unique opponents", file=sys.stderr)

    # Compute features for each opponent
    profiles = []
    for name, stats in opp_stats.items():
        stats["_name"] = name
        feat = compute_features(stats)
        add_per_street(feat, stats)
        profiles.append(feat)

    # Cluster into archetypes
    clusters = cluster_opponents(profiles, k=4)
    archetypes = {}
    for ci, members in clusters.items():
        label = label_cluster(members)
        # Average profile for the cluster
        avg = {
            "label": label,
            "count": len(members),
            "vpip": sum(p["vpip"] for p in members) / len(members),
            "pfr": sum(p["pfr"] for p in members) / len(members),
            "fold_to_bet": sum(p["fold_to_bet"] for p in members) / len(members),
            "aggression_factor": sum(p["aggression_factor"] for p in members) / len(members),
            "check_raise_freq": sum(p["check_raise_freq"] for p in members) / len(members),
            "avg_raise_size": sum(p["avg_raise_size"] for p in members) / len(members),
            "river_fold_to_bet": sum(p["river_fold_to_bet"] for p in members) / len(members),
            "members": [p["name"] for p in members],
        }
        archetypes[f"cluster_{ci}_{label}"] = avg

    # Find top 3 nemeses (opponents we lose most to)
    nemeses = sorted(profiles, key=lambda p: p["our_delta"])[:3]

    # Build output
    output = {
        "archetypes": archetypes,
        "nemeses": [
            {k: v for k, v in n.items() if k != "per_street"}
            for n in nemeses
        ],
        "all_profiles": [
            {k: v for k, v in p.items() if k != "per_street"}
            for p in sorted(profiles, key=lambda p: p["our_delta"])
        ],
    }

    out_path = os.path.join(results_dir, "tournament_opponent_profiles.json")
    with open(out_path, "w") as f:
        json.dump(output, f, indent=2)
    print(f"Saved profiles to {out_path}", file=sys.stderr)

    # Print summary
    print(f"\n{'='*60}")
    print(f"  OPPONENT PROFILE SUMMARY")
    print(f"{'='*60}")

    print(f"\n  Archetypes ({len(archetypes)} clusters):")
    for name, arch in archetypes.items():
        print(f"    {name}: {arch['count']} opponents")
        print(f"      VPIP={arch['vpip']:.2f}  FTB={arch['fold_to_bet']:.2f}  "
              f"AF={arch['aggression_factor']:.2f}  AvgRaise={arch['avg_raise_size']:.1f}")

    print(f"\n  Top 3 Nemeses (we lose most to):")
    for n in nemeses:
        print(f"    {n['name']}: {n['our_delta']:+d} chips  "
              f"VPIP={n['vpip']:.2f}  FTB={n['fold_to_bet']:.2f}  "
              f"AF={n['aggression_factor']:.2f}")

    print(f"\n  All opponents by delta:")
    print(f"  {'Opponent':<30} {'Delta':>8} {'VPIP':>6} {'FTB':>6} "
          f"{'AF':>6} {'Matches':>8}")
    print(f"  {'-'*30} {'-'*8} {'-'*6} {'-'*6} {'-'*6} {'-'*8}")
    for p in sorted(profiles, key=lambda x: x["our_delta"]):
        print(f"  {p['name'][:30]:<30} {p['our_delta']:>+8d} "
              f"{p['vpip']:>6.2f} {p['fold_to_bet']:>6.2f} "
              f"{p['aggression_factor']:>6.2f} {p['matches']:>8}")


if __name__ == "__main__":
    main()
