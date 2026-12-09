"""U.S. customs statistics: general imports by HS code and country of origin, monthly (Census Bureau international
trade API). Public-domain data from the U.S. government.

    python trade.py fetch     results/us_imports.csv (every month from 2019-01, as published now)
    python trade.py checks    results/trade_checks.csv (imports against Taiwan companies' revenue)

The nowcast signal of amendment 1.2 (prereg/nowcast/design.md) is built from results/us_imports.csv by signal().
"""
import os
import sys
import time

import numpy as np
import pandas as pd
import requests

ROOT = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(ROOT, 'results')
API = 'https://api.census.gov/data/timeseries/intltrade/imports/hs'
HS = ['8471', '8473', '8517', '8542', '847130', '847150', '847180', '847330', '851762', '854231', '854232']
COUNTRY = {'5830': 'TW', '2010': 'MX', '5700': 'CN', '5520': 'VN', '5490': 'TH', '5570': 'MY', '5800': 'KR', '5880': 'JP', '-': 'WORLD'}
# amendment 1.2: product groups (HS codes, origins) and the firms in each
GROUPS = {
    'servers': (['847150', '847180', '847330'], ['TW', 'MX'], ['2317', '2382', '3231', '6669', '2356']),
    'ics': (['8542'], ['TW'], ['2330', '2303', '6770', '2454', '3711', '2449', '3037', '3189', '2379', '3034']),
    'notebooks': (['847130'], ['WORLD'], ['2324', '4938', '2353', '2357']),
}


def fetch(start='2019-01'):
    key = os.environ.get('CENSUS_KEY')
    rows, fetched = [], time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    for hs in HS:
        params = {'get': 'CTY_CODE,CTY_NAME,I_COMMODITY,GEN_VAL_MO,AIR_VAL_MO,VES_VAL_MO', 'I_COMMODITY': hs, 'time': f'from {start}'}
        if key:
            params['key'] = key
        for attempt in range(3):
            r = requests.get(API, params=params, timeout=120)
            if r.status_code == 200:
                break
            print(hs, 'retry', r.status_code, r.text[:200]); time.sleep(10 * (attempt + 1))
        else:
            sys.exit(f'Census API failed for {hs}')
        data = r.json()
        head, body = data[0], data[1:]
        ix = {k: head.index(k) for k in head}
        n = 0
        for b in body:
            c = COUNTRY.get(b[ix['CTY_CODE']]) or ('WORLD' if 'TOTAL FOR ALL COUNTRIES' in str(b[ix['CTY_NAME']]).upper() else None)
            if not c:
                continue
            rows.append({'month': b[ix['time']], 'hs': hs, 'country': c, 'gen_val_usd': float(b[ix['GEN_VAL_MO']] or 0),
                         'air_val_usd': float(b[ix['AIR_VAL_MO']] or 0), 'ves_val_usd': float(b[ix['VES_VAL_MO']] or 0), 'fetched_utc': fetched})
            n += 1
        print(hs, n, 'rows', flush=True)
        time.sleep(1)
    out = pd.DataFrame(rows).drop_duplicates(['month', 'hs', 'country']).sort_values(['hs', 'country', 'month']).reset_index(drop=True)
    print('countries found:', sorted(out['country'].unique()))
    path = os.path.join(RES, 'us_imports.csv')
    if os.path.exists(path):                     # rewrite only when Census changed a number, so git keeps one version per release
        old = pd.read_csv(path, dtype={'hs': str})
        cols = ['month', 'hs', 'country', 'gen_val_usd', 'air_val_usd', 'ves_val_usd']
        if old[cols].reset_index(drop=True).equals(out[cols]):
            print('no change since', old['fetched_utc'].iloc[0]); return old
    out.to_csv(path, index=False)
    print('us_imports', len(out), 'rows, latest month', out['month'].max())
    return out


def group_series(imp, group):
    hs, origins, _ = GROUPS[group]
    x = imp[imp['hs'].isin(hs) & imp['country'].isin(origins)].groupby('month')['gen_val_usd'].sum()
    x.index = pd.PeriodIndex(x.index, freq='M')
    return x.sort_index()


def signal(imp=None):
    """x_{i,m} of amendment 1.2: clipped log YoY of the firm's group imports in month m-2, keyed by (symbol, month)."""
    imp = pd.read_csv(os.path.join(RES, 'us_imports.csv'), dtype={'hs': str}) if imp is None else imp
    out = {}
    for g, (_, _, codes) in GROUPS.items():
        s = group_series(imp, g)
        s = s[s > 0]
        lg = np.log(s)
        yoy = (lg - lg.shift(12, freq='M').reindex(lg.index)).dropna().clip(-1, 1)
        for code in codes:
            for m, v in yoy.items():
                out[(f'{code}.TW', m + 2)] = float(v)
    return out


def checks():
    """Imports in each group against the summed revenue of the group's Taiwan companies (MOPS), in U.S. dollars.
    Twelve-month sums smooth shipping timing; a month is flagged when the two year-on-year growth rates differ by more
    than 25 percentage points."""
    imp = pd.read_csv(os.path.join(RES, 'us_imports.csv'), dtype={'hs': str})
    m = pd.read_csv(os.path.join(ROOT, 'data', 'revenue', 'mops_sii.csv'), dtype={'code': str})
    fx = pd.read_csv(os.path.join(RES, 'fx_daily_v2.csv'), parse_dates=['date'])
    fx['month'] = fx['date'].dt.to_period('M')
    twd = fx.groupby('month')['TWD'].mean()                      # U.S. dollars per Taiwan dollar
    rows = []
    for g, (hs, origins, codes) in GROUPS.items():
        s = group_series(imp, g)
        r = m[m['code'].isin(codes)].copy()
        r['month'] = pd.PeriodIndex(r['ym'], freq='M')
        r = r.drop_duplicates(['code', 'month'])
        full = r.groupby('month')['code'].nunique()
        rev = r.groupby('month')['revenue_k'].sum() * 1000
        rev = rev[full == full.max()]                             # months where every company reported
        rev_usd = (rev * twd.reindex(rev.index)).dropna()
        both = pd.DataFrame({'imports_usd': s, 'revenue_usd': rev_usd}).dropna()
        roll = both.rolling(12).sum().dropna()
        yoy = np.log(roll / roll.shift(12)).dropna()
        for mo in roll.index:
            row = {'group': g, 'month': str(mo), 'imports_usd_12m': roll.loc[mo, 'imports_usd'], 'revenue_usd_12m': roll.loc[mo, 'revenue_usd'],
                   'ratio': roll.loc[mo, 'imports_usd'] / roll.loc[mo, 'revenue_usd']}
            if mo in yoy.index:
                gi, gr = float(np.expm1(yoy.loc[mo, 'imports_usd'])), float(np.expm1(yoy.loc[mo, 'revenue_usd']))
                row.update({'imports_yoy': gi, 'revenue_yoy': gr, 'flag': abs(gi - gr) > 0.25})
            rows.append(row)
    out = pd.DataFrame(rows)
    out.to_csv(os.path.join(RES, 'trade_checks.csv'), index=False)
    last = out.dropna(subset=['imports_yoy']).groupby('group').tail(1)
    print(last.round(3).to_string(index=False))
    print('flagged months:', out[out['flag'] == True].groupby('group').size().to_dict())
    return out


if __name__ == '__main__':
    {'fetch': fetch, 'checks': checks}[sys.argv[1]]()
