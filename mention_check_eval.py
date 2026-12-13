# mention_check_eval.py
# Evaluation of the hand check of the automatic stock-mention matching.
# Rules fixed before the key was opened: protocol, decision log 2 Dec 2026.
# Run from the folder 02_Code:  python mention_check_eval.py
# Tools: pandas, openpyxl, re, dictionaries, loops, functions (course level).

import re
import math
import pandas as pd
import openpyxl

# ---------------------------------------------------------------
# 1. Files and fixed numbers
# ---------------------------------------------------------------
WORKBOOK = "coding/mention_check_final.xlsx"
KEY = "coding/mention_check_final_key.csv"
LINK = "constituents_data/sp1500_crsp_link.csv"
NAMES = "../01_Data/Original Data/WRDS_names_2026-10-18.csv"

N_POP_MATCHED = 10644      # Shorts with an automatic mention (population, 28 Nov 2026)
N_POP_ALL = 50037          # all Shorts of the final channels (population)
N_POP_UNMATCHED = N_POP_ALL - N_POP_MATCHED

# ---------------------------------------------------------------
# 2. Tickers of the stock universe (S&P 1500 cohort of 15 Oct 2024)
#    All tickers valid at some point in the analysis period.
# ---------------------------------------------------------------
link = pd.read_csv(LINK)
names = pd.read_csv(NAMES, usecols=["permno", "secinfostartdt", "secinfoenddt", "ticker"])
names = names[names["permno"].isin(link["permno"])]
names = names[(names["secinfoenddt"] >= "2024-10-15") & (names["secinfostartdt"] <= "2025-12-31")]
names = names.dropna(subset=["ticker"])

# dictionary ticker -> permno
ticker_to_permno = {}
for i, row in names.iterrows():
    ticker_to_permno[row["ticker"].upper()] = row["permno"]

# share classes of the same company count as one firm (rule b7):
# every permno is mapped to one "firm" key (the first permno of the company)
company = link.set_index("permno")["company_name"].str.replace(r"\s*(Class|Cl)\s*[A-Z]\b.*$", "", regex=True)
firm_of_permno = {}
for permno, name in company.items():
    first = company[company == name].index.min()
    firm_of_permno[permno] = first

def ticker_to_firm(t):
    """Return the firm key of a ticker, or None if the ticker is not in the universe."""
    t = t.upper().replace(".", "").replace("$", "").strip()
    if t in ticker_to_permno:
        return firm_of_permno[ticker_to_permno[t]]
    return None

# ---------------------------------------------------------------
# 3. How the coder's entries are read (rules (i)-(v), 2 Dec 2026)
# ---------------------------------------------------------------
# (iv) platform / product names: not a mention of the parent company
PLATFORMS = ["youtube", "youtbe", "youtubem", "instagram", "instagra", "ig", "facebook",
             "facebood", "fb", "linkedin", "tiktok", "x", "twitter", "twitter x", "x(twitter)",
             "x/twitter", "threads", "discord", "twitch", "telegram", "substack", "whatsapp",
             "waymo", "aws", "google cloud", "chatgpt", "gemini", "aliexpress", "temu",
             "bit.ly", "linktr", "seekingalpha", "seeking alpha", "thecompoundnews"]

# (v) cryptocurrencies: not stocks (row 118 "Ondo, Cake, Fantom" = three crypto tokens;
#     CAKE is also the ticker of The Cheesecake Factory, but here the crypto token is meant)
CRYPTO = ["btc", "sol", "solana", "sol/btc", "xrp", "ripple", "ondo", "cake", "fantom", "aioz"]

# (ii) names, lower-case tickers and obvious typos -> ticker (only firms that are stocks)
NAME_TO_TICKER = {
    "amazon": "AMZN", "amzn": "AMZN", "amazon (amzn)": "AMZN",
    "google": "GOOGL", "alphabet": "GOOGL", "google (googl)": "GOOGL",
    "adobe": "ADBE", "apple": "AAPL", "microsoft": "MSFT", "nvidia": "NVDA", "nvidia (nvda)": "NVDA",
    "tesla": "TSLA", "resla": "TSLA", "tesla mercedes benz": "TSLA",
    "palantir": "PLTR", "palentir": "PLTR", "$pltr": "PLTR",
    "amd (amd)": "AMD", "intel": "INTC", "intel (intc)": "INTC",
    "qualcomm": "QCOM", "qualcomm  (qcom)": "QCOM", "oracle": "ORCL", "netflix": "NFLX",
    "nike": "NKE", "uber": "UBER", "dell": "DELL", "hewlet packer": "HPE",
    "hewlett packardm vertiv holding": "HPE+VRT", "supermicro": "SMCI",
    "boeing": "BA", "berkshire hathaway": "BRK", "berskire hathaway": "BRK",
    "jpmorgan": "JPM", "jpmorganchase": "JPM", "goldman sachs": "GS", "visa": "V",
    "mastercard": "MA", "costco": "COST", "home depot": "HD", "walmart": "WMT",
    "target": "TGT", "chevron": "CVX", "at&t": "T", "coca-cola": "KO", "coca cola": "KO",
    "johnson&johnson": "JNJ", "p&g": "PG", "starbucks": "SBUX", "datadog": "DDOG",
    "cloudfare": "NET", "docusign": "DOCU", "roku": "ROKU", "robinhood": "HOOD",
    "robonhood": "HOOD", "roblox": "RBLX", "sofi": "SOFI", "rivian": "RIVN",
    "rician": "RIVN", "rivin": "RIVN", "lucid": "LCID", "nio": "NIO", "ford": "F",
    "mattel": "MAT", "spotify": "SPOT", "zoom video": "ZM", "uipath": "PATH", "ui": "PATH",
    "nikola": "NKLA", "soundhound": "SOUN", "$soun": "SOUN", "bigbearai": "BBAI",
    "d-wave": "QBTS", "ionq": "IONQ", "joby": "JOBY", "archer aviation": "ACHR",
    "hims&hers": "HIMS", "hers": "HIMS", "novo nordisk": "NVO", "duolingo": "DUOL",
    "lululemon": "LULU", "dollar tree": "DLTR", "elevance health": "ELV",
    "ulta beauty": "ULTA", "amentum holdings inc": "AMTM", "lumen": "LUMN",
    "veritone": "VERI", "veritone ai": "VERI", "cava": "CAVA", "cava stock": "CAVA",
    "dutch bros": "BROS", "occidental petroleum": "OXY", "conocophillips": "COP",
    "conoco philips": "COP", "apa corp": "APA", "devon energy": "DVN",
    "cenovus energy": "CVE", "vistra": "VST", "constelation energy/ceg": "CEG",
    "s&p global/spgi": "SPGI", "realty income corp": "O", "ltc properties": "LTC",
    "applied materials": "AMAT", "meta platforms": "META", "microstragety": "MSTR",
    "beyond meat": "BYND", "alibaba": "BABA", "nuburu ($buru)": "BURU",
    "ast space mobile": "ASTS", "ast spacemodile": "ASTS", "saleforce": "CRM",
    "ero copper corp": "ERO", "biontech": "BNTX", "iren": "IREN", "tem": "TEM",
    "cosco": "UNCLEAR", "coreview": "UNCLEAR", "doxcon": "UNCLEAR", "robloxedit": "UNCLEAR",
}

def read_entry(text):
    """Split one cell into a list of (original token, ticker or None)."""
    result = []
    if text is None:
        return result
    for tok in re.split(r"[;,]| and ", str(text)):
        tok = tok.strip()
        low = tok.lower()
        if tok == "" or low == "none":
            continue
        if low in ("youtubem robinhood",):          # two names without separator
            result.append((tok, "HOOD"))
            continue
        if low in PLATFORMS or low in CRYPTO:
            result.append((tok, None))
            continue
        if low in NAME_TO_TICKER:
            for t in NAME_TO_TICKER[low].split("+"):
                result.append((tok, t))
            continue
        result.append((tok, tok.replace("$", "").upper()))   # ticker written by the coder
    return result

def firms_of(pairs):
    """Keep only entries that are stocks of the universe; return a set of firm keys."""
    out = set()
    for tok, t in pairs:
        if t is None or t == "UNCLEAR":
            continue
        f = ticker_to_firm(t)
        if f is not None:
            out.add(f)
    return out

# (iii) entries only in a link / hashtag in a link block
ROW_LEVEL_LINK = ("only link", "only links", "all only in links", "all only links",
                  "both only links", "link", "only links ", "all only in link")
MANUAL_LINK_ROWS = {93: ["robinhood"], 296: ["amazon", "visa", "youtube"]}   # author, 2 Dec 2026

def is_link_only(order, tok, note):
    low = tok.lower()
    if order in MANUAL_LINK_ROWS and low in MANUAL_LINK_ROWS[order]:
        return True
    if note is None:
        return False
    n = str(note).lower().strip()
    if n in ROW_LEVEL_LINK or n.startswith("all only") or n.startswith("both only"):
        return True
    if ("link" in n or "hashtag" in n or "hashtah" in n) and low in n:
        return True
    return False

# (vi) channel-wide standard tags (one channel, 99.2 % of its Shorts)
STANDARD_TAG_ROWS = [17, 49, 56, 137, 163, 196, 208, 276, 299, 382, 398]
STANDARD_TAG_TICKERS = ["TSLA", "AMZN", "SOFI", "RIVN", "PLTR", "RBLX"]
STANDARD_TAG_FIRMS = set(ticker_to_firm(t) for t in STANDARD_TAG_TICKERS if ticker_to_firm(t) is not None)

# ---------------------------------------------------------------
# 4. Read the coding and the key
# ---------------------------------------------------------------
wb = openpyxl.load_workbook(WORKBOOK, read_only=True)
key = pd.read_csv(KEY)

text_rows = []
for r in wb["text_check"].iter_rows(min_row=2, values_only=True):
    if r[0] is None:
        continue
    order, video_id, entry, note = r[0], r[1], r[5], r[6]
    title_desc = (str(r[2] or "") + " " + str(r[3] or "")).lower()
    pairs = read_entry(entry)
    real, linkonly = set(), set()
    for tok, t in pairs:
        f = firms_of([(tok, t)])
        if len(f) == 0:
            continue
        if is_link_only(order, tok, note):
            linkonly |= f
        elif order in STANDARD_TAG_ROWS and f <= STANDARD_TAG_FIRMS \
                and tok.lower() not in title_desc and t.lower() not in title_desc:
            linkonly |= f      # only in the channel's standard tags -> not a mention
        else:
            real |= f
    text_rows.append({"order": order, "video_id": video_id, "entry": entry, "note": note,
                      "coder_firms": real, "coder_link_firms": linkonly - real})
text = pd.DataFrame(text_rows)

video_rows = []
for r in wb["video_check"].iter_rows(min_row=2, values_only=True):
    if r[0] is None:
        continue
    video_rows.append({"video_id": r[1], "available": str(r[3]).strip().lower(),
                       "video_entry": r[4], "video_firms": firms_of(read_entry(r[4]))})
video = pd.DataFrame(video_rows)

# automatic matches from the key
def auto_firms(s):
    if pd.isna(s) or s == "":
        return set()
    out = set()
    for t in str(s).split(";"):
        t = t.strip()
        if t.startswith("PERMNO"):                   # key has no ticker for this stock
            permno = int(t.replace("PERMNO", "").strip())
            out.add(firm_of_permno[permno])
        else:
            out |= firms_of([(t, t)])
    return out
key["auto_firms"] = key["auto_tickers"].apply(auto_firms)

df = key.merge(text, on="video_id", how="left")

# ---------------------------------------------------------------
# 5. Helper: share and 95 % confidence interval (course formula:
#    mean of a 0/1 variable, Y_bar +/- 1.96 * S / sqrt(n))
# ---------------------------------------------------------------
def share_ci(x):
    n = len(x)
    p = sum(x) / n
    s = math.sqrt(p * (1 - p) * n / (n - 1)) if n > 1 else 0   # sample standard deviation S'
    half = 1.96 * s / math.sqrt(n)
    return n, sum(x), p, max(0, p - half), min(1, p + half)

def show(label, x):
    n, k, p, lo, hi = share_ci(list(x))
    print(f"{label}: {k} of {n} = {100*p:.1f} % (95 % CI {100*lo:.1f} - {100*hi:.1f} %)")
    return p

# ---------------------------------------------------------------
# 6. Text check: precision and missed mentions
# ---------------------------------------------------------------
m = df[df["matched"] == True].copy()
u = df[df["matched"] == False].copy()

m["any_confirmed"] = m.apply(lambda r: len(r["auto_firms"] & r["coder_firms"]) > 0, axis=1)
m["all_confirmed"] = m.apply(lambda r: r["auto_firms"] <= r["coder_firms"], axis=1)
m["extra_missed"] = m.apply(lambda r: len(r["coder_firms"] - r["auto_firms"]) > 0, axis=1)
u["missed"] = u["coder_firms"].apply(lambda s: len(s) > 0)

print("=== TEXT CHECK ===")
p_any = show("Matched Shorts with >= 1 automatic stock confirmed (Short-level precision)", m["any_confirmed"])
show("Matched Shorts with all automatic stocks confirmed", m["all_confirmed"])
pairs_auto = sum(len(s) for s in m["auto_firms"])
pairs_ok = sum(len(a & c) for a, c in zip(m["auto_firms"], m["coder_firms"]))
print(f"Mention-level precision (Short x stock): {pairs_ok} of {pairs_auto} = {100*pairs_ok/pairs_auto:.1f} %")
pairs_link = sum(len(a & l) for a, l in zip(m["auto_firms"], m["coder_link_firms"]))
print(f"  of the wrong automatic mentions, explained by links / standard text: {pairs_link} of {pairs_auto - pairs_ok}")
show("Matched Shorts with an additional stock the program missed", m["extra_missed"])
p_miss = show("Non-matched Shorts that name >= 1 S&P 1500 stock (missed Shorts)", u["missed"])

tp = p_any * N_POP_MATCHED
fn = p_miss * N_POP_UNMATCHED
print(f"Indicative Short-level recall: {tp:.0f} / ({tp:.0f} + {fn:.0f}) = {100*tp/(tp+fn):.1f} %")

# ---------------------------------------------------------------
# 7. Video check
# ---------------------------------------------------------------
v = video.merge(df[["video_id", "matched", "auto_firms", "coder_firms", "coder_link_firms"]],
                on="video_id", how="left")
v = v[v["available"] == "yes"].copy()
v["text_all"] = v.apply(lambda r: r["coder_firms"] | r["coder_link_firms"], axis=1)
v["video_only"] = v.apply(lambda r: len(r["video_firms"] - r["text_all"]) > 0, axis=1)
v["auto_in_video"] = v.apply(lambda r: len(r["auto_firms"] & r["video_firms"]) > 0, axis=1)
v["any_in_video"] = v["video_firms"].apply(lambda s: len(s) > 0)

print("=== VIDEO CHECK ===")
vm = v[v["matched"] == True]
vu = v[v["matched"] == False]
show("Matched Shorts: >= 1 automatic stock also mentioned in the video", vm["auto_in_video"])
show("Matched Shorts: >= 1 stock only in the video (not in text)", vm["video_only"])
show("Non-matched Shorts: >= 1 S&P 1500 stock in the video", vu["any_in_video"])
p_vo_u = show("Non-matched Shorts: >= 1 stock only in the video (not in text)", vu["video_only"])

# ---------------------------------------------------------------
# 8. Lists for checking (no titles, only codes)
# ---------------------------------------------------------------
pd.set_option("display.width", 250)
pd.set_option("display.max_colwidth", 80)
print("=== matched Shorts not confirmed (false positives) ===")
fp = m[~m["any_confirmed"]]
print(fp[["order", "auto_tickers", "entry", "note"]].to_string(index=False))
print("=== non-matched Shorts with a stock (missed) ===")
print(u[u["missed"]][["order", "entry", "note"]].to_string(index=False))
print("=== entries not mapped to a ticker ===")
unknown = set()
for e in list(text["entry"]) + list(video["video_entry"]):
    for tok, t in read_entry(e):
        if t is not None and t != "UNCLEAR" and ticker_to_firm(t) is None:
            unknown.add(tok)
print(sorted(unknown))

out = df.copy()
for c in ["auto_firms", "coder_firms", "coder_link_firms"]:
    out[c] = out[c].apply(lambda s: ";".join(str(x) for x in sorted(s)))
out.to_csv("coding/mention_check_final_results.csv", index=False)

# ---------------------------------------------------------------
# 9. Additional figures for the thesis text
# ---------------------------------------------------------------
print("=== ADDITIONAL ===")
# upper bound when no missed Short is found: 1 - 0.05^(1/n) (one-sided 95 %)
# NOTE: not a course method (exact binomial bound for zero events) -> to be agreed
n_u = len(u)
upper = 1 - 0.05 ** (1 / n_u) if u["missed"].sum() == 0 else None
if upper is not None:
    fn_max = upper * N_POP_UNMATCHED
    print(f"Zero missed Shorts in {n_u}: one-sided 95 % upper bound {100*upper:.2f} % "
          f"-> at most {fn_max:.0f} missed Shorts -> recall >= {100*tp/(tp+fn_max):.1f} %")
# Shorts that mention a stock anywhere (text or video)
vm2 = v[v["matched"] == True].copy()
vm2["any_anywhere"] = vm2.apply(lambda r: len(r["coder_firms"]) > 0 or len(r["video_firms"]) > 0, axis=1)
p_m_any = show("Matched Shorts with >= 1 S&P 1500 stock in text or video", vm2["any_anywhere"])
p_u_vid = vu["any_in_video"].mean()
a = p_any * N_POP_MATCHED
b = p_u_vid * N_POP_UNMATCHED
print(f"Estimated Shorts with a correct text mention: {a:.0f}")
print(f"Estimated non-matched Shorts with a stock only in the video: {b:.0f}")
print(f"Share of all Shorts that mention an S&P 1500 stock (text or video) captured by the text method: "
      f"{100*a/(p_m_any*N_POP_MATCHED + b):.1f} %")
