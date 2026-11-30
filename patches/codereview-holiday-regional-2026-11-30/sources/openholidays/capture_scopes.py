#!/usr/bin/env python3
"""Capture exact subdivision responses used by the regional integration tests."""
import argparse, concurrent.futures, datetime as dt, hashlib, json
from pathlib import Path
import urllib.parse, urllib.request

SCOPES = ['IT-TR-BZ','IT-TR-TN','IT-TO','IT-TO-FI','ES-CT','ES-MD','ES-AN-SE',
          'PT-LI-LI','PT-PO-PO','RO-BU','RO-CJ','SI-VR','SI-ZR','SI-VR-SA-LU','SK-BL','SK-KI']
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
def fetch(job):
    scope,kind=job; country=scope[:2]
    fields={'countryIsoCode':country,'subdivisionCode':scope,'languageIsoCode':'EN',
            'validFrom':'2026-01-01','validTo':'2026-12-31'}
    url='https://openholidaysapi.org/'+kind+'Holidays?'+urllib.parse.urlencode(fields)
    with urllib.request.urlopen(urllib.request.Request(url,headers={'Accept':'application/json',
        'User-Agent':'Magnolie-calendar-review/860'}),timeout=40) as response:
        body=response.read(2_000_001);assert len(body)<=2_000_000
        rows=json.loads(body);assert isinstance(rows,list)
        name=f'{scope}-{kind}Holidays-2026.json';(args.output/name).write_bytes(body)
        return {'country':country,'region':scope,'kind':kind.lower()+'-holiday','year':2026,
            'url':url,'sha256':hashlib.sha256(body).hexdigest(),'records':len(rows),'file':name,
            'fetchedAt':dt.datetime.now(dt.timezone.utc).isoformat(),'status':response.status}
with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
    records=list(pool.map(fetch,[(s,k) for s in SCOPES for k in ['Public','School']]))
(args.output/'source-manifest.json').write_text(json.dumps({'schemaVersion':1,
    'sourceLicense':'ODbL-1.0','sources':records},ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'responses':len(records),'scopes':len(SCOPES),'records':sum(r['records'] for r in records)}))
