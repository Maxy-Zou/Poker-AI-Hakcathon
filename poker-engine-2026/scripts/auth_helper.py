"""Phase 0: Playwright auth helper for CMU SSO + Duo 2FA.

Interactive login saves session state for headless reuse.
Validate checks if session is still alive.

Usage:
    python scripts/auth_helper.py login     # Interactive login
    python scripts/auth_helper.py validate  # Check session validity
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.pipeline_config import (
    AUTH_STATE_PATH,
    DASHBOARD_URL,
    PIPELINE_STATE_DIR,
    SITE_BASE_URL,
)


def _ensure_dirs():
    os.makedirs(PIPELINE_STATE_DIR, exist_ok=True)


def _notify_macos(title, message):
    """Send a macOS notification via osascript."""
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


def login_interactive():
    """Open headful browser for manual CMU SSO + Duo login, save session."""
    from playwright.sync_api import sync_playwright

    _ensure_dirs()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()

        print(f"Navigating to {SITE_BASE_URL}")
        page.goto(SITE_BASE_URL, wait_until="networkidle")

        print("\n" + "=" * 60)
        print("  Complete CMU SSO + Duo login in the browser window.")
        print("  The script will auto-detect when you reach the dashboard.")
        print("=" * 60)

        # Poll until we detect the dashboard (not a login/SSO page)
        max_wait = 180  # 3 minutes
        import time
        start = time.time()
        while time.time() - start < max_wait:
            current_url = page.url
            on_login = any(
                kw in current_url.lower()
                for kw in ("login", "sso", "clerk", "sign-in", "idp", "duo")
            )
            if not on_login and SITE_BASE_URL.rstrip("/") in current_url:
                # Extra check: wait a moment for page to settle
                page.wait_for_timeout(2000)
                break
            page.wait_for_timeout(1000)
        else:
            print("Timed out waiting for login. Saving state anyway.")

        current_url = page.url
        print(f"Current URL: {current_url}")

        # Save session state
        storage = context.storage_state()
        with open(AUTH_STATE_PATH, "w") as f:
            json.dump(storage, f, indent=2)

        browser.close()

    print(f"Session saved to {AUTH_STATE_PATH}")
    print(f"Cookies: {len(storage.get('cookies', []))}")
    return True


def validate_session():
    """Check if saved session is still valid (headless)."""
    from playwright.sync_api import sync_playwright

    if not os.path.exists(AUTH_STATE_PATH):
        print("No auth state found. Run 'login' first.")
        return False

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(storage_state=AUTH_STATE_PATH)
        page = context.new_page()

        try:
            page.goto(DASHBOARD_URL, wait_until="networkidle", timeout=15000)
            current_url = page.url

            # If redirected to login/SSO page, session is expired
            is_valid = (
                "login" not in current_url.lower()
                and "sso" not in current_url.lower()
                and "clerk" not in current_url.lower()
                and "sign-in" not in current_url.lower()
            )

            if is_valid:
                # Extra check: look for dashboard-specific elements
                try:
                    page.wait_for_selector(
                        "table, [class*='match'], [class*='dashboard']",
                        timeout=5000,
                    )
                except Exception:
                    # Element not found but URL looks right - still valid
                    pass

            browser.close()

            if is_valid:
                print("Session is valid.")
            else:
                print(f"Session expired. Redirected to: {current_url}")
                _notify_macos(
                    "Poker Pipeline",
                    "Session expired! Run: python scripts/auth_helper.py login",
                )

            return is_valid

        except Exception as e:
            browser.close()
            print(f"Session validation failed: {e}")
            _notify_macos(
                "Poker Pipeline",
                f"Auth check failed: {e}",
            )
            return False


def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/auth_helper.py [login|validate]")
        sys.exit(1)

    command = sys.argv[1].lower()
    if command == "login":
        login_interactive()
    elif command == "validate":
        valid = validate_session()
        sys.exit(0 if valid else 1)
    else:
        print(f"Unknown command: {command}")
        sys.exit(1)


if __name__ == "__main__":
    main()
