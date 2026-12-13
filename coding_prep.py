"""
Prepare the manual channel coding (codebook: claude/Codebook_Channel_Selection.md).

Reads ONLY local files in candidate_data/ (no API call, no API key, no quota).

Creates two Excel workbooks in coding/ with the SAME channels and the SAME
Short samples:
  channel_coding_raw.xlsx       - without any automatic pre-sorting
  channel_coding_assisted.xlsx  - identical, plus automatic indicator columns
                                  (keyword shares, pre-sort suggestion)

Each workbook has the sheets
  Instructions - short legend and an example row
  Rules        - thresholds used by the status formula (editable)
  Channels     - one row per channel: stage-1 coding + automatic status
  Shorts       - per channel a fixed random sample of up to 25 Shorts
                 (order 1-20 = main sample, 21-25 = reserves for unavailable videos)

Which channels: >= 1,000 subscribers (or hidden) AND (>= 10 Shorts <= 180 s in the
period OR uploads truncated). Coding priority 1 = >= 10,000 subscribers.

Reproducibility: channel order, Short samples and the second-coder subsample are
derived from a fixed seed and the channel/video IDs, so running the script again
gives identical results for the same channels.

Safe re-runs: existing workbooks are NEVER overwritten. If they exist, the script
writes *_part2.xlsx (part3, ...) containing only channels not yet in a workbook
(e.g. after channel_candidates.py has processed the remaining channels).

Usage:  python coding_prep.py       (run from 02_Code; needs: pip install openpyxl)
"""

import glob
import hashlib
import os
import re
import sys

import numpy as np
import pandas as pd

try:
    from openpyxl import Workbook, load_workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
except ImportError:
    sys.exit("Please install openpyxl first:  pip install openpyxl")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
DATA = "candidate_data"
OUTDIR = "coding"
SEED = "thesis-2026-channel-coding"
START, END = "2024-10-15T00:00:00Z", "2026-04-01T00:00:00Z"
MIN_SUBS, MAIN_SUBS, HIGH_SUBS = 1_000, 10_000, 100_000
MIN_SHORTS = 10
SAMPLE_MAIN, SAMPLE_RESERVE = 20, 5
SECOND_CODER_SHARE = 0.15          # share of channels for the second coder

# Pre-sort heuristics (assisted file only). Thresholds are ARBITRARY starting
# values; they never decide anything and are evaluated against the manual coding.
TH_INDIA, TH_CFO, TH_CASHTAG = 0.20, 0.30, 0.20

KW = {
    "crypto": r"\b(?:bitcoin|btc|crypto|cryptocurrenc\w*|ethereum|eth|xrp|solana|dogecoin|altcoins?|memecoins?|blockchain)\b",
    "forex": r"\b(?:forex|fx trading|eurusd|gbpusd|usdjpy|xauusd|pips?|currency trading|prop firms?)\b",
    "options": r"\b(?:options trading|call options?|put options?|0dte|iron condors?|covered calls?|credit spreads?|theta gang|wheel strategy|options)\b",
    "india": r"(?:\b(?:nifty|sensex|bank ?nifty|nse|bse|sebi|rupees?|crores?|lakhs?|zerodha|groww|upstox|demat)\b|₹)",
    "stock_word": r"\bstocks?\b",
}
CASHTAG = r"\$[A-Z]{1,5}\b"
INSTITUTION_WORDS = (r"\b(news|tv|times|journal|post|media|network|bank|securities|broking|"
                     r"capital markets|mutual fund|amc|asset management|research|ltd|limited|"
                     r"inc|llc|pvt|exchange|group|official)\b")

# Coding categories (must match the codebook)
STAGE1 = ["go to stage 2", "exclude: institution", "exclude: off-topic",
          "exclude: not English", "exclude: clearly non-US market"]
PERSON = ["single person", "small team of named persons", "unclear"]
BACKGROUND = ["none / unknown", "finance professional", "public figure / celebrity"]
AVAILABLE = ["yes", "no"]
LANGUAGE = ["English", "other language", "no speech / text only"]
FORMAT = ["vertical or square", "horizontal"]
TOPIC = ["US single stock", "non-US single stock", "crypto", "forex",
         "options trading", "market / index / ETF / macro",
         "personal finance / other finance", "non-finance"]

# ---------------------------------------------------------------------------
def h(text):
    return int(hashlib.md5(f"{SEED}|{text}".encode()).hexdigest(), 16)


def clean(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating,)):
        return float(v)
    if isinstance(v, (np.bool_,)):
        return bool(v)
    if isinstance(v, str):
        v = ILLEGAL_CHARACTERS_RE.sub("", v)
        v = re.sub(r"\s*\n\s*", " ", v).strip()
        if v.startswith(("=", "+", "-", "@")):
            v = " " + v                     # never let text become a formula
        return v[:500]
    return v


def load_data():
    ch = pd.read_csv(os.path.join(DATA, "channels.csv"))
    sh = pd.read_csv(os.path.join(DATA, "channel_shorts_v5.csv")).drop_duplicates(
        "channel_id", keep="last")
    vid = pd.read_csv(os.path.join(DATA, "channel_videos_v5.csv"),
                      usecols=["channel_id", "video_id", "published_at_utc",
                               "duration_seconds", "is_short_le_180s", "title",
                               "description", "tags"])
    vid = vid.drop_duplicates("video_id")
    vid = vid[(vid["is_short_le_180s"].astype(str) == "True") &
              (vid["published_at_utc"] >= START) & (vid["published_at_utc"] < END)]
    return ch, sh, vid


def select_channels(ch, sh):
    d = sh.merge(ch, on="channel_id", how="left")
    subs_ok = (d["subscribers"] >= MIN_SUBS) | (d["subscribers_hidden"] == True)
    trunc = d["uploads_truncated"].astype(str) == "True"
    d = d[subs_ok & ((d["shorts_up_to_180s"] >= MIN_SHORTS) | trunc)].copy()
    d["uploads_truncated"] = trunc[d.index]
    d["priority"] = np.where(d["subscribers"] >= MAIN_SUBS, 1, 2)
    d["pass_10k"] = d["subscribers"] >= MAIN_SUBS
    d["pass_100k"] = d["subscribers"] >= HIGH_SUBS
    d["second_coder"] = d["channel_id"].apply(lambda c: h("2nd|" + c) % 1000
                                              < SECOND_CODER_SHARE * 1000)
    d["_order"] = d["channel_id"].apply(lambda c: h("order|" + c))
    return d.sort_values(["priority", "_order"])


def sample_shorts(vid, ids):
    rows = []
    for cid, g in vid[vid["channel_id"].isin(ids)].groupby("channel_id"):
        g = g.sort_values("video_id")
        rng = np.random.default_rng(h("sample|" + cid) % (2**32))
        g = g.iloc[rng.permutation(len(g))[:SAMPLE_MAIN + SAMPLE_RESERVE]]
        for k, (_, v) in enumerate(g.iterrows(), 1):
            rows.append({"channel_id": cid, "order": k,
                         "reserve": "yes" if k > SAMPLE_MAIN else "no",
                         "video_url": f"https://www.youtube.com/shorts/{v['video_id']}",
                         "title": v["title"], "published_utc": v["published_at_utc"],
                         "duration_s": v["duration_seconds"]})
    return pd.DataFrame(rows)


def indicators(vid, ids, ch):
    v = vid[vid["channel_id"].isin(ids)].copy()
    text = (v["title"].fillna("") + " " + v["description"].fillna("") + " " +
            v["tags"].fillna("").str.replace("|", " "))
    low = text.str.lower()
    out = pd.DataFrame({"channel_id": v["channel_id"]})
    out["cashtag"] = text.str.contains(CASHTAG, regex=True)
    for k, pat in KW.items():
        out[k] = low.str.contains(pat, regex=True)
    ind = out.groupby("channel_id").mean().add_prefix("share_").round(3)
    ind["n_shorts_in_period"] = out.groupby("channel_id").size()
    names = ch.set_index("channel_id")
    hint = (names["channel_name"].fillna("") + " " + names["description"].fillna("")
            ).str.lower().str.extract(INSTITUTION_WORDS, expand=False)
    ind = ind.join(hint.rename("institution_word_found"), how="left")

    def suggest(r):
        cfo = r["share_crypto"] + r["share_forex"] + r["share_options"]
        if isinstance(r["institution_word_found"], str):
            return "check: institution?"
        if r["share_india"] >= TH_INDIA:
            return "likely non-US focus (India keywords)"
        if cfo >= TH_CFO:
            return "likely crypto/forex/options focus"
        if r["share_cashtag"] >= TH_CASHTAG:
            return "likely US single stocks"
        return "unclear"
    ind["presort_suggestion"] = ind.apply(suggest, axis=1)
    return ind


# ---------------------------------------------------------------------------
# Workbook
# ---------------------------------------------------------------------------
BOLD = Font(name="Arial", bold=True)
BASE = Font(name="Arial")
INPUT_FILL = PatternFill("solid", start_color="FFFF00")
HEAD_FILL = PatternFill("solid", start_color="D9D9D9")


def col(ws, header):
    for c in ws[1]:
        if c.value == header:
            return c.column_letter
    raise KeyError(header)


def add_list(ws, letter, options, n_rows):
    dv = DataValidation(type="list", formula1='"' + ",".join(options) + '"',
                        allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"{letter}2:{letter}{n_rows + 1}")


def write_table(ws, headers, rows, input_cols):
    ws.append(headers)
    for c in ws[1]:
        c.font, c.fill = BOLD, (INPUT_FILL if c.value in input_cols else HEAD_FILL)
        c.alignment = Alignment(wrap_text=True, vertical="top")
    for r in rows:
        ws.append([clean(x) for x in r])
    ws.freeze_panes = "C2"
    for column in ws.columns:
        ws.column_dimensions[column[0].column_letter].width = 18
        for c in column[1:]:
            c.font = BASE


def build(path, chans, shorts, ind):
    wb = Workbook()
    # --- Instructions -------------------------------------------------------
    ws = wb.active
    ws.title = "Instructions"
    lines = [
        "Channel coding - see codebook (project doc claude/Codebook_Channel_Selection.md).",
        "Yellow columns = to be filled in by the coder (drop-down lists). All other columns are data or formulas - do not edit.",
        "Stage 1 (sheet Channels): open channel_url, fill stage1_result. Exclude ONLY clear cases; when in doubt choose 'go to stage 2'.",
        "  'exclude: clearly non-US market' = the most recent titles are clearly and almost exclusively about a non-US market (e.g. Nifty, Sensex, rupees, Indian companies). Mixed channels go to stage 2.",
        "Stage 2 (sheet Shorts): for channels with 'go to stage 2', open the Shorts in the given order (1, 2, 3, ...).",
        "  If a video is unavailable: available = 'no', leave the rest empty and continue with the next order number (reserves 21-25).",
        "  Stop as soon as column 'status' on sheet Channels no longer says 'continue coding'.",
        "Example Short row (format only):  available = yes | language = English | format = vertical or square | main_topic = US single stock | stocks_named = NVDA; AMD",
        "Thresholds used by the status formula are on sheet Rules.",
        "Code the RAW workbook first. Use the ASSISTED workbook only afterwards (or for the indicator check), so the indicators cannot influence your judgement.",
    ]
    for t in lines:
        ws.append([t])
    ws.column_dimensions["A"].width = 140
    for row in ws.iter_rows():
        row[0].font = BASE
    ws["A1"].font = BOLD

    # --- Rules ----------------------------------------------------------------
    rs = wb.create_sheet("Rules")
    rs.append(["parameter", "value", "meaning"])
    rs.append(["max_shorts_to_code", SAMPLE_MAIN, "Shorts coded per channel at most (target = min(this, available sampled Shorts))"])
    rs.append(["share_us_stock", 0.5, "C1: minimum share of coded Shorts with main topic 'US single stock'"])
    rs.append(["share_english", 0.9, "C4: minimum share of coded Shorts in English or without speech (main rule 90 %; robustness 50 % and 95 % are recomputed later from the same coding - do not change during coding)"])
    for row in rs.iter_rows():
        for c in row:
            c.font = BASE
    for c in rs[1]:
        c.font, c.fill = BOLD, HEAD_FILL
    for r in (2, 3, 4):
        rs[f"B{r}"].fill = INPUT_FILL
    rs.column_dimensions["A"].width, rs.column_dimensions["C"].width = 22, 90

    # --- Shorts ---------------------------------------------------------------
    ss = wb.create_sheet("Shorts")
    s_head = ["channel_id", "channel_name", "order", "reserve", "video_url", "title",
              "published_utc", "duration_s", "available", "language", "format",
              "main_topic", "stocks_named", "note"]
    s_inputs = {"available", "language", "format", "main_topic", "stocks_named", "note"}
    names = chans.set_index("channel_id")["channel_name"]
    srows = []
    for cid in chans["channel_id"]:
        for _, r in shorts[shorts["channel_id"] == cid].iterrows():
            srows.append([cid, names.get(cid), r["order"], r["reserve"], r["video_url"],
                          r["title"], r["published_utc"], r["duration_s"],
                          None, None, None, None, None, None])
    write_table(ss, s_head, srows, s_inputs)
    n_s = max(len(srows), 1)
    for name, opts in [("available", AVAILABLE), ("language", LANGUAGE),
                       ("format", FORMAT), ("main_topic", TOPIC)]:
        add_list(ss, col(ss, name), opts, n_s)
    S = {k: f"Shorts!${col(ss, k)}$2:${col(ss, k)}${n_s + 1}"
         for k in ["channel_id", "available", "language", "main_topic"]}

    # --- Channels -------------------------------------------------------------
    cs = wb.create_sheet("Channels", 1)
    c_head = ["channel_id", "channel_name", "channel_url", "subscribers",
              "shorts_in_period", "coding_priority", "pass_10k", "pass_100k",
              "uploads_truncated", "second_coder", "stage1_result", "stage1_note",
              "person_or_team", "professional_background",
              "n_sampled", "n_unavailable", "target", "n_coded", "n_us_stock",
              "n_crypto_forex_options", "n_english_or_nospeech", "share_us_stock",
              "status", "final_note"]
    ind_cols = []
    if ind is not None:
        ind_cols = ["n_shorts_in_period", "share_cashtag", "share_stock_word",
                    "share_crypto", "share_forex", "share_options", "share_india",
                    "institution_word_found", "share_english_titles",
                    "presort_suggestion"]
        c_head += ind_cols
    c_inputs = {"stage1_result", "stage1_note", "person_or_team",
                "professional_background", "final_note"}
    n_samp = shorts.groupby("channel_id").size()
    crow = []
    for _, r in chans.iterrows():
        cid = r["channel_id"]
        row = [cid, r["channel_name"], f"https://www.youtube.com/channel/{cid}",
               r["subscribers"], r["shorts_up_to_180s"], r["priority"],
               "yes" if r["pass_10k"] else "no", "yes" if r["pass_100k"] else "no",
               "yes" if r["uploads_truncated"] else "no",
               "yes" if r["second_coder"] else "no",
               None, None, None, None, int(n_samp.get(cid, 0))] + [None] * 8 + [None]
        if ind is not None:
            i = ind.loc[cid] if cid in ind.index else None
            for k in ind_cols:
                if k == "share_english_titles":
                    row.append(r.get("share_english_titles"))
                else:
                    row.append(None if i is None else i[k])
        crow.append(row)
    write_table(cs, c_head, crow, c_inputs)
    n_c = max(len(crow), 1)
    add_list(cs, col(cs, "stage1_result"), STAGE1, n_c)
    add_list(cs, col(cs, "person_or_team"), PERSON, n_c)
    add_list(cs, col(cs, "professional_background"), BACKGROUND, n_c)

    L = {k: col(cs, k) for k in c_head}
    for i in range(2, n_c + 2):
        idc = f"${L['channel_id']}{i}"
        cnt = lambda crit_rng, crit: f'COUNTIFS({S["channel_id"]},{idc},{crit_rng},"{crit}")'
        cs[f"{L['n_unavailable']}{i}"] = "=" + cnt(S["available"], "no")
        cs[f"{L['target']}{i}"] = (f"=MIN(Rules!$B$2,{L['n_sampled']}{i}-"
                                   f"{L['n_unavailable']}{i})")
        cs[f"{L['n_coded']}{i}"] = "=" + cnt(S["main_topic"], "<>")
        cs[f"{L['n_us_stock']}{i}"] = "=" + cnt(S["main_topic"], "US single stock")
        cs[f"{L['n_crypto_forex_options']}{i}"] = ("=" + cnt(S["main_topic"], "crypto") + "+" +
                                                   cnt(S["main_topic"], "forex") + "+" +
                                                   cnt(S["main_topic"], "options trading"))
        cs[f"{L['n_english_or_nospeech']}{i}"] = ("=" + cnt(S["language"], "English") + "+" +
                                                  cnt(S["language"], "no speech / text only"))
        cs[f"{L['share_us_stock']}{i}"] = (f"=IF({L['n_coded']}{i}=0,\"\","
                                           f"{L['n_us_stock']}{i}/{L['n_coded']}{i})")
        k, o, p, q, e, t = (f"{L[x]}{i}" for x in
                            ["stage1_result", "n_coded", "n_us_stock",
                             "n_crypto_forex_options", "n_english_or_nospeech", "target"])
        inc = '"include (provisional, C3 pending)"'
        cs[f"{L['status']}{i}"] = (
            f'=IF({k}="","stage 1 open",'
            f'IF(LEFT({k},7)="exclude","excluded (stage 1)",'
            f'IF({t}<=0,"no Shorts sampled - check manually",'
            f'IF({o}-{e}>(1-Rules!$B$4)*{t},"exclude (C4 language)",'
            f'IF({p}>Rules!$B$3*{t},IF({e}>=Rules!$B$4*{o},{inc},"exclude (C4 language)"),'
            f'IF({o}-{p}>(1-Rules!$B$3)*{t},"exclude (C1)",'
            f'IF({o}<{t},"continue coding",'
            f'IF(AND({p}>=Rules!$B$3*{o},{p}>{q},{e}>=Rules!$B$4*{o}),{inc},'
            f'"exclude (C1/C2/C4)"))))))))')
        cs[f"{L['share_us_stock']}{i}"].number_format = "0%"
    cs.column_dimensions[L["status"]].width = 34
    wb.save(path)


def next_paths():
    os.makedirs(OUTDIR, exist_ok=True)
    existing = sorted(glob.glob(os.path.join(OUTDIR, "channel_coding_raw*.xlsx")))
    done = set()
    for p in existing:
        ws = load_workbook(p, read_only=True)["Channels"]
        done |= {r[0] for r in ws.iter_rows(min_row=2, max_col=1, values_only=True) if r[0]}
    suffix = "" if not existing else f"_part{len(existing) + 1}"
    return (os.path.join(OUTDIR, f"channel_coding_raw{suffix}.xlsx"),
            os.path.join(OUTDIR, f"channel_coding_assisted{suffix}.xlsx"), done)


def main():
    ch, sh, vid = load_data()
    chans = select_channels(ch, sh)
    raw_path, ass_path, done = next_paths()
    chans = chans[~chans["channel_id"].isin(done)]
    if chans.empty:
        print("No new channels - all selected channels are already in a coding workbook.")
        return
    shorts = sample_shorts(vid, set(chans["channel_id"]))
    ind = indicators(vid, set(chans["channel_id"]), ch)
    build(raw_path, chans, shorts, None)
    build(ass_path, chans, shorts, ind)
    print(f"Channels in this workbook: {len(chans):,} "
          f"(priority 1 = >= {MAIN_SUBS:,} subscribers: {(chans['priority'] == 1).sum():,}; "
          f"truncated: {chans['uploads_truncated'].sum():,}; "
          f"second-coder subsample: {chans['second_coder'].sum():,})")
    print(f"Sampled Shorts: {len(shorts):,}")
    if done:
        print(f"(Skipped {len(done):,} channels already in earlier workbooks.)")
    print(f"Written: {raw_path}\n         {ass_path}")


if __name__ == "__main__":
    main()
