"""Model M3 and its benchmark B1r (prereg/design_v2.md).

M3 is M1 estimated on each hub's 12 most recent events before the prediction date, with roles that have fewer than
5 distinct firms in that window set to zero and the remaining role coefficients shrunk by max(0, 1 - 1/t^2).
B1r is B1 on the same window.
"""
import glob
import os
import numpy as np
import pandas as pd
import engine

ROOT = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(ROOT, 'results')
WINDOW, MIN_FIRMS = 12, 5


def all_firm_events():
    """Every firm-event with a computed CAR, with the event's last firm day 0 for windowing."""
    uni = pd.read_csv(os.path.join(ROOT, 'universe.csv'))
    files = [os.path.join(RES, f'firm_events_{s}.csv') for s in ('train', 'holdout', 'seen')]
    files += sorted(glob.glob(os.path.join(RES, 'firm_events_prospective_*.csv')))
    d = pd.concat([pd.read_csv(f) for f in files if os.path.exists(f)], ignore_index=True)
    d = d[d['role'] != 'EXCL'].dropna(subset=['car0_1']).drop_duplicates(['event', 'symbol'])
    if 'market' not in d or d['market'].isna().any():
        d = d.drop(columns=['market'], errors='ignore').merge(uni[['symbol', 'market']], on='symbol', how='left')
    end = d.groupby('event')['day0'].max().pipe(pd.to_datetime) + pd.offsets.BDay(1)
    d['event_end'] = d['event'].map(end)
    return d


def window(d, hub, t):
    t = pd.Timestamp(t).tz_localize(None) if pd.Timestamp(t).tzinfo else pd.Timestamp(t)
    e = d[(d['hub'] == hub) & (d['event_end'] < t.normalize())].drop_duplicates('event').sort_values('event_end')
    keep = e['event'].tail(WINDOW)
    return d[d['event'].isin(keep)]


def fit(d, hub, t):
    """Coefficient table for M3 and B1r as of time t."""
    w = window(d, hub, t)
    co, info = engine.fit(w, 'M1')
    firms = w.groupby('role')['symbol'].nunique()
    rows = []
    for term, r in co.iterrows():
        if term == 'gamma_S':
            used = r['coef']
        else:
            role = term[:-2]
            tt = r['coef'] / r['se'] if r['se'] > 0 else 0.0
            used = 0.0 if firms.get(role, 0) < MIN_FIRMS else r['coef'] * max(0.0, 1 - 1 / tt ** 2) if tt != 0 else 0.0
        rows.append({'hub': hub, 'model': 'M3', 'term': term, 'coef_raw': r['coef'], 'se': r['se'],
                     'firms_in_role': int(firms.get(term[:-2], 0)) if term != 'gamma_S' else np.nan, 'coef': used})
    b1, _ = engine.fit(w, 'B1')
    rows.append({'hub': hub, 'model': 'B1r', 'term': 'gamma_S', 'coef_raw': b1.loc['gamma_S', 'coef'],
                 'se': b1.loc['gamma_S', 'se'], 'firms_in_role': np.nan, 'coef': b1.loc['gamma_S', 'coef']})
    out = pd.DataFrame(rows)
    out['asof'] = str(pd.Timestamp(t).date()); out['window_events'] = ','.join(sorted(w['event'].unique()))
    out['n'] = info['n']; out['events'] = info['events']
    return out


def predict(inputs, coefs):
    """Adds pred_M3 and pred_B1r; `coefs` holds one hub's or both hubs' tables from fit()."""
    out = inputs.copy()
    for m, design in (('M3', 'M1'), ('B1r', 'B1')):
        out[f'pred_{m}'] = np.nan
        for hub in out['hub'].unique():
            c = coefs[(coefs['hub'] == hub) & (coefs['model'] == m)].set_index('term')['coef']
            sel = out['hub'] == hub
            X = engine.design(out[sel], design).reindex(columns=c.index, fill_value=0.0)
            out.loc[sel, f'pred_{m}'] = X.values @ c.values
    return out


def prospective(asof, made_on):
    """M3 and B1r predictions per 1% hub move for a prospective set, fitted on events ended before `made_on`."""
    d = all_firm_events()
    co = pd.concat([fit(d, h, made_on) for h in ('NVDA', 'TSM')], ignore_index=True)
    inp = pd.read_csv(os.path.join(RES, f'prospective_inputs_{asof}.csv'))
    inp['S'] = 0.01
    pr = predict(inp, co)
    pdir = os.path.join(ROOT, 'prereg', 'prospective')
    co.to_csv(os.path.join(pdir, f'coefficients_m3_{asof}.csv'), index=False)
    pr.to_csv(os.path.join(pdir, f'predictions_m3_{asof}.csv'), index=False)
    return co, pr


def replay_holdout():
    """Section 4 of design_v2.md: M3 and B1r on each holdout event, estimated only on events before it. Not a test."""
    d = all_firm_events()
    ev = pd.read_csv(os.path.join(ROOT, 'events', 'events.csv'))
    pred = pd.read_csv(os.path.join(ROOT, 'prereg', 'holdout_predictions.csv'))
    firm = pd.read_csv(os.path.join(RES, 'firm_events_holdout.csv'))[['event', 'symbol', 'car0_1']]
    out, coefs = [], []
    for _, e in ev[ev['split'] == 'holdout'].iterrows():
        co = fit(d, e['hub'], e['news_utc'])
        coefs.append(co.assign(event=e['event']))
        p = predict(pred[pred['event'] == e['event']], co).merge(firm, on=['event', 'symbol'])
        out.append(p)
    return pd.concat(out, ignore_index=True), pd.concat(coefs, ignore_index=True)
