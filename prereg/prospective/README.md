# Prospective record (Section 7 of `../design.md`; Section 3 of `../design_v2.md`)

Each set of predictions is committed before the NVIDIA and TSMC results it covers and scored after them. The record is also shown at https://atlas.quanlab.ca/record, which reads these files. The workflow `.github/workflows/prospective.yml` runs every weekday after the U.S. close: it looks for new results on EDGAR, scores each release once ten sessions of prices are in, and makes the next set after every release.

Files in a set dated `<date>` (the last complete session used):

- `links_<date>.csv`: links as they stood on that date (same rules as the study).
- `coefficients_<date>.csv`, `predictions_<date>.csv`: B1, M1 and M2, refit on all 70 training and holdout events.
- `coefficients_m3_<date>.csv`, `predictions_m3_<date>.csv`: M3 and its benchmark B1r (`../design_v2.md`), fitted on each hub's 12 most recent events.
- Predictions are CAR[0,+1] for a +1% hub abnormal return on day 0; at scoring they are multiplied by 100·S for the realised S.

`sets.csv` records when each set was committed. A release is scored against the latest set created before its news time, whatever the set's date.

After each release: `score_<event>.csv` (firm-level predictions and realised CAR), a row in `record.csv`, and the pooled totals in `record_summary.csv`. The models are scored as in the holdout: squared error after demeaning within event × listing market.

Links refresh on Mondays from new annual reports (`links.py`, then `codelinks.py relations`). Sentences from reports filed after 8 December 2026 are classified by the rules and overrides in `links/` and have not been reviewed by hand until a later commit says so. NVIDIA's own supplier list for each new 10-K is coded by hand in `links/nvidia_suppliers.csv`.

## Record

MSE in squared percentage points, demeaned within event × market.

<!-- record:start -->
No release has been scored yet.
<!-- record:end -->
