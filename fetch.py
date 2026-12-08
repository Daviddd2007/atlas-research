"""Data collection for the Atlas propagation study. Runs in GitHub Actions (needs open internet).

    python fetch.py yahoo     daily bars for every symbol in universe.csv (Yahoo chart interface, as in QL-WP-2026-03)
    python fetch.py twse      official TWSE daily closes, ex-rights reference prices and TAIEX, for Taiwan listings
    python fetch.py mops      monthly revenue of every TWSE-listed company from MOPS, 2018 onward
    python fetch.py events    NVIDIA earnings 8-Ks and TSMC quarterly-results 6-Ks from SEC EDGAR

Files already downloaded for a finished month are kept, so reruns only fetch what is new.
"""
import csv, io, json, os, re, sys, time, datetime as dt
import requests
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, 'data')
START = dt.date(2018, 1, 1)
TODAY = dt.date.today()
UA = {'User-Agent': 'Mozilla/5.0 (atlas-research; https://github.com/Daviddd2007/atlas-research)'}
SEC_UA = {'User-Agent': os.environ.get('SEC_UA') or 'atlas-research https://github.com/Daviddd2007/atlas-research', 'Accept-Encoding': 'gzip, deflate'}

def universe():
    with open(os.path.join(ROOT, 'universe.csv'), newline='') as f:
        return list(csv.DictReader(f))

def get(url, headers=UA, tries=5, pause=2.0, **kw):
    for i in range(tries):
        try:
            r = requests.get(url, headers=headers, timeout=40, **kw)
            if r.status_code == 200:
                return r
            if r.status_code in (403, 404):
                print('  ', r.status_code, url[:120]); return None
        except requests.RequestException as e:
            print('  retry', i, e.__class__.__name__)
        time.sleep(pause * (2 ** i))
    return None

def months(start=None, end=None):
    start, end = start or START, end or TODAY
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        yield y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)

# ---------- Yahoo ----------
def yahoo():
    out = os.path.join(DATA, 'prices', 'yahoo'); os.makedirs(out, exist_ok=True)
    p1, p2 = int(dt.datetime(2017, 6, 1).timestamp()), int(time.time())
    for row in universe():
        s = row['symbol']
        url = f'https://query2.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(s)}?period1={p1}&period2={p2}&interval=1d&events=div%7Csplit&includeAdjustedClose=true'
        r = get(url)
        if not r:
            print('missing', s); continue
        res = r.json()['chart']['result'][0]
        q, adj = res['indicators']['quote'][0], res['indicators'].get('adjclose', [{}])[0].get('adjclose')
        tz = res['meta'].get('gmtoffset', 0)
        rows = []
        for i, ts in enumerate(res.get('timestamp') or []):
            c = q['close'][i]
            if c is None: continue
            d = dt.datetime.utcfromtimestamp(ts + tz).date().isoformat()
            rows.append((d, c, adj[i] if adj else c, q['volume'][i]))
        pd.DataFrame(rows, columns=['date', 'close', 'adjclose', 'volume']).drop_duplicates('date', keep='last').to_csv(os.path.join(out, s.replace('^', 'IDX_') + '.csv'), index=False)
        print('yahoo', s, len(rows))
        time.sleep(0.6)

# ---------- TWSE (official) ----------
TWSE = 'https://www.twse.com.tw/rwd/zh'
def roc(s):
    """ROC calendar date, written either 113/01/02 (daily quotes) or 113年01月02日 (ex-rights table)."""
    y, m, d = (int(x) for x in re.findall(r'\d+', str(s))[:3])
    return dt.date(y + 1911, m, d).isoformat()
num = lambda s: None if s in ('', '--', '---', 'X0.00') or s is None else float(str(s).replace(',', '').replace('X', ''))

def twse():
    base = os.path.join(DATA, 'prices', 'twse'); os.makedirs(os.path.join(base, 'raw'), exist_ok=True)
    def cached(name, url, finished):
        """`finished` is the date after which the period's data is final; a copy fetched before then is fetched again."""
        path = os.path.join(base, 'raw', name)
        if os.path.exists(path):
            j = json.load(open(path))
            got = j.get('_fetched') or dt.date.fromtimestamp(os.path.getmtime(path)).isoformat()
            if finished and got > finished:
                return j
        r = get(url, pause=3)
        time.sleep(2.2)                      # TWSE blocks clients that ask more than about three times in five seconds
        j = r.json() if r else {}
        if j.get('stat') == 'OK' or j.get('data') is not None:
            j['_fetched'] = TODAY.isoformat()
            json.dump(j, open(path, 'w'))
        return j
    def month_end(y, m):
        return (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)).isoformat()
    codes = [r['symbol'].split('.')[0] for r in universe() if r['market'] == 'TW']
    for y, m in months():
        finished = month_end(y, m) if (y, m) < (TODAY.year, TODAY.month) else None
        cached(f'TAIEX_{y}{m:02d}.json', f'{TWSE}/TAIEX/MI_5MINS_HIST?date={y}{m:02d}01&response=json', finished)
        for c in codes:
            cached(f'{c}_{y}{m:02d}.json', f'{TWSE}/afterTrading/STOCK_DAY?date={y}{m:02d}01&stockNo={c}&response=json', finished)
        print('twse month', y, m)
    for y in range(START.year, TODAY.year + 1):
        cached(f'TWT49U_{y}.json', f'{TWSE}/exRight/TWT49U?startDate={y}0101&endDate={y}1231&response=json', f'{y}-12-31' if y < TODAY.year else None)
    # Assemble: daily close and return, using the ex-rights reference price on ex-dates.
    exr = {}
    for y in range(START.year, TODAY.year + 1):
        p = os.path.join(base, 'raw', f'TWT49U_{y}.json')
        if not os.path.exists(p): continue
        j = json.load(open(p)); f = j.get('fields', [])
        for r in j.get('data', []):
            d = dict(zip(f, r))
            try: exr[(d['股票代號'].strip(), roc(d['資料日期']))] = num(d['除權息參考價'])
            except Exception: pass
    print('twse ex-rights rows', len(exr))
    rows_idx = []
    for y, m in months():
        p = os.path.join(base, 'raw', f'TAIEX_{y}{m:02d}.json')
        if os.path.exists(p):
            for r in json.load(open(p)).get('data', []):
                rows_idx.append((roc(r[0]), num(r[4])))
    pd.DataFrame(rows_idx, columns=['date', 'close']).to_csv(os.path.join(base, 'TAIEX.csv'), index=False)
    for c in codes:
        rows = []
        for y, m in months():
            p = os.path.join(base, 'raw', f'{c}_{y}{m:02d}.json')
            if os.path.exists(p):
                for r in json.load(open(p)).get('data', []):
                    rows.append((roc(r[0]), num(r[6]), num(r[1])))
        df = pd.DataFrame(rows, columns=['date', 'close', 'shares']).dropna(subset=['close']).drop_duplicates('date').sort_values('date')
        prev = df['close'].shift(1)
        ref = df['date'].map(lambda d: exr.get((c, d)))
        df['ex_ref'] = ref
        df['ret'] = df['close'] / ref.where(ref.notna(), prev) - 1
        df.to_csv(os.path.join(base, f'{c}.csv'), index=False)
        print('twse', c, len(df), 'ex-dates', int(ref.notna().sum()))

# ---------- MOPS monthly revenue ----------
def mops():
    base = os.path.join(DATA, 'revenue'); os.makedirs(os.path.join(base, 'raw'), exist_ok=True)
    out = []
    for y, m in months():
        if (y, m) >= (TODAY.year, TODAY.month): break
        path = os.path.join(base, 'raw', f'sii_{y}{m:02d}.html')
        final_after = dt.date(y + (m == 12), m % 12 + 1, 15).isoformat()   # filing deadline is the 10th of the next month
        if os.path.exists(path):
            head = open(path, encoding='utf-8', errors='replace').read(200000)
            got = (re.search(r'<!-- fetched (\d{4}-\d{2}-\d{2}) -->', head) or [None, dt.date.fromtimestamp(os.path.getmtime(path)).isoformat()])[1]
            if '營業收入' not in head or got <= final_after:
                os.remove(path)                  # not the revenue table, or fetched before every company had filed
        if not os.path.exists(path):
            html = None
            for host in ('https://mopsov.twse.com.tw', 'https://mops.twse.com.tw'):
                r = get(f'{host}/nas/t21/sii/t21sc03_{y - 1911}_{m}_0.html', pause=3)
                if not r: continue
                for enc in ('utf-8', 'cp950'):
                    text = r.content.decode(enc, errors='replace')
                    if '營業收入' in text: html = text; break
                if html: break
                t = r.content[:4000].decode('utf-8', errors='replace')
                print('  not a revenue table', host, y, m, len(r.content), re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', t))[:160])
            time.sleep(1.5)
            if not html:
                print('mops missing', y, m); continue
            open(path, 'w', encoding='utf-8').write(f'<!-- fetched {TODAY.isoformat()} -->\n' + html)
        html = open(path, encoding='utf-8').read()
        n0 = len(out)
        tables = pd.read_html(io.StringIO(html))
        for t in tables:
            cols = [re.sub(r'\s+', '', ''.join(str(x) for x in c) if isinstance(c, tuple) else str(c)) for c in t.columns]
            t.columns = cols
            code = next((c for c in cols if '公司代號' in c), None)
            cur = next((c for c in cols if '當月營收' in c), None)
            if not code or not cur: continue
            name = next((c for c in cols if '公司名稱' in c), None)
            for _, r in t.iterrows():
                cd = str(r[code]).strip()
                if not re.fullmatch(r'\d{4}', cd): continue
                try: v = float(str(r[cur]).replace(',', ''))
                except ValueError: continue
                out.append((f'{y}-{m:02d}', cd, str(r[name]).strip() if name else '', v))
        if len(out) == n0:
            print('  no rows; table headers:', [list(t.columns)[:4] for t in tables[:3]])
        print('mops', y, m, len(out) - n0, 'companies')
    pd.DataFrame(out, columns=['ym', 'code', 'name', 'revenue_k']).drop_duplicates(['ym', 'code']).to_csv(os.path.join(base, 'mops_sii.csv'), index=False)

# ---------- Event dates from EDGAR ----------
def submissions(cik):
    j = get(f'https://data.sec.gov/submissions/CIK{cik:010d}.json', headers=SEC_UA).json()
    frames = [pd.DataFrame(j['filings']['recent'])]
    for f in j['filings'].get('files', []):
        r = get('https://data.sec.gov/submissions/' + f['name'], headers=SEC_UA); time.sleep(0.2)
        if r: frames.append(pd.DataFrame(r.json()))
    return pd.concat(frames, ignore_index=True)

def events():
    base = os.path.join(DATA, 'events'); os.makedirs(base, exist_ok=True)
    nv = submissions(1045810)
    nv = nv[(nv['form'] == '8-K') & nv['items'].fillna('').str.contains('2.02') & (nv['filingDate'] >= '2018-01-01')]
    nv[['filingDate', 'acceptanceDateTime', 'accessionNumber', 'primaryDocument', 'items']].sort_values('filingDate').to_csv(os.path.join(base, 'nvda_earnings_8k.csv'), index=False)
    print('nvidia earnings 8-Ks', len(nv))
    ts = submissions(1046179)
    ts = ts[(ts['form'] == '6-K') & (ts['filingDate'] >= '2018-01-01')].copy()
    ts['month'] = ts['filingDate'].str[5:7].astype(int); ts['day'] = ts['filingDate'].str[8:10].astype(int)
    cand = ts[ts['month'].isin([1, 4, 7, 10]) & ts['day'].between(8, 25)]
    old = os.path.join(ROOT, 'events', 'tsmc_results_6k.csv')
    keep = pd.read_csv(old).to_dict('records') if os.path.exists(old) else []
    done = {(r['filingDate'][:4], int(r['filingDate'][5:7])) for r in keep}
    for _, r in cand.sort_values('filingDate').iterrows():
        q = (r['filingDate'][:4], r['month'])
        if q in done: continue
        folder = f"https://www.sec.gov/Archives/edgar/data/1046179/{r['accessionNumber'].replace('-', '')}/"
        idx = get(folder + 'index.json', headers=SEC_UA); time.sleep(0.2)
        names = [x['name'] for x in (idx.json()['directory']['item'] if idx else []) if re.search(r'\.(htm|html|txt)$', x['name'], re.I) and not x['name'].endswith('-index.htm')]
        for n in sorted(names, key=lambda x: x != r['primaryDocument']):
            g = get(folder + n, headers=SEC_UA); time.sleep(0.2)
            txt = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', g.text)) if g else ''
            m = re.search(r'(TSMC|Taiwan Semiconductor)[^.]{0,80}?Reports?[^.]{0,80}?(First|Second|Third|Fourth|1Q|2Q|3Q|4Q)[^.]{0,40}?(Quarter|Q)[^.]{0,60}?(EPS|Earnings|Results)', txt, re.I)
            if m:
                keep.append({**r[['filingDate', 'acceptanceDateTime', 'accessionNumber']].to_dict(), 'document': n, 'url': folder + n, 'headline': m.group(0)[:200]})
                done.add(q); break
    pd.DataFrame(keep).drop_duplicates('accessionNumber').sort_values('filingDate').to_csv(os.path.join(base, 'tsmc_results_6k.csv'), index=False)
    print('tsmc results 6-Ks', len(keep))

if __name__ == '__main__':
    {'yahoo': yahoo, 'twse': twse, 'mops': mops, 'events': events}[sys.argv[1]]()
