"""
Generated with claude

Preprocessing of the second vote results of the German federal elections (Bundestagswahl)
by gender and age group.

What this script does:
    1. Reads the interim data                 data/interim/btw_gender_age.csv
       (columns: Jahr | Geschlecht | Altersgruppe | <parties>)
    2. Cleans the data:
         - removes the age group '>=60', because it is only the aggregate of the
           age groups '60-69' and '>=70' (which are both kept)
         - standardises the party names with get_party_label from src/preprocessing/labels.py
         - renames the gender 'm|d|o' to 'm' (only about 0.01 % of the people have the
           entry 'd' or 'o', so this can be neglected)
         - renames 'Summe' (total) to 'all' in the gender and age group columns
         - removes the overall total rows (gender 'all' AND age 'all'), because they
           are not broken down by gender or age
         - replaces the year by the exact election date
           (2013-09-22, 2017-09-24, 2021-09-26, 2025-02-23)
         - renames the columns to English: Jahr -> Date, Geschlecht -> Gender,
           Altersgruppe -> Age
    3. Writes the result to                   data/processed/btw_gender_age.csv

Output schema:
    Date | Gender | Age | <parties>

Important notes:
    - The vote shares (in percent) are not changed, only the labels and the structure.
    - Party columns for which get_party_label returns None keep their original name
      (a warning is printed).
    - If two party columns would get the same label, the script stops with an error,
      so that no data is merged or lost unnoticed.

Requires: pandas (and labels.py from src/preprocessing)
"""

import sys
from pathlib import Path

import pandas as pd


# --------------------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------------------

# Project root is two levels above this file (src/preprocessing/btw_gender_age.py)
PROJECT_ROOT = Path(__file__).resolve().parents[2]

INPUT_FILE = PROJECT_ROOT / "data" / "interim" / "btw_gender_age.csv"
OUTPUT_FILE = PROJECT_ROOT / "data" / "processed" / "btw_gender_age.csv"

# labels.py lives in the same folder as this script
PREPROCESSING_DIR = Path(__file__).resolve().parent
if not (PREPROCESSING_DIR / "labels.py").exists():
    raise FileNotFoundError(f"labels.py not found in {PREPROCESSING_DIR}")
sys.path.insert(0, str(PREPROCESSING_DIR))
from labels import get_party_label  # noqa: E402

# Column names of the interim data
YEAR_COLUMN = "Jahr"
GENDER_COLUMN = "Geschlecht"
AGE_GROUP_COLUMN = "Altersgruppe"

# Column names of the processed data
OUTPUT_COLUMNS = {
    YEAR_COLUMN: "Date",
    GENDER_COLUMN: "Gender",
    AGE_GROUP_COLUMN: "Age",
}

# Exact dates of the federal elections
ELECTION_DATES = {
    2013: "2013-09-22",
    2017: "2017-09-24",
    2021: "2021-09-26",
    2025: "2025-02-23",
}

# Age group that is only the aggregate of '60-69' and '>=70' and is therefore removed
REDUNDANT_AGE_GROUP = ">=60"

# Label for the total in the interim data and its replacement
TOTAL_LABEL = "Summe"
TOTAL_REPLACEMENT = "all"

# Gender entries that are renamed (see the comment at the top of the file)
GENDER_REPLACEMENTS = {
    "m|d|o": "m",
    TOTAL_LABEL: TOTAL_REPLACEMENT,
}


# --------------------------------------------------------------------------------------
# Processing steps
# --------------------------------------------------------------------------------------

def remove_redundant_age_group(data: pd.DataFrame) -> pd.DataFrame:
    """Remove the rows of the aggregated age group '>=60'."""
    is_redundant = data[AGE_GROUP_COLUMN] == REDUNDANT_AGE_GROUP
    print(f"Removing {is_redundant.sum()} rows with age group '{REDUNDANT_AGE_GROUP}'")
    return data[~is_redundant].copy()


def standardise_party_names(data: pd.DataFrame) -> pd.DataFrame:
    """Rename the party columns to the standard labels from labels.py."""
    party_columns = [c for c in data.columns if c not in (YEAR_COLUMN, GENDER_COLUMN, AGE_GROUP_COLUMN)]

    renames: dict[str, str] = {}
    for column in party_columns:
        label = get_party_label(column)
        if label is None:
            print(f"WARNING: No party label found for column '{column}', keeping the original name")
            label = column
        renames[column] = label

    # Two columns with the same label would silently create duplicate columns
    labels = list(renames.values())
    duplicates = sorted({label for label in labels if labels.count(label) > 1})
    if duplicates:
        raise ValueError(f"Several party columns are mapped to the same label(s): {duplicates}")

    print("Party labels: " + ", ".join(f"{old} -> {new}" for old, new in renames.items()))
    return data.rename(columns=renames)


def rename_gender_and_age(data: pd.DataFrame) -> pd.DataFrame:
    """Rename 'm|d|o' to 'm' and the total 'Summe' to 'all'."""
    data[GENDER_COLUMN] = data[GENDER_COLUMN].replace(GENDER_REPLACEMENTS)
    data[AGE_GROUP_COLUMN] = data[AGE_GROUP_COLUMN].replace({TOTAL_LABEL: TOTAL_REPLACEMENT})

    print(f"Genders after renaming: {sorted(data[GENDER_COLUMN].unique())}")
    print(f"Age groups after renaming: {list(data[AGE_GROUP_COLUMN].unique())}")
    return data


def remove_overall_totals(data: pd.DataFrame) -> pd.DataFrame:
    """Remove the rows that are the total over all genders and all age groups."""
    is_total = (data[GENDER_COLUMN] == TOTAL_REPLACEMENT) & (data[AGE_GROUP_COLUMN] == TOTAL_REPLACEMENT)
    print(f"Removing {is_total.sum()} rows with gender and age '{TOTAL_REPLACEMENT}'")
    return data[~is_total].copy()


def replace_year_by_date(data: pd.DataFrame) -> pd.DataFrame:
    """Replace the year by the exact election date (the column is renamed at the end)."""
    years = data[YEAR_COLUMN].astype(int)

    unknown_years = sorted(set(years) - set(ELECTION_DATES))
    if unknown_years:
        raise ValueError(f"No election date known for year(s): {unknown_years}")

    data[YEAR_COLUMN] = years.map(ELECTION_DATES)
    return data


# --------------------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------------------

def main() -> None:
    print(f"Reading data from {INPUT_FILE}")
    data = pd.read_csv(INPUT_FILE, encoding="utf-8")
    print(f"Read {len(data)} rows and {len(data.columns)} columns")

    # Strip surrounding whitespace from the column names and the text columns
    data.columns = data.columns.str.strip()
    for column in (GENDER_COLUMN, AGE_GROUP_COLUMN):
        data[column] = data[column].astype(str).str.strip()

    data = remove_redundant_age_group(data)
    data = standardise_party_names(data)
    data = rename_gender_and_age(data)
    data = remove_overall_totals(data)
    data = replace_year_by_date(data)

    # Rename the columns to English and bring them into the order Date | Gender | Age | <parties>
    data = data.rename(columns=OUTPUT_COLUMNS)
    key_columns = list(OUTPUT_COLUMNS.values())
    party_columns = [c for c in data.columns if c not in key_columns]
    data = data[key_columns + party_columns]

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    data.to_csv(OUTPUT_FILE, index=False, encoding="utf-8")
    print(f"Wrote {len(data)} rows to {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
