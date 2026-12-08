"""Holdout scoring (Section 6 of prereg/design.md). Run only after prereg/holdout_predictions.csv is committed
and `python build.py holdout` has written results/firm_events_holdout.csv and results/placebo_holdout.csv."""
import os
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
import engine, calibrate, predict

ROOT = os.path.dirname(os.path.abspath(__file__))


def demeaned(d, col):
    fe = d['event'] + '|' + d['market']
    return d[col] - d.groupby(fe)[col].transform('mean')


def sq_err(d, pred_col, y='car0_1'):
    return (demeaned(d, y) - demeaned(d, pred_col)) ** 2


def merge_realised(pred, firm):
    k = ['event', 'symbol']
    d = pred.merge(firm[k + ['car0_1']], on=k, how='inner')
    return d.dropna(subset=['car0_1'])


def primary(d):
    """Pooled demeaned MSE by model, and the M1 minus B1 and M2 minus M1 differences."""
    mse = {m: sq_err(d, f'pred_{m}').mean() for m in calibrate.MODELS}
    return mse, mse['M1'] - mse['B1'], mse['M2'] - mse['M1']


def by_event(d):
    out = []
    for e, g in d.groupby('event'):
        row = {'event': e, 'hub': g['hub'].iloc[0], 'n': len(g), 'S': g['S'].iloc[0]}
        for m in calibrate.MODELS:
            row[f'mse_{m}'] = sq_err(g, f'pred_{m}').mean()
        row['spearman_M1'] = spearmanr(demeaned(g, 'pred_M1'), demeaned(g, 'car0_1')).correlation if len(g) > 5 else np.nan
        out.append(row)
    return pd.DataFrame(out)


def permutation(d, coefs, draws=2000, seed=5):
    """Role labels (with their w) shuffled within event x market; p = share of draws whose M1 minus B1 is at least as low."""
    rng = np.random.default_rng(seed)
    _, real, _ = primary(d)
    fe = (d['event'] + '|' + d['market']).values
    idx = {k: np.where(fe == k)[0] for k in np.unique(fe)}
    hits = 0
    base = d.reset_index(drop=True)
    for _ in range(draws):
        perm = np.arange(len(base))
        for ix in idx.values():
            perm[ix] = rng.permutation(ix)
        p = base.copy()
        p['role'] = base['role'].values[perm]; p['w'] = base['w'].values[perm]
        p = predict.predict(p.drop(columns=[c for c in p if c.startswith('pred_')]), coefs)
        _, diff, _ = primary(p)
        hits += diff <= real
    return real, (1 + hits) / (1 + draws)


def calendar_placebo(plc, coefs):
    """The same M1 minus B1 comparison on each pseudo-event day (every fourth trading day from -220 to -40)."""
    out = []
    for k, g in plc.groupby('offset'):
        g = predict.predict(g, coefs).dropna(subset=['car0_1'])
        _, diff, _ = primary(g)
        out.append({'offset': k, 'diff_M1_B1': diff, 'n': len(g)})
    return pd.DataFrame(out)


if __name__ == '__main__':
    uni = pd.read_csv(os.path.join(ROOT, 'universe.csv'))
    coefs = pd.read_csv(os.path.join(ROOT, 'prereg', 'coefficients.csv'))
    pred = pd.read_csv(os.path.join(ROOT, 'prereg', 'holdout_predictions.csv'))
    firm = pd.read_csv(os.path.join(ROOT, 'results', 'firm_events_holdout.csv'))
    d = merge_realised(pred, firm)
    mse, d1, d2 = primary(d)
    print('pooled demeaned MSE', {m: round(v, 8) for m, v in mse.items()}, 'M1-B1', d1, 'M2-M1', d2)
    ev = by_event(d); ev.to_csv(os.path.join(ROOT, 'results', 'holdout_by_event.csv'), index=False)
    print('share of events where M1 beats B1', (ev['mse_M1'] < ev['mse_B1']).mean(), 'median Spearman', ev['spearman_M1'].median())
    real, p_perm = permutation(d, coefs)
    plc = pd.read_csv(os.path.join(ROOT, 'results', 'placebo_holdout.csv'))
    plc = plc[plc['role'] != 'EXCL'].merge(uni[['symbol', 'market']], on='symbol', how='left')
    plc = plc.merge(pred[['event', 'symbol', 'gamma']], on=['event', 'symbol'], how='left')
    cp = calendar_placebo(plc, coefs); cp.to_csv(os.path.join(ROOT, 'results', 'holdout_placebo_diffs.csv'), index=False)
    p_cal = (1 + (cp['diff_M1_B1'] <= real).sum()) / (1 + len(cp))
    pd.DataFrame([{'mse_B1': mse['B1'], 'mse_M1': mse['M1'], 'mse_M2': mse['M2'], 'M1_minus_B1': d1, 'M2_minus_M1': d2,
                   'p_permutation': p_perm, 'p_calendar': p_cal, 'events': d['event'].nunique(), 'firm_events': len(d)}]) \
        .to_csv(os.path.join(ROOT, 'results', 'holdout_score.csv'), index=False)
    print('p permutation', p_perm, 'p calendar', p_cal)
