# Taiwan annual reports: major customers and suppliers

`tw_major_counterparties.csv` lists, for each Taiwan company in `universe.csv`, the customers and suppliers that its two latest annual reports (股東會年報, filed in 2025 and 2026) show in the section 最近二年度主要進銷貨客戶名單: the label as printed (a code such as A, 甲, 客戶L or 653021, or a name), the share of net sales or purchases, the period, and whether the label is a code (`anonymous`).

Built by `twannual.py` (fetch from the TWSE document server, then `parse`). Amounts are not included; the Atlas private pipeline keeps them with the source pages.

Not covered:
- TSMC (2330): the list is not in the report file the server lists as the annual report.
- Inventec (2356): the text layer is unreadable (overlapping glyphs).
- Novatek (3034): the page is rotated.
- Realtek (2379), Yageo (2327) and both Hon Hai and Unimicron reports filed in 2025: no list found in the text (scanned or unusual layout).
- Delta Electronics (2308) states that no customer or supplier reached 10%.

Codes are the company's own and hold within one report; across reports the same code need not mean the same counterparty.
