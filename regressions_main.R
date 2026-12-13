# =============================================================================
# regressions_main.R  (4 Dec 2026; additional analyses added 7 Dec 2026)
# Main regressions, robustness checks and additional analyses on the final panel
#
# What this script does
#   Step 1  reads panel_data/final_panel.csv (made by final_panel.py)
#   Step 2  defines one function that estimates one model and returns the
#           coefficient(s) of the Shorts variable(s) with two kinds of
#           standard errors
#   Step 3  main models (Section 5.4); Step 3b saves all coefficients of the
#           four main models in results/main_models_full.csv (main table):
#             day t   : Y_it   = b0 * D_it + controls + stock FE + day FE
#             day t+1 : Y_it+1 = b1 * D_it + d * D_it+1 + controls + stock FE + day FE
#           for abnormal volume (H1) and abnormal return (RQ2)
#   Step 4  robustness checks chosen on 29 Nov 2026 (Section 5.6):
#             R1 without earnings days, R2 number / log(1 + number) of Shorts,
#             R3 Shorts naming exactly one stock, R4 without tags,
#             R5/R6 longer benchmark windows for abnormal volume
#             (numbers in the thesis; protocol numbers: R17, R16, R13, R15, R11/R12)
#   Step 5  additional analyses (added 7 Dec 2026):
#             A1 separately for S&P 500, MidCap 400 and SmallCap 600
#             A2 without the 10 stocks with the most stock-days with a Short
#             A3 placebo: volume and return on day t-1, before the Short existed
#             A4 Shorts published before the open vs. during trading hours
#             Event path: volume and return on days t-5 ... t+5 (Figure E)
#   Step 6  saves all results in results/regressions_main.csv
#
# Run in RStudio with the working directory set to 02_Code
# (Session -> Set Working Directory -> Choose Directory).
# Runtime: several minutes per model (446,467 stock-days, 304 day dummies);
# about 70 models in total -> several hours (e.g. overnight). The results file
# is saved after every block, so nothing is lost if the run is stopped.
#
# Standard errors (decided 29 Nov 2026, supervisor's permission 25 Nov 2026)
#   Main: clustered by stock AND by trading day ("two-way clustering").
#   Comparison: clustered by stock only (vcovHC, method = "arellano", as in
#   Foundations of Statistics, Project 2).
#   Why two dimensions?
#   - Days of the same stock are not independent (a stock that is "hot" this
#     week is hot on several days): clustering by stock allows this.
#   - Stocks on the same day are not independent either (on a market-wide news
#     day many stocks move together): clustering by day allows this.
#   Clustering by stock only would ignore the second problem and could make the
#   standard errors too small.
#   How it works (plm documentation, ?vcovDC, plm version 2.6.3): vcovDC adds
#   the covariance matrix clustered by stock and the one clustered by day and
#   subtracts the heteroskedasticity-robust (White) matrix, which would
#   otherwise be counted twice (Thompson, 2011; Cameron, Gelbach & Miller, 2011).
#   NOTE: vcovDC was not covered in the courses (only vcovHC); it is used with
#   the supervisor's explicit permission.
#
# Tests: two-sided at the 5 % level for all coefficients (decided 4 Dec 2026).
# MDE = 2.80 * two-way clustered SE (Bloom, 1995, p. 550, Table 1).
# =============================================================================

library(tidyverse)   # read_csv, filter, mutate, select, bind_rows
library(plm)         # panel regressions with fixed effects (Lab 8 / Project 2)
library(lmtest)      # coeftest: t-tests with a chosen covariance matrix (Lab 6)

dir.create("results", showWarnings = FALSE)

# -----------------------------------------------------------------------------
# Step 1: read the panel
# -----------------------------------------------------------------------------
panel <- read_csv("panel_data/final_panel.csv",
                  col_types = cols(date = col_character()))
cat("Stock-days:", nrow(panel), "| stocks:", n_distinct(panel$permno),
    "| days with a Short:", sum(panel$d_short), "\n")

# -----------------------------------------------------------------------------
# Step 2: function that estimates ONE model
# -----------------------------------------------------------------------------
# Arguments
#   data      the data used (whole panel or a subset)
#   outcome   name of the dependent variable, e.g. "abn_vol"
#   treat     name(s) of the Shorts variable(s), e.g. "d_short"; with two names
#             (A4) both are in the model and one result row is returned per name
#   controls  names of the control variables
#   label     short description for the results table
estimate <- function(data, outcome, treat, controls, label) {

  # keep only the columns of this model and the rows where all of them exist
  # (otherwise a missing value in an unused column would drop rows)
  d <- data %>%
    select(permno, date, all_of(c(outcome, treat, controls))) %>%
    drop_na()

  # formula: outcome ~ Shorts variable(s) + controls + day dummies
  # factor(date) = one dummy per trading day (day fixed effects);
  # model = "within" removes the mean of every stock (stock fixed effects)
  f <- as.formula(paste(outcome, "~", paste(c(treat, controls), collapse = " + "),
                        "+ factor(date)"))
  model <- plm(f, data = d, index = c("permno", "date"), model = "within")

  # covariance matrices
  v_two   <- vcovDC(model)                                   # stock AND day
  v_stock <- vcovHC(model, method = "arellano", cluster = "group")   # stock only

  # t-tests (two-sided)
  ct_two   <- coeftest(model, vcov. = v_two)
  ct_stock <- coeftest(model, vcov. = v_stock)

  # one row per Shorts variable (usually one; two in A4)
  rows <- tibble()
  for (tr in treat) {
    label_tr <- if (length(treat) > 1) paste0(label, " [", tr, "]") else label
    rows <- bind_rows(rows, tibble(
      model      = label_tr,
      outcome    = outcome,
      treatment  = tr,
      coef       = ct_two[tr, "Estimate"],
      se_twoway  = ct_two[tr, "Std. Error"],
      p_twoway   = ct_two[tr, "Pr(>|t|)"],
      se_stock   = ct_stock[tr, "Std. Error"],
      p_stock    = ct_stock[tr, "Pr(>|t|)"],
      mde_twoway = 2.80 * ct_two[tr, "Std. Error"],      # Bloom (1995)
      n_obs      = nrow(d),
      n_treated  = sum(d[[tr]] > 0),
      n_stocks   = n_distinct(d$permno)))
  }
  rows
}

# controls (all measured before the Short, Section 5.4)
ctrl_t  <- c("abn_vol_lag1", "abn_ret_lag1", "car_m5_m2", "earn_t")
ctrl_t1 <- c("d_short_lead1", "abn_vol_lag1", "abn_ret_lag1", "car_m5_m2", "earn_t1")

# the four main models for a given data set (used again in A1 and A2)
main_four <- function(data, prefix) {
  bind_rows(
    estimate(data, "abn_vol",       "d_short", ctrl_t,  paste0(prefix, ", volume, day t")),
    estimate(data, "abn_vol_lead1", "d_short", ctrl_t1, paste0(prefix, ", volume, day t+1")),
    estimate(data, "abn_ret",       "d_short", ctrl_t,  paste0(prefix, ", return, day t")),
    estimate(data, "abn_ret_lead1", "d_short", ctrl_t1, paste0(prefix, ", return, day t+1")))
}

# -----------------------------------------------------------------------------
# Step 3: main models
# -----------------------------------------------------------------------------
results <- main_four(panel, "Main")
print(results, width = Inf)
write_csv(results, "results/regressions_main.csv")       # saved after each block

# Step 3b (added 9 Dec 2026): ALL coefficients of the four main models (except
# the day dummies) for the main results table -> results/main_models_full.csv
# (same as main_table.R)
estimate_full <- function(data, outcome, treat, controls, label) {
  d <- data %>%
    select(permno, date, all_of(c(outcome, treat, controls))) %>%
    drop_na()
  f <- as.formula(paste(outcome, "~", paste(c(treat, controls), collapse = " + "),
                        "+ factor(date)"))
  model <- plm(f, data = d, index = c("permno", "date"), model = "within")
  ct_two   <- coeftest(model, vcov. = vcovDC(model))
  ct_stock <- coeftest(model, vcov. = vcovHC(model, method = "arellano", cluster = "group"))
  r2_within <- summary(model)$r.squared["rsq"]     # within R-squared
  rows <- tibble()
  for (term in c(treat, controls)) {
    rows <- bind_rows(rows, tibble(
      model = label, outcome = outcome, term = term,
      coef = ct_two[term, "Estimate"],
      se_twoway = ct_two[term, "Std. Error"], p_twoway = ct_two[term, "Pr(>|t|)"],
      se_stock = ct_stock[term, "Std. Error"], p_stock = ct_stock[term, "Pr(>|t|)"],
      n_obs = nrow(d), n_stocks = n_distinct(d$permno), r2_within = r2_within))
  }
  rows
}
full <- bind_rows(
  estimate_full(panel, "abn_vol",       "d_short", ctrl_t,  "Main, volume, day t"),
  estimate_full(panel, "abn_vol_lead1", "d_short", ctrl_t1, "Main, volume, day t+1"),
  estimate_full(panel, "abn_ret",       "d_short", ctrl_t,  "Main, return, day t"),
  estimate_full(panel, "abn_ret_lead1", "d_short", ctrl_t1, "Main, return, day t+1"))
write_csv(full, "results/main_models_full.csv")

# -----------------------------------------------------------------------------
# Step 4: robustness checks R1 - R6
# -----------------------------------------------------------------------------
# R1 (protocol: R17): without earnings days (announcement on t-1 or t; for day
# t+1 on t-1, t or t+1). The earnings control is then always 0 and is left out.
no_earn_t  <- panel %>% filter(earn_t == 0)
no_earn_t1 <- panel %>% filter(earn_t1 == 0)
ctrl_t_noearn  <- setdiff(ctrl_t,  "earn_t")
ctrl_t1_noearn <- setdiff(ctrl_t1, "earn_t1")
results <- bind_rows(results,
  estimate(no_earn_t,  "abn_vol",       "d_short", ctrl_t_noearn,  "R1 no earnings days, volume, day t"),
  estimate(no_earn_t1, "abn_vol_lead1", "d_short", ctrl_t1_noearn, "R1 no earnings days, volume, day t+1"),
  estimate(no_earn_t,  "abn_ret",       "d_short", ctrl_t_noearn,  "R1 no earnings days, return, day t"),
  estimate(no_earn_t1, "abn_ret_lead1", "d_short", ctrl_t1_noearn, "R1 no earnings days, return, day t+1"))
write_csv(results, "results/regressions_main.csv")

# R2 (protocol: R16): number of Shorts and log(1 + number of Shorts) instead of the indicator
# (count models for returns added 9 Dec 2026, so that both measures are used for both outcomes)
results <- bind_rows(results,
  estimate(panel, "abn_vol",       "n_shorts",   ctrl_t,  "R2 count, volume, day t"),
  estimate(panel, "abn_vol_lead1", "n_shorts",   ctrl_t1, "R2 count, volume, day t+1"),
  estimate(panel, "abn_ret",       "n_shorts",   ctrl_t,  "R2 count, return, day t"),
  estimate(panel, "abn_ret_lead1", "n_shorts",   ctrl_t1, "R2 count, return, day t+1"),
  estimate(panel, "abn_vol",       "log_shorts", ctrl_t,  "R2 log, volume, day t"),
  estimate(panel, "abn_vol_lead1", "log_shorts", ctrl_t1, "R2 log, volume, day t+1"),
  estimate(panel, "abn_ret",       "log_shorts", ctrl_t,  "R2 log, return, day t"),
  estimate(panel, "abn_ret_lead1", "log_shorts", ctrl_t1, "R2 log, return, day t+1"))
write_csv(results, "results/regressions_main.csv")

# R3 (protocol: R13), changed 9 Dec 2026 (supervisor's suggestion): the full
# panel is kept and the Shorts are split into two indicators in one model
# (like A4): d_short_single = >= 1 Short naming exactly one firm,
# d_short_multi = >= 1 Short naming several firms. Both are compared with
# stock-days without any Short; a stock-day can have both kinds.
# (Before 9 Dec 2026, stock-days with only multi-firm Shorts were left out.)
results <- bind_rows(results,
  estimate(panel, "abn_vol",       c("d_short_single", "d_short_multi"), ctrl_t,  "R3 single vs multi, volume, day t"),
  estimate(panel, "abn_vol_lead1", c("d_short_single", "d_short_multi"), ctrl_t1, "R3 single vs multi, volume, day t+1"),
  estimate(panel, "abn_ret",       c("d_short_single", "d_short_multi"), ctrl_t,  "R3 single vs multi, return, day t"),
  estimate(panel, "abn_ret_lead1", c("d_short_single", "d_short_multi"), ctrl_t1, "R3 single vs multi, return, day t+1"))
write_csv(results, "results/regressions_main.csv")

# R4 (protocol: R15): mentions found without the tags
results <- bind_rows(results,
  estimate(panel, "abn_vol",       "d_short_notags", ctrl_t,  "R4 no tags, volume, day t"),
  estimate(panel, "abn_vol_lead1", "d_short_notags", ctrl_t1, "R4 no tags, volume, day t+1"),
  estimate(panel, "abn_ret",       "d_short_notags", ctrl_t,  "R4 no tags, return, day t"),
  estimate(panel, "abn_ret_lead1", "d_short_notags", ctrl_t1, "R4 no tags, return, day t+1"))
write_csv(results, "results/regressions_main.csv")

# R5 / R6 (protocol: R11 / R12): abnormal volume with a 60-day and a 252-day
# benchmark window. The lagged-volume control is the lag of the SAME measure as
# the outcome (as in the main model). replace() swaps one name in the list.
ctrl_t_60   <- replace(ctrl_t,  ctrl_t  == "abn_vol_lag1", "abn_vol_60_lag1")
ctrl_t1_60  <- replace(ctrl_t1, ctrl_t1 == "abn_vol_lag1", "abn_vol_60_lag1")
ctrl_t_252  <- replace(ctrl_t,  ctrl_t  == "abn_vol_lag1", "abn_vol_252_lag1")
ctrl_t1_252 <- replace(ctrl_t1, ctrl_t1 == "abn_vol_lag1", "abn_vol_252_lag1")
results <- bind_rows(results,
  estimate(panel, "abn_vol_60",        "d_short", ctrl_t_60,   "R5 60 days, volume, day t"),
  estimate(panel, "abn_vol_60_lead1",  "d_short", ctrl_t1_60,  "R5 60 days, volume, day t+1"),
  estimate(panel, "abn_vol_252",       "d_short", ctrl_t_252,  "R6 252 days, volume, day t"),
  estimate(panel, "abn_vol_252_lead1", "d_short", ctrl_t1_252, "R6 252 days, volume, day t+1"))
write_csv(results, "results/regressions_main.csv")

# -----------------------------------------------------------------------------
# Step 5: additional analyses (added 7 Dec 2026)
# -----------------------------------------------------------------------------
# A1: the four main models separately for each index segment
for (seg in c("SP500", "SP400", "SP600")) {
  results <- bind_rows(results,
    main_four(panel %>% filter(sp_index == seg), paste0("A1 ", seg)))
  write_csv(results, "results/regressions_main.csv")
}

# A2: without the 10 stocks with the most stock-days with a Short
# (ranking by the number of stock-days with d_short = 1; ties by permno)
top10 <- panel %>%
  group_by(permno) %>%
  summarise(short_days = sum(d_short)) %>%
  arrange(desc(short_days), permno) %>%
  head(10)
print(top10)
results <- bind_rows(results,
  main_four(panel %>% filter(!(permno %in% top10$permno)), "A2 without top 10"))
write_csv(results, "results/regressions_main.csv")

# A3: placebo on day t-1. A Short published on day t cannot have been seen on
# day t-1, so a positive coefficient would mean that Shorts are made about
# stocks that are already traded more (selection / reverse causality).
# Controls are measured BEFORE day t-1 (day t-2, CAR t-6...t-3, earnings on
# t-2 or t-1) plus the Short indicator of day t-1 itself.
ctrl_placebo <- c("d_short_lag1", "abn_vol_lag2", "abn_ret_lag2", "car_m6_m3", "earn_m1")
results <- bind_rows(results,
  estimate(panel, "abn_vol_lag1", "d_short", ctrl_placebo, "A3 placebo, volume, day t-1"),
  estimate(panel, "abn_ret_lag1", "d_short", ctrl_placebo, "A3 placebo, return, day t-1"))
write_csv(results, "results/regressions_main.csv")

# A4: Shorts published before the trading of their day (after the previous
# close, on a non-trading day or before 9:30) vs. Shorts published only during
# trading hours. Both indicators are in the same model; the comparison group
# is stock-days without a Short.
results <- bind_rows(results,
  estimate(panel, "abn_vol", c("d_short_pre", "d_short_intraday"), ctrl_t, "A4 timing, volume, day t"),
  estimate(panel, "abn_ret", c("d_short_pre", "d_short_intraday"), ctrl_t, "A4 timing, return, day t"))
write_csv(results, "results/regressions_main.csv")

# Event path (Figure E): outcome on day t+k for k = -5 ... +5, explained by the
# Short indicator of day t, with stock and day fixed effects and the earnings
# indicator of day t+k. No lagged controls, because for k < 0 they would be
# measured after the outcome day.
for (k in -5:5) {
  name <- if (k < 0) paste0("m", -k) else paste0("p", k)
  results <- bind_rows(results,
    estimate(panel, paste0("abn_vol_ev_", name), "d_short", paste0("earn_ev_", name),
             paste0("Event k=", k, ", volume")),
    estimate(panel, paste0("abn_ret_ev_", name), "d_short", paste0("earn_ev_", name),
             paste0("Event k=", k, ", return")))
  write_csv(results, "results/regressions_main.csv")
}

# -----------------------------------------------------------------------------
# Step 6: show everything
# -----------------------------------------------------------------------------
# abnormal volume is a log ratio: 100 * (exp(coef) - 1) = change in % of normal turnover
results <- results %>%
  mutate(coef_pct_volume = ifelse(str_detect(outcome, "abn_vol"),
                                  100 * (exp(coef) - 1), NA))
print(results, n = Inf, width = Inf)
write_csv(results, "results/regressions_main.csv")
cat("Saved: results/regressions_main.csv (", nrow(results), "models )\n")
