"""Korea Customs Service (관세청) export/import releases, as published on the Korean government's briefing site
(www.korea.kr, press releases of 관세청): the 1–10 day and 1–20 day provisional figures (잠정치), the monthly provisional
figures and the monthly final figures (확정치). Each release carries a PDF with tables of major items and countries.

    python krcustoms.py fetch [--since YYYY-MM-DD] [--max N]   list the releases, download new PDFs, extract their pages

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


if __name__ == '__main__':
    args = sys.argv[1:]
    if not args or args[0] != 'fetch':
        print(__doc__)
        sys.exit(1)
    since = args[args.index('--since') + 1] if '--since' in args else '2024-01-01'
    limit = int(args[args.index('--max') + 1]) if '--max' in args else None
    print('kept', fetch(since, limit), 'new releases')
