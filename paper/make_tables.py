"""Write the LaTeX tables of QL-WP-2026-04 from the committed result files, so that no number is typed by hand."""
import os
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = lambda f: pd.read_csv(os.path.join(ROOT, 'results', f))
OUT = os.path.join(ROOT, 'paper', 'tables'); os.makedirs(OUT, exist_ok=True)
HUBN = {'NVDA': 'NVIDIA', 'TSM': 'TSMC'}
TERM = {'gamma_S': r'Co-movement ($\lambda$)', 'UP1_S': 'UP1', 'UP2_S': 'UP2', 'DOWN1_S': 'DOWN1', 'DOWN2_S': 'DOWN2',
        'COMP_S': 'COMP', 'WEAK_S': 'WEAK', 'w_S': r'Share $w$', 'wmiss_S': r'Share missing'}


def f(x, d=2):
    return '' if pd.isna(x) else (f'{x:.{d}f}'.replace('-', '$-$'))


def write(name, body):
    open(os.path.join(OUT, name), 'w').write(body)


# Table 1: sample
ev = pd.read_csv(os.path.join(ROOT, 'events', 'events.csv'))
rows = []
for split, fe in [('train', R('firm_events_train.csv')), ('holdout', R('firm_events_holdout.csv')), ('seen', R('firm_events_seen.csv'))]:
    for hub in ['NVDA', 'TSM']:
        e = ev[(ev['split'] == split) & (ev['hub'] == hub)]
        if e.empty: continue
        x = fe[fe['hub'] == hub]
        S = x.drop_duplicates('event')['S']
        rows.append([{'train': 'Training', 'holdout': 'Holdout', 'seen': 'Seen'}[split], HUBN[hub],
                     str(int((e['kind'] == 'results').sum())), str(int((e['kind'] == 'unscheduled').sum())),
                     f"{len(x):,}", str(x['symbol'].nunique()), f(100 * S.abs().median(), 1), f(100 * S.abs().max(), 1),
                     f"{e['news_utc'].min()[:7]} to {e['news_utc'].max()[:7]}"])
body = '\n'.join(' & '.join(r) + r' \\' for r in rows)
write('tab_sample.tex', body + '\n')

# Table 2: training coefficients
ct = R('train_coefficients.csv')
lines = []
for term in ['gamma_S', 'UP1_S', 'UP2_S', 'DOWN1_S', 'DOWN2_S', 'COMP_S', 'WEAK_S', 'w_S', 'wmiss_S']:
    cells = []
    for hub in ['NVDA', 'TSM']:
        for m in ['B1', 'M1', 'M2']:
            r = ct[(ct['hub'] == hub) & (ct['model'] == m) & (ct['term'] == term)]
            cells.append(f(r['coef'].iloc[0]) if len(r) else '')
    se = []
    for hub in ['NVDA', 'TSM']:
        for m in ['B1', 'M1', 'M2']:
            r = ct[(ct['hub'] == hub) & (ct['model'] == m) & (ct['term'] == term)]
            se.append(f"({f(r['se'].iloc[0])})" if len(r) else '')
    lines.append(TERM[term] + ' & ' + ' & '.join(cells) + r' \\')
    lines.append(' & ' + ' & '.join(se) + r' \\[2pt]')
nn = []
for hub in ['NVDA', 'TSM']:
    for m in ['B1', 'M1', 'M2']:
        r = ct[(ct['hub'] == hub) & (ct['model'] == m)].iloc[0]
        nn.append(f"{int(r['n']):,}")
lines.append(r'\midrule Firm-events & ' + ' & '.join(nn) + r' \\')
ev_n = [str(int(ct[(ct['hub'] == h)]['events'].iloc[0])) for h in ['NVDA', 'TSM'] for _ in range(3)]
lines.append('Events & ' + ' & '.join(ev_n) + r' \\')
write('tab_coef.tex', '\n'.join(lines) + '\n')

# Table 3: distance and speed
dist = R('train_distance.csv'); pl = R('train_placebo_M1.csv'); arr = R('train_speed_arrival.csv')
lines = []
for _, r in dist.iterrows():
    lines.append(f"{HUBN[r['hub']]} & {r['ratio'].replace('/', ' / ')} & {f(r['estimate'])} & [{f(r['q05'])}, {f(r['q95'])}] \\\\")
write('tab_distance.tex', '\n'.join(lines) + '\n')
cum = R('train_speed_cumulative.csv')
lines = []
for hub, region, term in [('NVDA', 'US', 'UP1_S'), ('NVDA', 'ASIA', 'UP1_S'), ('NVDA', 'US', 'UP2_S'), ('TSM', 'US', 'UP1_S'), ('TSM', 'US', 'UP2_S')]:
    g = cum[(cum.hub == hub) & (cum.region == region) & (cum.term == term)].set_index('day')
    a = arr[(arr.hub == hub) & (arr.region == region) & (arr.term == term)].iloc[0]
    cell = lambda t: f"{f(g.loc[t, 'coef'])} ({f(g.loc[t, 'se'])})"
    lines.append(f"{HUBN[hub]} & {term[:-2]} & {'U.S.' if region == 'US' else 'Asia'} & {cell(0)} & {cell(1)} & {cell(5)} & {cell(10)} & "
                 f"{int(a['day_50'])} & {int(a['day_90'])} \\\\")
write('tab_speed.tex', '\n'.join(lines) + '\n')

# Table 4: holdout
hs = R('holdout_score.csv').iloc[0]; be = R('holdout_by_event.csv')
pred = pd.read_csv(os.path.join(ROOT, 'prereg', 'holdout_predictions.csv'))
firm = R('firm_events_holdout.csv')
d = pred.merge(firm[['event', 'symbol', 'car0_1']], on=['event', 'symbol'])
def mse(x, col):
    fe = x['event'] + '|' + x['market']
    a = x['car0_1'] - x.groupby(fe)['car0_1'].transform('mean'); b = x[col] - x.groupby(fe)[col].transform('mean')
    return ((a - b) ** 2).mean() * 1e4
lines = []
for lab, x, e in [('Both hubs', d, be), ('NVIDIA only', d[d.hub == 'NVDA'], be[be.hub == 'NVDA']), ('TSMC only', d[d.hub == 'TSM'], be[be.hub == 'TSM'])]:
    m = {k: mse(x, f'pred_{k}') for k in ['B1', 'M1', 'M2']}
    lines.append(f"{lab} & {x['event'].nunique()} & {len(x):,} & {f(m['B1'], 3)} & {f(m['M1'], 3)} & {f(m['M2'], 3)} & "
                 f"{f(100 * (m['M1'] / m['B1'] - 1), 2)} & {int((e['mse_M1'] < e['mse_B1']).sum())} of {len(e)} & {f(e['spearman_M1'].median())} \\\\")
write('tab_holdout.tex', '\n'.join(lines) + '\n')
write('holdout_p.tex', f"\\newcommand{{\\pperm}}{{{hs['p_permutation']:.2f}}}\\newcommand{{\\pcal}}{{{hs['p_calendar']:.2f}}}\n")

# Table A2: per-event holdout
be = be.merge(ev[['event', 'news_utc']], on='event').sort_values('news_utc')
lines = []
for _, r in be.iterrows():
    lab = f"{HUBN[r['hub']]} {'earthquake' if r['event'].startswith('TS-U') else 'results'}"
    lines.append(f"{r['news_utc'][:10]} & {lab} & {int(r['n'])} & {f(100 * r['S'], 2)} & {f(1e4 * r['mse_B1'], 2)} & {f(1e4 * r['mse_M1'], 2)} & "
                 f"{f(1e4 * (r['mse_M1'] - r['mse_B1']), 2)} & {f(r['spearman_M1'])} \\\\")
write('tab_holdout_events.tex', '\n'.join(lines) + '\n')

# Table 5: train vs holdout coefficients
hv = R('holdout_vs_train_M1.csv')
lines = []
for hub in ['NVDA', 'TSM']:
    for term in ['gamma_S', 'UP1_S', 'UP2_S', 'DOWN1_S', 'DOWN2_S', 'COMP_S', 'WEAK_S']:
        r = hv[(hv.hub == hub) & (hv.term == term)]
        if r.empty: continue
        r = r.iloc[0]
        lines.append(f"{HUBN[hub]} & {TERM[term]} & {f(r['coef_train'])} ({f(r['se_train'])}) & {f(r['coef_holdout'])} ({f(r['se_holdout'])}) \\\\")
write('tab_drift.tex', '\n'.join(lines) + '\n')

# Table 6: revenue
rc = R('train_revenue_response.csv')
lines = []
for (hub, term), g in rc.groupby(['hub', 'term']):
    g = g.set_index('k')
    lines.append(f"{HUBN[hub]} & {term[:-2]} & " + ' & '.join(f(g.loc[k, 'coef']) for k in range(1, 7)) +
                 f" & {int(g['events'].iloc[0])} & {int(g['firms_in_role'].iloc[0])} \\\\")
    lines.append(" & & " + ' & '.join(f"({f(g.loc[k, 'se'])})" for k in range(1, 7)) + " & & \\\\[2pt]")
write('tab_revenue.tex', '\n'.join(lines) + '\n')
print('tables written:', sorted(os.listdir(OUT)))
