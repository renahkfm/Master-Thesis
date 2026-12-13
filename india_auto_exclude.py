"""
Automatic stage-1 exclusion of clearly Indian-market channels
(decision 22 Nov 2026, codebook section 3).

Rule: a channel is excluded as "exclude: clearly non-US market (automatic)" if
  (1) its self-reported country is India ("IN")  AND
  (2) at least 20 % of its Shorts titles in the analysis period contain a term
      of the Indian stock market (list INDIA_TERMS below).
Short = <= 180 s AND vertical or square (decision 19 Nov 2026).
The list of terms and the 20 % are own conventions. Validation on the channels
coded by hand (22 Nov 2026): the rule would have excluded 2 of 105 channels
coded "go to stage 2" (1.9 %, requirement <= 5 %).

Only channels whose stage 1 is still EMPTY are changed; channels coded by hand
are never overwritten (their flag is only shown in a column).

Usage (run from 02_Code; the coding workbook must be closed in Excel):
  python india_auto_exclude.py              keyword list (writes into the workbook)
  python india_auto_exclude.py stock_search stock search list (only a CSV file)
Tools: pandas, re, openpyxl (to write into the workbook without losing formulas).
"""

import os
import re
import sys

import openpyxl
import pandas as pd

STOCK_SEARCH = "stock_search" in sys.argv[1:]
START = "2024-10-15"
END = "2026-01-01"
MIN_SHARE = 0.20
CATEGORY = "exclude: clearly non-US market (automatic)"
INDIA_TERMS = re.compile(
    r"\bnifty|\bsensex|\bbank ?nifty|\bnse\b|\bbse\b|₹|\brs\.?\s?\d|\bcrore|\blakh|"
    r"\bipo gmp|\bsebi\b|\bzerodha|\bgroww|\bupstox|\btata\b|\breliance\b|\badani\b|\bindia",
    re.IGNORECASE)

if STOCK_SEARCH:
    VIDEOS_FILE = os.path.join("stock_search_data", "new_channel_videos.csv")
    CHANNELS = pd.read_csv(os.path.join("stock_search_data", "new_channels_prefiltered.csv"),
                           usecols=["channel_id", "country_self_reported"], dtype=str)
    OUT_FILE = os.path.join("stock_search_data", "india_auto_stock_search_list.csv")
else:
    VIDEOS_FILE = os.path.join("candidate_data", "channel_videos_v5.csv")
    CHANNELS = pd.read_csv(os.path.join("candidate_data", "channels.csv"),
                           usecols=["channel_id", "country_self_reported"], dtype=str)
    OUT_FILE = os.path.join("coding", "india_auto_keyword_list.csv")
    WORKBOOK = os.path.join("coding", "channel_coding_raw.xlsx")

# Step 1: vertical or square videos (= Shorts)
vertical = set()
for f in [os.path.join("short_aspect", "aspect_ratio.csv"),
          os.path.join("stock_search_data", "new_channel_video_aspect.csv")]:
    if os.path.exists(f):
        a = pd.read_csv(f, dtype=str)
        w = pd.to_numeric(a["embed_width"], errors="coerce")
        h = pd.to_numeric(a["embed_height"], errors="coerce")
        vertical = vertical | set(a.loc[h >= w, "video_id"])

# Step 2: per channel, share of Shorts titles with an Indian-market term
n_shorts = {}
n_india = {}
cols = ["video_id", "channel_id", "published_at_utc", "title"]
for chunk in pd.read_csv(VIDEOS_FILE, usecols=cols, dtype=str, chunksize=100_000):
    chunk = chunk[chunk["video_id"].isin(vertical) &
                  (chunk["published_at_utc"] >= START) & (chunk["published_at_utc"] < END)]
    chunk = chunk.drop_duplicates("video_id")
    for ch, title in zip(chunk["channel_id"], chunk["title"].fillna("")):
        n_shorts[ch] = n_shorts.get(ch, 0) + 1
        if INDIA_TERMS.search(title):
            n_india[ch] = n_india.get(ch, 0) + 1

res = CHANNELS.copy()
res["shorts"] = res["channel_id"].map(n_shorts).fillna(0).astype(int)
res["shorts_india_terms"] = res["channel_id"].map(n_india).fillna(0).astype(int)
res["india_share"] = res["shorts_india_terms"] / res["shorts"].where(res["shorts"] > 0)
res["auto_non_us"] = (res["country_self_reported"] == "IN") & (res["india_share"] >= MIN_SHARE)
res.to_csv(OUT_FILE, index=False, encoding="utf-8-sig")
print(f"Channels flagged by the rule: {res['auto_non_us'].sum():,} of {len(res):,} (saved: {OUT_FILE})")

# Step 3 (keyword list only): write into the coding workbook
if not STOCK_SEARCH:
    flag = dict(zip(res["channel_id"], res["auto_non_us"]))
    wb = openpyxl.load_workbook(WORKBOOK)
    ws = wb["Channels"]
    header = [c.value for c in ws[1]]
    col_s1 = header.index("stage1_result") + 1
    col_note = header.index("stage1_note") + 1
    if "auto_non_us_rule" not in header:
        ws.cell(1, ws.max_column + 1, "auto_non_us_rule")
        header = [c.value for c in ws[1]]
    col_flag = header.index("auto_non_us_rule") + 1
    n_set = 0
    for r in range(2, ws.max_row + 1):
        f = bool(flag.get(ws.cell(r, 1).value, False))
        ws.cell(r, col_flag, "yes" if f else "no")
        if f and ws.cell(r, col_s1).value in (None, ""):      # never overwrite manual coding
            ws.cell(r, col_s1, CATEGORY)
            ws.cell(r, col_note, "automatic rule of 22 Nov 2026 (country IN and >= 20 % India terms)")
            n_set = n_set + 1
    # add the category to the drop-down list of stage1_result
    for dv in ws.data_validations.dataValidation:
        if "go to stage 2" in (dv.formula1 or "") and CATEGORY not in dv.formula1:
            dv.formula1 = dv.formula1[:-1] + "," + CATEGORY + '"'
    wb.save(WORKBOOK)
    print(f"Stage 1 set automatically for {n_set} open channels; manual codes unchanged.")
