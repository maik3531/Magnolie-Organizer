#!/usr/bin/env python3
"""Build explicit provider region choices from captured OpenHolidays metadata.

The source is ODbL data. Dates remain online; this registry binds selectable
identities and their real ancestry, never fabricated calendar coverage.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil

HERE = Path(__file__).resolve().parent
NAMES = {'IT':'Italy','ES':'Spain','PT':'Portugal','RO':'Romania','SI':'Slovenia','SK':'Slovakia'}

def read(source, record):
    body = (source / record['rawFile']).read_bytes()
    assert hashlib.sha256(body).hexdigest() == record['sha256']
    data = json.loads(body)
    assert isinstance(data, list) and len(data) == record['records']
    return data

def build(source):
    manifest = json.loads((source / 'source-manifest.json').read_text())
    corrections = json.loads((HERE / 'name-corrections.json').read_text())['corrections']
    records = {(r['country'],r['endpoint']):r for r in manifest['records']}
    assert len(records) == 142 and all('error' not in r for r in records.values())
    registry = {'schemaVersion':1,'reviewedOn':'2026-11-30',
        'sourceLicense':'ODbL-1.0','countries':{}}
    inventory = {'schemaVersion':1,'reviewedOn':'2026-11-30',
        'scope':'Actual provider availability, not proof of complete years or all schools.', 'countries':{}}
    for country in manifest['countries']:
        subdivisions = read(source, records[country,'Subdivisions'])
        groups = read(source, records[country,'Groups'])
        calendars = {kind:read(source, records[country,kind+'Holidays']) for kind in ['Public','School']}
        inventory['countries'][country] = {
            'public':{str(y):sum(x['startDate'] <= f'{y}-12-31' and x['endDate'] >= f'{y}-01-01'
                                for x in calendars['Public']) for y in [2026,2027,2028]},
            'school':{str(y):sum(x['startDate'] <= f'{y}-12-31' and x['endDate'] >= f'{y}-01-01'
                                for x in calendars['School']) for y in [2026,2027,2028]},
            'sourceSHA256':{kind:records[country,kind+'Holidays']['sha256'] for kind in ['Public','School']},
            'existingProductSchoolBlockYears':[2026,2027] if country == 'PL' else [],
        }
        if country not in NAMES:
            continue
        assert not groups, 'School groups need an explicit separate integration: '+country
        profile = {'displayName':NAMES[country], 'regions':[], 'regionNames':{}, 'regionParents':{}, 'nameFallbackLanguages':{},
            'allowAllRegions':False, 'sources':[records[country,'Subdivisions'], records[country,'Groups']]}
        def visit(rows, parents):
            for row in rows:
                code = row['code']
                assert re.fullmatch(country+r'-[A-Z0-9-]{1,60}',code)
                assert code not in profile['regionNames']
                names = {n['language'].lower():n['text'] for n in row['name']}
                assert names and all(isinstance(v,str) and 0 < len(v) <= 256 for v in names.values())
                for correction in corrections:
                    if correction['code'] != code:
                        continue
                    assert names[correction['language']] == correction['from']
                    assert names[correction['evidenceLanguage']] == correction['to']
                    names[correction['language']] = correction['to']
                    profile.setdefault('nameCorrections', []).append(correction)
                if 'en' not in names:
                    language = next(iter(names))
                    profile['nameFallbackLanguages'][code] = language
                    names['en'] = names[language]  # Original locality name, not an invented translation.
                # Parent labels distinguish same-named localities without changing
                # the actual provider code. The UI still filters by selected country.
                labels = {lang:' / '.join([profile['regionNames'][p].get(lang,profile['regionNames'][p]['en'])
                            for p in parents[-1:]]+[value]) for lang,value in names.items()}
                profile['regions'].append(code)
                profile['regionNames'][code] = labels
                profile['regionParents'][code] = list(reversed(parents))
                visit(row.get('children',[]), parents+[code])
        visit(subdivisions, [])
        if profile.get('nameCorrections'):
            profile['nameCorrections'] = [c for c in corrections if c['code'].startswith(country + '-')]
        known = set(profile['regions'])
        for rows in calendars.values():
            referenced = {ref['code'] for row in rows for ref in row.get('subdivisions',[])}
            assert referenced <= known, (country,referenced-known)
        profile['availability'] = inventory['countries'][country]
        registry['countries'][country] = profile
    assert set(registry['countries']) == set(NAMES)
    return registry, inventory, manifest

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture',type=Path,required=True)
    parser.add_argument('--product-root',type=Path,required=True)
    args=parser.parse_args()
    registry,inventory,manifest=build(args.capture)
    target=args.product_root/'contracts/holiday-provider-regions.json'
    target.write_text(json.dumps(registry,ensure_ascii=False,indent=2)+'\n')
    (HERE/'provider-availability.json').write_text(json.dumps(inventory,ensure_ascii=False,indent=2)+'\n')
    (HERE/'source-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    raw=HERE/'raw';raw.mkdir(exist_ok=True)
    for record in manifest['records']:
        original, target = args.capture / record['rawFile'], HERE / record['rawFile']
        if original.resolve() != target.resolve():
            shutil.copyfile(original, target)
    print(json.dumps({'countries':len(registry['countries']),
        'regions':sum(len(p['regions']) for p in registry['countries'].values()),
        'providerCountriesAudited':len(inventory['countries']),'actualHTTPResponses':142}))

if __name__=='__main__':main()
