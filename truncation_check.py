"""
Truncation check: which channels were cut off by the 60-page cap
(MAX_UPLOAD_PAGES) before the period start (15 Oct 2024) was reached?

Reads ONLY local files (no API call, no API key, no quota).
Output: candidate_data/truncated_channels.csv (one row per truncated channel)

Columns
  oldest_video_reached_utc : oldest in-period video that WAS collected;
                             videos between START and this date are missing
  share_period_covered     : (END - oldest reached) / (END - START)
  est_missing_videos       : ESTIMATE, assumes the channel uploaded at the same
                             rate before the oldest reached date as after it
  est_extra_units          : ESTIMATE of quota units to complete the channel
                             (playlist pages + videos.list calls, 1 unit each)

Usage:  python truncation_check.py      (run from 02_Code)
"""

import math
import os

import pandas as pd

OUT = "candidate_data"
START = pd.Timestamp("2024-10-15", tz="UTC")
END = pd.Timestamp("2026-04-01", tz="UTC")

sh = pd.read_csv(os.path.join(OUT, "channel_shorts_v5.csv")).drop_duplicates(
    "channel_id", keep="last")
ch = pd.read_csv(os.path.join(OUT, "channels.csv"),
                 usecols=["channel_id", "channel_name", "subscribers",
                          "videos_total", "country_self_reported"])
vid = pd.read_csv(os.path.join(OUT, "channel_videos_v5.csv"),
                  usecols=["channel_id", "video_id", "published_at_utc"])
vid = vid.drop_duplicates("video_id")
vid["pub"] = pd.to_datetime(vid["published_at_utc"], utc=True, errors="coerce")

tr = sh[sh["uploads_truncated"] == True].merge(ch, on="channel_id", how="left")
agg = vid.groupby("channel_id")["pub"].agg(["min", "count"]).rename(
    columns={"min": "oldest", "count": "videos_collected"})
tr = tr.merge(agg, left_on="channel_id", right_index=True, how="left")

period_days = (END - START).days
covered_days = (END - tr["oldest"]).dt.total_seconds() / 86400
tr["share_period_covered"] = (covered_days / period_days).round(3)
rate = tr["videos_collected"] / covered_days.clip(lower=1)
missing_days = (tr["oldest"] - START).dt.total_seconds() / 86400
tr["est_missing_videos"] = (rate * missing_days).round(0)
tr["est_extra_units"] = tr["est_missing_videos"].apply(
    lambda n: 2 * math.ceil(n / 50) if pd.notna(n) else None)
tr["oldest_video_reached_utc"] = tr["oldest"].dt.strftime("%Y-%m-%d")
tr["channel_url"] = "https://www.youtube.com/channel/" + tr["channel_id"]

cols = ["channel_name", "subscribers", "videos_total", "country_self_reported",
        "videos_collected", "shorts_up_to_180s", "oldest_video_reached_utc",
        "share_period_covered", "est_missing_videos", "est_extra_units",
        "channel_url", "channel_id"]
tr = tr[cols].sort_values("subscribers", ascending=False)
tr.to_csv(os.path.join(OUT, "truncated_channels.csv"), index=False,
          encoding="utf-8-sig")

print(f"Truncated channels: {len(tr)}")
print(f"Median share of period covered: {tr['share_period_covered'].median():.2f}")
print(f"Estimated missing videos (sum): {tr['est_missing_videos'].sum():,.0f}")
print(f"Estimated extra quota units (sum): {tr['est_extra_units'].sum():,.0f}")
print("\nTop 25 by subscribers:")
pd.set_option("display.width", 200)
print(tr[["channel_name", "subscribers", "videos_collected", "shorts_up_to_180s",
          "share_period_covered", "est_extra_units"]].head(25).to_string(index=False))
print(f"\nFull list: {OUT}/truncated_channels.csv")
