"""Nowcasting Taiwan supply-chain monthly revenue (prereg/nowcast/design.md).

    python nowcast.py panel     results/nowcast_panel.csv: y, y_lag, r, h and hub roles per firm and month (derived values only)
    python nowcast.py predict   on the last weekday of a month: commit predictions for that month (prereg/nowcast/)
    python nowcast.py score     score every predicted month whose revenue is now public for all firms
"""
import datetime as dt
import glob
import os
import re
import sys

import numpy as np
import pandas as pd

import codelinks
import engine

ROOT = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(ROOT, 'results')
NDIR = os.path.join(ROOT, 'prereg', 'nowcast')
DUP = {'2330.TW': 'TSM', '3711.TW': 'ASX', '2303.TW': 'UMC'}      # Taiwan listings that take their U.S. listing's links
HUB_OF = {'2330.TW': 'TSM'}
LINK_ROLES = {'UP1', 'UP2', 'DOWN1', 'DOWN2'}
WINDOW = 36
FIRST = pd.Period('2019-02', 'M')
NOW = pd.Timestamp.now(tz='UTC')


def last_weekday(p):
    d = (p + 1).to_timestamp() - pd.Timedelta(days=1)
    while d.weekday() >= 5:
        d -= pd.Timedelta(days=1)
    return d.normalize()


def revenue():
    """Clipped log year-on-year growth of monthly revenue for the universe's Taiwan listings."""
    uni = pd.read_csv(os.path.join(ROOT, 'universe.csv'))
    codes = {s.split('.')[0]: s for s in uni.loc[uni['market'] == 'TW', 'symbol']}
    m = pd.read_csv(os.path.join(ROOT, 'data', 'revenue', 'mops_sii.csv'), dtype={'code': str})
    m = m[m['code'].isin(codes)].copy()
    m['symbol'] = m['code'].map(codes)
    m['month'] = pd.PeriodIndex(m['ym'], freq='M')
    m = m[m['revenue_k'] > 0].drop_duplicates(['symbol', 'month']).set_index(['symbol', 'month'])['revenue_k']
    lr = np.log(m)
    prev = lr.copy(); prev.index = pd.MultiIndex.from_tuples([(s, p + 12) for s, p in prev.index], names=['symbol', 'month'])
    y = (lr - prev.reindex(lr.index)).dropna().clip(-1, 1)
    return y


def month_return(r, month, upto):
    """Log return over the trading days of `month` up to `upto` (from the last close of the previous month)."""
    if r is None:
        return np.nan
    x = r[(r.index.to_period('M') == month) & (r.index <= upto)]
    return float(np.log1p(x).sum()) if len(x) else np.nan


def links_at(date, rel, uni, fi, nl, lg):
    ev = pd.DataFrame([{'event': f'NV-M-{date}', 'hub': 'NVDA', 'news_utc': f'{date}T23:59:00Z'},
                       {'event': f'TS-M-{date}', 'hub': 'TSM', 'news_utc': f'{date}T23:59:00Z'}])
    out = codelinks.event_links(rel, ev, uni, fi, nl, lg)
    return {(r['hub'], r['symbol']): r['role'] for _, r in out.iterrows()}


def build_panel(months, pred_dates):
    uni_all = pd.read_csv(os.path.join(ROOT, 'universe.csv'))
    uni, _ = engine.load_universe(ROOT)
    rets, idx, _ = engine.load_returns(ROOT, uni)
    rel = pd.read_csv(os.path.join(ROOT, 'links', 'relations.csv'))
    fi = pd.read_csv(os.path.join(ROOT, 'links', 'filings.csv'))
    nl = pd.read_csv(os.path.join(ROOT, 'links', 'nvidia_suppliers.csv'))
    lg = pd.read_csv(os.path.join(ROOT, 'links', 'atlas_ledger_asia.csv'))
    y = revenue()
    tw = list(uni_all.loc[uni_all['market'] == 'TW', 'symbol'])
    rows = []
    for m, pd_ in zip(months, pred_dates):
        roles = links_at(str(pd_.date()), rel, uni[uni['market'] != 'INDEX'], fi, nl, lg)
        hub_ret = {h: month_return(rets.get(h), m, pd_) - month_return(idx.get('^GSPC'), m, pd_) for h in ('NVDA', 'TSM')}
        taiex = month_return(idx.get('^TWII'), m, pd_)
        for s in tw:
            key = DUP.get(s, s)
            rn, rt = roles.get(('NVDA', key)), roles.get(('TSM', key))
            hubs = [h for h, rr in (('NVDA', rn), ('TSM', rt)) if rr in LINK_ROLES and HUB_OF.get(s) != h]
            rows.append({'symbol': s, 'month': str(m), 'pred_date': str(pd_.date()),
                         'y': y.get((s, m), np.nan), 'y_lag': y.get((s, m - 1), np.nan),
                         'r': month_return(rets.get(s), m, pd_) - taiex,
                         'h': float(np.mean([hub_ret[h] for h in hubs])) if hubs else 0.0,
                         'role_nvda': rn or '', 'role_tsm': rt or '', 'linked_hubs': ' '.join(hubs)})
    return pd.DataFrame(rows)


def augment(panel):
    """Adds y_lag2, y_lag3 (from the panel's own y) and g, the change in TSMC's revenue growth, for linked firms."""
    p = panel.copy()
    p['_m'] = pd.PeriodIndex(p['month'], freq='M')
    ys = p.set_index(['symbol', '_m'])['y']
    p['y_lag2'] = [ys.get((s, m - 2), np.nan) for s, m in zip(p['symbol'], p['_m'])]
    p['y_lag3'] = [ys.get((s, m - 3), np.nan) for s, m in zip(p['symbol'], p['_m'])]
    tsmc = ys.xs('2330.TW', level='symbol') if '2330.TW' in ys.index.get_level_values(0) else pd.Series(dtype=float)
    dg = {m: tsmc.get(m - 1, np.nan) - tsmc.get(m - 2, np.nan) for m in p['_m'].unique()}
    linked = (p['linked_hubs'].fillna('').astype(str).str.len() > 0) & (p['symbol'] != '2330.TW')
    p['g'] = np.where(linked, p['_m'].map(dg).fillna(0.0), 0.0)        # not yet public counts as no news
    if os.path.exists(os.path.join(RES, 'us_imports.csv')):            # amendment 1.2: customs signal, month m-2
        import trade
        xs = trade.signal()
        p['x'] = [xs.get((s, m), 0.0) for s, m in zip(p['symbol'], p['_m'])]
    return p.drop(columns=['_m'])


def fit(panel, month):
    """Rolling 36-month pooled OLS without intercept of y - y_lag on r (P1) and on r, h (L1)."""
    m = pd.Period(month, 'M')
    p = panel.assign(_m=pd.PeriodIndex(panel['month'], freq='M'))
    t = p[(p['_m'] >= m - WINDOW) & (p['_m'] <= m - 1)].dropna(subset=['y', 'y_lag', 'r', 'h'])
    d = (t['y'] - t['y_lag']).values
    bp = float(np.linalg.lstsq(t[['r']].values, d, rcond=None)[0][0])
    bl = np.linalg.lstsq(t[['r', 'h']].values, d, rcond=None)[0]
    out = {'month': month, 'b_P': bp, 'b_P_L1': float(bl[0]), 'b_L': float(bl[1]), 'n': len(t), 'from': str(m - WINDOW), 'to': str(m - 1)}
    if 'y_lag3' in p:                                      # amendment 1.1: A1 and L2
        a = p[(p['_m'] >= m - WINDOW) & (p['_m'] <= m - 1)].dropna(subset=['y', 'y_lag', 'y_lag2', 'y_lag3', 'g'])
        X = np.column_stack([a['y_lag'] - a['y_lag2'], a['y_lag2'] - a['y_lag3']]); da = (a['y'] - a['y_lag']).values
        ph = np.linalg.lstsq(X, da, rcond=None)[0]
        ph2 = np.linalg.lstsq(np.column_stack([X, a['g']]), da, rcond=None)[0]
        out.update({'phi1': float(ph[0]), 'phi2': float(ph[1]), 'phi1_L2': float(ph2[0]), 'phi2_L2': float(ph2[1]), 'c_L2': float(ph2[2]), 'n_A1': len(a)})
        if 'x' in a:                                       # amendment 1.2: C1
            ph3 = np.linalg.lstsq(np.column_stack([X, a['x'].fillna(0.0)]), da, rcond=None)[0]
            out.update({'phi1_C1': float(ph3[0]), 'phi2_C1': float(ph3[1]), 'gamma_C1': float(ph3[2])})
    return out


def predict_rows(rows, c):
    out = rows.copy()
    out['pred_N0'] = out['y_lag']
    out['pred_P1'] = out['y_lag'] + c['b_P'] * out['r']
    out['pred_L1'] = out['y_lag'] + c['b_P_L1'] * out['r'] + c['b_L'] * out['h']
    if 'phi1' in c and 'y_lag3' in out:
        d1, d2 = out['y_lag'] - out['y_lag2'], out['y_lag2'] - out['y_lag3']
        out['pred_N3'] = (out['y_lag'] + out['y_lag2'] + out['y_lag3']) / 3
        out['pred_A1'] = out['y_lag'] + c['phi1'] * d1 + c['phi2'] * d2
        out['pred_L2'] = out['y_lag'] + c['phi1_L2'] * d1 + c['phi2_L2'] * d2 + c['c_L2'] * out['g']
        if 'gamma_C1' in c and 'x' in out:
            out['pred_C1'] = out['y_lag'] + c['phi1_C1'] * d1 + c['phi2_C1'] * d2 + c['gamma_C1'] * out['x']
    return out


def panel_cmd():
    last = revenue().index.get_level_values('month').max()
    months = list(pd.period_range(FIRST, last, freq='M'))
    p = build_panel(months, [last_weekday(m) for m in months])
    p.to_csv(os.path.join(RES, 'nowcast_panel.csv'), index=False)
    print('panel', len(p), 'rows', p['month'].min(), 'to', p['month'].max())


def predict_cmd(force=False, dry=False):
    today = NOW.tz_localize(None).normalize()
    m = today.to_period('M')
    if not force and today != last_weekday(m):
        print('not the last weekday of the month'); return
    path = os.path.join(NDIR, f'predictions_{m}.csv')
    if os.path.exists(path) and not dry:
        print('already committed', m); return
    hist = pd.read_csv(os.path.join(RES, 'nowcast_panel.csv'))
    hist = hist[pd.PeriodIndex(hist['month'], freq='M') < m]
    cur = build_panel([m], [today])
    lagged = revenue()
    cur['y_lag'] = [lagged.get((s, m - 1), np.nan) for s in cur['symbol']]
    both = augment(pd.concat([hist, cur], ignore_index=True))
    c = fit(both, str(m))
    cur = both[both['month'] == str(m)]
    pr = predict_rows(cur.drop(columns=['y']), c).dropna(subset=['pred_N0'])
    pr['created_utc'] = NOW.strftime('%Y-%m-%dT%H:%M:%SZ')
    for k, v in c.items():
        if k != 'month': pr[f'coef_{k}'] = v
    if dry:
        print(pr[[c_ for c_ in ['symbol', 'y_lag', 'r', 'h', 'g', 'x', 'pred_N0', 'pred_A1', 'pred_L2', 'pred_C1'] if c_ in pr]].round(3).to_string(index=False)); print(c); return
    os.makedirs(NDIR, exist_ok=True)
    pr.to_csv(path, index=False)
    print('predictions for', m, len(pr), 'firms', c)


def score_cmd():
    y = revenue()
    rec_path = os.path.join(NDIR, 'record.csv')
    rec = pd.read_csv(rec_path) if os.path.exists(rec_path) else pd.DataFrame(columns=['month'])
    done = set(rec['month'].astype(str))
    new = []
    for f in sorted(glob.glob(os.path.join(NDIR, 'predictions_????-??.csv'))):
        month = re.search(r'(\d{4}-\d{2})', os.path.basename(f)).group(1)
        m = pd.Period(month, 'M')
        if month in done or NOW.tz_localize(None) < (m + 1).to_timestamp() + pd.Timedelta(days=14):
            continue
        pr = pd.read_csv(f)
        pr['y'] = [y.get((s, m), np.nan) for s in pr['symbol']]
        models = [m_ for m_ in ('N0', 'P1', 'L1', 'N3', 'A1', 'L2', 'C1') if f'pred_{m_}' in pr]
        x = pr.dropna(subset=['y'] + [f'pred_{m_}' for m_ in models])     # every model scored on the same firms
        if len(x) < 0.9 * len(pr):
            print(month, 'waiting: revenue for', len(x), 'of', len(pr), 'firms'); continue
        row = {'month': month, 'firms': len(x), 'created_utc': pr['created_utc'].iloc[0], 'scored_utc': NOW.strftime('%Y-%m-%dT%H:%M:%SZ')}
        for mdl in models:
            e = x[f'pred_{mdl}'] - x['y']
            row[f'mse_{mdl}'] = float((e ** 2).mean()); row[f'mae_{mdl}'] = float(e.abs().mean())
        x.to_csv(os.path.join(NDIR, f'score_{month}.csv'), index=False)
        new.append(row); print(month, {k: round(v, 5) if isinstance(v, float) else v for k, v in row.items()})
    if new:
        rec = pd.concat([rec, pd.DataFrame(new)], ignore_index=True)
        rec.to_csv(rec_path, index=False)


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    {'panel': panel_cmd, 'predict': lambda: predict_cmd('--force' in sys.argv, '--dry' in sys.argv), 'score': score_cmd}[cmd]()
