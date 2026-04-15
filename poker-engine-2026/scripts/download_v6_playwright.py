"""Download v6 CSVs using Playwright for auth + direct S3 download.

Uses saved auth state to get pre-signed S3 URLs, then downloads immediately.
"""
import json
import os
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from scripts.pipeline_config import AUTH_STATE_PATH, SITE_BASE_URL

OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "..", "results", "v6_tournament_csvs")
META_PATH = os.path.join(OUTPUT_DIR, "match_metadata.json")
CSV_API = f"{SITE_BASE_URL}/api/logs/{{match_id}}/csv"


def get_presigned_urls(page, match_ids):
    """Use authenticated browser page to get pre-signed S3 URLs for a batch."""
    js_code = """
    async (ids) => {
        const results = {};
        for (let i = 0; i < ids.length; i += 10) {
            const batch = ids.slice(i, i + 10);
            const promises = batch.map(async (id) => {
                try {
                    const resp = await fetch(`/api/logs/${id}/csv`);
                    if (resp.ok) {
                        const json = await resp.json();
                        results[id] = json.url;
                    } else {
                        results[id] = null;
                    }
                } catch(e) {
                    results[id] = null;
                }
            });
            await Promise.all(promises);
        }
        return results;
    }
    """
    return page.evaluate(js_code, match_ids)


def download_csv(match_id, url, id_to_opp):
    opp = id_to_opp.get(match_id, "unknown")
    safe_opp = "".join(c if c.isalnum() or c in "-_ " else "_" for c in opp)
    safe_opp = safe_opp.strip().replace(" ", "_")
    filename = f"match_{match_id}_vs_{safe_opp}.csv"
    filepath = os.path.join(OUTPUT_DIR, filename)

    if os.path.exists(filepath) and os.path.getsize(filepath) > 100:
        return match_id, "skipped"

    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=30) as resp:
            content = resp.read()
        if len(content) < 50:
            return match_id, f"too_small:{len(content)}"
        with open(filepath, "wb") as f:
            f.write(content)
        return match_id, "ok"
    except Exception as e:
        return match_id, f"error:{e}"


def main():
    from playwright.sync_api import sync_playwright

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    with open(META_PATH) as f:
        meta = json.load(f)

    all_ids = [m["match_id"] for m in meta]
    id_to_opp = {m["match_id"]: m["opponent"] for m in meta}

    # Filter out already-downloaded
    needed = []
    for mid in all_ids:
        opp = id_to_opp.get(mid, "unknown")
        safe_opp = "".join(c if c.isalnum() or c in "-_ " else "_" for c in opp)
        safe_opp = safe_opp.strip().replace(" ", "_")
        filepath = os.path.join(OUTPUT_DIR, f"match_{mid}_vs_{safe_opp}.csv")
        if not (os.path.exists(filepath) and os.path.getsize(filepath) > 100):
            needed.append(mid)

    print(f"Total matches: {len(all_ids)}, already downloaded: {len(all_ids) - len(needed)}, needed: {len(needed)}")

    if not needed:
        print("All CSVs already downloaded!")
        return

    print(f"Launching Playwright to get pre-signed URLs...")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(storage_state=AUTH_STATE_PATH)
        page = context.new_page()

        page.goto(f"{SITE_BASE_URL}/dashboard", wait_until="networkidle", timeout=30000)

        if "login" in page.url.lower() or "sign-in" in page.url.lower():
            print("Session expired. Re-authenticate first.")
            browser.close()
            return

        # Process in batches of 50 - get URLs then immediately download
        batch_size = 50
        total_ok = total_skip = total_err = 0

        for batch_start in range(0, len(needed), batch_size):
            batch_ids = needed[batch_start:batch_start + batch_size]
            print(f"\nBatch {batch_start // batch_size + 1}: fetching {len(batch_ids)} URLs...")

            url_map = get_presigned_urls(page, batch_ids)

            # Immediately download from S3
            valid = {mid: url for mid, url in url_map.items() if url is not None}
            print(f"  Got {len(valid)} valid URLs, downloading...")

            ok = skip = err = 0
            with ThreadPoolExecutor(max_workers=15) as pool:
                futures = {
                    pool.submit(download_csv, mid, url, id_to_opp): mid
                    for mid, url in valid.items()
                }
                for future in as_completed(futures):
                    mid, status = future.result()
                    if status == "ok":
                        ok += 1
                    elif status == "skipped":
                        skip += 1
                    else:
                        err += 1
                        if err <= 3:
                            print(f"    FAIL {mid}: {status}")

            null_count = len(batch_ids) - len(valid)
            print(f"  Result: {ok} ok, {skip} skip, {err} err, {null_count} null URLs")
            total_ok += ok
            total_skip += skip
            total_err += err + null_count

        browser.close()

    print(f"\nFinal: {total_ok} downloaded, {total_skip} skipped, {total_err} errors")
    csv_count = len([f for f in os.listdir(OUTPUT_DIR) if f.endswith(".csv")])
    print(f"Total CSV files in {OUTPUT_DIR}: {csv_count}")


if __name__ == "__main__":
    main()
