#!/usr/bin/env python3
"""Write factual summaries and per-publisher licence provenance (stdlib only)."""
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parent


def main():
    catalog=json.loads((ROOT/'holiday-official-catalog.canada-oceania.json').read_text())
    manifest=json.loads((ROOT/'sources.json').read_text())
    # These describe the publisher's own notice, not a new licence granted by
    # this project. Raw captures are excluded from the public export throughout.
    groups=[
        (['au-act-public'],'Australian Capital Territory','CC-BY-4.0','lic-au-act','cc-by'),
        (['au-nsw-public','au-nsw-school'],'State of New South Wales','CC-BY-4.0','lic-au-nsw','cc-by'),
        (['au-nsw-school-2026','au-nsw-school-2027'],'State of New South Wales (Department of Education)','CC-BY-4.0','lic-au-nsw-education','cc-by'),
        (['au-qld-public'],'State of Queensland','CC-BY-4.0','lic-au-qld','cc-by'),
        (['au-qld-school-2026','au-qld-school-2027'],'State of Queensland (Department of Education)','CC-BY-4.0','lic-au-qld-education','cc-by'),
        (['au-tas-school'],'Government of Tasmania, Department for Education, Children and Young People','CC-BY-4.0','lic-au-tas-education','cc-by'),
        (['au-vic-school'],'State of Victoria','CC-BY-4.0','lic-au-vic','cc-by'),
        (['au-wa-school'],'Department of Education, Western Australia','CC-BY-4.0','lic-au-wa-education','cc-by'),
        (['nz-government-public'],'The Crown and Govt.nz (New Zealand Public Service Commission)','CC-BY-4.0','lic-nz-govt','cc-by'),
        (['ca-mb-public','ca-mb-school','ca-mb-school-law'],'Government of Manitoba','OpenMB Information and Data Use Licence','lic-ca-mb','open-custom'),
        (['au-sa-public'],'Government of South Australia (SafeWork SA)','CC-BY-3.0-AU notice together with a non-commercial display clause; no blanket grant inferred','lic-au-sa','mixed-notice'),
        (['au-sa-school'],'Government of South Australia (Department for Education)','Custom: reproduction with acknowledgement; alteration restricted unless specific licence applies','lic-au-sa-education','custom-restricted'),
        (['au-nt-public','au-nt-school'],'Northern Territory Government','No general reuse grant; statutory exceptions and explicitly licensed items only','lic-au-nt','restricted'),
        (['au-tas-public'],'Tasmanian Government / WorkSafe Tasmania','Non-commercial reproduction only under the linked Tasmanian Government notice','lic-au-tas-general','non-commercial'),
        (['au-vic-2026','au-vic-2027'],'State of Victoria (Business Victoria)','Personal, in-house or non-commercial use; no commercial reproduction grant','lic-au-vic-business','non-commercial'),
        (['au-wa-public'],'State of Western Australia','Personal/non-commercial use under website terms; commercial reproduction requires permission','lic-au-wa','non-commercial'),
        (['nz-employment-public'],'New Zealand Crown / Employment New Zealand','Personal or non-commercial reproduction with attribution and applicable disclaimers','lic-nz-employment','non-commercial'),
        (['nz-school-terms'],'New Zealand Crown / Ministry of Education','CC-BY-NC-4.0 (publisher labels it a New Zealand licence; linked deed is International)','lic-nz-education','cc-by-nc'),
        (['ca-federal-general'],'Government of Canada','Non-commercial reproduction; commercial redistribution requires prior permission','lic-ca-federal','non-commercial'),
        (['ca-ab-public'],'Government of Alberta','Unmodified non-commercial reproduction; commercial reuse requires prior permission','lic-ca-ab','non-commercial'),
        (['ca-bc-public'],'Government of British Columbia','Prior written permission required for general website reproduction; do not generalize the separate open-data licence','lic-ca-bc','permission-required'),
        (['ca-sk-public'],'Government of Saskatchewan','Accurate non-commercial reproduction; commercial reuse requires prior permission','lic-ca-sk','non-commercial'),
        (['ca-ns-public','ca-ns-heritage'],'Province of Nova Scotia','Unmodified non-commercial reproduction; commercial reuse requires a licence','lic-ca-ns-copyright','non-commercial'),
        (['ca-nt-public','ca-nt-indigenous-act'],'Government of the Northwest Territories','Government website notice restricts commercial reproduction; legislative-specific exceptions are not assumed','lic-ca-nt','non-commercial'),
        (['ca-nu-public','ca-nu-dates'],'Government of Nunavut','Non-commercial reproduction with attribution; commercial redistribution requires written permission','lic-ca-nu','non-commercial'),
        (['ca-yt-public'],'Government of Yukon','Non-commercial reproduction; commercial redistribution requires prior permission','lic-ca-yt','non-commercial'),
        (['ca-qc-public'],'Commission des normes, de l’équité, de la santé et de la sécurité du travail (CNESST)','Permission required beyond specifically permitted use; the notice also restricts alteration','lic-ca-qc','permission-required'),
        (['ca-nl-public'],'Government of Newfoundland and Labrador','Custom website permission for public and non-government organizations; third-party media excluded','lic-ca-nl','custom-terms'),
        (['ca-pe-guide','ca-pe-act-current','ca-pe-act-old','ca-pe-islander'],'Government of Prince Edward Island','Indexed copyright policy permits limited non-commercial copies and requires permission for commercial reproduction; original policy retrieval was blocked','lic-ca-pe','indexed-policy-only'),
        (['ca-on-definitions-indexed','ca-on-school-indexed'],'King’s Printer for Ontario / Ontario ministries','Publisher licence not verified; official-page indexed factual evidence only',None,'unverified'),
        (['ca-nb-public-indexed','ca-nb-dates-indexed'],'Government of New Brunswick','Publisher licence not verified; official-page indexed factual evidence only',None,'unverified')]
    source_licenses={}
    used={s['id'] for p in catalog['countries'].values() for s in p['sources']}
    for ids,owner,lic,licid,category in groups:
        for sid in ids:
            if sid not in used:continue
            record={'sourceId':sid,'sourceUrl':manifest[sid]['url'],'copyrightOwner':owner,
                    'publisherContentLicence':lic,'classification':category,
                    'rawPublicationPolicy':'local-audit-only; excluded from public export',
                    'attribution':f'Calendar facts reviewed against {owner}, accessed 2026-11-29. Dates were selected, normalized and annotated by this project; no official endorsement is claimed.'}
            if licid:
                record['licenceNoticeUrl']=manifest[licid]['url']
                record['licenceNoticeSourceId']=licid
                record['licenceNoticeSha256']=manifest[licid].get('sha256')
                record['licenceNoticeOriginalContentVerified']=manifest[licid].get('status')==200 and manifest[licid].get('contentAvailable') is not False
            if category=='cc-by':record['licenceUrl']='https://creativecommons.org/licenses/by/4.0/'
            if category=='cc-by-nc':record['licenceUrl']='https://creativecommons.org/licenses/by-nc/4.0/'
            source_licenses[sid]=record
    assert set(source_licenses)==used,(used-set(source_licenses))
    (ROOT/'source_licenses.json').write_text(json.dumps({'reviewedOn':catalog['reviewedOn'],'sources':source_licenses},ensure_ascii=False,indent=2)+'\n')
    lines=['# Source attribution and publication boundaries','',
        'Reviewed 29 November 2026. The public package contains normalized calendar facts, source identifiers, hashes and original project annotations. It does not contain source HTML, PDFs, copied page bodies, images, logos or search-result full text. Full captures remain a local review archive.','',
        'The licence descriptions below apply to publisher content and retain its exclusions. A government origin is not treated as public domain. No source in this review was identified as unconditionally public domain. School departments and general government/business portals can have different terms even within the same state.','',
        'For CC BY material, attribution names the publisher, links the source and licence, and states that selection, normalization and annotations were made. Logos, coats of arms, third-party material and any specifically excluded content are not reused.','',
        '## Publisher matrix','',
        '| Source IDs | Publisher | Observed publisher notice | Notice |','|---|---|---|---|']
    for ids,owner,lic,licid,category in groups:
        selected=[s for s in ids if s in used]
        if not selected:continue
        url=manifest[licid]['url'] if licid else ''
        lines.append('| '+', '.join('`'+s+'`' for s in selected)+' | '+owner+' | '+lic+' | '+(f'[Notice]({url})' if url else 'Not verified')+' |')
    lines+=['','## Source attribution','']
    for sid in sorted(source_licenses):
        r=source_licenses[sid]
        extra=f' [Licence]({r["licenceUrl"]}).' if 'licenceUrl' in r else ''
        lines.append(f'- **{sid}**: [{r["copyrightOwner"]}]({r["sourceUrl"]}). Accessed 2026-11-29; factual dates selected and normalized, with original annotations.{extra}')
    lines+=['','## Manitoba acknowledgement','',
        'Contains information from the Manitoba government, licensed under the OpenMB Information and Data Use Licence (Manitoba.ca/OpenMB).','',
        '## Limits on the archive','',
        'The existence of a source hash is evidence of what was reviewed, not a licence to publish the captured page. `raw/`, `review-text/` and the complete indexed search responses are intentionally absent from the public export. The downloadable source URL remains in the manifest so an authorized reviewer can fetch the original independently. HTTP 200 challenge pages are marked as blocked and never serve as calendar evidence.']
    (ROOT/'ATTRIBUTION.md').write_text('\n'.join(lines)+'\n')
    facts={'schemaVersion':1,'reviewedOn':catalog['reviewedOn'],
           'catalogSha256':hashlib.sha256((ROOT/'holiday-official-catalog.canada-oceania.json').read_bytes()).hexdigest(),
           'countries':{}}
    for c,p in catalog['countries'].items():
        scopes={}
        for scope in p['regions']:
            rs=[r for r in p['entries'] if scope in r['regions']]
            scopes[scope]={'name':p['regionNames'][scope],
                'publicEntries':{str(y):sum(r['art']=='public-holiday' and r['von'].startswith(str(y)) for r in rs) for y in (2026,2027)},
                'schoolEntriesIntersectingYear':{str(y):sum(r['art']=='school-holiday' and r['von']<=f'{y}-12-31' and r['bis']>=f'{y}-01-01' for r in rs) for y in (2026,2027)},
                'publicCoverage':p['publicCoverage'][scope], 'schoolCoverage':p['schoolCoverage'][scope]}
        facts['countries'][c]={'entryCount':len(p['entries']),'regionCount':len(p['regions']),
            'publicEntryCount':sum(r['art']=='public-holiday' for r in p['entries']),
            'schoolEntryCount':sum(r['art']=='school-holiday' for r in p['entries']),
            'sourceIds':[s['id'] for s in p['sources']], 'scopes':scopes}
    (ROOT/'facts-manifest.json').write_text(json.dumps(facts,ensure_ascii=False,indent=2)+'\n')
    print('Wrote source_licenses.json, ATTRIBUTION.md and facts-manifest.json')


if __name__=='__main__':main()
