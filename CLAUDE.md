# PokerAI

## Project Overview
Tournament poker bot for a 1000-hand heads-up competition. ELO is binary: winning by +1 chip gives the same ELO as +10,000. The goal is to maximize **win rate** (ending with positive bankroll), not chip count.

## Architecture

### Submission (tournament entry)
```
submission/
├── player.py          # HybridBot + PlayerAgent (entry point)
├── base_bot.py        # BasePokerBot: bankroll tracking, nurse-the-lead, equity computation
└── foundation/        # Core poker utilities
    ├── constants.py       # Action constants (FOLD, CHECK, CALL, RAISE, DISCARD)
    ├── game_state.py      # GameState parsed from observation
    ├── equity.py          # Monte Carlo equity calculator
    ├── hand_evaluator.py  # Hand strength evaluation
    ├── discard_optimizer.py # Best discard selection
    ├── action_validator.py # Ensure actions are legal
    └── opponent_model.py  # OpponentProfile (VPIP, aggression, fold-to-bet, etc.)
```

### Development bots (local testing only)
```
bots/
├── bot_hybrid.py      # Main bot (mirrors submission/player.py)
├── base_bot.py        # Mirrors submission/base_bot.py
├── bot_tag.py         # TAG opponent for scrimmage
├── bot_lag.py         # LAG opponent
├── bot_shove.py       # All-in shove bot
└── foundation/        # Shared utilities (same as submission/foundation)
```

### Key strategy concepts
- **Graduated chip-position system**: 5 modes (protect/cautious/normal/catchup/desperation) based on `bankroll / remaining_hands`
- **Nurse-the-lead**: When bankroll > remaining_hands * 2, fold/check everything
- **Opponent classification**: trapper, shover, maniac, foldy, station, aggressive, default
- **Small-ball sizing**: Base bets scaled by mode multiplier (0.6x–1.5x)
- **Deterministic decisions**: No randomness — all decisions based on mode and opponent type

## Tournament Compute Limits
- 4 vCPU, 8GB RAM, 1500s/match (1000 hands)
- Monte Carlo sims: 1000 post-flop, 100 preflop (10 combos × 100 = 1000 evals)
- Local scrimmage uses 500s cumulative time limit — bot may timeout after 4+ matches locally but each tournament match is independent with 1500s

## Commands

```bash
# Run scrimmage (500 hands vs 8 bot types)
cd poker-engine-2026 && source pokerenv/bin/activate && python scripts/run_scrimmage.py 500

# Target: 6+/8 wins
```

## Syncing Changes
`bots/bot_hybrid.py` and `submission/player.py` must stay in sync. Same for both `base_bot.py` files. The only differences are import paths (`bots.` vs `submission.`) and `player.py` has the `PlayerAgent` re-export class at the bottom.

## Submission Folder
The `submission/` folder must contain only files needed for tournament deployment. No `__pycache__`, no old bot variants, no duplicate files.
