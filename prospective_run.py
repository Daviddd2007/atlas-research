"""Prospective record (prereg/design.md Section 7; prereg/design_v2.md Section 3), run daily by GitHub Actions.

1. Finds NVIDIA and TSMC results releases on EDGAR that are newer than the first prediction set.
2. Scores each one, once ten sessions after its day 0 are in the price data, against the latest set committed
   before its news time (sets.csv gives each set's creation time).
3. Makes a new set after any release that came after the latest set, so that a committed set always precedes the next one.
"""
import datetime as dt
import glob
import os
import re
import sys

import numpy as np
import pandas as pd

import build, codelinks, engine, m3, predict

ROOT = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(ROOT, 'results')
PDIR = os.path.join(ROOT, 'prereg', 'prospective')
EVENTS = os.path.join(ROOT, 'events', 'events.csv')
MODELS = ['B1', 'M1', 'M2', 'B1r', 'M3']
NOW = pd.Timestamp.now(tz='UTC')


def detected():
    """Results releases found on EDGAR (written by `python fetch.py events`)."""
    rows = []
    nv = pd.read_csv(os.path.join(ROOT, 'events', 'nvda_earnings_8k.csv'))
    for _, r in nv.iterrows():
        rows.append({'event': f"NV-R-{r['filingDate']}", 'hub': 'NVDA', 'kind': 'results', 'news_utc': r['acceptanceDateTime'][:19] + 'Z',
                     'label': f"NVIDIA results 8-K {r['filingDate']}", 'source': r['accessionNumber']})
    ts = pd.read_csv(os.path.join(ROOT, 'events', 'tsmc_results_6k.csv'))
    for _, r in ts.iterrows():
        q = re.search(r'(First|Second|Third|Fourth)', str(r['headline']), re.I)
        rows.append({'event': f"TS-R-{r['filingDate']}", 'hub': 'TSM', 'kind': 'results', 'news_utc': f"{r['filingDate']}T06:00:00Z",
                     'label': f"TSMC results ({q.group(1).title() if q else ''} Quarter EPS) {r['filingDate']}", 'source': r['accessionNumber']})
    return pd.DataFrame(rows).sort_values('news_utc')


def sets():
    s = pd.read_csv(os.path.join(PDIR, 'sets.csv'))
    s['created'] = pd.to_datetime(s['created_utc'], utc=True)
    return s.sort_values('created')


def ready(ev, cals):
    """True once every market has ten sessions after its own day 0."""
    news = pd.Timestamp(ev['news_utc']).to_pydatetime()
    for mkt, cal in cals.items():
        i0 = engine.day0(cal, mkt, news)
        if i0 is None or i0 + 10 >= len(cal):
            return False
    return True


def demeaned(x, col):
    fe = x['event'] + '|' + x['market']
    return x[col] - x.groupby(fe)[col].transform('mean')


def score(ev, asof, data):
    uni, rets, idx, cals, src = data
    links = pd.read_csv(os.path.join(PDIR, f'links_{asof}.csv'))
    l = links[(links['hub'] == ev['hub']) & (links['role'] != 'EXCL')].assign(event=ev['event'])
    hs, hm = build.HUB[ev['hub']]
    d = engine.build_event(ev, l, uni, rets, idx, cals, hs, hm)
    d['hub'] = ev['hub']; d['kind'] = ev['kind']; d['price_source'] = d['symbol'].map(src); d['prediction_set'] = asof
    d.to_csv(os.path.join(RES, f"firm_events_prospective_{ev['event']}.csv"), index=False)
    S = float(d['S'].iloc[0])
    p = pd.read_csv(os.path.join(PDIR, f'predictions_{asof}.csv'))
    p3 = pd.read_csv(os.path.join(PDIR, f'predictions_m3_{asof}.csv'))[['hub', 'symbol', 'pred_B1r', 'pred_M3']]
    p = p[p['hub'] == ev['hub']].merge(p3, on=['hub', 'symbol'], how='left')
    x = p.drop(columns=['event']).merge(d[['symbol', 'car0_1']], on='symbol').dropna(subset=['car0_1'])
    x['event'] = ev['event']
    for m in MODELS:
        x[f'pred_{m}'] = x[f'pred_{m}'] * S / 0.01            # sets hold predictions for a +1% hub move
    x.to_csv(os.path.join(PDIR, f"score_{ev['event']}.csv"), index=False)
    row = {'event': ev['event'], 'hub': ev['hub'], 'news_utc': ev['news_utc'], 'prediction_set': asof, 'S': S, 'firm_events': len(x),
           'scored_utc': NOW.strftime('%Y-%m-%dT%H:%M:%SZ')}
    y = demeaned(x, 'car0_1')
    for m in MODELS:
        row[f'mse_{m}'] = float(((y - demeaned(x, f'pred_{m}')) ** 2).mean())
    for m in ('M1', 'M3'):
        row[f'spearman_{m}'] = float(demeaned(x, f'pred_{m}').rank().corr(y.rank()))   # Spearman as Pearson on ranks
    return row, d


def summary(rec):
    """Pooled record so far, weighting every firm-event equally, as in the holdout."""
    out = {'events': len(rec), 'firm_events': int(rec['firm_events'].sum())}
    w = rec['firm_events'] / rec['firm_events'].sum()
    for m in MODELS:
        out[f'mse_{m}'] = float((rec[f'mse_{m}'] * w).sum())
    out['M1_beats_B1'] = int((rec['mse_M1'] < rec['mse_B1']).sum())
    out['M3_beats_B1r'] = int((rec['mse_M3'] < rec['mse_B1r']).sum())
    return out


def write_readme(rec):
    path = os.path.join(PDIR, 'README.md')
    text = open(path).read()
    lines = ['<!-- record:start -->', '| Event | Set | S (%) | Firms | MSE B1 | MSE M1 | MSE B1r | MSE M3 | M1 < B1 | M3 < B1r |', '|---|---|---|---|---|---|---|---|---|---|']
    for _, r in rec.iterrows():
        lines.append(f"| {r['event']} | {r['prediction_set']} | {100 * r['S']:.2f} | {int(r['firm_events'])} | {1e4 * r['mse_B1']:.2f} | {1e4 * r['mse_M1']:.2f} | "
                     f"{1e4 * r['mse_B1r']:.2f} | {1e4 * r['mse_M3']:.2f} | {'yes' if r['mse_M1'] < r['mse_B1'] else 'no'} | {'yes' if r['mse_M3'] < r['mse_B1r'] else 'no'} |")
    if len(rec):
        s = summary(rec)
        lines.append(f"| **Pooled, {s['events']} events** | | | {s['firm_events']} | {1e4 * s['mse_B1']:.2f} | {1e4 * s['mse_M1']:.2f} | {1e4 * s['mse_B1r']:.2f} | "
                     f"{1e4 * s['mse_M3']:.2f} | {s['M1_beats_B1']} of {s['events']} | {s['M3_beats_B1r']} of {s['events']} |")
    lines.append('<!-- record:end -->')
    block = '\n'.join(lines)
    text = re.sub(r'<!-- record:start -->.*<!-- record:end -->', block, text, flags=re.S) if '<!-- record:start -->' in text else text.rstrip() + '\n\n## Record\n\nMSE in squared percentage points, demeaned within event × market.\n\n' + block + '\n'
    open(path, 'w').write(text)


def new_set(asof):
    codelinks.prospective_links(asof)
    build.prospective(asof)
    predict.prospective(asof)
    m3.prospective(asof, NOW.strftime('%Y-%m-%d'))
    s = pd.read_csv(os.path.join(PDIR, 'sets.csv'))
    s = pd.concat([s, pd.DataFrame([{'asof': asof, 'created_utc': NOW.strftime('%Y-%m-%dT%H:%M:%SZ'), 'note': 'made by prospective.yml'}])])
    s.to_csv(os.path.join(PDIR, 'sets.csv'), index=False)


def main():
    st = sets()
    ev = pd.read_csv(EVENTS)
    det = detected()
    first = st['created'].min()
    new = det[~det['event'].isin(ev['event']) & (pd.to_datetime(det['news_utc'], utc=True) > first)]
    rec_path = os.path.join(PDIR, 'record.csv')
    rec = pd.read_csv(rec_path) if os.path.exists(rec_path) else pd.DataFrame()
    data = build.load()
    log = []
    for _, e in new.iterrows():
        before = st[st['created'] < pd.Timestamp(e['news_utc'])]
        if before.empty:
            log.append(f"{e['event']}: no set committed before it"); continue
        if not ready(e, data[3]):
            log.append(f"{e['event']}: waiting for ten sessions of prices"); continue
        asof = before.iloc[-1]['asof']
        row, _ = score(e, asof, data)
        rec = pd.concat([rec, pd.DataFrame([row])], ignore_index=True)
        ev = pd.concat([ev, pd.DataFrame([{**e[['event', 'hub', 'kind', 'news_utc', 'label', 'source']].to_dict(), 'split': 'prospective'}])], ignore_index=True)
        log.append(f"{e['event']}: scored against set {asof}; MSE M1 {1e4 * row['mse_M1']:.2f} vs B1 {1e4 * row['mse_B1']:.2f}; "
                   f"M3 {1e4 * row['mse_M3']:.2f} vs B1r {1e4 * row['mse_B1r']:.2f}")
    if len(rec):
        rec.to_csv(rec_path, index=False)
        ev.to_csv(EVENTS, index=False)
        pd.DataFrame([summary(rec)]).to_csv(os.path.join(PDIR, 'record_summary.csv'), index=False)
        write_readme(rec)
    # a release after the latest set's creation: make the next set from the last complete session
    latest = st['created'].max()
    since = det[(pd.to_datetime(det['news_utc'], utc=True) > latest) & (pd.to_datetime(det['news_utc'], utc=True) < NOW)]
    if len(since):
        cal = data[3]['US']
        asof = str(cal[cal < NOW.tz_localize(None).normalize()][-1].date())
        if asof not in set(st['asof']):
            new_set(asof)
            log.append(f'new prediction set {asof} after {", ".join(since["event"])}')
    print('\n'.join(log) or 'nothing new')
    open(os.path.join(ROOT, 'prospective_log.txt'), 'w').write('\n'.join(log) + '\n')


def selftest():
    """Runs the scoring path on the last holdout event against the first set, writing only to a temporary folder."""
    global PDIR, RES
    import shutil, tempfile
    tmp = tempfile.mkdtemp(); shutil.copytree(PDIR, os.path.join(tmp, 'p')); os.makedirs(os.path.join(tmp, 'r'))
    real_res = RES; PDIR, RES = os.path.join(tmp, 'p'), os.path.join(tmp, 'r')
    e = pd.read_csv(EVENTS).set_index('event').loc['NV-R-2026-11-17']
    e = pd.Series({**e.to_dict(), 'event': 'NV-R-2026-11-17'})
    data = build.load()
    print('ready:', ready(e, data[3]))
    row, d = score(e, '2026-12-07', data)
    print({k: (round(v * 1e4, 3) if k.startswith('mse') else v) for k, v in row.items()})
    rec = pd.DataFrame([row]); write_readme(rec); print(open(os.path.join(PDIR, 'README.md')).read()[-900:])
    print('summary', summary(rec))


if __name__ == '__main__':
    selftest() if len(sys.argv) > 1 and sys.argv[1] == 'selftest' else main()
