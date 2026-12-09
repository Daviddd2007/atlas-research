"""Inferring anonymous customers, version 2: Taiwan annual-report slots (prereg/anon/design.md, sections 7-9).

Version 1 rules (E1 size, E2 growth, E3 mirror, other, joint inference within a supplier) applied to the slots in
prereg/anon/slots_v2.csv with the candidates in prereg/anon/candidates_v2.csv.

    python anon_v2.py <inference date YYYY-MM-DD>            slots_v2.csv (design sections 7-9)
    python anon_v2.py <inference date YYYY-MM-DD> v2b        slots_v2b.csv (design section 10)
"""
import itertools
import os
import sys

import numpy as np
import pandas as pd

import anon

ROOT = os.path.dirname(os.path.abspath(__file__))
SYMBOL = {**anon.SYMBOL, 'hp': 'HPQ', 'cisco': 'CSCO', 'qualcomm': 'QCOM', 'mediatek': '2454.TW', 'oracle': 'ORCL', 'microsoft': 'MSFT',
          'amazon': 'AMZN', 'alphabet': 'GOOGL', 'meta': 'META'}
ALSO = {'3711.TW': ['ASX']}            # ASE Technology also trades in New York; filings name either listing


SET = {'v2': ('slots_v2.csv', 'candidates_v2.csv', ['anon_financials_v2.csv'], ''),
       'v2b': ('slots_v2b.csv', 'candidates_v2b.csv', ['anon_financials_v2.csv', 'anon_financials_v2_add.csv'], '-2')}
WHICH = 'v2'


def load(asof):
    led = pd.read_csv(os.path.join(ROOT, 'anon', 'ledger_extract.csv'))
    fin = pd.concat([pd.read_csv(os.path.join(ROOT, 'results', f)) for f in SET[WHICH][2]], ignore_index=True)
    fx = pd.read_csv(os.path.join(ROOT, 'results', 'fx_daily_v2.csv'), parse_dates=['date']).set_index('date')
    a = led[led['company_id'].notna()].rename(columns={'published_at': 'filed'})[['company_id', 'metric', 'value', 'unit', 'period_start', 'period_end', 'filed', 'fact_id']]
    a['source'] = 'atlas-ledger'
    b = fin[['company_id', 'metric', 'value', 'unit', 'period_start', 'period_end', 'filed', 'accession', 'source']]
    # the ledger takes precedence for the figures it holds (version 1, clarification 1: Korean firms and TSMC's FY2025 capex);
    # every other figure comes from SEC or MOPS. Precedence is per company and metric, so TSMC's cost of revenue is not dropped.
    have = set(zip(a['company_id'], a['metric']))
    F = pd.concat([a, b[[(c, m) not in have for c, m in zip(b['company_id'], b['metric'])]]], ignore_index=True)
    return F[F['filed'] < asof], fx


def mirror(cand, supplier_symbol, before):
    sym = SYMBOL.get(cand)
    if not sym:
        return False
    rel = pd.read_csv(os.path.join(ROOT, 'links', 'relations.csv'))
    fil = pd.read_csv(os.path.join(ROOT, 'links', 'filings.csv'))
    targets = {supplier_symbol, *ALSO.get(supplier_symbol, [])}
    f = fil[(fil['symbol'] == sym) & (fil['filed'] < before)].sort_values('filed')
    if len(f):
        last = f.iloc[-1]['accession']
        if ((rel['accession'] == last) & rel['counterparty'].isin(targets) & (rel['relation'] == 'supplier')).any():
            return True
    if sym == 'NVDA':
        n = pd.read_csv(os.path.join(ROOT, 'links', 'nvidia_suppliers.csv'))
        n = n[n['filed'] < before]
        return bool(len(n)) and bool(targets & set(n[n['filed'] == n['filed'].max()]['symbol']))
    return False


def supplier_revenue(F, sid, year):
    x = F[(F['company_id'] == sid) & (F['metric'] == 'revenue') & (F['period_start'] == f'{year}-01-01') & (F['period_end'] == f'{year}-12-31')]
    return None if x.empty else x.iloc[0]


def likelihoods(asof):
    F, fx = load(asof)
    S = pd.read_csv(os.path.join(ROOT, 'prereg', 'anon', SET[WHICH][0]), dtype={'share_pct_prev': str})
    C = pd.read_csv(os.path.join(ROOT, 'prereg', 'anon', SET[WHICH][1]))
    rows, info = [], {}
    for s in S.itertuples():
        rev = supplier_revenue(F, s.supplier_id, 2025)
        if rev is None:
            print('no 2025 revenue for', s.supplier_id); continue
        amt = s.share_pct / 100 * anon.usd(rev['value'], rev['unit'], '2025-01-01', '2025-12-31', fx)
        prev = None
        if isinstance(s.share_pct_prev, str) and s.share_pct_prev:
            r0 = supplier_revenue(F, s.supplier_id, 2024)
            if r0 is not None:
                prev = float(s.share_pct_prev) / 100 * anon.usd(r0['value'], r0['unit'], '2024-01-01', '2024-12-31', fx)
        info[s.slot] = {'supplier': s.supplier_id, 'usd': amt, 'prev': prev}
        for c in C[C['slot'] == s.slot].itertuples():
            r = {'slot': s.slot, 'supplier': s.supplier_id, 'label': s.label, 'candidate': c.candidate, 'base': c.base, 'slot_usd_m': amt, 'slot_published': s.filed}
            b = anon.pick(F, c.candidate, c.base, '2025-01-01', '2025-12-31')
            if b is None:
                r['status'] = 'no financials: counted in other'; rows.append(r); continue
            bu = anon.usd(b['value'], b['unit'], b['period_start'], b['period_end'], fx)
            r.update({'base_period': f"{b['period_start']} to {b['period_end']}", 'base_usd_m': bu, 'base_source': b['source'], 'x': amt / bu})
            r['L1'] = anon.L1(r['x'])
            if prev is not None:
                b0 = anon.pick(F, c.candidate, c.base, '2024-01-01', '2024-12-31')
                if b0 is not None and b0['period_end'] != b['period_end']:
                    bu0 = anon.usd(b0['value'], b0['unit'], b0['period_start'], b0['period_end'], fx)
                    r['g_slot'] = np.log(amt / prev); r['g_cand'] = np.log(bu / bu0)
                    r['L2'] = float(np.exp(-(r['g_slot'] - r['g_cand']) ** 2 / (2 * anon.SIGMA ** 2)))
                else:
                    r['L2'] = 0.5
            r['mirror'] = mirror(c.candidate, s.supplier_symbol, s.filed)
            r['L3'] = 3.0 if r['mirror'] else 1.0
            r['status'] = 'named candidate'
            rows.append(r)
        o = {'slot': s.slot, 'supplier': s.supplier_id, 'label': s.label, 'candidate': 'other', 'status': 'other', 'slot_usd_m': amt,
             'slot_published': s.filed, 'L1': 0.5, 'L3': 1.0}
        if prev is not None:
            o['L2'] = 0.5
        rows.append(o)
    T = pd.DataFrame(rows)
    missing = T[T['status'] == 'no financials: counted in other'][['slot', 'candidate']]
    T = T[T['status'] != 'no financials: counted in other'].copy()
    T['L2'] = T['L2'].fillna(1.0) if 'L2' in T else 1.0
    T['L'] = T['L1'] * T['L2'] * T['L3']
    return T, info, missing


def posterior(T):
    out = []
    for sup, g in T.groupby('supplier', sort=False):
        keys = list(dict.fromkeys(g['slot']))
        opts = {s: g[g['slot'] == s][['candidate', 'L']].values.tolist() for s in keys}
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
    return T.merge(pd.DataFrame(out), on=['slot', 'candidate'], how='left')


if __name__ == '__main__':
    asof = sys.argv[1]
    WHICH = sys.argv[2] if len(sys.argv) > 2 else 'v2'
    T, info, missing = likelihoods(asof)
    P = posterior(T)
    P.insert(0, 'inference_date', asof)
    cols = ['inference_date', 'slot', 'supplier', 'label', 'candidate', 'base', 'slot_usd_m', 'base_period', 'base_usd_m', 'base_source', 'x', 'L1',
            'mirror', 'L3', 'status', 'g_slot', 'g_cand', 'L2', 'L', 'posterior', 'slot_published']
    P = P[[c for c in cols if c in P.columns]]
    out = os.path.join(ROOT, 'prereg', 'anon', f'inferences_{asof}{SET[WHICH][3]}.csv')
    P.to_csv(out, index=False)
    summ = (P.sort_values('posterior', ascending=False).groupby('slot', sort=False)
            .apply(lambda g: pd.Series({'top3': ', '.join(f'{c} {p:.2f}' for c, p in zip(g['candidate'][:3], g['posterior'][:3])),
                                         'slot_usd_m': round(g['slot_usd_m'].iloc[0]), 'named_candidates': int((g['candidate'] != 'other').sum()),
                                         'max_posterior': round(g['posterior'].max(), 3)}), include_groups=False))
    summ.to_csv(out.replace('.csv', '_summary.csv'))
    print(summ.to_string())
    if len(missing):
        print('\nno financials (counted in other):', missing.groupby('candidate').size().to_dict())
