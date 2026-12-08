"""Calibration on the training events (Sections 4 and 5 of prereg/design.md).

Reads only derived files in results/ (firm-level abnormal returns built by build.py in GitHub Actions)
and writes coefficient tables back to results/. No holdout returns are read here.
"""
import os
import numpy as np
import pandas as pd
import engine

ROOT = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(ROOT, 'results')
HUBS = ['NVDA', 'TSM']
MODELS = ['B1', 'M1', 'M2']


def load(split='train'):
    uni = pd.read_csv(os.path.join(ROOT, 'universe.csv'))
    d = pd.read_csv(os.path.join(RES, f'firm_events_{split}.csv'))
    d = d[d['role'] != 'EXCL'].copy()
    if 'market' not in d:
        d = d.merge(uni[['symbol', 'market']], on='symbol', how='left')
    d['region'] = np.where(d['market'] == 'US', 'US', 'ASIA')
    return d


def load_placebo(firm, split='train'):
    """Pseudo-event rows; gamma is the firm's pre-event loading from the real event, market from the universe."""
    uni = pd.read_csv(os.path.join(ROOT, 'universe.csv'))
    p = pd.read_csv(os.path.join(RES, f'placebo_{split}.csv'))
    p = p[p['role'] != 'EXCL'].merge(uni[['symbol', 'market']], on='symbol', how='left')
    p = p.merge(firm[['event', 'symbol', 'gamma']], on=['event', 'symbol'], how='left')
    return p


def coef_table(d):
    out = []
    for hub in HUBS:
        h = d[d['hub'] == hub]
        for m in MODELS:
            co, info = engine.fit(h, m)
            out.append(co.reset_index().rename(columns={'index': 'term'}).assign(hub=hub, model=m, n=info['n'], events=info['events']))
    return pd.concat(out, ignore_index=True)[['hub', 'model', 'term', 'coef', 'se', 't', 'n', 'events']]


def placebo_p(d, p, model='M1'):
    """Calendar placebo for each coefficient: two-sided p against zero (share of pseudo-days whose |coef| is at least the real one)
    and against the pseudo-day mean, since co-movement and some links hold on ordinary days too."""
    out = []
    for hub in HUBS:
        real, _ = engine.fit(d[d['hub'] == hub], model)
        ph = p[p['hub'] == hub]
        draws = []
        for k, g in ph.groupby('offset'):
            try:
                c, _ = engine.fit(g, model)
                draws.append(c['coef'].rename(k))
            except Exception:
                continue
        D = pd.DataFrame(draws)
        for term in real.index:
            b = D[term].dropna() if term in D else pd.Series(dtype=float)
            pv = (1 + (b.abs() >= abs(real.loc[term, 'coef'])).sum()) / (1 + len(b)) if len(b) else np.nan
            out.append({'hub': hub, 'model': model, 'term': term, 'coef': real.loc[term, 'coef'],
                        'placebo_mean': b.mean(), 'placebo_sd': b.std(), 'placebo_draws': len(b), 'placebo_p': pv,
                        'placebo_p_vs_mean': (1 + ((b - b.mean()).abs() >= abs(real.loc[term, 'coef'] - b.mean())).sum()) / (1 + len(b)) if len(b) else np.nan})
    return pd.DataFrame(out)


def distance(d, draws=2000, seed=11):
    """beta_UP2/beta_UP1 and beta_DOWN1/beta_UP1 (and DOWN2/DOWN1 for TSMC) from M1, with event-bootstrap 90% intervals."""
    rng = np.random.default_rng(seed)
    ratios = {'NVDA': [('UP2_S', 'UP1_S'), ('DOWN1_S', 'UP1_S')],
              'TSM': [('UP2_S', 'UP1_S'), ('DOWN1_S', 'UP1_S'), ('DOWN2_S', 'DOWN1_S')]}
    out = []
    for hub in HUBS:
        h = d[d['hub'] == hub]
        co, _ = engine.fit(h, 'M1')
        evs = h['event'].unique()
        groups = {e: g for e, g in h.groupby('event')}
        boot = []
        for _ in range(draws):
            pick = rng.choice(evs, len(evs), replace=True)
            b = pd.concat([groups[e].assign(event=f'{e}#{i}') for i, e in enumerate(pick)], ignore_index=True)
            try:
                c, _ = engine.fit(b, 'M1'); boot.append(c['coef'])
            except Exception:
                continue
        B = pd.DataFrame(boot)
        for num, den in ratios[hub]:
            if num not in co.index or den not in co.index:
                continue
            r = B[num] / B[den]
            out.append({'hub': hub, 'ratio': f'{num[:-2]}/{den[:-2]}', 'estimate': co.loc[num, 'coef'] / co.loc[den, 'coef'],
                        'q05': r.quantile(0.05), 'q50': r.quantile(0.5), 'q95': r.quantile(0.95),
                        'share_den_positive': (B[den] > 0).mean(), 'draws': len(B)})
    return pd.DataFrame(out)


def speed(d, days=10):
    """M1 on each day's abnormal return, days 0..10, for U.S. and Asian listings separately; cumulative role responses."""
    out = []
    for hub in HUBS:
        for region in ['US', 'ASIA']:
            h = d[(d['hub'] == hub) & (d['region'] == region)]
            for t in range(days + 1):
                y = f'ar{t}'
                if y not in h or h[y].notna().sum() < 50:
                    continue
                try:
                    co, info = engine.fit(h, 'M1', y=y)
                except Exception:
                    continue
                for term, r in co.iterrows():
                    out.append({'hub': hub, 'region': region, 'day': t, 'term': term, 'coef': r['coef'], 'se': r['se'], 'n': info['n']})
    s = pd.DataFrame(out).sort_values(['hub', 'region', 'term', 'day'])
    s['cum'] = s.groupby(['hub', 'region', 'term'])['coef'].cumsum()
    return s


def arrival(s, fracs=(0.5, 0.9)):
    """First day by which the cumulative response reaches each fraction of its day-10 value (same sign required)."""
    out = []
    for (hub, region, term), g in s.groupby(['hub', 'region', 'term']):
        g = g.sort_values('day'); total = g['cum'].iloc[-1]
        row = {'hub': hub, 'region': region, 'term': term, 'cum10': total,
               'se10': np.sqrt((g['se'] ** 2).sum())}           # ignores covariance across days; rough scale only
        for f in fracs:
            hit = g[np.sign(g['cum']) == np.sign(total)]
            hit = hit[hit['cum'].abs() >= f * abs(total)]
            row[f'day_{int(f * 100)}'] = int(hit['day'].iloc[0]) if len(hit) and total != 0 else np.nan
        out.append(row)
    return pd.DataFrame(out)


def loeo_cv(d):
    """Not pre-registered: leave-one-event-out demeaned MSE on the training events, as a check before the holdout."""
    out = []
    for hub in HUBS:
        h = d[(d['hub'] == hub)].dropna(subset=['car0_1'])
        for e in h['event'].unique():
            tr, te = h[h['event'] != e], h[h['event'] == e]
            row = {'hub': hub, 'event': e, 'n': len(te)}
            for m in MODELS:
                co, _ = engine.fit(tr, m)
                X = engine.design(te, m).reindex(columns=co.index, fill_value=0.0)
                row[m] = engine.demeaned_mse(te, X.values @ co['coef'].values)
            out.append(row)
    return pd.DataFrame(out)
