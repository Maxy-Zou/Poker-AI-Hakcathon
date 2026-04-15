# Progress

## 2026-03-21: Robustness & Win Rate Improvements (6 Steps)

### Changes
1. **Revert trapper check-back** — check_back_strong 0.45→0.55, restricted to protect/cautious modes only (removed trapper bypass that hurt catchup/desperation)
2. **Revert river bluff vs aggro** — Set `can_bluff = False` for aggressive/hyper_aggro/maniac (bluffing opponents who always call is -EV)
3. **Fix scrimmage timeout attribution** — Use `result["result"]` field instead of `my_reward > 0` for win/loss determination
4. **Time budget awareness** — Adaptive preflop sim count based on time_left (<50s: 100 sims, <150s: 250 sims, else default)
5. **Tighten CallingStation strategy** — play/strong thresh 0.48→0.50, strong_size 0.55→0.60, call_bonus 0.08→0.04
6. **Early-game investment cap** — Cap investment at 25 during warmup (<20 hands) to reduce misclassification damage

### Scrimmage Results (15 matches)
- **7-8**: -376 chips total (target 6+ met)
- Wins: LAG +668, GTO +1125, MimicAggro +3, cluster_3_foldy +912, cluster_0_aggressive +481, Me&Claude +1013, The_Collective +299
- Losses: TAG -327, CallingStation -1176, Adaptive -1172, Trapper -1204, MimicPassive -127, cluster_2_balanced -60, cluster_1_maniac -523, FLEXasHoldEm -288
- No timeouts, all matches completed cleanly

### Files Modified
- `bots/bot_hybrid.py` + `submission/player.py` — Steps 1, 2, 5, 6
- `bots/base_bot.py` + `submission/base_bot.py` — Step 4 (time budget)
- `scripts/run_scrimmage.py` — Step 3 (timeout attribution fix)

## 2026-03-20: Opponent Modeling Improvements (Phases 1-4)

### Changes
1. **hyper_aggro classification** — New opponent type for ultra-loose (VPIP>0.85, AF>2.0, FTB<0.15). Wider calling (play_thresh 0.40, call_bonus 0.15), traps more (monster_check 0.50), no bluffs. Weak-hand facing bet: calls with equity >= max(pot_odds-0.15, 0.30)
2. **Discard-based early classification** — New `DiscardProfile` tracks opponent discard patterns from hand 1. Bayesian model uses avg_discard_rank and pair_discard_freq to boost/reduce archetype posteriors before betting stats are available. Warmup reduced 30→20 hands
3. **Trapper improvements** — Detection threshold lowered 0.15→0.12, check_back_strong increased 0.40→0.60, facing-bet equity requirement raised 0.52→0.60. Added trapper archetype to Bayesian model with check-raise likelihood boost
4. **Passive-foldy response** — When foldy opponent has AF<0.6, their raises are treated as monsters (fold below 0.65 equity)
5. **Bayesian model expanded** — Added hyper_aggro and trapper archetypes, balanced prior reduced 0.49→0.36
6. **Hook-applied extras** — Preflop steal exploitation, opponent-type-aware river logic, station/foldy tuning

### Scrimmage Results (15 matches)
- **10-5**: +4,387 chips total
- Flipped Adaptive: -1167→+1251, MimicPassive: -17→+859
- Trapper improved: -758→-664 (still losing)
- MimicAggro still losing: -1329
- New losses: T:cluster_1_maniac -1232, N:Me_&_Claude -459, N:The_Collective -183

### Files Created
- `bots/foundation/discard_analyzer.py` + `submission/foundation/discard_analyzer.py`

### Files Modified
- `bots/bot_hybrid.py` + `submission/player.py` — All 4 phases + hook extras
- `bots/base_bot.py` + `submission/base_bot.py` — Discard profile wiring
- `bots/foundation/bayesian_model.py` + `submission/foundation/bayesian_model.py` — New archetypes + discard updates
- `bots/foundation/opponent_model.py` + `submission/foundation/opponent_model.py` — preflop_fold_to_raise (hook)

## 2026-03-20: Precomputed Hand Rank Tables + Exact Equity Enumeration

### Core Change
Replaced Monte Carlo sampling with precomputed lookup tables and exhaustive enumeration. The 27-card deck (C(27,5)=80,730 five-card hands, C(27,7)=888,030 seven-card hands) makes this feasible.

### Precomputed Tables
- **5-card table**: 80,730 entries, builds in 1.3s, 161 KB on disk
- **7-card table**: 888,030 entries, builds in 5.9s, 1.78 MB on disk
- Indexed by combinatorial number system for O(1) lookup
- Validated against Treys evaluator (100 random hands, 0 mismatches)

### Exact Equity (replaces Monte Carlo on all post-flop streets)
| Street | Scenarios | Old (MC) | New (Exact) | Speedup |
|--------|-----------|----------|-------------|---------|
| River | 91 | 91 exact, 4.5ms | 91 exact, 0.07ms | 64x faster |
| Turn | 1,365 | 1000 MC, ~50ms | 1,365 exact, 1ms | 50x faster + exact |
| Flop | 10,920 | 1000 MC, ~50ms | 10,920 exact, 9ms | 5x faster + exact |
| Discard | 109,200 | 2000 MC, ~100ms | 109,200 exact, 104ms | Same speed, 55x more scenarios |
| Preflop | 5000 MC | 1000 MC | 5000 MC (table lookup) | 5x more samples |

### Scrimmage Results
- **11-4 (target: 6+)**: +3,650 chips total across 15 matches (8 static + 7 tournament-profile bots)
- All matches well under time limit (max 75s vs 500s local limit)
- Estimated total match time for 1000 hands: ~135 seconds (9% of 1500s tournament budget)

### Files Created
- `bots/foundation/precompute.py` + `submission/foundation/precompute.py` — Table management and lookup
- `bots/foundation/tables/` + `submission/foundation/tables/` — Binary table files
- `scripts/generate_tables.py` — One-time table generation script

### Files Modified
- `bots/foundation/equity.py` + `submission/foundation/equity.py` — Rewritten with exact enumeration
- `bots/foundation/discard_optimizer.py` + `submission/foundation/discard_optimizer.py` — Uses exact equity
- `bots/base_bot.py` + `submission/base_bot.py` — Simplified equity flow, weight_fn on all streets
- `scripts/counterfactual_analysis.py` — Updated imports

## 2026-03-20: Data-Driven Counterfactual Analysis & Tournament Opponent Profiling

### Counterfactual Analysis
- Built `scripts/counterfactual_analysis.py` — analyzes 826 tournament CSVs (823K hands) with full card visibility
- Computes true equity (both hands known) and bot equity (one-sided) for fold decisions
- Sweeps key thresholds (PLAY_THRESHOLD, river_call_thresh, PREFLOP_OFFSET) to find optimal values
- **Key finding: Current thresholds are near-optimal.** All threshold loosening shows negative EV. No changes recommended.
- River folds biggest EV leak (~48K chips from bad folds), but caused by inherent one-sided equity estimation uncertainty
- BB position has higher bad fold rate (15.3%) vs SB (9.8%)
- Showdown win rate: 46.5% — winning more through aggression than showdowns

### Tournament Opponent Profiling
- Built `scripts/extract_opponent_profiles.py` — extracts per-opponent behavioral features from 826 tournament CSVs
- Identifies 99 unique opponents, clusters into 4 archetypes: foldy (21), balanced (49), maniac (14), aggressive (15)
- Top 3 nemeses: Me & Claude (-39K), The Collective (-33K), FLEXasHoldEm (-31K)
- Created `bots/bot_tournament_mimic.py` — data-driven mimic bot that derives thresholds from profile stats
- Updated `scripts/run_scrimmage.py` — loads tournament-profile bots (4 archetypes + 3 nemeses) alongside 8 static bots

### Scrimmage Results (Static + Tournament-Profile Bots)
- **9-6 (target: 6+ wins)**: +7,132 chips total across 15 matches
- Static wins: TAG +1118, LAG +1101, Adaptive +1070, GTO +1098 (4 matches timed out locally)
- Tournament archetype wins: foldy +1068, balanced +1066, maniac +632, aggressive +1063
- Nemesis results: FLEXasHoldEm +1103 (WIN), Me&Claude -1061 (LOSS), The Collective -1126 (LOSS)

### Files Created
- `poker-engine-2026/scripts/counterfactual_analysis.py` (~400 lines)
- `poker-engine-2026/scripts/extract_opponent_profiles.py` (~200 lines)
- `poker-engine-2026/bots/bot_tournament_mimic.py` (~130 lines)
- `poker-engine-2026/results/counterfactual_report.txt`
- `poker-engine-2026/results/tournament_opponent_profiles.json`

### Files Modified
- `poker-engine-2026/scripts/run_scrimmage.py` — Added tournament-profile bot loading

## 2026-03-19: Win-Rate Maximizing Strategy Overhaul

### Changes
1. **Graduated chip-position system** — 5 modes (protect/cautious/normal/catchup/desperation) based on `bankroll / remaining_hands`. Adjusts thresholds, bet sizing, bluff frequency, and investment caps dynamically
2. **NURSE_MULTIPLIER 1→2** — Bug fix: multiplier of 1 could lose matches to blind drain late-game
3. **Removed all 7 `random.random()` calls** — Replaced with deterministic mode-based decisions (e.g., check-trap only in protect/cautious, bluff only in catchup/desperation)
4. **Small-ball bet sizing** — Base sizes reduced ~40% (monster 0.85→0.55, strong 0.65→0.40, playable 0.50→0.35), scaled by mode multiplier (0.6x–1.5x)
5. **Dynamic investment cap** — Replaces fixed `my_bet > 35` with mode-based caps (15/25/25/50/100)

### Scrimmage Results
- **8-0 (target: 6+/8 wins)**: +11,347 chips total
- Wins: TAG +86, LAG +1215, CallingStation +2265, Adaptive +2848, GTO +1627, Trapper +1731, MimicAggro +540, MimicPassive +1035

### Files Modified
- `poker-engine-2026/bots/base_bot.py` — NURSE_MULTIPLIER 1→2
- `poker-engine-2026/submission/base_bot.py` — NURSE_MULTIPLIER 1→2
- `poker-engine-2026/bots/bot_hybrid.py` — Full strategy overhaul (all 5 changes)
- `poker-engine-2026/submission/player.py` — Mirrored bot_hybrid.py

## 2026-03-19: V6 Tournament Analysis & Bot Improvement (v7 candidate)

### Analysis
- Scraped and downloaded **267 v6 match CSVs** (267K hands analyzed)
- Overall: 132W/134L, -77,851 chips. 49.4% win rate but catastrophic losses
- **Key leaks identified**: River bleeding (-135K chips), 43.3% showdown win rate, big-pot losses (79% of total losses), hyper-aggressive opponents destroying us

### Bot Improvements (bot_hybrid.py + submission/player.py)
1. **Shover classification**: New opponent type for high-VPIP + high-aggression bots (VPIP>0.80, AF>2.0). Requires 0.72+ equity to play, 0.78+ for strong
2. **Large-pot discipline**: When already invested >35 chips with non-monster hand, cap escalation (check/call only with 0.70+ equity, fold otherwise)
3. **Tighter river calling**: Base threshold raised 0.65→0.70, large-bet threshold 0.72→0.78
4. **River de-escalation**: Monster hands facing river bets now call instead of re-raise; strong hands value bet smaller (35% pot, 50% frequency)

### Scrimmage Results
- **6-2 (target: 6+/8 wins)**: +4,862 chips total
- Wins: CallingStation +509, Adaptive +1042, GTO +1562, Trapper +1387, MimicAggro +872, MimicPassive +190
- Losses: TAG -613, LAG -87

### Files Created/Modified
- `poker-engine-2026/bots/bot_hybrid.py` — All 4 improvements
- `poker-engine-2026/submission/player.py` — Synced with bot_hybrid.py
- `poker-engine-2026/scripts/download_v6_playwright.py` — New download script
- `poker-engine-2026/scripts/download_v6_csvs.py` — New download script (S3 variant)
- `poker-engine-2026/results/v6_tournament_csvs/` — 267 match CSVs + metadata
- `poker-engine-2026/results/v6_tournament_analysis.txt` — Full 8-section diagnostic report

## 2026-03-18: ShoveBot Implementation

### Added
- **ShoveBot** (`poker-engine-2026/bots/bot_shove.py`) — All-in preflop bot that switches to folding once a safe chip lead is built (nurse-the-lead with 2x multiplier)
- **Configurable nurse-the-lead threshold** in `BasePokerBot` via `NURSE_MULTIPLIER` class variable (default `1`, backward-compatible)

### Files Modified
- `poker-engine-2026/bots/base_bot.py` — Added `NURSE_MULTIPLIER = 1` class var, updated threshold check to use it
- `poker-engine-2026/bots/bot_shove.py` — New file (~25 lines)
