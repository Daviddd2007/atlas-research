# Prospective record (Section 7 of `../design.md`)

Each dated set was committed before the next NVIDIA and TSMC results and is scored after them.

- `links_<date>.csv`: links as they stood on that date (same rules as the study).
- `coefficients_<date>.csv`: B1, M1 and M2 refit on all 70 training and holdout events.
- `predictions_<date>.csv`: predicted CAR[0,+1] for a +1% hub abnormal return on day 0 (`pred_*`; multiply by 100·S for the realised S). γ uses the 221 sessions up to `last_session_used`.

| Set | Next results it covers | Scored |
|---|---|---|
| 2026-12-07 | TSMC Q4 2026 (expected mid-to-late Jan 2027); NVIDIA Q4 FY2027 (expected late Feb 2027) | pending |

Scoring: demeaned squared error of each model within event × market, as in the holdout, and the Spearman correlation of predicted and realised CAR.
