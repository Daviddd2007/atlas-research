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
import os, re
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

def classify(sentence, term):
    """Mask every company name first (TSMC's own name contains 'Manufacturing'), then take the cue that sits nearest
    on the left of the counterparty's first mention; a competitor cue anywhere before it wins."""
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
            rel.loc[m, 'override'] = x.get('note', 'reviewed')
    return rel

def filing_links(rel):
    """One row per filing and counterparty: the strongest relation the filing states (customer or supplier beats competitor beats other)."""
    rank = {'customer': 3, 'supplier': 3, 'competitor': 2, 'other': 1}
    rel = rel.assign(rank=rel['relation'].map(rank))
    g = rel.sort_values(['rank', 'share'], ascending=[False, False]).groupby(['filer', 'accession', 'counterparty', 'relation'], as_index=False).agg(
        filed=('filed', 'first'), share=('share', 'max'), n=('sid', 'size'), evidence=('sentence', 'first'), url=('url', 'first'))
    return g

ASIA_CTRL = ['2408.TW', '2344.TW', '2337.TW', '2379.TW', '3034.TW', '000990.KS', '6723.T', '6963.T', '6770.TW', '2327.TW', '3008.TW',
             '6981.T', '6762.T', '6971.T', '011070.KS', '009150.KS', '066570.KS', '034220.KS', '6758.T']   # QL-WP-2026-03, Section 9
ASIA_CTRL_UNTIL = {'2408.TW': '2026-01-01', '009150.KS': '2026-10-01', '6770.TW': '2024-03-01'}     # later reported NVIDIA ties (Section 9.1)
DUPLICATE_LISTINGS = {'2330.TW', '2303.TW', '3711.TW'}       # TSMC, UMC and ASE enter through their U.S. ADRs

def event_links(rel, events, universe, filings):
    """A firm is UNL only if it filed an annual report in the window and none of its sentences links it to the hub."""
    fl = filing_links(rel)
    us = set(universe.loc[universe['market'] == 'US', 'symbol'])
    out = []
    for _, ev in events.iterrows():
        d0 = ev['news_utc'][:10]
        lo = (pd.Timestamp(d0) - pd.Timedelta(days=365)).date().isoformat()
        win = fl[(fl['filed'] < d0) & (fl['filed'] >= lo)]
        latest = win.sort_values('filed').groupby('filer')['accession'].last()
        win = win[win['accession'].isin(latest.values)]
        hub = ev['hub']
        role, w, evid = {}, {}, {}
        def put(sym, r, share=np.nan, e=''):
            order = {'UP1': 4, 'DOWN1': 4, 'UP2': 3, 'NEWS': 2, 'COMP': 1}
            if sym in role and order[role[sym]] >= order[r]: return
            role[sym], w[sym], evid[sym] = r, share, e
        # the hub's own report: counterparties it names as suppliers
        own = win[(win['filer'] == hub) & (win['relation'] == 'supplier')]
        for _, x in own.iterrows(): put(x['counterparty'], 'UP1', np.nan, x['evidence'])
        # other filers about the hub
        about = win[win['counterparty'] == hub]
        for _, x in about.iterrows():
            if x['relation'] == 'customer': put(x['filer'], 'UP1', x['share'], x['evidence'])       # the filer sells to the hub
            elif x['relation'] == 'supplier': put(x['filer'], 'DOWN1', np.nan, x['evidence'])       # the hub supplies the filer
            elif x['relation'] == 'competitor': put(x['filer'], 'COMP', np.nan, x['evidence'])
        up1 = {k for k, v in role.items() if v == 'UP1'}
        for _, x in win[win['counterparty'].isin(up1) & (win['relation'] == 'customer')].iterrows():
            put(x['filer'], 'UP2', np.nan, x['evidence'])
        filed_in_window = set(filings.loc[(filings['filed'] < d0) & (filings['filed'] >= lo), 'symbol'])
        rows = {}
        for sym in universe['symbol']:
            if sym == hub or sym in DUPLICATE_LISTINGS: continue
            if sym in role: rows[sym] = (role[sym], w[sym], evid[sym])
            elif sym in us and sym in filed_in_window: rows[sym] = ('UNL', np.nan, '')
            elif sym in ASIA_CTRL and d0 < ASIA_CTRL_UNTIL.get(sym, '9999'): rows[sym] = ('UNL', np.nan, 'Asian control (QL-WP-2026-03, Sec. 9)')
        for sym, (r, ww, e) in rows.items():
            out.append({'event': ev['event'], 'hub': hub, 'symbol': sym, 'role': r, 'w': ww, 'evidence': e[:400]})
    return pd.DataFrame(out)

if __name__ == '__main__':
    rel = relations()
    rel.to_csv(os.path.join(ROOT, 'links', 'relations.csv'), index=False)
    uni = pd.read_csv(os.path.join(ROOT, 'universe.csv')); uni = uni[uni['market'] != 'INDEX']
    ev = pd.read_csv(os.path.join(ROOT, 'events', 'events.csv'))
    fi = pd.read_csv(os.path.join(ROOT, 'links', 'filings.csv'))
    el = event_links(rel, ev, uni, fi)
    el.to_csv(os.path.join(ROOT, 'links', 'coded_links.csv'), index=False)
    print(el.groupby(['hub', 'role']).size())
