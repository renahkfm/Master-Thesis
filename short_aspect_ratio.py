"""
Aspect ratio (vertical / horizontal) of all videos <= 180 s that were collected
BEFORE the player size was saved (decision 19 Nov 2026: a horizontal video is
not a Short, even if it is <= 180 s).

Definition of a Short (from 19 Nov 2026):
  0 s < duration <= 180 s  AND  vertical or square (player height >= width)
Source: YouTube Help, Shorts = vertical or square videos of up to 3 minutes
(protocol, decision log 6 Oct 2026).

How: videos.list with part=player and maxWidth returns the size of the
embedded player, which follows the video's aspect ratio (YouTube Data API
docs: player.embedHeight / embedWidth are "only returned if ... the video's
aspect ratio is known"). 50 videos per request, 1 quota unit per request.

Which videos (in this order, only analysis period 15 Oct 2024 - 31 Dec 2025):
  1. keyword list (candidate_data/channel_videos_v5.csv), only channels of the
     coding workbook that did not fail C3 (a channel that fails C3 with all
     videos <= 180 s also fails with the vertical ones only)
  2. stock search list, channels collected before 19 Nov 2026
     (stock_search_data/new_channel_videos.csv without aspect data)
Results are saved after every request; when the daily quota is used up the
script stops and continues at the next start.

Before running:  export YT_API_KEY="YOUR_KEY"
Usage:           python short_aspect_ratio.py      (run from 02_Code)
Output:          short_aspect/aspect_ratio.csv  (one row per video)
Tools: requests + JSON, pandas, os, time, functions.
"""

import os
import time
from datetime import datetime, timezone

import pandas as pd
import requests

OUT_DIR = "short_aspect"
OUT_FILE = os.path.join(OUT_DIR, "aspect_ratio.csv")
START = "2024-10-15"
END = "2026-01-01"
API = "https://www.googleapis.com/youtube/v3/videos"

API_KEY = os.environ.get("YT_API_KEY")
if API_KEY is None:
    raise SystemExit('No API key found. Please run: export YT_API_KEY="YOUR_KEY"')


def short_candidates(file, channels=None):
    """video IDs with 0 s < duration <= 180 s in the analysis period."""
    ids = []
    cols = ["video_id", "channel_id", "published_at_utc", "duration_seconds",
            "is_short_le_180s"]
    for chunk in pd.read_csv(file, usecols=cols, dtype=str, chunksize=100_000):
        chunk = chunk[(chunk["is_short_le_180s"] == "True") &
                      (pd.to_numeric(chunk["duration_seconds"]) > 0) &
                      (chunk["published_at_utc"] >= START) &
                      (chunk["published_at_utc"] < END)]
        if channels is not None:
            chunk = chunk[chunk["channel_id"].isin(channels)]
        ids = ids + list(chunk["video_id"])
    return list(dict.fromkeys(ids))           # remove duplicates, keep order


# ----------------------------------------------------------------------------
# Step 1: which videos still need the aspect ratio?
# ----------------------------------------------------------------------------
c3 = pd.read_csv(os.path.join("coding", "c3_keyword_list.csv"), dtype=str)
keep = set(c3.loc[c3["shorts_with_mention"].astype(float) >= 1, "channel_id"])
truncated = pd.read_excel(os.path.join("coding", "channel_coding_raw.xlsx"),
                          sheet_name="Channels", usecols=["channel_id", "c3_result"])
keep = keep | set(truncated.loc[truncated["c3_result"] == "check (truncated)", "channel_id"])

todo = [(v, "keyword list") for v in
        short_candidates(os.path.join("candidate_data", "channel_videos_v5.csv"), keep)]
new_file = os.path.join("stock_search_data", "new_channel_videos.csv")
aspect_new = os.path.join("stock_search_data", "new_channel_video_aspect.csv")
if os.path.exists(new_file):
    have = set()
    if os.path.exists(aspect_new):
        have = set(pd.read_csv(aspect_new, usecols=["video_id"], dtype=str)["video_id"])
    todo = todo + [(v, "stock search list") for v in short_candidates(new_file)
                   if v not in have]

done = set()
if os.path.exists(OUT_FILE):
    done = set(pd.read_csv(OUT_FILE, usecols=["video_id"], dtype=str)["video_id"])
todo = [(v, s) for v, s in todo if v not in done]
print(f"Videos <= 180 s still without aspect ratio: {len(todo):,} "
      f"(= {(len(todo) + 49) // 50:,} requests / quota units)")

# ----------------------------------------------------------------------------
# Step 2: ask YouTube, 50 videos per request
# ----------------------------------------------------------------------------
os.makedirs(OUT_DIR, exist_ok=True)
n_requests = 0
for start in range(0, len(todo), 50):
    block = todo[start:start + 50]
    params = {"part": "player", "id": ",".join(v for v, s in block),
              "maxWidth": 1000, "key": API_KEY}
    # temporary server errors of YouTube (500, 503 "backendError"): wait and
    # try the same request again, at most 5 times
    response = None
    for attempt in range(5):
        try:
            response = requests.get(API, params=params, timeout=30)
        except requests.exceptions.RequestException:
            print("  No connection - waiting 60 s and trying again")
            time.sleep(60)
            continue
        if response.status_code in [500, 503]:
            print(f"  Server error {response.status_code} - waiting 30 s and trying again")
            time.sleep(30)
            continue
        break
    if response is None:
        print("No connection - please start the script again later.")
        break
    data = response.json()
    if response.status_code != 200:
        reason = data["error"]["errors"][0]["reason"]
        print(f"\nError {response.status_code} ({reason}) after {n_requests} requests.")
        print("If the quota is used up: start the script again tomorrow.")
        break

    retrieved = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    found = {}
    for item in data.get("items", []):
        player = item.get("player", {})
        found[item["id"]] = (player.get("embedWidth", ""), player.get("embedHeight", ""))
    rows = []
    for v, source in block:
        width, height = found.get(v, ("", ""))
        rows.append({"video_id": v, "source": source, "retrieved_utc": retrieved,
                     "embed_width": width, "embed_height": height,
                     "returned": v in found})       # False = deleted or private
    pd.DataFrame(rows).to_csv(OUT_FILE, mode="a", index=False,
                              header=not os.path.exists(OUT_FILE), encoding="utf-8")
    n_requests = n_requests + 1
    if n_requests % 200 == 0:
        print(f"{n_requests:,} requests done ({start + len(block):,} of {len(todo):,} videos)")
    time.sleep(0.2)

# ----------------------------------------------------------------------------
# Step 3: overview
# ----------------------------------------------------------------------------
a = pd.read_csv(OUT_FILE)
w = pd.to_numeric(a["embed_width"], errors="coerce")
h = pd.to_numeric(a["embed_height"], errors="coerce")
a["format"] = "unknown"
a.loc[h >= w, "format"] = "vertical or square"
a.loc[h < w, "format"] = "horizontal"
a.loc[a["returned"] == False, "format"] = "not returned"
print(f"\nVideos with aspect data: {len(a):,}")
print(pd.crosstab(a["source"], a["format"], margins=True))
