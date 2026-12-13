"""
Plan B, step 1: channel data for all channels found by the stock-specific
searches (stock_search_full.py and stock_search_pilot.py).

For every channel we ask YouTube (channels.list) for:
  subscriber count, whether the count is hidden, number of videos,
  self-reported country and language, uploads playlist, start of description.
Same fields as phase 2 of channel_candidates.py, so both lists fit together.

Why: the searches found tens of thousands of channels. Downloading the upload
list of every channel is far too expensive. channels.list is cheap (1 quota
unit for up to 50 channels), so we first get the subscriber counts and can
then drop all channels below 1,000 subscribers (codebook section 2) BEFORE
the expensive steps.
This script only COLLECTS data. It does not drop any channel.

The script can be started several times: channels already saved are skipped
(e.g. after the remaining searches have found new channels).

Before running:  export YT_API_KEY="YOUR_KEY"
Usage:           python channel_stats.py      (run from 02_Code)
Tools: requests + JSON, pandas, os, time (as in stock_search_full.py).
"""

import os
import time
from datetime import datetime, timezone

import pandas as pd
import requests

OUT = "stock_search_data"
SEARCH_FILES = [os.path.join(OUT, "full_search_raw.csv"),
                os.path.join(OUT, "pilot_search_raw.csv")]
CHANNELS_FILE = os.path.join(OUT, "full_channels.csv")    # one row per channel
CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"

# ----------------------------------------------------------------------------
# Step 1: which channels still need data?
# ----------------------------------------------------------------------------
all_ids = set()
for f in SEARCH_FILES:
    if os.path.exists(f):
        ids = pd.read_csv(f, usecols=["channel_id"], dtype=str)["channel_id"].dropna()
        all_ids = all_ids | set(ids)

done_ids = set()
if os.path.exists(CHANNELS_FILE):
    done_ids = set(pd.read_csv(CHANNELS_FILE, usecols=["channel_id"],
                               dtype=str)["channel_id"])

todo = sorted(all_ids - done_ids)         # sorted = same order at every start
print(f"Channels found by the searches: {len(all_ids)} | already saved: "
      f"{len(all_ids & done_ids)} | still to do: {len(todo)} "
      f"(= {(len(todo) + 49) // 50} requests of 50 channels)")

# ----------------------------------------------------------------------------
# Step 2: ask YouTube in blocks of 50 channels
# ----------------------------------------------------------------------------
API_KEY = os.environ.get("YT_API_KEY")
if API_KEY is None:
    raise SystemExit('No API key found. Please run: export YT_API_KEY="YOUR_KEY"')

n_requests = 0
for start in range(0, len(todo), 50):
    block = todo[start:start + 50]
    params = {"part": "snippet,statistics,contentDetails",
              "id": ",".join(block), "maxResults": 50, "key": API_KEY}

    # request with timeout; on a lost connection wait and stop (start again later)
    try:
        response = requests.get(CHANNELS_URL, params=params, timeout=30)
    except requests.exceptions.RequestException:
        print("No connection - please start the script again later.")
        break
    data = response.json()

    if response.status_code != 200:
        reason = data["error"]["errors"][0]["reason"]
        print(f"\nError {response.status_code} ({reason}) after {n_requests} requests.")
        print("If the quota is used up: start the script again tomorrow - "
              "it continues where it stopped.")
        break

    retrieved = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = []
    found = set()
    for c in data.get("items", []):
        st = c.get("statistics", {})
        sn = c["snippet"]
        found.add(c["id"])
        rows.append({
            "retrieved_utc": retrieved, "channel_id": c["id"],
            "channel_name": sn["title"],
            "country_self_reported": sn.get("country"),
            "language_self_reported": sn.get("defaultLanguage"),
            "subscribers": int(st["subscriberCount"]) if "subscriberCount" in st else None,
            "subscribers_hidden": st.get("hiddenSubscriberCount"),
            "videos_total": st.get("videoCount"),
            "uploads_playlist": c["contentDetails"]["relatedPlaylists"]["uploads"],
            "description": (sn.get("description") or "")[:300].replace("\n", " "),
        })
    # channels YouTube did not return (deleted or closed): save them as well,
    # so they are not asked for again and the loss can be reported
    for cid in block:
        if cid not in found:
            rows.append({"retrieved_utc": retrieved, "channel_id": cid,
                         "channel_name": None, "country_self_reported": None,
                         "language_self_reported": None, "subscribers": None,
                         "subscribers_hidden": None, "videos_total": None,
                         "uploads_playlist": None,
                         "description": "NOT RETURNED BY API"})

    pd.DataFrame(rows).to_csv(CHANNELS_FILE, mode="a", index=False,
                              header=not os.path.exists(CHANNELS_FILE),
                              encoding="utf-8")
    n_requests = n_requests + 1
    if n_requests % 50 == 0:
        print(f"{n_requests} requests done ({start + len(block)} of {len(todo)} channels)")
    time.sleep(0.5)

# ----------------------------------------------------------------------------
# Step 3: overview (only counts, no channel is dropped here)
# ----------------------------------------------------------------------------
ch = pd.read_csv(CHANNELS_FILE, dtype={"channel_id": str})
ok = ch[ch["description"] != "NOT RETURNED BY API"]
print(f"\nChannels with data: {len(ok)} | not returned by the API: {len(ch) - len(ok)}")
print(f"Subscriber count hidden: {(ok['subscribers_hidden'] == True).sum()}")
for threshold in [1_000, 10_000, 100_000]:
    print(f">= {threshold:>7,} subscribers: {(ok['subscribers'] >= threshold).sum()}")
print("Self-reported country (top 5, empty = not stated):")
print(ok["country_self_reported"].fillna("(empty)").value_counts().head(5))
