"""
Final sample check (keyword list): points 12-14 of the to-do list (26 Nov 2026)

What this script does
  Step 1  Fixes the final channel list: channels coded "go to stage 2"
          (= included since codebook v1.7) that also pass C3
          -> coding/final_channels_keyword_list.csv
  Step 2  Keeps only the stock mentions of these channels, and only Shorts
          (<= 180 s AND vertical or square, analysis period)
  Step 3  Assigns every Short to a trading day (same rule as pilot_panel.py:
          published at or after 16:00 New York time -> next trading day;
          weekends and holidays -> next trading day)
  Step 4  Counts the Shorts per stock-day and prints the distribution
          (how many stock-days have exactly 1, 2, 3-5, > 5 Shorts)

IMPORTANT: this script only COUNTS mentions. It does not read any volume or
return outcome, so the choice of the main treatment measure (indicator) is
made before looking at the final results (protocol, decision log 25 Nov 2026).

Usage:  python final_sample_check.py      (run from 02_Code)
Tools:  pandas, loops, dictionaries, functions (course). pd.Timedelta is
        explained where it is used (as in pilot_panel.py).
"""

import os

import pandas as pd

START = "2024-10-15"
END = "2025-12-31"

# ----------------------------------------------------------------------------
# Step 1: final channel list
# ----------------------------------------------------------------------------
channels = pd.read_excel(os.path.join("coding", "channel_coding_raw.xlsx"), sheet_name="Channels")

# "go to stage 2" = included (codebook v1.7, single-step coding)
included = channels[channels["stage1_result"] == "go to stage 2"]
print(f"Channels coded 'go to stage 2': {len(included)}")

# C3: at least one Short with an S&P 1500 mention (or truncated -> to check)
print("  of which by C3 result:")
print(included["c3_result"].value_counts().to_string())
final = included[included["c3_result"].isin(["pass", "check (truncated)"])]

cols_keep = ["channel_id", "channel_name", "subscribers", "uploads_truncated",
             "c3_result", "c3_shorts_with_mention", "shorts_vertical_or_square_in_period"]
final = final[cols_keep]
final.to_csv(os.path.join("coding", "final_channels_keyword_list.csv"), index=False)
print(f"\nFinal channel list saved: {len(final)} channels")
print(f"  of which with a truncated upload list (re-collection needed): "
      f"{(final['uploads_truncated'] == 'yes').sum()}")

# ----------------------------------------------------------------------------
# Step 2: mentions of the final channels, Shorts only
# ----------------------------------------------------------------------------
# mentions of the keyword list plus the re-collected truncated channels
# (recollect_truncated.py, 27 Nov 2026); a Short found in both files is kept once
parts = []
for f in ["keyword_list_mentions.csv", "truncated_recollected_mentions.csv"]:
    parts.append(pd.read_csv(os.path.join("mention_data", f), dtype={"permno": int}))
mentions = pd.concat(parts).drop_duplicates(["video_id", "permno"])

# vertical or square videos (same rule as mention_matching.py: height >= width)
aspect = pd.concat([pd.read_csv(os.path.join("short_aspect", "aspect_ratio.csv"), dtype=str),
                    pd.read_csv(os.path.join("candidate_data", "truncated_recollected_aspect.csv"), dtype=str)])
width = pd.to_numeric(aspect["embed_width"], errors="coerce")
height = pd.to_numeric(aspect["embed_height"], errors="coerce")
vertical_ids = set(aspect.loc[height >= width, "video_id"])

n_all = len(mentions)
mentions = mentions[mentions["channel_id"].isin(final["channel_id"])]
n_final = len(mentions)
mentions = mentions[mentions["video_id"].isin(vertical_ids)]
mentions = mentions[(mentions["published_at_utc"] >= START) &
                    (mentions["published_at_utc"] < "2026-01-01")]
print(f"\nShort x stock mentions: all channels {n_all:,}; final channels {n_final:,}; "
      f"after Short definition and period {len(mentions):,}")
print(f"Shorts with >= 1 mention: {mentions['video_id'].nunique():,}")
print(f"Channels with >= 1 mention: {mentions['channel_id'].nunique():,} of {len(final)}")
print(f"Stocks mentioned at least once: {mentions['permno'].nunique():,} of 1,506")

# ----------------------------------------------------------------------------
# Step 3: trading day of each Short (rule copied from pilot_panel.py)
# ----------------------------------------------------------------------------
# trading days = dates in the CRSP history file (only the date column is read)
dates = pd.read_csv(os.path.join("panel_data", "crsp_history.csv"), usecols=["date"])
trading_days = sorted(dates[(dates["date"] >= START) & (dates["date"] <= END)]["date"].unique())
print(f"\nTrading days: {len(trading_days)} ({trading_days[0]} to {trading_days[-1]})")

# for every calendar day: the first trading day on or after that day
next_trading_day = {}
all_days = pd.date_range("2024-10-01", "2026-01-10").strftime("%Y-%m-%d")
for day in all_days:
    for td in trading_days:
        if td >= day:
            next_trading_day[day] = td
            break


def trading_day_of(published_utc):
    """Trading day for which a Short counts (16:00 New York time = market close).
    New York is UTC-4 in summer time and UTC-5 in winter time."""
    if published_utc < "2024-11-03T06:00:00Z":
        hours = 4
    elif published_utc < "2025-03-09T07:00:00Z":
        hours = 5
    elif published_utc < "2025-11-02T06:00:00Z":
        hours = 4
    else:
        hours = 5
    # pd.Timedelta = a length of time; here: subtract 4 or 5 hours
    ny_time = pd.to_datetime(published_utc) - pd.Timedelta(hours=hours)
    ny_day = ny_time.strftime("%Y-%m-%d")
    if ny_time.hour >= 16:
        # after the close: start looking from the next calendar day
        ny_day = (ny_time + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    return next_trading_day.get(ny_day)        # None if after 31 Dec 2025


days = []
for t in mentions["published_at_utc"]:
    days.append(trading_day_of(t))
mentions["trading_day"] = days
n_outside = mentions["trading_day"].isna().sum()
mentions = mentions[mentions["trading_day"].notna()]
print(f"Mentions assigned to a trading day after 31 Dec 2025 (dropped): {n_outside}")

# ----------------------------------------------------------------------------
# Step 4: Shorts per stock-day and their distribution
# ----------------------------------------------------------------------------
per_day = mentions.groupby(["permno", "trading_day"])["video_id"].nunique().reset_index()
per_day = per_day.rename(columns={"video_id": "n_shorts"})

groups = []
for n in per_day["n_shorts"]:
    if n == 1:
        groups.append("1")
    elif n == 2:
        groups.append("2")
    elif n <= 5:
        groups.append("3-5")
    else:
        groups.append(">5")
per_day["group"] = groups

table = per_day["group"].value_counts().reindex(["1", "2", "3-5", ">5"]).fillna(0).astype(int)
share = (100 * table / table.sum()).round(1)
print(f"\nStock-days with >= 1 Short: {len(per_day):,}")
print("Stock-days by number of Shorts:")
print(pd.DataFrame({"stock_days": table, "share_pct": share}).to_string())
print(f"(Pilot: 1,763 of 2,066 stock-days = 85.3 % had exactly one Short)")

# concentration: share of stock-days with a Short that belong to the 10 most mentioned stocks
days_per_stock = per_day.groupby("permno").size().sort_values(ascending=False)
top10_share = 100 * days_per_stock.head(10).sum() / days_per_stock.sum()
print(f"\nStocks with >= 1 stock-day with a Short: {len(days_per_stock)}")
print(f"Share of these stock-days belonging to the 10 most mentioned stocks: {top10_share:.1f} %")

# concentration by channel: how many channels produce 50 % / 80 % of the mentions
per_channel = mentions.groupby("channel_id")["video_id"].nunique().sort_values(ascending=False)
cum = per_channel.cumsum() / per_channel.sum()
for level in [0.5, 0.8]:
    n_ch = (cum < level).sum() + 1
    print(f"Channels producing {int(level * 100)} % of the Shorts with a mention: {n_ch} of {len(per_channel)}")

per_day.to_csv(os.path.join("panel_data", "final_keyword_list_shorts_per_stock_day.csv"), index=False)
print("\nSaved: panel_data/final_keyword_list_shorts_per_stock_day.csv")
