# =============================================================================
# figure_event_path.py
# Figure for section 6.5: abnormal volume and abnormal return on the days
# around a Short (k = -5 ... +5), with 95% confidence intervals.
#
# Input : results/regressions_main_run_2026-12-07.csv
#         (event-path rows "Event k=..., volume" / "Event k=..., return";
#          these models are not affected by the R3 correction of 9 Dec 2026)
# Output: figures/event_path.pdf (for LaTeX) and figures/event_path.png
#
# Tools : pandas, math, matplotlib (as in Introduction to Programming)
# Written 9 Dec 2026. ASCII only.
# =============================================================================

import math
import pandas as pd
import matplotlib.pyplot as plt

# -----------------------------------------------------------------------------
# Step 1: read the regression results and keep the event-path rows
# -----------------------------------------------------------------------------
results = pd.read_csv("results/regressions_main_run_2026-12-07.csv")
event = results[results["model"].str.startswith("Event k=")].copy()

# the day k is written in the model name, e.g. "Event k=-5, volume" -> -5
days = []
for name in event["model"]:
    k_text = name.split("k=")[1].split(",")[0]
    days.append(int(k_text))
event["k"] = days

volume = event[event["model"].str.endswith("volume")].sort_values("k")
returns = event[event["model"].str.endswith("return")].sort_values("k")

# -----------------------------------------------------------------------------
# Step 2: point estimates and 95% confidence intervals
# Volume is in logs -> convert to percent with 100 * (exp(b) - 1).
# The interval is computed in logs (b +/- 1.96 * SE) and then converted.
# Returns are already in percent -> coefficient = percentage points.
# Standard errors: clustered by stock and trading day (se_twoway).
# -----------------------------------------------------------------------------
vol_est, vol_low, vol_high = [], [], []
for b, se in zip(volume["coef"], volume["se_twoway"]):
    vol_est.append(100 * (math.exp(b) - 1))
    vol_low.append(100 * (math.exp(b - 1.96 * se) - 1))
    vol_high.append(100 * (math.exp(b + 1.96 * se) - 1))

ret_est, ret_low, ret_high = [], [], []
for b, se in zip(returns["coef"], returns["se_twoway"]):
    ret_est.append(b)
    ret_low.append(b - 1.96 * se)
    ret_high.append(b + 1.96 * se)

k_vol = list(volume["k"])
k_ret = list(returns["k"])

# print the values so they can be checked against the results file
print("k, volume %, low, high")
for i in range(len(k_vol)):
    print(k_vol[i], round(vol_est[i], 1), round(vol_low[i], 1), round(vol_high[i], 1))
print("k, return pp, low, high")
for i in range(len(k_ret)):
    print(k_ret[i], round(ret_est[i], 3), round(ret_low[i], 3), round(ret_high[i], 3))

# -----------------------------------------------------------------------------
# Step 3: the figure - two panels next to each other
# -----------------------------------------------------------------------------
BLUE = "#257de0"     # series colour
GREY = "#666666"     # zero line, k = 0 line and axis text
TEXT = "#191919"     # titles and labels

plt.rcParams["font.family"] = "serif"   # close to the LaTeX text font
plt.rcParams["font.size"] = 9

# 27 Dec 2026: panels stacked on top of each other (larger and easier to read),
# days before the Short shaded and the day of the Short labelled
# (supervisor feedback of 21 Dec 2026)
fig, axes = plt.subplots(2, 1, figsize=(6.3, 5.2))

panels = [
    (axes[0], k_vol, vol_est, vol_low, vol_high, "A. Abnormal volume", "Difference in turnover (%)"),
    (axes[1], k_ret, ret_est, ret_low, ret_high, "B. Abnormal return", "Percentage points"),
]

for ax, k, est, low, high, title, ylabel in panels:
    # 95% confidence interval as a light band
    ax.fill_between(k, low, high, color=BLUE, alpha=0.15, linewidth=0)
    # point estimates: line with markers
    ax.plot(k, est, color=BLUE, linewidth=1.5, marker="o", markersize=4)
    # horizontal line at zero (no difference to other days)
    ax.plot([-5.5, 5.5], [0, 0], color=GREY, linewidth=0.8)
    # vertical dashed line at k = 0 (day to which the Short is assigned)
    y_min = min(low) - 0.1 * (max(high) - min(low))
    y_max = max(high) + 0.1 * (max(high) - min(low))
    ax.plot([0, 0], [y_min, y_max], color=GREY, linewidth=0.8, linestyle="--")
    # light grey area for the days before the Short (k = -5 ... -1)
    ax.fill_between([-5.5, -0.5], [y_min, y_min], [y_max, y_max], color=GREY,
                    alpha=0.08, linewidth=0)
    ax.text(-3, y_max - 0.06 * (y_max - y_min), "Before the Short", ha="center",
            va="top", color=GREY)
    ax.text(0.1, y_max - 0.06 * (y_max - y_min), "Day of the Short (t)", ha="left",
            va="top", color=GREY)
    ax.set_ylim(y_min, y_max)
    ax.set_xlim(-5.5, 5.5)
    ax.set_xticks(range(-5, 6))
    ax.set_title(title, color=TEXT, fontsize=9, loc="left")
    ax.set_xlabel("Trading day relative to the day of the Short (t)", color=TEXT)
    ax.set_ylabel(ylabel, color=TEXT)
    # recessive axes: remove the top and right frame lines
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(GREY)
    ax.spines["bottom"].set_color(GREY)
    ax.tick_params(colors=GREY)

fig.tight_layout()
fig.savefig("figures/event_path.pdf")
fig.savefig("figures/event_path.png", dpi=300)
print("Saved: figures/event_path.pdf and figures/event_path.png")
