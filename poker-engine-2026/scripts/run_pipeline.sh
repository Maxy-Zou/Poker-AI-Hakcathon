#!/usr/bin/env bash
# Shell wrapper for the poker pipeline cron job.
#
# - Activates venv
# - Loads Anthropic API key from macOS Keychain
# - Runs pipeline.py with logging
# - Uses flock to prevent concurrent runs
# - Sends macOS notification on success/failure
#
# Cron schedule (every 3 hours, 6 AM to midnight):
#   0 6,9,12,15,18,21,0 * * * /path/to/poker-engine-2026/scripts/run_pipeline.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
LOCKFILE="$PROJECT_DIR/pipeline_state/pipeline.lock"
LOGDIR="$PROJECT_DIR/pipeline_state/run_history"

mkdir -p "$LOGDIR"

TIMESTAMP=$(date +%Y%m%d_%H%M%S)
LOGFILE="$LOGDIR/${TIMESTAMP}_pipeline.log"

# ── Prevent concurrent runs ──────────────────────────────────────────
exec 200>"$LOCKFILE"
if ! flock -n 200; then
    echo "Pipeline already running (lockfile: $LOCKFILE)" | tee -a "$LOGFILE"
    exit 0
fi

# ── macOS notification helper ────────────────────────────────────────
notify() {
    osascript -e "display notification \"$2\" with title \"$1\"" 2>/dev/null || true
}

# ── Activate virtual environment ─────────────────────────────────────
if [ -d "$PROJECT_DIR/.venv" ]; then
    source "$PROJECT_DIR/.venv/bin/activate"
elif [ -d "$PROJECT_DIR/venv" ]; then
    source "$PROJECT_DIR/venv/bin/activate"
fi

# ── Load Anthropic API key from macOS Keychain (optional) ────────────
# If no API key is available, Phase 4 will print a prompt for manual use
if [ -z "${ANTHROPIC_API_KEY:-}" ]; then
    ANTHROPIC_API_KEY=$(security find-generic-password -s "ANTHROPIC_API_KEY" -w 2>/dev/null || echo "")
    if [ -n "$ANTHROPIC_API_KEY" ]; then
        export ANTHROPIC_API_KEY
    else
        echo "No ANTHROPIC_API_KEY found. Phase 4 will run in prompt-only mode." | tee -a "$LOGFILE"
    fi
fi

# ── Run pipeline ─────────────────────────────────────────────────────
echo "=== Pipeline started at $(date) ===" | tee -a "$LOGFILE"

cd "$PROJECT_DIR"

if python scripts/pipeline.py 2>&1 | tee -a "$LOGFILE"; then
    echo "=== Pipeline completed at $(date) ===" | tee -a "$LOGFILE"
    notify "Poker Pipeline" "Pipeline completed successfully"
else
    echo "=== Pipeline FAILED at $(date) ===" | tee -a "$LOGFILE"
    notify "Poker Pipeline" "Pipeline FAILED - check $LOGFILE"
    exit 1
fi
