"""
Review workbook for the exception list (decision (b6), 16 Nov 2026).

Takes the most frequent matched texts from mention_matching.py
(<label>_review.csv, finance-related channels only) and adds, for each text,
the stock it was matched to and three short text examples (the words around
the match), so that the author can decide per entry:
  keep       = real mentions of the stock
  exception  = mostly other meanings -> goes to constituents_data/mention_exceptions.csv

Usage (run from 02_Code, after mention_matching.py):
  python mention_review_prep.py            top 150 entries
Tools: pandas, re, random (fixed seed), loops, functions.
"""

import os
import random
import re
import sys

import pandas as pd

OUT = "mention_data"
LABEL = "keyword_list"   # Shorts of the channels from the first keyword search (5-6 Oct 2026); test runs used "test_old_list"
VIDEOS_FILE = os.path.join("candidate_data", "channel_videos_v5.csv")
LINK_FILE = os.path.join("constituents_data", "sp1500_crsp_link.csv")
TOP = int(sys.argv[1]) if len(sys.argv) > 1 else 150
SEED = 2026

review = pd.read_csv(os.path.join(OUT, LABEL + "_review.csv"), dtype=str).head(TOP)

# entries already decided in earlier review rounds are not shown again
# (decision records: Archive/exception_review_decisions_*.csv)
decided = set()
for f in os.listdir("Archive"):
    if f.startswith("exception_review_decisions_") and f.endswith(".csv"):
        rec = pd.read_csv(os.path.join("Archive", f), dtype=str)
        decided = decided | set(zip(rec["match_type"], rec["matched_text"]))
n_before = len(review)
review = review[[(t, m) not in decided
                 for t, m in zip(review["match_type"], review["matched_text"])]]
print(f"{n_before - len(review)} of the top {n_before} entries were decided earlier; "
      f"{len(review)} new entries to review")
mentions = pd.read_csv(os.path.join(OUT, LABEL + "_mentions.csv"), dtype=str)
channels = set(pd.read_csv(os.path.join(OUT, LABEL + "_review_channels.csv"),
                           dtype=str)["channel_id"])
link = pd.read_csv(LINK_FILE, dtype=str)
company = dict(zip(link["permno"], link["company_name"]))

# Step 1: for every entry, draw up to 3 Shorts (fixed seed) from the review channels
mentions = mentions[mentions["channel_id"].isin(channels)]
random.seed(SEED)
examples = {}                                  # matched_text -> list of video_ids
needed = set()
for i, r in review.iterrows():
    ids = list(mentions.loc[(mentions["match_type"] == r["match_type"]) &
                            (mentions["matched_text"] == r["matched_text"]),
                            "video_id"].unique())
    ids = random.sample(ids, min(3, len(ids)))
    examples[(r["match_type"], r["matched_text"])] = ids
    needed = needed | set(ids)

# Step 2: read the text of these Shorts
texts = {}
cols = ["video_id", "title", "description", "tags"]
for chunk in pd.read_csv(VIDEOS_FILE, usecols=cols, dtype=str, chunksize=100_000):
    chunk = chunk[chunk["video_id"].isin(needed)].fillna("")
    for i, v in chunk.iterrows():
        texts[v["video_id"]] = " | ".join([v["title"], v["description"],
                                           v["tags"].replace("|", ", ")])


def snippet(text, matched, kind):
    """About 60 characters before and after the first occurrence."""
    word = matched if kind != "name" else matched.replace(" ", r"[\s\-]+")
    flags = re.IGNORECASE if kind in ["name", "cashtag", "hashtag"] else 0
    m = re.search(r"(?<![A-Za-z0-9])" + re.escape(word).replace(r"\[\\s\\\-\]\+", r"[\s\-]+")
                  + r"(?![A-Za-z0-9])", text, flags)
    if m is None:
        return text[:120]
    start = max(0, m.start() - 60)
    return ("..." + text[start:m.end() + 60] + "...").replace("\n", " ")


# Step 3: workbook with an empty decision column
rows = []
for i, r in review.iterrows():
    ids = examples[(r["match_type"], r["matched_text"])]
    ex = [snippet(texts.get(v, ""), r["matched_text"], r["match_type"]) for v in ids]
    ex = ex + [""] * (3 - len(ex))
    stocks = "; ".join(company.get(p, p) for p in str(r["permnos"]).split(";"))
    rows.append({"match_type": r["match_type"], "matched_text": r["matched_text"],
                 "stock": stocks, "n_shorts": int(r["n_shorts"]),
                 "n_channels": int(r["n_channels"]),
                 "example_1": ex[0], "example_2": ex[1], "example_3": ex[2],
                 "decision (keep / exception)": "", "note": ""})

# never overwrite an earlier review file (it contains the author's decisions)
round_no = 1
out = os.path.join(OUT, LABEL + "_exception_review.xlsx")
while os.path.exists(out):
    round_no = round_no + 1
    out = os.path.join(OUT, LABEL + f"_exception_review_round{round_no}.xlsx")
pd.DataFrame(rows).to_excel(out, index=False)
print(f"Saved {len(rows)} entries for review: {out}")
