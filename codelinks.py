"""Code supply-chain links from links/snippets.csv, then assemble point-in-time links for each event.

Step 1 (relations): each sentence that names a counterparty is classified, relative to the filer, as
    supplier  - the counterparty supplies the filer (foundry, memory, assembly and test, contract manufacturing)
    customer  - the counterparty buys from the filer (10% customer disclosures, "sales to", "customers such as")
    competitor
    other
by the keyword nearest to the counterparty's name. A disclosed revenue share is read where the sentence pairs
names with percentages. Rule decisions can be overridden in links/overrides.csv after reading the sentence.

Step 2 (events): for each event, a filer's links come from its most recent annual report filed in the 365 days
before day 0 (QL-WP-2026-03, Section 4.1); NVIDIA's named suppliers come from its most recent 10-K.
"""
import os, sys, re
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
NAMES = {  # counterparty term -> symbol in universe.csv (U.S. listing where one exists)
    'NVIDIA': 'NVDA', 'TSMC': 'TSM', 'Samsung': '005930.KS', 'SK hynix': '000660.KS', 'Micron': 'MU', 'Hon Hai': '2317.TW',
    'Wistron': '3231.TW', 'Fabrinet': 'FN', 'Intel': 'INTC', 'Amkor': 'AMKR', 'ASE': 'ASX', 'Flex': 'FLEX', 'Jabil': 'JBL',
    'King Yuan': '2449.TW', 'Ibiden': '4062.T', 'Kinsus': '3189.TW', 'Unimicron': '3037.TW', 'Advantest': '6857.T',
    'Chroma': '2360.TW', 'Quanta': '2382.TW', 'Wiwynn': '6669.TW', 'Applied Materials': 'AMAT', 'Lam Research': 'LRCX', 'KLA': 'KLAC',
    'Apple': None,
}
PAT = {
    'NVIDIA': r'\bNVIDIA\b|\bNvidia\b', 'TSMC': r'\bTSMC\b|Taiwan Semiconductor Manufacturing', 'Samsung': r'\bSamsung\b',
    'SK hynix': r'\bSK ?[Hh]ynix\b|\bHynix\b', 'Micron': r'\bMicron\b', 'Hon Hai': r'\bHon Hai\b|\bFoxconn\b', 'Wistron': r'\bWistron\b',
    'Fabrinet': r'\bFabrinet\b', 'Intel': r'\bIntel\b', 'Amkor': r'\bAmkor\b', 'ASE': r'\bASE\b|Advanced Semiconductor Engineering|Siliconware|\bSPIL\b',
    'Flex': r'\bFlex Ltd\b|\bFlextronics\b', 'Jabil': r'\bJabil\b', 'King Yuan': r'King Yuan|\bKYEC\b', 'Ibiden': r'\bIbiden\b',
    'Kinsus': r'\bKinsus\b', 'Unimicron': r'\bUnimicron\b', 'Advantest': r'\bAdvantest\b', 'Chroma': r'\bChroma ATE\b',
    'Quanta': r'Quanta Computer', 'Wiwynn': r'\bWiwynn\b', 'Applied Materials': r'Applied Materials', 'Lam Research': r'\bLam Research\b',
    'KLA': r'\bKLA\b|KLA-Tencor', 'Apple': r'\bApple\b',
}
KW = {
    'competitor': r'compet',
    'customer': r'customers?\b|accounted for|% of (?:our )?(?:total |net |consolidated )?(?:revenue|sales)|net sales to|sales to|revenue from|largest|end users?|design wins?|shipments to|sell(?:s|ing)? (?:to|our)',
    'supplier': r'foundr|wafers?\b|fabricat|manufactur|subcontract|assembl|packag|test(?:ing)?\b|suppliers?\b|supply\b|vendors?|sourc|purchas|rely|depend|outsourc|memory from|licens',
}
SELF = {'NVDA': 'NVIDIA', 'TSM': 'TSMC', 'MU': 'Micron', 'INTC': 'Intel', 'AMKR': 'Amkor', 'ASX': 'ASE', 'FN': 'Fabrinet', 'FLEX': 'Flex',
        'JBL': 'Jabil', 'AMAT': 'Applied Materials', 'LRCX': 'Lam Research', 'KLAC': 'KLA'}
PCT = re.compile(r'(\d{1,2}(?:\.\d)?)\s?%')


CUE = {
    'competitor': r'compet',
    'customer': r'customers?\b|clients?\b|sales to|sold to|sell(?:s|ing)? to|revenue (?:from|derived)|accounted for|% of (?:our )?(?:total |net |consolidated )?(?:revenue|sales)|end users?|design wins?|shipments to|demand from',
    'supplier': r'foundr(?:y|ies) (?:partners?|services?|such as|including|like)|(?:our|third[- ]party|external|independent) foundr|manufactured by|manufacture[sd]? (?:for us|our)|fabricat|subcontract|suppliers?\b|supply (?:us|our)|vendors?|sourc(?:e|ed|ing)|purchas|rely|relies|depend|outsourc|memory from|wafers? from|assembly(?:,| and) test|license[sd]? from',
}

FILLER = re.compile(r'\b(?:Limited|Ltd|Company|Co|Inc|Incorporated|Corporation|Corp|Electronics|Semiconductor|Manufacturing|Technology|Technologies|Taiwan|LLC|PLC|N\.V)\b\.?', re.I)

def table_row(sentence):
    """A customer-concentration table row: company names followed only by percentages or '*' (below 10%)."""
    rest = sentence
    for p in PAT.values():
        rest = re.sub(p, ' ', rest)
    rest = FILLER.sub(' ', rest)
    rest = re.sub(r'[\d.,%*()“”"\-–—\s]', '', rest)
    return len(rest) <= 6 and re.search(r'\d\s?%|\*', sentence) is not None

def classify(sentence, term):
    """Mask every company name first (TSMC's own name contains 'Manufacturing'), then take the cue that sits nearest
    on the left of the counterparty's first mention; a competitor cue anywhere before it wins."""
    if table_row(sentence): return 'customer'
    masked = sentence
    for p in PAT.values():
        masked = re.sub(p, lambda m: 'X' * len(m.group(0)), masked)
    first = re.search(PAT[term], sentence)
    if not first: return 'other'
    left = masked[max(0, first.start() - 260): first.start()]
    right = masked[first.end(): first.end() + 160]
    if re.search(CUE['competitor'], left, re.I) or re.search(r'^\W{0,3}(?:and|or)?[^.]{0,80}?compet', right, re.I):
        return 'competitor'
    best, pos = 'other', -1
    for kind in ('customer', 'supplier'):
        for m in re.finditer(CUE[kind], left, re.I):
            if m.start() > pos: best, pos = kind, m.start()
    if best == 'other':                       # nothing on the left: look a little to the right ("TSMC, our largest customer")
        for kind in ('customer', 'supplier'):
            m = re.search(CUE[kind], right[:90], re.I)
            if m and (best == 'other' or m.start() < pos): best, pos = kind, m.start()
    return best

def shares(sentence, terms):
    """Revenue shares paired with names: 'A, B and C accounted for 18%, 17% and 13%' or 'A accounted for 19%'."""
    names = sorted(((m.start(), t) for t in terms for m in [re.search(PAT[t], sentence)] if m), key=lambda x: x[0])
    if table_row(sentence) and len(names) == 1:     # first column is the latest fiscal year; '*' means below 10%
        first = re.search(r'(\d{1,2}(?:\.\d)?)\s?%|\*', sentence[names[0][0]:])
        return {names[0][1]: float(first.group(1))} if first and first.group(1) else {}
    pcts = [float(x) for x in PCT.findall(sentence)]
    if not names or not pcts or not re.search(KW['customer'], sentence, re.I): return {}
    if len(names) > 1 and len(pcts) == len(names):
        return {t: p for (_, t), p in zip(names, pcts)}
    if len(names) == 1:
        return {names[0][1]: pcts[0]}
    return {}

def relations():
    s = pd.read_csv(os.path.join(ROOT, 'links', 'snippets.csv'))
    rows = []
    for i, r in s.iterrows():
        terms = [t for t in r['terms'].split(';') if t in PAT and t != SELF.get(r['symbol'])]
        sh = shares(r['sentence'], terms)
        for t in terms:
            if NAMES.get(t) is None: continue
            rows.append({'sid': i, 'filer': r['symbol'], 'filed': r['filed'], 'form': r['form'], 'accession': r['accession'],
                         'counterparty': NAMES[t], 'term': t, 'relation': classify(r['sentence'], t), 'share': sh.get(t, np.nan),
                         'sentence': r['sentence'], 'url': r['url']})
    rel = pd.DataFrame(rows)
    man = os.path.join(ROOT, 'links', 'manual_links.csv')
    if os.path.exists(man):
        m = pd.read_csv(man)
        fi = pd.read_csv(os.path.join(ROOT, 'links', 'filings.csv')).drop_duplicates(['symbol', 'filed'])
        acc = {(r.symbol, r.filed): r.accession for r in fi.itertuples()}
        m['accession'] = [acc.get((f, d), f'manual-{f}-{d}') for f, d in zip(m['filer'], m['filed'])]
        rel = pd.concat([rel, pd.DataFrame({'sid': -1, 'filer': m['filer'], 'filed': m['filed'], 'form': 'manual', 'accession': m['accession'],
            'counterparty': m['counterparty'], 'term': '', 'relation': m['relation'], 'share': m['share'], 'sentence': m['evidence'], 'url': ''})], ignore_index=True)
    rel['override'] = ''
    ov = os.path.join(ROOT, 'links', 'overrides.csv')
    if os.path.exists(ov):
        o = pd.read_csv(ov, dtype={'filed_from': str, 'filed_to': str})
        for _, x in o.iterrows():
            m = (rel['filer'] == x['filer']) & (rel['counterparty'] == x['counterparty'])
            if isinstance(x['filed_from'], str) and x['filed_from']: m &= rel['filed'] >= x['filed_from']
            if isinstance(x['filed_to'], str) and x['filed_to']: m &= rel['filed'] <= x['filed_to']
            rel.loc[m, 'relation'] = x['relation']
            if not pd.isna(x.get('share', np.nan)): rel.loc[m, 'share'] = x['share']
            if 'share not used' in str(x.get('note', '')): rel.loc[m, 'share'] = np.nan
            rel.loc[m, 'override'] = x.get('note', 'reviewed')
    return rel

def filing_links(rel, filings):
    """One row per filing, counterparty and relation. A customer relation stated in a filing is carried into the filer's next
    annual report when that report has no sentence about the counterparty at all (an extraction gap, not a stated change);
    it is never carried backwards."""
    g = rel.groupby(['filer', 'accession', 'counterparty', 'relation'], as_index=False).agg(
        filed=('filed', 'first'), share=('share', 'max'), n=('sid', 'size'), evidence=('sentence', 'first'), url=('url', 'first'))
    g['carried'] = False
    add = []
    fl = filings.sort_values('filed')
    for filer, fs in fl.groupby('symbol'):
        accs = fs[['accession', 'filed']].drop_duplicates('accession').values.tolist()
        for (a0, f0), (a1, f1) in zip(accs, accs[1:]):
            cur = g[(g.filer == filer) & (g.accession == a0) & g.relation.isin(['customer', 'weak'])]
            nxt = set(g.loc[(g.filer == filer) & (g.accession == a1), 'counterparty'])
            for _, x in cur.iterrows():
                if x['counterparty'] not in nxt:
                    add.append({**x.to_dict(), 'accession': a1, 'filed': f1, 'share': np.nan, 'carried': True})
    return pd.concat([g, pd.DataFrame(add)], ignore_index=True) if add else g

ASIA_CTRL = ['2408.TW', '2344.TW', '2337.TW', '2379.TW', '3034.TW', '000990.KS', '6723.T', '6963.T', '6770.TW', '2327.TW', '3008.TW',
             '6981.T', '6762.T', '6971.T', '011070.KS', '009150.KS', '066570.KS', '034220.KS', '6758.T']   # QL-WP-2026-03, Section 9
ASIA_CTRL_UNTIL = {'2408.TW': '2026-01-01', '009150.KS': '2026-10-01', '6770.TW': '2024-03-01'}     # later reported NVIDIA ties (Section 9.1)
DUPLICATE_LISTINGS = {'2330.TW', '2303.TW', '3711.TW'}       # TSMC, UMC and ASE enter through their U.S. ADRs

EXPORT_EVENTS = {'NV-U-2022-08-31', 'NV-U-2023-10-17', 'NV-U-2025-04-15'}   # AMD and Intel were co-targets (QL-WP-2026-03, Sec. 4.1)
ORDER = {'UP1': 5, 'DOWN1': 5, 'COMP': 4, 'WEAK': 4, 'UP2': 3, 'DOWN2': 3}
NV_UPSTREAM_OF = ['TSM', '005930.KS', '000660.KS', 'MU']                   # second-tier search names in QL-WP-2026-03

def event_links(rel, events, universe, filings, nvidia_lists, ledger):
    """A firm is UNL only if it filed an annual report in the window and none of its sentences links it to the hub."""
    atlas_sym = dict(zip(universe['atlas_id'], universe['symbol']))
    fl = filing_links(rel, filings)
    us = set(universe.loc[universe['market'] == 'US', 'symbol'])
    out = []
    for _, ev in events.iterrows():
        d0 = ev['news_utc'][:10]
        lo = (pd.Timestamp(d0) - pd.Timedelta(days=365)).date().isoformat()
        win_f = filings[(filings['filed'] < d0) & (filings['filed'] >= lo)].sort_values('filed').groupby('symbol')['accession'].last()
        win = fl[fl['accession'].isin(set(win_f.values)) | fl['accession'].str.startswith('manual-') & (fl['filed'] < d0) & (fl['filed'] >= lo)]
        hub = ev['hub']
        role, w, evid = {}, {}, {}
        def put(sym, r, share=np.nan, e=''):
            if sym == hub: return
            if sym in role and ORDER[role[sym]] >= ORDER[r]: return
            role[sym], w[sym], evid[sym] = r, share, e
        rel_to = lambda cp, kind: win[(win['counterparty'] == cp) & (win['relation'] == kind)]
        if hub == 'NVDA':
            lists = nvidia_lists[nvidia_lists['filed'] < d0]
            latest = lists[lists['filed'] == lists['filed'].max()]
            for _, x in latest.iterrows(): put(x['symbol'], 'UP1', np.nan, f"NVIDIA 10-K {x['filed']}: {x['role_in_filing']}")
            for _, x in rel_to('NVDA', 'customer').iterrows(): put(x['filer'], 'UP1', x['share'], x['evidence'])
            for _, x in rel_to('NVDA', 'supplier').iterrows(): put(x['filer'], 'DOWN1', np.nan, x['evidence'])
            for _, x in rel_to('NVDA', 'competitor').iterrows(): put(x['filer'], 'COMP', np.nan, x['evidence'])
            for _, x in rel_to('NVDA', 'weak').iterrows(): put(x['filer'], 'WEAK', np.nan, x['evidence'])
            for _, x in win[win['counterparty'].isin(NV_UPSTREAM_OF) & (win['relation'] == 'customer')].iterrows():
                put(x['filer'], 'UP2', np.nan, x['evidence'])
            # the shares of an UP1 firm that the hub's own list put there come from the firm's own filing
            for _, x in rel_to('NVDA', 'customer').iterrows():
                if role.get(x['filer']) == 'UP1' and not pd.isna(x['share']): w[x['filer']] = x['share']
        else:  # TSMC
            for _, x in rel_to('TSM', 'supplier').iterrows(): put(x['filer'], 'DOWN1', np.nan, x['evidence'])
            for _, x in rel_to('TSM', 'customer').iterrows(): put(x['filer'], 'UP1', x['share'], x['evidence'])
            for _, x in rel_to('TSM', 'competitor').iterrows(): put(x['filer'], 'COMP', np.nan, x['evidence'])
            put('005930.KS', 'COMP', np.nan, 'Samsung Foundry named alongside TSMC as a competing foundry (QL-WP-2026-03, E1)')
            up1 = [k for k, v in role.items() if v == 'UP1']
            for _, x in win[win['counterparty'].isin(up1) & (win['relation'] == 'customer')].iterrows(): put(x['filer'], 'UP2', np.nan, x['evidence'])
            down1 = [k for k, v in role.items() if v == 'DOWN1' and k != 'ASX']   # packaging partner is not a chip supplier to its customers' customers
            for _, x in win[win['counterparty'].isin(down1) & (win['relation'] == 'supplier')].iterrows(): put(x['filer'], 'DOWN2', np.nan, x['evidence'])
            if role.get('NVDA') == 'DOWN1':          # NVIDIA's assembly, test and contract-manufacturing partners
                lists = nvidia_lists[nvidia_lists['filed'] < d0]
                latest = lists[lists['filed'] == lists['filed'].max()]
                for _, x in latest[latest['role_in_filing'].str.contains('assembl|ODM|contract', case=False)].iterrows():
                    put(x['symbol'], 'DOWN2', np.nan, f"NVIDIA 10-K {x['filed']}: {x['role_in_filing']}")
        # Asian suppliers' own disclosures in the Atlas point-in-time ledger, usable from the day after publication
        hub_id = 'nvidia' if hub == 'NVDA' else 'tsmc'
        lg = ledger[(ledger['customer_id'] == hub_id) & (ledger['published_at'] < d0)]
        for sup, g in lg.groupby('supplier_id'):
            sym = atlas_sym.get(sup)
            if sym is None: continue
            g = g.sort_values('period_end'); last = g.iloc[-1]
            share = last['value'] if last['metric'] == 'supplier_revenue_share' else np.nan
            put(sym, 'UP1', share, f"Atlas ledger {last['fact_id']} ({last['source']}, published {last['published_at']})")
            if role.get(sym) == 'UP1' and pd.isna(w.get(sym)) and not pd.isna(share): w[sym] = share
        filed_in_window = set(win_f.index)
        for sym in universe['symbol']:
            if sym == hub or sym in DUPLICATE_LISTINGS: continue
            if ev['event'] in EXPORT_EVENTS and sym in ('AMD', 'INTC'): r, ww, e = 'EXCL', np.nan, 'co-target of the export rule'
            elif sym in role: r, ww, e = role[sym], w[sym], evid[sym]
            elif sym in us and sym in filed_in_window: r, ww, e = 'UNL', np.nan, ''
            elif sym in ASIA_CTRL and d0 < ASIA_CTRL_UNTIL.get(sym, '9999'): r, ww, e = 'UNL', np.nan, 'Asian control (QL-WP-2026-03, Sec. 9)'
            else: continue
            out.append({'event': ev['event'], 'hub': hub, 'symbol': sym, 'role': r, 'w': ww, 'evidence': str(e)[:400]})
    return pd.DataFrame(out)

def prospective_links(asof):
    """Links as they stand on `asof` for the next NVIDIA and TSMC results (Section 7 of prereg/design.md)."""
    rel = pd.read_csv(os.path.join(ROOT, 'links', 'relations.csv'))
    uni = pd.read_csv(os.path.join(ROOT, 'universe.csv')); uni = uni[uni['market'] != 'INDEX']
    fi = pd.read_csv(os.path.join(ROOT, 'links', 'filings.csv'))
    nl = pd.read_csv(os.path.join(ROOT, 'links', 'nvidia_suppliers.csv'))
    lg = pd.read_csv(os.path.join(ROOT, 'links', 'atlas_ledger_asia.csv'))
    ev = pd.DataFrame([{'event': f'NV-P-{asof}', 'hub': 'NVDA', 'news_utc': f'{asof}T23:59:00Z'},
                       {'event': f'TS-P-{asof}', 'hub': 'TSM', 'news_utc': f'{asof}T23:59:00Z'}])
    out = event_links(rel, ev, uni, fi, nl, lg)
    os.makedirs(os.path.join(ROOT, 'prereg', 'prospective'), exist_ok=True)
    out.to_csv(os.path.join(ROOT, 'prereg', 'prospective', f'links_{asof}.csv'), index=False)
    print(out.groupby(['hub', 'role']).size())

if __name__ == '__main__' and len(sys.argv) > 1 and sys.argv[1] == 'relations':
    relations().to_csv(os.path.join(ROOT, 'links', 'relations.csv'), index=False); sys.exit()

if __name__ == '__main__' and len(sys.argv) > 2 and sys.argv[1] == 'prospective':
    prospective_links(sys.argv[2]); sys.exit()

if __name__ == '__main__':
    rel = relations()
    rel.to_csv(os.path.join(ROOT, 'links', 'relations.csv'), index=False)
    uni = pd.read_csv(os.path.join(ROOT, 'universe.csv')); uni = uni[uni['market'] != 'INDEX']
    ev = pd.read_csv(os.path.join(ROOT, 'events', 'events.csv'))
    fi = pd.read_csv(os.path.join(ROOT, 'links', 'filings.csv'))
    nl = pd.read_csv(os.path.join(ROOT, 'links', 'nvidia_suppliers.csv'))
    lg = pd.read_csv(os.path.join(ROOT, 'links', 'atlas_ledger_asia.csv'))
    el = event_links(rel, ev, uni, fi, nl, lg)
    el.to_csv(os.path.join(ROOT, 'links', 'coded_links.csv'), index=False)
    print(el.groupby(['hub', 'role']).size())
