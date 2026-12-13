"""
Self-consistency recode of the channel coding: draw the sample (6 Dec 2026)

Why
  All channels were coded by the author alone. To check whether the coding is
  stable over time, a random sample of channels is coded a second time without
  looking at the first decisions (codebook section 7; supervisor, 25 Nov 2026).

Design (decided by the author on 6 Dec 2026): stratified random sample
  stratum "included": channels coded "go to stage 2" (the final channels)
  stratum "excluded": channels coded with one of the exclusion categories
  25 channels are drawn at random from each stratum (seed fixed below).
  Population: the 1,312 channels that passed C3 (pass or check (truncated));
  the 2 channels excluded by the automatic India rule are left out, because
  they were never coded by hand.
  Results are reported per stratum (share of identical decisions), because
  included channels are deliberately over-represented in the sample.

Output
  coding/self_consistency_recode.xlsx  sheet "recode": the 50 channels in a
      random order, WITHOUT the first decision and WITHOUT the stratum,
      column "recode" with a drop-down list of the categories
  coding/self_consistency_key.csv      first decision and stratum per channel
      -> do NOT open before the recode is finished
  Neither file is overwritten if it already exists.

Usage:  python3 self_consistency_sample.py     (run from 02_Code)
Tools:  pandas, openpyxl, random (course).
"""

import os
import random

import pandas as pd
from openpyxl import Workbook
from openpyxl.worksheet.datavalidation import DataValidation

SEED = 20261206
N_PER_STRATUM = 25
OUT_XLSX = os.path.join("coding", "self_consistency_recode.xlsx")
OUT_KEY = os.path.join("coding", "self_consistency_key.csv")

# never overwrite an existing sample (the draw must happen only once)
if os.path.exists(OUT_XLSX) or os.path.exists(OUT_KEY):
    raise SystemExit("Sample files already exist - nothing was changed.")

# ----------------------------------------------------------------------------
# Step 1: population and strata
# ----------------------------------------------------------------------------
channels = pd.read_excel(os.path.join("coding", "channel_coding_raw.xlsx"), sheet_name="Channels")
pop = channels[channels["c3_result"].isin(["pass", "check (truncated)"])]
pop = pop[pop["stage1_result"] != "exclude: clearly non-US market (automatic)"]

included = pop[pop["stage1_result"] == "go to stage 2"]
excluded = pop[pop["stage1_result"] != "go to stage 2"]
print(f"Population: {len(pop)} channels (included {len(included)}, excluded {len(excluded)})")

# ----------------------------------------------------------------------------
# Step 2: random draw within each stratum (fixed seed -> reproducible)
# ----------------------------------------------------------------------------
# sort by channel_id first, so that the draw does not depend on the row order
inc_ids = sorted(included["channel_id"])
exc_ids = sorted(excluded["channel_id"])
random.seed(SEED)
sample_inc = random.sample(inc_ids, N_PER_STRATUM)
sample_exc = random.sample(exc_ids, N_PER_STRATUM)

# mix both strata in one random order, so that the coder cannot tell them apart
sample_ids = sample_inc + sample_exc
random.shuffle(sample_ids)

sample = pop.set_index("channel_id").loc[sample_ids].reset_index()
sample["order"] = range(1, len(sample) + 1)
sample["stratum"] = ["included" if cid in sample_inc else "excluded" for cid in sample["channel_id"]]

# ----------------------------------------------------------------------------
# Step 3: key file (first decision) and recode workbook (without it)
# ----------------------------------------------------------------------------
key = sample[["order", "channel_id", "channel_name", "stratum", "stage1_result"]]
key = key.rename(columns={"stage1_result": "first_decision"})
key.to_csv(OUT_KEY, index=False)

categories = ["go to stage 2",
              "exclude: clearly non-US market",
              "exclude: off-topic",
              "exclude: general finance tips",
              "exclude: not English",
              "exclude: institution"]

wb = Workbook()
ws = wb.active
ws.title = "recode"
ws.append(["order", "channel_id", "channel_name", "channel_url", "recode", "note"])
for i, row in sample.iterrows():
    ws.append([row["order"], row["channel_id"], row["channel_name"], row["channel_url"], None, None])

# drop-down list in column E (recode) with the categories of the codebook
dv = DataValidation(type="list", formula1='"' + ",".join(categories) + '"', allow_blank=True)
ws.add_data_validation(dv)
dv.add(f"E2:E{len(sample) + 1}")

# column widths so that the sheet is readable
for col, width in zip("ABCDEF", [7, 28, 35, 50, 34, 40]):
    ws.column_dimensions[col].width = width
ws.freeze_panes = "A2"

rules = wb.create_sheet("rules")
rules.append(["rule"])
rules.append(["Code every channel again with the stage-1 categories of the codebook (sheet Rules of channel_coding_raw.xlsx is NOT to be opened)."])
rules.append(["Use the same information as the first time: channel name, channel description, and the titles and videos of its Shorts from the analysis period (15 Oct 2024 - 31 Dec 2025), not the newest uploads."])
rules.append(["Do not open channel_coding_raw.xlsx or self_consistency_key.csv before all 50 channels are coded."])
rules.append(["Unclear cases: decide, and write the reason in 'note'."])
wb.save(OUT_XLSX)

print(f"Saved: {OUT_XLSX} ({len(sample)} channels) and {OUT_KEY}")
print(f"Seed {SEED}; {N_PER_STRATUM} per stratum")
