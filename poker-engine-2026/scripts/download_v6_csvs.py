"""Download v6 tournament CSVs using authenticated session cookies."""
import json
import os
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed

OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "..", "results", "v6_tournament_csvs")
META_PATH = os.path.join(OUTPUT_DIR, "match_metadata.json")
BASE_URL = "https://aipoker.cmudsc.com/api/logs/{match_id}/csv"

# Session cookies from authenticated Playwright browser
COOKIE = os.environ.get("POKER_COOKIE", "")


def download_csv(record):
    match_id = record["match_id"]
    opponent = record["opponent"]
    safe_opp = "".join(c if c.isalnum() or c in "-_ " else "_" for c in opponent)
    safe_opp = safe_opp.strip().replace(" ", "_")
    filename = f"match_{match_id}_vs_{safe_opp}.csv"
    filepath = os.path.join(OUTPUT_DIR, filename)

    if os.path.exists(filepath) and os.path.getsize(filepath) > 100:
        return match_id, "skipped", filepath

    url = BASE_URL.format(match_id=match_id)
    try:
        req = urllib.request.Request(url)
        req.add_header("Cookie", COOKIE)
        with urllib.request.urlopen(req, timeout=30) as resp:
            content = resp.read()
        if len(content) < 50:
            return match_id, f"error: too small ({len(content)} bytes)", filepath
        with open(filepath, "wb") as f:
            f.write(content)
        return match_id, "ok", filepath
    except (urllib.error.URLError, urllib.error.HTTPError, OSError) as e:
        return match_id, f"error: {e}", filepath


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    with open(META_PATH) as f:
        records = json.load(f)
    print(f"Downloading {len(records)} v6 match CSVs...")

    ok = skip = err = 0
    errors = []
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = {pool.submit(download_csv, r): r for r in records}
        for i, future in enumerate(as_completed(futures)):
            match_id, status, path = future.result()
            if status == "ok":
                ok += 1
            elif status == "skipped":
                skip += 1
            else:
                err += 1
                errors.append(f"  {match_id}: {status}")
            if (i + 1) % 50 == 0:
                print(f"  Progress: {i+1}/{len(records)} (ok={ok}, skip={skip}, err={err})")

    print(f"\nDone: {ok} downloaded, {skip} skipped, {err} errors")
    if errors:
        print("Errors:")
        for e in errors[:10]:
            print(e)
    print(f"CSVs: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
