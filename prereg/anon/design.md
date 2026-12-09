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

# Version 2: Taiwan annual reports (registered 2026-12-09, before any Taiwan inference was computed)

## 7. Slots

The customer rows printed as codes (A, 甲, 客戶L, 653021 …) for 2025 (民國114年) in the annual reports filed in 2026 by the Taiwan companies listed below, as parsed into `anon/tw_major_counterparties.csv` (commit a9a1b14). The 30 slots are fixed in `slots_v2.csv`.

| Group | Suppliers |
|---|---|
| Contract manufacturers and ODMs | Hon Hai 2317, Quanta 2382, Wistron 3231, Wiwynn 6669, Pegatron 4938, Compal 2324, Lite-On 2301 |
| Packaging, test and substrates | ASE Technology 3711, King Yuan 2449, Unimicron 3037, Kinsus 3189 |
| Optics | Largan 3008 |

Not included, because most of their likely buyers have no financials in the data and **other** would carry nearly all the probability: MediaTek (handset makers and distributors), Macronix, Nanya, Powerchip (memory and foundry buyers), Chroma (equipment buyers). Companies not covered by the parser are listed in `anon/tw_major_counterparties.md`.

A code holds within one report, so a code printed for both 2024 and 2025 in the same report is the same customer in both years.

## 8. Amounts and candidates

- Slot amount = share × the supplier's 2025 revenue summed from MOPS monthly revenue (the source of version 1, clarification 1), converted at the Bank of Canada average TWD rate for 2025. The slot's growth (E2) uses the 2024 share of the same code in the same report × the supplier's 2024 revenue.
- Candidates are fixed per slot in `candidates_v2.csv`, by group:
  - contract manufacturers and ODMs: Apple, HP, Dell, Cisco and NVIDIA (cost of revenue); Microsoft, Amazon, Alphabet, Meta and Oracle (capital expenditure);
  - packaging, test and substrates: NVIDIA, AMD, Apple, Qualcomm, Broadcom, Intel, Marvell and TSMC (cost of revenue); MediaTek (revenue, an upper bound);
  - optics: Apple and Samsung Electronics (cost of revenue).
- New financials: HP, Cisco and Qualcomm from SEC XBRL company facts; MediaTek and the suppliers' revenue from MOPS monthly revenue; Samsung from the Atlas ledger. A candidate without the needed figure joins **other**, as in version 1.

## 9. Rules

Sections 3, 4 and 5 apply unchanged: E1 size, E2 growth, E3 mirror disclosure (`links/relations.csv`, `links/nvidia_suppliers.csv`), **other**, a uniform prior, joint inference within each supplier's 2025 slots, and the same resolution and scores. In addition, a slot is resolved when a later annual report of the supplier names the customer for 2025, or the customer's own filing names the supplier with an amount within 10% of the slot's.

## 10. Addendum: slots from 2025 financial statements (registered 2026-12-09, before any of these was computed)

Where the annual report had no readable list, the major-customer note of the 2025 consolidated financial statements (file suffix AI1, `anon/tw_major_customers_fin.csv`, commit 13879d3) gives the same kind of slot. Five slots, fixed in `slots_v2b.csv`:

- TSMC (2330): 甲客戶 and 乙客戶. Group **foundry**, candidates Apple, NVIDIA, AMD, Qualcomm, Broadcom, Intel and Marvell (cost of revenue) and MediaTek (revenue, an upper bound).
- Inventec (2356): A, B and C. Group **ODM**, the candidates of section 8.

Realtek's three codes and Novatek's one are not slots, for the reason section 7 gives for MediaTek: their buyers are mostly distributors and panel makers that have no financials in the data. Yageo states that no customer reached 10%.

The share of each slot is the note's amount over the company's revenue for the same year summed from MOPS monthly revenue (`results/anon_financials_v2_add.csv`); TSMC's printed percentages, rounded to whole numbers, agree with these to within half a point. The document server does not show when the statements were filed, so each slot's publication date is set to the statutory deadline, 2026-03-31; the statements were on the server before this registration. Section 9 applies unchanged. The inferences form their own set, `inferences_2026-12-09-2.csv`.
