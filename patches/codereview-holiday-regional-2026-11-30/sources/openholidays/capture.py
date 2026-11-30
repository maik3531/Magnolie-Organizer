#!/usr/bin/env python3
"""Capture the actual provider inventory and bounded holiday availability for #860."""
import concurrent.futures
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import urllib.parse
import urllib.request

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--product-root', type=Path, required=True)
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args()
PRODUCT = args.product_root.resolve()
OUT = args.output.resolve()
RAW = OUT / 'raw'
RAW.mkdir(parents=True, exist_ok=True)
official = set(json.loads((PRODUCT / 'contracts/holiday-official-catalog.json').read_text())['countries'])
countries = sorted(set(re.findall(r'code: "([A-Z]{2})", name: msgid',
    (PRODUCT / 'magnolie-organizer/web/anwendung.js').read_text())) - official)
assert len(countries) == 35
jobs = [('Countries', '', {}), ('Languages', '', {})]
for country in countries:
    for endpoint in ['Subdivisions', 'Groups']:
        jobs.append((endpoint, country, {'countryIsoCode': country}))
    for endpoint in ['PublicHolidays', 'SchoolHolidays']:
        jobs.append((endpoint, country, {'countryIsoCode': country,
            'validFrom': '2026-01-01', 'validTo': '2028-12-31'}))

def fetch(job):
    endpoint, country, query = job
    url = 'https://openholidaysapi.org/' + endpoint
    if query:
        url += '?' + urllib.parse.urlencode(query)
    name = (country + '-' if country else '') + endpoint + '.json'
    request = urllib.request.Request(url, headers={'Accept': 'application/json',
        'User-Agent': 'Magnolie-calendar-review/860'})
    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            body = response.read(12_000_001)
            assert len(body) <= 12_000_000
            data = json.loads(body)
            assert isinstance(data, list)
            record = {'country': country, 'endpoint': endpoint, 'url': url,
                'status': response.status, 'fetchedAt': dt.datetime.now(dt.timezone.utc).isoformat(),
                'sha256': hashlib.sha256(body).hexdigest(), 'bytes': len(body),
                'records': len(data), 'rawFile': 'raw/' + name}
            (RAW / name).write_bytes(body)
    except Exception as error:
        record = {'country': country, 'endpoint': endpoint, 'url': url, 'error': str(error)}
    return record

records = []
with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
    for record in pool.map(fetch, jobs):
        records.append(record)
        print(json.dumps({k:record[k] for k in ['country','endpoint','records','error'] if k in record}), flush=True)
manifest = {'schemaVersion': 1, 'countries': countries, 'period': ['2026-01-01','2028-12-31'],
            'records': sorted(records, key=lambda x:(x['country'],x['endpoint']))}
(OUT / 'source-manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({'requests': len(records), 'errors': sum('error' in r for r in records)}), flush=True)
