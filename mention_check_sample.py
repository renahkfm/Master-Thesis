"""
Hand check of the automatic stock mentions (supervisor feedback, point 4;
protocol, stock-mention definition (f))

Question: how many stock mentions does the automatic matching miss, because
it only reads title, description and tags (not what is said or shown in the
video)? And how many automatic matches are wrong?

What this script does
  Step 1  Population (PILOT): all Shorts in the analysis period
          (15 Oct 2024 - 31 Dec 2025) of the 121 channels that have at least
          one automatic cashtag match in the pilot (pilot_short_mentions.csv)
  Step 2  Two random samples with a fixed seed (same result every run):
            100 Shorts WITH an automatic match    -> precision (are the matches right?)
            100 Shorts WITHOUT an automatic match -> recall (how many are missed?)
          Without this split, a purely random sample of 200 would contain only
          about 9 Shorts with a match (1,984 of 42,433 = 4.7 %).
  Step 3  Writes an Excel workbook for the hand check. The two samples are
          mixed in random order and the workbook does NOT show which Shorts
          have an automatic match (so the coder is not influenced).
          The answer key is saved in a separate file.

Usage:  python mention_check_sample.py      (run from 02_Code)
Output: coding/mention_check.xlsx       workbook for the coder
        coding/mention_check_key.csv    automatic result per Short (do not open while coding)

Tools: pandas (read_csv in chunks, sample with random_state, merge, to_excel).
"""

import os

import pandas as pd

VIDEO_FILE = os.path.join("candidate_data", "channel_videos_v5.csv")
MENTIONS_FILE = os.path.join("panel_data", "pilot_short_mentions.csv")
OUT_XLSX = os.path.join("coding", "mention_check.xlsx")
OUT_KEY = os.path.join("coding", "mention_check_key.csv")
SEED = 20261112            # fixed seed -> the same sample every time
N_PER_GROUP = 100

# ----------------------------------------------------------------------------
# Step 1: population
# ----------------------------------------------------------------------------
mentions = pd.read_csv(MENTIONS_FILE)
channels = set(mentions["channel_id"])
matched_ids = set(mentions["video_id"])

# automatic result per Short: list of matched tickers, e.g. "NVDA;TSLA"
auto = mentions.groupby("video_id")["ticker"].apply(lambda t: ";".join(sorted(set(t))))
auto = auto.reset_index().rename(columns={"ticker": "auto_tickers"})

parts = []
cols = ["video_id", "channel_id", "published_at_utc", "is_short_le_180s"]
for chunk in pd.read_csv(VIDEO_FILE, usecols=cols, chunksize=200000):
    chunk = chunk[(chunk["is_short_le_180s"] == True)
                  & (chunk["published_at_utc"] >= "2024-10-15")
                  & (chunk["published_at_utc"] < "2026-01-01")
                  & (chunk["channel_id"].isin(channels))]
    parts.append(chunk)
pop = pd.concat(parts).drop_duplicates("video_id")
pop["auto_match"] = pop["video_id"].isin(matched_ids)
print(f"Population: {len(pop):,} Shorts in {pop['channel_id'].nunique()} channels; "
      f"with automatic match: {pop['auto_match'].sum():,}")

# ----------------------------------------------------------------------------
# Step 2: two random samples
# ----------------------------------------------------------------------------
with_match = pop[pop["auto_match"] == True].sample(n=N_PER_GROUP, random_state=SEED)
without_match = pop[pop["auto_match"] == False].sample(n=N_PER_GROUP, random_state=SEED)
sample = pd.concat([with_match, without_match])

# mix both groups in a random order, then number the rows 1 ... 200
sample = sample.sample(frac=1, random_state=SEED).reset_index(drop=True)
sample["order"] = range(1, len(sample) + 1)

# ----------------------------------------------------------------------------
# Step 3: workbook (without the automatic result) and answer key
# ----------------------------------------------------------------------------
sheet = pd.DataFrame({
    "order": sample["order"],
    "video_id": sample["video_id"],
    "url": "https://www.youtube.com/shorts/" + sample["video_id"],
    "available": "",            # yes / no
    "stocks_mentioned": "",     # all US-listed stocks mentioned anywhere (speech, screen, text), tickers separated by ";"
    "where": "",                # for each stock: speech / screen / text, e.g. "NVDA:speech;TSLA:screen"
    "direction": "",            # for each stock: buy / sell / none, e.g. "NVDA:buy;TSLA:none"
    "note": ""})

rules = pd.DataFrame({"rule": [
    "Watch each Short in the given order (column order). Open it with the url.",
    "available: yes / no. If no (deleted, private): leave the other fields empty.",
    "stocks_mentioned: every US-listed company whose stock is mentioned in the Short - spoken, shown on screen, or in title/description - as tickers separated by ';' (e.g. NVDA;TSLA). Write the company name if you do not know the ticker. Write 'none' if no stock is mentioned.",
    "Count a stock only if the company/stock itself is discussed (not a product used in passing, e.g. a person using an iPhone).",
    "Do not count ETFs, indices or crypto.",
    "where: for each stock, where it is mentioned: speech / screen / text (several allowed, e.g. NVDA:speech+text).",
    "direction: for each stock, buy (positive / recommends buying), sell (negative / recommends selling) or none (no clear direction).",
    "Do not look at the answer key (mention_check_key.csv) before all 200 Shorts are coded."]})

with pd.ExcelWriter(OUT_XLSX) as writer:
    sheet.to_excel(writer, sheet_name="check", index=False)
    rules.to_excel(writer, sheet_name="rules", index=False)

key = sample[["order", "video_id", "channel_id", "published_at_utc", "auto_match"]]
key = key.merge(auto, on="video_id", how="left")
key.to_csv(OUT_KEY, index=False)
print(f"Saved: {OUT_XLSX} ({len(sheet)} Shorts) and {OUT_KEY}")
