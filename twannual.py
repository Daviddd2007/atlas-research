"""Taiwan annual reports (股東會年報): find each Taiwan company's report on the TWSE document server, and keep the pages
that list major customers and suppliers (最近二年度主要進銷貨客戶名單).

    python twannual.py local      read reports downloaded by hand into data/tw_annual/ and extract the relevant pages to
                                  data/tw_annual_text/ (annual reports YYYY_CODE_YYYYMMDDF04.pdf) and data/tw_fin_text/
                                  (annual financial statements YYYY04_CODE_AI1.pdf)
    python twannual.py parse      turn those pages into anon/tw_major_counterparties.csv (shares only, no amounts)
    python twannual.py fetch      download the reports from doc.twse.com.tw: off unless TWSE_DOC_CONSENT=granted

The TWSE document server is part of MOPS (公開資訊觀測站), whose terms do not allow automated downloads without TWSE's
consent. Until TWSE agrees in writing, the reports are downloaded by hand from the MOPS site and read with `local`;
`fetch` and `fin` refuse to run.

PDFs and the extracted pages are kept by the Atlas private pipeline, never in this repository; only the derived
shares (no amounts) are committed here. TW_ANNUAL_DIR and TW_ANNUAL_TEXT_DIR override where they are written.
"""
import csv, glob, io, json, os, re, sys, time

import requests

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get('TW_ANNUAL_DIR') or os.path.join(ROOT, 'data', 'tw_annual')
TEXT = os.environ.get('TW_ANNUAL_TEXT_DIR') or os.path.join(ROOT, 'data', 'tw_annual_text')
DOC = 'https://doc.twse.com.tw/server-java/t57sb01'
UA = {'User-Agent': 'Mozilla/5.0 (Quantica Labs research; +https://atlas.quanlab.ca)', 'Referer': 'https://doc.twse.com.tw/'}
KEYS = ['進銷貨客戶名單', '主要銷貨客戶', '主要進貨廠商', '主要進貨供應商', '銷貨客戶名單', '進貨廠商名單', '進貨供應商名單', '主要客戶名單', '主要供應商名單']
KEY_RE = re.compile(r'[占佔](全年度)?(進|銷)貨(總額|淨額)(百分之十|10%|10％)以上|百分之十以上之(客戶|供應商|廠商)|主要(進|銷)貨(客戶|廠商|供應商)')


def consented():
    """True only once TWSE has agreed in writing to automated downloads; set TWSE_DOC_CONSENT=granted then, not before."""
    if os.environ.get('TWSE_DOC_CONSENT') == 'granted':
        return True
    print("doc.twse.com.tw is part of MOPS, whose terms do not allow automated downloads without TWSE's consent.\n"
          f"Download the reports by hand into {DATA} and run `python twannual.py local` instead.", flush=True)
    return False


def is_hit(flat):
    return (any(k in flat for k in KEYS) or KEY_RE.search(flat)) and '目錄' not in flat[:200] and not re.search(r'[.．…]{6,}', flat)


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
    this = time.gmtime().tm_year - 1911              # the listing year is the year the report was filed
    for roc in (this, this - 1):
        r = get(DOC, step=1, colorchange=1, co_id=code, year=roc, mtype='F')
        time.sleep(3)
        if r is None:
            print(f'{code} {roc}: no listing', flush=True)
            continue
        html = decode(r)
        found = re.findall(r'(\d{4}_' + code + r'_\d{8}F04\.pdf)', html)
        print(f'{code} {roc}: listing {len(html)} chars, F04 files {sorted(set(found))}; all files {sorted(set(re.findall(r"\d{4}_" + code + r"_\d{8}[A-Z]\d{2}\.pdf", html)))}', flush=True)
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
        if is_hit(flat):
            hits.append(i)
    if not hits:                                      # some reports only extract cleanly with pdfminer
        with pdfplumber.open(path) as pdf:
            for i, page in enumerate(pdf.pages):
                flat = re.sub(r'\s+', '', page.extract_text() or '')
                if is_hit(flat):
                    hits.append(i)
    if not hits:                                      # say why, so the keywords can be fixed
        cjk = sum(1 for p in reader.pages[:40] if re.search(r'[\u4e00-\u9fff]{20,}', p.extract_text() or ''))
        frag = [k for k in ('進貨', '銷貨', '客戶', '百分之十', '10%') if any(k in (p.extract_text() or '') for p in reader.pages)]
        print(f'  no list page: {len(reader.pages)} pages, {cjk}/40 with Chinese text, fragments {frag}', flush=True)
    want = sorted({j for i in hits[:4] for j in (i, i + 1)})
    out = []
    with pdfplumber.open(path) as pdf:
        for j in want:
            if j >= len(pdf.pages):
                continue
            p = pdf.pages[j].dedupe_chars()           # some reports draw bold text twice ("A公公司司")
            out.append({'page': j + 1, 'hit': j in hits, 'text': p.extract_text() or '', 'tables': p.extract_tables()})
    return out


def fetch():
    if not consented():
        return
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


# ---------- financial reports: the 主要客戶資訊 note ----------
# Where the annual report has no readable list, the consolidated financial statements for the fourth quarter (the
# annual statements, file suffix AI1) carry the same information in the segment note on major customers.
FIN_TEXT = os.environ.get('TW_FIN_TEXT_DIR') or os.path.join(ROOT, 'data', 'tw_fin_text')
NOTE_RE = re.compile(r'主要客戶資訊|主要客戶之資訊|重要客戶資訊|單一客戶|來自單一外部客戶|佔.{0,6}營業收入.{0,6}10%以上之客戶|主要客戶')


def find_fin(code, roc):
    r = get(DOC, step=1, colorchange=1, co_id=code, year=roc, mtype='A')
    time.sleep(3)
    if r is None:
        return []
    html = decode(r)
    allf = sorted(set(re.findall(r'(\d{6}_' + code + r'_[A-Z]{2}\d\.pdf)', html)))
    print(f'{code} {roc}: financial files {allf}', flush=True)
    return [f for f in allf if f.endswith('_AI1.pdf') and f[4:6] == '04']


def extract_fin(path):
    import pdfplumber
    from pypdf import PdfReader
    reader = PdfReader(path)
    hits = [i for i, p in enumerate(reader.pages) if NOTE_RE.search(re.sub(r'\s+', '', p.extract_text() or '')) and '目錄' not in re.sub(r'\s+', '', p.extract_text() or '')[:200]]
    out = []
    with pdfplumber.open(path) as pdf:
        for j in sorted({j for i in hits[-4:] for j in (i, i + 1)}):        # the note sits near the end of the notes
            if j < len(pdf.pages):
                p = pdf.pages[j].dedupe_chars()
                out.append({'page': j + 1, 'hit': j in hits, 'text': p.extract_text() or '', 'tables': p.extract_tables()})
    return out


def fin(codes_arg):
    if not consented():
        return
    os.makedirs(FIN_TEXT, exist_ok=True)
    this = time.gmtime().tm_year - 1911
    for code in codes_arg:
        for roc in (this - 1,):                       # statements for the last full year (民國114年 = 2025)
            for name in find_fin(code, roc):
                path = os.path.join(DATA, name)
                if not (os.path.exists(path) and os.path.getsize(path) > 10000):
                    r = get(DOC, step=9, kind='A', co_id=code, filename=name)
                    time.sleep(3)
                    m = re.search(r"href=['\"]?(/pdf/[^'\" >]+\.pdf)", decode(r), re.I) if r is not None else None
                    pdf = get('https://doc.twse.com.tw' + m.group(1)) if m else None
                    time.sleep(3)
                    if pdf is None or pdf.content[:4] != b'%PDF':
                        print(f'  {name}: download failed', flush=True); continue
                    os.makedirs(DATA, exist_ok=True)
                    open(path, 'wb').write(pdf.content)
                pages = extract_fin(path)
                print(f'  {name}: {len(pages)} pages kept', flush=True)
                json.dump({'code': code, 'file': name, 'fiscal_year': str(roc + 1911), 'pages': pages},
                          open(os.path.join(FIN_TEXT, f'{code}_{roc + 1911}.json'), 'w'), ensure_ascii=False)


def local():
    """Reports downloaded by hand into DATA: annual reports (YYYY_CODE_YYYYMMDDF04.pdf) and annual financial statements
    (YYYY04_CODE_AI1.pdf), named as the MOPS site names them. Writes the same page files as fetch and fin did."""
    os.makedirs(TEXT, exist_ok=True); os.makedirs(FIN_TEXT, exist_ok=True)
    done = 0
    for path in sorted(glob.glob(os.path.join(DATA, '*.pdf')) + glob.glob(os.path.join(DATA, '*.PDF'))):
        name = os.path.basename(path)
        a = re.fullmatch(r'(\d{4})_(\d{4,6})_\d{8}F04\.pdf', name, re.I)
        f = re.fullmatch(r'(\d{4})04_(\d{4,6})_AI1\.pdf', name, re.I)
        if not (a or f):
            print('  skipped, name not recognised:', name, flush=True); continue
        try:
            pages = extract(path) if a else extract_fin(path)
        except Exception as e:
            print('  extract failed', name, e, flush=True); continue
        year, code = (a or f)[1], (a or f)[2]
        with open(os.path.join(TEXT if a else FIN_TEXT, f'{code}_{year}.json'), 'w') as fh:
            json.dump({'code': code, 'file': name, 'fiscal_year': year, 'pages': pages}, fh, ensure_ascii=False)
        done += 1
        print(f'  {name}: {len(pages)} pages kept', flush=True)
    print('reports read:', done, flush=True)


def parse_note(text):
    """Rows of the major-customer note: a label, then one amount (and maybe a share) per year column.
    A heading such as 地區別及主要客戶資訊 can introduce the geographic table first, so each heading is tried in turn and the
    first one whose rows look like customers is kept."""
    for m in re.finditer(r'主要客戶資訊|重要客戶資訊|主要客戶之資訊', text):
        rows = note_rows(text[m.start():])
        if rows and any(r['anonymous'] or '客戶' in r['label'] for r in rows):
            return rows
    return []


def note_rows(text):
    lines, periods, out = text.split('\n'), None, []
    for line in lines[1:400]:
        flat = clean(line)
        ys = re.findall(r'(\d{3})(?:年度|\.12\.31|年)', flat)
        if periods is None and len(ys) >= 2:
            periods = [int(y) + 1911 for y in ys]
            continue
        if periods is None:
            continue
        amts = re.findall(r'\$?\s*\(?(\d{1,3}(?:,\d{3})+)\)?', line)
        lab = re.match(r'^\s*([^\d$\s][^$]*?)\s*\$?\s*\d', line)
        if not amts or not lab:
            if out and re.match(r'^\s*\$', line):     # the total line closes the table
                break
            continue
        label = clean(lab.group(1))
        if len(amts) != len(periods) or SKIP.match(label) or len(label) > 12:
            continue
        pcts = re.findall(r'(\d{1,3}(?:\.\d+)?)\s*[%％]', line)
        for k, yr in enumerate(periods):
            out.append({'side': 'customer', 'period_kind': 'FY', 'year': yr, 'rank': None, 'label': label, 'anonymous': bool(ANON.match(label)),
                        'share_pct': float(pcts[k]) if len(pcts) == len(periods) else '', 'amount': amts[k].replace(',', ''), 'relation': ''})
    for yr in {r['year'] for r in out}:
        for i, r in enumerate([r for r in out if r['year'] == yr]):
            r['rank'] = i + 1
    return out


def parse_fin(text_dir=None, full_out=None, public_out=None):
    text_dir = text_dir or FIN_TEXT
    rows = []
    for f in sorted(glob.glob(os.path.join(text_dir, '*.json'))):
        d = json.load(open(f))
        got = []
        for p in d['pages']:
            got = parse_note(p['text']) or got
            if got:
                break
        none = any(re.search(r'無.{0,20}單一客戶|無其他來自單一客戶|未達.{0,10}10%', clean(p['text'])) for p in d['pages'])
        rows += [{'code': d['code'], 'report': d['file'], 'report_fy': d['fiscal_year'], 'source': 'financial statements', **r} for r in got]
        print(d['code'], d['file'], len(got), 'none>10%' if none and not got else '')
    cols = ['code', 'report', 'report_fy', 'source', 'side', 'period_kind', 'year', 'rank', 'label', 'anonymous', 'share_pct', 'amount', 'relation']
    if full_out:
        with open(full_out, 'w', newline='') as fh:
            w = csv.DictWriter(fh, fieldnames=cols); w.writeheader(); w.writerows(rows)
    if public_out:
        with open(public_out, 'w', newline='') as fh:
            w = csv.DictWriter(fh, fieldnames=[c for c in cols if c != 'amount'], extrasaction='ignore'); w.writeheader(); w.writerows(rows)
    return rows


# ---------- parse ----------

SKIP = re.compile(r'^(其他|其它|他|合計|總計|淨額|小計|營業收入|-)$|^(銷貨|進貨)|成本$|淨額$|利額$|總額$')
ANON = re.compile(r'^([A-Za-z]{1,3}|[甲乙丙丁戊己庚辛壬癸子丑寅卯辰巳午未申酉戌亥]{1,2}|\d{3,8}|[A-Za-z甲乙丙丁戊己庚辛壬癸]{1,2}\s*(公司|客戶|廠商|供應商|集團)|(公司|客戶|廠商|供應商|Customer|Supplier|Company)\s*[A-Za-z甲乙丙丁戊己庚辛壬癸\d]{1,3}|[A-Za-z]{1,2}\d{0,2}\s*(公司|客戶|廠商|集團))$', re.I)
clean = lambda x: re.sub(r'\s+', '', str(x or ''))


def year_of(label):
    """'113年' -> ('FY', 2024); '115年度截至第一季止' -> ('Q1', 2026); None if not a year."""
    t = clean(label)
    m = re.search(r'(\d{3})年', t)
    if not m:
        return None
    y = int(m.group(1)) + 1911
    return ('YTD', y) if re.search(r'截至|季', t) else ('FY', y)


def parse_table(tab, context):
    """Rows of one 主要進銷貨 table. Header: a row of year labels over groups of columns, then a row naming the columns."""
    rows = [[clean(c) for c in r] for r in tab if r]
    hdr = next((i for i, r in enumerate(rows) if sum('名稱' in c for c in r) >= 1 and any('比率' in c or '%' in c for c in r)), None)
    if hdr is None:
        return []
    cols = rows[hdr]
    starts = [j for j, c in enumerate(cols) if '名稱' in c]
    years = None
    for i in range(hdr - 1, -1, -1):             # the year row is above the column row (cells may be merged)
        ys = [(j, year_of(c)) for j, c in enumerate(rows[i]) if year_of(c)]
        if ys:
            years = ys
            break
    if not years:
        return []
    head_text = ''.join(cols) + context
    side = 'customer' if '銷貨' in ''.join(cols) else 'supplier' if '進貨' in ''.join(cols) else ('customer' if '銷貨' in context[-200:] else 'supplier' if '進貨' in context[-200:] else None)
    out = []
    ordered = [y for _, y in sorted(years)]
    if len(ordered) != len(starts):                  # merged header cells: take the year line printed above the table
        for line in context.split('\n'):
            ys = [year_of(m.group(0)) for m in re.finditer(r'\d{3}\s*年(度)?(截至[^\s]*)?', line)]
            if len(ys) == len(starts) and not re.search(r'\d{1,3},\d{3}', line):
                ordered = ys
    for g, st in enumerate(starts):
        end = starts[g + 1] if g + 1 < len(starts) else len(cols)
        # one year label per column group, left to right; fall back to the nearest label when cells are merged oddly
        yr = ordered[g] if len(ordered) == len(starts) else min(years, key=lambda y: abs(y[0] - st) if y[0] <= st + 1 else 99)[1]
        pct_col = next((j for j in range(st, end) if '比率' in cols[j] or '%' in cols[j]), None)
        amt_col = next((j for j in range(st, end) if '金額' in cols[j]), None)
        if pct_col is None:
            continue
        rank = 0
        for r in rows[hdr + 1:]:
            if len(r) <= pct_col:
                continue
            name = re.sub(r'^非關係人|[（(]註\s*\d*[)）]$', '', r[st])
            pct = re.sub(r'[%％〔〕()]', '', r[pct_col])
            if not name or SKIP.match(name) or not re.fullmatch(r'\d+(\.\d+)?', pct):
                continue
            rank += 1
            amt = re.sub(r'[,，]', '', r[amt_col]) if amt_col is not None and amt_col < len(r) else ''
            out.append({'side': side, 'period_kind': yr[0], 'year': yr[1], 'rank': rank, 'label': name, 'anonymous': bool(ANON.match(name)),
                        'share_pct': float(pct), 'amount': amt if re.fullmatch(r'-?\d+', amt or '') else '', 'relation': r[end - 1] if end - 1 < len(r) and end - 1 not in (st, pct_col, amt_col) else ''})
    return out


GROUP = re.compile(r'(?P<name>[^\s\d][^\s]*?(?:\s[A-Za-z][^\s]*?)*)\s+(?P<amt>-?\d{1,3}(?:,\d{3})+|-?\d{4,})\s+(?P<pct>\d{1,3}(?:\.\d+)?)\s*[%％]?(?=\s|$)')


def parse_text(text):
    """Fallback for pages whose table pdfplumber cannot see: sections by 銷貨/進貨 headings, periods from the year line,
    and rows of (name, amount, share) groups, one group per period."""
    out, side, periods = [], None, []
    for line in text.split('\n'):
        flat = clean(line)
        if re.search(r'(銷貨客戶|銷貨總額|主要銷貨|銷貨資料)', flat) and not re.search(r'\d{1,3},\d{3}', line):
            side, periods = 'customer', []
            continue
        if re.search(r'(供應商|進貨廠商|進貨客戶|進貨總額|主要進貨|進貨資料)', flat) and not re.search(r'\d{1,3},\d{3}', line):
            side, periods = 'supplier', []
            continue
        ys = re.findall(r'(\d{3})\s*年(度)?(截至[^\s]*)?', line)
        if side and len(ys) >= 2 and not re.search(r'\d{1,3},\d{3}', line):
            periods = [(('YTD' if c else 'FY'), int(y) + 1911) for y, _, c in ys]
            continue
        if not side or not periods:
            continue
        body = re.sub(r'^\s*\d{1,2}\s+', '', line)
        groups = list(GROUP.finditer(body))
        if not groups or len(groups) != len([p for p in periods]) and len(groups) != len([p for p in periods if p[0] == 'FY']):
            continue
        for k, g in enumerate(groups):
            name = re.sub(r'^非關係人|[（(]註\s*\d*[)）]$', '', re.sub(r'^(無|－|-|—|註\d*)+', '', clean(g.group('name'))))
            if not name or SKIP.match(name):
                continue
            kind, yr = periods[k]
            out.append({'side': side, 'period_kind': kind, 'year': yr, 'rank': None, 'label': name, 'anonymous': bool(ANON.match(name)),
                        'share_pct': float(g.group('pct')), 'amount': g.group('amt').replace(',', ''), 'relation': ''})
    for key in {(r['side'], r['period_kind'], r['year']) for r in out}:          # rank within each list
        for i, r in enumerate([r for r in out if (r['side'], r['period_kind'], r['year']) == key]):
            r['rank'] = i + 1
    return out


CUST_H = re.compile(r'銷貨客戶|主要銷貨|[占佔]銷貨(總額|淨額)?百分之十|[占佔]銷貨總額|銷貨百分之十|主要客戶')
SUPP_H = re.compile(r'進貨廠商|供應商|主要進貨|[占佔]進貨(總額|淨額)?百分之十|[占佔]進貨總額|進貨百分之十')


def side_before(text, rows):
    """The list heading nearest above a table's first row in the page text (a table's own column header can be wrong)."""
    r = next((r for r in rows if r['amount']), None)
    if not r:
        return None
    pos = text.find(f"{int(r['amount']):,}")
    if pos < 0:
        return None
    for line in reversed(text[:pos].split('\n')[:-1]):
        flat = clean(line)
        if re.search(r'\d{1,3},\d{3}', line) or not re.search(r'名單|資料|百分之十|10%|如下|客戶名稱|廠商名稱|供應商名稱', flat):
            continue
        c, s_ = CUST_H.search(flat), SUPP_H.search(flat)
        if c and not s_:
            return 'customer'
        if s_ and not c:
            return 'supplier'
    return None


def unit_of(text):
    m = re.search(r'單\s*位\s*[:：]\s*(新台幣|新臺幣)?\s*(仟元|千元|佰萬元|百萬元|億元|元)', text)
    return {'仟元': 'TWD thousand', '千元': 'TWD thousand', '佰萬元': 'TWD million', '百萬元': 'TWD million', '億元': 'TWD 100 million', '元': 'TWD'}[m.group(2)] if m else ''


def parse(text_dir=None, full_out=None, public_out=None):
    text_dir = text_dir or TEXT
    rows, coverage = [], []
    for f in sorted(glob.glob(os.path.join(text_dir, '*.json'))):
        d = json.load(open(f))
        got = []
        for p in d['pages']:
            unit = unit_of(p['text'])
            for tab in p['tables'] or []:
                rs = parse_table(tab, p['text'])
                side = side_before(p['text'], rs)
                for r in rs:
                    if side:
                        r['side'] = side
                    got.append({'code': d['code'], 'report': d['file'], 'report_fy': d['fiscal_year'], 'page': p['page'], 'unit': unit, 'via': 'table', **r})
        for side in ('customer', 'supplier'):            # text fallback, per side, only where the tables gave nothing
            if any(r['side'] == side for r in got):
                continue
            for p in d['pages']:
                got += [{'code': d['code'], 'report': d['file'], 'report_fy': d['fiscal_year'], 'page': p['page'], 'unit': unit_of(p['text']), 'via': 'text', **r}
                        for r in parse_text(p['text']) if r['side'] == side]
        none = {side: bool(re.search(('銷貨' if side == 'customer' else '進貨') + r'[^。]{0,40}(並無|均未達|未達|無任一|無單一)|(並無|均未達|未達|無任一|無單一)[^。]{0,40}' + ('銷貨' if side == 'customer' else '進貨'),
                                    ''.join(clean(p['text']) for p in d['pages']))) for side in ('customer', 'supplier')}
        # a text-read row that repeats a table row of the other list was read under the wrong heading: drop it
        tabkeys = {(r['label'], r['share_pct'], r['year']) for r in got if r['via'] == 'table'}
        got = [r for r in got if r['via'] == 'table' or (r['label'], r['share_pct'], r['year']) not in tabkeys]
        # the same table can be read from two overlapping pages; keep the first copy
        seen, uniq = set(), []
        for r in got:
            k = (r['side'], r['period_kind'], r['year'], r['label'], r['share_pct'])
            if k not in seen:
                seen.add(k); uniq.append(r)
        rows += uniq
        coverage.append((d['code'], d['fiscal_year'], len(uniq), sum(1 for r in uniq if r['side'] == 'customer'), sum(1 for r in uniq if r['anonymous']),
                         'none>10%' if none['customer'] and not any(r['side'] == 'customer' for r in uniq) else ''))
    cols = ['code', 'report', 'report_fy', 'page', 'via', 'side', 'period_kind', 'year', 'rank', 'label', 'anonymous', 'share_pct', 'amount', 'unit', 'relation']
    if full_out:
        with open(full_out, 'w', newline='') as fh:
            w = csv.DictWriter(fh, fieldnames=cols); w.writeheader(); w.writerows(rows)
    if public_out:                                    # shares only: no amounts in the public repository
        pub = [c for c in cols if c not in ('amount', 'unit', 'page', 'via')]
        with open(public_out, 'w', newline='') as fh:
            w = csv.DictWriter(fh, fieldnames=pub, extrasaction='ignore'); w.writeheader(); w.writerows(rows)
    return rows, coverage


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'fetch'
    if cmd == 'fetch':
        fetch()
    elif cmd == 'local':
        local()
    elif cmd == 'fin':
        fin(sys.argv[2].split(','))
    elif cmd == 'parse-fin':
        parse_fin(sys.argv[2] if len(sys.argv) > 2 else None, sys.argv[3] if len(sys.argv) > 3 else None, sys.argv[4] if len(sys.argv) > 4 else None)
    elif cmd == 'parse':
        rows, cov = parse(sys.argv[2] if len(sys.argv) > 2 else None, sys.argv[3] if len(sys.argv) > 3 else None, sys.argv[4] if len(sys.argv) > 4 else None)
        for c in cov:
            print(*c)
        print('rows', len(rows))
    else:
        sys.exit('unknown command ' + cmd)
