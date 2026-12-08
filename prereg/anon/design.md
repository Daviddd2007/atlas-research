# Inferring anonymous customers (design, version 1)

Written before any inference was computed. Filings often report that one customer bought a given share of a company's sales without naming it ("Customer A", "A사", "客戶甲"). This study states, for each such slot, the probability that each candidate is that customer, using only public filings. Every set of inferences is committed before the identity becomes public and is scored when it does.

## 1. Slots (version 1)

| Slot | Supplier | Period | Disclosed | Source |
|---|---|---|---|---|
| skhynix-cust-a | SK hynix | FY2025 (calendar) | KRW 23,260,076 million, 23.94% of revenue; FY2024 share 16.47% | DART annual report (Atlas ledger) |
| hanmi-cust-a | Hanmi Semiconductor | FY2025 | KRW 253,520 million, 43.96% | DART annual report |
| hanmi-cust-b | Hanmi Semiconductor | FY2025 | KRW 85,489 million, 14.82% | DART annual report |
| nv-a, nv-b | NVIDIA | FY2026 (to 25 Jan 2026) | 22% and 14% of revenue (direct customers) | NVIDIA 10-K |
| nv-top25, nv-next25, nv-third25 | NVIDIA | FY2025 (to 26 Jan 2025) | 12%, 11%, 11% of revenue | NVIDIA 10-K (comparatives) |

A slot's purchase amount is the disclosed amount, or share × the supplier's revenue for the period.

## 2. Candidates

Candidates are fixed per slot in `candidates.csv`, committed with this file. They are firms that buy the supplier's kind of product, with the cost base that such purchases draw on:

- memory and components: the buyer's **cost of revenue**;
- equipment: the buyer's **capital expenditure**;
- cloud providers buying chips or memory for their own data centres: **capital expenditure**;
- Taiwan contract manufacturers without cost of revenue in the ledger: **revenue** (an upper bound).

The supplier's competitors are excluded. Firms without the needed financials in the Atlas ledger, and all firms not listed, form one candidate called **other**.

## 3. Evidence and likelihoods

All amounts are converted to U.S. dollars at the Bank of Canada average rate over the relevant period. Each candidate's figure comes from the fiscal year that overlaps the slot's period the most, and must have been published before the inference date.

- **E1, size.** x = purchase / candidate's cost base. L = 1 if x ≤ 0.4; L = (1 − x) / 0.6 if 0.4 < x < 1; L = 0 if x ≥ 1.
- **E2, growth (only where the same slot is disclosed for two years).** d = log growth of the slot's purchases − log growth of the candidate's cost base. L = exp(−d² / (2 · 0.35²)).
- **E3, mirror disclosure.** L = 3 if the candidate's latest annual report filed before the slot's publication names the supplier as its supplier (`links/relations.csv`, `links/nvidia_suppliers.csv`); otherwise L = 1.
- **other** gets L = 0.5 for each of E1 and E2 that is applied, and L = 1 for E3.

## 4. Posterior

- Prior: uniform over the named candidates and **other**.
- Posterior ∝ prior × L1 × L2 × L3.
- Slots of the same supplier and period are inferred jointly. No named candidate may fill two of them; **other** may.

## 5. Record and scoring

- Each set is committed as `inferences_<date>.csv`: every slot, every candidate, its likelihoods and posterior.
- **Resolution.** A slot is resolved when the supplier or the customer publicly names the customer for the same period, or a regulatory filing names it with an amount, and the named amount or share is within 10% of the slot's.
- **Scores.** Log score and Brier score of the posterior for the true identity, and calibration across all resolved slots: how often an identity given p turns out true.
- News reports, analyst notes and other second-hand claims are not evidence and do not resolve a slot.

## 6. Later versions

Taiwan financial-statement notes (客戶甲、乙、丙), more U.S. 10-K customer slots and named contract filings (DART 단일판매·공급계약체결) will be added. Each addition is registered before its inferences are computed.

## Clarifications (written with the code, before any inference was computed)

1. Financials for U.S. filers and TSMC's earlier years come straight from SEC XBRL company facts, and Taiwan contract manufacturers' revenue is summed from MOPS monthly revenue (`anon_data.py`). These are the sources the Atlas ledger itself uses. Korean firms' figures and TSMC's FY2025 capex come from the ledger (`anon/ledger_extract.csv`, whose values match the ledger by fact id and checksum).
2. A named candidate whose cost base is not available for the earlier year gets L = 0.5 on E2, as **other** does.
3. A fiscal year counts as overlapping only if it shares more than 180 days with the slot's period.
