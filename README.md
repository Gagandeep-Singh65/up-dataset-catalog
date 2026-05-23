# UP Dataset Catalog - Metadata Registry Exploration

## Project Overview

This project was built as part of a data engineering assignment for the State Data Authority (SDA) of Uttar Pradesh.

The goal was to collect metadata about UP-related government datasets from the Open Government Data (OGD) Platform India, clean and structure it, and analyse patterns in coverage and quality - to help SDA plan a future Metadata Registry.

The pipeline has three steps:
1. Collect raw metadata from the OGD platform API
2. Clean and consolidate into a structured CSV
3. Analyse and visualise patterns

---

## Repository Structure

```
up-dataset-catalog/
├── src/
│   ├── collect_data.py        # Step 1 - API collection
│   ├── consolidate_data.py    # Step 2 - Cleaning and transformation
│   └── analyse.py             # Step 3 - Analysis and charts
├── data/
│   ├── raw/                   # Raw API responses (one JSON per page)
│   └── processed/
│       └── up_dataset_catalog.csv
├── outputs/
│   ├── top_organisations.png
│   ├── format_distribution.png
│   ├── data_freshness.png
│   ├── top_tags.png
│   ├── description_quality_by_sector.png
│   └── analysis_summary.txt
├── README.md
└── requirements.txt
```

---

## Setup

**Python 3.10 or higher required.**

```bash
# Clone the repo
git clone <repository-url>
cd up-dataset-catalog

# Create and activate a virtual environment
python -m venv .venv

# Windows
.venv\Scripts\activate

# Linux / macOS
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

---

## Running the Pipeline

### Step 1 - Collect Raw Metadata

```bash
python src/collect_data.py
```

- Fetches UP-related dataset metadata from the OGD backend API
- Paginates automatically (50 records per request, up to 60 pages)
- Retries failed requests up to 3 times before skipping
- Saves each raw API response to `data/raw/page_001.json`, `page_002.json`, etc.
- Logs progress to the console throughout

### Step 2 - Consolidate and Clean

```bash
python src/consolidate_data.py
```

- Reads all JSON files from `data/raw/`
- Filters to records that genuinely mention Uttar Pradesh
- Extracts and cleans all metadata fields
- Deduplicates by `dataset_id`
- Saves the final dataset to `data/processed/up_dataset_catalog.csv`
- Prints a missing values summary at the end

### Step 3 - Analyse

```bash
python src/analyse.py
```

- Loads the processed CSV
- Generates 5 charts saved to `outputs/`
- Prints and saves a written summary to `outputs/analysis_summary.txt`

---

## Data Collection Approach

### What the assignment suggested

The assignment referenced a CKAN-style API:
```
https://data.gov.in/api/3/action/package_search?q=uttar+pradesh&rows=50&start=0
```

This did not work in practice - the endpoint redirected to a `page_not_found` response.

The website itself is a Nuxt/Vue application that renders entirely client-side, so plain `requests + BeautifulSoup` scraping only returned shell HTML with no actual dataset records.

### What actually worked

Using browser developer tools to inspect network traffic on the live site revealed the real backend API the frontend uses:

```
https://www.data.gov.in/backend/dmspublic/v1/search
```

This API returns structured JSON with full dataset/resource metadata. It supports pagination via `offset` and `limit` parameters and is stable across pages.

### Why this approach

- Returns clean, structured JSON - no HTML parsing needed
- Pagination is straightforward and reliable
- Allows retry logic and request throttling without complexity
- More robust than scraping a dynamically rendered frontend

---

## Consolidation Logic

### JSON structure

Every field in the API response is an array, even when it has only one value:
```json
"title": ["My Dataset"],
"created": [1620000000],
"sector": ["Health", "Agriculture"]
```

All extraction functions unwrap arrays before processing.

### Field mapping

| CSV column | API field |
|---|---|
| `dataset_id` | `uuid` (fallback: `nid`) |
| `title` | `title` |
| `organization` | `catalog_resource_ministry` |
| `sector` | `sector` |
| `tags` | `keyword_search` |
| `formats` | `file_format` |
| `num_resources` | count of `datafile_url` entries |
| `metadata_created` | `created` (Unix timestamp → YYYY-MM-DD) |
| `metadata_modified` | `changed` (Unix timestamp → YYYY-MM-DD) |
| `description` | `body` (fallback: `ogdp_search_title_field`, `ogdp_search_suggest_field`) |
| `source_url` | `node_alias` |

Fields like `_score`, `_explanation`, and `collapse_data` were intentionally excluded - they are search-engine scoring fields, not canonical dataset metadata.

### Missing value handling

Missing values are preserved as `None`/blank rather than filled with placeholders like `"Unknown"`. The reasoning: metadata completeness is itself a meaningful signal for registry planning. Dropping or masking gaps would hide which publishers and sectors have poor metadata - exactly what SDA needs to know.

### UP relevance filter

The search query returns some loosely related records from other states. A filter checks the `title`, `body`, `node_alias`, and search fields for the phrase "uttar pradesh" before including a record. The `keyword_search` (tags) field is deliberately excluded from this check because it is noisy and causes false positives.

---

## Key Findings

### Finding 1 - Publishing is concentrated in a few organisations
A small number of ministry/department groups account for the majority of published datasets. Many UP-level departments have little or no presence on data.gov.in. SDA outreach for the Registry should actively target under-represented departments rather than waiting for self-registration.

### Finding 2 - Tags are largely missing
Only a small fraction of records have non-empty tags. Where tags do exist, they are inconsistently structured - some records bundle multiple keywords into a single comma-separated string rather than using separate entries. SDA should mandate tags as a required field in the Registry with a controlled vocabulary.

### Finding 3 - Description quality varies significantly by sector
A notable share of records have descriptions shorter than 20 words - essentially just a title repeated as a description. This varies by sector. The Registry should enforce a minimum description length and provide contributor guidance on what a useful description looks like.

---

## Challenges and Limitations

**API documentation was outdated** - The CKAN endpoint in the assignment instructions was not functional. Identifying the working backend API required manual network inspection, which took time but ultimately gave better structured data than scraping would have.

**Tags field is sparse** - `keyword_search` is not present in every record. This is a data gap in the source, not a collection bug. Around 90% of records have no tags.

**Search relevance noise** - The query "uttar pradesh" returns some records from other states or national-level datasets. The UP relevance filter catches most of these but may not be perfect.

**Organisation naming is inconsistent** - Some records list both a ministry and a department in the same field, pipe-separated. Others list only one. This makes organisation-level analysis approximate rather than precise.