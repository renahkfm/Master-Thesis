"""
Re-collection of truncated channels of the final sample (keyword list),
point 12b of the to-do list (26 Nov 2026; protocol section 5).

Why: channel_candidates.py read at most 60 pages (= 3,000 newest uploads) of
each channel's upload playlist. For very active channels this cap was reached
before the start of the analysis period (15 Oct 2024), so part of their Shorts
in the period is missing. 7 of the 207 final channels are affected
(coding/final_channels_keyword_list.csv, uploads_truncated = "yes").

What this script does (same rules as new_channel_uploads.py, but WITHOUT the
60-page cap and only for these 7 channels):
  Step 1  upload playlist of each channel (channels.list, 1 unit per channel)
  Step 2  all uploads of the analysis period 15 Oct 2024 - 31 Dec 2025
          (playlistItems, 1 unit per page of 50 uploads), then the video
          details incl. player size = aspect ratio (videos.list, 1 unit per
          50 videos)
  Results are saved channel by channel; a channel that is done is skipped
  at the next start.

Quota (own estimate from candidate_data/truncated_channels.csv): the 7
channels have about 81,000 uploads in total -> at most about 3,300 units
if every page had to be read; probably much less.

Output (new files; channel_videos_v5.csv is NOT changed):
  candidate_data/truncated_recollected_videos.csv    one row per video
  candidate_data/truncated_recollected_aspect.csv    player size per video
  candidate_data/truncated_recollected_channels.csv  one row per channel
Duplicates with channel_videos_v5.csv (videos already collected) are removed
later by video_id, when the files are combined for the stock-mention matching.

Before running:  export YT_API_KEY="YOUR_KEY"
Usage:           python recollect_truncated.py      (run from 02_Code)
                 Run it BEFORE new_channel_uploads.py on the same day.
Tools: requests + JSON, pandas, os, time, functions (course).
"""

import os
import time
from datetime import datetime, timezone

import pandas as pd
import requests

FINAL_FILE = os.path.join("coding", "final_channels_keyword_list.csv")
OUT = "candidate_data"
VIDEOS_FILE = os.path.join(OUT, "truncated_recollected_videos.csv")
ASPECT_FILE = os.path.join(OUT, "truncated_recollected_aspect.csv")
CHANNELS_FILE = os.path.join(OUT, "truncated_recollected_channels.csv")

START = "2024-10-15T00:00:00Z"     # analysis period
END = "2026-01-01T00:00:00Z"       # first moment AFTER the period
SAFETY_PAGES = 1000                # only against an endless loop (= 50,000 uploads);
                                   # NOT a sampling cap
API = "https://www.googleapis.com/youtube/v3/"

API_KEY = os.environ.get("YT_API_KEY")
if API_KEY is None:
    raise SystemExit('No API key found. Please run: export YT_API_KEY="YOUR_KEY"')


def api_get(endpoint, params):
    """One API request (same function as in new_channel_uploads.py).
    Stops the script if the daily quota is used up."""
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
            return {"items": []}
        print(f"  Error {response.status_code} ({reason}) - waiting 60 s")
        time.sleep(60)
    raise SystemExit("Request failed 5 times - please check and start again.")


def duration_seconds(text):
    """ISO 8601 duration, e.g. 'PT1M5S' -> 65 (same function as in new_channel_uploads.py)."""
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
# Step 1: the 7 truncated channels of the final sample and their upload playlists
# ----------------------------------------------------------------------------
final = pd.read_csv(FINAL_FILE, dtype=str)
todo = final[final["uploads_truncated"] == "yes"]
print(f"Truncated channels in the final sample: {len(todo)}")

done = set()
if os.path.exists(CHANNELS_FILE):
    done = set(pd.read_csv(CHANNELS_FILE, dtype=str)["channel_id"])

for n, (i, ch) in enumerate(todo.iterrows(), 1):
    if ch["channel_id"] in done:
        print(f"{n}/{len(todo)} {str(ch['channel_name'])[:40]:40} already done")
        continue

    # channels.list returns the ID of the channel's upload playlist
    info = api_get("channels", {"part": "contentDetails", "id": ch["channel_id"]})
    if len(info.get("items", [])) == 0:
        print(f"{n}/{len(todo)} {str(ch['channel_name'])[:40]:40} NOT RETURNED BY API")
        continue
    playlist = info["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]

    # ------------------------------------------------------------------------
    # Step 2a: video IDs of uploads in the period (playlist is newest first)
    # ------------------------------------------------------------------------
    video_ids = []
    token = None
    pages = 0
    reached_start = False
    stopped_by_safety = False
    while True:
        params = {"part": "contentDetails", "playlistId": playlist, "maxResults": 50}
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
        if pages >= SAFETY_PAGES:
            stopped_by_safety = True
            break
        if pages % 50 == 0:
            print(f"    ... {pages} pages read")

    # ------------------------------------------------------------------------
    # Step 2b: details of these videos (50 per request), incl. aspect ratio
    # ------------------------------------------------------------------------
    retrieved = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = []
    aspect_rows = []
    for k in range(0, len(video_ids), 50):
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

    # complete = the playlist reached a video published before 15 Oct 2024.
    # If the playlist ended earlier (token None without reaching the start),
    # YouTube did not return older uploads -> still incomplete, to be reported.
    complete = reached_start
    pd.DataFrame([{"channel_id": ch["channel_id"], "retrieved_utc": retrieved,
                   "pages": pages, "videos_in_period": len(videos),
                   "shorts_up_to_180s": n_shorts, "reached_period_start": complete,
                   "stopped_by_safety_limit": stopped_by_safety}]).to_csv(
        CHANNELS_FILE, mode="a", index=False, header=not os.path.exists(CHANNELS_FILE),
        encoding="utf-8")
    print(f"{n}/{len(todo)} {str(ch['channel_name'])[:40]:40} {pages:4} pages, "
          f"{n_shorts:5} Shorts <= 180 s"
          + ("" if complete else "  (period start NOT reached - check)"))

print("\nDone. Next steps: combine with channel_videos_v5.csv, rerun the stock-mention "
      "matching and final_sample_check.py (to be prepared).")
