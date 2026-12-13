"""
Option D pilot: stock-specific YouTube searches for channel discovery.

Design (decided 18 Oct 2026, see Data_Collection_Protocol.md):
  - 30 stocks of the universe: 10 random stocks from each size segment
    (S&P 500, S&P MidCap 400, S&P SmallCap 600), fixed random seed
  - 2 searches per stock: "<company name> stock" and "<ticker> stock"
  - one time window: 15 Oct 2024 - 31 Dec 2025 (analysis period)
  - first result page only (max. 50 videos per search) -> 60 searches
  - same search filters as the original channel search (channel_candidates.py):
    type=video, videoDuration=short, regionCode=US, relevanceLanguage=en

Steps
  1  draw the sample (saved, so it never changes)
  2  run the searches (results saved after every search; already finished
     searches are skipped when the script is started again)
  3  summary: how many channels were found, and how many are NEW
     (not among the 2,716 channels of the original search)

Before running (same terminal):   export YT_API_KEY="YOUR_KEY"
Usage:  python stock_search_pilot.py      (run from 02_Code)

Tools: requests + JSON (course chapter on APIs), pandas, os, time.
The API key is only read from the environment, never written into files.
"""

import os
import time
from datetime import datetime, timezone

import pandas as pd
import requests

# ----------------------------------------------------------------------------
# Settings
# ----------------------------------------------------------------------------
OUT = "stock_search_data"
SAMPLE_FILE = os.path.join(OUT, "pilot_sample.csv")
RAW_FILE = os.path.join(OUT, "pilot_search_raw.csv")      # one row per video found
DONE_FILE = os.path.join(OUT, "pilot_queries_done.csv")   # one row per finished search
SUMMARY_FILE = os.path.join(OUT, "pilot_summary.csv")

LINK_FILE = os.path.join("constituents_data", "sp1500_crsp_link.csv")
NAMES_FILE = os.path.join("..", "01_Data", "Original Data", "WRDS_names_2026-10-18.csv")
OLD_CHANNELS_FILE = os.path.join("candidate_data", "channels.csv")

STOCKS_PER_SEGMENT = 10
SEED = 2026                                   # fixed seed -> same sample every time
START = "2024-10-15T00:00:00Z"
END = "2026-01-01T00:00:00Z"                  # = until 31 Dec 2025 inclusive
SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"

os.makedirs(OUT, exist_ok=True)

# ----------------------------------------------------------------------------
# Step 1: draw the sample (only once)
# ----------------------------------------------------------------------------
LEGAL_WORDS = ["INC", "CORP", "CORPORATION", "CO", "LTD", "PLC", "NV", "SA", "AG",
               "LIMITED", "COMPANY", "THE", "INC/THE", "CORP/THE", "CO/THE"]


def search_name(company_name):
    """Company name without legal-form words, e.g. 'Ensign Group Inc/The' -> 'Ensign Group'."""
    words = str(company_name).replace(",", " ").split()
    words = [w.rstrip(".") for w in words]        # "Inc." -> "Inc", but "Cars.com" stays
    kept = [w for w in words if w.upper() not in LEGAL_WORDS]
    return " ".join(kept)


if os.path.exists(SAMPLE_FILE):
    sample = pd.read_csv(SAMPLE_FILE, dtype=str)
    print(f"Sample already drawn: {len(sample)} stocks (read from {SAMPLE_FILE})")
else:
    link = pd.read_csv(LINK_FILE, dtype=str)

    # ticker of each stock on 15 Oct 2024 from the CRSP Names file
    names = pd.read_csv(NAMES_FILE, dtype=str)
    valid = names[(names["secinfostartdt"] <= "2024-10-15") &
                  (names["secinfoenddt"] >= "2024-10-15")]
    link = link.drop(columns=["ticker"]).merge(valid[["permno", "ticker"]],
                                               on="permno", how="left")

    parts = []
    for segment in ["SP500", "SP400", "SP600"]:
        rows = link[link["sp_index"] == segment]
        parts.append(rows.sample(n=STOCKS_PER_SEGMENT, random_state=SEED))
    sample = pd.concat(parts, ignore_index=True)

    sample["query_name"] = sample["company_name"].apply(search_name) + " stock"
    sample["query_ticker"] = sample["ticker"] + " stock"
    sample = sample[["permno", "company_name", "ticker", "sp_index",
                     "query_name", "query_ticker"]]
    sample.to_csv(SAMPLE_FILE, index=False, encoding="utf-8-sig")
    print(f"Sample drawn and saved: {SAMPLE_FILE}")

print(sample[["sp_index", "company_name", "query_name", "query_ticker"]].to_string(index=False))

# ----------------------------------------------------------------------------
# Step 2: run the searches
# ----------------------------------------------------------------------------
API_KEY = os.environ.get("YT_API_KEY")
if API_KEY is None:
    raise SystemExit('\nNo API key found. Please run: export YT_API_KEY="YOUR_KEY"')

# list of all searches: (permno, query type, query text)
queries = []
for i, row in sample.iterrows():
    queries.append((row["permno"], "name", row["query_name"]))
    queries.append((row["permno"], "ticker", row["query_ticker"]))

# searches finished in an earlier run are skipped
done = set()
if os.path.exists(DONE_FILE):
    done_df = pd.read_csv(DONE_FILE, dtype=str)
    done = set(done_df["query"])

for permno, query_type, query in queries:
    if query in done:
        continue

    params = {"part": "snippet", "q": query, "type": "video",
              "videoDuration": "short", "regionCode": "US",
              "relevanceLanguage": "en", "publishedAfter": START,
              "publishedBefore": END, "maxResults": 50, "key": API_KEY}
    response = requests.get(SEARCH_URL, params=params)
    data = response.json()

    # error handling: stop on quota, wait on the per-minute limit
    if response.status_code != 200:
        reason = data["error"]["errors"][0]["reason"]
        if reason == "quotaExceeded":
            raise SystemExit("Daily quota used up - start the script again tomorrow.")
        print(f"Error {response.status_code} ({reason}) - waiting 65 s and trying later")
        time.sleep(65)
        continue

    retrieved = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = []
    for item in data.get("items", []):
        rows.append({"retrieved_utc": retrieved, "permno": permno,
                     "query_type": query_type, "query": query,
                     "video_id": item["id"]["videoId"],
                     "channel_id": item["snippet"]["channelId"],
                     "channel_title": item["snippet"]["channelTitle"],
                     "video_published": item["snippet"]["publishedAt"],
                     "video_title": item["snippet"]["title"]})

    # save after every search (append to the files)
    if len(rows) > 0:
        pd.DataFrame(rows).to_csv(RAW_FILE, mode="a", index=False,
                                  header=not os.path.exists(RAW_FILE), encoding="utf-8")
    pd.DataFrame([{"retrieved_utc": retrieved, "permno": permno, "query_type": query_type,
                   "query": query, "n_results": len(rows)}]).to_csv(
        DONE_FILE, mode="a", index=False, header=not os.path.exists(DONE_FILE),
        encoding="utf-8")
    print(f"{query:45} {len(rows):3} videos")
    time.sleep(2)                                  # small pause between searches

# ----------------------------------------------------------------------------
# Step 3: summary - how many NEW channels does option D find?
# ----------------------------------------------------------------------------
raw = pd.read_csv(RAW_FILE, dtype=str)
old = pd.read_csv(OLD_CHANNELS_FILE, dtype=str)
raw["new_channel"] = ~raw["channel_id"].isin(old["channel_id"])
raw = raw.merge(sample[["permno", "sp_index"]], on="permno", how="left")

summary = []
for group_name, group in [("all", raw)] + list(raw.groupby("query_type")) + list(raw.groupby("sp_index")):
    channels = group["channel_id"].unique()
    new_channels = group.loc[group["new_channel"], "channel_id"].unique()
    summary.append({"group": group_name, "videos": group["video_id"].nunique(),
                    "channels": len(channels), "new_channels": len(new_channels),
                    "share_new": round(len(new_channels) / max(len(channels), 1), 3)})
summary = pd.DataFrame(summary)
summary.to_csv(SUMMARY_FILE, index=False, encoding="utf-8-sig")
print("\n" + summary.to_string(index=False))
print(f"\nSaved: {RAW_FILE}, {DONE_FILE}, {SUMMARY_FILE}")
