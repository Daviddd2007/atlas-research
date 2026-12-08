# Study design, version 2: the revised model M3 (written after the holdout was scored, before any prospective event)

Version 1 (`design.md`) remains in force for B0, B1, M1 and M2, and its prospective record continues unchanged. Version 2 adds one model, chosen from the exploratory analysis of the failed holdout test (QL-WP-2026-04, Section 7), and fixes how it will be judged. It is committed before the first prospective event (TSMC's results for the fourth quarter of 2026) and before the replay described in Section 4.

## 1. Model M3

For a prediction for hub h made on date t:

1. **Window.** Estimate on the 12 most recent events of hub h whose day +1 is before t, from all events with computed abnormal returns (training, holdout, seen, and prospective events once scored).
2. **Fit.** M1 as in version 1: CAR[0,+1] on λ·γ·S and S × role dummies (UNL base), with event × listing-market fixed effects and standard errors clustered by event.
3. **Thin roles.** A role's coefficient is set to zero unless the role has at least 5 distinct firms in the window.
4. **Shrinkage.** Each remaining role coefficient β is multiplied by max(0, 1 − 1/t²), where t = β / s.e. (positive-part shrinkage towards zero). λ is not shrunk.
5. **Prediction.** λ·γ_j·S + Σ_r β_r^shrunk·D_rj·S, with γ_j and links as of t, as for the other models.

**B1r**, the benchmark for M3, is B1 estimated on the same 12-event window.

## 2. How M3 is judged

- **Primary:** pooled demeaned mean squared error of M3 below that of B1r over prospective events, scored as the holdout was (demeaned within event × market).
- **When:** the comparison is reported after every event, cumulatively, but the verdict is read after 8 prospective events (about one year: four per hub), and again after 16.
- **Significance:** permutation of role labels within event × market cells (2,000 draws) on the pooled prospective sample.
- **Secondary:** M3 against M1 and B1 (version 1 models), share of events in which M3 beats B1r, median within-event Spearman correlation.

## 3. Prospective sets

Each set (`prereg/prospective/predictions_<date>.csv`) holds predictions per 1% hub abnormal return for B1, M1, M2, B1r and M3. An event is scored against the latest set dated before its news time. Sets are made and committed automatically after each scored event (`.github/workflows/prospective.yml`); every set and score is a commit.

## 4. Replay on 2025–2026 (not a test)

M3 and B1r are replayed on the 17 holdout events, each estimated only on events before it. Because M3 was designed after the holdout was seen, the replay is reported as a description and is not evidence for M3.
