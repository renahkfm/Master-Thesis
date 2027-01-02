# =============================================================================
# figures_thesis.py
# Figures for the thesis (written 10 Dec 2026):
#   1. figures/funnel.pdf           - channel sample, step by step (section 5.2)
#   2. figures/shorts_time.pdf      - Shorts with a stock mention per month and
#                                     publication time of day (section 6.1)
#   3. figures/top_stocks.pdf       - the 20 stocks with the most stock-days
#                                     with a Short (section 6.1)
#   4. figures/robustness.pdf       - robustness checks as coefficient plot
#                                     (section 6.4)
# Every figure is saved as PDF (for LaTeX) and PNG (preview).
#
# Tools: pandas, math, matplotlib (as in Introduction to Programming).
# 27 Dec 2026: main estimate highlighted and zero line emphasised in the
# robustness figure (supervisor feedback of 21 Dec 2026).
# Run from 02_Code. ASCII only.
# =============================================================================

import os
import math
import pandas as pd
import matplotlib.pyplot as plt

BLUE = "#257de0"     # series colour (same as the event-path figure)
GREY = "#666666"     # reference lines and axis text
DARK = "#0b2f63"     # main estimate in the robustness figure (added 27 Dec 2026)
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


# -----------------------------------------------------------------------------
# Figure 1: channel funnel
# The counts come from the data collection protocol (not recomputed here):
#   2,717 channel IDs from the keyword search (section 2 / 9.1)
#   1,697 with >= 1,000 subscribers (9.1, step 3)
#   1,637 with >= 10 Shorts in the period, or truncated upload list (9.1, step 6)
#   1,312 with >= 1 S&P 1500 mention and >= 10 Shorts, or truncated (C3,
#         22 Nov 2026: 1,199 pass + 113 check)
#     206 included after the manual coding (final list, 28 Nov 2026)
# -----------------------------------------------------------------------------
steps = ["Found by keyword search",
         "At least 1,000 subscribers",
         "At least 10 Shorts in the period",
         "At least one S&P 1500 mention",
         "Included after manual coding"]
counts = [2717, 1697, 1637, 1312, 206]

fig, ax = plt.subplots(figsize=(6.3, 2.2))
positions = list(range(len(steps)))[::-1]          # first step at the top
ax.barh(positions, counts, color=BLUE, height=0.6)
for pos, c in zip(positions, counts):
    ax.text(c + 30, pos, f"{c:,}", va="center", color=TEXT)
ax.set_yticks(positions)
ax.set_yticklabels(steps, color=TEXT)
ax.set_xlabel("Number of channels", color=TEXT)
ax.set_xlim(0, 3100)
clean_axes(ax)
save(fig, "funnel")

# -----------------------------------------------------------------------------
# Figure 2: Shorts with a stock mention per month and time of day
# Same selection as final_panel.py: final channels, vertical or square videos,
# 15 Oct 2024 - 31 Dec 2025.
# -----------------------------------------------------------------------------
final_channels = pd.read_csv(os.path.join("coding", "final_channels_keyword_list.csv"))
parts = []
for f in ["keyword_list_mentions.csv", "truncated_recollected_mentions.csv"]:
    parts.append(pd.read_csv(os.path.join("mention_data", f), dtype={"permno": int}))
mentions = pd.concat(parts).drop_duplicates(["video_id", "permno"])

aspect = pd.concat([pd.read_csv(os.path.join("short_aspect", "aspect_ratio.csv"), dtype=str),
                    pd.read_csv(os.path.join("candidate_data", "truncated_recollected_aspect.csv"), dtype=str)])
width = pd.to_numeric(aspect["embed_width"], errors="coerce")
height = pd.to_numeric(aspect["embed_height"], errors="coerce")
vertical_ids = set(aspect.loc[height >= width, "video_id"])

mentions = mentions[mentions["channel_id"].isin(final_channels["channel_id"])]
mentions = mentions[mentions["video_id"].isin(vertical_ids)]
mentions = mentions[(mentions["published_at_utc"] >= "2024-10-15") &
                    (mentions["published_at_utc"] < "2026-01-01")]

# one row per Short
shorts = mentions.drop_duplicates("video_id").copy()


def new_york_time(published_utc):
    """Publication time in New York (UTC-4 in summer time, UTC-5 in winter time),
    same rule as in final_panel.py."""
    if published_utc < "2024-11-03T06:00:00Z":
        hours = 4
    elif published_utc < "2025-03-09T07:00:00Z":
        hours = 5
    elif published_utc < "2025-11-02T06:00:00Z":
        hours = 4
    else:
        hours = 5
    return pd.to_datetime(published_utc) - pd.Timedelta(hours=hours)


ny_times = []
for t in shorts["published_at_utc"]:
    ny_times.append(new_york_time(t))
shorts["ny_time"] = ny_times
# Shorts published on 31 Dec 2025 after the close count for a trading day after
# the period and are dropped (as in final_panel.py)
shorts = shorts[shorts["ny_time"] < pd.Timestamp("2025-12-31 16:00:00", tz="UTC")]
shorts["month"] = [t.strftime("%Y-%m") for t in shorts["ny_time"]]
shorts["hour"] = [t.hour + t.minute / 60 for t in shorts["ny_time"]]
print(f"Shorts with a stock mention (final channels, period): {len(shorts):,}")

per_month = shorts.groupby("month")["video_id"].count()
print(per_month)

# hours in half-hour bins (0, 0.5, ..., 23.5)
bins = [i / 2 for i in range(48)]
per_bin = []
for b in bins:
    per_bin.append(((shorts["hour"] >= b) & (shorts["hour"] < b + 0.5)).sum())

fig, axes = plt.subplots(1, 2, figsize=(6.3, 2.6))

# (a) per month
ax = axes[0]
months = list(per_month.index)
ax.bar(range(len(months)), list(per_month.values), color=BLUE, width=0.7)
labels = []
for i, m in enumerate(months):
    labels.append(m[5:7] + "/" + m[2:4] if i % 3 == 0 else "")
ax.set_xticks(range(len(months)))
ax.set_xticklabels(labels)
ax.set_title("A. Shorts with a stock mention per month", color=TEXT, fontsize=9, loc="left")
ax.set_xlabel("Month (Oct 2024 starts on 15 Oct)", color=TEXT)
ax.set_ylabel("Number of Shorts", color=TEXT)
clean_axes(ax)

# (b) time of day, trading hours 9:30-16:00 shaded
ax = axes[1]
top = max(per_bin) * 1.1
ax.fill_between([9.5, 16], [0, 0], [top, top], color=GREY, alpha=0.12, linewidth=0)
ax.bar([b + 0.25 for b in bins], per_bin, color=BLUE, width=0.45)
ax.text(12.75, top * 0.93, "Trading hours", ha="center", color=GREY)
ax.set_xlim(0, 24)
ax.set_ylim(0, top)
ax.set_xticks([0, 4, 8, 12, 16, 20, 24])
ax.set_title("B. Time of publication", color=TEXT, fontsize=9, loc="left")
ax.set_xlabel("Hour of the day (New York time)", color=TEXT)
ax.set_ylabel("Number of Shorts", color=TEXT)
clean_axes(ax)
save(fig, "shorts_time")

# -----------------------------------------------------------------------------
# Figure 3: the 20 stocks with the most stock-days with a Short (final panel)
# -----------------------------------------------------------------------------
panel = pd.read_csv(os.path.join("panel_data", "final_panel.csv"), usecols=["permno", "d_short"])
link = pd.read_csv(os.path.join("constituents_data", "sp1500_crsp_link.csv"), encoding="utf-8-sig")
days = panel.groupby("permno")["d_short"].sum().reset_index()
days = days.merge(link[["permno", "company_name"]], on="permno", how="left")
days = days.sort_values(["d_short", "permno"], ascending=[False, True]).head(20)
print(days)

# shorter display names: drop legal endings such as "Inc" or "Corp"
names = []
for n in days["company_name"]:
    for ending in [" Inc", " Corp", " Co", " Ltd", " plc", " PLC"]:
        if n.endswith(ending):
            n = n[: -len(ending)]
    names.append(n)
# Alphabet has two share classes in the panel; label them
for i, p in enumerate(days["permno"]):
    if p == 90319:
        names[i] = "Alphabet (Class A)"
    if p == 14542:
        names[i] = "Alphabet (Class C)"

fig, ax = plt.subplots(figsize=(6.3, 3.6))
positions = list(range(len(names)))[::-1]
# NVIDIA and Tesla in the darker colour: together they account for 28.4% of
# all mentions in the panel (section 6.1); added 28 Dec 2026
colours = []
for n in names:
    if n in ["NVIDIA", "Tesla"]:
        colours.append(DARK)
    else:
        colours.append(BLUE)
ax.barh(positions, list(days["d_short"]), color=colours, height=0.65)
# legend (added 2 Jan 2027): two bars of length 0 (not visible), only for the colours
ax.barh([0], [0], color=DARK, label="Tesla and NVIDIA (28.4% of all mentions)")
ax.barh([0], [0], color=BLUE, label="Other stocks")
ax.legend(loc="lower right", frameon=False, labelcolor=TEXT)
ax.set_yticks(positions)
ax.set_yticklabels(names, color=TEXT)
ax.set_xlabel("Number of trading days with at least one Short", color=TEXT)
clean_axes(ax)
save(fig, "top_stocks")

# -----------------------------------------------------------------------------
# Figure 4: robustness checks as coefficient plot (95% CI, two-way clustered SE)
# Volume: 100 * (exp(b) - 1); for ln(1 + number) the effect of one Short
# instead of none is b * ln(2). Returns: percentage points.
# -----------------------------------------------------------------------------
res = pd.read_csv(os.path.join("results", "regressions_main.csv"))

specs = [("Main model", "Main, {o}", 1),
         ("R1: without earnings days", "R1 no earnings days, {o}", 1),
         ("R2: per additional Short", "R2 count, {o}", 1),
         ("R2: ln(1+n), one vs. no Short", "R2 log, {o}", math.log(2)),
         ("R3: single-firm Shorts", "R3 single vs multi, {o} [d_short_single]", 1),
         ("R3: multi-firm Shorts", "R3 single vs multi, {o} [d_short_multi]", 1),
         ("R4: without tags", "R4 no tags, {o}", 1),
         ("R5: 60-day benchmark", "R5 60 days, {o}", 1),
         ("R6: 252-day benchmark", "R6 252 days, {o}", 1)]
panels = [("volume, day t", "A. Abnormal volume, day t", "Difference in turnover (%)"),
          ("volume, day t+1", "B. Abnormal volume, day t+1", "Difference in turnover (%)"),
          ("return, day t", "C. Abnormal return, day t", "Percentage points"),
          ("return, day t+1", "D. Abnormal return, day t+1", "Percentage points")]

fig, axes = plt.subplots(2, 2, figsize=(6.3, 5.4), sharey=True)
positions = list(range(len(specs)))[::-1]
for ax, (o, title, xlabel) in zip([axes[0][0], axes[0][1], axes[1][0], axes[1][1]], panels):
    for pos, (label, pattern, factor) in zip(positions, specs):
        row = res[res["model"] == pattern.format(o=o)]
        if len(row) == 0:
            # R5/R6 change only the volume measure -> no return models
            ax.text(0, pos, "  volume only", va="center", color=GREY, fontsize=8)
            continue
        b = row["coef"].iloc[0] * factor
        se = row["se_twoway"].iloc[0] * factor
        low, high = b - 1.96 * se, b + 1.96 * se
        if "volume" in o:
            b, low, high = [100 * (math.exp(x) - 1) for x in (b, low, high)]
        # the main model is drawn in a darker colour and with a larger marker,
        # the robustness checks in the usual blue
        if label == "Main model":
            colour, size = DARK, 6
            main_estimate = b
        else:
            colour, size = BLUE, 4
        ax.plot([low, high], [pos, pos], color=colour, linewidth=1.5)
        ax.plot([b], [pos], color=colour, marker="o", markersize=size)
    # dotted vertical line at the main estimate, to compare the checks with it
    ax.plot([main_estimate, main_estimate], [-0.5, len(specs) - 0.5],
            color=DARK, linewidth=0.8, linestyle=":")
    # zero line (no difference to other days) in black, so it stands out
    ax.plot([0, 0], [-0.5, len(specs) - 0.5], color="black", linewidth=1.2)
    ax.set_ylim(-0.5, len(specs) - 0.5)
    ax.set_title(title, color=TEXT, fontsize=9, loc="left")
    ax.set_xlabel(xlabel, color=TEXT)
    clean_axes(ax)
axes[0][0].set_yticks(positions)
axes[0][0].set_yticklabels([s[0] for s in specs], color=TEXT)
axes[1][0].set_yticks(positions)
axes[1][0].set_yticklabels([s[0] for s in specs], color=TEXT)
save(fig, "robustness")
