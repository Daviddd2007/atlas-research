"""Inferring anonymous customers (prereg/anon/design.md, version 1)."""
import itertools
import os
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
SYMBOL = {'nvidia': 'NVDA', 'amd': 'AMD', 'broadcom': 'AVGO', 'apple': 'AAPL', 'intel': 'INTC', 'marvell': 'MRVL', 'dell': 'DELL',
          'supermicro': 'SMCI', 'micron': 'MU', 'amkor': 'AMKR', 'tsmc': 'TSM', 'skhynix': '000660.KS', 'samsung': '005930.KS',
          'foxconn': '2317.TW', 'qct': '2382.TW', 'wistron': '3231.TW', 'wiwynn': '6669.TW'}
SUPPLIER_SYMBOL = {'skhynix': '000660.KS', 'nvidia': 'NVDA', 'hanmi-semiconductor': None}
GROUPS = [['skhynix-cust-a'], ['hanmi-cust-a', 'hanmi-cust-b'], ['nv-a', 'nv-b'], ['nv-top25', 'nv-next25', 'nv-third25']]
SIGMA = 0.35


def load(asof):
    led = pd.read_csv(os.path.join(ROOT, 'anon', 'ledger_extract.csv'))
    fin = pd.read_csv(os.path.join(ROOT, 'results', 'anon_financials.csv'))
    fx = pd.read_csv(os.path.join(ROOT, 'results', 'fx_daily.csv'), parse_dates=['date']).set_index('date')
    a = led[led['company_id'].notna()].rename(columns={'published_at': 'filed'})[['company_id', 'metric', 'value', 'unit', 'period_start', 'period_end', 'filed', 'fact_id']]
    a['source'] = 'atlas-ledger'
    b = fin[['company_id', 'metric', 'value', 'unit', 'period_start', 'period_end', 'filed', 'accession', 'source']]
    F = pd.concat([a, b[~b['company_id'].isin(set(a['company_id']))]], ignore_index=True)
    F = F[F['filed'] < asof]
    return led, F, fx


def usd(value, unit, start, end, fx):
    cur = unit.split()[0]
    if cur == 'USD':
        return value
    rate = fx.loc[(fx.index >= start) & (fx.index <= end), cur].mean()
    return value * rate


def slots(led, fx):
    s = led[led['customer_id'].notna()]
    out = {}
    for slot, g in s.groupby('customer_id'):
        sup = g['supplier_id'].iloc[0]
        amt = g[g['metric'] == 'sales_amount'].iloc[0]
        out[slot] = {'supplier': sup, 'start': amt['period_start'], 'end': amt['period_end'], 'published': amt['published_at'],
                     'usd': usd(amt['value'], amt['unit'], amt['period_start'], amt['period_end'], fx), 'local': amt['value'], 'unit': amt['unit']}
        prev = g[(g['metric'] == 'supplier_revenue_share') & (g['period_end'] < amt['period_start'])]
        if len(prev):                                  # same slot disclosed for the year before: share x supplier revenue
            p = prev.iloc[0]
            rev = led[(led['company_id'] == sup) & (led['metric'] == 'revenue') & (led['period_end'] == p['period_end'])].iloc[0]
            v = p['value'] / 100 * rev['value']
            out[slot]['prev'] = {'start': p['period_start'], 'end': p['period_end'], 'local': v,
                                 'usd': usd(v, rev['unit'], p['period_start'], p['period_end'], fx)}
    return out


def pick(F, cid, metric, start, end):
    """The candidate's fiscal year that overlaps [start, end] the most (first-filed value)."""
    x = F[(F['company_id'] == cid) & (F['metric'] == metric)].copy()
    if x.empty:
        return None
    s, e = pd.Timestamp(start), pd.Timestamp(end)
    x['ov'] = [(min(e, pd.Timestamp(b)) - max(s, pd.Timestamp(a))).days for a, b in zip(x['period_start'], x['period_end'])]
    x = x[x['ov'] > 180].sort_values(['ov', 'filed'], ascending=[False, True])
    return None if x.empty else x.iloc[0]


def mirror(cand, supplier, before):
    sym, ssym = SYMBOL.get(cand), SUPPLIER_SYMBOL.get(supplier)
    if not sym or not ssym:
        return False
    rel = pd.read_csv(os.path.join(ROOT, 'links', 'relations.csv'))
    fil = pd.read_csv(os.path.join(ROOT, 'links', 'filings.csv'))
    f = fil[(fil['symbol'] == sym) & (fil['filed'] < before)].sort_values('filed')
    if f.empty:
        return False
    last = f.iloc[-1]['accession']
    if ((rel['accession'] == last) & (rel['counterparty'] == ssym) & (rel['relation'] == 'supplier')).any():
        return True
    if sym == 'NVDA':
        n = pd.read_csv(os.path.join(ROOT, 'links', 'nvidia_suppliers.csv'))
        n = n[n['filed'] < before]
        return bool(len(n)) and ssym in set(n[n['filed'] == n['filed'].max()]['symbol'])
    return False


def L1(x):
    return 1.0 if x <= 0.4 else (1 - x) / 0.6 if x < 1 else 0.0


def likelihoods(asof):
    led, F, fx = load(asof)
    S = slots(led, fx)
    cands = pd.read_csv(os.path.join(ROOT, 'prereg', 'anon', 'candidates.csv'))
    rows = []
    for slot, info in S.items():
        for _, c in cands[cands['slot'] == slot].iterrows():
            r = {'slot': slot, 'supplier': info['supplier'], 'candidate': c['candidate'], 'base': c['base'], 'slot_usd_m': info['usd']}
            b = pick(F, c['candidate'], c['base'], info['start'], info['end'])
            if b is None:
                r['status'] = 'no financials: counted in other'; rows.append(r); continue
            bu = usd(b['value'], b['unit'], b['period_start'], b['period_end'], fx)
            r.update({'base_period': f"{b['period_start']} to {b['period_end']}", 'base_usd_m': bu, 'base_source': b['source'], 'x': info['usd'] / bu})
            r['L1'] = L1(r['x'])
            if 'prev' in info:
                b0 = pick(F, c['candidate'], c['base'], info['prev']['start'], info['prev']['end'])
                if b0 is not None and b0['period_end'] != b['period_end']:
                    bu0 = usd(b0['value'], b0['unit'], b0['period_start'], b0['period_end'], fx)
                    r['g_slot'] = np.log(info['usd'] / info['prev']['usd']); r['g_cand'] = np.log(bu / bu0)
                    r['L2'] = float(np.exp(-(r['g_slot'] - r['g_cand']) ** 2 / (2 * SIGMA ** 2)))
                else:
                    r['L2'] = 0.5                            # growth not computable for this candidate: as for other
            r['mirror'] = mirror(c['candidate'], info['supplier'], info['published'])
            r['L3'] = 3.0 if r['mirror'] else 1.0
            r['status'] = 'named candidate'
            rows.append(r)
        o = {'slot': slot, 'supplier': info['supplier'], 'candidate': 'other', 'status': 'other', 'slot_usd_m': info['usd'], 'L1': 0.5, 'L3': 1.0}
        if 'prev' in info:
            o['L2'] = 0.5
        rows.append(o)
    T = pd.DataFrame(rows)
    T = T[T['status'] != 'no financials: counted in other'].copy()
    T['L2'] = T['L2'].fillna(1.0) if 'L2' in T else 1.0
    T['L'] = T['L1'] * T['L2'] * T['L3']
    return T, S


def posterior(T):
    out = []
    for grp in GROUPS:
        opts = {s: T[T['slot'] == s][['candidate', 'L']].values.tolist() for s in grp if s in set(T['slot'])}
        if not opts:
            continue
        keys = list(opts)
        acc = {s: {} for s in keys}; Z = 0.0
        for combo in itertools.product(*[opts[s] for s in keys]):
            named = [c for c, _ in combo if c != 'other']
            if len(named) != len(set(named)):
                continue
            w = float(np.prod([l for _, l in combo]))
            Z += w
            for s, (c, _) in zip(keys, combo):
                acc[s][c] = acc[s].get(c, 0.0) + w
        for s in keys:
            for c, w in acc[s].items():
                out.append({'slot': s, 'candidate': c, 'posterior': w / Z if Z else np.nan})
    P = pd.DataFrame(out)
    return T.merge(P, on=['slot', 'candidate'], how='left')
