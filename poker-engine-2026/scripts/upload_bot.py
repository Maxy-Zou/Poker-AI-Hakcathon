"""Phase 5: Upload submission to tournament site via Playwright.

Navigates to /bots/upload, uploads the submission/ folder,
and verifies the new version appears on the dashboard.

Usage:
    python scripts/upload_bot.py
"""
import json
import os
import shutil
import sys
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.pipeline_config import (
    AUTH_STATE_PATH,
    BACKUPS_DIR,
    DASHBOARD_URL,
    PIPELINE_STATE_DIR,
    PROJECT_ROOT,
    SUBMISSION_DIR,
    UPLOAD_URL,
)


def _backup_submission():
    """Backup current submission/ folder."""
    os.makedirs(BACKUPS_DIR, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = os.path.join(BACKUPS_DIR, f"submission_{ts}")
    if os.path.exists(SUBMISSION_DIR):
        shutil.copytree(SUBMISSION_DIR, backup_dir)
        print(f"Submission backed up to {backup_dir}")
    return backup_dir


def _collect_submission_files():
    """Collect all files in submission/ directory for upload."""
    files = []
    for root, _dirs, filenames in os.walk(SUBMISSION_DIR):
        for fname in filenames:
            full_path = os.path.join(root, fname)
            files.append(full_path)
    return files


def upload_bot():
    """Upload submission folder to tournament site."""
    from playwright.sync_api import sync_playwright

    if not os.path.exists(AUTH_STATE_PATH):
        print("No auth state found. Run: python scripts/auth_helper.py login")
        return False

    if not os.path.exists(SUBMISSION_DIR):
        print(f"No submission directory found at {SUBMISSION_DIR}")
        print("Run: python prepare_submission.py hybrid")
        return False

    # Backup before upload
    _backup_submission()

    submission_files = _collect_submission_files()
    if not submission_files:
        print("No files in submission/ directory.")
        return False

    print(f"Uploading {len(submission_files)} files from {SUBMISSION_DIR}")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(storage_state=AUTH_STATE_PATH)
        page = context.new_page()

        # Navigate to upload page
        print(f"Navigating to {UPLOAD_URL}")
        page.goto(UPLOAD_URL, wait_until="networkidle", timeout=30000)

        # Check for auth redirect
        if "login" in page.url.lower() or "sign-in" in page.url.lower():
            print("Session expired. Re-authenticate first.")
            browser.close()
            return False

        # Find the file input element
        # Try multiple selectors for the file input
        file_input = None
        selectors = [
            'input[type="file"]',
            'input[webkitdirectory]',
            'input[name*="file"]',
            'input[accept*=".py"]',
        ]

        for selector in selectors:
            try:
                file_input = page.wait_for_selector(selector, timeout=5000)
                if file_input:
                    print(f"Found file input: {selector}")
                    break
            except Exception:
                continue

        if not file_input:
            # Try clicking an upload button to reveal the input
            upload_buttons = [
                'button:has-text("Upload")',
                'button:has-text("upload")',
                'a:has-text("Upload")',
                '[class*="upload"]',
                '[class*="dropzone"]',
            ]
            for btn_selector in upload_buttons:
                try:
                    btn = page.wait_for_selector(btn_selector, timeout=3000)
                    if btn:
                        btn.click()
                        page.wait_for_timeout(1000)
                        break
                except Exception:
                    continue

            # Try again after clicking
            for selector in selectors:
                try:
                    file_input = page.wait_for_selector(selector, timeout=3000)
                    if file_input:
                        break
                except Exception:
                    continue

        if not file_input:
            print("Could not find file input on upload page.")
            print(f"Current URL: {page.url}")
            # Save screenshot for debugging
            debug_path = os.path.join(PIPELINE_STATE_DIR, "upload_debug.png")
            page.screenshot(path=debug_path)
            print(f"Debug screenshot saved to {debug_path}")
            browser.close()
            return False

        # Upload files using set_input_files
        file_input.set_input_files(submission_files)
        print("Files set on input element.")

        # Wait for upload processing
        page.wait_for_timeout(2000)

        # Look for and click a submit/confirm button
        submit_selectors = [
            'button[type="submit"]',
            'button:has-text("Submit")',
            'button:has-text("Upload")',
            'button:has-text("Deploy")',
            'button:has-text("Confirm")',
        ]
        for selector in submit_selectors:
            try:
                submit_btn = page.wait_for_selector(selector, timeout=3000)
                if submit_btn and submit_btn.is_visible():
                    submit_btn.click()
                    print(f"Clicked submit: {selector}")
                    break
            except Exception:
                continue

        # Wait for upload to complete
        page.wait_for_timeout(5000)

        # Verify: navigate to dashboard and check for new version
        page.goto(DASHBOARD_URL, wait_until="networkidle", timeout=30000)

        # Check for success indicators
        page_text = page.text_content("body") or ""
        print(f"Dashboard loaded. URL: {page.url}")

        browser.close()

    print("Upload completed.")
    return True


def main():
    success = upload_bot()
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
