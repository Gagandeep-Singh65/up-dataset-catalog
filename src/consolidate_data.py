# Reads all raw JSON files from data/raw/, extracts the fields we care about,
# cleans them up, and saves a single CSV to data/processed/up_dataset_catalog.csv.
#
# Key decisions:
# - Missing values are kept as None/blank rather than dropped - losing rows would
#   hide metadata quality gaps, which is actually useful info for SDA's planning.
# - Deduplication is by dataset_id, keeping the first occurrence.
# - Dates come in as Unix timestamps inside arrays e.g. [1620000000] and are
#   converted to YYYY-MM-DD strings.
# - Tags and formats are stored as pipe-separated strings (e.g. "CSV|XLSX").
# - We filter to only records that actually mention Uttar Pradesh in their core
#   fields, because the search query returns some unrelated results too.


import html
import json
import os
import re
from datetime import datetime, timezone

import pandas as pd


RAW_DIR = "data/raw"
OUTPUT_DIR = "data/processed"
OUTPUT_FILE = "up_dataset_catalog.csv"

os.makedirs(OUTPUT_DIR, exist_ok=True)

# Used to filter records that are genuinely UP-related
UP_PATTERN = re.compile(r"\buttar\s+pradesh\b", re.IGNORECASE)


# --- Cleaning helpers ---

def strip_html(text):
    """Remove HTML tags and decode entities like &amp; from description fields."""
    text = html.unescape(text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def first_valid(value):
    """
    Every field from this API comes as an array (e.g. "title": ["My Dataset"]).
    This function returns the first non-empty item from the array, or the value
    itself if it's not a list. Returns None if nothing useful is found.
    """
    if value is None:
        return None

    if isinstance(value, list):
        for item in value:
            if item not in (None, "", [], {}):
                return item
        return None

    return value


def clean_text(value):
    """
    Extract the first useful item from an array field, strip HTML and whitespace,
    and return a clean string. Returns None if the field is empty or placeholder.
    """
    value = first_valid(value)

    if value is None:
        return None

    text = strip_html(str(value).strip())

    if not text or text.lower() in {"none", "null", "nan"}:
        return None

    return text


def join_pipe(value):
    """
    Convert an array field (e.g. ["CSV", "XLSX"]) into a pipe-separated string.
    Deduplicates and skips blanks. Returns None if nothing usable.
    """
    if value is None:
        return None

    items = value if isinstance(value, list) else [value]

    seen = set()
    result = []
    for item in items:
        cleaned = clean_text(item)
        if cleaned and cleaned not in seen:
            result.append(cleaned)
            seen.add(cleaned)

    return "|".join(result) if result else None


def parse_date(value):
    """
    Convert a Unix timestamp to YYYY-MM-DD string.
    The field comes as an array e.g. [1620000000], so we unwrap it first.
    """
    timestamp = first_valid(value)

    if timestamp is None:
        return None

    try:
        return datetime.fromtimestamp(int(timestamp), tz=timezone.utc).strftime("%Y-%m-%d")
    except Exception:
        return None


def clean_url(value):
    """
    Normalise a URL: prepend domain if it's a relative path,
    and strip query strings / fragments to keep only the stable path.
    The field comes as an array so we unwrap with first_valid first.
    """
    text = clean_text(value)
    if not text:
        return None

    if text.startswith("/"):
        return "https://www.data.gov.in" + text

    # Drop query strings and fragments - they tend to be session-specific
    text = text.split("?")[0].split("#")[0]
    return text


def get_resource_urls(row):
    """
    Pull downloadable file URLs from the row.
    datafile_url is the cleaner field; fall back to datafile if missing.
    Both are arrays of URI strings.
    """
    urls_raw = row.get("datafile_url") or row.get("datafile")

    if not urls_raw:
        return []

    items = urls_raw if isinstance(urls_raw, list) else [urls_raw]
    return [u for u in (clean_url(i) for i in items) if u]


# --- UP relevance filter ---

def is_up_related(row):
    """
    Return True only if the record clearly relates to Uttar Pradesh.
    We check title, description, URL slug, and search fields - but NOT
    keyword_search (tags), because that field is noisy and causes false positives
    from records in other states.
    """
    fields = [
        row.get("title"),
        row.get("body"),
        row.get("node_alias"),
        row.get("ogdp_search_title_field"),
        row.get("ogdp_search_suggest_field"),
    ]

    # Each field is an array, so clean_text handles unwrapping
    cleaned_fields = [clean_text(f) for f in fields]
    combined = " ".join(f.lower() for f in cleaned_fields if f)
    combined = re.sub(r"[-_/]", " ", combined)

    return bool(UP_PATTERN.search(combined))


# --- Record extraction ---

def extract_record(row):
    """Pull the fields we need from one raw API row and return a flat dict."""
    resource_urls = get_resource_urls(row)

    # uuid is the stable identifier; fall back to nid if missing
    # Both are arrays, so first_valid unwraps them
    dataset_id = clean_text(first_valid(row.get("uuid")) or first_valid(row.get("nid")))

    return {
        "dataset_id":        dataset_id,
        "title":             clean_text(row.get("title")),
        "organization":      join_pipe(row.get("catalog_resource_ministry")),
        "sector":            join_pipe(row.get("sector")),
        "tags":              join_pipe(row.get("keyword_search")),
        "formats":           join_pipe(row.get("file_format")),
        "num_resources":     len(resource_urls) if resource_urls else 1,
        "metadata_created":  parse_date(row.get("created")),
        "metadata_modified": parse_date(row.get("changed")),
        # body has the real description; fall back to search fields if missing
        "description":       clean_text(
                                 first_valid(row.get("body"))
                                 or first_valid(row.get("ogdp_search_title_field"))
                                 or first_valid(row.get("ogdp_search_suggest_field"))
                             ),
        "source_url":        clean_url(row.get("node_alias")),
    }


# --- Main ---

def load_raw_rows():
    """Read all page_*.json files and return a list of extracted records."""
    raw_files = sorted(
        f for f in os.listdir(RAW_DIR)
        if f.startswith("page_") and f.endswith(".json")
    )

    print(f"Found {len(raw_files)} raw JSON files")

    records = []

    for filename in raw_files:
        filepath = os.path.join(RAW_DIR, filename)
        print(f"Processing {filename}...")

        try:
            with open(filepath, "r", encoding="utf-8") as f:
                payload = json.load(f)

            rows = payload.get("data", {}).get("rows", [])
            print(f"  {len(rows)} rows found")

            for row in rows:
                if is_up_related(row):
                    records.append(extract_record(row))

        except Exception as e:
            print(f"  Error reading {filename}: {e} - skipping")

    return records


def main():
    records = load_raw_rows()
    print(f"\nTotal UP-related records extracted: {len(records)}")

    df = pd.DataFrame(records)

    # Strip any stray whitespace from string columns
    for col in df.columns:
        if df[col].dtype == "object":
            df[col] = df[col].apply(lambda x: x.strip() if isinstance(x, str) else x)

    # Deduplicate - same dataset can appear across pages
    before = len(df)
    df = df.drop_duplicates(subset="dataset_id", keep="first")
    print(f"Removed {before - len(df)} duplicate rows")

    # Sort newest-first so the CSV is easier to browse
    df = df.sort_values(by="metadata_modified", ascending=False, na_position="last")

    output_path = os.path.join(OUTPUT_DIR, OUTPUT_FILE)
    df.to_csv(output_path, index=False)

    print(f"\nFinal shape: {df.shape}")
    print(f"Saved to: {output_path}")
    print("\nMissing values:")
    print(df.isnull().sum())


if __name__ == "__main__":
    main()