"""Taiwan annual reports (股東會年報): find each Taiwan company's report on the TWSE document server, and keep the pages
that list major customers and suppliers (最近二年度主要進銷貨客戶名單).

    python twannual.py fetch      download the latest reports and extract the relevant pages to data/tw_annual_text/
    python twannual.py parse      turn those pages into anon/tw_major_counterparties.csv (shares only, no amounts)

PDFs stay in data/ (not committed). Only the derived table is committed.
"""
import csv, glob, io, json, os, re, sys, time

import requests

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, 'data', 'tw_annual')
TEXT = os.path.join(ROOT, 'data', 'tw_annual_text')
DOC = 'https://doc.twse.com.tw/server-java/t57sb01'
UA = {'User-Agent': 'Mozilla/5.0 (Quantica Labs research; +https://atlas.quanlab.ca)', 'Referer': 'https://doc.twse.com.tw/'}
KEYS = ['進銷貨客戶名單', '主要銷貨客戶', '主要進貨廠商', '主要進貨供應商', '百分之十以上之客戶', '百分之十以上之供應商', '占進貨總額百分之十', '占銷貨總額百分之十', '銷貨客戶名單', '進貨廠商名單', '進貨供應商名單']


def codes():
    with open(os.path.join(ROOT, 'universe.csv')) as f:
        return [r['symbol'].split('.')[0] for r in csv.DictReader(f) if r['market'] == 'TW']


def get(url, **params):
    for attempt in range(3):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=60)
            if r.status_code == 200 and '查詢過於頻繁' not in r.text[:2000]:
                return r
            print('  retry', r.status_code, len(r.content), flush=True)
        except requests.RequestException as e:
            print('  retry', e, flush=True)
        time.sleep(8 * (attempt + 1))
    return None


def decode(r):
    for enc in ('utf-8', 'big5', 'cp950'):
        try:
            return r.content.decode(enc)
        except UnicodeDecodeError:
            pass
    return r.content.decode('cp950', errors='replace')


def find_reports(code):
    """Annual-report PDF names listed for the code, newest first. The listing is per ROC year of the report's data."""
    names = set()
    this = time.gmtime().tm_year - 1911
    for roc in (this - 1, this - 2):
        r = get(DOC, step=1, colorchange=1, co_id=code, year=roc, mtype='F')
        time.sleep(3)
        if r is None:
            print(f'{code} {roc}: no listing', flush=True)
            continue
        html = decode(r)
        found = re.findall(r'(\d{4}_' + code + r'_\d{8}F04\.pdf)', html)
        print(f'{code} {roc}: listing {len(html)} chars, F04 files {sorted(set(found))}', flush=True)
        if not found:
            print('  sample:', re.sub(r'\s+', ' ', html)[:400], flush=True)
        names.update(found)
    return sorted(names, reverse=True)


def download(code, name):
    path = os.path.join(DATA, name)
    if os.path.exists(path) and os.path.getsize(path) > 10000:
        return path
    r = get(DOC, step=9, kind='F', co_id=code, filename=name)
    time.sleep(3)
    if r is None:
        return None
    html = decode(r)
    m = re.search(r"href=['\"]?(/pdf/[^'\" >]+\.pdf)", html, re.I)
    if not m:
        print(f'  {name}: no pdf link; sample {re.sub(chr(10), " ", html)[:300]}', flush=True)
        return None
    pdf = get('https://doc.twse.com.tw' + m.group(1))
    time.sleep(3)
    if pdf is None or pdf.content[:4] != b'%PDF':
        print(f'  {name}: download failed', flush=True)
        return None
    os.makedirs(DATA, exist_ok=True)
    with open(path, 'wb') as f:
        f.write(pdf.content)
    print(f'  {name}: {len(pdf.content) // 1024} KB', flush=True)
    return path


def extract(path):
    """Pages that carry the major customer/supplier lists: their text and the tables pdfplumber finds on them.
    pypdf finds the pages quickly; pdfplumber reads only those. Table-of-contents pages are skipped."""
    import pdfplumber
    from pypdf import PdfReader
    reader = PdfReader(path)
    hits = []
    for i, page in enumerate(reader.pages):
        try:
            flat = re.sub(r'\s+', '', page.extract_text() or '')
        except Exception:
            continue
        if any(k in flat for k in KEYS) and '目錄' not in flat[:200] and not re.search(r'[.．…]{6,}', flat):
            hits.append(i)
    if not hits:                                      # some reports only extract cleanly with pdfminer
        with pdfplumber.open(path) as pdf:
            for i, page in enumerate(pdf.pages):
                flat = re.sub(r'\s+', '', page.extract_text() or '')
                if any(k in flat for k in KEYS) and '目錄' not in flat[:200] and not re.search(r'[.．…]{6,}', flat):
                    hits.append(i)
    want = sorted({j for i in hits[:4] for j in (i, i + 1)})
    out = []
    with pdfplumber.open(path) as pdf:
        for j in want:
            if j >= len(pdf.pages):
                continue
            p = pdf.pages[j]
            out.append({'page': j + 1, 'hit': j in hits, 'text': p.extract_text() or '', 'tables': p.extract_tables()})
    return out


def fetch():
    os.makedirs(TEXT, exist_ok=True)
    summary = []
    for code in codes():
        reports = find_reports(code)[:2]
        for name in reports:
            path = download(code, name)
            if not path:
                summary.append((code, name, 'no pdf'))
                continue
            try:
                pages = extract(path)
            except Exception as e:
                summary.append((code, name, f'extract failed {e}'))
                continue
            fy = name[:4]
            with open(os.path.join(TEXT, f'{code}_{fy}.json'), 'w') as f:
                json.dump({'code': code, 'file': name, 'fiscal_year': fy, 'pages': pages}, f, ensure_ascii=False)
            summary.append((code, name, f'{len(pages)} pages'))
        if not reports:
            summary.append((code, '-', 'no report listed'))
    print('\nsummary')
    for s in summary:
        print(' ', *s)


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'fetch'
    if cmd == 'fetch':
        fetch()
    else:
        sys.exit('unknown command ' + cmd)
