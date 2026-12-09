# Anonymous customers: inference sets

Rules: `design.md` (committed before the first inference). Candidates: `candidates.csv`. Code: `anon.py`; inputs `anon/ledger_extract.csv` (Atlas ledger facts by id), `results/anon_financials.csv` and `results/fx_daily.csv` (`anon_data.py`).

Index files: `sets.csv` lists every inference set; `slots.csv` labels each slot; `verifications.csv` records an identity once the company itself or another disclosure names it (date and source). A slot is scored by the probability its set gave the revealed identity. These three files describe the record; they never change an inference already committed. The record is shown at https://atlas.quanlab.ca/record.

## Set 2026-12-08 (version 1 rules)

| Slot | Purchase (US$ m) | Named candidates | Highest posteriors |
|---|---|---|---|
| SK hynix customer A, FY2025 | 16,371 | 17 | NVIDIA 0.25, Wistron 0.08, Meta 0.08 |
| Hanmi customer A, FY2025 | 178 | 6 | SK hynix, Micron, Samsung, Amkor, TSMC, Intel 0.15 each |
| Hanmi customer B, FY2025 | 60 | 6 | same as A |
| NVIDIA direct customer A, FY2026 | 47,506 | 12 | Hon Hai 0.14, Amazon 0.14, Microsoft 0.14; Alphabet and Dell 0.11 (corrected 2026-12-08: this row first said nine candidates were tied at 0.14; the inference file was always as shown here) |
| NVIDIA direct customer B, FY2026 | 30,231 | 12 | eight candidates tied at 0.10 |
| NVIDIA FY2025 customers (12%, 11%, 11%) | 15,660; 14,355; 14,355 | 12 | Supermicro 0.12 on the two 11% slots; otherwise near-uniform |

Version 1 uses only size, growth and mirror disclosures. They rule candidates out (Marvell, AMD and Broadcom for SK hynix's customer A; CoreWeave and Wiwynn for every NVIDIA slot) but rarely single one out. SK hynix's customer A is the exception: NVIDIA is the only candidate that is large enough, grew at the same rate (log growth 0.65 against the slot's 0.72) and names SK hynix as a supplier. The probabilities are stated as computed and will be scored against the identities when they become public.

Planned evidence for later versions, each registered before use: the supplier's own product mix, contract filings that name the counterparty (DART 단일판매·공급계약체결), and Taiwan financial-statement notes (客戶甲、乙、丙).

## Set 2026-12-09 (version 2: Taiwan annual reports, version 1 rules)

30 customer slots printed as codes in the annual reports that 12 Taiwan suppliers filed in 2026 (`slots_v2.csv`, design sections 7–9). Slot amounts are share × the supplier's 2025 revenue from MOPS; for every supplier that sum is within 1.3% of the net-sales total printed in its own report.

| Slot | Highest posteriors |
|---|---|
| Hon Hai 戊客戶, 44.11% | Apple 0.70, other 0.22, Amazon 0.08 |
| King Yuan 甲客戶, 36% | NVIDIA 0.46, other 0.17, AMD 0.12 |
| Kinsus 客戶A, 19.51% | NVIDIA 0.44, other 0.17, AMD 0.12 |
| Unimicron 辛, 28% | NVIDIA 0.33, AMD 0.16, Marvell 0.10 |
| ASE Technology 甲公司, 25% | Broadcom 0.30, Qualcomm 0.28, Intel 0.11 |
| Wiwynn 客戶N, 41.48% | other 0.96 |
| Wistron 客戶戊, 21.21% | other 0.89 |
| Largan's four codes | other 0.43–0.64; Apple and Samsung share the rest |
| Quanta A, B, C; Pegatron; Compal; Lite-On; the other Wistron and Wiwynn codes | near-uniform: the evidence does not separate the candidates |

Notes, as computed:
- Hon Hai's slot (US$115 billion) is large enough that only Apple's cost of revenue (x = 0.52) and Amazon's and Microsoft's capital expenditure (x = 0.87 and 0.99) can hold it. Its dollar amount was about flat from 2024 to 2025 (the share fell from 54% to 44% as revenue grew), like Apple's cost of revenue (+5%), while those capital budgets grew 59% and 80%.
- NVIDIA leads where it names the supplier in its 10-K (King Yuan, Kinsus, Unimicron; mirror disclosure) and is large enough.
- Wiwynn's 客戶N went from 16% to 41% of sales and Wistron's 客戶戊 from 7% to 21%. Purchases that grew six- to sevenfold match no candidate's growth, so the growth test sends almost all probability to **other**. This is how the registered rule behaves when a customer moves volume between suppliers; it is reported as it came out.
- TSMC has no cost-of-revenue figure in SEC company facts, so it counts in **other** for the seven packaging and test slots.
- The first computation loaded figures with the ledger taking precedence per company; the loader was changed to per company and metric, as version 1's clarification 1 intends, before this set was committed. The change made no difference to any posterior.

## Set 2026-12-09-2 (design section 10: TSMC and Inventec, 2025 financial statements)

| Slot | Highest posteriors |
|---|---|
| TSMC 甲客戶, 19.09% (12.17% in 2024) | NVIDIA 0.85, other 0.10, Apple 0.03 |
| TSMC 乙客戶, 16.94% (21.57% in 2024) | Apple 0.50, Intel 0.33, other 0.13 |
| Inventec A, B, C | near-uniform (highest 0.22) |

Notes, as computed:
- TSMC's 甲客戶 doubled its purchases (US$23.4 billion in 2025); among candidates large enough to hold it, only NVIDIA's cost of revenue grew at a similar pace (+91% against +113%), and NVIDIA's 10-K names TSMC. AMD, Qualcomm, Broadcom, MediaTek and Marvell are too small for either TSMC slot.
- 乙客戶's purchases were flat, which fits Apple (+5%) and Intel (−4%); Apple is larger relative to the slot, so it leads.
- The first computation of this set looked up mirror disclosures under TSMC's Taipei symbol only, while filings name it by its New York symbol (TSM). Corrected before committing, as was already done for ASE (ASX). Before the correction: 甲客戶 NVIDIA 0.71, other 0.21, Apple 0.06; 乙客戶 Apple 0.49, Intel 0.33, other 0.14. The 2026-12-09 set does not change with the correction (it reproduces byte for byte).
- Publication dates are the statutory deadline, 2026-03-31, because the document server does not show the filing date.
