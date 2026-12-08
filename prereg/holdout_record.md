# Holdout record

- `coefficients.csv`: B1, M1 and M2 fitted on the 53 training events (`results/firm_events_train.csv`), one set per hub, with event × market fixed effects (amendment 1.1).
- `holdout_predictions.csv`: predicted CAR[0,+1] slopes for 1,172 firm-events in the 17 holdout events, from each hub's own day-0 abnormal return S and each firm's co-movement γ estimated on days −250 to −30 (`results/holdout_inputs.csv`).
- When this file was committed no firm other than the hubs had a holdout event-window return computed. The holdout build (`python build.py holdout`) runs only after this commit, and `score.py` scores it as fixed in Section 6 of `design.md`.
