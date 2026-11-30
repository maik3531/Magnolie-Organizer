#!/usr/bin/env python3
"""Apply reviewed regional facts to the pinned four-country baseline.

No HTTP access, holiday extrapolation or school-year completeness promotion.
Raw official pages/PDFs are deliberately not distributed with this package.
"""
from __future__ import annotations
import argparse
import copy
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUTPUT = 'holiday-official-catalog.anglophone-regional.json'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-catalog', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=ROOT / OUTPUT)
    args = parser.parse_args()
    facts = json.loads((ROOT / 'regional-facts.json').read_text())
    raw = args.base_catalog.read_bytes()
    expected = facts['baselineSha256']
    actual = hashlib.sha256(raw).hexdigest()
    if actual != expected:
        raise SystemExit(f'Baseline mismatch: expected {expected}, got {actual}')
    baseline = json.loads(raw)
    assert baseline['schemaVersion'] == 2
    countries = {c: copy.deepcopy(baseline['countries'][c]) for c in ('CA', 'AU', 'NZ', 'US')}
    sources = json.loads((ROOT / 'sources.json').read_text())['sources']
    source_by_id = {s['id']: s for s in sources}
    assert len(source_by_id) == len(sources)
    for code, country in countries.items():
        country['publicParentRegions'] = copy.deepcopy(country.get('publicParentRegions', {}))
        country.setdefault('regionNames', {})
        country.setdefault('scopeNoticeMaps', {})
        country.setdefault('schoolCoverage', {})
        country['coverageStatus'] = 'partial'
        country['nationalOnly'] = False
        country['allowAllRegions'] = False
        country['sourceGroup'] = 'anglophone-regional'
        updates = facts['countryUpdates'][code]
        country['sourceNoticeMaps'] = updates['sourceNoticeMaps']
        country['sourceLabel'] = updates['sourceLabel']
        if code == 'US':
            country['limitations'] = updates['limitations']
            country['regionNames']['US-FED'].update({
                'en': 'Federal employees (Monday–Friday)',
                'de': 'Bundesbedienstete (Montag bis Freitag)',
                'es': 'Empleados federales (lunes a viernes)'})
        else:
            superseded = updates.get('supersededLimitations', [])
            assert set(superseded) <= set(country['limitations'])
            country['limitations'] = [line for line in country['limitations'] if line not in superseded]
            country['limitations'].extend(updates['limitations'])
    for definition in facts['regionDefinitions']:
        code, region = definition['country'], definition['id']
        country = countries[code]
        assert region not in country['regions'], region
        assert set(definition['publicParentRegions']) <= set(country['regions'])
        assert {'en', 'de'} <= set(definition['names'])
        country['regions'].append(region)
        country['regionNames'][region] = definition['names']
        country['scopeNoticeMaps'][region] = definition['notices']
        country['publicParentRegions'][region] = definition['publicParentRegions']
        # Positive facts and matching public-date parents do not authorize replacing
        # a user's complete year. Every newly introduced scope starts partial.
        country['publicCoverage'][region] = []
        country['schoolCoverage'][region] = []
    for rule in facts['copyExistingSchoolFacts']:
        country = countries[rule['country']]
        for original in baseline['countries'][rule['country']]['entries']:
            if original['providerType'] == 'School' and rule['fromRegion'] in original['regions']:
                entry = copy.deepcopy(original)
                entry['regions'] = rule['toRegions']
                entry['nationwide'] = False
                entry['calendarScope'] = rule['calendarScope']
                entry['comment'] += ' Copied only to the explicitly named compatible school scopes.'
                country['entries'].append(entry)
    for entry in facts['entries']:
        country = countries[entry['country']]
        assert set(entry['regions']) <= set(country['regions'])
        assert entry['sourceIds'] and set(entry['sourceIds']) <= set(source_by_id)
        country['entries'].append(entry)
    for code, country in countries.items():
        used = {sid for e in facts['entries'] if e['country'] == code for sid in e['sourceIds']}
        used.update(sid for d in facts['regionDefinitions'] if d['country'] == code for sid in d['sourceIds'])
        existing_ids = {s.get('id') for s in country['sources']}
        assert not used & existing_ids, (code, used & existing_ids)
        country['sources'].extend(copy.deepcopy(source_by_id[sid]) for sid in sorted(used))
        country['schoolYears'] = sorted(set(country['schoolYears']) | {
            year for e in country['entries'] if e['providerType'] in ('School', 'BackToSchool', 'EndOfLessons')
            for year in range(int(e['von'][:4]), int(e['bis'][:4]) + 1)})
        country['entries'].sort(key=lambda e: (e['von'], e['bis'], e['providerType'], tuple(e['regions']), e['name']))
        # The UI permits one exact scope, not a union of alternatives.
        country['mutuallyExclusiveRegions'] = [country['regions'][:]]
    output = {'schemaVersion': 2, 'reviewedOn': facts['reviewedOn'], 'countries': countries}
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'output': args.output.name, 'sha256': hashlib.sha256(args.output.read_bytes()).hexdigest(),
                      'newRegions': len(facts['regionDefinitions']), 'newEntries': len(facts['entries']),
                      'countries': {c: {'regions': len(d['regions']), 'entries': len(d['entries'])}
                                    for c, d in countries.items()}}, indent=2))


if __name__ == '__main__':
    main()
