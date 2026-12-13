"""
Channel selection, step 2: candidate list of US finfluencers (YouTube Shorts)

What this script does
---------------------
Phase 1  Search: each search term is queried for each calendar month of the
         sample period (short videos only, region US, language English). All raw
         hits are stored together with the search term, time window and retrieval
         date (-> documentation for the thesis).
Phase 2  Channel data: subscriber count, country etc. for all channels found.
Phase 3  Count Shorts: for channels with >= MIN_SUBSCRIBERS_COLLECT subscribers,
         all uploads in the sample period are checked and Shorts are counted.
         Definition of a Short (decision of 6 Oct 2026): duration <= 180 seconds
         (3 minutes), duration > 0 s (0 s = scheduled live stream/premiere).
         Every video of these channels in the sample period is saved
         (candidate_data/channel_videos_v5.csv) with publication time, duration,
         title, description, tags and current view/like/comment counts.
         v5: channels already processed by v4 are NOT queried again; their
         Shorts are recomputed from the stored durations (no API quota needed).
Phase 4  Result: candidates.csv with automatic filters (for all three subscriber
         thresholds) and empty columns for manual coding (institution? stock focus?).

Subscriber thresholds
---------------------
Data are collected from 1,000 subscribers upwards, so that the robustness checks
(1,000 / 10,000 / 100,000) remain possible later. The main analysis uses
MAIN_THRESHOLD = 10,000. The result file contains one filter column per threshold.

Quota
-----
Search is the scarce resource (per Google's documentation, 100 search calls per
day by default). When the quota is exhausted, the script saves its progress and
exits. Simply run it again the next day - it resumes where it stopped.
(The quota resets at midnight Pacific Time.)

Requirements
------------
pip3 install google-api-python-client pandas langdetect
export YT_API_KEY="YOUR_KEY"        (Mac/Linux, in the same terminal window)
python3 channel_candidates.py
"""

import json
import os
import re
import sys
import time
from datetime import datetime, timezone

import httplib2
import pandas as pd
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

try:
    from langdetect import DetectorFactory, detect
    DetectorFactory.seed = 0
    HAVE_LANGDETECT = True
except ImportError:
    HAVE_LANGDETECT = False

# ---------------------------------------------------------------------------
# Configuration (fixed ex ante - document any changes in the thesis)
# ---------------------------------------------------------------------------
START = "2024-10-15T00:00:00Z"          # inclusive
END = "2026-04-01T00:00:00Z"            # exclusive -> last day 31 March 2026

SEARCH_TERMS = [
    "stocks to buy",
    "stock analysis",
    "stock market",
    "small cap stocks",
    "mid cap stocks",
    "dividend stocks",
    "stock picks",
    "investing stocks",
]

REGION = "US"
LANGUAGE = "en"
MIN_SUBSCRIBERS_COLLECT = 1_000                 # lowest robustness threshold
MAIN_THRESHOLD = 10_000                         # main analysis
THRESHOLDS = [1_000, 10_000, 100_000]           # robustness checks
MIN_SHORTS = 10              # at least 10 Shorts (<= 180 s) in the sample period
MAX_SHORT_SECONDS = 180      # Short = duration <= 3 minutes (decision 6 Oct 2026)
MAX_UPLOAD_PAGES = 60        # check at most 60 x 50 = 3,000 uploads per channel
SEARCH_PAUSE_SECONDS = 2     # pause between search calls (per-minute limit)

OUT = "candidate_data"
STATE_FILE = os.path.join(OUT, "progress.json")
RAW_SEARCH = os.path.join(OUT, "search_raw.csv")
CHANNELS = os.path.join(OUT, "channels.csv")
SHORTS = os.path.join(OUT, "channel_shorts_v5.csv")   # v5: counts with <= 180 s
VIDEOS = os.path.join(OUT, "channel_videos_v5.csv")   # v5: video-level data
LEGACY_SHORTS_V4 = os.path.join(OUT, "channel_shorts.csv")   # written by v3/v4
LEGACY_VIDEOS_V4 = os.path.join(OUT, "channel_videos.csv")   # written by v4
RESULT = os.path.join(OUT, "candidates.csv")

# ---------------------------------------------------------------------------
API_KEY = os.environ.get("YT_API_KEY")
if not API_KEY:
    sys.exit('No API key found. Please run this first in the terminal: '
             'export YT_API_KEY="YOUR_KEY"')

yt = build("youtube", "v3", developerKey=API_KEY, cache_discovery=False)
TODAY = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
os.makedirs(OUT, exist_ok=True)


class QuotaExhausted(Exception):
    pass


def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE) as f:
            return json.load(f)
    return {"searches_done": [], "phase2_done": False, "channels_done": []}


def ensure_state(state):
    """channels_done_v4: channels whose videos were saved by v4.
    channels_done_v5: channels finished with the 180-s Short definition."""
    state.setdefault("channels_done_v4", [])
    state.setdefault("channels_done_v5", [])
    return state


def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=1)


def call(request, max_retries=10):
    """Execute an API request.

    - Per-minute rate limit (HTTP 429 / 'per minute'): wait 65 s, then retry.
    - Daily quota exhausted: raise QuotaExhausted (progress is saved, run again
      tomorrow).
    Error messages are printed WITHOUT the request URL, because the URL
    contains the API key.
    """
    for attempt in range(max_retries):
        try:
            return request.execute()
        except (OSError, httplib2.HttpLib2Error) as e:
            # Network problem (e.g. "Connection reset by peer", Wi-Fi dropped,
            # laptop woke from sleep): wait and try the same request again.
            wait = 30 * (attempt + 1)
            print(f"  Network error ({type(e).__name__}) - waiting {wait} seconds "
                  f"and retrying (attempt {attempt + 1}/{max_retries}) ...")
            time.sleep(wait)
            continue
        except HttpError as e:
            content = (e.content or b"").decode("utf-8", "ignore").lower()
            per_minute = "per minute" in content or "ratelimitexceeded" in content
            if e.resp.status == 429 or (e.resp.status == 403 and per_minute):
                if "per day" in content:
                    raise QuotaExhausted(f"{e.resp.status}: {e.reason}")
                print(f"  Per-minute limit reached - waiting 65 seconds "
                      f"(attempt {attempt + 1}/{max_retries}) ...")
                time.sleep(65)
                continue
            if e.resp.status == 403 and "quota" in content:
                raise QuotaExhausted(f"{e.resp.status}: {e.reason}")
            # Any other error: print status and reason only (no URL/key)
            sys.exit(f"API error {e.resp.status}: {e.reason}")
    sys.exit("Rate limit persisted after several retries - please run again later.")


def append_csv(rows, path):
    """Append rows to a CSV file. If the file already exists, the columns are
    put in the same order as its header, so that values never end up in the
    wrong column."""
    if not rows:
        return
    df = pd.DataFrame(rows)
    if os.path.exists(path):
        header = pd.read_csv(path, nrows=0).columns.tolist()
        df = df.reindex(columns=header)
        df.to_csv(path, mode="a", header=False, index=False, encoding="utf-8")
    else:
        df.to_csv(path, index=False, encoding="utf-8")


def month_windows(start, end):
    """One window per calendar month; first/last window may be partial."""
    s = datetime.fromisoformat(start.replace("Z", "+00:00"))
    e = datetime.fromisoformat(end.replace("Z", "+00:00"))
    windows, cur = [], s
    while cur < e:
        nxt = (cur.replace(day=1, hour=0, minute=0, second=0)
               .replace(year=cur.year + (cur.month == 12),
                        month=cur.month % 12 + 1))
        nxt = min(nxt, e)
        windows.append((cur.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        nxt.strftime("%Y-%m-%dT%H:%M:%SZ")))
        cur = nxt
    return windows


def iso_seconds(d):
    """Convert an ISO 8601 duration (e.g. PT1M5S) to seconds."""
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", d or "")
    if not m:
        return None
    days, h, mi, s = (int(x) if x else 0 for x in m.groups())
    return days * 86400 + h * 3600 + mi * 60 + s


# ---------------------------------------------------------------------------
# Phase 1: search
# ---------------------------------------------------------------------------
def phase1(state):
    windows = month_windows(START, END)
    total = len(SEARCH_TERMS) * len(windows)
    for term in SEARCH_TERMS:
        for a, b in windows:
            key = f"{term}|{a}"
            if key in state["searches_done"]:
                continue
            resp = call(yt.search().list(
                part="snippet", q=term, type="video", videoDuration="short",
                regionCode=REGION, relevanceLanguage=LANGUAGE,
                publishedAfter=a, publishedBefore=b, maxResults=50))
            rows = [{
                "retrieved_utc": TODAY, "search_term": term,
                "window_start": a, "window_end": b,
                "video_id": it["id"]["videoId"],
                "channel_id": it["snippet"]["channelId"],
                "channel_title": it["snippet"]["channelTitle"],
                "video_published": it["snippet"]["publishedAt"],
                "video_title": it["snippet"]["title"],
            } for it in resp.get("items", []) if it["id"].get("videoId")]
            append_csv(rows, RAW_SEARCH)
            state["searches_done"].append(key)
            save_state(state)
            print(f"Search {len(state['searches_done'])}/{total}: "
                  f"'{term}' {a[:7]} -> {len(rows)} hits")
            time.sleep(SEARCH_PAUSE_SECONDS)   # stay below the per-minute limit


# ---------------------------------------------------------------------------
# Phase 2: channel data
# ---------------------------------------------------------------------------
def phase2(state):
    if state["phase2_done"]:
        return
    ids = sorted(pd.read_csv(RAW_SEARCH)["channel_id"].dropna().unique())
    rows = []
    for i in range(0, len(ids), 50):
        resp = call(yt.channels().list(
            part="snippet,statistics,contentDetails", id=",".join(ids[i:i + 50])))
        for c in resp.get("items", []):
            st, sn = c.get("statistics", {}), c["snippet"]
            rows.append({
                "retrieved_utc": TODAY, "channel_id": c["id"],
                "channel_name": sn["title"],
                "country_self_reported": sn.get("country"),
                "language_self_reported": sn.get("defaultLanguage"),
                "subscribers": int(st["subscriberCount"]) if "subscriberCount" in st else None,
                "subscribers_hidden": st.get("hiddenSubscriberCount"),
                "videos_total": st.get("videoCount"),
                "uploads_playlist": c["contentDetails"]["relatedPlaylists"]["uploads"],
                "description": (sn.get("description") or "")[:300],
            })
    pd.DataFrame(rows).to_csv(CHANNELS, index=False, encoding="utf-8")
    state["phase2_done"] = True
    save_state(state)
    print(f"Channel data saved for {len(rows)} channels.")


# ---------------------------------------------------------------------------
# Phase 3: count Shorts
# ---------------------------------------------------------------------------
def count_shorts(row):
    vids, token, pages, truncated = [], None, 0, False
    while True:
        resp = call(yt.playlistItems().list(
            part="contentDetails", playlistId=row["uploads_playlist"],
            maxResults=50, pageToken=token))
        pages += 1
        page_dates = []
        for it in resp.get("items", []):
            pub = it["contentDetails"].get("videoPublishedAt")
            if not pub:
                continue
            page_dates.append(pub)
            if START <= pub < END:
                vids.append(it["contentDetails"]["videoId"])
        token = resp.get("nextPageToken")
        if not token or (page_dates and max(page_dates) < START):
            break
        if pages >= MAX_UPLOAD_PAGES:
            truncated = True
            break

    n_short, titles, video_rows = 0, [], []
    for i in range(0, len(vids), 50):
        resp = call(yt.videos().list(part="contentDetails,snippet,statistics",
                                     id=",".join(vids[i:i + 50])))
        for v in resp.get("items", []):
            sec = iso_seconds(v["contentDetails"].get("duration"))
            short = is_short(sec)   # 0 s = scheduled live stream/premiere
            if short:
                n_short += 1
            sn, st = v["snippet"], v.get("statistics", {})
            titles.append(sn["title"])
            video_rows.append({
                "retrieved_utc": TODAY,
                "video_id": v["id"],
                "channel_id": row["channel_id"],
                "published_at_utc": sn.get("publishedAt"),
                "duration_seconds": sec,
                "is_short_le_180s": short,
                "title": sn.get("title", ""),
                "description": sn.get("description", ""),
                "tags": "|".join(sn.get("tags", [])),
                "view_count": st.get("viewCount"),
                "like_count": st.get("likeCount"),
                "comment_count": st.get("commentCount"),
            })
    append_csv(video_rows, VIDEOS)

    return {"channel_id": row["channel_id"], "videos_in_period": len(vids),
            "shorts_up_to_180s": n_short, "share_english_titles": english_share(titles),
            "uploads_truncated": truncated}


def english_share(titles):
    if not (HAVE_LANGDETECT and titles):
        return None
    sample, n_en = list(titles)[:50], 0
    for t in sample:
        try:
            n_en += detect(str(t)) == "en"
        except Exception:
            pass
    return round(n_en / len(sample), 2)


def is_short(sec):
    return bool(pd.notna(sec) and 0 < sec <= MAX_SHORT_SECONDS)


def from_v4_data(row, legacy_videos, legacy_shorts):
    """Rebuild the channel result from data saved by v4 (no API call)."""
    cid = row["channel_id"]
    vids = legacy_videos.get(cid)
    vids = vids.copy() if vids is not None else pd.DataFrame(columns=["duration_seconds", "title"])
    vids = vids.drop_duplicates("video_id") if "video_id" in vids else vids
    vids = vids.drop(columns=["is_short_le_60s"], errors="ignore")
    vids["is_short_le_180s"] = vids["duration_seconds"].apply(is_short)
    append_csv(vids.to_dict("records"), VIDEOS)
    old = legacy_shorts.get(cid, {})
    return {"channel_id": cid,
            "videos_in_period": old.get("videos_in_period", len(vids)),
            "shorts_up_to_180s": int(vids["is_short_le_180s"].sum()),
            "share_english_titles": english_share(vids["title"].dropna().tolist()),
            "uploads_truncated": old.get("uploads_truncated", False)}


def phase3(state):
    ch = pd.read_csv(CHANNELS)
    todo = ch[(ch["subscribers"] >= MIN_SUBSCRIBERS_COLLECT) |
              (ch["subscribers_hidden"] == True)]

    # Data already saved by v4 (re-used, so no quota is spent twice)
    done_v4 = set(state["channels_done_v4"])
    legacy_videos, legacy_shorts = {}, {}
    if done_v4 and os.path.exists(LEGACY_VIDEOS_V4):
        lv = pd.read_csv(LEGACY_VIDEOS_V4)
        legacy_videos = {c: g for c, g in lv.groupby("channel_id") if c in done_v4}
    if done_v4 and os.path.exists(LEGACY_SHORTS_V4):
        ls = pd.read_csv(LEGACY_SHORTS_V4).drop_duplicates("channel_id", keep="last")
        legacy_shorts = {r["channel_id"]: r for r in ls.to_dict("records")}

    done_v5 = set(state["channels_done_v5"])
    for n, (_, row) in enumerate(todo.iterrows(), 1):
        cid = row["channel_id"]
        if cid in done_v5:
            continue
        if cid in done_v4:
            result, how = from_v4_data(row, legacy_videos, legacy_shorts), "from saved v4 data"
        else:
            result, how = count_shorts(row), "from YouTube"
        append_csv([result], SHORTS)
        state["channels_done_v5"].append(cid)
        done_v5.add(cid)
        if cid not in state["channels_done"]:
            state["channels_done"].append(cid)
        save_state(state)
        print(f"Channel {n}/{len(todo)} ({how}): {row['channel_name']}")


# ---------------------------------------------------------------------------
# Phase 4: result
# ---------------------------------------------------------------------------
def phase4():
    ch = pd.read_csv(CHANNELS)
    sh = pd.read_csv(SHORTS) if os.path.exists(SHORTS) else pd.DataFrame(
        columns=["channel_id", "shorts_up_to_180s"])
    sh = sh.drop_duplicates("channel_id", keep="last")
    hits = (pd.read_csv(RAW_SEARCH).groupby("channel_id")
            .agg(search_hits=("video_id", "nunique"),
                 search_terms=("search_term", lambda s: "; ".join(sorted(set(s)))))
            .reset_index())
    df = ch.merge(hits, on="channel_id", how="left").merge(sh, on="channel_id", how="left")
    df["filter_shorts"] = df["shorts_up_to_180s"] >= MIN_SHORTS
    for t in THRESHOLDS:
        df[f"pass_{t}"] = (df["subscribers"] >= t) & df["filter_shorts"]
    df["pass_main"] = df[f"pass_{MAIN_THRESHOLD}"]
    # Columns for manual coding (step 4)
    df["manual_institution_yes_no"] = ""
    df["manual_stock_focus_yes_no"] = ""
    df["manual_english_us_yes_no"] = ""
    df["manual_note"] = ""
    df["channel_url"] = "https://www.youtube.com/channel/" + df["channel_id"]
    df = df.sort_values(["pass_main", "subscribers"], ascending=False)
    df.to_csv(RESULT, index=False, encoding="utf-8-sig")   # utf-8-sig: Excel-friendly
    print(f"\nDone: {RESULT}")
    print(f"Channels total: {len(df)}")
    for t in THRESHOLDS:
        print(f"  passed automatic filters at >= {t:,} subscribers: "
              f"{int(df[f'pass_{t}'].sum())}")


def main():
    state = ensure_state(load_state())
    try:
        phase1(state)
        phase2(state)
        phase3(state)
    except QuotaExhausted as q:
        print(f"\nGoogle's message (no key included): {q}")
        print(f"Searches completed so far: {len(state['searches_done'])}")
        print("\nDaily quota exhausted. Progress has been saved.\n"
              "Please run the script again tomorrow - it will resume where it stopped.")
        return
    phase4()


if __name__ == "__main__":
    main()
