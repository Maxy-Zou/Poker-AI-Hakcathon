#!/usr/bin/env python3
"""Counterfactual analysis of tournament match data.

Parses tournament CSVs with full card visibility, computes true equity
(both hands known) for fold decisions, and sweeps key thresholds to
find optimal values based on measured EV impact.

Usage:
    cd poker-engine-2026 && source pokerenv/bin/activate
    python scripts/counterfactual_analysis.py
"""

import csv
import os
import re
import sys
import time
from collections import defaultdict
from itertools import combinations

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from bots.foundation.constants import DECK_SIZE, NUM_RANKS, RANKS, SUITS
from bots.foundation.hand_evaluator import get_evaluator
from bots.foundation.equity import (
    compute_equity_exact, compute_equity_mc, preflop_equity,
    infer_discard_weights,
)
from gym_env import PokerEnv

BOT_NAME = "AM Radio"
STREET_NAMES = ["Pre-Flop", "Flop", "Turn", "River"]
STREET_IDX = {"Pre-Flop": 0, "Flop": 1, "Turn": 2, "River": 3}
_int_to_card = PokerEnv.int_to_card


# ── Card Parsing ──────────────────────────────────────────────────────

def card_str_to_int(s):
    """Convert card string like '8s' to integer card ID."""
    return SUITS.index(s[1]) * NUM_RANKS + RANKS.index(s[0])


def parse_cards(s):
    """Parse CSV card list like \"['8s','9d']\" into list of ints."""
    return [card_str_to_int(m) for m in re.findall(r"'([2-9A][dhs])'", s)]


# ── CSV Parsing ───────────────────────────────────────────────────────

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


def extract_hands(filepath):
    """Extract hand-level decision data from a CSV file."""
    with open(filepath) as f:
        header = f.readline().strip()
        t0, t1, our_idx = parse_header(header)
        if our_idx == -1:
            return [], "Unknown"
        rows = list(csv.DictReader(f))

    opponent = t1 if our_idx == 0 else t0
    ok = str(our_idx)
    opk = str(1 - our_idx)
    obc = f"team_{our_idx}_bet"
    opbc = f"team_{1 - our_idx}_bet"
    occ = f"team_{our_idx}_cards"
    opcc = f"team_{1 - our_idx}_cards"
    odc = f"team_{our_idx}_discarded"
    opdc = f"team_{1 - our_idx}_discarded"
    bank_col = f"team_{our_idx}_bankroll"

    by_hand = defaultdict(list)
    for r in rows:
        by_hand[int(r["hand_number"])].append(r)

    hand_nums = sorted(by_hand)
    hands = []

    for i, hnum in enumerate(hand_nums):
        acts = by_hand[hnum]
        start_bank = int(acts[0][bank_col])
        delta = (int(by_hand[hand_nums[i + 1]][0][bank_col]) - start_bank
                 if i + 1 < len(hand_nums) else 0)

        game = [a for a in acts if a["action_type"] != "DISCARD"]
        if not game:
            continue

        last = acts[-1]
        our_5 = parse_cards(last[occ])
        opp_5 = parse_cards(last[opcc])
        board = parse_cards(last["board_cards"])
        our_disc = parse_cards(last[odc])
        opp_disc = parse_cards(last[opdc])

        # Post-discard 2-card hands
        disc_set_o = set(our_disc)
        disc_set_p = set(opp_disc)
        our_2 = ([c for c in our_5 if c not in disc_set_o]
                 if len(our_disc) == 3 else our_5)
        opp_2 = ([c for c in opp_5 if c not in disc_set_p]
                 if len(opp_disc) == 3 else opp_5)

        last_game = game[-1]
        we_folded = (last_game["action_type"] == "FOLD"
                     and last_game["active_team"] == ok)
        opp_folded = (last_game["action_type"] == "FOLD"
                      and last_game["active_team"] == opk)
        is_showdown = last_game["action_type"] != "FOLD"
        ending_street = last_game["street"]

        fold_info = None
        if we_folded:
            fr = last_game
            f_si = STREET_IDX.get(fr["street"], 0)

            # Compute pot and continue_cost from action sequence
            # since bet columns only show matched amounts between streets
            our_contrib = 1  # ante/blind
            opp_contrib = 1
            our_street_bet = 0
            opp_street_bet = 0
            prev_street = None
            for act in game:
                act_st = act["street"]
                if act_st != prev_street:
                    # New street: commit previous street bets
                    our_contrib += our_street_bet
                    opp_contrib += opp_street_bet
                    our_street_bet = 0
                    opp_street_bet = 0
                    prev_street = act_st
                atype = act["action_type"]
                ateam = act["active_team"]
                aamt = int(act.get("action_amount", 0))
                if atype == "RAISE":
                    if ateam == ok:
                        our_street_bet = max(our_street_bet, opp_street_bet) + aamt
                    else:
                        opp_street_bet = max(our_street_bet, opp_street_bet) + aamt
                elif atype == "CALL":
                    if ateam == ok:
                        our_street_bet = opp_street_bet
                    else:
                        opp_street_bet = our_street_bet
            # Current street bets at fold point
            f_cost = max(0, opp_street_bet - our_street_bet)
            f_pot = (our_contrib + opp_contrib + our_street_bet + opp_street_bet)
            f_odds = f_cost / (f_cost + f_pot) if (f_cost + f_pot) > 0 else 0
            # Board at fold point
            if f_si == 0:
                f_board = []
            elif f_si == 1:
                f_board = board[:3]
            elif f_si == 2:
                f_board = board[:4]
            else:
                f_board = board[:5]

            fold_info = {
                "street": fr["street"], "street_idx": f_si,
                "continue_cost": f_cost, "pot": f_pot,
                "pot_odds": f_odds, "board": f_board,
            }

        # Position: SB = first preflop actor
        pf = [a for a in game if a["street"] == "Pre-Flop"]
        our_sb = bool(pf and pf[0]["active_team"] == ok)

        hands.append({
            "hand_number": hnum, "our_5": our_5, "opp_5": opp_5,
            "our_2": our_2, "opp_2": opp_2, "board": board,
            "our_disc": our_disc, "opp_disc": opp_disc,
            "delta": delta, "we_folded": we_folded,
            "opp_folded": opp_folded, "is_showdown": is_showdown,
            "ending_street": ending_street, "fold_info": fold_info,
            "opponent": opponent, "our_sb": our_sb,
        })

    return hands, opponent


# ── Equity Computation ────────────────────────────────────────────────

def compute_true_equity(our_2, opp_2, board, our_disc, opp_disc):
    """True equity knowing both hands. Exact on river/turn, MC on flop."""
    if len(our_2) != 2 or len(opp_2) != 2:
        return None

    ev = get_evaluator()
    dead = set(our_disc) | set(opp_disc)

    if len(board) == 5:
        our_h = [_int_to_card(c) for c in our_2]
        opp_h = [_int_to_card(c) for c in opp_2]
        brd = [_int_to_card(c) for c in board]
        our_r = ev.evaluate(our_h, brd)
        opp_r = ev.evaluate(opp_h, brd)
        return 1.0 if our_r < opp_r else (0.5 if our_r == opp_r else 0.0)

    known = set(our_2) | set(opp_2) | set(board) | dead
    remaining = [i for i in range(DECK_SIZE) if i not in known]
    board_needed = 5 - len(board)
    if board_needed > len(remaining):
        return 0.5

    our_h = [_int_to_card(c) for c in our_2]
    opp_h = [_int_to_card(c) for c in opp_2]
    brd_prefix = [_int_to_card(c) for c in board]

    if board_needed <= 2:
        wins = ties = total = 0
        for combo in combinations(remaining, board_needed):
            full = brd_prefix + [_int_to_card(c) for c in combo]
            r_o = ev.evaluate(our_h, full)
            r_p = ev.evaluate(opp_h, full)
            if r_o < r_p:
                wins += 1
            elif r_o == r_p:
                ties += 1
            total += 1
        return (wins + ties * 0.5) / total if total else 0.5
    else:
        import random
        wins = ties = 0
        n = 300
        for _ in range(n):
            s = random.sample(remaining, board_needed)
            full = brd_prefix + [_int_to_card(c) for c in s]
            r_o = ev.evaluate(our_h, full)
            r_p = ev.evaluate(opp_h, full)
            if r_o < r_p:
                wins += 1
            elif r_o == r_p:
                ties += 1
        return (wins + ties * 0.5) / n


def compute_bot_equity(our_cards, board, our_disc, opp_disc, street_idx):
    """Estimate what our bot would have computed (one-sided)."""
    if street_idx == 0 and len(our_cards) == 5:
        return preflop_equity(our_cards, num_sims=25)

    if len(our_cards) != 2:
        return None

    dead = list(set(our_disc) | set(opp_disc))

    wfn = infer_discard_weights(opp_disc) if len(opp_disc) == 3 else None
    return compute_equity_exact(our_cards, board, dead, weight_fn=wfn)


# ── Analysis ──────────────────────────────────────────────────────────

def safe_div(n, d):
    return n / d if d else 0.0


def collect_csv_files(base_dir):
    """Find all tournament CSV files across version directories."""
    results_dir = os.path.join(base_dir, "results")
    dirs = [
        os.path.join(results_dir, "tournament_csvs"),
        os.path.join(results_dir, "v5_tournament_csvs"),
        os.path.join(results_dir, "v6_tournament_csvs"),
    ]
    files = []
    for d in dirs:
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.endswith(".csv"):
                    files.append(os.path.join(d, f))
    return files


def run_threshold_sweep(fold_equities, sample_ratios=None):
    """Sweep key thresholds against fold decisions to find optimal values."""
    if sample_ratios is None:
        sample_ratios = {}
    # Current thresholds and sweep ranges
    sweeps = {
        "PLAY_THRESHOLD": {
            "current": 0.60, "lo": 0.50, "hi": 0.66, "step": 0.02,
            "filter": lambda fe: fe["street_idx"] in (1, 2),  # flop/turn
        },
        "river_call_thresh": {
            "current": 0.65, "lo": 0.55, "hi": 0.76, "step": 0.02,
            "filter": lambda fe: fe["street_idx"] == 3,
        },
        "PREFLOP_OFFSET": {
            "current": 0.70, "lo": 0.60, "hi": 0.78, "step": 0.02,
            "note": "(effective preflop threshold = PLAY + OFFSET)",
            "filter": lambda fe: fe["street_idx"] == 0,
        },
    }

    results = {}
    for param, cfg in sweeps.items():
        eligible = [fe for fe in fold_equities
                    if cfg["filter"](fe) and fe["bot_eq"] is not None
                    and fe["continue_cost"] > 0]
        current = cfg["current"]
        sweep_vals = []
        v = cfg["lo"]
        while v <= cfg["hi"] + 0.001:
            # Folds where bot_eq is between v and current threshold
            # If v < current: these folds become calls (loosening)
            # If v > current: fewer calls become folds (tightening)
            ev_change = 0.0
            changed = 0
            for fe in eligible:
                beq = fe["bot_eq"]
                teq = fe["true_eq"]
                if teq is None:
                    continue
                # Would this decision change?
                # Current: folded because bot_eq < current_threshold (approximately)
                # New: would call if bot_eq >= v
                if v <= beq < current:
                    # This fold becomes a call (loosening)
                    call_ev = teq * (fe["pot"] + fe["continue_cost"]) - fe["continue_cost"]
                    ev_change += call_ev
                    changed += 1
                elif current <= beq < v:
                    # This was already above current, shouldn't have folded with current...
                    # But might have folded due to other factors (investment cap, etc.)
                    pass
            # Scale by sample ratio for affected streets
            streets = [fe["street"] for fe in eligible
                       if fe["bot_eq"] is not None and fe["true_eq"] is not None]
            avg_ratio = 1.0
            if streets:
                ratios = [sample_ratios.get(s, 1.0) for s in set(streets)]
                avg_ratio = sum(ratios) / len(ratios)
            sweep_vals.append((v, ev_change * avg_ratio, changed))
            v += cfg["step"]
        results[param] = {"sweep": sweep_vals, "current": current,
                          "note": cfg.get("note", "")}
    return results


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.join(script_dir, "..")
    results_dir = os.path.join(base_dir, "results")
    os.makedirs(results_dir, exist_ok=True)

    csv_files = collect_csv_files(base_dir)
    print(f"Found {len(csv_files)} tournament CSV files", file=sys.stderr)

    # ── Phase 1: Parse CSVs ───────────────────────────────────────────
    all_hands = []
    parse_errors = 0
    t0 = time.time()

    for i, fp in enumerate(csv_files):
        if (i + 1) % 100 == 0:
            print(f"  Parsing {i+1}/{len(csv_files)}...", file=sys.stderr)
        try:
            hands, _ = extract_hands(fp)
            all_hands.extend(hands)
        except Exception:
            parse_errors += 1

    print(f"Parsed {len(all_hands)} hands ({parse_errors} errors) "
          f"in {time.time()-t0:.1f}s", file=sys.stderr)

    all_folds = [h for h in all_hands if h["we_folded"] and h["fold_info"]]
    showdowns = [h for h in all_hands if h["is_showdown"]]
    opp_folds = [h for h in all_hands if h["opp_folded"]]

    print(f"Folds: {len(all_folds)}  Showdowns: {len(showdowns)}  "
          f"OppFolds: {len(opp_folds)}", file=sys.stderr)

    # Sample folds per street to keep computation tractable
    import random
    random.seed(42)
    MAX_PER_STREET = 5000
    folds_by_street = {s: [] for s in STREET_NAMES}
    for h in all_folds:
        st = h["fold_info"]["street"]
        folds_by_street[st].append(h)

    folds = []
    sample_ratios = {}
    for st in STREET_NAMES:
        st_folds = folds_by_street[st]
        total = len(st_folds)
        if total > MAX_PER_STREET:
            sampled = random.sample(st_folds, MAX_PER_STREET)
            sample_ratios[st] = total / MAX_PER_STREET
            print(f"  {st}: sampling {MAX_PER_STREET}/{total} folds "
                  f"(ratio {sample_ratios[st]:.1f}x)", file=sys.stderr)
        else:
            sampled = st_folds
            sample_ratios[st] = 1.0
        folds.extend(sampled)

    print(f"Computing equity for {len(folds)} sampled folds...",
          file=sys.stderr)

    # ── Phase 2: Compute equity for fold decisions ────────────────────
    fold_equities = []
    bad_folds = {s: [] for s in STREET_NAMES}
    good_fold_count = {s: 0 for s in STREET_NAMES}

    t1 = time.time()
    for i, h in enumerate(folds):
        if (i + 1) % 2000 == 0:
            el = time.time() - t1
            rate = (i + 1) / el
            eta = (len(folds) - i - 1) / rate
            print(f"  Equity {i+1}/{len(folds)} ({rate:.0f}/s, "
                  f"ETA {eta:.0f}s)...", file=sys.stderr)

        fi = h["fold_info"]
        st = fi["street"]
        si = fi["street_idx"]
        brd = fi["board"]

        # True equity (both hands known)
        if si == 0:
            true_eq = None  # preflop 5v5 too complex
        else:
            true_eq = compute_true_equity(
                h["our_2"], h["opp_2"], brd, h["our_disc"], h["opp_disc"])

        # Bot equity (one-sided, what bot computed)
        cards = h["our_5"] if si == 0 else h["our_2"]
        bot_eq = compute_bot_equity(cards, brd, h["our_disc"], h["opp_disc"], si)

        pot_odds = fi["pot_odds"]
        pot = fi["pot"]
        cost = fi["continue_cost"]

        fe = {"street": st, "street_idx": si, "true_eq": true_eq,
              "bot_eq": bot_eq, "pot_odds": pot_odds, "pot": pot,
              "continue_cost": cost, "opponent": h["opponent"],
              "our_sb": h["our_sb"]}
        fold_equities.append(fe)

        if true_eq is not None and cost > 0 and true_eq > pot_odds:
            ev_lost = true_eq * (pot + cost) - cost
            bad_folds[st].append({
                "true_eq": true_eq, "bot_eq": bot_eq,
                "pot_odds": pot_odds, "ev_lost": ev_lost,
                "pot": pot, "cost": cost,
            })
        elif true_eq is not None:
            good_fold_count[st] += 1

    print(f"Equity computed in {time.time()-t1:.1f}s", file=sys.stderr)

    # ── Phase 3: Showdown analysis ────────────────────────────────────
    sd_wins = sd_losses = sd_win_chips = sd_loss_chips = 0
    sd_by_street = {s: {"w": 0, "l": 0, "wc": 0, "lc": 0} for s in STREET_NAMES}
    for h in showdowns:
        st = h["ending_street"]
        if h["delta"] > 0:
            sd_wins += 1
            sd_win_chips += h["delta"]
            if st in sd_by_street:
                sd_by_street[st]["w"] += 1
                sd_by_street[st]["wc"] += h["delta"]
        elif h["delta"] < 0:
            sd_losses += 1
            sd_loss_chips += h["delta"]
            if st in sd_by_street:
                sd_by_street[st]["l"] += 1
                sd_by_street[st]["lc"] += h["delta"]

    # ── Phase 4: Threshold sweep ──────────────────────────────────────
    sweep_results = run_threshold_sweep(fold_equities, sample_ratios)

    # ── Phase 5: Position analysis of folds ───────────────────────────
    sb_folds = [fe for fe in fold_equities if fe["our_sb"]]
    bb_folds = [fe for fe in fold_equities if not fe["our_sb"]]

    # ── Phase 6: Generate report ──────────────────────────────────────
    lines = []
    lines.append("=" * 70)
    lines.append("  COUNTERFACTUAL ANALYSIS REPORT")
    lines.append("=" * 70)
    lines.append(f"\n  Total hands analyzed: {len(all_hands)}")
    lines.append(f"  We folded:     {len(all_folds)} ({safe_div(len(all_folds), len(all_hands)):.1%})")
    lines.append(f"  Sampled:       {len(folds)} folds for equity computation")
    lines.append(f"  Showdowns:     {len(showdowns)} ({safe_div(len(showdowns), len(all_hands)):.1%})")
    lines.append(f"  Opp folded:    {len(opp_folds)} ({safe_div(len(opp_folds), len(all_hands)):.1%})")

    # ── Bad Folds ─────────────────────────────────────────────────────
    lines.append(f"\n{'='*70}")
    lines.append("  BAD FOLDS (true equity > pot odds → profitable to call)")
    lines.append("=" * 70)
    total_ev_lost = 0
    lines.append(f"  {'Street':<12} {'Bad':>6} {'Good':>6} {'Bad%':>6}  "
                 f"{'EV Lost*':>9} {'Avg EV':>7}  {'Scale':>5}")
    lines.append(f"  {'-'*12} {'-'*6} {'-'*6} {'-'*6}  {'-'*9} {'-'*7}  {'-'*5}")
    for st in STREET_NAMES:
        bf = bad_folds[st]
        gf = good_fold_count[st]
        ratio = sample_ratios.get(st, 1.0)
        ev_sampled = sum(f["ev_lost"] for f in bf)
        ev_scaled = ev_sampled * ratio  # scale up to full dataset
        total_ev_lost += ev_scaled
        pct = safe_div(len(bf), len(bf) + gf)
        lines.append(
            f"  {st:<12} {int(len(bf)*ratio):>6} {int(gf*ratio):>6} {pct:>5.0%}  "
            f"{ev_scaled:>+9.1f} {safe_div(ev_sampled, len(bf)):>+7.1f}  "
            f"{ratio:>5.1f}")
    lines.append(f"\n  * EV scaled by sample ratio to estimate full dataset")
    lines.append(f"  TOTAL EV LEFT ON TABLE: {total_ev_lost:>+.1f} chips "
                 f"(across {len(csv_files)} matches)")
    lines.append(f"  Per-match avg: {safe_div(total_ev_lost, len(csv_files)):>+.1f}")

    # Top bad folds
    all_bad = []
    for st, bf_list in bad_folds.items():
        for bf in bf_list:
            bf["_street"] = st
            all_bad.append(bf)
    all_bad.sort(key=lambda x: -x["ev_lost"])

    lines.append(f"\n  Top 20 Worst Bad Folds:")
    lines.append(f"  {'Street':<12} {'TrueEq':>7} {'BotEq':>7} "
                 f"{'PotOdds':>8} {'Pot':>5} {'Cost':>5} {'EV Lost':>8}")
    lines.append(f"  {'-'*12} {'-'*7} {'-'*7} {'-'*8} {'-'*5} {'-'*5} {'-'*8}")
    for bf in all_bad[:20]:
        beq = f"{bf['bot_eq']:.2f}" if bf["bot_eq"] is not None else "  N/A"
        lines.append(
            f"  {bf['_street']:<12} {bf['true_eq']:>7.2f} {beq:>7} "
            f"{bf['pot_odds']:>8.2f} {bf['pot']:>5} {bf['cost']:>5} "
            f"{bf['ev_lost']:>+8.1f}")

    # ── Bot Equity Distribution at Fold Points ────────────────────────
    lines.append(f"\n{'='*70}")
    lines.append("  BOT EQUITY DISTRIBUTION AT FOLD POINTS")
    lines.append("=" * 70)

    for st_name in STREET_NAMES:
        st_folds = [fe for fe in fold_equities
                     if fe["street"] == st_name and fe["bot_eq"] is not None]
        if not st_folds:
            continue

        buckets = defaultdict(lambda: {"n": 0, "true_wins": 0, "true_sum": 0.0,
                                       "ev_sum": 0.0})
        for fe in st_folds:
            b = round(fe["bot_eq"] * 20) / 20  # 0.05 buckets
            buckets[b]["n"] += 1
            if fe["true_eq"] is not None:
                buckets[b]["true_sum"] += fe["true_eq"]
                if fe["true_eq"] > 0.5:
                    buckets[b]["true_wins"] += 1
                if fe["continue_cost"] > 0:
                    call_ev = (fe["true_eq"] * (fe["pot"] + fe["continue_cost"])
                               - fe["continue_cost"])
                    buckets[b]["ev_sum"] += call_ev

        lines.append(f"\n  --- {st_name} ---")
        lines.append(f"  {'BotEq':>7} {'Count':>6} {'AvgTrueEq':>10} "
                     f"{'WouldWin%':>10} {'CallEV':>8}")
        for b in sorted(buckets):
            d = buckets[b]
            avg_t = safe_div(d["true_sum"], d["n"])
            wpct = safe_div(d["true_wins"], d["n"]) * 100
            avg_ev = safe_div(d["ev_sum"], d["n"])
            lines.append(f"  {b:>7.2f} {d['n']:>6} {avg_t:>10.3f} "
                         f"{wpct:>9.1f}% {avg_ev:>+8.1f}")

    # ── Showdown Analysis ─────────────────────────────────────────────
    lines.append(f"\n{'='*70}")
    lines.append("  SHOWDOWN ANALYSIS")
    lines.append("=" * 70)
    total_sd = sd_wins + sd_losses
    lines.append(f"  Record: {sd_wins}W / {sd_losses}L  "
                 f"Win rate: {safe_div(sd_wins, total_sd):.1%}")
    lines.append(f"  Win chips: {sd_win_chips:+d}  "
                 f"Loss chips: {sd_loss_chips:+d}  "
                 f"Net: {sd_win_chips + sd_loss_chips:+d}")

    lines.append(f"\n  {'Street':<12} {'Wins':>6} {'Losses':>6} "
                 f"{'WinChips':>9} {'LossChips':>10}")
    for st in STREET_NAMES:
        d = sd_by_street[st]
        if d["w"] + d["l"] == 0:
            continue
        lines.append(f"  {st:<12} {d['w']:>6} {d['l']:>6} "
                     f"{d['wc']:>+9d} {d['lc']:>+10d}")

    # ── Position Analysis ─────────────────────────────────────────────
    lines.append(f"\n{'='*70}")
    lines.append("  FOLD POSITION ANALYSIS")
    lines.append("=" * 70)
    for label, subset in [("SB", sb_folds), ("BB", bb_folds)]:
        n = len(subset)
        bad_n = sum(1 for fe in subset
                    if fe["true_eq"] is not None
                    and fe["continue_cost"] > 0
                    and fe["true_eq"] > fe["pot_odds"])
        lines.append(f"  {label}: {n} folds, {bad_n} bad "
                     f"({safe_div(bad_n, n):.1%})")

    # ── Threshold Sweep ───────────────────────────────────────────────
    lines.append(f"\n{'='*70}")
    lines.append("  THRESHOLD SWEEP")
    lines.append("=" * 70)

    for param, data in sweep_results.items():
        note = data.get("note", "")
        lines.append(f"\n  --- {param} {note} ---")
        lines.append(f"  {'Value':>7} {'EV Impact':>10} {'Decisions':>10}")
        lines.append(f"  {'-'*7} {'-'*10} {'-'*10}")
        best = None
        for val, ev, changed in data["sweep"]:
            marker = " <-- current" if abs(val - data["current"]) < 0.001 else ""
            lines.append(f"  {val:>7.2f} {ev:>+10.1f} {changed:>10}{marker}")
            if best is None or ev > best[1]:
                best = (val, ev, changed)
        if best and best[1] > 0:
            lines.append(f"  >>> Optimal: {best[0]:.2f} "
                         f"(EV gain: {best[1]:+.1f} over {best[2]} decisions)")

    # ── Opponent-Specific Fold Analysis ───────────────────────────────
    lines.append(f"\n{'='*70}")
    lines.append("  OPPONENT-SPECIFIC BAD FOLD ANALYSIS (Top 10)")
    lines.append("=" * 70)

    opp_bad = defaultdict(lambda: {"bad": 0, "total": 0, "ev_lost": 0.0})
    for fe in fold_equities:
        opp = fe["opponent"]
        opp_bad[opp]["total"] += 1
        if (fe["true_eq"] is not None and fe["continue_cost"] > 0
                and fe["true_eq"] > fe["pot_odds"]):
            opp_bad[opp]["bad"] += 1
            opp_bad[opp]["ev_lost"] += (
                fe["true_eq"] * (fe["pot"] + fe["continue_cost"])
                - fe["continue_cost"])

    ranked = sorted(opp_bad.items(), key=lambda x: -x[1]["ev_lost"])
    lines.append(f"  {'Opponent':<30} {'Folds':>6} {'Bad':>5} "
                 f"{'Bad%':>5} {'EV Lost':>9}")
    lines.append(f"  {'-'*30} {'-'*6} {'-'*5} {'-'*5} {'-'*9}")
    for opp, d in ranked[:10]:
        lines.append(
            f"  {opp[:30]:<30} {d['total']:>6} {d['bad']:>5} "
            f"{safe_div(d['bad'], d['total']):>4.0%} {d['ev_lost']:>+9.1f}")

    # ── Recommendations ───────────────────────────────────────────────
    lines.append(f"\n{'='*70}")
    lines.append("  RECOMMENDATIONS")
    lines.append("=" * 70)

    for param, data in sweep_results.items():
        best = max(data["sweep"], key=lambda x: x[1])
        current = data["current"]
        if best[1] > 10:  # only recommend if significant EV gain
            direction = "lower" if best[0] < current else "raise"
            lines.append(
                f"  {param}: {direction} from {current:.2f} to {best[0]:.2f} "
                f"(+{best[1]:.0f} EV across {best[2]} decisions)")
        else:
            lines.append(f"  {param}: keep at {current:.2f} (no significant gain)")

    lines.append(f"\n  Per-match EV impact estimates assume similar opponent distribution.")
    lines.append(f"  Apply changes conservatively; revalidate via scrimmage.\n")

    report = "\n".join(lines)
    print(report)

    out_path = os.path.join(results_dir, "counterfactual_report.txt")
    with open(out_path, "w") as f:
        f.write(report)
    print(f"\nSaved to {out_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
