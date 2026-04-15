"""Main pipeline orchestrator: scrape -> download -> analyze -> improve -> upload.

Chains all phases with error handling and logging.

Usage:
    python scripts/pipeline.py [--skip-upload] [--dry-run]
"""
import json
import os
import subprocess
import sys
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.pipeline_config import (
    ANALYSIS_PATH,
    CSV_DIR,
    LAST_RUN_PATH,
    LOCKFILE_PATH,
    PIPELINE_STATE_DIR,
    PROJECT_ROOT,
    RUN_HISTORY_DIR,
    SCRAPE_MANIFEST_PATH,
)


def _notify(title, message):
    """Send macOS notification."""
    try:
        subprocess.run(
            [
                "osascript",
                "-e",
                f'display notification "{message}" with title "{title}"',
            ],
            check=False,
            timeout=5,
        )
    except Exception:
        pass


def _save_run_log(run_dir, phases, success):
    """Save per-run metadata log."""
    os.makedirs(run_dir, exist_ok=True)
    log_path = os.path.join(run_dir, "run_log.json")
    with open(log_path, "w") as f:
        json.dump({
            "timestamp": datetime.now().isoformat(),
            "success": success,
            "phases": phases,
        }, f, indent=2)


def phase_0_auth():
    """Validate session. Returns True if valid."""
    print("\n" + "=" * 60)
    print("  PHASE 0: Auth Check")
    print("=" * 60)

    from scripts.auth_helper import validate_session

    valid = validate_session()
    if not valid:
        _notify(
            "Poker Pipeline",
            "Session expired! Run: python scripts/auth_helper.py login",
        )
    return valid


def phase_1_scrape():
    """Scrape match history. Returns list of new matches."""
    print("\n" + "=" * 60)
    print("  PHASE 1: Scrape Matches")
    print("=" * 60)

    from scripts.scrape_matches import scrape_matches

    return scrape_matches()


def phase_2_download(matches):
    """Download CSVs for new matches. Returns count downloaded."""
    print("\n" + "=" * 60)
    print("  PHASE 2: Download CSVs")
    print("=" * 60)

    if not matches:
        print("No new matches to download.")
        return 0

    os.makedirs(CSV_DIR, exist_ok=True)

    from concurrent.futures import ThreadPoolExecutor, as_completed
    import http.cookiejar
    import urllib.request
    import urllib.error

    # Load auth cookies for API requests
    from scripts.pipeline_config import AUTH_STATE_PATH
    cookie_jar = http.cookiejar.CookieJar()
    if os.path.exists(AUTH_STATE_PATH):
        with open(AUTH_STATE_PATH) as f:
            auth_data = json.load(f)
        for c in auth_data.get("cookies", []):
            cookie_jar.set_cookie(http.cookiejar.Cookie(
                version=0, name=c["name"], value=c["value"],
                port=None, port_specified=False,
                domain=c.get("domain", ""), domain_specified=bool(c.get("domain")),
                domain_initial_dot=c.get("domain", "").startswith("."),
                path=c.get("path", "/"), path_specified=True,
                secure=c.get("secure", False), expires=None,
                discard=True, comment=None, comment_url=None,
                rest={}, rfc2109=False,
            ))
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookie_jar))

    ok_count = 0
    skip_count = 0
    err_count = 0

    def download_single(record):
        match_id = record.get("match_id", "unknown")
        url = record.get("url", "")
        opponent = record.get("opponent", "unknown")

        if not url:
            return match_id, "no_url", ""

        safe_opp = "".join(
            c if c.isalnum() or c in "-_ " else "_" for c in opponent
        ).strip().replace(" ", "_")
        filename = f"match_{match_id}_vs_{safe_opp}.csv"
        filepath = os.path.join(CSV_DIR, filename)

        if os.path.exists(filepath) and os.path.getsize(filepath) > 0:
            return match_id, "skipped", filepath

        try:
            req = urllib.request.Request(url)
            with opener.open(req, timeout=30) as resp:
                content = resp.read()
            with open(filepath, "wb") as f:
                f.write(content)
            return match_id, "ok", filepath
        except (urllib.error.URLError, urllib.error.HTTPError, OSError) as e:
            return match_id, f"error: {e}", filepath

    # Filter matches with URLs
    downloadable = [m for m in matches if m.get("url")]
    if not downloadable:
        print("No matches have CSV URLs.")
        return 0

    print(f"Downloading {len(downloadable)} CSVs...")
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = {pool.submit(download_single, m): m for m in downloadable}
        for future in as_completed(futures):
            match_id, status, path = future.result()
            if status == "ok":
                ok_count += 1
            elif status == "skipped":
                skip_count += 1
            else:
                err_count += 1
                print(f"  FAIL {match_id}: {status}")

    # Update metadata
    meta_path = os.path.join(CSV_DIR, "match_metadata.json")
    existing_meta = []
    if os.path.exists(meta_path):
        with open(meta_path) as f:
            existing_meta = json.load(f)

    existing_ids = {m["match_id"] for m in existing_meta}
    for m in matches:
        if m["match_id"] not in existing_ids:
            existing_meta.append(m)
    with open(meta_path, "w") as f:
        json.dump(existing_meta, f, indent=2)

    print(f"Downloaded: {ok_count} new, {skip_count} skipped, {err_count} errors")
    return ok_count


def phase_3_analyze():
    """Run tournament analysis. Returns True if report generated."""
    print("\n" + "=" * 60)
    print("  PHASE 3: Analyze")
    print("=" * 60)

    result = subprocess.run(
        [sys.executable, "scripts/analyze_tournament_csvs.py"],
        capture_output=True,
        text=True,
        cwd=PROJECT_ROOT,
        timeout=120,
    )

    if result.returncode != 0:
        print(f"Analysis failed: {result.stderr}")
        return False

    print(result.stderr)  # Progress messages go to stderr

    if os.path.exists(ANALYSIS_PATH):
        # Print summary (first 20 lines)
        with open(ANALYSIS_PATH) as f:
            lines = f.readlines()
        print("".join(lines[:20]))
        print(f"... ({len(lines)} total lines)")
        return True

    return False


def phase_4_improve(dry_run=False):
    """Improve bot using Anthropic API + scrimmage validation."""
    print("\n" + "=" * 60)
    print("  PHASE 4: Improve Bot")
    print("=" * 60)

    # Check for API key availability
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("No ANTHROPIC_API_KEY set. Generating prompt for manual use.")
        from scripts.improve_bot import prompt_only
        prompt_only()
        print("\n[INFO] Paste the above prompt into Claude Code to get improvements.")
        print("[INFO] Then re-run with --skip-improve to proceed to upload.")
        return False

    from scripts.improve_bot import improve_bot

    return improve_bot(dry_run=dry_run)


def phase_5_upload():
    """Upload improved bot to tournament site."""
    print("\n" + "=" * 60)
    print("  PHASE 5: Deploy")
    print("=" * 60)

    # Prepare submission first
    prep_result = subprocess.run(
        [sys.executable, "prepare_submission.py", "hybrid"],
        capture_output=True,
        text=True,
        cwd=PROJECT_ROOT,
        timeout=30,
    )
    if prep_result.returncode != 0:
        print(f"prepare_submission failed: {prep_result.stderr}")
        return False
    print(prep_result.stdout)

    from scripts.upload_bot import upload_bot

    return upload_bot()


def main():
    skip_upload = "--skip-upload" in sys.argv
    dry_run = "--dry-run" in sys.argv

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = os.path.join(RUN_HISTORY_DIR, ts)
    os.makedirs(run_dir, exist_ok=True)

    phases = {}

    print(f"\n{'#' * 60}")
    print(f"  POKER PIPELINE - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'#' * 60}")

    # Phase 0: Auth
    if not phase_0_auth():
        phases["auth"] = "failed"
        _save_run_log(run_dir, phases, False)
        _notify("Poker Pipeline", "ABORTED: Auth expired")
        sys.exit(1)
    phases["auth"] = "ok"

    # Phase 1: Scrape
    matches = phase_1_scrape()
    phases["scrape"] = f"{len(matches)} new matches"

    # Phase 2: Download
    downloaded = phase_2_download(matches)
    phases["download"] = f"{downloaded} CSVs"

    # Phase 3: Analyze (always run on full corpus)
    analyzed = phase_3_analyze()
    phases["analyze"] = "ok" if analyzed else "failed"
    if not analyzed:
        print("Analysis failed. Skipping improvement.")
        _save_run_log(run_dir, phases, False)
        _notify("Poker Pipeline", "FAILED: Analysis error")
        sys.exit(1)

    # Phase 4: Improve
    improved = phase_4_improve(dry_run=dry_run)
    phases["improve"] = "improved" if improved else "kept_current"

    # Phase 5: Upload (only if improved and not skipping)
    if improved and not skip_upload and not dry_run:
        uploaded = phase_5_upload()
        phases["upload"] = "ok" if uploaded else "failed"
    else:
        reason = "dry_run" if dry_run else "skip_upload" if skip_upload else "no_improvement"
        phases["upload"] = f"skipped ({reason})"

    # Save run log
    success = phases.get("improve") == "improved"
    _save_run_log(run_dir, phases, success)

    # Update last_run.json
    last_run = {}
    if os.path.exists(LAST_RUN_PATH):
        with open(LAST_RUN_PATH) as f:
            last_run = json.load(f)
    last_run["last_run_time"] = datetime.now().isoformat()
    last_run["last_run_result"] = phases
    with open(LAST_RUN_PATH, "w") as f:
        json.dump(last_run, f, indent=2)

    print(f"\n{'#' * 60}")
    print(f"  PIPELINE COMPLETE")
    print(f"{'#' * 60}")
    for phase, result in phases.items():
        print(f"  {phase:<12} {result}")

    status = "SUCCESS" if success else "DONE (no improvement)"
    _notify("Poker Pipeline", f"Pipeline {status}")


if __name__ == "__main__":
    main()
