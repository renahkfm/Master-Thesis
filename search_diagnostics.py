"""
Search diagnostics: what does the YouTube search actually return?

Answers the supervisor's first question with data:
  Test A (depth):   For a few fixed test queries, page through ALL result pages
                    (max. 10 x 50) and record how many videos are returned
                    compared with YouTube's own (approximate) totalResults.
  Test B (stability): Compare page 1 of each test query today with page 1 of the
                    SAME query stored in search_raw.csv from the original run
                    (Jaccard similarity of video IDs).
  Test C (duration): How many of the returned videos are Shorts (<= 180 s)?
                    The search filter videoDuration="short" means "< 4 minutes".

Quota: at most 10 search calls per test query (3 queries -> max. 30 of the
100 daily search calls) plus a few videos.list calls (1 unit per 50 videos).
Run it on a day when the channel script does not need search quota.

Usage (same terminal setup as channel_candidates.py):
    python search_diagnostics.py
Output: candidate_data/diagnostics_search_results.csv
        candidate_data/diagnostics_summary.csv
"""

import os
import re
import sys
import time
from datetime import datetime, timezone

import pandas as pd
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# Fixed test queries: (search term, window start, window end) - taken from the
# original search design so that Test B can compare with search_raw.csv
TEST_QUERIES = [
    ("stocks to buy", "2025-03-01T00:00:00Z", "2025-04-01T00:00:00Z"),
    ("small cap stocks", "2025-03-01T00:00:00Z", "2025-04-01T00:00:00Z"),
    ("dividend stocks", "2025-09-01T00:00:00Z", "2025-10-01T00:00:00Z"),
]
REGION, LANGUAGE = "US", "en"
MAX_PAGES = 10
OUT = "candidate_data"
RAW_SEARCH = os.path.join(OUT, "search_raw.csv")

API_KEY = os.environ.get("YT_API_KEY")
if not API_KEY:
    sys.exit('No API key found. Please run: export YT_API_KEY="YOUR_KEY"')
yt = build("youtube", "v3", developerKey=API_KEY, cache_discovery=False)
TODAY = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def call(request):
    for attempt in range(10):
        try:
            return request.execute()
        except HttpError as e:
            content = (e.content or b"").decode("utf-8", "ignore").lower()
            if e.resp.status in (403, 429) and "per minute" in content:
                print("  Per-minute limit - waiting 65 s ...")
                time.sleep(65)
                continue
            # print status/reason only (never the URL, it contains the key)
            sys.exit(f"API error {e.resp.status}: {e.reason}")
    sys.exit("Rate limit persisted - please try again later.")


def iso_seconds(d):
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", d or "")
    if not m:
        return None
    days, h, mi, s = (int(x) if x else 0 for x in m.groups())
    return days * 86400 + h * 3600 + mi * 60 + s


def jaccard(a, b):
    a, b = set(a), set(b)
    return round(len(a & b) / len(a | b), 3) if (a | b) else None


def main():
    raw = pd.read_csv(RAW_SEARCH) if os.path.exists(RAW_SEARCH) else pd.DataFrame()
    rows, summary = [], []
    for term, a, b in TEST_QUERIES:
        token, page, total_results = None, 0, None
        while page < MAX_PAGES:
            resp = call(yt.search().list(
                part="snippet", q=term, type="video", videoDuration="short",
                regionCode=REGION, relevanceLanguage=LANGUAGE,
                publishedAfter=a, publishedBefore=b, maxResults=50, pageToken=token))
            page += 1
            if total_results is None:
                total_results = resp.get("pageInfo", {}).get("totalResults")
            for rank, it in enumerate(resp.get("items", []), 1):
                if it["id"].get("videoId"):
                    rows.append({"retrieved_utc": TODAY, "search_term": term,
                                 "window_start": a, "page": page, "rank_on_page": rank,
                                 "video_id": it["id"]["videoId"],
                                 "channel_id": it["snippet"]["channelId"],
                                 "published": it["snippet"]["publishedAt"]})
            token = resp.get("nextPageToken")
            print(f"'{term}' {a[:7]}: page {page} -> {len(resp.get('items', []))} items")
            if not token:
                break
            time.sleep(2)

        q = [r for r in rows if r["search_term"] == term and r["window_start"] == a]
        ids_all = list(dict.fromkeys(r["video_id"] for r in q))
        ids_p1_today = [r["video_id"] for r in q if r["page"] == 1]
        ids_p1_orig = []
        if not raw.empty:
            ids_p1_orig = raw[(raw["search_term"] == term) &
                              (raw["window_start"] == a)]["video_id"].tolist()

        # Test C: durations of all returned videos
        n_short = n_known = 0
        for i in range(0, len(ids_all), 50):
            resp = call(yt.videos().list(part="contentDetails",
                                         id=",".join(ids_all[i:i + 50])))
            for v in resp.get("items", []):
                sec = iso_seconds(v["contentDetails"].get("duration"))
                if sec is not None:
                    n_known += 1
                    n_short += bool(0 < sec <= 180)

        summary.append({
            "retrieved_utc": TODAY, "search_term": term, "window_start": a,
            "window_end": b,
            "totalResults_reported_by_youtube": total_results,
            "pages_returned": page,
            "unique_videos_returned_all_pages": len(ids_all),
            "unique_channels_all_pages": len({r["channel_id"] for r in q}),
            "videos_page1_today": len(ids_p1_today),
            "videos_page1_original_run": len(ids_p1_orig),
            "jaccard_page1_today_vs_original": jaccard(ids_p1_today, ids_p1_orig),
            "share_le_180s_among_returned": round(n_short / n_known, 3) if n_known else None,
        })

    pd.DataFrame(rows).to_csv(os.path.join(OUT, "diagnostics_search_results.csv"),
                              index=False, encoding="utf-8")
    s = pd.DataFrame(summary)
    s.to_csv(os.path.join(OUT, "diagnostics_summary.csv"), index=False,
             encoding="utf-8-sig")
    print("\n" + s.T.to_string())


if __name__ == "__main__":
    main()
