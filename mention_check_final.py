"""
Hand check of the automatic stock mentions on the FINAL sample
(point 15 of the to-do list; replaces the pilot version mention_check_sample.py)

Design (decided by the author 26 Nov 2026; sample sizes decided 15 Nov 2026):
  Population: all Shorts (0 s < duration <= 180 s, vertical or square,
              15 Oct 2024 - 31 Dec 2025) of the 207 final channels
              (coding/final_channels_keyword_list.csv)
  Sample:     100 Shorts WITH an automatic mention    (group "matched")
              300 Shorts WITHOUT an automatic mention (group "not matched")
              fixed seed -> the same sample every run
  Part 1 - TEXT CHECK (all 400 Shorts): the coder reads title, description
              and tags and writes down every stock named there.
              -> precision of the matching (matched group) and stocks missed
                 in the text (not-matched group)
  Part 2 - VIDEO CHECK (200 Shorts: all 100 matched + a random 100 of the
              300 not matched, drawn before coding): the coder watches the
              Short and writes down every stock mentioned (speech, screen,
              text), where it is mentioned and the direction (buy/sell/none).
              -> how often stocks are mentioned ONLY in the spoken audio or
                 on screen, which the text-based matching cannot find

Blinding: in both parts the groups are mixed in random order and the
workbook does NOT show which Shorts have an automatic mention. The answer
key is a separate file that must not be opened before coding is finished.

Usage:  python mention_check_final.py          final draw (run AFTER the
                                               re-collection of the truncated
                                               channels and the new matching run)
        python mention_check_final.py test     test run, writes *_TEST files
Output: coding/mention_check_final.xlsx       workbook (sheets text_check,
                                               video_check, rules)
        coding/mention_check_final_key.csv    automatic result per Short
Existing output files are never overwritten.

Tools: pandas (read_csv in chunks, sample with random_state, merge, to_excel),
re (removing characters that Excel cannot store), sys.argv (course).
"""

import os
import re
import sys

import pandas as pd

TEST = "test" in sys.argv
SUFFIX = "_TEST" if TEST else ""
OUT_XLSX = os.path.join("coding", f"mention_check_final{SUFFIX}.xlsx")
OUT_KEY = os.path.join("coding", f"mention_check_final_key{SUFFIX}.csv")
if os.path.exists(OUT_XLSX) or os.path.exists(OUT_KEY):
    raise SystemExit(f"{OUT_XLSX} or {OUT_KEY} already exists - not overwritten.")

FINAL_FILE = os.path.join("coding", "final_channels_keyword_list.csv")
MENTIONS_FILE = os.path.join("mention_data", "keyword_list_mentions.csv")
VIDEO_FILES = [os.path.join("candidate_data", "channel_videos_v5.csv"),
               os.path.join("candidate_data", "truncated_recollected_videos.csv")]
ASPECT_FILES = [os.path.join("short_aspect", "aspect_ratio.csv"),
                os.path.join("candidate_data", "truncated_recollected_aspect.csv")]
SEED = 20261126
N_MATCHED = 100
N_NOT_MATCHED = 300
N_VIDEO_NOT_MATCHED = 100
START = "2024-10-15"
END = "2026-01-01"        # first day after the analysis period

# ----------------------------------------------------------------------------
# Step 1: population = Shorts of the final channels
# ----------------------------------------------------------------------------
final_channels = set(pd.read_csv(FINAL_FILE, dtype=str)["channel_id"])

# vertical or square videos (height >= width), same rule as mention_matching.py
vertical_ids = set()
for f in ASPECT_FILES:
    if os.path.exists(f):
        a = pd.read_csv(f, dtype=str)
        w = pd.to_numeric(a["embed_width"], errors="coerce")
        h = pd.to_numeric(a["embed_height"], errors="coerce")
        vertical_ids = vertical_ids | set(a.loc[h >= w, "video_id"])

cols = ["video_id", "channel_id", "published_at_utc", "duration_seconds",
        "is_short_le_180s", "title", "description", "tags"]
parts = []
for f in VIDEO_FILES:
    if not os.path.exists(f):
        print(f"(not found, skipped: {f})")
        continue
    for chunk in pd.read_csv(f, usecols=cols, dtype=str, chunksize=100_000):
        chunk = chunk[(chunk["is_short_le_180s"] == "True")
                      & (pd.to_numeric(chunk["duration_seconds"]) > 0)
                      & (chunk["published_at_utc"] >= START)
                      & (chunk["published_at_utc"] < END)
                      & (chunk["channel_id"].isin(final_channels))
                      & (chunk["video_id"].isin(vertical_ids))]
        parts.append(chunk)
pop = pd.concat(parts).drop_duplicates("video_id")

# mentions of the keyword list plus the re-collected truncated channels
mentions = pd.concat([pd.read_csv(MENTIONS_FILE, dtype=str),
                      pd.read_csv(os.path.join("mention_data", "truncated_recollected_mentions.csv"), dtype=str)])
mentions = mentions.drop_duplicates(["video_id", "permno"])
matched_ids = set(mentions["video_id"])
pop["matched"] = pop["video_id"].isin(matched_ids)
print(f"Population: {len(pop):,} Shorts in {pop['channel_id'].nunique()} channels; "
      f"with automatic mention: {pop['matched'].sum():,}")

# ----------------------------------------------------------------------------
# Step 2: random samples (fixed seed)
# ----------------------------------------------------------------------------
s_matched = pop[pop["matched"]].sample(n=N_MATCHED, random_state=SEED)
s_not = pop[~pop["matched"]].sample(n=N_NOT_MATCHED, random_state=SEED)
# random 100 of the 300 not-matched Shorts also go to the video check
video_not = s_not.sample(n=N_VIDEO_NOT_MATCHED, random_state=SEED)

sample = pd.concat([s_matched, s_not])
sample["in_video_check"] = (sample["matched"] |
                            sample["video_id"].isin(video_not["video_id"]))

# ----------------------------------------------------------------------------
# Step 3: workbook (without the automatic result) and answer key
# ----------------------------------------------------------------------------
def clean(text):
    """Remove control characters that Excel cannot store (they would stop to_excel)."""
    if pd.isna(text):
        return ""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(text))


# Part 1: all 400 Shorts in random order
text_part = sample.sample(frac=1, random_state=SEED).reset_index(drop=True)
text_sheet = pd.DataFrame({
    "order": range(1, len(text_part) + 1),
    "video_id": text_part["video_id"],
    "title": [clean(t) for t in text_part["title"]],
    "description": [clean(t) for t in text_part["description"]],
    "tags": [clean(t).replace("|", ", ") for t in text_part["tags"]],
    "stocks_in_text": "",        # tickers separated by ";" or "none"
    "note": ""})

# Part 2: the 200 Shorts of the video check, in a different random order
video_part = sample[sample["in_video_check"]].sample(frac=1, random_state=SEED + 1)
video_part = video_part.reset_index(drop=True)
video_sheet = pd.DataFrame({
    "order": range(1, len(video_part) + 1),
    "video_id": video_part["video_id"],
    "url": "https://www.youtube.com/shorts/" + video_part["video_id"],
    "available": "",             # yes / no
    "stocks_mentioned": "",      # tickers separated by ";" or "none"
    "where": "",                 # e.g. NVDA:speech+text;TSLA:screen
    "direction": "",             # e.g. NVDA:buy;TSLA:none
    "note": ""})

rules = pd.DataFrame({"rule": [
    "GENERAL: Code Part 1 (sheet text_check) completely first, then Part 2 (sheet video_check). Do not open the answer key (mention_check_final_key.csv) before both parts are finished.",
    "Which stocks count: every company whose stock is listed in the US and that is discussed in the Short (not a product used in passing, e.g. someone holding an iPhone). Do not count ETFs, indices (S&P 500, Nasdaq index), crypto or currencies. Write tickers separated by ';' (e.g. NVDA;TSLA); write the company name if you do not know the ticker; write 'none' if no stock is mentioned.",
    "PART 1 - text_check: read only title, description and tags (do not open the video). stocks_in_text = every stock named there, including stocks named only in links or standard text at the end of the description; mark such cases in 'note' (e.g. 'AAPL only in app link').",
    "PART 2 - video_check: open the url and watch the whole Short. available: yes / no (deleted or private -> leave the rest empty).",
    "stocks_mentioned: every stock mentioned anywhere in the Short (spoken, shown on screen, or in title/description).",
    "where: for each stock: speech / screen / text (several allowed, joined with '+'), e.g. NVDA:speech+text;TSLA:screen.",
    "direction: for each stock: buy (positive view or recommends buying), sell (negative view or recommends selling), none (no clear direction, e.g. pure news).",
    "Unclear cases: decide, and write the reason in 'note'."]})

with pd.ExcelWriter(OUT_XLSX) as writer:
    text_sheet.to_excel(writer, sheet_name="text_check", index=False)
    video_sheet.to_excel(writer, sheet_name="video_check", index=False)
    rules.to_excel(writer, sheet_name="rules", index=False)

# automatic result per Short: matched tickers, e.g. "NVDA;TSLA"
# name matches have no ticker in the mentions file -> ticker of the stock
# universe (sp1500_crsp_link.csv) via the PERMNO
link = pd.read_csv(os.path.join("constituents_data", "sp1500_crsp_link.csv"),
                   dtype=str, encoding="utf-8-sig")
permno_to_ticker = dict(zip(link["permno"], link["ticker"]))
# the link file has no ticker for most stocks -> take the ticker from the
# ticker/cashtag matches of the same stock in the mentions file
with_ticker = mentions[mentions["ticker"].notna()]
for i, row in with_ticker.iterrows():
    if pd.isna(permno_to_ticker.get(row["permno"])):
        permno_to_ticker[row["permno"]] = row["ticker"]
labels = []
for i, row in mentions.iterrows():
    if pd.notna(row["ticker"]):
        labels.append(row["ticker"])
    else:
        ticker = permno_to_ticker.get(row["permno"])
        if pd.isna(ticker):                  # no ticker in the link file either
            ticker = "PERMNO " + str(row["permno"])
        labels.append(ticker)
mentions["label"] = labels
auto = mentions.groupby("video_id")["label"].apply(lambda t: ";".join(sorted(set(t))))
auto = auto.reset_index().rename(columns={"label": "auto_tickers"})
key = sample[["video_id", "channel_id", "published_at_utc", "matched", "in_video_check"]]
key = key.merge(auto, on="video_id", how="left")
key.to_csv(OUT_KEY, index=False)
print(f"Saved: {OUT_XLSX} (text_check {len(text_sheet)}, video_check {len(video_sheet)}) "
      f"and {OUT_KEY}")
