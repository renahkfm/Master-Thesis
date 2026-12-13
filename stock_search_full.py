"""
Option D, full run: stock-specific YouTube searches for ALL stocks of the universe.

Same design as the pilot (stock_search_pilot.py, see protocol section 13):
  - every row of constituents_data/sp1500_crsp_link.csv (1,506 share classes)
  - 2 searches per stock: "<company name> stock" and "<ticker> stock"
    (ticker = CRSP ticker valid on 15 Oct 2024); identical search texts
    (e.g. two share classes of the same company) are searched only once
  - one time window 15 Oct 2024 - 31 Dec 2025, first result page only
  - filters as in the original search: type=video, videoDuration=short,
    regionCode=US, relevanceLanguage=en
  - the 60 pilot searches are NOT repeated (same parameters, results kept)
  - searches run in a random order (fixed seed), so that a partly finished run
    is still a random selection of stocks from all three size segments

Quota: 100 searches per day -> the script stops when the daily quota is used up.
Start it again the next day; finished searches are skipped.

Before running:  export YT_API_KEY="YOUR_KEY"
Usage:           python stock_search_full.py      (run from 02_Code)
Tools: requests + JSON, pandas, os, time, functions and string methods.
"""

import os
import random
import time
from datetime import datetime, timezone

import pandas as pd
import requests

OUT = "stock_search_data"
QUERIES_FILE = os.path.join(OUT, "full_queries.csv")       # list of all planned searches
RAW_FILE = os.path.join(OUT, "full_search_raw.csv")        # one row per video found
DONE_FILE = os.path.join(OUT, "full_queries_done.csv")     # one row per finished search
PILOT_DONE_FILE = os.path.join(OUT, "pilot_queries_done.csv")

LINK_FILE = os.path.join("constituents_data", "sp1500_crsp_link.csv")
NAMES_FILE = os.path.join("..", "01_Data", "Original Data", "WRDS_names_2026-10-18.csv")

SEED = 2026
START = "2024-10-15T00:00:00Z"
END = "2026-01-01T00:00:00Z"
SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"

LEGAL_WORDS = ["INC", "CORP", "CORPORATION", "CO", "LTD", "PLC", "NV", "SA", "AG",
               "LIMITED", "COMPANY", "THE", "INC/THE", "CORP/THE", "CO/THE"]


def search_name(company_name):
    """Company name without legal-form words (same function as in the pilot)."""
    words = str(company_name).replace(",", " ").split()
    words = [w.rstrip(".") for w in words]
    kept = [w for w in words if w.upper() not in LEGAL_WORDS]
    return " ".join(kept)


# ----------------------------------------------------------------------------
# Step 1: list of all searches (made once and saved, so it never changes)
# ----------------------------------------------------------------------------
if os.path.exists(QUERIES_FILE):
    queries = pd.read_csv(QUERIES_FILE, dtype=str)
else:
    link = pd.read_csv(LINK_FILE, dtype=str)
    names = pd.read_csv(NAMES_FILE, dtype=str)
    valid = names[(names["secinfostartdt"] <= "2024-10-15") &
                  (names["secinfoenddt"] >= "2024-10-15")]
    link = link.drop(columns=["ticker"]).merge(valid[["permno", "ticker"]],
                                               on="permno", how="left")
    rows = []
    for i, stock in link.iterrows():
        rows.append({"permno": stock["permno"], "sp_index": stock["sp_index"],
                     "query_type": "name",
                     "query": search_name(stock["company_name"]) + " stock"})
        if pd.notna(stock["ticker"]):
            rows.append({"permno": stock["permno"], "sp_index": stock["sp_index"],
                         "query_type": "ticker", "query": stock["ticker"] + " stock"})
    queries = pd.DataFrame(rows)
    # the same search text only once (e.g. two share classes with the same name)
    queries = queries.drop_duplicates("query")
    # random order with a fixed seed
    order = list(range(len(queries)))
    random.seed(SEED)
    random.shuffle(order)
    queries = queries.iloc[order].reset_index(drop=True)
    queries.to_csv(QUERIES_FILE, index=False, encoding="utf-8-sig")
    print(f"Search list made and saved: {QUERIES_FILE}")

# searches already finished: in the pilot or in earlier runs of this script
done = set()
if os.path.exists(PILOT_DONE_FILE):
    done = done | set(pd.read_csv(PILOT_DONE_FILE, dtype=str)["query"])
if os.path.exists(DONE_FILE):
    done = done | set(pd.read_csv(DONE_FILE, dtype=str)["query"])
todo = queries[~queries["query"].isin(done)]
print(f"Searches planned: {len(queries)} | already done: {len(queries) - len(todo)} "
      f"| still to do: {len(todo)} (about {len(todo) / 100:.0f} days at 100 per day)")

# ----------------------------------------------------------------------------
# Step 2: run the searches until the daily quota is used up
# ----------------------------------------------------------------------------
API_KEY = os.environ.get("YT_API_KEY")
if API_KEY is None:
    raise SystemExit('No API key found. Please run: export YT_API_KEY="YOUR_KEY"')

n_today = 0
n_429_in_row = 0          # how many 429 errors in a row
for i, q in todo.iterrows():
    params = {"part": "snippet", "q": q["query"], "type": "video",
              "videoDuration": "short", "regionCode": "US",
              "relevanceLanguage": "en", "publishedAfter": START,
              "publishedBefore": END, "maxResults": 50, "key": API_KEY}

    # request with timeout; on a lost connection wait and try again
    try:
        response = requests.get(SEARCH_URL, params=params, timeout=30)
    except requests.exceptions.RequestException:
        print("No connection - waiting 60 s; this search is tried again at the next start")
        time.sleep(60)
        continue
    data = response.json()

    if response.status_code != 200:
        reason = data["error"]["errors"][0]["reason"]
        # 3 times 429 in a row = daily search limit reached
        # (observed on 20 and 21 Oct 2026: after about 100 searches YouTube
        #  answers with 429 rateLimitExceeded instead of 403 quotaExceeded)
        if response.status_code == 429:
            n_429_in_row = n_429_in_row + 1
            if n_429_in_row == 3:
                print(f"\nDaily search limit reached after {n_today} searches today.")
                print("Start the script again tomorrow - it continues where it stopped.")
                break
        if reason == "quotaExceeded":
            print(f"\nDaily search quota used up after {n_today} searches today.")
            print("Start the script again tomorrow - it continues where it stopped.")
            break
        print(f"Error {response.status_code} ({reason}) - waiting 65 s")
        time.sleep(65)
        continue

    n_429_in_row = 0      # a successful search resets the counter
    retrieved = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = []
    for item in data.get("items", []):
        rows.append({"retrieved_utc": retrieved, "permno": q["permno"],
                     "query_type": q["query_type"], "query": q["query"],
                     "video_id": item["id"]["videoId"],
                     "channel_id": item["snippet"]["channelId"],
                     "channel_title": item["snippet"]["channelTitle"],
                     "video_published": item["snippet"]["publishedAt"],
                     "video_title": item["snippet"]["title"]})
    if len(rows) > 0:
        pd.DataFrame(rows).to_csv(RAW_FILE, mode="a", index=False,
                                  header=not os.path.exists(RAW_FILE), encoding="utf-8")
    pd.DataFrame([{"retrieved_utc": retrieved, "permno": q["permno"],
                   "query_type": q["query_type"], "query": q["query"],
                   "n_results": len(rows)}]).to_csv(
        DONE_FILE, mode="a", index=False, header=not os.path.exists(DONE_FILE),
        encoding="utf-8")
    n_today = n_today + 1
    print(f"{n_today:3} {q['query']:45} {len(rows):3} videos")
    time.sleep(2)

# ----------------------------------------------------------------------------
# Step 3: progress overview (pilot + full run)
# ----------------------------------------------------------------------------
finished = set()
for f in [PILOT_DONE_FILE, DONE_FILE]:
    if os.path.exists(f):
        finished = finished | set(pd.read_csv(f, dtype=str)["query"])
n_done = queries["query"].isin(finished).sum()
print(f"\nProgress: {n_done} of {len(queries)} searches done "
      f"({100 * n_done / len(queries):.1f} %), {len(queries) - n_done} to go")
