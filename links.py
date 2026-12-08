"""Extract every sentence that names a hub or a first-tier supplier from the annual reports (10-K, 20-F, 40-F)
filed since 2018 by the SEC filers in universe.csv, plus NVIDIA's and TSMC's own reports.
The sentences are public-domain SEC text; they are committed so the link coding can be checked and redone.

    python links.py        writes links/snippets.csv
"""
import csv, os, re, time, html
import requests
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
SEC_UA = {'User-Agent': os.environ.get('SEC_UA') or 'atlas-research https://github.com/Daviddd2007/atlas-research', 'Accept-Encoding': 'gzip, deflate'}
SINCE = '2018-01-01'
TERMS = {
    'NVIDIA': r'\bNVIDIA\b|\bNvidia\b',
    'TSMC': r'\bTSMC\b|Taiwan Semiconductor Manufacturing',
    'Samsung': r'\bSamsung\b',
    'SK hynix': r'\bSK ?[Hh]ynix\b|\bHynix\b',
    'Micron': r'\bMicron\b',
    'Hon Hai': r'\bHon Hai\b|\bFoxconn\b',
    'Wistron': r'\bWistron\b',
    'Fabrinet': r'\bFabrinet\b',
    'Intel': r'\bIntel\b',
    'Apple': r'\bApple\b',
    'Amkor': r'\bAmkor\b',
    'ASE': r'\bASE\b|Advanced Semiconductor Engineering|Siliconware|\bSPIL\b',
    'Flex': r'\bFlex Ltd\b|\bFlextronics\b',
    'Jabil': r'\bJabil\b',
    'King Yuan': r'King Yuan|\bKYEC\b',
    'Ibiden': r'\bIbiden\b',
    'Kinsus': r'\bKinsus\b',
    'Unimicron': r'\bUnimicron\b',
    'Advantest': r'\bAdvantest\b',
    'Chroma': r'\bChroma ATE\b',
    'Quanta': r'Quanta Computer',
    'Wiwynn': r'\bWiwynn\b',
    'Applied Materials': r'Applied Materials',
    'Lam Research': r'\bLam Research\b',
    'KLA': r'\bKLA\b|KLA-Tencor',
}
CONTEXT = re.compile(r'supplier|supply|vendor|foundr|manufactur|assembl|packag|test|substrate|customer|revenue|net sales|sales to|purchase|competit|compet|licens|partner|co-engineer|collaborat', re.I)

def get(url, tries=4):
    for i in range(tries):
        try:
            r = requests.get(url, headers=SEC_UA, timeout=60)
            if r.status_code == 200: return r
            if r.status_code in (403, 404): print('  ', r.status_code, url); return None
        except requests.RequestException: pass
        time.sleep(2 * 2 ** i)
    return None

def text_of(raw):
    raw = re.sub(r'(?is)<(script|style|ix:header)[^>]*>.*?</\1>', ' ', raw)
    raw = re.sub(r'(?i)<br\s*/?>|</(p|div|tr|li|h\d)>', '\n', raw)
    return re.sub(r'[ \t\xa0]+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', raw)))

ABBR = re.compile(r'\b(Co|Ltd|Inc|Corp|Corporation|Ltda|L\.P|N\.V|S\.A|plc|No|Nos|approx|e\.g|i\.e|U\.S|Mr|Ms|Dr|St|vs|Jr)\.', re.I)

def sentences(txt):
    """Sentences, without splitting at company-name abbreviations such as Co., Ltd. or Inc."""
    for para in re.split(r'\n\s*\n|\n', txt):
        para = para.strip()
        if len(para) < 40: continue
        prot = ABBR.sub(lambda m: m.group(0).replace('.', '\u2024'), para)
        for s in re.split(r'(?<=[.;])\s+(?=[A-Z(“"])', prot):
            s = s.replace('\u2024', '.').strip()
            if 40 <= len(s) <= 2500: yield s

def main():
    tick = get('https://www.sec.gov/files/company_tickers.json').json()
    cik_of = {v['ticker'].upper(): int(v['cik_str']) for v in tick.values()}
    uni = pd.read_csv(os.path.join(ROOT, 'universe.csv'))
    firms = [(s, cik_of[s]) for s in uni.loc[uni['market'] == 'US', 'symbol'] if s in cik_of]
    print('SEC filers', len(firms), 'missing', sorted(set(uni.loc[uni['market'] == 'US', 'symbol']) - {f[0] for f in firms}))
    os.makedirs(os.path.join(ROOT, 'links'), exist_ok=True)
    out, filings = [], []
    sp, fp = os.path.join(ROOT, 'links', 'snippets.csv'), os.path.join(ROOT, 'links', 'filings.csv')
    seen = set()
    if os.path.exists(sp) and os.path.exists(fp):          # incremental: keep what earlier runs extracted
        out = pd.read_csv(sp).to_dict('records'); filings = pd.read_csv(fp).to_dict('records')
        seen = {f['accession'] for f in filings}
    for sym, cik in firms:
        j = get(f'https://data.sec.gov/submissions/CIK{cik:010d}.json').json()
        frames = [pd.DataFrame(j['filings']['recent'])]
        for f in j['filings'].get('files', []):
            r = get('https://data.sec.gov/submissions/' + f['name'])
            if r: frames.append(pd.DataFrame(r.json()))
        fl = pd.concat(frames, ignore_index=True)
        fl = fl[fl['form'].isin(['10-K', '20-F', '40-F', '10-K/A', '20-F/A']) & (fl['filingDate'] >= SINCE)]
        for _, f in fl.iterrows():
            if f['accessionNumber'] in seen: continue
            filings.append({'symbol': sym, 'cik': cik, 'form': f['form'], 'filed': f['filingDate'], 'accession': f['accessionNumber']})
            url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{f['accessionNumber'].replace('-', '')}/{f['primaryDocument']}"
            r = get(url); time.sleep(0.25)
            if not r: continue
            n = 0
            for s in sentences(text_of(r.text)):
                hits = [k for k, p in TERMS.items() if re.search(p, s)]
                if not hits: continue
                own = sym in ('NVDA', 'TSM')
                if not CONTEXT.search(s) and not own and not re.search(r'\d\s?%|percent', s): continue   # keep customer-table rows such as 'TSMC 11% 12% 12%'
                out.append({'symbol': sym, 'cik': cik, 'form': f['form'], 'filed': f['filingDate'], 'period': f.get('reportDate', ''),
                            'accession': f['accessionNumber'], 'url': url, 'terms': ';'.join(hits), 'sentence': s})
                n += 1
            print(sym, f['form'], f['filingDate'], n)
    pd.DataFrame(out).drop_duplicates(['accession', 'sentence']).to_csv(os.path.join(ROOT, 'links', 'snippets.csv'), index=False, quoting=csv.QUOTE_MINIMAL)
    pd.DataFrame(filings).drop_duplicates('accession').to_csv(os.path.join(ROOT, 'links', 'filings.csv'), index=False)
    print('sentences', len(out), 'filings', len(filings))

if __name__ == '__main__':
    main()
