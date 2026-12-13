"""
Preliminary comparison: are volume and returns different on days with Shorts?
(descriptive first look, NOT the final regression)

Definitions (changed 11 Nov 2026, look-ahead fix; see thesis section on variables):
  abnormal volume = log( turnover on day t /
                         average turnover of the same stock from day t-21 to t-2 )
                    turnover = volume / shares outstanding (robust to stock splits)
                    (Barber, Huang, Odean & Schwarz, 2022). The "normal" level
                    uses ONLY past days -> no information from the future.
  robustness:       log turnover minus the average log turnover of days t-61 to t-2
                    (60 days; detrending as in Tetlock, 2007, applied to single stocks),
                    and log of turnover / average turnover of days t-253 to t-2
                    (252 days; Barber & Odean, 2008, use the ratio itself;
                    here its log, so that all three measures are comparable).
                    Changed 15 Nov 2026: all windows end on day t-2 (before: t-1 for
                    60 and 252 days), so the three measures differ only in window
                    length. Every window needs at least 75 % valid days
                    (15 of 20, 45 of 60, 189 of 252).
  abnormal return = return minus the CRSP value-weighted market return (vwretd)
                    (Barber et al., 2022).
  Before 11 Nov 2026 the normal level was the stock's mean over the WHOLE period
  (including later days) and the market level was the equal-weighted mean of our
  stocks; the old version is in Archive/.
Then we look at these values from 5 trading days BEFORE to 5 days AFTER
each stock-day with a Short (event time -5 ... +5).
If volume is already high before day 0, finfluencers may react to stocks that
are already moving (reverse causality).

Input:  panel_data/pilot_panel.csv and panel_data/crsp_history.csv
        (both made by pilot_panel.py, run that first)
Output: plots/plotR1_volume_around_shorts.png
        plots/plotR2_return_around_shorts.png
        panel_data/preliminary_event_means.csv

Limitations (pilot): all processed channels (coding not finished), cashtags
only, stock-days with Shorts of the same stock can overlap, and the 95 %
intervals treat all stock-days as independent (no clustering) -> too narrow.

Tools: pandas, numpy, matplotlib (course). groupby(...).transform,
groupby(...).shift and .rolling(...) (moving average) are pandas functions
that were not covered in class; they are explained where they are used
(.rolling approved by the author on 11 Nov 2026).
"""

import os

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

PANEL = os.path.join("panel_data", "pilot_panel.csv")
os.makedirs("plots", exist_ok=True)

panel = pd.read_csv(PANEL)
panel = panel.sort_values(["permno", "date"])
print(f"Stock-days: {len(panel):,} | with Short: {panel['short_d'].sum():,}")

# ----------------------------------------------------------------------------
# Step 1: abnormal volume and abnormal return (only past days as "normal" level)
# ----------------------------------------------------------------------------
hist = pd.read_csv(os.path.join("panel_data", "crsp_history.csv"))
hist = hist.sort_values(["permno", "date"])

# Turnover = volume / shares outstanding. We use turnover instead of the raw
# number of shares for the "normal" level, because a stock split multiplies the
# number of shares (e.g. NVIDIA 10-for-1 in June 2024): the raw volume before the
# split would then look far too low. A split changes volume and shares
# outstanding by the same factor, so turnover is not affected.
# (CRSP reports shares outstanding in thousands; the factor 1,000 does not
# matter for the ratios below.)
hist["turnover"] = hist["vol"] / hist["shrout"]

# 3 stock-days in 2023 (BEFORE the analysis period) have a volume of 0
# (checked 11 Nov 2026). log(0) is not defined, so these days are treated as
# missing. In the analysis period no stock-day has zero volume.
hist.loc[hist["vol"] == 0, "turnover"] = np.nan
hist.loc[hist["vol"] == 0, "vol"] = np.nan

# log of volume; no "+1" is needed because no stock-day has zero volume
# (smallest volume: 5,263 shares; checked 9 Nov 2026). Missing volume stays empty.
hist["log_vol"] = np.log(hist["vol"])

# Normal volume = average volume from day t-21 to day t-2 (Barber et al., 2022).
#   shift(2)      : value of the same stock 2 trading days earlier (t-2)
#   rolling(20)   : moving average over 20 rows, i.e. days t-21 ... t-2
#   min_periods=15: still computed if up to 5 of the 20 days are missing
#   transform(...) applies this to each stock separately (groupby "permno"),
#   so that the average never mixes two different stocks.
#   lambda s: ... is a short one-line function: s = the volume series of one stock.
hist["normal_turn_20"] = hist.groupby("permno")["turnover"].transform(
    lambda s: s.shift(2).rolling(20, min_periods=15).mean())
hist["abn_vol"] = np.log(hist["turnover"] / hist["normal_turn_20"])

# Robustness 1 (Tetlock, 2007): log turnover minus average log turnover of days t-61 ... t-2
#   shift(2) = start two days back, like the main measure (window ends on day t-2)
hist["log_turn"] = np.log(hist["turnover"])
hist["normal_logturn_60"] = hist.groupby("permno")["log_turn"].transform(
    lambda s: s.shift(2).rolling(60, min_periods=45).mean())
hist["abn_vol_60"] = hist["log_turn"] - hist["normal_logturn_60"]

# Robustness 2 (Barber & Odean, 2008): turnover / average turnover of days t-253 ... t-2
#   shift(2) = window ends on day t-2, like the main measure
hist["normal_turn_252"] = hist.groupby("permno")["turnover"].transform(
    lambda s: s.shift(2).rolling(252, min_periods=189).mean())
hist["abn_vol_252"] = np.log(hist["turnover"] / hist["normal_turn_252"])

# Abnormal return = return minus CRSP value-weighted market return, in percent
hist["abn_ret"] = 100 * (hist["ret"] - hist["vwretd"])

# keep only the analysis period: add the new columns to the panel
cols = ["permno", "date", "abn_vol", "abn_vol_60", "abn_vol_252", "abn_ret"]
panel = panel.merge(hist[cols], on=["permno", "date"], how="left")
panel = panel.sort_values(["permno", "date"])
print(f"Stock-days without abnormal volume (missing volume or too few past days): "
      f"{panel['abn_vol'].isna().sum():,}")

# save the panel with the abnormal measures (used by event_by_timing.py)
panel.to_csv(os.path.join("panel_data", "panel_abnormal.csv"), index=False)

# ----------------------------------------------------------------------------
# Step 2: values from 5 days before to 5 days after each Short day
# ----------------------------------------------------------------------------
# groupby("permno")["x"].shift(k) = value of the same stock k rows (trading days)
# earlier; shift(-k) = k trading days later
rows = []
for k in range(-5, 6):
    vol_k = panel.groupby("permno")["abn_vol"].shift(-k)
    vol60_k = panel.groupby("permno")["abn_vol_60"].shift(-k)
    vol252_k = panel.groupby("permno")["abn_vol_252"].shift(-k)
    ret_k = panel.groupby("permno")["abn_ret"].shift(-k)
    for seg in ["All", "SP500", "SP400", "SP600"]:
        is_event = panel["short_d"] == 1
        if seg != "All":
            is_event = is_event & (panel["sp_index"] == seg)
        v = vol_k[is_event].dropna()
        r = ret_k[is_event].dropna()
        rows.append({"segment": seg, "event_day": k, "n": len(v),
                     "abn_vol_mean": v.mean(),
                     "abn_vol_se": v.std() / np.sqrt(len(v)),
                     "abn_vol_60_mean": vol60_k[is_event].mean(),
                     "abn_vol_252_mean": vol252_k[is_event].mean(),
                     "abn_ret_mean_pct": r.mean(),
                     "abn_ret_se_pct": r.std() / np.sqrt(len(r))})
ev = pd.DataFrame(rows)
ev.to_csv(os.path.join("panel_data", "preliminary_event_means.csv"), index=False)

pd.set_option("display.width", 200)
pd.set_option("display.max_columns", None)
print("\nAll stocks, event day -5 ... +5:")
print(ev[ev["segment"] == "All"].round(4).to_string(index=False))
print("\nDay 0 by segment:")
print(ev[ev["event_day"] == 0].round(4).to_string(index=False))

# ----------------------------------------------------------------------------
# Step 3: plots (mean with 95 % interval = mean +/- 1.96 x standard error)
# ----------------------------------------------------------------------------
a = ev[ev["segment"] == "All"]

plt.figure(figsize=(8, 4))
plt.errorbar(a["event_day"], a["abn_vol_mean"], yerr=1.96 * a["abn_vol_se"],
             fmt="o-", color="steelblue", capsize=3)
plt.axhline(0, color="grey", linestyle="--")
plt.axvline(0, color="red", linestyle=":")
plt.xlabel("Trading days relative to the Short (0 = day of the Short)")
plt.ylabel("Abnormal volume (log ratio)")
plt.title("Pilot: abnormal trading volume around days with a Short")
plt.tight_layout()
plt.savefig(os.path.join("plots", "plotR1_volume_around_shorts.png"), dpi=200)
plt.close()

plt.figure(figsize=(8, 4))
plt.errorbar(a["event_day"], a["abn_ret_mean_pct"], yerr=1.96 * a["abn_ret_se_pct"],
             fmt="o-", color="steelblue", capsize=3)
plt.axhline(0, color="grey", linestyle="--")
plt.axvline(0, color="red", linestyle=":")
plt.xlabel("Trading days relative to the Short (0 = day of the Short)")
plt.ylabel("Abnormal return (%)")
plt.title("Pilot: abnormal return around days with a Short")
plt.tight_layout()
plt.savefig(os.path.join("plots", "plotR2_return_around_shorts.png"), dpi=200)
plt.close()
print("\nPlots R1 and R2 saved")
