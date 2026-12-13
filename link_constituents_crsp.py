"""
Link the stock universe (S&P 1500 constituents on 15 Oct 2024) to CRSP.

Result: one CRSP identifier (PERMNO) for every row of
        constituents_data/sp1500_constituents_2024-10-15.csv

The link is done in four stages. Each row is linked in the FIRST stage that
works, and the column "link_stage" records which stage that was:
  A  CUSIP   - first 8 digits of the CUSIP from the SEC filing = CRSP CUSIP
               that was valid on 30 Sep 2024 (date of the SEC holdings)
  B  ticker  - stocks added to the index in Oct 2024 (no CUSIP in the list):
               ticker from the S&P press release = CRSP ticker valid on 15 Oct 2024
  C  name    - stocks without CUSIP in the SEC filing (mostly non-US
               incorporated): cleaned company name = cleaned CRSP name valid on
               30 Sep 2024; only used if exactly one CRSP security matches
  D  manual  - remaining stocks: hand-checked table manual_links_crsp.csv

Input files (read only):
  constituents_data/sp1500_constituents_2024-10-15.csv
  constituents_data/manual_links_crsp.csv
  ../01_Data/Original Data/WRDS_names_2026-10-18.csv   (CRSP Names, CIZ)
Output:
  constituents_data/sp1500_crsp_link.csv

Usage:  python link_constituents_crsp.py      (run from 02_Code)
Only course tools are used: pandas (read_csv, filtering, merge), loops,
functions and string methods.
"""

import os

import pandas as pd

OUT = "constituents_data"
NAMES_FILE = os.path.join("..", "01_Data", "Original Data", "WRDS_names_2026-10-18.csv")
HOLDINGS_DATE = "2024-09-30"   # date of the SEC holdings (CUSIPs are from this date)
TARGET_DATE = "2024-10-15"     # date of the stock universe

# ----------------------------------------------------------------------------
# Step 1: read the files (all columns as text, so CUSIPs keep leading zeros)
# ----------------------------------------------------------------------------
stocks = pd.read_csv(os.path.join(OUT, "sp1500_constituents_2024-10-15.csv"), dtype=str)
manual = pd.read_csv(os.path.join(OUT, "manual_links_crsp.csv"), dtype=str)
names = pd.read_csv(NAMES_FILE, dtype=str)

# CRSP name records that were valid on a given date
# (dates are written as YYYY-MM-DD, so comparing the text works like comparing dates)
valid_hold = names[(names["secinfostartdt"] <= HOLDINGS_DATE) &
                   (names["secinfoenddt"] >= HOLDINGS_DATE)]
valid_target = names[(names["secinfostartdt"] <= TARGET_DATE) &
                     (names["secinfoenddt"] >= TARGET_DATE)]
print(f"Stocks in the universe: {len(stocks)}")
print(f"CRSP securities valid on {HOLDINGS_DATE}: {len(valid_hold)}")

# helper columns
stocks["row_id"] = range(len(stocks))           # to keep track of each row
stocks["cusip8"] = stocks["cusip"].str[:8]       # CRSP uses 8-digit CUSIPs
stocks["permno"] = None
stocks["link_stage"] = None
stocks["crsp_name"] = None

# ----------------------------------------------------------------------------
# Stage A: CUSIP (CRSP CUSIP valid on 30 Sep 2024)
# ----------------------------------------------------------------------------
has_cusip = stocks["cusip"].notna() & (stocks["cusip"] != "000000000")
a = stocks[has_cusip].merge(valid_hold[["cusip", "permno", "issuernm"]],
                            left_on="cusip8", right_on="cusip",
                            how="inner", suffixes=("", "_crsp"))
for i, row in a.iterrows():
    found = stocks["row_id"] == row["row_id"]
    stocks.loc[found, "permno"] = row["permno_crsp"]
    stocks.loc[found, "link_stage"] = "A cusip"
    stocks.loc[found, "crsp_name"] = row["issuernm"]
print(f"Stage A (CUSIP):  {len(a)} linked")

# ----------------------------------------------------------------------------
# Stage B: ticker (index additions from the press releases)
# ----------------------------------------------------------------------------
todo = stocks[stocks["permno"].isna() & stocks["ticker"].notna() & (stocks["ticker"] != "")]
b = todo.merge(valid_target[["ticker", "permno", "issuernm"]],
               on="ticker", how="inner", suffixes=("", "_crsp"))
for i, row in b.iterrows():
    found = stocks["row_id"] == row["row_id"]
    stocks.loc[found, "permno"] = row["permno_crsp"]
    stocks.loc[found, "link_stage"] = "B ticker"
    stocks.loc[found, "crsp_name"] = row["issuernm"]
print(f"Stage B (ticker): {len(b)} linked")

# ----------------------------------------------------------------------------
# Stage C: cleaned company name (only if exactly one CRSP match)
# ----------------------------------------------------------------------------
LEGAL_WORDS = ["INC", "CORP", "CORPORATION", "CO", "LTD", "PLC", "NV", "SA", "AG",
               "THE", "HOLDINGS", "HLDGS", "GROUP", "GRP", "LIMITED", "COMPANY"]


def clean_name(text):
    """Upper case, punctuation replaced by spaces, legal-form words removed."""
    text = str(text).upper()
    new_text = ""
    for character in text:                      # keep only letters, digits, spaces
        if character.isalnum():
            new_text = new_text + character
        else:
            new_text = new_text + " "
    words = new_text.split()
    words = [w for w in words if w not in LEGAL_WORDS]
    return " ".join(words)


todo = stocks[stocks["permno"].isna()].copy()
todo["name_clean"] = todo["company_name"].apply(clean_name)
crsp = valid_hold[["permno", "issuernm"]].copy()
crsp["name_clean"] = crsp["issuernm"].apply(clean_name)
c = todo.merge(crsp, on="name_clean", how="inner", suffixes=("", "_crsp"))

# keep only names with exactly one CRSP match
matches_per_row = c.groupby("row_id")["permno_crsp"].nunique()
unique_rows = matches_per_row[matches_per_row == 1].index
c = c[c["row_id"].isin(unique_rows)]
for i, row in c.iterrows():
    found = stocks["row_id"] == row["row_id"]
    stocks.loc[found, "permno"] = row["permno_crsp"]
    stocks.loc[found, "link_stage"] = "C name"
    stocks.loc[found, "crsp_name"] = row["issuernm"]
print(f"Stage C (name):   {len(c)} linked "
      f"({(matches_per_row > 1).sum()} names with more than one match left out)")

# ----------------------------------------------------------------------------
# Stage D: hand-checked table
# ----------------------------------------------------------------------------
n_d = 0
for i, row in manual.iterrows():
    found = (stocks["company_name"] == row["company_name"]) & stocks["permno"].isna()
    if found.sum() == 1:
        stocks.loc[found, "permno"] = row["permno"]
        stocks.loc[found, "link_stage"] = "D manual"
        stocks.loc[found, "crsp_name"] = row["crsp_name"]
        n_d = n_d + 1
print(f"Stage D (manual): {n_d} linked")

# ----------------------------------------------------------------------------
# Checks and output
# ----------------------------------------------------------------------------
not_linked = stocks[stocks["permno"].isna()]
twice = stocks[stocks["permno"].notna() & stocks["permno"].duplicated(keep=False)]
print(f"\nNot linked: {len(not_linked)} {list(not_linked['company_name'])}")
print(f"PERMNO used for more than one row: {len(twice)} "
      f"{list(twice['company_name'])}")
print(stocks["link_stage"].value_counts().sort_index().to_string())

out = stocks[["company_name", "ticker", "cusip", "sp_index", "permno",
              "crsp_name", "link_stage"]]
out.to_csv(os.path.join(OUT, "sp1500_crsp_link.csv"), index=False, encoding="utf-8-sig")
print(f"\nSaved: {OUT}/sp1500_crsp_link.csv")
