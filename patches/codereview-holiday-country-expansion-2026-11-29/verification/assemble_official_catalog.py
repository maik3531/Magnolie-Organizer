#!/usr/bin/env python3
"""Assemble reviewed official year manifests, without network or date inference."""
import argparse
import hashlib
import json
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--us-gb-dir', type=Path, required=True)
parser.add_argument('--ru-tr-dir', type=Path, required=True)
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args()
regions = {'US':['US-FED'], 'GB':['GB-ENG','GB-WLS','GB-SCT','GB-NIR'], 'RU':[], 'TR':[]}
result = {'schemaVersion':1, 'reviewedOn':'2026-11-29', 'countries':{}}
for country in regions:
    years = [2026,2027,2028] if country in ('US','GB') else [2026,2027]
    profile = {'regions':regions[country], 'publicYears':years, 'schoolYears':[],
               'sources':[], 'yearManifests':[], 'entries':[], 'workingDayOverrides':[], 'limitations':[]}
    known_sources = set()
    for year in years:
        file = (args.us_gb_dir / f'{country}-{year}.json') if country in ('US','GB') else (args.ru_tr_dir / f'official-{country}-{year}.json')
        original = json.loads(file.read_text())
        assert original['country']==country and original['year']==year
        if country in ('US','GB'):
            assert original['verifiedScope']['completeWithinPublishedSource'] is True
        else:
            assert original['coverage']['public']['complete'] is True
        profile['yearManifests'].append({'year':year,'file':file.name,
            'sha256':hashlib.sha256(file.read_bytes()).hexdigest(),
            'verifiedScope':original.get('verifiedScope',original.get('coverage'))})
        for source in original['sources']:
            identity = (source['url'],source['sha256'])
            if identity not in known_sources:
                profile['sources'].append(source); known_sources.add(identity)
        for row in original['entries']:
            row = dict(row, country=country)
            if country=='US':
                # A federal-employment scope is not a state and is never an
                # assertion that all US employers observe the OPM schedule.
                row.update(nationwide=False, regions=['US-FED'])
            profile['entries'].append(row)
        profile['workingDayOverrides'].extend(original.get('workingDayOverrides',[]))
        for text in original.get('limitations',[]):
            if text not in profile['limitations']: profile['limitations'].append(text)
    if country=='US':
        profile['limitations'] = ['US-FED is an explicitly selected federal-employment calendar for a Monday–Friday schedule, not an ISO state subdivision.',
          'Country-only display is informational; state/local holidays, private employment and school calendars are not covered.']
    if country=='GB':
        profile['limitations'] = ['GOV.UK bank holidays for the four constituent countries, including substitute and exceptional dates.',
          'No nationwide school calendar or local public-holiday additions are certified.']
    profile['entries'].sort(key=lambda r:(r['von'],r['bis'],r['name'],','.join(r['regions'])))
    result['countries'][country] = profile
args.output.parent.mkdir(parents=True,exist_ok=True)
args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'output':str(args.output),'countries':{k:len(v['entries']) for k,v in result['countries'].items()}}))
