#!/usr/bin/env python3
"""Capture official HTTP response bytes; never used by the offline build.

Existing successful snapshots are retained unless --refresh is supplied.
Uses only the Python standard library. Failed responses are recorded separately
and cannot become a cited input to the catalog.
"""
import argparse
import concurrent.futures
import datetime as dt
import hashlib
import json
from pathlib import Path
import urllib.request
from inspect_sources import Text

ROOT = Path(__file__).resolve().parent

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--refresh', action='store_true')
    parser.add_argument('ids', nargs='*')
    args = parser.parse_args()
    urls = json.loads((ROOT / 'source_urls.json').read_text())
    path = ROOT / 'sources.json'
    manifest = json.loads(path.read_text()) if path.exists() else {}
    (ROOT / 'raw').mkdir(exist_ok=True)
    selected = {k: v for k, v in urls.items() if (not args.ids or k in args.ids)
                and (args.refresh or not manifest.get(k, {}).get('sha256')
                     or manifest.get(k, {}).get('contentAvailable') is False
                     or not (ROOT / manifest.get(k, {}).get('rawFile', '__not_captured__')).exists())}
    def fetch(item):
        key, url = item
        try:
            request = urllib.request.Request(url, headers={
                'User-Agent': 'Mozilla/5.0 (compatible; MagnolieCalendarSourceReview/1.0)',
                'Accept': 'text/html,application/pdf,text/calendar,*/*'})
            with urllib.request.urlopen(request, timeout=45) as response:
                raw = response.read()
                mime = response.headers.get_content_type()
                ext = {'application/pdf': 'pdf', 'text/calendar': 'ics'}.get(mime, 'html')
                relative = f'raw/{key}.{ext}'
                (ROOT / relative).write_bytes(raw)
                record = dict(url=url, resolvedUrl=response.url, rawFile=relative,
                    sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw),
                    status=response.status, mime=mime,
                    fetchedAt=dt.datetime.now(dt.timezone.utc).isoformat())
                if mime == 'text/html':
                    parser=Text();parser.feed(raw.decode('utf-8',errors='replace'))
                    visible=parser.value()
                    blocked=any(marker.casefold() in visible[:400].casefold() for marker in (
                        'Radware Page','Verifying your browser','Access Denied','Just a moment','403 Forbidden','404 Not Found'))
                    record['contentAvailable']=not blocked
                    record['retrievalOutcome']='blocked-interstitial' if blocked else 'publisher-content'
                    if blocked: record['error']='HTTP 200 response is an access/challenge page, not the requested source content.'
                return key, record
        except Exception as error:
            return key, dict(url=url, error=repr(error),
                attemptedAt=dt.datetime.now(dt.timezone.utc).isoformat())
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for key, record in pool.map(fetch, selected.items()):
            manifest[key] = record
            print(key, record.get('status', record.get('error')), record.get('bytes', ''), flush=True)
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')

if __name__ == '__main__':
    main()
