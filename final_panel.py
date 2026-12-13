"""
Final panel: stock x trading day, keyword-list sample (4 Dec 2026)

What this script does
  Step 1  Stock mentions of the 206 final channels (Shorts = <= 180 s, vertical
          or square, analysis period), each Short assigned to a trading day
          (rule as in pilot_panel.py / final_sample_check.py)
  Step 2  Shorts per stock-day: number of Shorts, number of Shorts that name
          exactly one stock (robustness R13)
  Step 3  Stock x trading-day grid from CRSP (all trading days of every stock
          in the analysis period, also days without a Short)
  Step 4  Outcomes and controls (only past days define the "normal" level):
            abn_vol      log(turnover_t / mean turnover t-21...t-2), >= 15 days
            abn_vol_60   log turnover - mean log turnover t-61...t-2 (R11)
            abn_vol_252  log(turnover_t / mean turnover t-253...t-2) (R12)
            abn_ret      return - CRSP value-weighted market return (in %)
            controls     abn_vol and abn_ret on t-1, CAR t-5...t-2
            day t+1      abn_vol, abn_ret and the Short indicator on t+1
  Step 5  Earnings announcements (Compustat rdq): indicator for an announcement
          between t-1 and t (day-t model) and between t-1 and t+1 (day-t+1 model)
  Step 6  Price filter: closing price on t-1 at least USD 5
  Step 7  Checks and counts (no comparison of outcomes between days with and
          without Shorts: the regressions come later)

Definitions as fixed in the protocol (decision log 14/15 Nov, 25/26/29 Nov 2026).
Usage:  python final_panel.py        (run from 02_Code)
Input:  mention_data/keyword_list_mentions.csv, truncated_recollected_mentions.csv,
        coding/final_channels_keyword_list.csv, short_aspect/aspect_ratio.csv,
        candidate_data/truncated_recollected_aspect.csv,
        panel_data/crsp_history.csv, panel_data/crsp_extra.csv,
        constituents_data/sp1500_crsp_link.csv,
        ../01_Data/Original Data/WRDS_earnings_dates_2026-11-15.csv,
        ../01_Data/Original Data/WRDS_earnings_dates_ETN_DAY_2026-12-04.csv
Output: panel_data/final_panel.csv   (one row per stock x trading day)

Tools: pandas, numpy, loops, dictionaries, functions (course). Not covered in
class and explained where used (as in preliminary_comparison.py): pd.Timedelta,
groupby(...).shift, groupby(...).transform with .rolling.
"""

import os

import numpy as np
import pandas as pd

START = "2024-10-15"
END = "2025-12-31"
EARNINGS_FILE = os.path.join("..", "01_Data", "Original Data", "WRDS_earnings_dates_2026-11-15.csv")
# Eaton (PERMNO 11762) and Dayforce (17700) are missing in the first file; their
# dates were downloaded separately on 4 Dec 2026 (same table, search by ticker,
# all link types, without the "fiscal period end within link date range" condition)
EARNINGS_FILE_2 = os.path.join("..", "01_Data", "Original Data", "WRDS_earnings_dates_ETN_DAY_2026-12-04.csv")

# ----------------------------------------------------------------------------
# Step 1: stock mentions of the final channels
# ----------------------------------------------------------------------------
final_channels = pd.read_csv(os.path.join("coding", "final_channels_keyword_list.csv"))
print(f"Final channels: {len(final_channels)}")

# mentions of the keyword list plus the re-collected truncated channels;
# a Short found in both files is kept once
parts = []
for f in ["keyword_list_mentions.csv", "truncated_recollected_mentions.csv"]:
    parts.append(pd.read_csv(os.path.join("mention_data", f), dtype={"permno": int}))
mentions = pd.concat(parts).drop_duplicates(["video_id", "permno"])

# Shorts = vertical or square videos (player height >= width)
aspect = pd.concat([pd.read_csv(os.path.join("short_aspect", "aspect_ratio.csv"), dtype=str),
                    pd.read_csv(os.path.join("candidate_data", "truncated_recollected_aspect.csv"), dtype=str)])
width = pd.to_numeric(aspect["embed_width"], errors="coerce")
height = pd.to_numeric(aspect["embed_height"], errors="coerce")
vertical_ids = set(aspect.loc[height >= width, "video_id"])

mentions = mentions[mentions["channel_id"].isin(final_channels["channel_id"])]
mentions = mentions[mentions["video_id"].isin(vertical_ids)]
mentions = mentions[(mentions["published_at_utc"] >= START) &
                    (mentions["published_at_utc"] < "2026-01-01")]

# trading days = dates in the CRSP history file
hist = pd.read_csv(os.path.join("panel_data", "crsp_history.csv"))
trading_days = sorted(hist[(hist["date"] >= START) & (hist["date"] <= END)]["date"].unique())
print(f"Trading days: {len(trading_days)} ({trading_days[0]} to {trading_days[-1]})")

# for every calendar day: the first trading day on or after that day
next_trading_day = {}
all_days = pd.date_range("2023-01-01", "2026-01-10").strftime("%Y-%m-%d")
all_trading_days = sorted(hist["date"].unique())          # incl. days before the period
for day in all_days:
    for td in all_trading_days:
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
    return next_trading_day.get(ny_day)


days = []
for t in mentions["published_at_utc"]:
    days.append(trading_day_of(t))
mentions["date"] = days
mentions = mentions[mentions["date"].notna() & (mentions["date"] <= END)]


# A4 (added 7 Dec 2026): was the Short published BEFORE the trading of the day
# it is assigned to (after the close of the previous day, on a non-trading day,
# or before the open at 9:30), or DURING trading hours (9:30-16:00 on a trading
# day)? Before the open -> all trading of the assigned day happens after the Short.
trading_day_set = set(all_trading_days)


def published_before_open(published_utc):
    """True if no trading of the assigned day happened before the Short."""
    if published_utc < "2024-11-03T06:00:00Z":
        hours = 4
    elif published_utc < "2025-03-09T07:00:00Z":
        hours = 5
    elif published_utc < "2025-11-02T06:00:00Z":
        hours = 4
    else:
        hours = 5
    ny_time = pd.to_datetime(published_utc) - pd.Timedelta(hours=hours)
    ny_day = ny_time.strftime("%Y-%m-%d")
    minutes = ny_time.hour * 60 + ny_time.minute       # minutes after midnight
    during_trading = (ny_day in trading_day_set) and (9 * 60 + 30 <= minutes < 16 * 60)
    return not during_trading


before = []
for t in mentions["published_at_utc"]:
    before.append(published_before_open(t))
mentions["before_open"] = before
shorts_timing = mentions.drop_duplicates("video_id")
print(f"Shorts published before the trading of their day: "
      f"{100 * shorts_timing['before_open'].mean():.1f} % | during trading hours: "
      f"{100 * (1 - shorts_timing['before_open'].mean()):.1f} %")
print(f"Short x stock mentions: {len(mentions):,} | Shorts: {mentions['video_id'].nunique():,} | "
      f"stocks: {mentions['permno'].nunique()}")

# ----------------------------------------------------------------------------
# Step 2: Shorts per stock-day
# ----------------------------------------------------------------------------
per_day = mentions.groupby(["permno", "date"])["video_id"].nunique().reset_index()
per_day = per_day.rename(columns={"video_id": "n_shorts"})

# A4: Shorts published before the open of the assigned day
pre = mentions[mentions["before_open"] == True]
per_day_pre = pre.groupby(["permno", "date"])["video_id"].nunique().reset_index()
per_day_pre = per_day_pre.rename(columns={"video_id": "n_shorts_pre"})

# R13: only Shorts that name exactly one stock.
# Corrected 9 Dec 2026: share classes of the same firm (e.g. Alphabet A and C)
# now count as ONE firm. A company name counts for all share classes, so a Short
# that names only "Alphabet" was counted before as naming two stocks and was
# wrongly left out of R13.
firm_link = pd.read_csv(os.path.join("constituents_data", "sp1500_crsp_link.csv"),
                        encoding="utf-8-sig")
firm_of_permno = dict(zip(firm_link["permno"], firm_link["company_name"]))
firms = []
for p in mentions["permno"]:
    firms.append(firm_of_permno.get(p, str(p)))   # firm name of the stock
mentions["firm"] = firms
# number of different firms named in each Short
n_firms = mentions.groupby("video_id")["firm"].nunique().reset_index()
n_firms = n_firms.rename(columns={"firm": "n_firms_in_short"})
mentions = mentions.merge(n_firms, on="video_id", how="left")
print(f"Shorts naming one firm but two share classes: "
      f"{mentions[(mentions['n_firms_in_short'] == 1) & (mentions['n_stocks_in_short'] > 1)]['video_id'].nunique():,}")
single = mentions[mentions["n_firms_in_short"] == 1]
per_day_single = single.groupby(["permno", "date"])["video_id"].nunique().reset_index()
per_day_single = per_day_single.rename(columns={"video_id": "n_shorts_single"})

# R3, changed 9 Dec 2026 (supervisor's suggestion): Shorts that name SEVERAL
# firms get their own indicator, so that R3 can keep the full panel and compare
# single-firm and multi-firm Shorts in one model (like A4).
multi = mentions[mentions["n_firms_in_short"] >= 2]
per_day_multi = multi.groupby(["permno", "date"])["video_id"].nunique().reset_index()
per_day_multi = per_day_multi.rename(columns={"video_id": "n_shorts_multi"})

# R15 (added 6 Dec 2026): the same steps for the mentions found WITHOUT tags
# (mention_matching.py run with the option "notags"; same channels, same Short
# definition, same trading-day rule)
parts = []
for f in ["keyword_list_notags_mentions.csv", "truncated_recollected_notags_mentions.csv"]:
    parts.append(pd.read_csv(os.path.join("mention_data", f), dtype={"permno": int}))
notags = pd.concat(parts).drop_duplicates(["video_id", "permno"])
notags = notags[notags["channel_id"].isin(final_channels["channel_id"])]
notags = notags[notags["video_id"].isin(vertical_ids)]
notags = notags[(notags["published_at_utc"] >= START) &
                (notags["published_at_utc"] < "2026-01-01")]
days = []
for t in notags["published_at_utc"]:
    days.append(trading_day_of(t))
notags["date"] = days
notags = notags[notags["date"].notna() & (notags["date"] <= END)]
print(f"R15 (no tags): Short x stock mentions: {len(notags):,} | Shorts: {notags['video_id'].nunique():,}")
per_day_notags = notags.groupby(["permno", "date"])["video_id"].nunique().reset_index()
per_day_notags = per_day_notags.rename(columns={"video_id": "n_shorts_notags"})

# ----------------------------------------------------------------------------
# Step 3 + 4: grid from CRSP, outcomes and controls (on the full history,
# so that the first days of the period have past days for the "normal" level)
# ----------------------------------------------------------------------------
link = pd.read_csv(os.path.join("constituents_data", "sp1500_crsp_link.csv"), encoding="utf-8-sig")
hist = hist[hist["permno"].isin(link["permno"])]
hist = hist.drop_duplicates(["permno", "date"]).sort_values(["permno", "date"])

# turnover = volume / shares outstanding (robust to stock splits);
# days with zero volume are treated as missing (log(0) is not defined)
hist["turnover"] = hist["vol"] / hist["shrout"]
hist.loc[hist["vol"] == 0, "turnover"] = np.nan

# Normal turnover = mean of days t-21 ... t-2 (Barber et al., 2022):
#   shift(2)       value of the same stock two trading days earlier (t-2)
#   rolling(20)    moving average over 20 rows = days t-21 ... t-2
#   min_periods=15 at least 15 of the 20 days must be available
#   transform(...) does this for each stock separately (groupby "permno");
#   lambda s: ... is a one-line function, s = the series of one stock
hist["normal_turn_20"] = hist.groupby("permno")["turnover"].transform(
    lambda s: s.shift(2).rolling(20, min_periods=15).mean())
hist["abn_vol"] = np.log(hist["turnover"] / hist["normal_turn_20"])

# R11 (Tetlock, 2007, applied to single stocks): 60 days, t-61 ... t-2
hist["log_turn"] = np.log(hist["turnover"])
hist["normal_logturn_60"] = hist.groupby("permno")["log_turn"].transform(
    lambda s: s.shift(2).rolling(60, min_periods=45).mean())
hist["abn_vol_60"] = hist["log_turn"] - hist["normal_logturn_60"]

# R12 (Barber & Odean, 2008): 252 days, t-253 ... t-2
hist["normal_turn_252"] = hist.groupby("permno")["turnover"].transform(
    lambda s: s.shift(2).rolling(252, min_periods=189).mean())
hist["abn_vol_252"] = np.log(hist["turnover"] / hist["normal_turn_252"])

# abnormal return = return minus CRSP value-weighted market return, in percent
hist["abn_ret"] = 100 * (hist["ret"] - hist["vwretd"])

# Controls: values of the same stock on earlier trading days
#   groupby("permno")["x"].shift(k) = value k trading days earlier (k > 0)
#   or k trading days later (k < 0), never mixing two stocks
g = hist.groupby("permno")
hist["abn_vol_lag1"] = g["abn_vol"].shift(1)
# R11 / R12 (added 6 Dec 2026): the lagged-volume control must be the lag of the
# SAME volume measure as the outcome (60 or 252 days), as in the main model
hist["abn_vol_60_lag1"] = g["abn_vol_60"].shift(1)
hist["abn_vol_252_lag1"] = g["abn_vol_252"].shift(1)
hist["abn_ret_lag1"] = g["abn_ret"].shift(1)
# CAR t-5 ... t-2 = sum of the abnormal returns of days t-5, t-4, t-3, t-2
#   (all four days must be available, otherwise missing)
hist["car_m5_m2"] = (g["abn_ret"].shift(2) + g["abn_ret"].shift(3) +
                     g["abn_ret"].shift(4) + g["abn_ret"].shift(5))
# outcomes on day t+1 (for the day-t+1 model)
hist["abn_vol_lead1"] = g["abn_vol"].shift(-1)
hist["abn_ret_lead1"] = g["abn_ret"].shift(-1)
hist["abn_vol_60_lead1"] = g["abn_vol_60"].shift(-1)
hist["abn_vol_252_lead1"] = g["abn_vol_252"].shift(-1)

# ----------------------------------------------------------------------------
# Step 5: earnings announcements (rdq = report date of quarterly earnings)
# ----------------------------------------------------------------------------
earn = pd.concat([pd.read_csv(EARNINGS_FILE, dtype={"GVKEY": str}),
                  pd.read_csv(EARNINGS_FILE_2, dtype={"GVKEY": str})])
earn = earn.dropna(subset=["rdq"])
earn = earn.rename(columns={"LPERMNO": "permno"})
earn = earn[earn["permno"].isin(link["permno"])]
# an announcement on a weekend or holiday affects the next trading day
earn_days = []
for d in earn["rdq"]:
    earn_days.append(next_trading_day.get(d))
earn["date"] = earn_days
earn = earn.dropna(subset=["date"]).drop_duplicates(["permno", "date"])
earn["earn_day"] = 1
hist = hist.merge(earn[["permno", "date", "earn_day"]], on=["permno", "date"], how="left")
hist["earn_day"] = hist["earn_day"].fillna(0).astype(int)
hist = hist.sort_values(["permno", "date"])
g = hist.groupby("permno")
earn_lag1 = g["earn_day"].shift(1).fillna(0)
earn_lead1 = g["earn_day"].shift(-1).fillna(0)
# day-t model: announcement on t-1 or t; day-t+1 model: on t-1, t or t+1
hist["earn_t"] = ((earn_lag1 + hist["earn_day"]) > 0).astype(int)
hist["earn_t1"] = ((earn_lag1 + hist["earn_day"] + earn_lead1) > 0).astype(int)
# A3 placebo on day t-1 (added 7 Dec 2026): controls measured before t-1
g = hist.groupby("permno")
hist["abn_vol_lag2"] = g["abn_vol"].shift(2)
hist["abn_ret_lag2"] = g["abn_ret"].shift(2)
hist["car_m6_m3"] = (g["abn_ret"].shift(3) + g["abn_ret"].shift(4) +
                     g["abn_ret"].shift(5) + g["abn_ret"].shift(6))
earn_lag2 = g["earn_day"].shift(2).fillna(0)
hist["earn_m1"] = ((earn_lag2 + earn_lag1) > 0).astype(int)    # announcement on t-2 or t-1

# Event path (added 7 Dec 2026): outcomes on day t+k, k = -5 ... +5, and the
# earnings indicator of that day (announcement on t+k-1 or t+k)
for k in range(-5, 6):
    name = "m" + str(-k) if k < 0 else "p" + str(k)
    hist["abn_vol_ev_" + name] = g["abn_vol"].shift(-k)
    hist["abn_ret_ev_" + name] = g["abn_ret"].shift(-k)
    hist["earn_ev_" + name] = g["earn_t"].shift(-k)

no_earn = sorted(set(link["permno"]) - set(earn["permno"]))
print(f"Stocks without any earnings date in the file: {len(no_earn)} {no_earn}")

# ----------------------------------------------------------------------------
# Step 6: price on t-1 (price filter, decision log 10 Oct 2026)
# ----------------------------------------------------------------------------
extra = pd.read_csv(os.path.join("panel_data", "crsp_extra.csv"), usecols=["permno", "date", "price", "mcap"])
extra = extra.drop_duplicates(["permno", "date"])
hist = hist.merge(extra, on=["permno", "date"], how="left")
hist = hist.sort_values(["permno", "date"])
# CRSP shows a negative price when it is the mean of bid and ask -> use abs()
hist["price_lag1"] = hist.groupby("permno")["price"].shift(1).abs()
hist["mcap_lag1"] = hist.groupby("permno")["mcap"].shift(1)

# ----------------------------------------------------------------------------
# Panel = analysis period + Short variables
# ----------------------------------------------------------------------------
panel = hist[(hist["date"] >= START) & (hist["date"] <= END)].copy()
panel = panel.merge(link[["permno", "sp_index"]], on="permno", how="left")
panel = panel.merge(per_day, on=["permno", "date"], how="left")
panel = panel.merge(per_day_single, on=["permno", "date"], how="left")
panel = panel.merge(per_day_multi, on=["permno", "date"], how="left")
panel = panel.merge(per_day_notags, on=["permno", "date"], how="left")
panel["n_shorts_notags"] = panel["n_shorts_notags"].fillna(0).astype(int)
panel["d_short_notags"] = (panel["n_shorts_notags"] >= 1).astype(int)   # R15
panel["n_shorts"] = panel["n_shorts"].fillna(0).astype(int)
panel["n_shorts_single"] = panel["n_shorts_single"].fillna(0).astype(int)
panel["d_short"] = (panel["n_shorts"] >= 1).astype(int)          # main measure D_it
panel["log_shorts"] = np.log(1 + panel["n_shorts"])               # R16
panel["d_short_single"] = (panel["n_shorts_single"] >= 1).astype(int)   # R13
panel["n_shorts_multi"] = panel["n_shorts_multi"].fillna(0).astype(int)
panel["d_short_multi"] = (panel["n_shorts_multi"] >= 1).astype(int)     # R3 (9 Dec 2026)
panel = panel.sort_values(["permno", "date"])
# Short indicator on t+1 (control in the day-t+1 model); last day of the period -> missing
panel["d_short_lead1"] = panel.groupby("permno")["d_short"].shift(-1)
# A3: Short indicator on t-1 (control in the placebo model)
panel["d_short_lag1"] = panel.groupby("permno")["d_short"].shift(1)
# A4: >= 1 Short before the open / Shorts only during trading hours
panel = panel.merge(per_day_pre, on=["permno", "date"], how="left")
panel["n_shorts_pre"] = panel["n_shorts_pre"].fillna(0).astype(int)
panel["d_short_pre"] = (panel["n_shorts_pre"] >= 1).astype(int)
panel["d_short_intraday"] = ((panel["d_short"] == 1) & (panel["d_short_pre"] == 0)).astype(int)
panel = panel.sort_values(["permno", "date"])

n_before = len(panel)
n_shortdays_before = panel["d_short"].sum()
panel = panel[panel["price_lag1"] >= 5]
print(f"\nPrice filter (price on t-1 >= USD 5, or missing price on t-1): "
      f"{n_before - len(panel):,} stock-days dropped "
      f"({n_shortdays_before - panel['d_short'].sum()} of them with a Short)")

cols = ["permno", "date", "sp_index", "d_short", "n_shorts", "log_shorts",
        "d_short_single", "n_shorts_single", "d_short_multi", "n_shorts_multi", "d_short_lead1",
        "d_short_notags", "n_shorts_notags",
        "abn_vol", "abn_vol_60", "abn_vol_252", "abn_ret",
        "abn_vol_lead1", "abn_vol_60_lead1", "abn_vol_252_lead1", "abn_ret_lead1",
        "abn_vol_lag1", "abn_vol_60_lag1", "abn_vol_252_lag1", "abn_ret_lag1", "car_m5_m2",
        "earn_t", "earn_t1", "price_lag1", "mcap_lag1",
        "d_short_lag1", "abn_vol_lag2", "abn_ret_lag2", "car_m6_m3", "earn_m1",
        "d_short_pre", "d_short_intraday"]
for k in range(-5, 6):
    name = "m" + str(-k) if k < 0 else "p" + str(k)
    cols = cols + ["abn_vol_ev_" + name, "abn_ret_ev_" + name, "earn_ev_" + name]
panel = panel[cols]
panel.to_csv(os.path.join("panel_data", "final_panel.csv"), index=False)

# ----------------------------------------------------------------------------
# Step 7: checks and counts (no outcome comparison)
# ----------------------------------------------------------------------------
print(f"\nFinal panel: {len(panel):,} stock-days, {panel['permno'].nunique()} stocks, "
      f"{panel['date'].nunique()} trading days")
print(f"Stock-days with >= 1 Short: {panel['d_short'].sum():,} "
      f"({100 * panel['d_short'].mean():.2f} %)")
print(f"  with exactly one Short: {(panel['n_shorts'] == 1).sum():,}")
print(f"Stock-days with a Short naming only one stock (R13): {panel['d_short_single'].sum():,}")
print(f"Stock-days with a Short naming several firms (R3): {panel['d_short_multi'].sum():,}")
print(f"  both kinds on the same stock-day: {((panel['d_short_single'] == 1) & (panel['d_short_multi'] == 1)).sum():,}")
print(f"Stock-days with >= 1 Short found without tags (R15): {panel['d_short_notags'].sum():,}")
print(f"A4: stock-days with >= 1 Short before the open: {panel['d_short_pre'].sum():,} | "
      f"with Shorts only during trading hours: {panel['d_short_intraday'].sum():,}")
print(f"Stocks with >= 1 Short-day: {panel.loc[panel['d_short'] == 1, 'permno'].nunique()}")
print("\nStock-days with a Short by segment:")
print(panel.groupby("sp_index")["d_short"].agg(["sum", "mean"]).round(4).to_string())

print("\nMissing values (stock-days):")
for c in ["abn_vol", "abn_ret", "abn_vol_lead1", "abn_ret_lead1", "abn_vol_lag1",
          "abn_ret_lag1", "car_m5_m2", "abn_vol_60", "abn_vol_252"]:
    print(f"  {c}: {panel[c].isna().sum():,}")
print(f"Stock-days with an earnings announcement on t-1 or t: {panel['earn_t'].sum():,}")
print(f"Stock-days with an earnings announcement on t-1, t or t+1: {panel['earn_t1'].sum():,}")

# checklist items (Checks_Before_Submission): zero volume, share of mentions on days with > 5 Shorts
zero_vol = hist[(hist["date"] >= START) & (hist["date"] <= END) & (hist["vol"] == 0)]
print(f"\nStock-days with zero volume in the period: {len(zero_vol)}")
print(f"Stock-days with missing volume in the period: "
      f"{hist[(hist['date'] >= START) & (hist['date'] <= END)]['vol'].isna().sum()}")
heavy = panel[panel["n_shorts"] > 5]["n_shorts"].sum()
print(f"Share of Short-mentions on stock-days with > 5 Shorts: "
      f"{100 * heavy / panel['n_shorts'].sum():.1f} %")
print("\nSaved: panel_data/final_panel.csv")
