"""Pipeline constants, URLs, paths, and thresholds."""
import os

# ── Paths ─────────────────────────────────────────────────────────────
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPTS_DIR = os.path.join(PROJECT_ROOT, "scripts")
BOTS_DIR = os.path.join(PROJECT_ROOT, "bots")
RESULTS_DIR = os.path.join(PROJECT_ROOT, "results")
CSV_DIR = os.path.join(RESULTS_DIR, "tournament_csvs")
SUBMISSION_DIR = os.path.join(PROJECT_ROOT, "submission")
PIPELINE_STATE_DIR = os.path.join(PROJECT_ROOT, "pipeline_state")
BACKUPS_DIR = os.path.join(PROJECT_ROOT, "backups")

AUTH_STATE_PATH = os.path.join(PIPELINE_STATE_DIR, "auth_state.json")
LAST_RUN_PATH = os.path.join(PIPELINE_STATE_DIR, "last_run.json")
RUN_HISTORY_DIR = os.path.join(PIPELINE_STATE_DIR, "run_history")
SCRAPE_MANIFEST_PATH = os.path.join(PIPELINE_STATE_DIR, "scrape_manifest.json")
ANALYSIS_PATH = os.path.join(RESULTS_DIR, "tournament_analysis.txt")

BOT_HYBRID_PATH = os.path.join(BOTS_DIR, "bot_hybrid.py")

# ── URLs ──────────────────────────────────────────────────────────────
SITE_BASE_URL = "https://aipoker.cmudsc.com"
DASHBOARD_URL = SITE_BASE_URL
UPLOAD_URL = f"{SITE_BASE_URL}/bots/upload"

# ── Scrimmage ─────────────────────────────────────────────────────────
SCRIMMAGE_HANDS = 500
SCRIMMAGE_WIN_GATE = 6  # out of 8 matches

# ── Improvement ───────────────────────────────────────────────────────
MAX_IMPROVE_ATTEMPTS = 2
MAX_LINES_CHANGED = 20
ANTHROPIC_MODEL = "claude-sonnet-4-20250514"

# ── Download ──────────────────────────────────────────────────────────
DOWNLOAD_THREADS = 10

# ── Cron ──────────────────────────────────────────────────────────────
LOCKFILE_PATH = os.path.join(PIPELINE_STATE_DIR, "pipeline.lock")

# ── Tunable parameter whitelist (for LLM prompt) ─────────────────────
PARAMETER_WHITELIST = """
Tunable parameters (ONLY modify these, with allowed ranges):
- PLAY_THRESHOLD (0.45-0.90): minimum equity to enter a pot
- STRONG_THRESHOLD (0.60-0.85): minimum equity for strong-hand sizing
- MONSTER_THRESHOLD (0.75-0.90): minimum equity for monster sizing
- PREFLOP_OFFSET (0.05-0.20): equity adjustment for preflop 5-card hands
- WARMUP_HANDS (15-100): hands before classifying opponent
- RECLASSIFY_INTERVAL (15-50): hands between reclassifications
- Opponent classification thresholds in _classify_opponent():
  - check_raise_freq threshold (0.05-0.30)
  - aggression_factor thresholds (0.5-4.0)
  - fold_to_bet thresholds (0.10-0.70)
  - vpip thresholds (0.50-0.95)
- Bet sizing multipliers (pot fractions: 0.30-1.00)
- check_back_strong (0.0-0.60)
- monster_check (0.0-0.50)
- bluff_freq (0.0-0.30)
- bluff_size (0.30-0.70)
- call_bonus values (0.0-0.15)
- River calling thresholds (0.55-0.80)
- Pot control thresholds (pot > X checks)

FORBIDDEN modifications:
- base_bot.py, foundation modules
- Method signatures (decide_action, _river_action, _preflop_open_adjust, _classify_opponent)
- Nurse-the-lead logic (in base_bot.py)
- Class structure, imports, inheritance
- Adding new methods or removing existing ones
""".strip()
