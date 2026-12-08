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
