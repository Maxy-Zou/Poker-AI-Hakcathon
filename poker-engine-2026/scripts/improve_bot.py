"""Phase 4: Bot improvement via Anthropic API or manual Claude Code session.

Reads tournament analysis, builds a prompt for Claude,
applies changes to bot_hybrid.py, validates via scrimmage.

Usage:
    python scripts/improve_bot.py [--dry-run] [--prompt-only]

Modes:
    (default)     Call Anthropic API (requires ANTHROPIC_API_KEY)
    --prompt-only Print the improvement prompt to stdout (for pasting into Claude Code)
    --dry-run     Show diff without applying
"""
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.pipeline_config import (
    ANALYSIS_PATH,
    ANTHROPIC_MODEL,
    BACKUPS_DIR,
    BOT_HYBRID_PATH,
    MAX_IMPROVE_ATTEMPTS,
    MAX_LINES_CHANGED,
    PARAMETER_WHITELIST,
    PROJECT_ROOT,
    RUN_HISTORY_DIR,
    SCRIMMAGE_HANDS,
    SCRIMMAGE_WIN_GATE,
)


def _read_file(path):
    with open(path) as f:
        return f.read()


def _backup_bot():
    """Backup current bot_hybrid.py to backups/ with timestamp."""
    os.makedirs(BACKUPS_DIR, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = os.path.join(BACKUPS_DIR, f"bot_hybrid_{ts}.py")
    shutil.copy2(BOT_HYBRID_PATH, backup_path)
    print(f"Backed up to {backup_path}")
    return backup_path


def _build_prompt(bot_source, analysis_report, attempt, conservative):
    """Build the improvement prompt for Claude."""
    tone = ""
    if conservative:
        tone = (
            "\n\nIMPORTANT: The previous attempt failed scrimmage validation. "
            "Be MORE CONSERVATIVE this time. Make smaller, safer changes. "
            "Focus on the single most impactful adjustment rather than multiple changes."
        )

    return f"""You are an expert poker bot tuner for a heads-up hold'em tournament.

Below is the current bot source code and a detailed tournament analysis report.
Your task: suggest specific numerical parameter changes to improve performance.

## Current Bot Source (bot_hybrid.py)
```python
{bot_source}
```

## Tournament Analysis Report
```
{analysis_report}
```

## Allowed Modifications
{PARAMETER_WHITELIST}

## Rules
1. Output the COMPLETE updated bot_hybrid.py file
2. Change at most {MAX_LINES_CHANGED} lines from the original
3. Only modify numerical thresholds and values listed in the whitelist
4. Provide data-driven justification for each change based on the analysis
5. Do NOT change method signatures, class structure, imports, or add new methods
6. Do NOT modify the nurse-the-lead logic (it's in base_bot.py, not here)
7. Wrap your response: first a brief explanation, then the full file in a ```python code block
{tone}

## Response Format
Brief explanation of changes (2-5 bullet points with data justification):
- ...

```python
<complete updated bot_hybrid.py>
```"""


def _call_anthropic(prompt):
    """Call Anthropic API and return the response text."""
    import anthropic

    client = anthropic.Anthropic()
    message = client.messages.create(
        model=ANTHROPIC_MODEL,
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )
    return message.content[0].text


def _extract_code(response_text):
    """Extract Python code block from API response."""
    # Find ```python ... ``` block
    pattern = r"```python\s*\n(.*?)```"
    match = re.search(pattern, response_text, re.DOTALL)
    if match:
        return match.group(1).strip()

    # Fallback: find any ``` block
    pattern = r"```\s*\n(.*?)```"
    match = re.search(pattern, response_text, re.DOTALL)
    if match:
        return match.group(1).strip()

    return None


def _validate_changes(original, updated):
    """Validate that changes are within allowed bounds."""
    orig_lines = original.splitlines()
    new_lines = updated.splitlines()

    # Count changed lines
    diff = list(difflib.unified_diff(orig_lines, new_lines, lineterm=""))
    changed = sum(1 for line in diff if line.startswith("+") and not line.startswith("+++"))

    if changed > MAX_LINES_CHANGED:
        return False, f"Too many lines changed: {changed} > {MAX_LINES_CHANGED}"

    # Check forbidden modifications
    # Class name must remain HybridBot
    if "class HybridBot" not in updated:
        return False, "Class name HybridBot was removed"

    # Method signatures must be preserved
    required_methods = [
        "def decide_action(self, state, equity)",
        "def _preflop_open_adjust(self, state, action, raise_amt)",
        "def _river_action(self, state, equity, otype, pot)",
        "def _classify_opponent(self)",
    ]
    for sig in required_methods:
        if sig not in updated:
            return False, f"Required method signature missing: {sig}"

    # Imports must be preserved
    if "from bots.base_bot import BasePokerBot" not in updated:
        return False, "BasePokerBot import removed"
    if "from bots.foundation.constants import" not in updated:
        return False, "Constants import removed"

    return True, f"{changed} lines changed"


def _run_scrimmage():
    """Run prepare_submission + scrimmage, return (passed, wins, total)."""
    # Prepare submission
    prep_result = subprocess.run(
        [sys.executable, "prepare_submission.py", "hybrid"],
        capture_output=True,
        text=True,
        cwd=PROJECT_ROOT,
        timeout=30,
    )
    if prep_result.returncode != 0:
        print(f"prepare_submission failed: {prep_result.stderr}")
        return False, 0, 0

    # Run scrimmage
    scrim_result = subprocess.run(
        [sys.executable, "scripts/run_scrimmage.py", str(SCRIMMAGE_HANDS)],
        capture_output=True,
        text=True,
        cwd=PROJECT_ROOT,
        timeout=600,
    )

    output = scrim_result.stdout + scrim_result.stderr
    print(output[-2000:] if len(output) > 2000 else output)

    # Parse wins from output
    wins = 0
    total = 8
    win_match = re.search(r"(\d+)-(\d+)", output)
    if win_match:
        wins = int(win_match.group(1))
        total = wins + int(win_match.group(2))

    passed = wins >= SCRIMMAGE_WIN_GATE
    return passed, wins, total


def _save_diff(original, updated, explanation, run_dir):
    """Save the diff and explanation to run history."""
    os.makedirs(run_dir, exist_ok=True)

    # Save diff
    diff = difflib.unified_diff(
        original.splitlines(keepends=True),
        updated.splitlines(keepends=True),
        fromfile="bot_hybrid.py.orig",
        tofile="bot_hybrid.py",
    )
    diff_path = os.path.join(run_dir, "bot_changes.diff")
    with open(diff_path, "w") as f:
        f.writelines(diff)

    # Save explanation
    expl_path = os.path.join(run_dir, "improvement_explanation.txt")
    with open(expl_path, "w") as f:
        f.write(explanation)

    print(f"Diff saved to {diff_path}")


def improve_bot(dry_run=False):
    """Main improvement flow: analyze -> prompt -> apply -> validate."""
    if not os.path.exists(ANALYSIS_PATH):
        print(f"No analysis report found at {ANALYSIS_PATH}")
        print("Run analyze_tournament_csvs.py first.")
        return False

    original_source = _read_file(BOT_HYBRID_PATH)
    analysis_report = _read_file(ANALYSIS_PATH)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = os.path.join(RUN_HISTORY_DIR, ts)

    backup_path = _backup_bot()

    for attempt in range(1, MAX_IMPROVE_ATTEMPTS + 1):
        conservative = attempt > 1
        print(f"\n{'='*60}")
        print(f"  Improvement attempt {attempt}/{MAX_IMPROVE_ATTEMPTS}"
              f"{' (conservative)' if conservative else ''}")
        print(f"{'='*60}")

        # Build and send prompt
        prompt = _build_prompt(original_source, analysis_report, attempt, conservative)

        print("Calling Anthropic API...")
        response = _call_anthropic(prompt)

        # Extract code
        updated_source = _extract_code(response)
        if updated_source is None:
            print("Failed to extract code from API response.")
            continue

        # Validate changes
        valid, msg = _validate_changes(original_source, updated_source)
        print(f"Validation: {msg}")
        if not valid:
            print(f"Changes rejected: {msg}")
            continue

        # Save diff and explanation
        _save_diff(original_source, updated_source, response, run_dir)

        if dry_run:
            print("\n[DRY RUN] Would apply these changes:")
            diff = difflib.unified_diff(
                original_source.splitlines(),
                updated_source.splitlines(),
                lineterm="",
            )
            for line in diff:
                print(line)
            return True

        # Apply changes
        with open(BOT_HYBRID_PATH, "w") as f:
            f.write(updated_source)
        print("Changes applied to bot_hybrid.py")

        # Run scrimmage validation
        print("\nRunning scrimmage validation...")
        passed, wins, total = _run_scrimmage()
        print(f"Scrimmage: {wins}/{total} wins (gate: {SCRIMMAGE_WIN_GATE})")

        # Save scrimmage result
        result_path = os.path.join(run_dir, "scrimmage_result.json")
        with open(result_path, "w") as f:
            json.dump({
                "attempt": attempt,
                "passed": passed,
                "wins": wins,
                "total": total,
                "timestamp": ts,
            }, f, indent=2)

        if passed:
            print("Scrimmage PASSED! Bot improved successfully.")
            return True

        # Revert on failure
        print("Scrimmage FAILED. Reverting to backup.")
        shutil.copy2(backup_path, BOT_HYBRID_PATH)

    print(f"\nAll {MAX_IMPROVE_ATTEMPTS} attempts failed. Keeping current bot.")
    return False


def prompt_only():
    """Print the improvement prompt for manual use in Claude Code."""
    if not os.path.exists(ANALYSIS_PATH):
        print(f"No analysis report at {ANALYSIS_PATH}", file=sys.stderr)
        sys.exit(1)

    bot_source = _read_file(BOT_HYBRID_PATH)
    analysis_report = _read_file(ANALYSIS_PATH)
    prompt = _build_prompt(bot_source, analysis_report, attempt=1, conservative=False)
    print(prompt)


def main():
    if "--prompt-only" in sys.argv:
        prompt_only()
        return

    dry_run = "--dry-run" in sys.argv
    success = improve_bot(dry_run=dry_run)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
