#!/usr/bin/env python3
"""Capture only the explicitly selected public MEN sources for issue #860."""
import concurrent.futures
import datetime
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parent
SOURCES = [
    ('men-index', 'https://www.gov.pl/web/edukacja/kalendarz-roku-szkolnego', 'html'),
    ('men-calendar-2025-2026-page', 'https://www.gov.pl/web/edukacja/kalendarz-roku-szkolnego-20252026', 'html'),
    ('men-calendar-2025-2026-pdf', 'https://www.gov.pl/attachment/7112b88a-0237-4f83-b133-0d72c4ac83dc', 'pdf'),
    ('men-calendar-2026-2027-page', 'https://www.gov.pl/web/edukacja/kalendarz-roku-szkolnego-20262027', 'html'),
    ('men-calendar-2026-2027-pdf', 'https://www.gov.pl/attachment/07b00367-6dbc-48bf-a69e-eaf1da41e3b2', 'pdf'),
    ('men-winter-2026', 'https://www.gov.pl/web/edukacja/terminy-ferii-zimowych-w-roku-szkolnym-20252026', 'html'),
    ('men-winter-2027', 'https://www.gov.pl/web/edukacja/terminy-ferii-zimowych-w-roku-szkolnym-20262027', 'html'),
    ('men-winter-2028', 'https://www.gov.pl/web/edukacja/terminy-ferii-zimowych-w-roku-szkolnym-20272028', 'html'),
    ('men-announcement-2026-2027', 'https://www.gov.pl/web/edukacja/ministerstwo-edukacji-narodowej-oglosilo-kalendarz-roku-szkolnego-20262027', 'html'),
    ('govpl-copyright', 'https://www.gov.pl/web/gov/prawa-autorskie', 'html'),
    ('men-school-year-regulation', 'https://eli.gov.pl/api/acts/DU/2023/1211/text.pdf', 'pdf'),
]

def capture(item):
    source_id, url, extension = item
    request = urllib.request.Request(url, headers={'User-Agent':'Magnolie-Organizer source verification (+https://github.com/maik3531/Magnolie-Organizer/issues/860)'})
    with urllib.request.urlopen(request, timeout=35) as response:
        raw = response.read()
        headers = {k: response.headers.get(k) for k in ['Content-Type','ETag','Last-Modified','Date'] if response.headers.get(k)}
        result = {'id':source_id,'url':url,'finalUrl':response.url,'httpStatus':response.status,'headers':headers}
    if result['httpStatus'] != 200:
        raise RuntimeError((url,result['httpStatus']))
    if extension == 'pdf' and not raw.startswith(b'%PDF-'):
        raise RuntimeError('Expected actual PDF: '+url)
    path = ROOT / 'raw' / f'{source_id}.{extension}'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    result.update({'rawPath':str(path.relative_to(ROOT)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'retrievedAt':datetime.datetime.now(datetime.timezone.utc).isoformat()})
    return result

def main():
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(capture,SOURCES))
    (ROOT/'source-manifest.json').write_text(json.dumps({'schemaVersion':1,'sources':results},ensure_ascii=False,indent=2)+'\n')
    print(json.dumps([{'id':x['id'],'status':x['httpStatus'],'bytes':x['bytes'],'sha256':x['sha256']} for x in results],ensure_ascii=False,indent=2))

if __name__ == '__main__':
    main()
