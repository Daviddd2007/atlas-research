"""Event-study and propagation engine for the Atlas study (follow-up to QL-WP-2026-03).

Conventions follow QL-WP-2026-03, Section 5 and Appendix C:
- market model on trading days -250 to -30 relative to each firm's own day 0, with the firm's local index;
- day 0 is the first session on the firm's exchange that is still open at, or opens after, the news;
- CAR over [0, +1] is the main window;
- calendar placebo: the same statistic on pseudo-event days every fourth trading day from -220 to -40.
"""
from __future__ import annotations
import os, datetime as dt
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd

UTC = dt.timezone.utc
SESSIONS = {  # local open, local close, zone
    'US': (dt.time(9, 30), dt.time(16, 0), ZoneInfo('America/New_York')),
    'TW': (dt.time(9, 0), dt.time(13, 30), ZoneInfo('Asia/Taipei')),
    'KR': (dt.time(9, 0), dt.time(15, 30), ZoneInfo('Asia/Seoul')),
    'JP': (dt.time(9, 0), dt.time(15, 0), ZoneInfo('Asia/Tokyo')),
}
EST = (-250, -30)
PLACEBO = list(range(-220, -39, 4))


# ---------- data ----------
def load_universe(root):
    u = pd.read_csv(os.path.join(root, 'universe.csv'))
    return u[u['market'] != 'INDEX'].reset_index(drop=True), u

def _series_from_yahoo(path):
    d = pd.read_csv(path, parse_dates=['date']).dropna(subset=['adjclose']).set_index('date').sort_index()
    return d['adjclose'].pct_change().dropna()

def load_returns(root, universe):
    """Daily simple returns. Taiwan listings and TAIEX from official TWSE data; everything else from Yahoo adjusted closes."""
    data = os.path.join(root, 'data', 'prices')
    rets, src = {}, {}
    for _, r in universe.iterrows():
        s = r['symbol']
        if r['market'] == 'TW':
            p = os.path.join(data, 'twse', s.split('.')[0] + '.csv')
            if os.path.exists(p):
                d = pd.read_csv(p, parse_dates=['date']).set_index('date').sort_index()
                rets[s] = d['ret'].dropna(); src[s] = 'twse'; continue
        p = os.path.join(data, 'yahoo', s.replace('^', 'IDX_') + '.csv')
        if os.path.exists(p):
            rets[s] = _series_from_yahoo(p); src[s] = 'yahoo'
    idx = {}
    for s in ['^GSPC', '^SOX', '^KS11', '^N225', '^TWII']:
        p = os.path.join(data, 'yahoo', s.replace('^', 'IDX_') + '.csv')
        if os.path.exists(p): idx[s] = _series_from_yahoo(p)
    p = os.path.join(data, 'twse', 'TAIEX.csv')
    if os.path.exists(p):
        t = pd.read_csv(p, parse_dates=['date']).set_index('date').sort_index()['close']
        idx['^TWII'] = t.pct_change().dropna(); src['^TWII'] = 'twse'
    return rets, idx, src

def calendars(idx):
    """Trading days per market, taken from the local index."""
    return {'US': idx['^GSPC'].index, 'TW': idx['^TWII'].index, 'KR': idx['^KS11'].index, 'JP': idx['^N225'].index}


# ---------- timing ----------
def session_close_utc(market, day):
    o, c, z = SESSIONS[market]
    return dt.datetime.combine(day, c, z).astimezone(UTC)

def day0(cal, market, news_utc):
    """Position in cal of the first session still open at, or opening after, the news."""
    for i, d in enumerate(cal):
        if session_close_utc(market, d.date()) > news_utc:
            return i
    return None


# ---------- market model ----------
def market_model(y, x):
    X = np.column_stack([np.ones(len(x)), x])
    b, *_ = np.linalg.lstsq(X, y, rcond=None)
    e = y - X @ b
    return b[0], b[1], e.std(ddof=2), e

def firm_event(r, m, cal, i0, windows=((0, 1),), path=10, est=EST, min_obs=150):
    """Abnormal returns for one firm around position i0 of its own calendar."""
    if i0 is None or i0 + est[0] < 0 or i0 + max(path, max(w[1] for w in windows)) >= len(cal):
        return None
    days = cal[i0 + est[0]: i0 + est[1] + 1]
    df = pd.concat([r, m], axis=1, keys=['r', 'm']).reindex(days).dropna()
    if len(df) < min_obs:
        return None
    a, b, sd, _ = market_model(df['r'].values, df['m'].values)
    out = {'alpha': a, 'beta': b, 'sd': sd, 'n_est': len(df), 'day0': cal[i0]}
    ev = pd.concat([r, m], axis=1, keys=['r', 'm']).reindex(cal[i0: i0 + path + 1])
    ar = ev['r'] - a - b * ev['m']
    for t in range(path + 1):
        out[f'ar{t}'] = ar.iloc[t] if t < len(ar) else np.nan
    for w in windows:
        seg = ar.iloc[w[0]: w[1] + 1]
        out[f'car{w[0]}_{w[1]}'] = seg.sum() if seg.notna().all() else np.nan
    return out

def hub_residuals(r_hub, m_hub, cal, i0, est=EST):
    days = cal[i0 + est[0]: i0 + est[1] + 1]
    df = pd.concat([r_hub, m_hub], axis=1, keys=['r', 'm']).reindex(days).dropna()
    a, b, sd, e = market_model(df['r'].values, df['m'].values)
    return pd.Series(e, index=df.index)

def co_movement(r, m, u_hub, cal, i0, market, est=EST, min_obs=150):
    """gamma: loading on the hub's own residual (QL-WP-2026-03, eq. 8). Asian listings use the previous U.S. session's residual."""
    days = cal[i0 + est[0]: i0 + est[1] + 1]
    if market == 'US':
        u = u_hub.reindex(days)
    else:
        us = u_hub.index
        pos = us.searchsorted(days, side='left') - 1
        u = pd.Series([u_hub.iloc[p] if p >= 0 else np.nan for p in pos], index=days)
    df = pd.concat([r.reindex(days), m.reindex(days), u], axis=1, keys=['r', 'm', 'u']).dropna()
    if len(df) < min_obs:
        return np.nan
    X = np.column_stack([np.ones(len(df)), df['m'], df['u']])
    b, *_ = np.linalg.lstsq(X, df['r'].values, rcond=None)
    return b[2]


# ---------- building an event sample ----------
def build_event(ev, links, universe, rets, idx, cals, hub_symbol, hub_market='US', offset=0, gamma=True):
    """One row per linked or comparison firm: CAR, daily AR, gamma, and the hub's own abnormal return S."""
    news = pd.Timestamp(ev['news_utc']).to_pydatetime()
    if news.tzinfo is None: news = news.replace(tzinfo=UTC)
    hub_cal = cals[hub_market]
    h0 = day0(hub_cal, hub_market, news)
    if h0 is None: return None
    h0 += offset
    hub_m = idx['^GSPC'] if hub_market == 'US' else idx['^TWII']
    hub = firm_event(rets[hub_symbol], hub_m, hub_cal, h0)
    if hub is None: return None
    u_hub = hub_residuals(rets[hub_symbol], hub_m, hub_cal, h0) if gamma else None
    rows = []
    for _, l in links.iterrows():
        s = l['symbol']
        if s not in rets: continue
        u = universe.loc[universe['symbol'] == s].iloc[0]
        mkt, cal = u['market'], cals[u['market']]
        i0 = day0(cal, mkt, news)
        if i0 is None: continue
        i0 += offset
        res = firm_event(rets[s], idx[u['index']], cal, i0)
        if res is None: continue
        if gamma:
            res['gamma'] = co_movement(rets[s], idx[u['index']], u_hub, cal, i0, mkt)
        rows.append({'event': ev['event'], 'symbol': s, 'market': mkt, 'role': l['role'], 'w': l.get('w', np.nan), **res,
                     'S': hub['ar0'], 'S01': hub['car0_1']})
    return pd.DataFrame(rows)


# ---------- tests carried over from QL-WP-2026-03 ----------
def kolari_pynnonen(df, window='car0_1', L=2):
    """Standardised (BMP) test with the Kolari-Pynnonen cross-correlation adjustment; rbar from estimation residuals is passed in df.attrs."""
    z = df[window] / (df['sd'] * np.sqrt(L))
    n = len(z)
    zbmp = z.mean() / (z.std(ddof=1) / np.sqrt(n))
    rbar = df.attrs.get('rbar', 0.0)
    return zbmp * np.sqrt((1 - rbar) / (1 + (n - 1) * rbar))

def perm_diff(a, b, draws=20000, seed=7):
    """One-sided p for mean(a) - mean(b) being this negative under random relabelling."""
    rng = np.random.default_rng(seed)
    a, b = np.asarray(a, float), np.asarray(b, float)
    obs = a.mean() - b.mean()
    pool = np.concatenate([a, b]); na = len(a)
    hits = 0
    for _ in range(draws):
        rng.shuffle(pool)
        hits += (pool[:na].mean() - pool[na:].mean()) <= obs
    return obs, (hits + 1) / (draws + 1)

def jonckheere_share(groups):
    """Share of cross-group pairs in the predicted increasing order (groups listed from most to least exposed)."""
    tot = num = 0
    for g in range(len(groups)):
        for h in range(g + 1, len(groups)):
            a, b = np.asarray(groups[g])[:, None], np.asarray(groups[h])[None, :]
            num += (a < b).sum() + 0.5 * (a == b).sum(); tot += a.size * b.size
    return num / tot if tot else np.nan


# ---------- propagation model ----------
ROLES = ['UP1', 'UP2', 'DOWN1', 'DOWN2', 'COMP', 'WEAK']

def design(df, model):
    """Columns for B1, M1 or M2. Every network term is interacted with the hub shock S, so the model is a response per 1 unit of S."""
    S = df['S'].values
    cols = {'gamma_S': df['gamma'].fillna(0).values * S}
    if model in ('M1', 'M2'):
        for r in ROLES:
            cols[f'{r}_S'] = (df['role'] == r).astype(float).values * S
    if model == 'M2':
        w = df['w'].astype(float)
        exposed = df['role'].isin(['UP1', 'DOWN1'])
        cols['w_S'] = (w.fillna(0) / 100).values * S
        cols['wmiss_S'] = (exposed & w.isna()).astype(float).values * S
    return pd.DataFrame(cols, index=df.index)

def fit(df, model, y='car0_1'):
    """OLS with event x listing-market fixed effects (by within-cell demeaning) and standard errors clustered by event."""
    d = df.dropna(subset=[y]).copy()
    fe = d['event'] + '|' + d['market']
    X = design(d, model)
    Xd = X - X.groupby(fe).transform('mean')
    yd = d[y] - d.groupby(fe)[y].transform('mean')
    keep = Xd.columns[(Xd.abs().sum() > 0)]
    Xd = Xd[keep]
    A = Xd.values; b, *_ = np.linalg.lstsq(A, yd.values, rcond=None)
    e = yd.values - A @ b
    bread = np.linalg.pinv(A.T @ A)
    meat = np.zeros((A.shape[1], A.shape[1]))
    for _, ix in d.groupby('event').indices.items():
        g = A[ix].T @ e[ix]; meat += np.outer(g, g)
    G, n, k = d['event'].nunique(), len(d), A.shape[1]
    V = bread @ meat @ bread * (G / (G - 1)) * ((n - 1) / max(n - k - fe.nunique(), 1))
    se = np.sqrt(np.clip(np.diag(V), 0, None))
    return pd.DataFrame({'coef': b, 'se': se, 't': b / se}, index=keep), {'n': n, 'events': G}

def predict(df, model, coefs):
    X = design(df, model)
    p = X.reindex(columns=coefs.index, fill_value=0).values @ coefs['coef'].values
    return pd.Series(p, index=df.index)

def demeaned_mse(df, pred, y='car0_1'):
    """Holdout score: within-event deviations of prediction and outcome, so the unknown event mean drops out."""
    d = df.assign(pred=pred).dropna(subset=[y])
    fe = d['event'] + '|' + d['market']
    yd = d[y] - d.groupby(fe)[y].transform('mean')
    pd_ = d['pred'] - d.groupby(fe)['pred'].transform('mean')
    return float(((yd - pd_) ** 2).mean())
