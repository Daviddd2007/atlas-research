"""Retrospective test of the revenue nowcast (prereg/nowcast/design.md, Section 4)."""
import os
import numpy as np
import pandas as pd
from scipy import stats
import nowcast

ROOT = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(ROOT, 'results')
MONTHS = [str(p) for p in pd.period_range('2024-01', '2026-10', freq='M')]


def retro(panel):
    rows, coefs = [], []
    for m in MONTHS:
        c = nowcast.fit(panel, m)
        cur = panel[panel['month'] == m].dropna(subset=['y', 'y_lag', 'r', 'h'])
        rows.append(nowcast.predict_rows(cur, c)); coefs.append(c)
    return pd.concat(rows, ignore_index=True), pd.DataFrame(coefs)


def nw_t(d, lags=3):
    """t-statistic of the mean of d with Newey-West standard errors."""
    d = np.asarray(d, float); n = len(d); e = d - d.mean()
    s = (e @ e) / n
    for k in range(1, lags + 1):
        s += 2 * (1 - k / (lags + 1)) * (e[k:] @ e[:-k]) / n
    return d.mean() / np.sqrt(s / n), n


def test(pred, a, b):
    """One-sided test that model a has lower squared error than model b, on monthly mean loss differences."""
    pred = pred.assign(la=(pred[f'pred_{a}'] - pred['y']) ** 2, lb=(pred[f'pred_{b}'] - pred['y']) ** 2)
    d = pred.groupby('month').apply(lambda g: (g['la'] - g['lb']).mean())
    t, n = nw_t(d.values)
    return {'a': a, 'b': b, 'mse_a': pred['la'].mean(), 'mse_b': pred['lb'].mean(), 'months': n, 'months_a_better': int((d < 0).sum()),
            't': t, 'p_one_sided': float(stats.t.cdf(t, df=n - 1))}


def holm(ps):
    order = np.argsort(ps); m = len(ps); adj = np.empty(m); run = 0
    for k, i in enumerate(order):
        run = max(run, (m - k) * ps[i]); adj[i] = min(1.0, run)
    return adj
