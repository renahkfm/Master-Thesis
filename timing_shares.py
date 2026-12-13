"""
Timing of Shorts: which share is reassigned to the next trading day?
(answer to supervisor feedback, point 7, Assignment 3)

What this script does
  Step 1  Reads the Short x stock mentions of the pilot (pilot_short_mentions.csv)
          and the trading days of the pilot panel (pilot_panel.csv)
  Step 2  Converts the publication time from UTC to New York time
          (same summer/winter time rule as in pilot_panel.py)
  Step 3  Puts every Short into exactly one timing category:
            a) trading day, before 9:30 (pre-market)      -> same trading day
            b) trading day, 9:30 to 15:59 (market open)   -> same trading day
            c) trading day, 16:00 or later (after close)  -> next trading day
            d) Saturday or Sunday                         -> next trading day
            e) weekday that is not a trading day (holiday) -> next trading day
  Step 4  Prints the number and share of Shorts per category and saves a table

PILOT ONLY: Shorts of all 1,697 processed channels, cashtag mentions only
(same limitations as pilot_panel.py).

Usage:  python timing_shares.py      (run from 02_Code)
Output: panel_data/timing_shares.csv

Tools: pandas, loops, if/else (course). pd.Timedelta (subtracting hours) is
not from the courses; it is explained in pilot_panel.py and below.
"""

import os

import pandas as pd

MENTIONS_FILE = os.path.join("panel_data", "pilot_short_mentions.csv")
PANEL_FILE = os.path.join("panel_data", "pilot_panel.csv")
OUT_FILE = os.path.join("panel_data", "timing_shares.csv")

# ----------------------------------------------------------------------------
# Step 1: read the data
# ----------------------------------------------------------------------------
mentions = pd.read_csv(MENTIONS_FILE)

# One Short can mention several stocks -> one row per Short is enough here,
# because the timing is a property of the Short, not of the stock.
shorts = mentions.drop_duplicates("video_id")[["video_id", "published_at_utc"]]
print(f"Shorts with at least one stock mention: {len(shorts):,}")

# all trading days of the analysis period (dates that appear in the panel)
panel_dates = pd.read_csv(PANEL_FILE, usecols=["date"])
trading_days = set(panel_dates["date"].unique())
print(f"Trading days in the panel: {len(trading_days)}")

# ----------------------------------------------------------------------------
# Step 2: UTC -> New York time
# ----------------------------------------------------------------------------
# New York is UTC-4 in summer time and UTC-5 in winter time.
# US summer time: until 3 Nov 2024 06:00 UTC, from 9 Mar 2025 07:00 UTC
# until 2 Nov 2025 06:00 UTC (same rule as in pilot_panel.py).
def new_york_time(published_utc):
    if published_utc < "2024-11-03T06:00:00Z":
        hours = 4
    elif published_utc < "2025-03-09T07:00:00Z":
        hours = 5
    elif published_utc < "2025-11-02T06:00:00Z":
        hours = 4
    else:
        hours = 5
    # pd.Timedelta = a length of time; here: subtract 4 or 5 hours
    return pd.to_datetime(published_utc) - pd.Timedelta(hours=hours)

# ----------------------------------------------------------------------------
# Step 3: one timing category per Short
# ----------------------------------------------------------------------------
def timing_category(ny_time):
    day = ny_time.strftime("%Y-%m-%d")
    weekday = ny_time.weekday()                # Monday = 0, ..., Sunday = 6
    minutes = ny_time.hour * 60 + ny_time.minute   # minutes since midnight

    if weekday >= 5:
        return "d) weekend"
    if day not in trading_days:
        return "e) holiday (weekday without trading)"
    if minutes < 9 * 60 + 30:
        return "a) trading day, before 9:30"
    if minutes < 16 * 60:
        return "b) trading day, 9:30-15:59"
    return "c) trading day, 16:00 or later"

categories = []
for i, row in shorts.iterrows():
    ny = new_york_time(row["published_at_utc"])
    categories.append(timing_category(ny))
shorts["category"] = categories

# ----------------------------------------------------------------------------
# Step 4: counts and shares
# ----------------------------------------------------------------------------
table = shorts["category"].value_counts().sort_index().reset_index()
table.columns = ["category", "n_shorts"]
table["share_percent"] = (100 * table["n_shorts"] / table["n_shorts"].sum()).round(1)

# which categories are moved to the next trading day?
moved = []
for c in table["category"]:
    if c.startswith("a)") or c.startswith("b)"):
        moved.append("no")
    else:
        moved.append("yes")
table["next_trading_day"] = moved

print("\nTiming of Shorts (New York time):")
print(table.to_string(index=False))

share_moved = table[table["next_trading_day"] == "yes"]["n_shorts"].sum() / table["n_shorts"].sum()
print(f"\nShare reassigned to the next trading day: {100 * share_moved:.1f} %")

table.to_csv(OUT_FILE, index=False)
print(f"Saved: {OUT_FILE}")
