# Study design (version 1, written before any data in this repository was analysed)

Follow-up to QL-WP-2026-03. That paper tested whether disclosed links order the response to four hub shocks. This study asks **how far and how fast** shocks travel along disclosed links, calibrates a propagation model on past shocks, and tests it on shocks the model has not seen. The commit history of this file and of `prereg/` is the record of what was fixed when.

## 1. Hubs and shocks

Two hubs: NVIDIA (demand hub) and TSMC (foundry hub).

- **Scheduled shocks.** Every NVIDIA results announcement (8-K, Item 2.02) and every TSMC quarterly results release (6-K) since 2019.
- **Unscheduled shocks.** NVIDIA's export-licence disclosure of 31 Aug 2022; the 17 Oct 2023 rule update; NVIDIA's H20 disclosure of 15 Apr 2025; the DeepSeek shock of 27 Jan 2025; the Hualien earthquake of 3 Apr 2024; the Chiayi earthquake of 21 Jan 2025.
- **Shock size** S_e is the hub's market-model abnormal return on its own day 0 (NVDA; for TSMC, the ADR on the first U.S. session after the news).
- Day 0 for each firm is the first session on its own exchange that opens after the news, as in QL-WP-2026-03.

## 2. Training, holdout and seen events

- **Training:** events with day 0 on or before 31 Dec 2024.
- **Holdout:** scheduled NVIDIA and TSMC results with day 0 from 1 Jan 2025 to 30 Nov 2026, and the 21 Jan 2025 earthquake.
- **Seen:** the H20 and DeepSeek events were analysed in QL-WP-2026-03. They are reported separately and excluded from holdout scoring.
- Holdout abnormal returns for firms other than the hubs are not computed until the fitted coefficients and the holdout predictions are committed to `prereg/`.

## 3. Links at each event date

A link exists on day 0 only if its source was public before day 0:

- annual reports (10-K, 20-F) filed in the 12 months before day 0, coded sentence by sentence as in QL-WP-2026-03 (`links/snippets.csv` holds the sentences);
- Asian disclosures in the Atlas ledger (EDINET, DART, MOPS) with `published_at` before day 0.

Roles relative to the hub: UP1 (direct supplier), UP2 (supplier of an UP1 firm), DOWN1 (direct customer), COMP (competitor), UNL (none). Exposure w_je is the disclosed share where one exists: the hub's share of the supplier's revenue for UP1, the supplier's share of the customer's cost of revenue or capex for DOWN1; otherwise missing.

## 4. Model

For firm j and event e, with CAR over days 0 to +1:

- **B0:** CAR_je = a_e
- **B1 (co-movement only):** CAR_je = a_e + λ·γ_j·S_e, where γ_j is the firm's loading on the hub's market-model residual over days −250 to −30 (as in Section 10 of QL-WP-2026-03)
- **M1 (topology):** B1 + S_e·Σ_r β_r·D_rje, for roles r in UP1, UP2, DOWN1, COMP
- **M2 (topology + exposure):** M1 + S_e·β_w·w_je + S_e·β_m·1[w missing, role UP1 or DOWN1]

Fitted separately for the two hubs, by OLS on training events, with event fixed effects.

## 5. How far and how fast

- **Distance:** β_UP2 / β_UP1 and β_DOWN1 / β_UP1.
- **Speed in prices:** the same regressions on daily abnormal returns for days 0 to +10; the day by which half and 90% of the ten-day cumulative response has arrived, for U.S. and Asian listings separately.
- **Speed in revenue:** for Taiwan-listed firms, log year-on-year growth in MOPS monthly revenue over months +1 to +6 after the event, regressed on S_e by role. Monthly revenue counts as public on the 11th of the following month (the filing deadline is the 10th).

## 6. Holdout test (success criteria fixed now)

Scored within each holdout event on demeaned values (prediction minus its event mean, realised CAR minus its event mean), so the unknown a_e drops out:

1. **Primary:** pooled mean squared error of M1 below that of B1. Significance from a calendar placebo (the same comparison on pseudo-event days, every fourth trading day from −220 to −40) and from permuting role labels within events.
2. **Secondary:** the same for M2 against M1; the share of holdout events in which M1 beats B1; the per-event Spearman correlation between predicted and realised CAR.

All results are reported, whichever way they come out.

## 7. Prospective record

After the holdout test, each firm's predicted response per 1% hub move is committed before every subsequent NVIDIA and TSMC results announcement, and scored after it.

## 8. Data

Taiwan listings: official TWSE closes, ex-rights reference prices and TAIEX. Other listings: Yahoo Finance daily bars, as in QL-WP-2026-03. Monthly revenue: MOPS. Filings: SEC EDGAR, EDINET, DART. Prices and revenue are fetched by the workflow and not committed.

## Amendment 1.1 (written after the links were coded and before any abnormal return was computed)

1. **Roles.** Two roles used in QL-WP-2026-03 are added: WEAK (patent licensor or undescribed relationship, as D1_WEAK there) and, for TSMC events, DOWN2 (firms that name a DOWN1 firm as a supplier, and NVIDIA's named assembly and contract-manufacturing partners when NVIDIA is DOWN1; as D2 in E1 there). UP2 for TSMC events is a firm that names an UP1 firm as a customer. When a firm qualifies for several roles, a direct relation with the hub (UP1, DOWN1, then COMP or WEAK) takes precedence over a second-tier one (UP2, DOWN2), as in QL-WP-2026-03. AMD and Intel are excluded from the three export-control events, where they were co-targets.
2. **Fixed effects.** Event fixed effects become event × listing-market fixed effects (U.S., Taiwan, Korea, Japan) in B0, B1, M1 and M2, and the holdout score demeans within event × market. Sections 8 and 9 of QL-WP-2026-03 found that Asian and U.S. listings often diverge on event days for reasons unrelated to the network; these effects absorb that.
3. **Link coding check.** The coded links reproduce 151 of the 154 group assignments of QL-WP-2026-03's E1 to E3 (`links/check_against_qlwp202603.csv`); the three differences follow from applying its rules consistently.

## Amendment 1.2 (before any abnormal return was computed)

How Section 3's Atlas-ledger rule is applied: an Asian supplier that names the hub as a customer in a ledger fact whose `published_at` is before the day-0 date is UP1, with w set to the latest period's disclosed share of the supplier's revenue (missing for a bare naming). Facts with undisclosed identity (anonymous customers) are not used. The facts used, with their ledger ids, are frozen in `links/atlas_ledger_asia.csv`; ids can be checked against the public daily proofs (github.com/Daviddd2007/atlas-ledger-proofs). Because the ledger began in 2026, this adds links only to the last holdout events (Ibiden for NVIDIA from 18 Jun 2026; Tokyo Electron and Samsung Electro-Mechanics for TSMC from 22 Jun and 10 Mar 2026). No training event is affected.
