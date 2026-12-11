"""Public financials for the anonymous-customer study (prereg/anon/design.md), fetched in GitHub Actions.

Writes results/anon_financials.csv (annual revenue, cost of revenue and capex from SEC XBRL, first-filed value per period;
annual revenue of Taiwan contract manufacturers summed from MOPS monthly revenue) and results/fx_daily.csv
(Bank of Canada daily rates, crossed to U.S. dollars).
"""
import os
import time
import pandas as pd
import requests

ROOT = os.path.dirname(os.path.abspath(__file__))
UA = {'User-Agent': os.environ.get('SEC_UA') or 'atlas-research https://github.com/Daviddd2007/atlas-research'}
SEC_TICKERS = {'nvidia': 'NVDA', 'amd': 'AMD', 'broadcom': 'AVGO', 'apple': 'AAPL', 'intel': 'INTC', 'marvell': 'MRVL', 'dell': 'DELL',
               'supermicro': 'SMCI', 'alphabet': 'GOOGL', 'amazon': 'AMZN', 'meta': 'META', 'microsoft': 'MSFT', 'oracle': 'ORCL',
               'micron': 'MU', 'amkor': 'AMKR', 'coreweave': 'CRWV', 'tsmc': 'TSM'}
CONCEPTS = {
    'revenue': [('us-gaap', 'Revenues'), ('us-gaap', 'RevenueFromContractWithCustomerExcludingAssessedTax'), ('us-gaap', 'SalesRevenueNet'), ('ifrs-full', 'Revenue')],
    'cost_of_revenue': [('us-gaap', 'CostOfRevenue'), ('us-gaap', 'CostOfGoodsAndServicesSold'), ('us-gaap', 'CostOfGoodsSold'), ('ifrs-full', 'CostOfSales')],
    'capex': [('us-gaap', 'PaymentsToAcquirePropertyPlantAndEquipment'), ('us-gaap', 'PaymentsToAcquireProductiveAssets'),
              ('ifrs-full', 'PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities'), ('ifrs-full', 'PurchaseOfPropertyPlantAndEquipment')],
}
TW_ODM = {'foxconn': '2317', 'qct': '2382', 'wistron': '3231', 'wiwynn': '6669'}
# version 2 (Taiwan slots): more candidates and every slot's supplier. Version 1's output files stay as they were.
SEC_TICKERS_V2 = {**SEC_TICKERS, 'hp': 'HPQ', 'cisco': 'CSCO', 'qualcomm': 'QCOM'}
TW_V2 = {**TW_ODM, 'tw-4938': '4938', 'tw-2324': '2324', 'lite-on': '2301', 'tw-3711': '3711', 'kyec': '2449', 'unimicron': '3037',
         'kinsus': '3189', 'tw-3008': '3008', 'mediatek': '2454'}


def sec(tickers=SEC_TICKERS):
    tick = requests.get('https://www.sec.gov/files/company_tickers.json', headers=UA, timeout=30).json()
    cik = {v['ticker'].upper(): int(v['cik_str']) for v in tick.values()}
    rows = []
    for cid, t in tickers.items():
        j = requests.get(f'https://data.sec.gov/api/xbrl/companyfacts/CIK{cik[t]:010d}.json', headers=UA, timeout=60).json()
        time.sleep(0.3)
        for metric, cands in CONCEPTS.items():
            got = {}
            for tax, name in cands:
                units = j.get('facts', {}).get(tax, {}).get(name, {}).get('units', {})
                for unit, facts in units.items():
                    for f in facts:
                        if not f.get('start') or f.get('form') not in ('10-K', '20-F', '10-K/A', '20-F/A'):
                            continue
                        days = (pd.Timestamp(f['end']) - pd.Timestamp(f['start'])).days
                        if not 350 <= days <= 380:
                            continue
                        k = (f['start'], f['end'])
                        if k in got and got[k]['filed'] <= f['filed']:
                            continue                       # keep the first-filed value, from the first concept that has the period
                        if k in got and got[k]['concept'] != name:
                            continue
                        got[k] = {'company_id': cid, 'metric': metric, 'value': abs(f['val']) / 1e6, 'unit': f'{unit} million',
                                  'period_start': f['start'], 'period_end': f['end'], 'filed': f['filed'], 'form': f['form'],
                                  'accession': f['accn'], 'concept': name, 'source': 'sec'}
            rows += list(got.values())
        print(cid, sum(r['company_id'] == cid for r in rows))
    return rows


def tw(codes=TW_ODM):
    m = pd.read_csv(os.path.join(ROOT, 'data', 'revenue', 'mops_sii.csv'), dtype={'code': str})
    rows = []
    for cid, code in codes.items():
        x = m[m['code'] == code].copy()
        x['year'] = x['ym'].str[:4].astype(int)
        for y, g in x.groupby('year'):
            if g['ym'].nunique() == 12:
                # months downloaded from MOPS before 2026-12 say mops; later months come from TWSE's open-data API
                src = set(g['source']) if 'source' in g else {'mops'}
                if src == {'mops'}: form, acc, source = 'MOPS monthly', f'MOPS t21sc03 {code}', 'mops'
                elif src == {'twse_openapi'}: form, acc, source = 'TWSE open data monthly', f'TWSE OpenAPI t187ap05_L {code}', 'twse_openapi'
                else: form, acc, source = 'MOPS / TWSE open data monthly', f'MOPS t21sc03 + TWSE OpenAPI t187ap05_L {code}', 'mops+twse_openapi'
                rows.append({'company_id': cid, 'metric': 'revenue', 'value': g['revenue_k'].sum() / 1000, 'unit': 'TWD million',
                             'period_start': f'{y}-01-01', 'period_end': f'{y}-12-31', 'filed': f'{y + 1}-01-10', 'form': form,
                             'accession': acc, 'concept': 'sum of monthly revenue', 'source': source})
    return rows


def fx():
    url = 'https://www.bankofcanada.ca/valet/observations/FXUSDCAD,FXKRWCAD,FXTWDCAD,FXEURCAD/json?start_date=2022-01-01'
    obs = requests.get(url, timeout=60).json()['observations']
    rows = []
    for o in obs:
        try:
            usd = float(o['FXUSDCAD']['v'])
            rows.append({'date': o['d'], 'KRW': float(o['FXKRWCAD']['v']) / usd, 'TWD': float(o['FXTWDCAD']['v']) / usd, 'EUR': float(o['FXEURCAD']['v']) / usd})
        except (KeyError, ValueError, TypeError):
            continue
    return pd.DataFrame(rows)        # U.S. dollars per unit of each currency


if __name__ == '__main__':
    import sys
    v2 = len(sys.argv) > 1 and sys.argv[1] == 'v2'
    out = pd.DataFrame(sec(SEC_TICKERS_V2 if v2 else SEC_TICKERS) + tw(TW_V2 if v2 else TW_ODM))
    out.to_csv(os.path.join(ROOT, 'results', 'anon_financials_v2.csv' if v2 else 'anon_financials.csv'), index=False)
    f = fx(); f.to_csv(os.path.join(ROOT, 'results', 'fx_daily_v2.csv' if v2 else 'fx_daily.csv'), index=False)
    print('financials', len(out), 'fx days', len(f))
