#!/usr/bin/env python3
"""Comprehensive tournament CSV analysis for AM Radio poker bot.

Three-phase pipeline: Parse -> Accumulate -> Report.
Processes all match CSVs and produces 8 diagnostic sections.

Usage:
    python scripts/analyze_tournament_csvs.py [csv_dir]
"""

import csv
import json
import os
import re
import sys
from collections import defaultdict, namedtuple

BOT_NAME = "AM Radio"
STREETS = ["Pre-Flop", "Flop", "Turn", "River"]
ACTION_TYPES = ["FOLD", "CHECK", "CALL", "RAISE"]
BIG_POT_THRESHOLD = 20

HandSummary = namedtuple("HandSummary", [
    "hand_number", "match_id", "opponent", "our_team", "our_delta",
    "ending_street", "is_showdown", "we_folded", "opp_folded",
    "our_sb", "pot_size", "our_actions", "opp_actions", "street_bets",
])


# ── Parsing Layer ──────────────────────────────────────────────────────

def parse_header(line):
    """Extract team names and our team index from CSV comment header."""
    stripped = line.lstrip("# ").strip()
    m = re.match(r"Team 0: (.+), Team 1: (.+)", stripped)
    if not m:
        return "Unknown", "Unknown", -1
    t0, t1 = m.group(1), m.group(2)
    if t0 == BOT_NAME:
        return t0, t1, 0
    if t1 == BOT_NAME:
        return t0, t1, 1
    return t0, t1, -1


def parse_csv_file(filepath):
    """Read CSV with comment header."""
    with open(filepath) as f:
        header = f.readline().strip()
        t0, t1, our_idx = parse_header(header)
        rows = list(csv.DictReader(f))
    return rows, t0, t1, our_idx


def match_id_from_filename(fname):
    """Extract numeric match ID from filename."""
    m = re.search(r"match_(\d+)_vs_", fname)
    return m.group(1) if m else None


def load_metadata(csv_dir):
    """Load match_metadata.json, filter corrupt entries. Returns {match_id: entry}."""
    path = os.path.join(csv_dir, "match_metadata.json")
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        entries = json.load(f)
    return {e["match_id"]: e for e in entries if e.get("match_id", "").isdigit()}


# ── Per-Hand Analysis ──────────────────────────────────────────────────

def analyze_match_hands(rows, our_idx, match_id, opponent, meta_bankroll):
    """Build list of HandSummary for every hand in a match."""
    our_key = str(our_idx)
    opp_key = str(1 - our_idx)
    our_bank_col = f"team_{our_idx}_bankroll"
    our_bet_col = f"team_{our_idx}_bet"
    opp_bet_col = f"team_{1 - our_idx}_bet"

    by_hand = defaultdict(list)
    for r in rows:
        by_hand[int(r["hand_number"])].append(r)
    nums = sorted(by_hand)

    summaries = []
    for i, hnum in enumerate(nums):
        acts = by_hand[hnum]
        start_bank = int(acts[0][our_bank_col])

        # Delta from consecutive hand starts (most reliable)
        if i + 1 < len(nums):
            delta = int(by_hand[nums[i + 1]][0][our_bank_col]) - start_bank
        elif meta_bankroll is not None:
            delta = meta_bankroll - start_bank
        else:
            delta = 0

        # Non-DISCARD actions for game analysis
        game = [a for a in acts if a["action_type"] != "DISCARD"]
        if not game:
            continue

        last = game[-1]
        ending_street = last["street"]
        is_showdown = last["action_type"] != "FOLD"
        we_folded = last["action_type"] == "FOLD" and last["active_team"] == our_key
        opp_folded = last["action_type"] == "FOLD" and last["active_team"] == opp_key

        # SB = first pre-flop actor
        pf = [a for a in game if a["street"] == "Pre-Flop"]
        our_sb = bool(pf and pf[0]["active_team"] == our_key)

        # Pot size from max bets
        pot = (max(int(a[our_bet_col]) for a in acts)
               + max(int(a[opp_bet_col]) for a in acts))

        # Per-street incremental bets
        street_bets = {}
        prev_our, prev_opp = 0, 0
        for st in STREETS:
            st_rows = [a for a in acts if a["street"] == st]
            if not st_rows:
                break
            cur_our = max(int(a[our_bet_col]) for a in st_rows)
            cur_opp = max(int(a[opp_bet_col]) for a in st_rows)
            street_bets[st] = {"our": cur_our - prev_our, "opp": cur_opp - prev_opp}
            prev_our, prev_opp = cur_our, cur_opp

        # Action sequences per street
        our_actions = defaultdict(list)
        opp_actions = defaultdict(list)
        for a in game:
            target = our_actions if a["active_team"] == our_key else opp_actions
            target[a["street"]].append(a["action_type"])

        summaries.append(HandSummary(
            hand_number=hnum, match_id=match_id, opponent=opponent,
            our_team=our_idx, our_delta=delta, ending_street=ending_street,
            is_showdown=is_showdown, we_folded=we_folded, opp_folded=opp_folded,
            our_sb=our_sb, pot_size=pot,
            our_actions=dict(our_actions), opp_actions=dict(opp_actions),
            street_bets=street_bets,
        ))
    return summaries


# ── Report Helpers ─────────────────────────────────────────────────────

def hdr(title):
    return f"\n{'=' * 70}\n  {title}\n{'=' * 70}"


def safe_div(num, den):
    return num / den if den else 0.0


def count_actions_by_street(hands, which):
    """Count each action type per street. which='our_actions' or 'opp_actions'."""
    counts = {s: defaultdict(int) for s in STREETS}
    totals = {s: 0 for s in STREETS}
    for h in hands:
        acts = getattr(h, which)
        for st, act_list in acts.items():
            for a in act_list:
                if a in ACTION_TYPES:
                    counts[st][a] += 1
                    totals[st] += 1
    return counts, totals


def fmt_pcts(counts, total):
    """Format action type percentages."""
    return " ".join(f"{safe_div(counts[a], total):>7.0%}" for a in ACTION_TYPES)


def fmt_raw(counts):
    """Format raw action counts."""
    return " ".join(f"{counts[a]:>6}" for a in ACTION_TYPES)


# ── Report Sections ────────────────────────────────────────────────────

def report_overall(hands, match_results):
    lines = [hdr("1. OVERALL SUMMARY")]
    wins = sum(1 for r in match_results if r["delta"] > 0)
    losses = sum(1 for r in match_results if r["delta"] < 0)
    draws = len(match_results) - wins - losses
    total = sum(r["delta"] for r in match_results)

    lines.append(f"  Matches: {len(match_results)}  ({wins}W / {losses}L / {draws}D)")
    lines.append(f"  Win rate: {safe_div(wins, len(match_results)):.1%}")
    lines.append(f"  Total chips: {total:+d}")
    lines.append(f"  Avg chips/match: {safe_div(total, len(match_results)):+.1f}")
    lines.append(f"  Hands analyzed: {len(hands)}")

    by_ver = defaultdict(lambda: {"n": 0, "chips": 0, "w": 0})
    for r in match_results:
        v = r["bot_version"]
        by_ver[v]["n"] += 1
        by_ver[v]["chips"] += r["delta"]
        if r["delta"] > 0:
            by_ver[v]["w"] += 1

    lines.append(f"\n  {'Version':<22} {'Matches':>7} {'Chips':>8} {'Win%':>6}")
    lines.append(f"  {'-' * 22} {'-' * 7} {'-' * 8} {'-' * 6}")
    for v in sorted(by_ver):
        s = by_ver[v]
        lines.append(
            f"  {v:<22} {s['n']:>7} {s['chips']:>+8d} "
            f"{safe_div(s['w'], s['n']):>5.0%}"
        )
    return "\n".join(lines)


def report_per_opponent(match_results):
    lines = [hdr("2. PER-OPPONENT BREAKDOWN")]
    by_opp = defaultdict(lambda: {"n": 0, "chips": 0, "w": 0, "l": 0})
    for r in match_results:
        o = r["opponent"]
        by_opp[o]["n"] += 1
        by_opp[o]["chips"] += r["delta"]
        if r["delta"] > 0:
            by_opp[o]["w"] += 1
        elif r["delta"] < 0:
            by_opp[o]["l"] += 1

    ranked = sorted(by_opp.items(), key=lambda x: x[1]["chips"])
    lines.append(
        f"\n  {'Opponent':<30} {'M':>3} {'W':>3} {'L':>3} "
        f"{'Chips':>8} {'Avg':>7}"
    )
    lines.append(
        f"  {'-' * 30} {'-' * 3} {'-' * 3} {'-' * 3} "
        f"{'-' * 8} {'-' * 7}"
    )
    for opp, s in ranked:
        avg = safe_div(s["chips"], s["n"])
        lines.append(
            f"  {opp[:30]:<30} {s['n']:>3} {s['w']:>3} {s['l']:>3} "
            f"{s['chips']:>+8d} {avg:>+7.0f}"
        )
    return "\n".join(lines)


def report_street_leaks(hands):
    lines = [hdr("3. PER-STREET CHIP LEAKS")]
    lines.append("  (Attributed to the street where the hand ended)\n")

    by_st = {s: {"total": 0, "count": 0, "w_chips": 0, "w_n": 0,
                  "l_chips": 0, "l_n": 0} for s in STREETS}
    for h in hands:
        s = by_st.get(h.ending_street)
        if not s:
            continue
        s["total"] += h.our_delta
        s["count"] += 1
        if h.our_delta > 0:
            s["w_chips"] += h.our_delta
            s["w_n"] += 1
        elif h.our_delta < 0:
            s["l_chips"] += h.our_delta
            s["l_n"] += 1

    lines.append(
        f"  {'Street':<12} {'Hands':>6} {'Net':>8} {'Avg':>7} | "
        f"{'Wins':>5} {'W.Chips':>8} | {'Losses':>6} {'L.Chips':>8}"
    )
    lines.append(
        f"  {'-' * 12} {'-' * 6} {'-' * 8} {'-' * 7} | "
        f"{'-' * 5} {'-' * 8} | {'-' * 6} {'-' * 8}"
    )
    grand = 0
    for st in STREETS:
        s = by_st[st]
        grand += s["total"]
        lines.append(
            f"  {st:<12} {s['count']:>6} {s['total']:>+8d} "
            f"{safe_div(s['total'], s['count']):>+7.1f} | "
            f"{s['w_n']:>5} {s['w_chips']:>+8d} | "
            f"{s['l_n']:>6} {s['l_chips']:>+8d}"
        )
    lines.append(f"\n  Street net sum: {grand:+d}  (should match overall total)")

    # Average incremental bets per street
    bet_sums = {st: {"our": 0, "opp": 0, "n": 0} for st in STREETS}
    for h in hands:
        for st, bets in h.street_bets.items():
            bet_sums[st]["our"] += bets["our"]
            bet_sums[st]["opp"] += bets["opp"]
            bet_sums[st]["n"] += 1

    lines.append(f"\n  Avg incremental bets per street:")
    lines.append(f"  {'Street':<12} {'Ours':>8} {'Theirs':>8} {'Hands':>7}")
    for st in STREETS:
        b = bet_sums[st]
        if b["n"] == 0:
            continue
        lines.append(
            f"  {st:<12} {safe_div(b['our'], b['n']):>8.1f} "
            f"{safe_div(b['opp'], b['n']):>8.1f} {b['n']:>7}"
        )
    return "\n".join(lines)


def report_action_freq(hands):
    lines = [hdr("4. ACTION FREQUENCIES")]
    ours, our_tot = count_actions_by_street(hands, "our_actions")
    opps, opp_tot = count_actions_by_street(hands, "opp_actions")

    lines.append(
        f"\n  {'':12s} | {'--- AM Radio ---':^35s} "
        f"| {'--- Opponents ---':^35s}"
    )
    lines.append(
        f"  {'Street':<12} | {'FOLD':>8} {'CHECK':>8} {'CALL':>8} {'RAISE':>8} "
        f"| {'FOLD':>8} {'CHECK':>8} {'CALL':>8} {'RAISE':>8}"
    )
    lines.append(
        f"  {'-' * 12} | {'-' * 8} {'-' * 8} {'-' * 8} {'-' * 8} "
        f"| {'-' * 8} {'-' * 8} {'-' * 8} {'-' * 8}"
    )
    for st in STREETS:
        lines.append(
            f"  {st:<12} | {fmt_pcts(ours[st], our_tot[st])} "
            f"| {fmt_pcts(opps[st], opp_tot[st])}"
        )

    lines.append(f"\n  Raw counts:")
    lines.append(
        f"  {'Street':<12} | {'FOLD':>6} {'CHECK':>6} {'CALL':>6} {'RAISE':>6} "
        f"| {'FOLD':>6} {'CHECK':>6} {'CALL':>6} {'RAISE':>6}"
    )
    lines.append(
        f"  {'-' * 12} | {'-' * 6} {'-' * 6} {'-' * 6} {'-' * 6} "
        f"| {'-' * 6} {'-' * 6} {'-' * 6} {'-' * 6}"
    )
    for st in STREETS:
        lines.append(
            f"  {st:<12} | {fmt_raw(ours[st])} "
            f"| {fmt_raw(opps[st])}"
        )
    return "\n".join(lines)


def report_big_pots(hands):
    lines = [hdr("5. BIG POT ANALYSIS")]
    lines.append(f"  (Hands where |delta| > {BIG_POT_THRESHOLD})\n")

    big = [h for h in hands if abs(h.our_delta) > BIG_POT_THRESHOLD]
    big_losses = [h for h in big if h.our_delta < 0]
    total_loss = sum(h.our_delta for h in hands if h.our_delta < 0)
    big_loss_sum = sum(h.our_delta for h in big_losses)

    lines.append(
        f"  Big pot hands: {len(big)} / {len(hands)} "
        f"({safe_div(len(big), len(hands)):.1%})"
    )
    lines.append(
        f"  Big pot losses: {big_loss_sum:+d} / {total_loss:+d} "
        f"({safe_div(big_loss_sum, total_loss):.1%} of all losses)"
    )
    lines.append(
        f"  Big pot wins:  {sum(h.our_delta for h in big if h.our_delta > 0):+d}"
    )

    worst = sorted(big_losses, key=lambda h: h.our_delta)[:20]
    lines.append(f"\n  Top {len(worst)} Biggest Losses:")
    lines.append(
        f"  {'Match':>7} {'Hand':>5} {'Delta':>7} {'Street':>10} "
        f"{'Pot':>5} {'Opponent':<20} Actions"
    )
    lines.append(
        f"  {'-' * 7} {'-' * 5} {'-' * 7} {'-' * 10} "
        f"{'-' * 5} {'-' * 20} {'-' * 30}"
    )
    for h in worst:
        act_parts = []
        for st in STREETS:
            if st in h.our_actions:
                act_parts.append(f"{st[:2]}:{'|'.join(h.our_actions[st])}")
        lines.append(
            f"  {h.match_id:>7} {h.hand_number:>5} {h.our_delta:>+7d} "
            f"{h.ending_street:>10} {h.pot_size:>5} "
            f"{h.opponent[:20]:<20} {' '.join(act_parts)}"
        )
    return "\n".join(lines)


def report_position(hands):
    lines = [hdr("6. POSITION ANALYSIS")]
    sb = [h for h in hands if h.our_sb]
    bb = [h for h in hands if not h.our_sb]

    for label, subset in [("SB", sb), ("BB", bb)]:
        n = len(subset)
        total = sum(h.our_delta for h in subset)
        wr = safe_div(sum(1 for h in subset if h.our_delta > 0), n)
        lines.append(
            f"  {label:<5} {n:>7} hands  {total:>+8d} chips  "
            f"avg {safe_div(total, n):>+6.1f}  win rate {wr:.1%}"
        )

    sb_folds = sum(1 for h in sb if h.we_folded)
    bb_folds = sum(1 for h in bb if h.we_folded)
    lines.append(
        f"\n  Our fold rate:  SB {safe_div(sb_folds, len(sb)):.1%}  "
        f"BB {safe_div(bb_folds, len(bb)):.1%}"
    )
    return "\n".join(lines)


def report_showdown(hands):
    lines = [hdr("7. SHOWDOWN ANALYSIS")]
    sd = [h for h in hands if h.is_showdown]
    nsd = [h for h in hands if not h.is_showdown]

    sd_w = [h for h in sd if h.our_delta > 0]
    sd_l = [h for h in sd if h.our_delta < 0]
    sd_d = [h for h in sd if h.our_delta == 0]

    lines.append(
        f"  Showdown hands: {len(sd)} / {len(hands)} "
        f"({safe_div(len(sd), len(hands)):.1%})"
    )
    lines.append(
        f"  Showdown record: {len(sd_w)}W / {len(sd_l)}L / {len(sd_d)}D  "
        f"(win rate {safe_div(len(sd_w), len(sd)):.1%})"
    )

    avg_w_pot = safe_div(sum(h.pot_size for h in sd_w), len(sd_w))
    avg_l_pot = safe_div(sum(h.pot_size for h in sd_l), len(sd_l))
    lines.append(f"  Avg pot at showdown: win={avg_w_pot:.1f}  loss={avg_l_pot:.1f}")

    sd_chips = sum(h.our_delta for h in sd)
    nsd_chips = sum(h.our_delta for h in nsd)
    lines.append(f"  Showdown net chips:     {sd_chips:+d}")
    lines.append(f"  Non-showdown net chips: {nsd_chips:+d}")

    our_folds = sum(1 for h in hands if h.we_folded)
    opp_folds = sum(1 for h in hands if h.opp_folded)
    lines.append(f"\n  Fold comparison:")
    lines.append(
        f"    We fold:  {our_folds:>6} "
        f"({safe_div(our_folds, len(hands)):.1%})"
    )
    lines.append(
        f"    Opp fold: {opp_folds:>6} "
        f"({safe_div(opp_folds, len(hands)):.1%})"
    )
    return "\n".join(lines)


def report_opponent_profiles(hands, match_results):
    lines = [hdr("8. OPPONENT PROFILES (5 WORST)")]

    by_opp_match = defaultdict(lambda: {"chips": 0, "matches": 0})
    for r in match_results:
        by_opp_match[r["opponent"]]["chips"] += r["delta"]
        by_opp_match[r["opponent"]]["matches"] += 1

    opp_hands = defaultdict(list)
    for h in hands:
        opp_hands[h.opponent].append(h)

    worst = sorted(by_opp_match.items(), key=lambda x: x[1]["chips"])[:5]

    for opp_name, stats in worst:
        oh = opp_hands.get(opp_name, [])
        n = len(oh)
        lines.append(
            f"\n  -- {opp_name} "
            f"({stats['chips']:+d} chips, {stats['matches']} matches, "
            f"{n} hands) --"
        )

        their_counts, their_totals = count_actions_by_street(oh, "opp_actions")

        lines.append(
            f"    {'Street':<12} {'FOLD':>7} {'CHECK':>7} "
            f"{'CALL':>7} {'RAISE':>7} {'Aggr':>7}"
        )
        for st in STREETS:
            t = their_totals[st]
            if t == 0:
                continue
            parts = [
                f"{safe_div(their_counts[st][a], t):>6.0%}"
                for a in ACTION_TYPES
            ]
            rc = their_counts[st]["RAISE"] + their_counts[st]["CALL"]
            aggr = safe_div(their_counts[st]["RAISE"], rc)
            lines.append(f"    {st:<12} {' '.join(parts)} {aggr:>6.0%}")

        sd_n = sum(1 for h in oh if h.is_showdown)
        opp_fold_n = sum(1 for h in oh if h.opp_folded)
        lines.append(
            f"    Showdown rate: {safe_div(sd_n, n):.1%}  "
            f"Fold rate: {safe_div(opp_fold_n, n):.1%}"
        )
    return "\n".join(lines)


# ── Main Pipeline ──────────────────────────────────────────────────────

def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.join(script_dir, "..")
    default_csv_dir = os.path.join(base_dir, "results", "tournament_csvs")

    csv_dir = sys.argv[1] if len(sys.argv) > 1 else default_csv_dir
    csv_dir = os.path.abspath(csv_dir)

    if not os.path.isdir(csv_dir):
        print(f"Error: CSV directory not found: {csv_dir}", file=sys.stderr)
        sys.exit(1)

    metadata = load_metadata(csv_dir)
    csv_files = sorted(f for f in os.listdir(csv_dir) if f.endswith(".csv"))
    print(f"Processing {len(csv_files)} match files...", file=sys.stderr)

    all_hands = []
    match_results = []
    errors = []

    for fname in csv_files:
        mid = match_id_from_filename(fname)
        if mid is None:
            errors.append(f"{fname}: could not extract match ID")
            continue

        try:
            rows, t0, t1, our_idx = parse_csv_file(os.path.join(csv_dir, fname))
            if our_idx == -1:
                errors.append(f"{fname}: {BOT_NAME} not found in header")
                continue

            opponent = t1 if our_idx == 0 else t0
            meta = metadata.get(mid, {})
            meta_bank = None
            if meta:
                try:
                    meta_bank = int(meta["bankroll"])
                except (ValueError, KeyError):
                    pass

            hands = analyze_match_hands(
                rows, our_idx, mid, opponent, meta_bank
            )
            all_hands.extend(hands)

            total_delta = (
                meta_bank if meta_bank is not None
                else sum(h.our_delta for h in hands)
            )
            match_results.append({
                "match_id": mid,
                "opponent": opponent,
                "delta": total_delta,
                "bot_version": meta.get("bot_version", "unknown"),
            })
        except Exception as e:
            errors.append(f"{fname}: {e}")

    print(
        f"Parsed: {len(match_results)} matches, {len(all_hands)} hands, "
        f"{len(errors)} errors",
        file=sys.stderr,
    )

    sections = [
        report_overall(all_hands, match_results),
        report_per_opponent(match_results),
        report_street_leaks(all_hands),
        report_action_freq(all_hands),
        report_big_pots(all_hands),
        report_position(all_hands),
        report_showdown(all_hands),
        report_opponent_profiles(all_hands, match_results),
    ]

    if errors:
        err_lines = [hdr("PARSE ERRORS")]
        for e in errors:
            err_lines.append(f"  {e}")
        sections.append("\n".join(err_lines))

    report = "\n".join(sections) + "\n"
    print(report)

    out_path = os.path.join(base_dir, "results", "tournament_analysis.txt")
    with open(out_path, "w") as f:
        f.write(report)
    print(f"Saved to {out_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
