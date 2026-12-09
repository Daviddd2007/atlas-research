# Nowcasting Taiwan supply-chain monthly revenue (design, version 1)

Written before any nowcast was computed. The study gives Atlas a record that is scored every month instead of four times a year. Monthly revenue data from MOPS was used before only in the revenue-channel regressions of QL-WP-2026-04 (months after training events); no nowcast, error or coefficient of the models below has been computed.

## 1. Firms and target

- **Firms:** the 27 Taiwan listings in `universe.csv`.
- **Target:** y_{i,m}, the log year-on-year growth of firm i's revenue for month m (MOPS, 當月營收), clipped to [−1, 1].
- **Prediction time:** the last weekday of month m, after the Taiwan close. Every listed company files month m's revenue by the 10th of month m+1, so nothing about month m's revenue is public at that time.

## 2. Information at prediction time

- Revenue for months up to m−1.
- TWSE closes and the TAIEX up to the prediction date.
- U.S. closes (NVIDIA, the TSMC ADR, the S&P 500) up to the prediction date.
- Atlas links as of the prediction date, by the rules of QL-WP-2026-04 (`codelinks.event_links`). TSMC (2330), ASE (3711) and UMC (2303) take the links of their U.S. listings.

## 3. Models

- **N0 (naive):** ŷ_{i,m} = y_{i,m−1}.
- **P1 (own price):** ŷ = y_{i,m−1} + b_P · r_{i,m}, where r_{i,m} is the firm's log return minus the TAIEX's over month m: from the last close of month m−1 to the last close on or before the prediction date.
- **L1 (links):** ŷ = y_{i,m−1} + b_P · r_{i,m} + b_L · h_{i,m}, where h_{i,m} is the mean, over the hubs (NVIDIA, TSMC) with which firm i has a role in {UP1, UP2, DOWN1, DOWN2}, of the hub's log return minus the S&P 500's over the same month. h = 0 for firms with no such link. A hub is not its own link.
- **Estimation:** b_P and b_L by OLS without intercept of y_{i,m} − y_{i,m−1} on r (and h), pooled over all firms and the 36 months before month m (rolling; re-estimated every month).

## 4. Scoring and tests

- **Loss:** squared error (ŷ − y)², with y clipped as above. Secondary: absolute error.
- **Retrospective test:** months 2024-01 to 2026-10, each predicted with coefficients from the 36 months before it.
- **Hypotheses (both primary, Holm-adjusted at 5%):**
  - H1: L1's mean squared error is below N0's.
  - H2: L1's mean squared error is below P1's (links add information beyond the firm's own price).
- **Test:** per month, the mean loss difference across firms; one-sided t-test on the monthly series with Newey–West standard errors (3 lags).
- **Secondary:** P1 against N0; share of months in which L1 beats N0; results by firm.

## 5. Prospective record

From December 2026, the workflow `.github/workflows/prospective.yml` commits predictions on the last weekday of each month (`prereg/nowcast/predictions_<YYYY-MM>.csv`). It scores them once every firm's revenue for that month is public, on or after the 15th of the following month (`prereg/nowcast/record.csv`). The hypotheses above are read again on the prospective months after 12 months.

## 6. Limits known in advance

Links for Taiwan firms come mostly from NVIDIA's 10-K supplier lists. Few firms have a hub link in recent years, so H2 rests on a handful of firms; it will widen as Atlas records Asian suppliers' own disclosures.

## Amendment 1.1 (after the retrospective test, before the first prospective month)

The retrospective test (2024-01 to 2026-10) supported neither hypothesis: within-month stock moves added nothing to last month's growth (`results/nowcast_retro_tests.csv`). Three models are added. They are judged only on prospective months, read after 12 months, and their replay on 2024-01 to 2026-10 is reported as a description, not a test.

- **N3:** ŷ = mean of y_{i,m−1}, y_{i,m−2}, y_{i,m−3}.
- **A1:** ŷ = y_{i,m−1} + φ1·(y_{i,m−1} − y_{i,m−2}) + φ2·(y_{i,m−2} − y_{i,m−3}), with φ by rolling 36-month pooled OLS without intercept, as for P1.
- **L2:** A1 + c·g_{i,m}, where g_{i,m} = y_{TSMC,m−1} − y_{TSMC,m−2} (the change in TSMC's revenue growth, public by the 10th of month m) for firms with a hub role in {UP1, UP2, DOWN1, DOWN2}, and 0 otherwise; TSMC itself gets 0. Estimated like A1.
- **Prospective hypotheses (Holm-adjusted, after 12 months):** A1 below N0; L2 below A1.

## Amendment 1.2: U.S. customs statistics (registered 2026-12-09, before any customs data was fetched or computed)

One model is added. It is judged only on prospective months, read after 12 and 24 months; any replay on past months is reported as a description, not a test.

- **Data:** U.S. general imports by HS code and country of origin, monthly, from the Census Bureau's international trade API (`trade.py`, saved to `results/us_imports.csv`). At the end of month m the latest published month is m−2 (Census releases a month about five weeks after it ends), so the signal for month m uses month m−2.
- **Signal:** x_{i,m} = clipped log year-on-year growth (as for y) of the sum of the imports in firm i's group for month m−2:
  - servers (Hon Hai 2317, Quanta 2382, Wistron 3231, Wiwynn 6669, Inventec 2356): HS 847150, 847180 and 847330 from Taiwan and Mexico;
  - integrated circuits (TSMC 2330, UMC 2303, Powerchip 6770, MediaTek 2454, ASE Technology 3711, King Yuan 2449, Unimicron 3037, Kinsus 3189, Realtek 2379, Novatek 3034): HS 8542 from Taiwan;
  - notebooks (Compal 2324, Pegatron 4938, Acer 2353, ASUS 2357): HS 847130 from all countries;
  - every other firm: x = 0. A firm is used only if it is in `universe.csv`.
- **C1:** ŷ = y_{i,m−1} + φ1·(y_{i,m−1} − y_{i,m−2}) + φ2·(y_{i,m−2} − y_{i,m−3}) + γ·x_{i,m}, estimated like A1 (rolling 36-month pooled OLS without intercept, all firms).
- **Prospective hypothesis:** C1 below A1 in mean squared error, on the same firms and months, one-sided, read after 12 months and again after 24.
- **Data in the record:** each prediction file stores x for every firm, and `results/us_imports.csv` keeps the values as fetched; the Atlas ledger stores every version Census publishes, so later revisions do not change what a prediction used.
