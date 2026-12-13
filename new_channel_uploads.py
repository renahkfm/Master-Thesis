"""
Option D, step 3: uploads of the NEW channels found by the stock-specific
searches, after the content pre-filter (decision 19 Nov 2026).

Which channels (Step 1, no API call):
  - channel data from channel_stats.py (stock_search_data/full_channels.csv)
  - >= 1,000 subscribers or hidden subscriber count (codebook section 2)
  - NOT already collected before (old channel list candidate_data/channels.csv,
    option-D pilot stock_search_data/pilot_new_channels.csv)
  - pre-filter C: a finance keyword in the channel name or channel description
    (stock, invest, trading, trader, market, dividend, financ*, wall street,
    portfolio, wealth, money, option, shares, equit*). No country criterion
    (decision 6 Oct 2026); self-reported country = US is kept as a flag for
    robustness R4.
  Literature: Campbell et al. (2026, p. 12) keep channels whose description
  matches "invest*"; A. J. Black (2026, p. 32) identifies finfluencer channels
  from the channel title, description and keywords.

What is collected (Step 2), same rules as channel_candidates.py / the pilot:
  - all uploads published in the analysis period 15 Oct 2024 - 31 Dec 2025
    from the upload playlist (max. 60 pages = 3,000 newest uploads)
  - per video: publication time, duration, Short flag (0 s < duration <= 180 s),
    title, description, tags, views/likes/comments at retrieval
    (title, description and tags are needed for the stock-mention matching)

Uses only the general quota (10,000 units per day), NO search quota.
Results are saved channel by channel; when the daily quota is used up the
script stops and continues at the next start.

Before running:  export YT_API_KEY="YOUR_KEY"
Usage:           python new_channel_uploads.py      (run from 02_Code)
Tools: requests + JSON, pandas, re, os, time, functions and string methods.
"""

import os
import re
import time
from datetime import datetime, timezone

import pandas as pd
import requests

OUT = "stock_search_data"
STATS_FILE = os.path.join(OUT, "full_channels.csv")                # from channel_stats.py
OLD_CHANNELS_FILE = os.path.join("candidate_data", "channels.csv")
PILOT_CHANNELS_FILE = os.path.join(OUT, "pilot_new_channels.csv")
LIST_FILE = os.path.join(OUT, "new_channels_prefiltered.csv")       # step 1
VIDEOS_FILE = os.path.join(OUT, "new_channel_videos.csv")           # step 2, one row per video
SHORTS_FILE = os.path.join(OUT, "new_channel_shorts.csv")           # step 2, one row per channel
# player size = aspect ratio of the video (added 19 Nov 2026; own file, because
# the first 431 channels were collected without it -> short_aspect_ratio.py)
ASPECT_FILE = os.path.join(OUT, "new_channel_video_aspect.csv")

START = "2024-10-15T00:00:00Z"     # analysis period
END = "2026-01-01T00:00:00Z"       # first moment AFTER the period
MAX_PAGES = 60                     # same cap as channel_candidates.py
MIN_SUBSCRIBERS = 1000
API = "https://www.googleapis.com/youtube/v3/"
KEYWORDS = re.compile(r"stock|invest|trading|trader|market|dividend|financ|wall street|"
                      r"portfolio|wealth|money|option|shares|equit", re.IGNORECASE)


def api_get(endpoint, params):
    """One API request. Stops the script if the daily quota is used up."""
    params["key"] = API_KEY
    for attempt in range(5):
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
        if reason == "playlistNotFound":
            return {"items": []}                   # channel without upload playlist
        print(f"  Error {response.status_code} ({reason}) - waiting 60 s")
        time.sleep(60)
    raise SystemExit("Request failed 5 times - please check and start again.")


def duration_seconds(text):
    """ISO 8601 duration from the API, e.g. 'PT1M5S' -> 65, 'PT45S' -> 45, 'P0D' -> 0
    (same function as in stock_search_pilot_channels.py)."""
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
# Step 1: list of channels to collect (made once and saved, so it never changes)
# ----------------------------------------------------------------------------
if not os.path.exists(LIST_FILE):
    ch = pd.read_csv(STATS_FILE, dtype=str)
    ch = ch[ch["description"] != "NOT RETURNED BY API"].copy()
    ch["subscribers_num"] = pd.to_numeric(ch["subscribers"], errors="coerce")
    known = (set(pd.read_csv(OLD_CHANNELS_FILE, usecols=["channel_id"], dtype=str)["channel_id"]) |
             set(pd.read_csv(PILOT_CHANNELS_FILE, usecols=["channel_id"], dtype=str)["channel_id"]))
    n_all = len(ch)
    ch = ch[(ch["subscribers_num"] >= MIN_SUBSCRIBERS) | (ch["subscribers_hidden"] == "True")]
    n_subs = len(ch)
    ch = ch[~ch["channel_id"].isin(known)]
    n_new = len(ch)
    text = ch["channel_name"].fillna("") + " " + ch["description"].fillna("")
    ch["prefilter_keyword"] = text.str.contains(KEYWORDS)
    ch["country_us"] = ch["country_self_reported"] == "US"          # for R4
    ch = ch[ch["prefilter_keyword"]].drop(columns="subscribers_num")
    # line breaks inside descriptions would break the CSV file -> spaces
    ch["description"] = ch["description"].fillna("").str.replace(r"[\r\n]+", " ", regex=True)
    ch.to_csv(LIST_FILE, index=False, encoding="utf-8")
    print(f"Channel list made: {n_all:,} channels with data -> {n_subs:,} with >= 1,000 "
          f"subscribers (or hidden) -> {n_new:,} not collected before -> "
          f"{len(ch):,} with a finance keyword (saved: {LIST_FILE})")

todo = pd.read_csv(LIST_FILE, dtype=str)

API_KEY = os.environ.get("YT_API_KEY")
if API_KEY is None:
    raise SystemExit('No API key found. Please run: export YT_API_KEY="YOUR_KEY"')

# ----------------------------------------------------------------------------
# Step 2: uploads per channel (saved channel by channel)
# ----------------------------------------------------------------------------
done = set()
if os.path.exists(SHORTS_FILE):
    done = set(pd.read_csv(SHORTS_FILE, dtype=str)["channel_id"])
print(f"Channels to collect: {len(todo):,} | already done: {len(done & set(todo['channel_id'])):,}")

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

    # 2b) details of these videos (50 per request)
    retrieved = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = []
    aspect_rows = []
    for k in range(0, len(video_ids), 50):
        # "player" with maxWidth returns the size of the embedded player, which
        # follows the video's aspect ratio (API docs: player.embedHeight/
        # embedWidth, only if the aspect ratio is known). Same quota cost.
        data = api_get("videos", {"part": "contentDetails,snippet,statistics,player",
                                  "id": ",".join(video_ids[k:k + 50]),
                                  "maxWidth": 1000})
        for item in data.get("items", []):
            seconds = duration_seconds(item["contentDetails"]["duration"])
            stats = item.get("statistics", {})
            rows.append({"retrieved_utc": retrieved, "video_id": item["id"],
                         "channel_id": ch["channel_id"],
                         "published_at_utc": item["snippet"]["publishedAt"],
                         "duration_seconds": seconds,
                         "is_short_le_180s": (seconds > 0) and (seconds <= 180),
                         "title": item["snippet"]["title"],
                         "description": item["snippet"].get("description", ""),
                         "tags": "|".join(item["snippet"].get("tags", [])),
                         "view_count": stats.get("viewCount", ""),
                         "like_count": stats.get("likeCount", ""),
                         "comment_count": stats.get("commentCount", "")})
            player = item.get("player", {})
            aspect_rows.append({"video_id": item["id"],
                                "embed_width": player.get("embedWidth", ""),
                                "embed_height": player.get("embedHeight", "")})
    videos = pd.DataFrame(rows)
    if len(aspect_rows) > 0:
        pd.DataFrame(aspect_rows).to_csv(ASPECT_FILE, mode="a", index=False,
                                         header=not os.path.exists(ASPECT_FILE),
                                         encoding="utf-8")
    n_shorts = 0
    if len(videos) > 0:
        videos.to_csv(VIDEOS_FILE, mode="a", index=False,
                      header=not os.path.exists(VIDEOS_FILE), encoding="utf-8")
        n_shorts = int(videos["is_short_le_180s"].sum())

    # one row per channel; written only after all its videos are saved
    pd.DataFrame([{"channel_id": ch["channel_id"], "retrieved_utc": retrieved,
                   "videos_in_period": len(videos), "shorts_up_to_180s": n_shorts,
                   "uploads_truncated": truncated, "pages": pages}]).to_csv(
        SHORTS_FILE, mode="a", index=False, header=not os.path.exists(SHORTS_FILE),
        encoding="utf-8")
    print(f"{n}/{len(todo)} {str(ch['channel_name'])[:40]:40} {n_shorts:5} Shorts"
          + ("  (truncated)" if truncated else ""))

# ----------------------------------------------------------------------------
# Step 3: overview (no channel is dropped here)
# ----------------------------------------------------------------------------
s = pd.read_csv(SHORTS_FILE)
d = todo.merge(s, on="channel_id")
d["subscribers"] = pd.to_numeric(d["subscribers"], errors="coerce")
print(f"\nChannels collected: {len(d):,} of {len(todo):,}")
for threshold in [1000, 10000, 100000]:
    ok = d["subscribers"] >= threshold
    print(f">= {threshold:>7,} subscribers: {ok.sum():,} channels, "
          f"{(ok & (d['shorts_up_to_180s'] >= 10)).sum():,} with >= 10 Shorts, "
          f"{(ok & (d['uploads_truncated'] == True)).sum():,} truncated")
