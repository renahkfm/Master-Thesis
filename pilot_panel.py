"""
Pilot panel: link YouTube Shorts to CRSP stocks (first version, for discussion)

What this script does
  Step 1  Ticker of each of the 1,506 stocks on 15 Oct 2024 (from CRSP)
  Step 2  Trading days of the analysis period and a rule that assigns every
          calendar time to a trading day
  Step 3  Reads all Shorts of the 1,697 processed channels (in chunks) and
          finds cashtags ("$AAPL") of our 1,506 stocks in title, description
          and tags -> one row per Short x mentioned stock
  Step 4  Builds the stock x trading-day panel (CRSP rows of our stocks) and
          adds the number of Shorts per stock-day (0 if none)
  Step 5  Prints descriptive statistics and saves the files

PILOT ONLY - important limitations
  - Shorts of ALL 1,697 processed channels are used, because the manual
    channel coding is not finished (many channels are not finfluencers).
  - Only cashtags count (the most reliable rule). Company names and tickers
    without "$" are NOT matched yet -> mentions are undercounted.
  - Ticker as of 15 Oct 2024; later ticker changes are not followed.

Usage:  python pilot_panel.py      (run from 02_Code; takes a few minutes)
Output: folder "panel_data":
        pilot_short_mentions.csv   one row per Short x mentioned stock
        pilot_panel.csv            one row per stock x trading day
        pilot_top_stocks.csv       most mentioned stocks
        crsp_history.csv           CRSP volume/returns of our stocks from Jan 2023
                                   (for abnormal volume, added 11 Nov 2026)
        folder "plots":
        plotP1_share_days_with_short.png   share of stock-days with a Short
        plotP2_top_stocks.png              15 most mentioned stocks

Tools: pandas, loops, string methods (course). Not covered in the courses:
reading a CSV file in chunks (chunksize) and pd.Timedelta (subtracting hours
from a time); both are explained where they are used.
"""

import os

import matplotlib.pyplot as plt
import pandas as pd

CRSP_FILE = os.path.join("..", "01_Data", "Original Data", "WRDS_14-10-2026.csv")
LINK_FILE = os.path.join("constituents_data", "sp1500_crsp_link.csv")
VIDEO_FILE = os.path.join("candidate_data", "channel_videos_v5.csv")
OUT = "panel_data"
START = "2024-10-15"
END = "2025-12-31"
os.makedirs(OUT, exist_ok=True)

# ----------------------------------------------------------------------------
# Step 1: stocks of the universe with their CRSP data and ticker on 15 Oct 2024
# ----------------------------------------------------------------------------
link = pd.read_csv(LINK_FILE, encoding="utf-8-sig")
link = link[["permno", "sp_index", "company_name"]]

# CRSP daily file: only the columns we need (the file is about 1.2 GB)
# vwretd = CRSP value-weighted market return (needed for the abnormal return)
crsp = pd.read_csv(CRSP_FILE, usecols=["PERMNO", "DlyCalDt", "Ticker", "DlyVol", "DlyRet", "vwretd", "ShrOut"])
crsp = crsp.rename(columns={"PERMNO": "permno", "DlyCalDt": "date", "Ticker": "ticker",
                            "DlyVol": "vol", "DlyRet": "ret", "ShrOut": "shrout"})
crsp = crsp[crsp["permno"].isin(link["permno"])]
crsp = crsp.drop_duplicates()                   # known WRDS duplicates

# ticker of each stock on 15 Oct 2024 (start of the analysis period)
tick = crsp[crsp["date"] == START][["permno", "ticker"]]
tick = tick.drop_duplicates("permno")
print(f"Stocks with a ticker on {START}: {tick['ticker'].notna().sum()} of {len(link)}")

# dictionary: ticker -> permno (used to look up cashtags quickly)
ticker_to_permno = {}
for i, row in tick.iterrows():
    if pd.notna(row["ticker"]):
        ticker_to_permno[row["ticker"]] = row["permno"]

# Step 1b (added 11 Nov 2026): share classes whose CRSP ticker has no class letter.
# CRSP gives BRK (Berkshire class B), BF (Brown-Forman B), MOG (Moog A) and CWEN
# for BOTH Clearway classes. Finfluencers write e.g. "$BRK.B", so we add the usual
# spellings from a hand-made table (trading symbols checked in the CRSP Names file).
# The table also fixes CWEN: "$CWEN" = class C, "$CWEN.A" = class A.
aliases = pd.read_csv(os.path.join("constituents_data", "ticker_aliases.csv"))
for i, row in aliases.iterrows():
    ticker_to_permno[row["alias"]] = row["permno"]
print(f"Tickers incl. {len(aliases)} share-class spellings: {len(ticker_to_permno)}")

# ----------------------------------------------------------------------------
# Step 2: trading days and the rule "which trading day does a Short count for?"
# ----------------------------------------------------------------------------
# trading days of the analysis period = all dates in CRSP (sorted)
trading_days = sorted(crsp[(crsp["date"] >= START) & (crsp["date"] <= END)]["date"].unique())
print(f"Trading days: {len(trading_days)} ({trading_days[0]} to {trading_days[-1]})")

# For every calendar day: the first trading day on or after that day.
# (a Short published on a Saturday counts for the following Monday)
next_trading_day = {}
all_days = pd.date_range("2024-10-01", "2026-01-10").strftime("%Y-%m-%d")
for day in all_days:
    for td in trading_days:
        if td >= day:
            next_trading_day[day] = td
            break

# Rule (proposed): a Short published at or after 16:00 New York time
# (market close) counts for the NEXT trading day.
# YouTube gives the time in UTC. New York is UTC-4 in summer time and UTC-5 in
# winter time. US summer time: until 3 Nov 2024 06:00 UTC, from 9 Mar 2025
# 07:00 UTC until 2 Nov 2025 06:00 UTC.
def trading_day_of(published_utc):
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
    return next_trading_day.get(ny_day)        # None if outside the period

# ----------------------------------------------------------------------------
# Step 3: find cashtags of our stocks in all Shorts
# ----------------------------------------------------------------------------
def find_cashtags(text):
    """Return the set of our tickers that appear as cashtags ("$AAPL") in a text."""
    found = set()
    for word in text.split():                  # split the text at spaces
        word = word.lstrip("([{'\"")           # remove brackets in front, e.g. "($O)"
        if word.startswith("$") and len(word) > 1:
            # remove punctuation at the end, e.g. "$AAPL," or "$TSLA!"
            word = word.rstrip(".,;:!?)]}'\"")
            ticker = word[1:]                  # "$AAPL" -> "AAPL"
            # only upper-case cashtags count (decision log 6 Oct, rule (b)):
            # the pilot showed false matches such as "$Plus Trades" (channel
            # name, not ePlus) or "$o" (cut-off text, not Realty Income)
            if ticker in ticker_to_permno:
                found.add(ticker)
    return found

rows = []
n_shorts = 0
n_shorts_with_match = 0

# The video file is about 1 GB. chunksize = read it in pieces of 50,000 rows,
# so that the computer does not run out of memory.
cols = ["video_id", "channel_id", "published_at_utc", "is_short_le_180s",
        "title", "description", "tags"]
for chunk in pd.read_csv(VIDEO_FILE, usecols=cols, chunksize=50000):
    chunk = chunk[chunk["is_short_le_180s"] == True]
    chunk = chunk[(chunk["published_at_utc"] >= START) &
                  (chunk["published_at_utc"] < "2026-01-01")]
    for i, v in chunk.iterrows():
        n_shorts = n_shorts + 1
        # put title, description and tags together (tags are separated by "|")
        text = ""
        for col in ["title", "description", "tags"]:
            if pd.notna(v[col]):
                text = text + " " + str(v[col]).replace("|", " ")
        tickers = find_cashtags(text)
        if len(tickers) == 0:
            continue
        n_shorts_with_match = n_shorts_with_match + 1
        day = trading_day_of(v["published_at_utc"])
        for t in tickers:
            rows.append({"video_id": v["video_id"], "channel_id": v["channel_id"],
                         "published_at_utc": v["published_at_utc"],
                         "trading_day": day, "ticker": t,
                         "permno": ticker_to_permno[t],
                         "n_stocks_in_short": len(tickers)})
    print(f"  ... {n_shorts:,} Shorts checked")

mentions = pd.DataFrame(rows)
mentions = mentions[mentions["trading_day"].notna()]
mentions.to_csv(os.path.join(OUT, "pilot_short_mentions.csv"), index=False)

print(f"\nShorts in the analysis period: {n_shorts:,}")
print(f"Shorts with >= 1 cashtag of our stocks: {n_shorts_with_match:,} "
      f"({100 * n_shorts_with_match / n_shorts:.2f} %)")
print(f"Short x stock mentions: {len(mentions):,}")
print(f"Channels with >= 1 mention: {mentions['channel_id'].nunique():,}")
print(f"Stocks mentioned at least once: {mentions['permno'].nunique():,} of {len(link)}")

# ----------------------------------------------------------------------------
# Step 4: stock x trading-day panel
# ----------------------------------------------------------------------------
# count Shorts and channels per stock and trading day
per_day = mentions.groupby(["permno", "trading_day"]).agg(
    n_shorts=("video_id", "nunique"),
    n_channels=("channel_id", "nunique")).reset_index()
per_day = per_day.rename(columns={"trading_day": "date"})

# all CRSP stock-days of our stocks in the analysis period (incl. days without Shorts)
panel = crsp[(crsp["date"] >= START) & (crsp["date"] <= END)][["permno", "date", "vol", "ret", "vwretd"]]
panel = panel.merge(link[["permno", "sp_index"]], on="permno", how="left")
panel = panel.merge(per_day, on=["permno", "date"], how="left")

# stock-days without a Short get 0 instead of an empty value
panel["n_shorts"] = panel["n_shorts"].fillna(0).astype(int)
panel["n_channels"] = panel["n_channels"].fillna(0).astype(int)
panel["short_d"] = (panel["n_shorts"] >= 1).astype(int)
panel = panel.sort_values(["permno", "date"])
panel.to_csv(os.path.join(OUT, "pilot_panel.csv"), index=False)

# Added 11 Nov 2026 (look-ahead fix): the same CRSP columns for ALL downloaded
# days (from Jan 2023), i.e. also BEFORE the analysis period. The "normal" volume
# of a stock is computed only from past days (preliminary_comparison.py), so the
# first days of the analysis period need trading days from before 15 Oct 2024.
# shrout = shares outstanding (in thousands, CRSP); needed for turnover
history = crsp[crsp["date"] <= END][["permno", "date", "vol", "ret", "vwretd", "shrout"]]
history = history.sort_values(["permno", "date"])
history.to_csv(os.path.join(OUT, "crsp_history.csv"), index=False)
print(f"CRSP history saved: {len(history):,} stock-days "
      f"({history['date'].min()} to {history['date'].max()})")

# ----------------------------------------------------------------------------
# Step 5: descriptive statistics
# ----------------------------------------------------------------------------
print(f"\nPanel: {len(panel):,} stock-days ({panel['permno'].nunique()} stocks)")

# stock-days with 0 / 1 / 2-5 / more than 5 Shorts
groups = []
for n in panel["n_shorts"]:
    if n == 0:
        groups.append("0")
    elif n == 1:
        groups.append("1")
    elif n <= 5:
        groups.append("2-5")
    else:
        groups.append(">5")
panel["group"] = groups
print("\nStock-days by number of Shorts:")
print(panel["group"].value_counts().reindex(["0", "1", "2-5", ">5"]))

# by segment: share of stock-days with at least one Short
seg = panel.groupby("sp_index").agg(stock_days=("short_d", "size"),
                                    days_with_short=("short_d", "sum"),
                                    stocks=("permno", "nunique"))
mentioned = panel[panel["short_d"] == 1].groupby("sp_index")["permno"].nunique()
seg["stocks_ever_mentioned"] = mentioned
seg["share_days_with_short_pct"] = (100 * seg["days_with_short"] / seg["stock_days"]).round(2)
pd.set_option("display.width", 200)
pd.set_option("display.max_columns", None)
print("\nBy segment:")
print(seg)

# most mentioned stocks
top = panel.groupby("permno").agg(n_shorts=("n_shorts", "sum"),
                                  days_with_short=("short_d", "sum")).reset_index()
top = top.merge(tick, on="permno", how="left").merge(link, on="permno", how="left")
top = top.sort_values("n_shorts", ascending=False)
top.to_csv(os.path.join(OUT, "pilot_top_stocks.csv"), index=False)
print("\nTop 15 stocks by number of Shorts:")
print(top.head(15)[["ticker", "company_name", "sp_index", "n_shorts", "days_with_short"]].to_string(index=False))

# ----------------------------------------------------------------------------
# Step 6: plots (saved in the folder "plots")
# ----------------------------------------------------------------------------
os.makedirs("plots", exist_ok=True)

# Plot P1: share of stock-days with at least one Short, by segment
labels = {"SP500": "S&P 500", "SP400": "S&P MidCap 400", "SP600": "S&P SmallCap 600"}
segments = ["SP500", "SP400", "SP600"]
shares = []
for s in segments:
    shares.append(seg.loc[s, "share_days_with_short_pct"])

plt.figure(figsize=(7, 4))
plt.bar([labels[s] for s in segments], shares, color="steelblue")
# write the value above each bar
for i in range(len(shares)):
    plt.text(i, shares[i] + 0.02, f"{shares[i]:.2f} %", ha="center")
plt.ylim(0, max(shares) * 1.15)        # some space above the highest bar for the label
plt.ylabel("Stock-days with >= 1 Short (%)")
plt.title("Pilot panel: share of stock-days with a Short mention")
plt.tight_layout()
plt.savefig(os.path.join("plots", "plotP1_share_days_with_short.png"), dpi=200)
plt.close()
print("\nPlot P1 saved")

# Plot P2: the 15 most mentioned stocks
top15 = top.head(15)
plt.figure(figsize=(8, 5))
# [::-1] so that the most mentioned stock is shown at the top
plt.barh(top15["ticker"][::-1], top15["n_shorts"][::-1], color="steelblue")
plt.xlabel("Number of Shorts mentioning the stock (cashtag)")
plt.title("Pilot panel: 15 most mentioned stocks")
plt.tight_layout()
plt.savefig(os.path.join("plots", "plotP2_top_stocks.png"), dpi=200)
plt.close()
print("Plot P2 saved")
