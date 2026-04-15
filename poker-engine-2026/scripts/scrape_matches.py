"""Phase 1: Scrape match history from tournament dashboard.

Launches headless Playwright with saved auth, parses the
"Recent Matches" table across all pages, and outputs a
scrape manifest JSON with CSV download URLs.

Dashboard table columns (9):
  Date & Time | Type | Opponent | Bot Version | Status |
  Bankroll | ELO Change | Time Used | Logs

Match IDs come from the Visualize link: /visualizer?matchId=XXXXX
CSV URLs come from: GET /api/logs/{matchId}/csv

Usage:
    python scripts/scrape_matches.py [--all]
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.pipeline_config import (
    AUTH_STATE_PATH,
    DASHBOARD_URL,
    LAST_RUN_PATH,
    PIPELINE_STATE_DIR,
    SCRAPE_MANIFEST_PATH,
    SITE_BASE_URL,
)

CSV_API_TEMPLATE = f"{SITE_BASE_URL}/api/logs/{{match_id}}/csv"


def _load_known_match_ids():
    """Load match IDs from previous runs to skip already-processed matches."""
    if not os.path.exists(LAST_RUN_PATH):
        return set()
    with open(LAST_RUN_PATH) as f:
        data = json.load(f)
    return set(str(mid) for mid in data.get("known_match_ids", []))


def _save_known_match_ids(known_ids):
    """Persist known match IDs for next run."""
    existing = {}
    if os.path.exists(LAST_RUN_PATH):
        with open(LAST_RUN_PATH) as f:
            existing = json.load(f)

    new_data = {**existing, "known_match_ids": sorted(known_ids)}
    with open(LAST_RUN_PATH, "w") as f:
        json.dump(new_data, f, indent=2)


def _parse_table_page(page):
    """Parse all table rows on the current page. Returns list of match records."""
    return page.evaluate("""
        () => {
            const rows = document.querySelectorAll('table tbody tr');
            const results = [];
            for (const row of rows) {
                const cells = row.querySelectorAll('td');
                if (cells.length < 9) continue;

                // Extract match ID from the Visualize link
                let matchId = '';
                const vizLink = row.querySelector('a[href*="matchId"]');
                if (vizLink) {
                    const href = vizLink.getAttribute('href') || '';
                    const m = href.match(/matchId=(\\d+)/);
                    if (m) matchId = m[1];
                }

                // Column order: Date, Type, Opponent, BotVersion, Status,
                //               Bankroll, ELO Change, TimeUsed, Logs
                const date = cells[0].textContent.trim();
                const matchType = cells[1].textContent.trim();
                const opponent = cells[2].textContent.trim();
                const botVersion = cells[3].textContent.trim();
                const status = cells[4].textContent.trim();
                const bankroll = cells[5].textContent.trim();
                const eloChange = cells[6].textContent.trim();
                const timeUsed = cells[7].textContent.trim();

                results.push({
                    match_id: matchId,
                    date: date,
                    match_type: matchType,
                    opponent: opponent,
                    bot_version: botVersion,
                    status: status,
                    bankroll: bankroll,
                    elo_change: eloChange,
                    time_used: timeUsed,
                });
            }
            return results;
        }
    """)


def _get_total_pages(page):
    """Get total number of pagination pages."""
    return page.evaluate("""
        () => {
            const items = document.querySelectorAll('nav[aria-label="pagination"] li');
            let maxPage = 1;
            for (const item of items) {
                const text = item.textContent.trim();
                const num = parseInt(text, 10);
                if (!isNaN(num) && num > maxPage) maxPage = num;
            }
            return maxPage;
        }
    """)


def _click_page(page, page_num):
    """Click a specific page number in pagination."""
    page.evaluate(f"""
        () => {{
            const items = document.querySelectorAll('nav[aria-label="pagination"] li');
            for (const item of items) {{
                const el = item.querySelector('a, button, [role="button"], [cursor="pointer"]');
                if (el && el.textContent.trim() === '{page_num}') {{
                    el.click();
                    return true;
                }}
                // Also check direct text content
                if (item.textContent.trim() === '{page_num}') {{
                    const clickable = item.querySelector('[cursor], a, button') || item.firstElementChild;
                    if (clickable) clickable.click();
                    return true;
                }}
            }}
            return false;
        }}
    """)
    page.wait_for_timeout(2000)


def _click_next_page(page):
    """Click the 'Next' pagination button. Returns True if clicked."""
    result = page.evaluate("""
        () => {
            const next = document.querySelector('nav[aria-label="pagination"] [aria-label="Go to next page"]');
            if (next && !next.hasAttribute('disabled') && !next.getAttribute('aria-disabled')) {
                next.click();
                return true;
            }
            return false;
        }
    """)
    if result:
        page.wait_for_timeout(2000)
    return result


def scrape_matches(scrape_all=False):
    """Scrape dashboard match table, return list of new match records."""
    from playwright.sync_api import sync_playwright

    if not os.path.exists(AUTH_STATE_PATH):
        print("No auth state found. Run: python scripts/auth_helper.py login")
        return []

    os.makedirs(PIPELINE_STATE_DIR, exist_ok=True)
    known_ids = set() if scrape_all else _load_known_match_ids()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(storage_state=AUTH_STATE_PATH)
        page = context.new_page()

        print(f"Navigating to {DASHBOARD_URL}")
        page.goto(DASHBOARD_URL, wait_until="networkidle", timeout=30000)

        # Check for auth redirect
        if "login" in page.url.lower() or "sign-in" in page.url.lower():
            print("Session expired. Re-authenticate first.")
            browser.close()
            return []

        # Wait for table
        try:
            page.wait_for_selector("table tbody tr", timeout=15000)
        except Exception:
            print("No table rows found on dashboard.")
            browser.close()
            return []

        total_pages = _get_total_pages(page)
        print(f"Found {total_pages} pages of matches")

        all_matches = []

        # Scrape page 1
        page_matches = _parse_table_page(page)
        all_matches.extend(page_matches)
        print(f"  Page 1: {len(page_matches)} rows")

        # Scrape remaining pages
        for pg in range(2, total_pages + 1):
            _click_next_page(page)
            try:
                page.wait_for_selector("table tbody tr", timeout=10000)
            except Exception:
                print(f"  Page {pg}: failed to load")
                break
            page_matches = _parse_table_page(page)
            all_matches.extend(page_matches)
            print(f"  Page {pg}: {len(page_matches)} rows")

            # Early exit: if all matches on this page are known, stop
            if not scrape_all:
                new_on_page = [m for m in page_matches if m["match_id"] not in known_ids]
                if not new_on_page:
                    print(f"  All matches on page {pg} already known. Stopping.")
                    break

        browser.close()

    print(f"Total rows scraped: {len(all_matches)}")

    # Filter completed matches and add CSV URLs
    matches = []
    for m in all_matches:
        if m["status"].lower() != "completed":
            continue
        if not m["match_id"]:
            continue
        if m["match_id"] in known_ids:
            continue

        # Add CSV download URL
        m["url"] = CSV_API_TEMPLATE.format(match_id=m["match_id"])
        matches.append(m)

    print(f"New completed matches: {len(matches)}")

    # Save manifest
    with open(SCRAPE_MANIFEST_PATH, "w") as f:
        json.dump(matches, f, indent=2)
    print(f"Manifest saved to {SCRAPE_MANIFEST_PATH}")

    # Update known IDs
    new_ids = known_ids | {m["match_id"] for m in matches}
    _save_known_match_ids(new_ids)

    return matches


def main():
    scrape_all = "--all" in sys.argv
    matches = scrape_matches(scrape_all=scrape_all)
    if matches:
        print(f"\nScraped {len(matches)} new matches:")
        for m in matches[:10]:
            print(f"  #{m['match_id']} vs {m['opponent']} ({m['bankroll']} chips, {m['bot_version']})")
        if len(matches) > 10:
            print(f"  ... and {len(matches) - 10} more")
    else:
        print("\nNo new matches found.")


if __name__ == "__main__":
    main()
