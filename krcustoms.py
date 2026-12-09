"""Korea Customs Service (관세청) export/import releases, as published on the Korean government's briefing site
(www.korea.kr, press releases of 관세청): the 1–10 day and 1–20 day provisional figures (잠정치), the monthly provisional
figures and the monthly final figures (확정치). Each release carries a PDF with tables of major items and countries.

    python krcustoms.py fetch [--since YYYY-MM-DD] [--max N]   list the releases, download new PDFs, extract their pages
    python krcustoms.py parse [TEXT_DIR] [OUT_CSV]            totals, major items and major countries -> results/kr_customs.csv

The text of these releases may be reused under the Korea Open Government License, type 1 (attribution: 관세청,
정책브리핑 www.korea.kr). KR_CUSTOMS_DIR (downloaded PDFs) and KR_CUSTOMS_TEXT_DIR (extracted pages, one JSON per
release) override where files are written.
"""
import calendar, hashlib, json, os, re, sys, time

import requests

ROOT = os.path.dirname(os.path.abspath(__file__))
PDF_DIR = os.environ.get('KR_CUSTOMS_DIR') or os.path.join(ROOT, 'data', 'kr_customs')
TEXT_DIR = os.environ.get('KR_CUSTOMS_TEXT_DIR') or os.path.join(ROOT, 'data', 'kr_customs_text')
BASE = 'https://www.korea.kr'
UA = {'User-Agent': 'Mozilla/5.0 (Quantica Labs research; +https://atlas.quanlab.ca)'}
KCS = ('B', 'B00003')                                   # the briefing site's code for 관세청
TITLE = re.compile(r'(\d{4})년\s*(\d{1,2})월\s*(?:1일\s*[~∼-]\s*\d{1,2}월\s*(10|20)일\s*)?(월간\s*)?수출입\s*현황\s*\[(잠정치|확정치)\]')


def kind_of(title):
    """Release kind and period from its title, or None for other releases (운송비용, 기업규모별, ...)."""
    m = TITLE.search(title)
    if not m:
        return None
    y, mo, day, _, status = int(m.group(1)), int(m.group(2)), m.group(3), m.group(4), m.group(5)
    if day:
        kind, end = f'd{day}', f'{y}-{mo:02d}-{int(day):02d}'
    else:
        kind = 'month_final' if status == '확정치' else 'month_prelim'
        end = f'{y}-{mo:02d}-{calendar.monthrange(y, mo)[1]:02d}'
    return {'kind': kind, 'period_start': f'{y}-{mo:02d}-01', 'period_end': end, 'status': status}


def get(url, **kw):
    for attempt in range(3):
        try:
            r = requests.get(url, headers=UA, timeout=60, **kw)
            if r.status_code == 200:
                return r
        except requests.RequestException:
            pass
        time.sleep(3 * (attempt + 1))
    return None


def listing(since, until):
    """All 관세청 press releases whose title is an export/import release, newest first."""
    from bs4 import BeautifulSoup
    seen, out = set(), []
    for page in range(1, 60):
        q = {'pageIndex': page, 'repCodeType': KCS[0], 'repCode': KCS[1], 'startDate': since, 'endDate': until, 'srchWord': '수출입 현황', 'period': 'direct'}
        r = get(BASE + '/briefing/pressReleaseList.do', params=q)
        if r is None:
            print('listing page', page, 'failed', file=sys.stderr)
            break
        soup = BeautifulSoup(r.text, 'html.parser')
        found = 0
        for a in soup.select('a[href*="pressReleaseView.do"]'):
            m = re.search(r'newsId=(\d+)', a.get('href', ''))
            if not m or m.group(1) in seen:
                continue
            seen.add(m.group(1))
            found += 1
            title = ' '.join(a.get_text(' ').split())
            k = kind_of(title)
            if k:
                out.append({'news_id': m.group(1), 'title': TITLE.search(title).group(0), **k})
        if not found:
            break
        time.sleep(1)
    return out


def attachment(news_id):
    """The release's PDF attachment: (file id, name) or None."""
    from bs4 import BeautifulSoup
    r = get(f'{BASE}/briefing/pressReleaseView.do', params={'newsId': news_id})
    if r is None:
        return None, None
    soup = BeautifulSoup(r.text, 'html.parser')
    published = None
    m = re.search(r'(20\d\d)\.(\d\d)\.(\d\d)\s*관세청', soup.get_text(' '))
    if m:
        published = f'{m.group(1)}-{m.group(2)}-{m.group(3)}'
    for a in soup.select('a[href*="download.do"]'):
        name = ' '.join(a.get_text(' ').split())
        m = re.search(r'fileId=(\d+)', a.get('href', ''))
        if m and name.lower().endswith('.pdf'):
            return {'file_id': m.group(1), 'name': name, 'href': a['href']}, published
    return None, published


def extract(pdf_bytes):
    import io
    import pdfplumber
    pages = []
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for p in pdf.pages:
            p = p.dedupe_chars()
            pages.append({'text': p.extract_text() or '', 'tables': p.extract_tables() or []})
    return pages


def fetch(since='2024-01-01', limit=None):
    os.makedirs(PDF_DIR, exist_ok=True)
    os.makedirs(TEXT_DIR, exist_ok=True)
    until = time.strftime('%Y-%m-%d', time.gmtime(time.time() + 86400))
    rels = listing(since, until)
    print(len(rels), 'releases listed')
    done = 0
    for rel in rels:
        out = os.path.join(TEXT_DIR, f"{rel['news_id']}.json")
        if os.path.exists(out):
            continue
        if limit is not None and done >= limit:
            break
        att, published = attachment(rel['news_id'])
        time.sleep(1)
        if not att:
            print('no PDF for', rel['news_id'], rel['title'], file=sys.stderr)
            continue
        pdf_path = os.path.join(PDF_DIR, f"{rel['news_id']}.pdf")
        if os.path.exists(pdf_path):
            data = open(pdf_path, 'rb').read()
        else:
            r = get(BASE + att['href'] if att['href'].startswith('/') else att['href'])
            time.sleep(1)
            if r is None or not r.content.startswith(b'%PDF'):
                print('download failed', rel['news_id'], file=sys.stderr)
                continue
            data = r.content
            open(pdf_path, 'wb').write(data)
        rec = {**rel, 'published': published, 'view_url': f"{BASE}/briefing/pressReleaseView.do?newsId={rel['news_id']}",
               'pdf_name': att['name'], 'pdf_url': f"{BASE}/common/download.do?fileId={att['file_id']}&tblKey=GMN",
               'sha256': hashlib.sha256(data).hexdigest(), 'pages': extract(data)}
        with open(out, 'w', encoding='utf-8') as f:
            json.dump(rec, f, ensure_ascii=False, indent=1)
        done += 1
        print('kept', rel['news_id'], rel['title'])
    return done


ITEMS = {'반도체': 'semiconductors', '석유제품': 'petroleum_products', '컴퓨터주변기기': 'computer_peripherals', '승용차': 'passenger_cars',
         '철강제품': 'steel_products', '선박': 'ships', '무선통신기기': 'wireless_devices', '자동차부품': 'auto_parts', '정밀기기': 'precision_instruments',
         '가전제품': 'home_appliances', '원유': 'crude_oil', '가스': 'gas', '반도체제조장비': 'semiconductor_equipment', '기계류': 'machinery',
         '석탄': 'coal', '액정디바이스': 'lcd_devices', '디스플레이': 'displays', '합성수지': 'synthetic_resins', '유기화합물': 'organic_chemicals'}
COUNTRIES = {'중국': 'CN', '미국': 'US', '베트남': 'VN', '대만': 'TW', '유럽연합': 'EU', '홍콩': 'HK', '싱가포르': 'SG', '일본': 'JP', '말레이시아': 'MY',
             '인도': 'IN', '사우디아라비아': 'SA', '호주': 'AU', '러시아': 'RU', '멕시코': 'MX', '필리핀': 'PH', '태국': 'TH', '인도네시아': 'ID',
             '캐나다': 'CA', '독일': 'DE', '영국': 'GB', '튀르키예': 'TR', '카타르': 'QA', '아랍에미리트': 'AE', '쿠웨이트': 'KW', '이라크': 'IQ',
             '브라질': 'BR', '칠레': 'CL', '중동': 'MIDEAST', '아세안': 'ASEAN', '중남미': 'LATAM'}
FIELDS = ['news_id', 'kind', 'status', 'published', 'period_start', 'period_end', 'flow', 'group', 'code', 'name_ko', 'usd_million', 'yoy_pct', 'view_url', 'sha256']


def num(s):
    s = str(s or '').replace(',', '').replace(' ', '').replace('(', '').replace(')', '')
    neg = s.startswith('△') or s.startswith('-')
    s = s.lstrip('△-')
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def clean(name):
    return re.sub(r'\s+', '', str(name or ''))


def totals(rec):
    """The headline table: exports and imports for the release's period this year, with the change on a year before."""
    for page in rec['pages'][:2]:
        for t in page['tables']:
            rows = [[clean(c) for c in r] for r in t]
            exp = next((r for r in rows if r and r[0].startswith('수출')), None)
            imp = next((r for r in rows if r and r[0].startswith('수입')), None)
            if not exp or not imp or len(exp) < 6:
                continue
            out = []
            for flow, r in (('export', exp), ('import', imp)):
                m = re.match(r'([\d,]+)\((△?-?[\d.]+)\)', r[4])
                if m:
                    out.append({'flow': flow, 'group': 'total', 'code': 'WORLD', 'name_ko': '총계', 'usd_million': num(m.group(1)), 'yoy_pct': num(m.group(2))})
            if out:
                return out
    return []


def ranked(rec):
    """The attachment's tables of major items and countries (10- and 20-day releases, and the final monthly release)."""
    out = []
    for page in rec['pages']:
        for t in page['tables']:
            rows = [[clean(c) for c in r] for r in t]
            head = next((r for r in rows[:3] if r and r[0] in ('주요품목', '주요국가')), None)
            if not head or len(head) < 6:
                continue
            group = 'item' if head[0] == '주요품목' else 'country'
            names = ITEMS if group == 'item' else COUNTRIES
            for r in rows[rows.index(head) + 1:]:
                for flow, (a, b, c) in (('export', r[0:3]), ('import', r[3:6])):
                    v, y = num(b), num(c)
                    if a and v is not None:
                        out.append({'flow': flow, 'group': group, 'code': names.get(a, ''), 'name_ko': a, 'usd_million': v, 'yoy_pct': y})
    return out


def parse(text_dir=None, out_csv=None):
    import csv, glob
    text_dir = text_dir or TEXT_DIR
    out_csv = out_csv or os.path.join(ROOT, 'results', 'kr_customs.csv')
    rows = []
    for f in sorted(glob.glob(os.path.join(text_dir, '*.json'))):
        rec = json.load(open(f, encoding='utf-8'))
        base = {k: rec.get(k) for k in ('news_id', 'kind', 'status', 'published', 'period_start', 'period_end', 'view_url', 'sha256')}
        got = totals(rec) + ranked(rec)
        if not got:
            print('nothing parsed in', rec['news_id'], rec['title'], file=sys.stderr)
        rows += [{**base, **g} for g in got]
    rows.sort(key=lambda r: (r['period_end'], r['kind'], r['flow'], r['group'], -(r['usd_million'] or 0)))
    os.makedirs(os.path.dirname(out_csv), exist_ok=True)
    with open(out_csv, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(len(rows), 'rows ->', out_csv)
    return rows


if __name__ == '__main__':
    args = sys.argv[1:]
    if args and args[0] == 'parse':
        parse(args[1] if len(args) > 1 else None, args[2] if len(args) > 2 else None)
        sys.exit(0)
    if not args or args[0] != 'fetch':
        print(__doc__)
        sys.exit(1)
    since = args[args.index('--since') + 1] if '--since' in args else '2024-01-01'
    limit = int(args[args.index('--max') + 1]) if '--max' in args else None
    print('kept', fetch(since, limit), 'new releases')
