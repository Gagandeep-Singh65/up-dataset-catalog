# Collects UP-related dataset metadata from data.gov.in and saves raw
# JSON responses to data/raw/ (one file per page).
#
# The assignment suggested using the CKAN API endpoint, but that redirected
# to a 404 in practice. After inspecting browser network requests on the live
# site, I found the actual backend API the frontend uses. That's what this
# script hits instead.

import json
import logging
import os
import time

import requests

# --- Config ---

BASE_URL = "https://www.data.gov.in/backend/dmspublic/v1/search"
QUERY = "uttar pradesh"
LIMIT = 50       # records per request
MAX_PAGES = 60   # safety cap

RAW_DIR = "data/raw"

MAX_RETRIES = 3
RETRY_WAIT = 2    # seconds to wait between retries
PAGE_WAIT = 1.5   # delay between pages on a government site

# Mimicking a real browser so the server doesn't reject the request
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    )
}


def fetch_page(session, offset):
    """
    Fetch one page of results. Retries up to MAX_RETRIES times on failure.
    Returns the parsed JSON dict, or None if all attempts fail.
    """
    params = {
        "query": QUERY,
        "filters[type]": "resources",
        "limit": LIMIT,
        "offset": offset,
        "sort[_score]": "desc",
    }

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = session.get(BASE_URL, headers=HEADERS, params=params, timeout=60)

            if response.status_code != 200:
                raise requests.HTTPError(f"HTTP {response.status_code}")

            return response.json()

        except Exception as e:
            logging.warning("Attempt %d/%d failed (offset=%d): %s", attempt, MAX_RETRIES, offset, e)
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_WAIT * attempt)  # back off a bit more each time

    logging.error("Giving up on offset=%d after %d attempts.", offset, MAX_RETRIES)
    return None


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )

    os.makedirs(RAW_DIR, exist_ok=True)

    session = requests.Session()
    offset = 0
    page_num = 1
    total_collected = 0

    logging.info("Starting collection - query: '%s'", QUERY)

    while page_num <= MAX_PAGES:
        logging.info("Fetching page %d (offset=%d)...", page_num, offset)

        data = fetch_page(session, offset)

        if data is None:
            # Request failed completely - skip this page and move on
            offset += LIMIT
            page_num += 1
            continue

        # Save the raw response exactly as the API returned it
        raw_path = os.path.join(RAW_DIR, f"page_{page_num:03d}.json")
        with open(raw_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

        rows = data.get("data", {}).get("rows", [])
        total_available = data.get("data", {}).get("total", "?")
        total_collected += len(rows)

        logging.info(
            "Page %d saved - %d rows (total so far: %d / %s available)",
            page_num, len(rows), total_collected, total_available
        )

        # Stop early if the API returns an empty page (no more data)
        if len(rows) == 0:
            logging.info("No more rows returned. Stopping.")
            break

        offset += LIMIT
        page_num += 1
        time.sleep(PAGE_WAIT)

    logging.info("Done. Collected %d rows across %d pages.", total_collected, page_num - 1)
    logging.info("Raw files saved to: %s", RAW_DIR)


if __name__ == "__main__":
    main()