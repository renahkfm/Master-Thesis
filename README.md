# Following the Attention? Finfluencer YouTube Shorts and Stock Market Activity

Code of the master thesis by Renah Kaufmann (MSc in Business Analytics,
Catolica Lisbon School of Business & Economics; supervisor: Filipa Reis).

The thesis examines whether stock mentions in YouTube Shorts by financial
influencers are associated with the abnormal trading volume and abnormal
returns of S&P 1500 stocks (15 October 2024 - 31 December 2025).

## Data availability

This repository contains the **code only**, plus a few small input files that
were created for the thesis from public sources (S&P 1500 constituent lists
from SEC Form N-PORT and S&P Dow Jones Indices press releases, the exception
list and alternative names of the stock-mention rule) and the estimated
regression coefficients.

- **YouTube data** were collected through the YouTube Researcher Program. Under
  its terms, the collected data cannot be shared.
- **CRSP and Compustat data** are licensed through Wharton Research Data
  Services (WRDS) and cannot be shared.

The code therefore reproduces the results only with access to these sources.
API keys are never stored in the code; they are read from environment
variables:

    export YT_API_KEY="YOUR_KEY"
    export SEC_USER_AGENT="Firstname Lastname your.email@example.com"

## Software

Python 3 (pandas, numpy, requests, google-api-python-client, matplotlib,
openpyxl) and R (plm, lmtest, tidyverse; pwr for the pilot power analysis).
All scripts are run from the repository folder.

## Order of the scripts

**1. Stock universe (thesis Section 3.1, Appendix C)**
1. `sp1500_constituents.py` - S&P 1500 constituents on 15 Oct 2024 (SEC N-PORT + index changes)
2. `link_constituents_crsp.py` - link to CRSP identifiers (needs CRSP Names file from WRDS)

**2. Finding channels and collecting videos (Section 3.2)**
3. `channel_candidates.py` - keyword search, channel data and complete upload lists
4. `search_diagnostics.py` - tests of the YouTube search (depth and stability)
5. `truncation_check.py` - channels whose upload list was cut off
6. `short_aspect_ratio.py` - aspect ratio of videos up to 180 seconds (definition of a Short)

**3. Selecting finfluencer channels (Section 3.2, Appendices A and B)**
7. `mention_matching.py` - automatic stock-mention rule (also used for condition 3)
8. `mention_review_prep.py` - review of frequent matches for the exception list
9. `c3_check.py` - condition 3: at least one S&P 1500 mention
10. `coding_prep.py` - workbooks for the manual channel coding
11. `india_auto_exclude.py` - automatic exclusion of Indian-market channels
12. `final_sample_check.py` - final list of 206 channels
13. `recollect_truncated.py` - re-collection of cut-off channels of the final sample
14. `self_consistency_sample.py` - sample for the self-consistency recode

**4. Hand check of the stock-mention rule (Section 3.2, Appendix A)**
15. `mention_check_final.py` - draws the 400 Shorts for the hand check
16. `mention_check_eval.py` - evaluates the hand check

**5. Panel, estimation and figures (Sections 3.3-3.6 and 4.1-4.5, Appendices E-H)**
17. `final_panel.py` - stock x trading-day panel with all variables
18. `regressions_main.R` - main models, robustness checks R1-R6, additional analyses A1-A4, event path
19. `main_table.R` - full coefficient table of the main models (Appendix E)
20. `figure_event_path.py`, `figures_thesis.py`, `figures_appendix.py` - figures

**6. Pilot analysis (Appendix D; not used for the final results)**
`pilot_panel.py`, `power_mde.R`, `timing_shares.py`, `event_by_timing.py`,
`preliminary_comparison.py`, `mention_check_sample.py`

**7. Second search round (described in Section 3.2, not part of the final sample)**
`stock_search_pilot.py`, `stock_search_pilot_channels.py`, `stock_search_full.py`,
`channel_stats.py`, `new_channel_uploads.py`

## Note on section numbers

The section numbers in this README refer to the submitted thesis. Section
numbers in the comments of some scripts refer to an earlier draft.

## Note on characters

The scripts use ASCII characters only, with three intended exceptions inside
regular expressions: the rupee sign in `coding_prep.py` and
`india_auto_exclude.py` (Indian-market terms) and the typographic apostrophe in
`mention_matching.py` (word boundaries of tickers).

## Use of generative AI

The generative AI assistant Claude (Anthropic) was used to help write,
structure, comment and debug the code. All code was reviewed by the author.
