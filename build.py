"""Build firm-event samples from prices (runs in GitHub Actions; prices are never committed).

    python build.py train          firm rows for training events, plus calendar-placebo rows
    python build.py holdout-inputs hubs' own day-0 abnormal returns and firms' pre-event gamma for holdout events
    python build.py holdout        firm rows for holdout events; refuses to run until prereg/holdout_predictions.csv exists
    python build.py seen           firm rows for the two events already analysed in QL-WP-2026-03
    python build.py revenue        Taiwan monthly revenue panel (log year-on-year growth) from MOPS

Outputs go to results/ and are committed: abnormal returns and derived growth rates, not prices.
"""
import os, sys
import numpy as np
import pandas as pd
import engine

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, 'results'); os.makedirs(OUT, exist_ok=True)
HUB = {'NVDA': ('NVDA', 'US'), 'TSM': ('TSM', 'US')}

def load():
    uni, _ = engine.load_universe(ROOT)
    rets, idx, src = engine.load_returns(ROOT, uni)
    return uni, rets, idx, engine.calendars(idx), src

def links_for(ev, links):
    l = links[links['event'] == ev['event']]
    return l[l['role'] != 'EXCL']

def run(split, placebo=False):
    uni, rets, idx, cals, src = load()
    events = pd.read_csv(os.path.join(ROOT, 'events', 'events.csv'))
    links = pd.read_csv(os.path.join(ROOT, 'links', 'coded_links.csv'))
    rows, prow = [], []
    for _, ev in events[events['split'] == split].iterrows():
        l = links_for(ev, links)
        if l.empty: print('no links', ev['event']); continue
        hs, hm = HUB[ev['hub']]
        d = engine.build_event(ev, l, uni, rets, idx, cals, hs, hm)
        if d is None or d.empty: print('skipped', ev['event']); continue
        d['hub'] = ev['hub']; d['kind'] = ev['kind']; rows.append(d)
        print(ev['event'], len(d), 'S=%.4f' % d['S'].iloc[0])
        if placebo:
            for k in engine.PLACEBO:
                p = engine.build_event(ev, l, uni, rets, idx, cals, hs, hm, offset=k, gamma=False)
                if p is not None and not p.empty:
                    prow.append(p.assign(offset=k, hub=ev['hub'])[['event', 'offset', 'hub', 'symbol', 'role', 'w', 'car0_1', 'S']])
    out = pd.concat(rows, ignore_index=True)
    out['price_source'] = out['symbol'].map(src)
    out.to_csv(os.path.join(OUT, f'firm_events_{split}.csv'), index=False)
    if prow:
        pd.concat(prow, ignore_index=True).to_csv(os.path.join(OUT, f'placebo_{split}.csv'), index=False)
    print(split, len(out), 'firm-events')

def holdout_inputs():
    """What the holdout predictions need and nothing more: each hub's own abnormal return S on day 0, and each firm's
    co-movement gamma estimated on days -250 to -30. No firm's event-window return is computed here."""
    uni, rets, idx, cals, src = load()
    events = pd.read_csv(os.path.join(ROOT, 'events', 'events.csv'))
    links = pd.read_csv(os.path.join(ROOT, 'links', 'coded_links.csv'))
    rows = []
    for _, ev in events[events['split'] == 'holdout'].iterrows():
        hs, hm = HUB[ev['hub']]
        news = pd.Timestamp(ev['news_utc']).to_pydatetime()
        hub_cal = cals[hm]; h0 = engine.day0(hub_cal, hm, news)
        hub = engine.firm_event(rets[hs], idx['^GSPC'], hub_cal, h0)
        if hub is None: print('no hub return', ev['event']); continue
        u_hub = engine.hub_residuals(rets[hs], idx['^GSPC'], hub_cal, h0)
        for _, l in links_for(ev, links).iterrows():
            s = l['symbol']
            if s not in rets: continue
            u = uni.loc[uni['symbol'] == s].iloc[0]; mkt = u['market']; cal = cals[mkt]
            i0 = engine.day0(cal, mkt, news)
            if i0 is None: continue
            g = engine.co_movement(rets[s], idx[u['index']], u_hub, cal, i0, mkt)
            rows.append({'event': ev['event'], 'hub': ev['hub'], 'symbol': s, 'market': mkt, 'role': l['role'], 'w': l['w'],
                         'gamma': g, 'S': hub['ar0'], 'hub_day0': hub['day0']})
        print(ev['event'], 'S=%.4f' % hub['ar0'])
    pd.DataFrame(rows).to_csv(os.path.join(OUT, 'holdout_inputs.csv'), index=False)
    print('holdout inputs', len(rows))

def prospective(asof):
    """Inputs for the prospective record (Section 7 of prereg/design.md): each firm's co-movement gamma over the 221 trading
    days up to `asof`, with links as of `asof`. Predictions are then made per 1% hub move, before the next results."""
    uni, rets, idx, cals, src = load()
    cut = pd.Timestamp(asof)
    cals = {m: c[c <= cut] for m, c in cals.items()}
    links = pd.read_csv(os.path.join(ROOT, 'prereg', 'prospective', f'links_{asof}.csv'))
    rows = []
    for hub, l in links[links['role'] != 'EXCL'].groupby('hub'):
        hs, hm = HUB[hub]
        hub_m = idx['^GSPC'] if hm == 'US' else idx['^TWII']
        h0 = len(cals[hm]) + 29                      # as if day 0 were 30 sessions after the last one used
        u_hub = engine.hub_residuals(rets[hs], hub_m, cals[hm], h0)
        for _, x in l.iterrows():
            s = x['symbol']
            if s not in rets: continue
            u = uni.loc[uni['symbol'] == s].iloc[0]; mkt = u['market']; cal = cals[mkt]
            g = engine.co_movement(rets[s], idx[u['index']], u_hub, cal, len(cal) + 29, mkt)
            rows.append({'asof': asof, 'event': x['event'], 'hub': hub, 'symbol': s, 'market': mkt, 'role': x['role'], 'w': x['w'],
                         'gamma': g, 'last_session_used': cal[-1].date()})
    pd.DataFrame(rows).to_csv(os.path.join(OUT, f'prospective_inputs_{asof}.csv'), index=False)
    print('prospective inputs', len(rows))

def revenue():
    m = pd.read_csv(os.path.join(ROOT, 'data', 'revenue', 'mops_sii.csv'), dtype={'code': str})
    uni = pd.read_csv(os.path.join(ROOT, 'universe.csv'))
    codes = {s.split('.')[0]: s for s in uni.loc[uni['market'] == 'TW', 'symbol']}
    m = m[m['code'].isin(codes)].copy()
    m['symbol'] = m['code'].map(codes)
    m['date'] = pd.to_datetime(m['ym'] + '-01')
    m = m.sort_values(['symbol', 'date'])
    m['log_rev'] = np.log(m['revenue_k'].where(m['revenue_k'] > 0))
    prev = m.assign(date=m['date'] + pd.DateOffset(years=1))[['symbol', 'date', 'log_rev']].rename(columns={'log_rev': 'log_rev_ly'})
    m = m.merge(prev, on=['symbol', 'date'], how='left')
    m['yoy_log'] = m['log_rev'] - m['log_rev_ly']
    m['public_from'] = (m['date'] + pd.DateOffset(months=1) + pd.DateOffset(days=10)).dt.date   # deadline is the 10th of the next month
    m[['symbol', 'ym', 'yoy_log', 'public_from']].dropna().to_csv(os.path.join(OUT, 'tw_revenue_growth.csv'), index=False)
    print('revenue rows', len(m))

if __name__ == '__main__':
    phase = sys.argv[1]
    if phase == 'train': run('train', placebo=True)
    elif phase == 'seen': run('seen')
    elif phase == 'holdout-inputs': holdout_inputs()
    elif phase == 'holdout':
        if not os.path.exists(os.path.join(ROOT, 'prereg', 'holdout_predictions.csv')):
            sys.exit('Holdout returns are computed only after prereg/holdout_predictions.csv is committed.')
        run('holdout', placebo=True)
    elif phase == 'revenue': revenue()
    elif phase == 'prospective': prospective(sys.argv[2])
    elif phase == 'anon-data':
        import runpy; runpy.run_path(os.path.join(ROOT, 'anon_data.py'), run_name='__main__')
    elif phase == 'trade':
        import trade; trade.fetch(); trade.checks()
    elif phase == 'anon-data-v2-add':
        import anon_data, pandas as _pd
        _pd.DataFrame(anon_data.tw({'tw-2330': '2330', 'tw-2356': '2356', 'tw-2379': '2379', 'tw-3034': '3034'})).to_csv(
            os.path.join(ROOT, 'results', 'anon_financials_v2_add.csv'), index=False)
    elif phase == 'anon-data-v2':
        sys.argv = ['anon_data.py', 'v2']
        import runpy; runpy.run_path(os.path.join(ROOT, 'anon_data.py'), run_name='__main__')
    elif phase == 'nowcast-panel':
        import nowcast; nowcast.panel_cmd()
