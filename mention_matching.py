"""
Stock-mention matching: which S&P 1500 stocks does a Short mention?
Rule: Data Collection Protocol, decision log 6 Oct 2026 (a)-(f) and
16 Nov 2026 (b1)-(b9).

What counts as a mention of stock i (searched in title, description, tags):
  1. cashtag  "$TSLA", "$tsla"            always (upper or lower case)
  2. hashtag  "#TSLA", "#tsla"            like a cashtag, but NOT if the
                                          ticker is on the exception list
  3. ticker   "TSLA"                       only in upper case and NOT on the
                                          exception list
  4. name     "Tesla", "tesla", "#tesla"   any case, whole words only, NOT on
                                          the exception list
     Names used: company name without legal-form words (as in
     stock_search_full.py), the same name without general end words
     (Technologies, Holdings, Group, ...), and the hand-made alias list
     constituents_data/name_aliases.csv (e.g. Google -> Alphabet).
     The longer name wins: "Apple Hospitality REIT" counts only for
     Apple Hospitality, not also for Apple.
  Additional rules (decisions 16 Nov 2026):
   (i)   tickers with 1 or 2 letters count ONLY as cashtag/hashtag, never as
         plain upper-case word (A, C, IT, ON, GO, ...)
   (ii)  CBOE and NEO directly followed by ":" are exchange names
         ("CBOE:LML"), not a mention; the ticker after ":" counts normally
   (iii) short names that are ordinary words (exception list, type
         "name_capitalized", e.g. Target, News) count only when written
         with a capital letter ("Target" yes, "price target" no)
  Boilerplate (decisions 16 Nov 2026, option A): a line of the DESCRIPTION
  or a single TAG that appears word for word in at least 50 % of a channel's
  Shorts (and in at least 2 Shorts) is the channel's standard text (links,
  donation calls, team names, app downloads, default tags) and is NOT
  searched. The title is always searched completely. The 50 % threshold is
  an own convention (robustness R14: 25 % and 75 %).
  Robustness R15: tags not searched at all (as in A. J. Black, 2026).

Usage (run from 02_Code):
  python mention_matching.py all              main specification
  python mention_matching.py 100000           only the first 100,000 rows (test)
  python mention_matching.py all 0.25         R14: boilerplate threshold 25 %
  python mention_matching.py all notags       R15: without tags
  python mention_matching.py all stock_search same for the stock search list
  Tickers are point-in-time: a ticker counts for the stock that had this
  ticker on the publication date (CRSP Names file).
  A company name counts for all share classes (e.g. Alphabet A and C).

Output (folder mention_data):
  <label>_mentions.csv  one row per Short x mentioned stock
  <label>_review.csv    every matched text with its frequency -> used to
                        build the exception list (decision (b6))

This first version runs on the Shorts of the OLD channel list
(candidate_data/channel_videos_v5.csv), as a test.

Tools: pandas, re (regular expressions, Introduction to Programming ch. 7),
dictionaries, sets, loops, functions.
"""

import os
import re
import sys

import pandas as pd

VIDEOS_FILE = os.path.join("candidate_data", "channel_videos_v5.csv")
LINK_FILE = os.path.join("constituents_data", "sp1500_crsp_link.csv")
NAMES_FILE = os.path.join("..", "01_Data", "Original Data", "WRDS_names_2026-10-18.csv")
ALIAS_FILE = os.path.join("constituents_data", "name_aliases.csv")
EXCEPTION_FILE = os.path.join("constituents_data", "mention_exceptions.csv")
OUT = "mention_data"
LABEL = "keyword_list"   # Shorts of the channels from the first keyword search (5-6 Oct 2026); test runs used "test_old_list"

# ----------------------------------------------------------------------------
# Options on the command line (any order):
#   all / a number   all rows, or only the first N rows (test)
#   0.25, 0.75       boilerplate threshold (robustness R14; main: 0.5)
#   notags           do not search tags (robustness R15)
#   stock_search     use the stock search list instead of the keyword list
# e.g.  python mention_matching.py all stock_search
# ----------------------------------------------------------------------------
BOILERPLATE_SHARE = 0.5
USE_TAGS = True
max_rows = None
for option in sys.argv[1:]:
    if option == "all":
        continue
    elif option == "notags":
        USE_TAGS = False                                  # R15
    elif option == "stock_search":
        VIDEOS_FILE = os.path.join("stock_search_data", "new_channel_videos.csv")
        LABEL = "stock_search_list"
    elif option == "truncated":
        # re-collected uploads of the 7 truncated final channels
        # (recollect_truncated.py, 27 Nov 2026); boilerplate is computed per
        # channel, so running these channels on their own gives the same rule
        VIDEOS_FILE = os.path.join("candidate_data", "truncated_recollected_videos.csv")
        LABEL = "truncated_recollected"
    elif "." in option:
        BOILERPLATE_SHARE = float(option)                 # R14
    else:
        max_rows = int(option)
# robustness runs get their own file names, so the main run is not overwritten
if BOILERPLATE_SHARE != 0.5:
    LABEL = LABEL + f"_bp{int(BOILERPLATE_SHARE * 100)}"
if not USE_TAGS:
    LABEL = LABEL + "_notags"
print(f"Videos: {VIDEOS_FILE} | output label: {LABEL}")
START = "2024-10-15"          # analysis period (protocol, decision 14 Oct 2026)
END = "2026-01-01"            # first day AFTER the period

# legal-form words (same list as in stock_search_full.py)
LEGAL_WORDS = ["INC", "CORP", "CORPORATION", "CO", "LTD", "PLC", "NV", "SA", "AG",
               "LIMITED", "COMPANY", "THE", "INC/THE", "CORP/THE", "CO/THE"]
# general end words that people usually leave out (decision 16 Nov 2026, option C)
END_WORDS = ["TECHNOLOGIES", "TECHNOLOGY", "HOLDINGS", "HOLDING", "GROUP",
             "PLATFORMS", "COS", "COMPANIES"]


# ----------------------------------------------------------------------------
# Helper functions
# ----------------------------------------------------------------------------
def clean_name(company_name):
    """Company name without legal-form words and without a state suffix
    such as 'Inc/OH' or 'Corp/DE' (same idea as search_name() in
    stock_search_full.py)."""
    name = str(company_name)
    # 'Brunswick Corp/DE' -> 'Brunswick Corp', 'Cigna Group/The' -> 'Cigna Group'
    name = re.sub(r"(?i)\b(inc|corp|co|group|bancorp|bank|international)/.*$",
                  r"\1", name)
    words = name.replace(",", " ").split()
    words = [w.rstrip(".") for w in words]
    kept = [w for w in words if w.upper() not in LEGAL_WORDS]
    name = " ".join(kept)
    return name.strip(" &")                     # 'McCormick &' -> 'McCormick'


def short_name(name):
    """Remove general end words (Technologies, Holdings, Group, ...) and
    '.com', as long as at least one word is left.
    'Uber Technologies' -> 'Uber', 'Amazon.com' -> 'Amazon'."""
    name = re.sub(r"(?i)\.com$", "", name)
    words = name.split()
    while len(words) > 1 and words[-1].upper() in END_WORDS:
        words = words[:-1]
    return " ".join(words)


def name_key(text):
    """Common form for comparing names: lower case, '-' as space, only
    letters/digits/&/dots inside words. 'Coca-Cola' -> 'coca cola'."""
    text = text.lower().replace("-", " ")
    tokens = re.findall(r"[a-z0-9&]+(?:\.[a-z0-9]+)*", text)
    return " ".join(tokens)


def ticker_key(text):
    """Common form for tickers: upper case without '.', '-', '/'.
    'BRK.B' -> 'BRKB'."""
    return re.sub(r"[.\-/]", "", text.upper())


# ----------------------------------------------------------------------------
# Step 1: stock universe -> dictionaries for tickers and names
# ----------------------------------------------------------------------------
link = pd.read_csv(LINK_FILE, dtype=str)
universe = set(link["permno"])

names = pd.read_csv(NAMES_FILE, dtype=str,
                    usecols=["permno", "secinfostartdt", "secinfoenddt",
                             "ticker", "tradingsymbol", "issuernm"])
names = names[names["permno"].isin(universe) &
              (names["secinfoenddt"] >= START) & (names["secinfostartdt"] < END) &
              names["ticker"].notna()]

# tickers: key -> list of (permno, ticker, valid from, valid to)
tickers = {}
for i, row in names.iterrows():
    keys = {ticker_key(row["ticker"]), ticker_key(str(row["tradingsymbol"]))}
    for k in keys:
        if k == "NAN":
            continue
        tickers.setdefault(k, []).append(
            (row["permno"], row["ticker"], row["secinfostartdt"], row["secinfoenddt"]))

# names: key -> set of permnos (a name counts for all share classes)
company_names = {}
def add_name(name, permno):
    key = name_key(name)
    if key != "":
        company_names.setdefault(key, set()).add(permno)

for i, row in link.iterrows():
    full = clean_name(row["company_name"])
    add_name(full, row["permno"])               # e.g. 'Uber Technologies'
    add_name(short_name(full), row["permno"])   # e.g. 'Uber'

# companies that changed their name during the period: add the CRSP names too
changed = names.groupby("permno")["issuernm"].nunique()
for permno in changed[changed > 1].index:
    for nm in names.loc[names["permno"] == permno, "issuernm"].unique():
        full = clean_name(nm)
        add_name(full, permno)
        add_name(short_name(full), permno)

# hand-made alias list (alias -> ticker valid on 15 Oct 2024)
aliases = pd.read_csv(ALIAS_FILE, dtype=str)
for i, row in aliases.iterrows():
    for permno, tic, start, end in tickers.get(ticker_key(row["ticker"]), []):
        if start <= "2024-10-15" <= end:
            add_name(row["alias"], permno)

# exception list (decision (b6)); empty at the start
exceptions = pd.read_csv(EXCEPTION_FILE, dtype=str)
ticker_exceptions = set(ticker_key(t) for t in
                        exceptions.loc[exceptions["type"] == "ticker", "text"])
name_exceptions = set(name_key(t) for t in
                      exceptions.loc[exceptions["type"] == "name", "text"])
# exceptions that apply only to hashtags (e.g. "#cat" = cats, while the
# upper-case ticker CAT for Caterpillar still counts)
hashtag_exceptions = set(ticker_key(t) for t in
                         exceptions.loc[exceptions["type"] == "hashtag", "text"])
# names that only count when written with a capital letter (rule iii)
capital_only = set(name_key(t) for t in
                   exceptions.loc[exceptions["type"] == "name_capitalized", "text"])
# exchange names that are also tickers in the universe (rule ii)
EXCHANGE_TICKERS = {"CBOE", "NEO"}

max_words = max(len(k.split()) for k in company_names)   # longest name in words
print(f"Universe: {len(universe)} stocks | ticker keys: {len(tickers)} | "
      f"name keys: {len(company_names)} (longest {max_words} words) | "
      f"exceptions: {len(ticker_exceptions)} tickers, {len(name_exceptions)} names, "
      f"{len(capital_only)} names capital letter only")


def stock_for_ticker(key, date):
    """permno and ticker of the stock that had this ticker on the date."""
    for permno, tic, start, end in tickers.get(key, []):
        if start <= date <= end:
            return permno, tic
    return None, None


# regular expressions for tickers
# (?![A-Za-z0-9'’$]) = the ticker must not be followed by a letter, digit,
# apostrophe or "$" (otherwise "O'Neal" would count as the ticker O and the
# Excel cell reference "$C$6" as the cashtag $C)
CASH_HASH = re.compile(r"([$#])([A-Za-z]{1,5}(?:[.\-/][A-Za-z])?)(?![A-Za-z0-9'’$])")
PLAIN = re.compile(r"(?<![A-Za-z0-9$#.'’])([A-Z]{1,5}(?:[.\-/][A-Z])?)(?![A-Za-z0-9'’$])")


def find_mentions(text, date):
    """All mentions in one Short. Returns a list of
    (permno, ticker, match_type, matched_text)."""
    found = []

    # 1 + 2: cashtags and hashtags with a ticker
    for sign, tic in CASH_HASH.findall(text):
        key = ticker_key(tic)
        if sign == "#" and (key in ticker_exceptions or key in hashtag_exceptions):
            continue                                   # e.g. '#cash'
        permno, ticker = stock_for_ticker(key, date)
        if permno is not None:
            kind = "cashtag" if sign == "$" else "hashtag"
            found.append((permno, ticker, kind, sign + tic.upper()))

    # 3: tickers without '$'/'#', upper case only
    for m in PLAIN.finditer(text):
        tic = m.group(1)
        key = ticker_key(tic)
        if key in ticker_exceptions:
            continue
        if len(key) <= 2:                              # rule (i)
            continue
        if key in EXCHANGE_TICKERS and text[m.end():m.end() + 1] == ":":
            continue                                   # rule (ii): 'CBOE:LML'

        permno, ticker = stock_for_ticker(key, date)
        if permno is not None:
            found.append((permno, ticker, "ticker", tic))

    # 4: company names; at each word, try the longest name first
    #    ("the longer name wins"), then continue after the matched name
    # words of the text with their original upper/lower case (for rule iii)
    # and the same words in lower case (for comparing with the names);
    # both lists are made from the same split, so word i is the same word
    original = re.findall(r"[A-Za-z0-9&]+(?:\.[A-Za-z0-9]+)*", text.replace("-", " "))
    words = [w.lower() for w in original]
    i = 0
    while i < len(words):
        step = 1
        for n in range(min(max_words, len(words) - i), 0, -1):
            candidate = " ".join(words[i:i + n])
            if candidate in company_names:
                # rule (iii): ordinary words count only with a capital letter
                capital_ok = original[i][0].isupper()
                if candidate in capital_only and not capital_ok:
                    step = n
                    break
                if candidate not in name_exceptions:
                    for permno in company_names[candidate]:
                        found.append((permno, None, "name", candidate))
                step = n                                # skip the matched words
                break
        i = i + step
    return found


# ----------------------------------------------------------------------------
# Step 2: read the Shorts (in chunks, the file is large) and match them
# ----------------------------------------------------------------------------



cols = ["video_id", "channel_id", "published_at_utc", "duration_seconds",
        "is_short_le_180s", "title", "description", "tags"]


# ----------------------------------------------------------------------------
# Only vertical or square videos are Shorts (decision 19 Nov 2026; YouTube
# Help). Aspect ratio from short_aspect_ratio.py / new_channel_uploads.py.
# Videos without aspect data are not counted.
# ----------------------------------------------------------------------------
def vertical_video_ids():
    files = [os.path.join("short_aspect", "aspect_ratio.csv"),
             os.path.join("stock_search_data", "new_channel_video_aspect.csv"),
             os.path.join("candidate_data", "truncated_recollected_aspect.csv")]
    ids = set()
    for f in files:
        if os.path.exists(f):
            a = pd.read_csv(f, dtype=str)
            w = pd.to_numeric(a["embed_width"], errors="coerce")
            h = pd.to_numeric(a["embed_height"], errors="coerce")
            ids = ids | set(a.loc[h >= w, "video_id"])
    return ids


VERTICAL = vertical_video_ids()
print(f"Vertical or square videos (= Shorts) with aspect data: {len(VERTICAL):,}")


def read_shorts():
    """Shorts of the analysis period, read in chunks (the file is large).
    Definition of a Short: 0 s < duration <= 180 s AND vertical or square."""
    n_read = 0
    for chunk in pd.read_csv(VIDEOS_FILE, usecols=cols, dtype=str, chunksize=50_000):
        n_read = n_read + len(chunk)
        chunk = chunk[(chunk["is_short_le_180s"] == "True") &
                      (pd.to_numeric(chunk["duration_seconds"]) > 0) &
                      (chunk["published_at_utc"] >= START) &
                      (chunk["published_at_utc"] < END) &
                      chunk["video_id"].isin(VERTICAL)]          # vertical or square only
        chunk = chunk.drop_duplicates("video_id")
        yield n_read, chunk
        if max_rows is not None and n_read >= max_rows:
            break


def tag_list(tags):
    """Single tags of a Short (stored as 'tag1|tag2|...'), without spaces at
    the ends; empty tags dropped."""
    if pd.isna(tags):
        return []
    items = [" ".join(t.split()) for t in tags.split("|")]
    return [t for t in items if t != ""]


def description_lines(description):
    """Lines of a description, without spaces at the ends; empty lines dropped."""
    if pd.isna(description):
        return []
    lines = [" ".join(line.split()) for line in description.split("\n")]
    return [line for line in lines if line != ""]


# ----------------------------------------------------------------------------
# Step 2a: find the standard text (boilerplate) of every channel
#   count in how many Shorts of the channel each description line appears
# ----------------------------------------------------------------------------
line_counts = {}             # channel -> {line: number of Shorts with this line}
shorts_per_channel = {}      # channel -> number of Shorts
for n_read, chunk in read_shorts():
    for i, v in chunk.iterrows():
        ch = v["channel_id"]
        shorts_per_channel[ch] = shorts_per_channel.get(ch, 0) + 1
        counts = line_counts.setdefault(ch, {})
        for line in set(description_lines(v["description"])):   # once per Short
            counts[line] = counts.get(line, 0) + 1
        for tag in set(tag_list(v["tags"])):                      # tags: own key
            counts["TAG: " + tag] = counts.get("TAG: " + tag, 0) + 1

boilerplate = {}             # channel -> set of standard lines
for ch, counts in line_counts.items():
    limit = max(2, BOILERPLATE_SHARE * shorts_per_channel[ch])
    boilerplate[ch] = set(line for line, c in counts.items() if c >= limit)
del line_counts              # free memory
print(f"Boilerplate (share {BOILERPLATE_SHARE}): "
      f"{sum(1 for b in boilerplate.values() if len(b) > 0)} of {len(boilerplate)} "
      f"channels have standard lines or tags, "
      f"{sum(len(b) for b in boilerplate.values()):,} lines/tags in total")

# ----------------------------------------------------------------------------
# Step 2b: match every Short (description without the standard lines)
# ----------------------------------------------------------------------------
rows = []
n_shorts = 0
n_lines_removed = 0
n_tags_removed = 0
for n_read, chunk in read_shorts():
    n_shorts = n_shorts + len(chunk)
    for i, v in chunk.iterrows():
        # empty fields are NaN in pandas -> "" (do NOT replace the letters
        # "nan" in the text: that would cut words like "fiNANcial")
        title = v["title"] if pd.notna(v["title"]) else ""
        standard = boilerplate[v["channel_id"]]
        lines = description_lines(v["description"])
        kept = [line for line in lines if line not in standard]
        n_lines_removed = n_lines_removed + len(lines) - len(kept)
        description = "\n".join(kept)
        tags = ""
        if USE_TAGS:
            all_tags = tag_list(v["tags"])
            kept_tags = [t for t in all_tags if "TAG: " + t not in standard]
            n_tags_removed = n_tags_removed + len(all_tags) - len(kept_tags)
            tags = " | ".join(kept_tags)
        text = " ".join([title, description, tags])
        date = v["published_at_utc"][:10]
        for permno, ticker, kind, matched in find_mentions(text, date):
            rows.append({"video_id": v["video_id"], "channel_id": v["channel_id"],
                         "published_at_utc": v["published_at_utc"],
                         "permno": permno, "ticker": ticker,
                         "match_type": kind, "matched_text": matched,
                         "title": v["title"]})
    print(f"{n_read:>9,} rows read | {n_shorts:>7,} Shorts | {len(rows):>7,} matches")
print(f"Removed as standard text: {n_lines_removed:,} description lines, "
      f"{n_tags_removed:,} tags (tags searched: {USE_TAGS})")

matches = pd.DataFrame(rows)

# ----------------------------------------------------------------------------
# Step 3: one row per Short x stock (a stock found several ways counts once)
# ----------------------------------------------------------------------------
priority = {"cashtag": 1, "hashtag": 2, "ticker": 3, "name": 4}
matches["priority"] = matches["match_type"].map(priority)
mentions = (matches.sort_values("priority")
            .drop_duplicates(["video_id", "permno"])
            .drop(columns="priority"))
# number of stocks per Short (for robustness R13: only Shorts with exactly one)
n_stocks = mentions.groupby("video_id")["permno"].nunique().rename("n_stocks_in_short")
mentions = mentions.merge(n_stocks, on="video_id")

# review list for the exception list: how often was each text matched?
# Only channels with a finance focus (decision 16 Nov 2026), because channels
# that will not be in the sample (news, Indian markets, off-topic) would
# dominate the list:
#   - channels with at least one S&P 1500 cashtag in this run, or
#   - channels coded "go to stage 2" in the channel coding,
#   - minus channels already excluded in stage 1 of the coding.
coding = pd.read_excel(os.path.join("coding", "channel_coding_raw.xlsx"),
                       sheet_name="Channels", usecols=["channel_id", "stage1_result"])
stage2 = set(coding.loc[coding["stage1_result"] == "go to stage 2", "channel_id"])
excluded = set(coding.loc[coding["stage1_result"].fillna("").str.startswith("exclude"),
                          "channel_id"])
with_cashtag = set(matches.loc[matches["match_type"] == "cashtag", "channel_id"])
review_channels = (with_cashtag | stage2) - excluded
print(f"\nChannels for the review list: {len(review_channels)} "
      f"({len(with_cashtag)} with a cashtag, {len(stage2)} coded 'go to stage 2', "
      f"{len(excluded)} excluded in stage 1 removed)")
review_matches = matches[matches["channel_id"].isin(review_channels)]
pd.DataFrame({"channel_id": sorted(review_channels)}).to_csv(
    os.path.join(OUT, LABEL + "_review_channels.csv"), index=False)

review = (review_matches.groupby(["match_type", "matched_text"])
          .agg(n_matches=("video_id", "size"),
               n_shorts=("video_id", "nunique"),
               n_channels=("channel_id", "nunique"),
               permnos=("permno", lambda x: ";".join(sorted(set(x)))),
               example_title=("title", "first"))
          .reset_index()
          .sort_values("n_shorts", ascending=False))

os.makedirs(OUT, exist_ok=True)
mentions.drop(columns="title").to_csv(os.path.join(OUT, LABEL + "_mentions.csv"),
                                      index=False, encoding="utf-8")
review.to_csv(os.path.join(OUT, LABEL + "_review.csv"), index=False, encoding="utf-8-sig")

# ----------------------------------------------------------------------------
# Step 4: overview
# ----------------------------------------------------------------------------
shorts_with = mentions["video_id"].nunique()
print(f"\nShorts checked: {n_shorts:,} | Shorts with >= 1 mention: {shorts_with:,} "
      f"({100 * shorts_with / n_shorts:.2f} %)")
print("Mentions (Short x stock) by the way they were found first:")
print(mentions["match_type"].value_counts())
print("Shorts by number of stocks named:")
print(mentions.drop_duplicates("video_id")["n_stocks_in_short"]
      .clip(upper=6).value_counts().sort_index())
print("\nMost frequent matched texts (check for the exception list):")
print(review.head(40)[["match_type", "matched_text", "n_shorts", "n_channels"]]
      .to_string(index=False))
