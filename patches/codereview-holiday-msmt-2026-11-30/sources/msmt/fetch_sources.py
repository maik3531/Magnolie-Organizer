#!/usr/bin/env python3
"""Fetch official CZ source bytes to scratch only; no raw originals are publishable deliverables."""
import concurrent.futures, datetime, hashlib, json, urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parent
SOURCES=[
('msmt-index','https://msmt.gov.cz/vzdelavani/organizace-roku','html'),
('msmt-calendar-2026-2027-page','https://msmt.gov.cz/organizace-skolniho-roku','html'),
('msmt-calendar-2026-2027-pdf','https://msmt.gov.cz/media/wp-content/uploads/2025/08/Organizace_skolniho_roku_2026_2027.pdf','pdf'),
('msmt-calendar-2027-2028-page','https://msmt.gov.cz/vzdelavani/organizace-roku/organizace-skolniho-roku-2027-2028-v-zs-ss-zus-a-konzervatorich','html'),
('msmt-calendar-2027-2028-pdf','https://msmt.gov.cz/media/wp-content/uploads/2025/08/Organizace_skolniho_roku_2027_2028lv.pdf','pdf'),
('msmt-school-year-exceptions','https://msmt.gov.cz/vzdelavani/organizace-roku/zadost-o-org','html'),
('msmt-regulation-2022','https://msmt.gov.cz/media/wp-content/uploads/2025/08/V16_2005_ucinnost_od_1.9.2022.pdf','pdf'),
('eki-iso-3166-cz','https://teatmik.eki.ee/teatmik/iso-3166-2-euroopa-4-s-v/','html'),
]
def capture(item):
 ident,url,ext=item
 req=urllib.request.Request(url,headers={'User-Agent':'Magnolie-Organizer source verification (+https://github.com/maik3531/Magnolie-Organizer/issues/860)'})
 with urllib.request.urlopen(req,timeout=40) as response:
  raw=response.read(); final=response.url; status=response.status
  headers={k:response.headers.get(k) for k in ['Content-Type','Last-Modified','ETag','Date'] if response.headers.get(k)}
 assert status==200, (ident,status)
 assert ext!='pdf' or raw.startswith(b'%PDF-'), ('NOT_PDF',ident,final)
 path=ROOT/'raw'/f'{ident}.{ext}';path.parent.mkdir(exist_ok=True);path.write_bytes(raw)
 return {'id':ident,'url':url,'resolvedUrl':final,'status':status,'mime':headers.get('Content-Type'),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'fetchedAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'headers':headers,'localRawPath':str(path.relative_to(ROOT)),'rawFileIncluded':False,'publicationMode':'Selected factual dates, authority labels, source URLs and SHA-256 only; original HTML/PDF and extracted full texts stay in scratch.'}
def main():
 results=[];failures=[]
 with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
  futures={pool.submit(capture,s):s[0] for s in SOURCES}
  for f in concurrent.futures.as_completed(futures):
   try:results.append(f.result())
   except Exception as e:failures.append({'id':futures[f],'error':str(e)})
 results.sort(key=lambda r:r['id'])
 manifest={'schemaVersion':1,'sources':results,'captureFailures':failures}
 (ROOT/'capture-manifest-private.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
 (ROOT/'source-manifest.json').write_text(json.dumps({'schemaVersion':1,'sources':[{k:v for k,v in r.items() if k not in ('localRawPath','headers')} for r in results],'captureFailures':failures},ensure_ascii=False,indent=2)+'\n')
 print(json.dumps({'captured':[{'id':r['id'],'bytes':r['bytes'],'sha256':r['sha256']} for r in results],'failures':failures},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
