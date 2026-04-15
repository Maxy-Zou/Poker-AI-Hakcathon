"""Download v5 tournament CSVs from pre-signed S3 URLs."""
import json
import os
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "..", "results", "v5_tournament_csvs")

MATCHES = [
    {"id": "39799", "opp": "rainbet", "bank": "+10"},
    {"id": "39739", "opp": "VitaminMonkeys", "bank": "-328"},
    {"id": "39691", "opp": "Stockfish", "bank": "-418"},
    {"id": "39596", "opp": "hehe", "bank": "-87"},
    {"id": "39533", "opp": "SKT_T1", "bank": "-1385"},
    {"id": "39502", "opp": "seven-duce-all-in", "bank": "+199"},
    {"id": "39451", "opp": "Me_Claude", "bank": "-2581"},
    {"id": "39404", "opp": "niconiconi", "bank": "-1523"},
    {"id": "39364", "opp": "Attention", "bank": "-196"},
    {"id": "39328", "opp": "Joker", "bank": "+174"},
    {"id": "39255", "opp": "yeast", "bank": "-2019"},
    {"id": "39217", "opp": "vbearv", "bank": "-179"},
    {"id": "39164", "opp": "seven-duce-all-in2", "bank": "+358"},
    {"id": "39100", "opp": "alien", "bank": "-366"},
    {"id": "39078", "opp": "we_windows", "bank": "+67"},
    {"id": "39026", "opp": "yeast2", "bank": "-108"},
    {"id": "38990", "opp": "niconiconi2", "bank": "-185"},
    {"id": "38913", "opp": "while_true", "bank": "+8"},
    {"id": "38873", "opp": "ImAllIn", "bank": "+35"},
    {"id": "38830", "opp": "WW", "bank": "-147"},
    {"id": "38762", "opp": "CoA", "bank": "-130"},
    {"id": "38701", "opp": "Ctrl_Alt_Defeat", "bank": "-116"},
]

# Pre-signed URLs (paste from browser scrape)
URLS = {}

def load_urls_from_stdin():
    """Read URLs from a JSON file passed as argument."""
    import sys
    if len(sys.argv) > 1:
        with open(sys.argv[1]) as f:
            data = json.load(f)
        for item in data:
            URLS[item["id"]] = item["url"]

def download(match):
    mid = match["id"]
    opp = match["opp"]
    url = URLS.get(mid)
    if not url:
        return mid, "no_url", None

    filename = f"match_{mid}_vs_{opp}.csv"
    filepath = os.path.join(OUTPUT_DIR, filename)

    if os.path.exists(filepath) and os.path.getsize(filepath) > 0:
        return mid, "skipped", filepath

    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=30) as resp:
            content = resp.read()
        with open(filepath, "wb") as f:
            f.write(content)
        return mid, "ok", filepath
    except Exception as e:
        return mid, f"error: {e}", None

def main():
    load_urls_from_stdin()
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    ok = skip = err = 0
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = {pool.submit(download, m): m for m in MATCHES}
        for future in as_completed(futures):
            mid, status, path = future.result()
            if status == "ok":
                ok += 1
            elif status == "skipped":
                skip += 1
            else:
                err += 1
                print(f"  FAIL {mid}: {status}")

    print(f"Done: {ok} downloaded, {skip} skipped, {err} errors")
    print(f"CSVs: {OUTPUT_DIR}")

if __name__ == "__main__":
    main()
