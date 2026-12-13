# =============================================================================
# main_table.R  (9 Dec 2026)
# Full coefficient table of the four main models (for the main results table)
#
# Why
#   regressions_main.R saves only the coefficient of the Shorts variable. The
#   main results table of the thesis also shows the control variables, so that
#   the reader sees what the Shorts coefficient is conditioned on (e.g. the
#   abnormal volume of the previous day).
#
# What this script does
#   1. reads panel_data/final_panel.csv
#   2. estimates the four main models with exactly the same specification as
#      regressions_main.R (stock FE, day FE, same controls, same standard errors)
#   3. saves ALL coefficients except the day dummies in
#      results/main_models_full.csv (one row per model and variable), plus the
#      number of observations, stocks and the within R-squared of each model
#
# The same step is also part of regressions_main.R (Step 3b), so a complete run
# of regressions_main.R produces the same file with identical numbers.
# Run in RStudio with the working directory set to 02_Code.
# =============================================================================

library(tidyverse)
library(plm)
library(lmtest)

dir.create("results", showWarnings = FALSE)
panel <- read_csv("panel_data/final_panel.csv",
                  col_types = cols(date = col_character()))

# -----------------------------------------------------------------------------
# Function: estimate one model and return ALL coefficients (except day dummies)
# -----------------------------------------------------------------------------
estimate_full <- function(data, outcome, treat, controls, label) {
  d <- data %>%
    select(permno, date, all_of(c(outcome, treat, controls))) %>%
    drop_na()
  f <- as.formula(paste(outcome, "~", paste(c(treat, controls), collapse = " + "),
                        "+ factor(date)"))
  model <- plm(f, data = d, index = c("permno", "date"), model = "within")

  ct_two   <- coeftest(model, vcov. = vcovDC(model))                       # stock and day
  ct_stock <- coeftest(model, vcov. = vcovHC(model, method = "arellano",
                                             cluster = "group"))           # stock only

  # within R-squared: share of the variation inside each stock that the model explains
  r2_within <- summary(model)$r.squared["rsq"]

  rows <- tibble()
  for (term in c(treat, controls)) {          # only the Shorts variable and the controls
    rows <- bind_rows(rows, tibble(
      model     = label,
      outcome   = outcome,
      term      = term,
      coef      = ct_two[term, "Estimate"],
      se_twoway = ct_two[term, "Std. Error"],
      p_twoway  = ct_two[term, "Pr(>|t|)"],
      se_stock  = ct_stock[term, "Std. Error"],
      p_stock   = ct_stock[term, "Pr(>|t|)"],
      n_obs     = nrow(d),
      n_stocks  = n_distinct(d$permno),
      r2_within = r2_within))
  }
  rows
}

ctrl_t  <- c("abn_vol_lag1", "abn_ret_lag1", "car_m5_m2", "earn_t")
ctrl_t1 <- c("d_short_lead1", "abn_vol_lag1", "abn_ret_lag1", "car_m5_m2", "earn_t1")

full <- bind_rows(
  estimate_full(panel, "abn_vol",       "d_short", ctrl_t,  "Main, volume, day t"),
  estimate_full(panel, "abn_vol_lead1", "d_short", ctrl_t1, "Main, volume, day t+1"),
  estimate_full(panel, "abn_ret",       "d_short", ctrl_t,  "Main, return, day t"),
  estimate_full(panel, "abn_ret_lead1", "d_short", ctrl_t1, "Main, return, day t+1"))

print(full, n = Inf, width = Inf)
write_csv(full, "results/main_models_full.csv")
cat("Saved: results/main_models_full.csv\n")
