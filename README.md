# Atlas propagation study

Code, pre-registration and results for a follow-up to Quantica Labs Working Paper QL-WP-2026-03, *Do Disclosed Supply-Chain Links Transmit Shocks?*

The question: how far, and how fast, do shocks to a semiconductor hub travel along supply-chain links disclosed in filings, measured with daily stock returns and Taiwan monthly revenue, and can a model calibrated on past shocks predict shocks it has not seen?

- `fetch.py` collects the data in GitHub Actions: official TWSE closes, ex-rights prices and TAIEX for Taiwan listings; monthly revenue of TWSE-listed companies from TWSE's open-data API (months up to November 2026 were downloaded earlier from MOPS; MOPS is no longer queried, since its terms do not allow automated access without TWSE's consent); Yahoo Finance daily bars for other listings (the source used in QL-WP-2026-03); NVIDIA and TSMC results filings from SEC EDGAR.
- Prices and revenue are not committed here; each run fetches them again from the source.
- Point-in-time supply-chain links come from the Atlas ledger, whose daily hashes are published at [atlas-ledger-proofs](https://github.com/Daviddd2007/atlas-ledger-proofs).
- The pre-registration (model, coefficients and holdout predictions) will be committed here before any holdout return is computed. The commit history is the record.
