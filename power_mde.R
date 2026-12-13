# =============================================================================
# power_mde.R  (15 Nov 2026)
# Minimum detectable effect (MDE) for H1 (abnormal volume) and H2 (abnormal
# return) with the pilot data.
#
# Idea (course: Causality and Randomized Experiments, pwr.t.test / MDE):
#   1. Estimate the panel model WITHOUT the Shorts variable (stock fixed
#      effects, day dummies, control variables) and take the standard
#      deviation of the residuals = the variation the model cannot explain.
#   2. Treated group = stock-days with at least one Short (short_d = 1),
#      control group = all other stock-days.
#   3. pwr.t.test needs equal groups. With unequal groups (n1, n2) a t-test
#      has the same precision as an equal-group test with
#      n_eff = 2 / (1/n1 + 1/n2) observations per group.
#   4. pwr.t.test gives the MDE in Cohen's d (alpha = 0.05, power = 0.80).
#      MDE in units of the outcome = d * residual standard deviation.
# Caveat: pwr assumes independent observations. Days of the same stock are
# correlated and Shorts are concentrated in few stocks, so the true MDE is
# LARGER than this number (this is a lower bound).
# =============================================================================

library(tidyverse)   # data handling (read_csv, mutate, group_by, lag, lead)
library(plm)         # panel regressions (Foundations of Statistics, Lab 8)
# Note: plm also has functions called lag() and lead() for panel data.
# To use the simple dplyr versions inside group_by(), we write dplyr::lag()
# and dplyr::lead() ("package::function" = take the function from this package).
library(pwr)         # power / MDE (Causality and Randomized Experiments)

# -----------------------------------------------------------------------------
# Step 1: read the data
# -----------------------------------------------------------------------------
panel <- read_csv("panel_data/panel_abnormal.csv",
                  col_types = cols(date = col_character()))
price <- read_csv("panel_data/crsp_extra.csv",
                  col_types = cols(date = col_character()))
earn  <- read_csv("../01_Data/Original Data/WRDS_earnings_dates_2026-11-15.csv",
                  col_types = cols(.default = col_character()))

# keep only the closing price (needed for the USD 5 filter)
price <- price %>% select(permno, date, price)

# earnings days: one row per stock and announcement date
earn <- earn %>%
  filter(!is.na(rdq)) %>%
  transmute(permno = as.numeric(LPERMNO), date = rdq, ea = 1) %>%
  distinct()

# -----------------------------------------------------------------------------
# Step 2: put everything together and build the variables
# -----------------------------------------------------------------------------
panel <- panel %>%
  left_join(price, by = c("permno", "date")) %>%
  left_join(earn,  by = c("permno", "date")) %>%
  mutate(ea = ifelse(is.na(ea), 0, ea)) %>%       # no announcement = 0
  arrange(permno, date) %>%
  group_by(permno) %>%                            # lags/leads within one stock
  mutate(
    # controls, all measured BEFORE the Short (Section 5.4)
    abn_vol_l1 = dplyr::lag(abn_vol, 1),                 # abnormal volume on t-1
    abn_ret_l1 = dplyr::lag(abn_ret, 1),                 # abnormal return on t-1
    cumret_25  = dplyr::lag(abn_ret, 2) + dplyr::lag(abn_ret, 3) +
                 dplyr::lag(abn_ret, 4) + dplyr::lag(abn_ret, 5),  # sum of t-5 ... t-2
    price_l1   = dplyr::lag(price, 1),                   # price on t-1 (USD 5 filter)
    # earnings indicator: announcement between t-1 and t+h
    ea_h0 = ifelse(dplyr::lag(ea, 1) + ea > 0, 1, 0),                 # h = 0
    ea_h1 = ifelse(dplyr::lag(ea, 1) + ea + dplyr::lead(ea, 1) > 0, 1, 0),   # h = 1
    # outcomes on the next trading day (h = 1)
    abn_vol_f1 = dplyr::lead(abn_vol, 1),
    abn_ret_f1 = dplyr::lead(abn_ret, 1)
  ) %>%
  ungroup() %>%
  filter(price_l1 >= 5)                           # sample filter (Section 5.3)

# -----------------------------------------------------------------------------
# Step 3: function that computes the MDE for one outcome
# -----------------------------------------------------------------------------
mde_for <- function(data, outcome, ea_var, label) {

  # keep only rows where outcome and all controls are available
  d <- data %>%
    select(permno, date, short_d, y = all_of(outcome),
           abn_vol_l1, abn_ret_l1, cumret_25, ea_x = all_of(ea_var)) %>%
    drop_na()

  # panel model WITHOUT Shorts: stock fixed effects (model = "within")
  # and day dummies (factor(date)), as in Lab 8
  model <- plm(y ~ abn_vol_l1 + abn_ret_l1 + cumret_25 + ea_x + factor(date),
               data = d, index = c("permno", "date"), model = "within")

  resid_sd <- sd(residuals(model))                # unexplained variation

  # group sizes
  n1 <- sum(d$short_d == 1)                       # stock-days with a Short
  n2 <- sum(d$short_d == 0)                       # stock-days without
  n_eff <- 2 / (1 / n1 + 1 / n2)                  # effective group size

  # MDE in Cohen's d (two-sided test, alpha = 0.05, power = 0.80)
  d_mde <- pwr.t.test(n = n_eff, sig.level = 0.05, power = 0.80,
                      type = "two.sample", alternative = "two.sided")$d

  tibble(outcome = label, n_treated = n1, n_control = n2,
         n_eff = round(n_eff), resid_sd = resid_sd,
         mde_d = d_mde, mde_units = d_mde * resid_sd)
}

# -----------------------------------------------------------------------------
# Step 4: run it for H1 and H2, on day t (h = 0) and day t+1 (h = 1)
# -----------------------------------------------------------------------------
results <- bind_rows(
  mde_for(panel, "abn_vol",    "ea_h0", "H1 abnormal volume, day t"),
  mde_for(panel, "abn_vol_f1", "ea_h1", "H1 abnormal volume, day t+1"),
  mde_for(panel, "abn_ret",    "ea_h0", "H2 abnormal return (%), day t"),
  mde_for(panel, "abn_ret_f1", "ea_h1", "H2 abnormal return (%), day t+1")
)

# abnormal volume is a log ratio: exp(MDE) - 1 = MDE in percent of normal turnover
results <- results %>%
  mutate(mde_percent_of_normal_volume =
           ifelse(str_detect(outcome, "volume"), 100 * (exp(mde_units) - 1), NA))

print(results, width = Inf)
write_csv(results, "panel_data/power_mde.csv")

# =============================================================================
# Step 5 (added 15 Nov 2026): MDE with standard errors clustered by stock
# -----------------------------------------------------------------------------
# pwr.t.test assumes independent observations. Days of the same stock are
# correlated, so we now use the standard error of the Shorts coefficient
# clustered by stock (vcovHC, method = "arellano", as in Lab 8).
# For a two-sided test at 5 % with 80 % power:
#   MDE = (1.96 + 0.84) * SE = 2.80 * SE
#   qnorm(0.975) = 1.96 (critical value), qnorm(0.80) = 0.84 (power)
# We only use the STANDARD ERROR, not the estimated coefficient: the power
# analysis describes the design and should not depend on the pilot result.
# The Shorts variable here is the indicator short_d (1 = at least one Short).
# =============================================================================

mde_clustered <- function(data, outcome, ea_var, label) {

  d <- data %>%
    select(permno, date, short_d, y = all_of(outcome),
           abn_vol_l1, abn_ret_l1, cumret_25, ea_x = all_of(ea_var)) %>%
    drop_na()

  # same model as Step 3, but now WITH the Shorts indicator
  model <- plm(y ~ short_d + abn_vol_l1 + abn_ret_l1 + cumret_25 + ea_x +
                 factor(date),
               data = d, index = c("permno", "date"), model = "within")

  # covariance matrix clustered by stock (Lab 8)
  vc <- plm::vcovHC(model, method = "arellano")
  se_short <- sqrt(vc["short_d", "short_d"])     # clustered SE of Shorts

  factor_mde <- qnorm(0.975) + qnorm(0.80)        # = 2.80
  tibble(outcome = label,
         n_obs = nrow(d),
         n_stocks = n_distinct(d$permno),
         se_clustered = se_short,
         mde_clustered = factor_mde * se_short)
}

results_cl <- bind_rows(
  mde_clustered(panel, "abn_vol",    "ea_h0", "H1 abnormal volume, day t"),
  mde_clustered(panel, "abn_vol_f1", "ea_h1", "H1 abnormal volume, day t+1"),
  mde_clustered(panel, "abn_ret",    "ea_h0", "H2 abnormal return (%), day t"),
  mde_clustered(panel, "abn_ret_f1", "ea_h1", "H2 abnormal return (%), day t+1")
)

# abnormal volume is a log ratio: exp(MDE) - 1 = MDE in percent of normal volume
results_cl <- results_cl %>%
  mutate(mde_percent_of_normal_volume =
           ifelse(str_detect(outcome, "volume"), 100 * (exp(mde_clustered) - 1), NA))

# put both MDEs next to each other: how much larger is the clustered one?
comparison <- results %>%
  select(outcome, mde_pwr = mde_units) %>%
  left_join(results_cl %>% select(outcome, mde_clustered), by = "outcome") %>%
  mutate(ratio_clustered_to_pwr = mde_clustered / mde_pwr)

print(results_cl, width = Inf)
print(comparison, width = Inf)
write_csv(results_cl, "panel_data/power_mde_clustered.csv")

# =============================================================================
# Step 6 (added 15 Nov 2026): how concentrated are the Short days?
# -----------------------------------------------------------------------------
# Question: are the stock-days with a Short spread over many stocks or
# concentrated in a few (e.g. NVIDIA, Tesla)? If they are concentrated,
# clustering by stock makes the standard error larger (Step 5).
# Second question: are returns on Short days more volatile than on other
# days? That would explain why the clustered MDE for returns on day t is
# much larger than on day t+1.
# Only descriptive statistics (counts, shares, standard deviations).
# =============================================================================

# ticker for each stock (only two columns are read from the large CRSP file;
# if a stock changed its ticker, we keep the last one)
tickers <- read_csv("../01_Data/Original Data/WRDS_14-10-2026.csv",
                    col_select = c(PERMNO, DlyCalDt, Ticker),
                    col_types = cols(.default = col_character())) %>%
  arrange(PERMNO, DlyCalDt) %>%
  group_by(PERMNO) %>%
  summarise(ticker = last(Ticker)) %>%
  mutate(permno = as.numeric(PERMNO)) %>%
  select(permno, ticker)

# same sample as in Step 5 for day t (all controls available)
sample_t <- panel %>%
  select(permno, date, short_d, abn_vol, abn_ret,
         abn_vol_l1, abn_ret_l1, cumret_25, ea_h0) %>%
  drop_na()

# 6a: number of Short days per stock
short_days_per_stock <- sample_t %>%
  group_by(permno) %>%
  summarise(short_days = sum(short_d)) %>%
  filter(short_days > 0) %>%                       # only stocks with Shorts
  arrange(desc(short_days)) %>%
  mutate(share_of_all_short_days = 100 * short_days / sum(short_days),
         cumulative_share        = cumsum(share_of_all_short_days)) %>%
  left_join(tickers, by = "permno")

# 6b: summary of the concentration
total_short_days <- sum(short_days_per_stock$short_days)
concentration <- tibble(
  stocks_in_sample          = n_distinct(sample_t$permno),
  stocks_with_any_short     = nrow(short_days_per_stock),
  total_short_days          = total_short_days,
  share_top_10_stocks       = sum(head(short_days_per_stock$short_days, 10)) /
                                total_short_days * 100,
  share_top_50_stocks       = sum(head(short_days_per_stock$short_days, 50)) /
                                total_short_days * 100,
  median_short_days         = median(short_days_per_stock$short_days)
)

# 6c: standard deviation of abnormal return and abnormal volume
#     on Short days vs. other days (day t)
volatility <- sample_t %>%
  group_by(short_d) %>%
  summarise(n = n(),
            sd_abn_ret = sd(abn_ret),
            sd_abn_vol = sd(abn_vol))

print(head(short_days_per_stock, 20), width = Inf)   # top 20 stocks
print(concentration, width = Inf)
print(volatility, width = Inf)
write_csv(short_days_per_stock, "panel_data/short_days_per_stock.csv")
