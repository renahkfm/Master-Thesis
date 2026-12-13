"""
C3 (codebook section 5): does a channel mention S&P 1500 stocks?

Counts, for every channel of the coding workbook (keyword list = channels from the
first keyword search, 5-6 Oct 2026), how many
of its Shorts in the analysis period (15 Oct 2024 - 31 Dec 2025) mention at
least one S&P 1500 stock according to the automatic matching
(mention_matching.py, file mention_data/keyword_list_mentions.csv).
The threshold of C3 is still open (codebook section 9): this script only
shows how many channels would pass at different thresholds, it decides nothing.

Usage (run from 02_Code, after "python mention_matching.py all"):
  python c3_check.py
Output: coding/c3_keyword_list.csv (one row per channel)
Tools: pandas, functions, loops.
"""

import os
import sys

import pandas as pd

VIDEOS_FILE = os.path.join("candidate_data", "channel_videos_v5.csv")
MENTIONS_FILE = os.path.join("mention_data", "keyword_list_mentions.csv")
CODING_FILE = os.path.join("coding", "channel_coding_raw.xlsx")
OUT_FILE = os.path.join("coding", "c3_keyword_list.csv")

# option "stock_search": same check for the channels of the stock search list
# (python c3_check.py stock_search); these channels are not yet in a coding
# workbook, so the channel list comes from new_channels_prefiltered.csv
STOCK_SEARCH = "stock_search" in sys.argv[1:]
if STOCK_SEARCH:
    VIDEOS_FILE = os.path.join("stock_search_data", "new_channel_videos.csv")
    MENTIONS_FILE = os.path.join("mention_data", "stock_search_list_mentions.csv")
    OUT_FILE = os.path.join("stock_search_data", "c3_stock_search_list.csv")
START = "2024-10-15"
END = "2026-01-01"

# ----------------------------------------------------------------------------
# Only vertical or square videos are Shorts (decision 19 Nov 2026; YouTube
# Help). Aspect ratio from short_aspect_ratio.py / new_channel_uploads.py.
# Videos without aspect data are not counted.
# ----------------------------------------------------------------------------
def vertical_video_ids():
    files = [os.path.join("short_aspect", "aspect_ratio.csv"),
             os.path.join("stock_search_data", "new_channel_video_aspect.csv")]
    ids = set()
    for f in files:
        if os.path.exists(f):
            a = pd.read_csv(f, dtype=str)
            w = pd.to_numeric(a["embed_width"], errors="coerce")
            h = pd.to_numeric(a["embed_height"], errors="coerce")
            ids = ids | set(a.loc[h >= w, "video_id"])
    return ids


VERTICAL = vertical_video_ids()

# Step 1: number of Shorts per channel in the analysis period
counts = {}
cols = ["video_id", "channel_id", "published_at_utc", "duration_seconds", "is_short_le_180s"]
for chunk in pd.read_csv(VIDEOS_FILE, usecols=cols, dtype=str, chunksize=100_000):
    chunk = chunk[(chunk["is_short_le_180s"] == "True") &
                  (pd.to_numeric(chunk["duration_seconds"]) > 0) &
                  (chunk["published_at_utc"] >= START) &
                  (chunk["published_at_utc"] < END) &
                  chunk["video_id"].isin(VERTICAL)].drop_duplicates("video_id")   # Shorts only
    for ch, n in chunk["channel_id"].value_counts().items():
        counts[ch] = counts.get(ch, 0) + n
shorts = pd.DataFrame({"channel_id": list(counts.keys()),
                       "shorts_in_period": list(counts.values())})

# Step 2: Shorts with >= 1 mention and number of different stocks, per channel
m = pd.read_csv(MENTIONS_FILE, dtype=str)
per_channel = m.groupby("channel_id").agg(
    shorts_with_mention=("video_id", "nunique"),
    different_stocks=("permno", "nunique")).reset_index()

# Step 3: channels of the coding workbook (with the stage-1 result so far)
if STOCK_SEARCH:
    # only channels whose uploads have been collected so far
    collected = set(pd.read_csv(os.path.join("stock_search_data", "new_channel_shorts.csv"),
                                usecols=["channel_id"], dtype=str)["channel_id"])
    coding = pd.read_csv(os.path.join("stock_search_data", "new_channels_prefiltered.csv"),
                         usecols=["channel_id", "channel_name", "subscribers"], dtype=str)
    coding = coding[coding["channel_id"].isin(collected)].copy()
    coding["subscribers"] = pd.to_numeric(coding["subscribers"], errors="coerce")
    coding["stage1_result"] = None                    # not coded yet
else:
    coding = pd.read_excel(CODING_FILE, sheet_name="Channels",
                           usecols=["channel_id", "channel_name", "subscribers", "stage1_result"])
c3 = (coding.merge(shorts, on="channel_id", how="left")
            .merge(per_channel, on="channel_id", how="left")
            .fillna({"shorts_in_period": 0, "shorts_with_mention": 0, "different_stocks": 0}))
c3["share_with_mention"] = c3["shorts_with_mention"] / c3["shorts_in_period"].where(
    c3["shorts_in_period"] > 0)
c3.to_csv(OUT_FILE, index=False, encoding="utf-8-sig")

# Step 4: how many channels would pass C3 at different thresholds?
print(f"Channels in the coding workbook: {len(c3):,}")
print("Pass C3 if the channel has at least ... Shorts with an S&P 1500 mention:")
for k in [1, 3, 5, 10]:
    ok = c3["shorts_with_mention"] >= k
    print(f"  >= {k:>2}: {ok.sum():>5,} channels | of these, stage 1 still open: "
          f"{(ok & c3['stage1_result'].isna()).sum():,}")
print("Pass C3 if at least ... % of the channel's Shorts mention an S&P 1500 stock:")
for s in [0.05, 0.10, 0.25]:
    ok = c3["share_with_mention"] >= s
    print(f"  >= {int(s * 100):>2} %: {ok.sum():>5,} channels")
# >= 10 Shorts in the analysis period (codebook section 2) and concentration:
# how many channels (sorted by mentions) cover 50 / 80 / 90 / 95 % of all
# Shorts with a mention?
print(f"\nChannels with >= 10 Shorts (vertical) in the period: "
      f"{(c3['shorts_in_period'] >= 10).sum():,}")
ok = c3[(c3["shorts_in_period"] >= 10) & (c3["shorts_with_mention"] >= 1)]
ok = ok.sort_values("shorts_with_mention", ascending=False)
print(f"Channels with >= 10 Shorts AND passing C3: {len(ok):,}")
cum = ok["shorts_with_mention"].cumsum() / ok["shorts_with_mention"].sum()
for q in [0.5, 0.8, 0.9, 0.95]:
    print(f"  {int(q * 100)} % of the Shorts with a mention come from "
          f"{(cum < q).sum() + 1:,} channels")
print("\nValidation with the coding so far (stage 1):")
print(pd.crosstab(c3["stage1_result"].fillna("open"), c3["shorts_with_mention"] >= 1,
                  colnames=["C3 (>= 1)"]))
print(f"\nSaved: {OUT_FILE}")
