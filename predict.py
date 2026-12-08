"""Holdout predictions (Section 6 of prereg/design.md).

Fits B1, M1 and M2 on the training events for each hub, applies them to results/holdout_inputs.csv
(hub shocks and pre-event co-movement only; no holdout firm returns), and writes
prereg/coefficients.csv and prereg/holdout_predictions.csv. These are committed before
`python build.py holdout` computes any holdout firm return.
"""
import os
import pandas as pd
import engine, calibrate

ROOT = os.path.dirname(os.path.abspath(__file__))


def coefficients(train):
    out = []
    for hub in calibrate.HUBS:
        for m in calibrate.MODELS:
            co, info = engine.fit(train[train['hub'] == hub], m)
            out.append(co.reset_index().rename(columns={'index': 'term'}).assign(hub=hub, model=m, n=info['n'], events=info['events']))
    return pd.concat(out, ignore_index=True)[['hub', 'model', 'term', 'coef', 'se', 't', 'n', 'events']]


def predict(inputs, coefs):
    out = inputs.copy()
    for m in calibrate.MODELS:
        out[f'pred_{m}'] = float('nan')
        for hub in calibrate.HUBS:
            c = coefs[(coefs['hub'] == hub) & (coefs['model'] == m)].set_index('term')['coef']
            sel = out['hub'] == hub
            X = engine.design(out[sel], m).reindex(columns=c.index, fill_value=0.0)
            out.loc[sel, f'pred_{m}'] = X.values @ c.values
    return out


def prospective(asof):
    """Coefficients refit on training and holdout events; predicted CAR[0,+1] for a 1% hub abnormal return."""
    allf = pd.concat([calibrate.load('train'), calibrate.load('holdout')], ignore_index=True)
    co = coefficients(allf)
    inp = pd.read_csv(os.path.join(ROOT, 'results', f'prospective_inputs_{asof}.csv'))
    inp['S'] = 0.01
    pr = predict(inp, co)
    d = os.path.join(ROOT, 'prereg', 'prospective')
    co.to_csv(os.path.join(d, f'coefficients_{asof}.csv'), index=False)
    pr.to_csv(os.path.join(d, f'predictions_{asof}.csv'), index=False)
    return co, pr


if __name__ == '__main__' and len(os.sys.argv) > 2 and os.sys.argv[1] == 'prospective':
    prospective(os.sys.argv[2]); raise SystemExit

if __name__ == '__main__':
    train = calibrate.load('train')
    inp = pd.read_csv(os.path.join(ROOT, 'results', 'holdout_inputs.csv'))
    inp = inp[inp['role'] != 'EXCL']
    co = coefficients(train)
    co.to_csv(os.path.join(ROOT, 'prereg', 'coefficients.csv'), index=False)
    pr = predict(inp, co)
    pr.to_csv(os.path.join(ROOT, 'prereg', 'holdout_predictions.csv'), index=False)
    print(co[co['model'] == 'M1'].round(4).to_string(index=False))
    print('predictions', len(pr), 'firm-events,', pr['event'].nunique(), 'events')
