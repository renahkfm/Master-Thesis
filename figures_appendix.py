# =============================================================================
# figures_appendix.py
# Additional figures for the appendix (written 13 Dec 2026):
#   1. figures/shorts_per_day.pdf    - how many Shorts a stock has on a
#                                      stock-day with at least one Short
#   2. figures/abnvol_hist.pdf       - abnormal volume on stock-days with and
#                                      without a Short (raw comparison)
#   3. figures/segments_coef.pdf     - main coefficients by index segment (A1)
#                                      with 95% confidence intervals
#   4. figures/segments_month.pdf    - share of stock-days with a Short per
#                                      month, by index segment
# Every figure is saved as PDF (for LaTeX) and PNG (preview).
# Only descriptive plots of existing data and of coefficients that were
# already estimated (results/regressions_main.csv); no new estimation.
#
# Tools: pandas, math, matplotlib (as in Introduction to Programming).
# Run from 02_Code. ASCII only.
# =============================================================================

import os
import math
import pandas as pd
import matplotlib.pyplot as plt

BLUE = "#257de0"     # series colour (same as the other thesis figures)
GREY = "#666666"     # second series, reference lines and axis text
TEXT = "#191919"     # titles and labels

plt.rcParams["font.family"] = "serif"   # close to the LaTeX text font
plt.rcParams["font.size"] = 9


def clean_axes(ax):
    """Remove the top and right frame lines and make the axes grey."""
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(GREY)
    ax.spines["bottom"].set_color(GREY)
    ax.tick_params(colors=GREY)


def save(fig, name):
    fig.tight_layout()
    fig.savefig(os.path.join("figures", name + ".pdf"))
    fig.savefig(os.path.join("figures", name + ".png"), dpi=300)
    print("Saved: figures/" + name + ".pdf and .png")


# read only the columns that are needed (the panel file is large)
panel = pd.read_csv(os.path.join("panel_data", "final_panel.csv"),
                    usecols=["permno", "date", "sp_index", "d_short", "n_shorts", "abn_vol"])

# -----------------------------------------------------------------------------
# Figure 1: number of Shorts per stock-day (only stock-days with a Short)
# Panel A: share of stock-days; Panel B: share of all mentions
# -----------------------------------------------------------------------------
with_short = panel[panel["d_short"] == 1].copy()
# group 6 and more Shorts into one class "6+"
with_short["group"] = with_short["n_shorts"].clip(upper=6)
labels = ["1", "2", "3", "4", "5", "6+"]

days = with_short.groupby("group").size()                      # stock-days per class
mentions = with_short.groupby("group")["n_shorts"].sum()       # mentions per class
share_days = 100 * days / days.sum()
share_mentions = 100 * mentions / mentions.sum()
print("Stock-days with a Short:", int(days.sum()), "| mentions:", int(mentions.sum()))
print("Share of stock-days with exactly one Short (%):", round(share_days.loc[1], 1))

fig, axes = plt.subplots(1, 2, figsize=(6.3, 2.4))
for ax, values, title in [(axes[0], share_days, "A. Share of stock-days with a Short"),
                          (axes[1], share_mentions, "B. Share of all mentions")]:
    positions = list(range(len(labels)))
    ax.bar(positions, values.values, color=BLUE, width=0.6)
    for pos, v in zip(positions, values.values):
        ax.text(pos, v + 1, f"{v:.1f}", ha="center", color=TEXT, fontsize=8)
    ax.set_xticks(positions)
    ax.set_xticklabels(labels, color=TEXT)
    ax.set_xlabel("Number of Shorts on the stock-day", color=TEXT)
    ax.set_ylabel("Percent", color=TEXT)
    ax.set_ylim(0, max(values.values) + 10)
    ax.set_title(title, color=TEXT, fontsize=9, loc="left")
    clean_axes(ax)
save(fig, "shorts_per_day")

# -----------------------------------------------------------------------------
# Figure 2: distribution of abnormal volume with and without a Short
# Raw comparison without controls or fixed effects (descriptive only).
# Only values between -2 and +2 log points are drawn; the share outside
# (printed below) is not shown.
# -----------------------------------------------------------------------------
valid = panel.dropna(subset=["abn_vol"])
yes = valid[valid["d_short"] == 1]["abn_vol"]
no = valid[valid["d_short"] == 0]["abn_vol"]
outside = 100 * ((valid["abn_vol"] < -2) | (valid["abn_vol"] > 2)).mean()
print("Share of stock-days outside [-2, 2] (%):", round(outside, 2))
print("Mean abnormal volume with / without Short:", round(yes.mean(), 3), round(no.mean(), 3))

bins = [-2 + i * 0.05 for i in range(81)]                     # 80 bins from -2 to 2
fig, ax = plt.subplots(figsize=(6.3, 2.6))
ax.hist(no, bins=bins, density=True, histtype="step", color=GREY,
        linewidth=1.2, label=f"Without a Short (n = {len(no):,})")
ax.hist(yes, bins=bins, density=True, histtype="step", color=BLUE,
        linewidth=1.2, label=f"With a Short (n = {len(yes):,})")
ax.axvline(no.mean(), color=GREY, linestyle="--", linewidth=0.8)
ax.axvline(yes.mean(), color=BLUE, linestyle="--", linewidth=0.8)
ax.set_xlabel("Abnormal volume (log points; dashed lines: means)", color=TEXT)
ax.set_ylabel("Density", color=TEXT)
ax.legend(frameon=False, fontsize=8)
clean_axes(ax)
save(fig, "abnvol_hist")

# -----------------------------------------------------------------------------
# Figure 3: coefficients by index segment (A1) with 95% confidence intervals
# Standard errors clustered by stock and trading day (se_twoway).
# Volume in % of normal turnover: 100 * (exp(b) - 1); returns in pp.
# -----------------------------------------------------------------------------
res = pd.read_csv(os.path.join("results", "regressions_main.csv"))
segments = [("SP500", "S&P 500"), ("SP400", "MidCap 400"), ("SP600", "SmallCap 600")]
panels = [("volume, day t", "A. Abnormal volume, day t", True),
          ("volume, day t+1", "B. Abnormal volume, day t+1", True),
          ("return, day t", "C. Abnormal return, day t", False),
          ("return, day t+1", "D. Abnormal return, day t+1", False)]

fig, axes = plt.subplots(2, 2, figsize=(6.3, 3.8), sharey=True)
for ax, (key, title, is_volume) in zip(axes.flatten(), panels):
    for pos, (code, name) in enumerate(segments):
        row = res[res["model"] == f"A1 {code}, {key}"].iloc[0]
        b, se = row["coef"], row["se_twoway"]
        if is_volume:
            est = 100 * (math.exp(b) - 1)
            low = 100 * (math.exp(b - 1.96 * se) - 1)
            high = 100 * (math.exp(b + 1.96 * se) - 1)
        else:
            est, low, high = b, b - 1.96 * se, b + 1.96 * se
        ax.plot([low, high], [pos, pos], color=BLUE, linewidth=1.2)
        ax.plot(est, pos, "o", color=BLUE, markersize=4)
    # main specification as dashed reference line
    main = res[res["model"] == f"Main, {key}"].iloc[0]
    ref = 100 * (math.exp(main["coef"]) - 1) if is_volume else main["coef"]
    ax.axvline(ref, color=GREY, linestyle="--", linewidth=0.8)
    ax.axvline(0, color=GREY, linewidth=0.6)
    ax.set_yticks([0, 1, 2])
    ax.set_yticklabels([n for c, n in segments], color=TEXT)
    ax.set_ylim(2.5, -0.5)          # S&P 500 at the top (set once per axis, no inversion)
    ax.set_title(title, color=TEXT, fontsize=9, loc="left")
    ax.set_xlabel("Turnover (%)" if is_volume else "Percentage points", color=TEXT, fontsize=8)
    clean_axes(ax)
save(fig, "segments_coef")

# -----------------------------------------------------------------------------
# Figure 4: share of stock-days with a Short per month, by index segment
# (October 2024 starts on 15 October)
# -----------------------------------------------------------------------------
panel["month"] = panel["date"].str[:7]                         # "YYYY-MM"
monthly = panel.groupby(["month", "sp_index"])["d_short"].mean().unstack() * 100
months = list(monthly.index)

fig, ax = plt.subplots(figsize=(6.3, 2.6))
styles = [("SP500", "S&P 500", BLUE, "-"), ("SP400", "MidCap 400", GREY, "-"),
          ("SP600", "SmallCap 600", GREY, "--")]
for code, name, colour, line in styles:
    ax.plot(range(len(months)), monthly[code].values, color=colour, linestyle=line,
            marker="o", markersize=3, linewidth=1.2, label=name)
ax.set_xticks(range(0, len(months), 3))
ax.set_xticklabels([m[5:7] + "/" + m[2:4] for m in months][::3], color=TEXT)
ax.set_xlabel("Month (October 2024 starts on 15 October)", color=TEXT)
ax.set_ylabel("Stock-days with a Short (%)", color=TEXT)
ax.legend(frameon=False, fontsize=8)
clean_axes(ax)
save(fig, "segments_month")
