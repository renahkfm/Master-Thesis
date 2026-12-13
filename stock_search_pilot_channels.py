"""
Option D pilot, part 2: channel data for the NEW channels found by the pilot.

Same steps and rules as phase 3 of channel_candidates.py, so that the result is
comparable with the original channel list:
  Step 1  channel data (channels.list, 1 unit per 50 channels):
          subscribers, total uploads, upload playlist, country, description
  Step 2  for channels with >= 1,000 subscribers (or hidden count):
          all uploads published 15 Oct 2024 - 31 Mar 2026 from the upload
          playlist (max. 60 pages = 3,000 newest uploads, as before) and their
          duration (videos.list); Short = 0 s < duration <= 180 s
  Step 3  summary: how many new channels pass the automatic filters
          (>= 10 Shorts; >= 1,000 / 10,000 / 100,000 subscribers), also counted
          for the analysis period only (until 31 Dec 2025)

Uses only the general quota (10,000 units per day), NO search quota.
Results are saved per channel; when the daily quota is used up the script
stops and continues at the next start.

Before running:  export YT_API_KEY="YOUR_KEY"
Usage:           python stock_search_pilot_channels.py   (run from 02_Code)
Tools: requests + JSON, pandas, os, time, functions and string methods.
"""

import os
import time

import pandas as pd
import requests

OUT = "stock_search_data"
RAW_FILE = os.path.join(OUT, "pilot_search_raw.csv")
OLD_CHANNELS_FILE = os.path.join("candidate_data", "channels.csv")
CHANNELS_FILE = os.path.join(OUT, "pilot_new_channels.csv")       # step 1
VIDEOS_FILE = os.path.join(OUT, "pilot_new_channel_videos.csv")   # step 2, one row per video
SHORTS_FILE = os.path.join(OUT, "pilot_new_channel_shorts.csv")   # step 2, one row per channel
SUMMARY_FILE = os.path.join(OUT, "pilot_new_channels_summary.csv")

START = "2024-10-15T00:00:00Z"          # same period as the original collection
END = "2026-04-01T00:00:00Z"
ANALYSIS_END = "2026-01-01T00:00:00Z"   # analysis period ends 31 Dec 2025
MAX_PAGES = 60                          # same cap as channel_candidates.py
MIN_SUBSCRIBERS = 1000
API = "https://www.googleapis.com/youtube/v3/"

API_KEY = os.environ.get("YT_API_KEY")
if API_KEY is None:
    raise SystemExit('No API key found. Please run: export YT_API_KEY="YOUR_KEY"')


def api_get(endpoint, params):
    """One API request. Stops the script if the daily quota is used up."""
    params["key"] = API_KEY
    for attempt in range(5):
        # timeout: give up after 30 s without answer (e.g. after standby / lost
        # internet) and try again instead of waiting forever
        try:
            response = requests.get(API + endpoint, params=params, timeout=30)
        except requests.exceptions.RequestException:
            print("  No connection - waiting 60 s and trying again")
            time.sleep(60)
            continue
        data = response.json()
        if response.status_code == 200:
            return data
        reason = data["error"]["errors"][0]["reason"]
        if reason == "quotaExceeded":
            raise SystemExit("Daily quota used up - start the script again tomorrow.")
        print(f"  Error {response.status_code} ({reason}) - waiting 60 s")
        time.sleep(60)
    raise SystemExit("Request failed 5 times - please check and start again.")


def duration_seconds(text):
    """ISO 8601 duration from the API, e.g. 'PT1M5S' -> 65, 'PT45S' -> 45, 'P0D' -> 0."""
    seconds = 0
    number = ""
    in_time_part = False
    for character in text:
        if character == "T":
            in_time_part = True
        elif character.isdigit():
            number = number + character
        else:
            if number != "":
                value = int(number)
                if character == "D":
                    seconds = seconds + value * 86400
                elif character == "H" and in_time_part:
                    seconds = seconds + value * 3600
                elif character == "M" and in_time_part:
                    seconds = seconds + value * 60
                elif character == "S":
                    seconds = seconds + value
            number = ""
    return seconds


# ----------------------------------------------------------------------------
# Step 1: channel data for all new channels of the pilot
# ----------------------------------------------------------------------------
raw = pd.read_csv(RAW_FILE, dtype=str)
old = pd.read_csv(OLD_CHANNELS_FILE, dtype=str)
new_ids = sorted(set(raw["channel_id"]) - set(old["channel_id"]))
print(f"New channels found by the pilot: {len(new_ids)}")

if not os.path.exists(CHANNELS_FILE):
    rows = []
    for i in range(0, len(new_ids), 50):             # 50 channels per request
        batch = new_ids[i:i + 50]
        data = api_get("channels", {"part": "snippet,statistics,contentDetails",
                                    "id": ",".join(batch), "maxResults": 50})
        for item in data.get("items", []):
            stats = item.get("statistics", {})
            rows.append({
                "channel_id": item["id"],
                "channel_name": item["snippet"]["title"],
                "country_self_reported": item["snippet"].get("country", ""),
                "subscribers": stats.get("subscriberCount", ""),
                "subscribers_hidden": stats.get("hiddenSubscriberCount", False),
                "videos_total": stats.get("videoCount", ""),
                "uploads_playlist": item["contentDetails"]["relatedPlaylists"]["uploads"],
                "description": item["snippet"].get("description", "")})
    pd.DataFrame(rows).to_csv(CHANNELS_FILE, index=False, encoding="utf-8")
    print(f"Step 1: channel data saved for {len(rows)} channels ({CHANNELS_FILE})")

channels = pd.read_csv(CHANNELS_FILE, dtype=str)
channels["subscribers"] = pd.to_numeric(channels["subscribers"], errors="coerce")
todo = channels[(channels["subscribers"] >= MIN_SUBSCRIBERS) |
                (channels["subscribers_hidden"] == "True")]
print(f"Channels with >= {MIN_SUBSCRIBERS:,} subscribers (or hidden): {len(todo)}")

# ----------------------------------------------------------------------------
# Step 2: uploads and Shorts per channel (saved channel by channel)
# ----------------------------------------------------------------------------
done = set()
if os.path.exists(SHORTS_FILE):
    done = set(pd.read_csv(SHORTS_FILE, dtype=str)["channel_id"])

for n, (i, ch) in enumerate(todo.iterrows(), 1):
    if ch["channel_id"] in done:
        continue

    # 2a) video IDs of uploads in the period (playlist is ordered newest first)
    video_ids = []
    token = None
    pages = 0
    truncated = False
    reached_start = False
    while True:
        params = {"part": "contentDetails", "playlistId": ch["uploads_playlist"],
                  "maxResults": 50}
        if token is not None:
            params["pageToken"] = token
        data = api_get("playlistItems", params)
        pages = pages + 1
        for item in data.get("items", []):
            published = item["contentDetails"].get("videoPublishedAt", "")
            if published == "":
                continue
            if published < START:
                reached_start = True
            elif published < END:
                video_ids.append(item["contentDetails"]["videoId"])
        token = data.get("nextPageToken")
        if reached_start or token is None:
            break
        if pages >= MAX_PAGES:
            truncated = True
            break

    # 2b) duration and title of these videos (50 per request)
    rows = []
    for k in range(0, len(video_ids), 50):
        data = api_get("videos", {"part": "contentDetails,snippet",
                                  "id": ",".join(video_ids[k:k + 50])})
        for item in data.get("items", []):
            seconds = duration_seconds(item["contentDetails"]["duration"])
            rows.append({"video_id": item["id"], "channel_id": ch["channel_id"],
                         "published_at_utc": item["snippet"]["publishedAt"],
                         "duration_seconds": seconds,
                         "is_short_le_180s": (seconds > 0) and (seconds <= 180),
                         "title": item["snippet"]["title"]})
    videos = pd.DataFrame(rows)
    if len(videos) > 0:
        videos.to_csv(VIDEOS_FILE, mode="a", index=False,
                      header=not os.path.exists(VIDEOS_FILE), encoding="utf-8")
        shorts = videos[videos["is_short_le_180s"]]
        n_shorts = len(shorts)
        n_shorts_analysis = (shorts["published_at_utc"] < ANALYSIS_END).sum()
    else:
        n_shorts = 0
        n_shorts_analysis = 0

    pd.DataFrame([{"channel_id": ch["channel_id"], "videos_in_period": len(videos),
                   "shorts_up_to_180s": n_shorts,
                   "shorts_until_2025_12_31": n_shorts_analysis,
                   "uploads_truncated": truncated}]).to_csv(
        SHORTS_FILE, mode="a", index=False, header=not os.path.exists(SHORTS_FILE),
        encoding="utf-8")
    print(f"{n}/{len(todo)} {ch['channel_name'][:40]:40} {n_shorts:5} Shorts"
          + ("  (truncated)" if truncated else ""))

# ----------------------------------------------------------------------------
# Step 3: summary
# ----------------------------------------------------------------------------
shorts = pd.read_csv(SHORTS_FILE)
d = channels.merge(shorts, on="channel_id", how="left")
summary = []
for threshold in [1000, 10000, 100000]:
    subs_ok = d["subscribers"] >= threshold
    summary.append({
        "min_subscribers": threshold,
        "channels": int(subs_ok.sum()),
        "with_10_shorts_until_2026_03_31": int((subs_ok & (d["shorts_up_to_180s"] >= 10)).sum()),
        "with_10_shorts_until_2025_12_31": int((subs_ok & (d["shorts_until_2025_12_31"] >= 10)).sum()),
        "truncated": int((subs_ok & (d["uploads_truncated"] == True)).sum())})
summary = pd.DataFrame(summary)
summary.to_csv(SUMMARY_FILE, index=False, encoding="utf-8-sig")
print(f"\nNew channels in total: {len(channels)}")
print(summary.to_string(index=False))
print(f"\nSaved: {CHANNELS_FILE}, {VIDEOS_FILE}, {SHORTS_FILE}, {SUMMARY_FILE}")
