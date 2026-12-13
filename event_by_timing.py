"""
Event days split by WHEN the Short was published (additional analysis, pilot)

Question: is the higher volume on day -1 caused by our timing rule?
A Short published after the close (or at a weekend / holiday) is assigned to
the NEXT trading day (day 0). If it talks about the price move of the day on
which it was published, that day becomes day -1. For a Short published DURING
trading hours (9:30-15:59 New York time), day -1 lies completely before the
Short. So:
  - if day -1 is high ONLY for Shorts published outside trading hours,
    the jump on day -1 comes from the timing rule;
  - if day -1 is high also for Shorts published during trading hours,
    finfluencers mention stocks that were already moving the day before.

What this script does
  Step 1  timing category of every Short (same rules as timing_shares.py)
  Step 2  one group per stock-day with a Short:
            "open"   = all Shorts of that stock-day published 9:30-15:59
            "closed" = all Shorts published after 16:00, at a weekend or holiday
            "pre"    = all Shorts published before 9:30 on the same trading day
            "mixed"  = Shorts from more than one of these groups
  Step 3  mean abnormal volume and abnormal return from day -5 to +5 per group

Input:  panel_data/pilot_short_mentions.csv  (pilot_panel.py)
        panel_data/panel_abnormal.csv        (preliminary_comparison.py)
        panel_data/pilot_panel.csv           (trading days)
Output: panel_data/event_by_timing.csv

PILOT ONLY: all processed channels, cashtags only; standard errors treat all
stock-days as independent (no clustering) -> too small.
Tools: pandas, numpy, loops, functions (course); pd.Timedelta and
groupby(...).shift as in the other scripts (explained there).
"""

import os

import numpy as np
import pandas as pd

mentions = pd.read_csv(os.path.join("panel_data", "pilot_short_mentions.csv"))
panel = pd.read_csv(os.path.join("panel_data", "panel_abnormal.csv"))
panel = panel.sort_values(["permno", "date"])
trading_days = set(pd.read_csv(os.path.join("panel_data", "pilot_panel.csv"),
                               usecols=["date"])["date"].unique())

# ----------------------------------------------------------------------------
# Step 1: timing category of every Short (copied from timing_shares.py)
# ----------------------------------------------------------------------------
def new_york_time(published_utc):
    # US summer time rule as in pilot_panel.py: UTC-4 in summer, UTC-5 in winter
    if published_utc < "2024-11-03T06:00:00Z":
        hours = 4
    elif published_utc < "2025-03-09T07:00:00Z":
        hours = 5
    elif published_utc < "2025-11-02T06:00:00Z":
        hours = 4
    else:
        hours = 5
    return pd.to_datetime(published_utc) - pd.Timedelta(hours=hours)

def timing_group(published_utc):
    ny = new_york_time(published_utc)
    day = ny.strftime("%Y-%m-%d")
    minutes = ny.hour * 60 + ny.minute
    if ny.weekday() >= 5 or day not in trading_days:
        return "closed"                       # weekend or holiday
    if minutes < 9 * 60 + 30:
        return "pre"                          # before the market opens
    if minutes < 16 * 60:
        return "open"                         # during trading hours
    return "closed"                           # after the close

groups = []
for i, row in mentions.iterrows():
    groups.append(timing_group(row["published_at_utc"]))
mentions["timing"] = groups

# ----------------------------------------------------------------------------
# Step 2: one timing group per stock-day
# ----------------------------------------------------------------------------
per_day = mentions.groupby(["permno", "trading_day"])["timing"].unique().reset_index()
labels = []
for i, row in per_day.iterrows():
    if len(row["timing"]) == 1:
        labels.append(row["timing"][0])       # all Shorts in the same group
    else:
        labels.append("mixed")
per_day["event_group"] = labels
per_day = per_day.rename(columns={"trading_day": "date"})[["permno", "date", "event_group"]]
print("Stock-days with a Short by timing group:")
print(per_day["event_group"].value_counts().to_string())

panel = panel.merge(per_day, on=["permno", "date"], how="left")

# ----------------------------------------------------------------------------
# Step 3: means from day -5 to +5 per group
# ----------------------------------------------------------------------------
rows = []
for k in range(-5, 6):
    vol_k = panel.groupby("permno")["abn_vol"].shift(-k)
    ret_k = panel.groupby("permno")["abn_ret"].shift(-k)
    for g in ["open", "closed", "pre", "mixed"]:
        is_event = panel["event_group"] == g
        v = vol_k[is_event].dropna()
        r = ret_k[is_event].dropna()
        rows.append({"group": g, "event_day": k, "n": len(v),
                     "abn_vol_mean": v.mean(), "abn_vol_se": v.std() / np.sqrt(len(v)),
                     "abn_ret_mean_pct": r.mean(), "abn_ret_se_pct": r.std() / np.sqrt(len(r))})
ev = pd.DataFrame(rows)
ev.to_csv(os.path.join("panel_data", "event_by_timing.csv"), index=False)

pd.set_option("display.width", 200)
for g in ["open", "closed", "pre"]:
    print(f"\nGroup '{g}':")
    print(ev[ev["group"] == g].round(4).to_string(index=False))

# ----------------------------------------------------------------------------
# Step 4 (added 12 Nov 2026): plot abnormal volume for "open" vs "closed"
# ----------------------------------------------------------------------------
import matplotlib.pyplot as plt

plt.figure(figsize=(8, 4))
labels_plot = {"open": "Published during trading hours (9:30-15:59)",
               "closed": "Published after the close, at weekends or on holidays"}
colors = {"open": "steelblue", "closed": "darkorange"}
shift = {"open": -0.1, "closed": 0.1}          # small horizontal shift so the bars do not overlap
for g in ["open", "closed"]:
    d = ev[ev["group"] == g]
    plt.errorbar(d["event_day"] + shift[g], d["abn_vol_mean"], yerr=1.96 * d["abn_vol_se"],
                 fmt="o-", color=colors[g], capsize=3, label=labels_plot[g])
plt.axhline(0, color="grey", linestyle="--")
plt.axvline(0, color="red", linestyle=":")
plt.xlabel("Trading days relative to the Short (0 = trading day assigned to the Short)")
plt.ylabel("Abnormal volume (log ratio)")
plt.title("Pilot: abnormal volume by publication time of the Short")
plt.legend(fontsize=8)
plt.tight_layout()
plt.savefig(os.path.join("plots", "plotR3_volume_by_timing.png"), dpi=200)
plt.close()
print("\nPlot R3 saved")
