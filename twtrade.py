"""Taiwan's customs trade statistics by country and commodity, monthly, from the Ministry of Finance statistics database
(財政部統計資料庫, web02.mof.gov.tw): imports (進口, query i9204) and exports (出口, query i9203) for the countries and
commodity groups below, in thousand US dollars, as the Ministry publishes them (about a week after each month ends).

    python twtrade.py fetch [--since YYYY-MM]    write results/tw_trade.csv (default since 2024-01)

Taiwan's imports of integrated circuits and memory from South Korea mirror Korea's chip exports to Taiwan; Taiwan's
exports of computers and parts to the United States mirror the U.S. imports in results/us_imports.csv.
"""
import csv, os, re, sys, time

import requests

ROOT = os.path.dirname(os.path.abspath(__file__))
BASE = 'https://web02.mof.gov.tw/njswww/'
UA = {'User-Agent': 'Mozilla/5.0 (Quantica Labs research; +https://atlas.quanlab.ca)'}
FLOWS = {'import': 'i9204', 'export': 'i9203'}
COUNTRIES = {'全球': 'WORLD', '中國大陸': 'CN', '香港': 'HK', '日本': 'JP', '南韓': 'KR', '泰國': 'TH', '馬來西亞': 'MY', '菲律賓': 'PH',
             '新加坡': 'SG', '越南': 'VN', '印度': 'IN', '美國': 'US', '墨西哥': 'MX', '德國': 'DE', '荷蘭': 'NL', '歐盟': 'EU'}
ITEMS = {'總計': 'total', '自動資料處理機及其附屬單元': 'adp_machines', '手提電腦': 'laptops', '電腦之零附件': 'computer_parts',
         '半導體設備': 'semiconductor_equipment', '生產半導體等機械': 'semiconductor_machines', '手機': 'mobile_phones',
         '交換器及路由器': 'switches_routers', '手機及網通產品之零件': 'phone_network_parts', '儲存媒體': 'storage_media',
         '電子零組件(不含積體電路)': 'electronic_components_ex_ic', '印刷電路': 'printed_circuits', '積體電路': 'integrated_circuits',
         '記憶體': 'memory', 'DRAM': 'dram'}
FIELDS = ['flow', 'country', 'country_zh', 'item', 'item_zh', 'period', 'usd_thousand', 'query']
FORM = BASE + 'WebMain.aspx?sys=210&kind=21&type=1&funid='   # where each query can be run by hand


def label(s):
    s = re.sub(r'\s+', '', s or '')
    s = re.sub(r'\(全選\)$', '', s)
    return re.sub(r'\(註\d\)$', '', s)


def get(url):
    for attempt in range(3):
        try:
            r = requests.get(url, headers=UA, timeout=60)
            if r.status_code == 200:
                r.encoding = 'utf-8'
                return r.text
        except requests.RequestException:
            pass
        time.sleep(5 * (attempt + 1))
    return None


def form(funid):
    """The query form: positions of the country and commodity boxes (the result address names them by position), and
    the latest month on offer."""
    from bs4 import BeautifulSoup
    html = get(f'{BASE}WebMain.aspx?sys=210&kind=21&type=1&funid={funid}')
    if html is None:
        raise SystemExit(f'form {funid} not reachable')
    soup = BeautifulSoup(html, 'html.parser')
    # the boxes are drawn by script: lcheckhtml="<input name=fldchk ... value='...'>"; ltree[lcnt]=insertTree(lattr,ltree[..],"南韓",...)
    boxes = {'fldchk': {}, 'codchk0': {}}
    for m in re.finditer(r'lcheckhtml="<input name=(fldchk|codchk0) type=checkbox[^"]*";\s*ltree\[lcnt\]=insertTree\([^,]+,[^,]+,"([^"]*)"', html):
        boxes[m.group(1)].setdefault(label(m.group(2)), len(boxes[m.group(1)]))
    def pos(name):
        if boxes[name]:
            return boxes[name]
        return {label(i.parent.get_text(' ')): n for n, i in enumerate(soup.select(f'input[name={name}]'))}
    # the month list is drawn by script; the submit code carries the range on offer: openUrl(220,21,'1','i9204','9000','11511',...)
    m = re.search(r"openUrl\(\s*\d+\s*,\s*\d+\s*,\s*'\d+'\s*,\s*'" + funid + r"'\s*,\s*'(\d+)'\s*,\s*'(\d{5})'", html)
    latest = m.group(2) if m else None
    if not latest:
        ymt = soup.select_one('select[name=ymt]')
        latest = next((o['value'] for o in ymt.select('option') if re.fullmatch(r'\d{5}', o.get('value', ''))), None) if ymt else None
    return pos('fldchk'), pos('codchk0'), latest


def runs(idx):
    """Positions as the database writes a selection: start,length pairs of consecutive runs."""
    idx, out, i = sorted(idx), '', 0
    while i < len(idx):
        j = i
        while j + 1 < len(idx) and idx[j + 1] == idx[j] + 1:
            j += 1
        out += f'{idx[i]},{j - i + 1},'
        i = j + 1
    return out


def table(html):
    """Rows of (period YYYY-MM, commodity label, value) from a result page; values in thousand US dollars."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, 'html.parser')
    t = soup.select_one('table.tblcls') or (soup.select('table') or [None])[-1]
    if t is None:
        return []
    heads = {th.get('id'): label(th.get_text(' ')) for th in t.select('th[id]')}
    out = []
    for tr in t.select('tr'):
        th = tr.select_one('th.stycode') or tr.select_one('th[scope=row]')
        m = re.match(r'(\d{2,3})年\s*(\d{1,2})月', (th.get_text(' ') if th else '').strip())
        if not m:
            continue
        period = f'{int(m.group(1)) + 1911}-{int(m.group(2)):02d}'
        for td in tr.select('td'):
            name = heads.get(td.get('headers', [''])[0] if isinstance(td.get('headers'), list) else td.get('headers'))
            v = td.get_text(' ').strip().replace(',', '')
            if name and re.fullmatch(r'-?\d+(\.\d+)?', v):
                out.append((period, name, float(v)))
    return out


def fetch(since='2024-01', out_csv=None):
    out_csv = out_csv or os.path.join(ROOT, 'results', 'tw_trade.csv')
    y, m = map(int, since.split('-'))
    ymf = f'{y - 1911}{m:02d}'
    rows = []
    for flow, funid in FLOWS.items():
        countries, items, latest = form(funid)
        if not latest:
            raise SystemExit(f'no months on offer for {funid}')
        sel = {items[k]: k for k in ITEMS if k in items}
        missing = [k for k in COUNTRIES if k not in countries]
        if missing:
            print(funid, 'countries not on the form:', missing, file=sys.stderr)
        for zh, code in COUNTRIES.items():
            if zh not in countries:
                continue
            q = (f'webMain.aspx?sys=220&ym={ymf}&ymt={latest}&kind=21&type=1&funid={funid}&cycle=1&outmode=0&compmode=00&outkind=1'
                 f'&fld{countries[zh]}=1&codspc0={runs(sel)}')
            html = get(BASE + q)
            time.sleep(1.5)
            if html is None:
                print('query failed', flow, zh, file=sys.stderr)
                continue
            got = table(html)
            if not got:
                print('no rows', flow, zh, file=sys.stderr)
            for period, name, v in got:
                rows.append({'flow': flow, 'country': code, 'country_zh': zh, 'item': ITEMS.get(name, ''), 'item_zh': name, 'period': period,
                             'usd_thousand': int(v) if v == int(v) else v, 'query': funid})
        print(flow, 'latest', latest, len(rows), 'rows so far')
    rows.sort(key=lambda r: (r['flow'], r['country'], r['item'], r['period']))
    os.makedirs(os.path.dirname(out_csv), exist_ok=True)
    with open(out_csv, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(len(rows), 'rows ->', out_csv)
    return rows


if __name__ == '__main__':
    args = sys.argv[1:]
    if not args or args[0] != 'fetch':
        print(__doc__)
        sys.exit(1)
    fetch(args[args.index('--since') + 1] if '--since' in args else '2024-01')
