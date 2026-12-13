"""
S&P Composite 1500 constituents as of 15 October 2024 (stock universe of the thesis)

What this script does
  Step 1  Downloads three official SEC filings (Form N-PORT, holdings as of
          30 Sep 2024) of three index ETFs of the SPDR Series Trust:
            SPLG  SPDR Portfolio S&P 500 ETF            -> S&P 500
            SPMD  SPDR Portfolio S&P 400 Mid Cap ETF    -> S&P MidCap 400
            SPSM  SPDR Portfolio S&P 600 Small Cap ETF  -> S&P SmallCap 600
          The raw files are saved unchanged (archive for reproducibility).
          A file that already exists is NOT downloaded again.
  Step 2  Reads the stock holdings of each fund (assetCat = "EC", common equity)
          and removes positions with a market value of 0 USD (residual
          non-index positions, e.g. contingent-value or earn-out shares).
  Step 3  Saves the list as of 30 Sep 2024.
  Step 4  Applies the official index changes effective 1-15 Oct 2024
          (S&P Dow Jones Indices press releases, entered by hand with their
          source URL in index_changes_2024-10-01_to_2024-10-15.csv).
  Step 5  Checks the counts and saves the list as of 15 Oct 2024.

Before running (once per terminal session):
  The SEC asks every automated request to identify itself (name + e-mail).
  Set it as an environment variable, like the YouTube API key:
      export SEC_USER_AGENT="Firstname Lastname your.email@example.com"

Usage:  python sp1500_constituents.py      (run from 02_Code)

Note on methods (project rule 6):
  pandas.read_xml was NOT covered in the master's courses. It is used only to
  read the XML files and works like pandas.read_csv. Everything else uses
  course tools (requests, pandas, os).
"""

import os

import pandas as pd
import requests

# ----------------------------------------------------------------------------
# Settings
# ----------------------------------------------------------------------------
OUT = "constituents_data"                  # output folder (inside 02_Code)
RAW = os.path.join(OUT, "raw")             # archive of the original SEC files
CHANGES_FILE = os.path.join(OUT, "index_changes_2024-10-01_to_2024-10-15.csv")
HOLDINGS_DATE = "2024-09-30"               # date of the fund holdings
TARGET_DATE = "2024-10-15"                 # date of the stock universe

# One entry per fund: ETF ticker -> index label, SEC accession number, link
# (all filed by SPDR Series Trust, CIK 1064642, on 25 Nov 2024)
FUNDS = {
    "SPLG": {"index": "SP500", "accession": "0001752724-24-264707",
             "url": "https://www.sec.gov/Archives/edgar/data/1064642/000175272424264707/primary_doc.xml"},
    "SPMD": {"index": "SP400", "accession": "0001752724-24-264700",
             "url": "https://www.sec.gov/Archives/edgar/data/1064642/000175272424264700/primary_doc.xml"},
    "SPSM": {"index": "SP600", "accession": "0001752724-24-264561",
             "url": "https://www.sec.gov/Archives/edgar/data/1064642/000175272424264561/primary_doc.xml"},
}

# The N-PORT XML files use a "namespace"; read_xml needs to know its address
NS = {"nport": "http://www.sec.gov/edgar/nport"}

os.makedirs(RAW, exist_ok=True)

# ----------------------------------------------------------------------------
# Step 1: download the raw SEC files (only if not already archived)
# ----------------------------------------------------------------------------
for etf in FUNDS:
    raw_path = os.path.join(RAW, f"nport_{etf}_{HOLDINGS_DATE}.xml")
    if os.path.exists(raw_path):
        print(f"{etf}: raw file already archived, not downloaded again")
        continue

    user_agent = os.environ.get("SEC_USER_AGENT")
    if user_agent is None:
        raise SystemExit('Please set SEC_USER_AGENT first, e.g. '
                         'export SEC_USER_AGENT="Firstname Lastname email"')

    response = requests.get(FUNDS[etf]["url"], headers={"User-Agent": user_agent})
    if response.status_code != 200:
        raise SystemExit(f"{etf}: download failed, status {response.status_code}")

    # save the file exactly as received (bytes, no changes)
    with open(raw_path, "wb") as f:
        f.write(response.content)
    print(f"{etf}: downloaded and saved to {raw_path}")

# ----------------------------------------------------------------------------
# Step 2: read the stock holdings of each fund
# ----------------------------------------------------------------------------
all_funds = []
for etf in FUNDS:
    raw_path = os.path.join(RAW, f"nport_{etf}_{HOLDINGS_DATE}.xml")

    # 2a) general information of the report: fund name and holdings date
    info = pd.read_xml(raw_path, xpath=".//nport:genInfo",
                       namespaces=NS, parser="etree")
    report_date = str(info.loc[0, "repPdDate"])
    if report_date != HOLDINGS_DATE:
        raise SystemExit(f"{etf}: report date is {report_date}, expected {HOLDINGS_DATE}")

    # 2b) one row per position ("invstOrSec" = investment or security);
    #     cusip is read as text so that leading zeros are kept
    h = pd.read_xml(raw_path, xpath=".//nport:invstOrSec",
                    namespaces=NS, parser="etree", dtype={"cusip": str, "lei": str})
    n_all = len(h)

    # 2c) keep only common equity (EC); drops cash funds (STIV) and futures (DE)
    h = h[h["assetCat"] == "EC"]
    n_ec = len(h)

    # 2d) drop positions worth 0 USD: residual positions that are not
    #     index members (in SPSM: Ferroglobe warranty trust, 2 OmniAb earn-out lines)
    zero = h[h["valUSD"] == 0]
    h = h[h["valUSD"] > 0]

    print(f"{etf} ({info.loc[0, 'seriesName']}): {n_all} positions, "
          f"{n_ec} common stocks, {len(zero)} with value 0 dropped "
          f"{list(zero['name'])} -> {len(h)} stocks")

    # 2e) keep the columns we need and record where each row comes from
    h = h[["name", "title", "cusip", "lei", "invCountry", "pctVal"]].copy()
    h["sp_index"] = FUNDS[etf]["index"]
    h["source"] = (f"SEC Form N-PORT, {etf}, holdings {HOLDINGS_DATE}, "
                   f"accession {FUNDS[etf]['accession']}")
    all_funds.append(h)

# put the three funds below each other
sep = pd.concat(all_funds, ignore_index=True)
sep = sep.rename(columns={"name": "company_name", "invCountry": "country",
                          "pctVal": "weight_in_fund_pct"})
sep["ticker"] = ""   # N-PORT contains no tickers; to be added from CRSP later

# ----------------------------------------------------------------------------
# Step 3: save the list as of 30 Sep 2024
# ----------------------------------------------------------------------------
# check: no stock may appear in two funds (CUSIP "000000000" = not reported,
# so for those rows the company name is checked instead)
key = sep["cusip"] + "|" + sep["company_name"]
if key.duplicated().sum() > 0:
    raise SystemExit("A stock appears twice - please check")

sep_file = os.path.join(OUT, f"sp1500_constituents_{HOLDINGS_DATE}.csv")
sep.to_csv(sep_file, index=False, encoding="utf-8-sig")
# expected numbers of rows, checked against the filings on 13 Oct 2026
# (share classes counted separately, e.g. Alphabet GOOGL and GOOG)
expected_sep = {"SP500": 504, "SP400": 401, "SP600": 602}
counts_sep = sep["sp_index"].value_counts()
print(f"\nList as of {HOLDINGS_DATE}: {len(sep)} stocks")
for idx in expected_sep:
    status = "OK" if counts_sep.get(idx, 0) == expected_sep[idx] else "CHECK!"
    print(f"  {idx}: {counts_sep.get(idx, 0)} (expected {expected_sep[idx]}) {status}")

# ----------------------------------------------------------------------------
# Step 4: apply the index changes effective 1-15 Oct 2024
# ----------------------------------------------------------------------------
changes = pd.read_csv(CHANGES_FILE, dtype={"cusip": str})
oct15 = sep.copy()

for i, row in changes.iterrows():
    if row["action"] == "remove":
        # the stock must be in the list, otherwise something is wrong
        if (oct15["cusip"] == row["cusip"]).sum() != 1:
            raise SystemExit(f"Remove: {row['company_name']} not found exactly once")
        oct15 = oct15[oct15["cusip"] != row["cusip"]]

    elif row["action"] == "move":
        found = oct15["cusip"] == row["cusip"]
        if found.sum() != 1 or oct15.loc[found, "sp_index"].iloc[0] != row["from_index"]:
            raise SystemExit(f"Move: {row['company_name']} not found in {row['from_index']}")
        oct15.loc[found, "sp_index"] = row["to_index"]
        oct15.loc[found, "ticker"] = row["ticker"]   # ticker known from the press release
        oct15.loc[found, "source"] = (oct15.loc[found, "source"] +
                                      f"; moved to {row['to_index']} on "
                                      f"{row['effective_date']} ({row['source_url']})")

    elif row["action"] == "add":
        new_row = pd.DataFrame({
            "company_name": [row["company_name"]],
            "ticker": [row["ticker"]],
            "sp_index": [row["to_index"]],
            "source": [f"S&P Dow Jones Indices press release {row['announcement_date']}, "
                       f"effective {row['effective_date']} ({row['source_url']})"],
        })
        oct15 = pd.concat([oct15, new_row], ignore_index=True)

    print(f"{row['effective_date']}  {row['action']:6}  {row['company_name']}")

# ----------------------------------------------------------------------------
# Step 5: check the counts and save the list as of 15 Oct 2024
# ----------------------------------------------------------------------------
# expected number of rows (share classes counted separately, e.g. GOOGL/GOOG):
# derived from the counts as of 30 Sep 2024 plus the changes in step 4
expected = {"SP500": 503, "SP400": 401, "SP600": 602}
counts = oct15["sp_index"].value_counts()
print(f"\nList as of {TARGET_DATE}: {len(oct15)} stocks")
for idx in expected:
    status = "OK" if counts.get(idx, 0) == expected[idx] else "CHECK!"
    print(f"  {idx}: {counts.get(idx, 0)} (expected {expected[idx]}) {status}")

oct15 = oct15[["company_name", "ticker", "cusip", "lei", "country", "sp_index",
               "weight_in_fund_pct", "source"]]
oct15 = oct15.sort_values(["sp_index", "company_name"])
oct_file = os.path.join(OUT, f"sp1500_constituents_{TARGET_DATE}.csv")
oct15.to_csv(oct_file, index=False, encoding="utf-8-sig")
print(f"\nSaved: {sep_file}\nSaved: {oct_file}")
