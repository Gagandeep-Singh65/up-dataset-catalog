# Reads the consolidated CSV and produces charts + a short summary
# to help SDA understand the state of UP-related datasets on data.gov.in.
#
# Charts saved to outputs/:
#   top_organisations.png
#   format_distribution.png
#   data_freshness.png
#   top_tags.png
#   description_quality_by_sector.png

import re
import textwrap
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd


INPUT_FILE = Path("data/processed/up_dataset_catalog.csv")
OUTPUT_DIR = Path("outputs")

TOP_N_ORGS = 10
TOP_N_FORMATS = 10
TOP_N_TAGS = 20
MIN_SECTOR_SIZE_FOR_QUALITY = 20
THIN_DESCRIPTION_THRESHOLD = 20  # words - descriptions shorter than this are "thin"


# --- Data loading ---

def load_data():
    if not INPUT_FILE.exists():
        raise FileNotFoundError(f"Input CSV not found: {INPUT_FILE}")

    df = pd.read_csv(INPUT_FILE, low_memory=False)

    # Make sure all expected columns exist even if some are missing from CSV
    expected_cols = [
        "dataset_id", "title", "organization", "sector", "tags",
        "formats", "num_resources", "metadata_created", "metadata_modified",
        "description", "source_url",
    ]
    for col in expected_cols:
        if col not in df.columns:
            df[col] = pd.NA

    df["metadata_created"] = pd.to_datetime(df["metadata_created"], errors="coerce")
    df["metadata_modified"] = pd.to_datetime(df["metadata_modified"], errors="coerce")

    for col in ["title", "organization", "sector", "tags", "formats", "description", "source_url"]:
        df[col] = df[col].fillna("").astype(str).str.strip()

    df["num_resources"] = pd.to_numeric(df["num_resources"], errors="coerce").fillna(0)

    return df


# --- Counting helpers ---

def split_pipe_values(series, lower=False):
    """Split pipe-separated fields and return a flat list of tokens."""
    tokens = []
    for value in series.fillna("").astype(str):
        value = value.strip()
        if not value:
            continue
        for token in value.split("|"):
            token = re.sub(r"\s+", " ", token.strip())
            if token:
                tokens.append(token.lower() if lower else token)
    return tokens


def count_pipe_values(series, lower=False):
    tokens = split_pipe_values(series, lower=lower)
    if not tokens:
        return pd.Series(dtype=int)
    return pd.Series(tokens).value_counts()


def count_full_values(series):
    """Count whole field values without splitting - used for organizations."""
    cleaned = series.fillna("").astype(str).str.strip()
    return cleaned[cleaned != ""].value_counts()


# --- Chart helpers ---

def wrap_labels(labels, width=30):
    """Wrap long labels so they don't overflow the chart."""
    return [textwrap.fill(str(l), width=width) for l in labels]


def save_horizontal_bar(counts, title, xlabel, filename, top_n=None):
    if counts.empty:
        print(f"Skipping {filename}: no data.")
        return

    plot_counts = counts.head(top_n) if top_n else counts
    plot_counts = plot_counts.sort_values(ascending=True)

    labels = wrap_labels(plot_counts.index.astype(str).tolist())
    values = plot_counts.astype(float).tolist()

    # Height scales with number of bars so labels don't squash together
    fig, ax = plt.subplots(figsize=(11, max(5, 0.55 * len(plot_counts) + 1)))

    bars = ax.barh(labels, values)

    ax.set_title(title, fontsize=13, pad=12)
    ax.set_xlabel(xlabel, fontsize=10)
    ax.tick_params(axis="y", labelsize=8)

    # Value labels at end of each bar
    for bar, v in zip(bars, values):
        ax.text(bar.get_width() + 0.3, bar.get_y() + bar.get_height() / 2,
                f"{v:g}", va="center", fontsize=8)

    # Give a bit of extra space on the right for the value labels
    ax.set_xlim(0, max(values) * 1.12)

    plt.tight_layout()
    fig.savefig(OUTPUT_DIR / filename, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved {filename}")


def save_vertical_bar(counts, title, xlabel, ylabel, filename):
    if counts.empty:
        print(f"Skipping {filename}: no data.")
        return

    plot_counts = counts.sort_index()
    labels = plot_counts.index.astype(str).tolist()
    values = plot_counts.astype(float).tolist()

    fig, ax = plt.subplots(figsize=(13, 6))
    bars = ax.bar(labels, values, width=0.6)

    ax.set_title(title, fontsize=13, pad=12)
    ax.set_xlabel(xlabel, fontsize=10)
    ax.set_ylabel(ylabel, fontsize=10)
    ax.tick_params(axis="x", rotation=45, labelsize=9)

    for bar, v in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.5,
                f"{v:g}", ha="center", va="bottom", fontsize=8)

    ax.set_ylim(0, max(values) * 1.12)

    plt.tight_layout()
    fig.savefig(OUTPUT_DIR / filename, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved {filename}")


# --- Description quality by sector ---

def plot_description_quality_by_sector(df):
    """
    For each sector, calculate what % of datasets have a 'thin' description
    (fewer than THIN_DESCRIPTION_THRESHOLD words). Sectors with too few records
    are excluded to avoid misleading percentages.
    """
    sector_df = df.copy()

    # Sectors are pipe-separated - explode so each sector gets its own row
    sector_df["sector"] = sector_df["sector"].fillna("").astype(str).str.split("|")
    sector_df = sector_df.explode("sector")
    sector_df["sector"] = sector_df["sector"].astype(str).str.strip()
    sector_df = sector_df[sector_df["sector"] != ""]

    sector_df["description_word_count"] = (
        sector_df["description"].fillna("").astype(str).str.split().str.len()
    )
    sector_df["thin_description"] = sector_df["description_word_count"] < THIN_DESCRIPTION_THRESHOLD

    sector_sizes = sector_df["sector"].value_counts()
    eligible = sector_sizes[sector_sizes >= MIN_SECTOR_SIZE_FOR_QUALITY].index

    if len(eligible) == 0:
        print(f"No sectors had >= {MIN_SECTOR_SIZE_FOR_QUALITY} records. Using top 10 instead.")
        eligible = sector_sizes.head(10).index

    subset = sector_df[sector_df["sector"].isin(eligible)]

    quality = (
        subset.groupby("sector")["thin_description"]
        .mean()
        .sort_values(ascending=False)
        .mul(100)
    )

    if quality.empty:
        print("Skipping description quality chart: no sector data.")
        return pd.DataFrame()

    labels = wrap_labels(quality.index.astype(str).tolist(), width=25)
    values = quality.astype(float).tolist()

    fig, ax = plt.subplots(figsize=(11, max(5, 0.55 * len(quality) + 1)))
    bars = ax.barh(labels, values)

    ax.set_title(
        f"Share of thin descriptions by sector\n(thin = fewer than {THIN_DESCRIPTION_THRESHOLD} words)",
        fontsize=13, pad=12
    )
    ax.set_xlabel("Thin descriptions (%)", fontsize=10)
    ax.tick_params(axis="y", labelsize=8)

    for bar, v in zip(bars, values):
        ax.text(bar.get_width() + 0.3, bar.get_y() + bar.get_height() / 2,
                f"{v:.1f}%", va="center", fontsize=8)

    ax.set_xlim(0, max(values) * 1.15)

    plt.tight_layout()
    fig.savefig(OUTPUT_DIR / "description_quality_by_sector.png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    print("Saved description_quality_by_sector.png")

    quality_table = (
        subset.groupby("sector")
        .agg(
            total_records=("dataset_id", "size"),
            thin_descriptions=("thin_description", "sum"),
            avg_description_words=("description_word_count", "mean"),
        )
        .assign(thin_description_pct=lambda x: (x["thin_descriptions"] / x["total_records"]) * 100)
        .sort_values("thin_description_pct", ascending=False)
    )

    return quality_table


# --- Summary ---

def generate_summary(df, org_counts, format_counts, year_counts_by_freq, tag_counts, sector_quality):
    total = len(df)

    nonempty_tags_pct = df["tags"].str.strip().ne("").mean() * 100
    thin_desc_pct = df["description"].fillna("").astype(str).str.split().str.len().lt(THIN_DESCRIPTION_THRESHOLD).mean() * 100
    avg_resources = df["num_resources"].fillna(0).astype(float).mean()

    top_org = org_counts.index[0] if not org_counts.empty else "N/A"
    top_org_count = int(org_counts.iloc[0]) if not org_counts.empty else 0
    top_org_pct = top_org_count / total * 100 if total else 0

    top_format = format_counts.index[0] if not format_counts.empty else "N/A"
    top_format_count = int(format_counts.iloc[0]) if not format_counts.empty else 0
    top_format_pct = top_format_count / total * 100 if total else 0

    peak_year = int(year_counts_by_freq.index[0]) if not year_counts_by_freq.empty else "N/A"
    peak_year_count = int(year_counts_by_freq.iloc[0]) if not year_counts_by_freq.empty else 0
    latest_year = int(df["metadata_modified"].dt.year.max()) if df["metadata_modified"].notna().any() else "N/A"

    worst_sector = sector_quality.index[0] if not sector_quality.empty else "N/A"
    worst_sector_pct = float(sector_quality.iloc[0]["thin_description_pct"]) if not sector_quality.empty else 0

    return [
        f"The largest publishing organization is '{top_org}' with {top_org_count} records ({top_org_pct:.1f}% of the dataset).",
        f"The most common file format is {top_format} with {top_format_count} records ({top_format_pct:.1f}%), suggesting the registry should be designed around a CSV-heavy workflow.",
        f"Dataset activity peaked in {peak_year} with {peak_year_count} records updated that year; the most recent update visible in the data is {latest_year}.",
        f"Tags are sparse: only {nonempty_tags_pct:.1f}% of records have non-empty tags, pointing to inconsistent metadata practices across publishers.",
        f"{thin_desc_pct:.1f}% of records have descriptions shorter than {THIN_DESCRIPTION_THRESHOLD} words - description quality should be a priority in the registry design.",
        f"The average number of downloadable resources per record is {avg_resources:.2f}.",
        f"Among sectors with enough records for comparison, '{worst_sector}' has the highest share of thin descriptions ({worst_sector_pct:.1f}%).",
    ]


# --- Main ---

def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    df = load_data()
    print(f"Loaded {len(df)} rows from {INPUT_FILE}")

    # Organizations counted as full strings - splitting on | would break
    # names like "Ministry of Health|Dept of Health" into wrong fragments
    org_counts = count_full_values(df["organization"])
    format_counts = count_pipe_values(df["formats"], lower=False)
    tag_counts = count_pipe_values(df["tags"], lower=True)

    df["metadata_modified_year"] = df["metadata_modified"].dt.year
    year_counts_by_index = df["metadata_modified_year"].dropna().astype(int).value_counts().sort_index()
    year_counts_by_freq = df["metadata_modified_year"].dropna().astype(int).value_counts()

    save_horizontal_bar(org_counts, "Top publishing organizations", "Number of datasets", "top_organisations.png", top_n=TOP_N_ORGS)
    save_horizontal_bar(format_counts, "Most common file formats", "Number of datasets", "format_distribution.png", top_n=TOP_N_FORMATS)
    save_vertical_bar(year_counts_by_index, "Datasets by last update year", "Year", "Number of datasets", "data_freshness.png")
    save_horizontal_bar(tag_counts, "Most common tags / keywords", "Number of occurrences", "top_tags.png", top_n=TOP_N_TAGS)

    sector_quality = plot_description_quality_by_sector(df)

    summary_lines = generate_summary(df, org_counts, format_counts, year_counts_by_freq, tag_counts, sector_quality)
    summary_text = "\n".join(summary_lines)

    print("\nSummary:\n")
    print(summary_text)

    summary_path = OUTPUT_DIR / "analysis_summary.txt"
    with open(summary_path, "w", encoding="utf-8") as f:
        f.write(summary_text + "\n")

    print(f"\nSummary saved to: {summary_path}")
    print("All charts saved to outputs/")


if __name__ == "__main__":
    main()