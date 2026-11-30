#!/usr/bin/env python3
"""Independently validate the four-country regional shard.

The semantic oracle is a separate, literal transcription of selected official
source facts. This module does not import the catalog builder or the private
extraction script. The tests also reject deliberately corrupted calendars.
"""
from __future__ import annotations

import argparse
from collections import Counter
import copy
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent
CATALOG = 'holiday-official-catalog.anglophone-regional.json'
COUNTRIES = {'CA', 'AU', 'NZ', 'US'}
NEW_COUNTS = {'CA': 89, 'AU': 5, 'NZ': 0, 'US': 8}
CANADIAN_JURISDICTIONS = {'AB', 'BC', 'MB', 'NB', 'NL', 'NS', 'NT', 'NU', 'ON', 'PE', 'QC', 'SK', 'YT'}
AU_PARENTS = {
    'AU-ACT-NEW-STUDENTS': ['AU-ACT'],
    'AU-ACT-CONTINUING': ['AU-ACT'],
    'AU-NT-GUNBALANYA': ['AU-NT'],
    'AU-TAS-NORTH-K10': ['AU-TAS'],
    'AU-TAS-SOUTH-K10': ['AU-TAS'],
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def decode(path):
    return json.loads(path.read_text(encoding='utf-8'))


def matches(countries, region, day, provider='School', temporal='FullDay'):
    return [e for e in countries[region[:2]]['entries']
            if region in e['regions'] and e['providerType'] == provider
            and e.get('temporalScope', 'FullDay') == temporal
            and e['von'] <= day <= e['bis']]


def semantic_checks(catalog, oracle):
    countries = catalog['countries']
    for case in oracle['cases']:
        region = case['region']
        require(region in countries[region[:2]]['regions'], f"Oracle region absent: {case['id']}")
        found = matches(countries, region, case['date'], case.get('providerType', 'School'), case.get('temporalScope', 'FullDay'))
        if case.get('sourceId'):
            found = [e for e in found if case['sourceId'] in e['sourceIds']]
        if case.get('exactInterval'):
            found = [e for e in found if [e['von'], e['bis']] == case['exactInterval']]
        require(bool(found) == case['present'],
                f"Oracle {case['id']}: {region} {case['date']} expected present={case['present']}")
    return len(oracle['cases'])


def structural_checks(catalog, baseline, facts, sources):
    require(catalog['schemaVersion'] == 2, 'schemaVersion must be 2')
    require(set(catalog['countries']) == COUNTRIES, 'Shard must contain exactly CA, AU, NZ and US')
    source_map = {s['id']: s for s in sources['sources']}
    require(len(source_map) == len(sources['sources']) == 51, 'Expected 51 distinct new sources')
    definitions = {d['id']: d for d in facts['regionDefinitions']}
    require(len(definitions) == len(facts['regionDefinitions']) == 102, 'Expected 102 distinct new region definitions')
    require(len(facts['entries']) == 1232, 'Expected 1232 reviewed positive facts')
    fact_ids = {e['regionalFactId'] for e in facts['entries']}
    require(len(fact_ids) == 1232, 'Fact identifiers must be unique')
    counts = {}
    addition_ids = []
    marker_checks = derivation_checks = partday_checks = 0
    for code, country in catalog['countries'].items():
        original = baseline['countries'][code]
        old_regions = set(original['regions'])
        regions = set(country['regions'])
        require(len(regions) == len(country['regions']), f'{code}: duplicate region')
        require(old_regions <= regions, f'{code}: baseline region removed')
        new_regions = regions - old_regions
        require(len(new_regions) == NEW_COUNTS[code], f'{code}: unexpected region count')
        require(new_regions == {r for r, d in definitions.items() if d['country'] == code}, f'{code}: region definition mismatch')
        require(country['allowAllRegions'] is False and country['nationalOnly'] is False, f'{code}: selector isolation lost')
        require(country['coverageStatus'] == 'partial', f'{code}: completeness overstatement')
        require(country['mutuallyExclusiveRegions'] == [country['regions']], f'{code}: alternatives may not be combined')
        require(country['publicYears'] == original['publicYears'], f'{code}: public years expanded without review')
        old_entries = Counter(canonical(e) for e in original['entries'])
        all_entries = Counter(canonical(e) for e in country['entries'])
        require(not old_entries - all_entries, f'{code}: baseline entries modified or removed')
        required_facts = Counter(canonical(e) for e in facts['entries'] if e['country'] == code)
        require(not required_facts - all_entries, f'{code}: reviewed facts missing or altered')
        require(all(n == 1 for n in all_entries.values()), f'{code}: duplicate entry')
        country_sources = {s['id']: s for s in country['sources'] if 'id' in s}
        require(len(country_sources) == len([s for s in country['sources'] if 'id' in s]), f'{code}: duplicate source id')
        for source in original['sources']:
            require(source in country['sources'], f'{code}: baseline source metadata changed')
        for source_id, source in country_sources.items():
            if source_id in source_map:
                require(source == source_map[source_id], f'{code}: source metadata differs from manifest')
        for region in old_regions:
            require(country['publicCoverage'][region] == original['publicCoverage'][region], f'{region}: old publicCoverage changed')
            require(country['schoolCoverage'].get(region) == original['schoolCoverage'].get(region), f'{region}: old schoolCoverage changed')
        for region in new_regions:
            require(country['publicCoverage'][region] == [] and country['schoolCoverage'][region] == [], f'{region}: unsafe annual replacement authority')
            require({'en', 'de'} <= set(country['regionNames'][region]), f'{region}: EN/DE names missing')
            require(all(country['regionNames'][region].values()), f'{region}: blank localized name')
            require(country['regionNames'][region] == definitions[region]['names'], f'{region}: names differ from approved scope')
            require({'en', 'de'} <= set(country['scopeNoticeMaps'][region]), f'{region}: scope notices missing')
            parents = country['publicParentRegions'][region]
            require(parents == definitions[region]['publicParentRegions'], f'{region}: source/public scope mismatch')
            require(set(parents) <= old_regions, f'{region}: unknown or recursive public parent')
            if code == 'CA':
                require(parents == ['-'.join(region.split('-')[:2])], f'{region}: wrong Canadian public jurisdiction')
                require('fr' in country['regionNames'][region], f'{region}: French name missing')
            elif code == 'AU':
                require(parents == AU_PARENTS[region], f'{region}: incompatible Australian public calendar')
            else:
                require(code == 'US' and parents == [], f'{region}: student calendar must not inherit US-FED')
            require(any(region in e['regions'] and e.get('regionalFactId') for e in country['entries']), f'{region}: label-only expansion')
        additions = [json.loads(raw) for raw, n in (all_entries - old_entries).items() for _ in range(n)]
        for e in country['entries']:
            start, end = date.fromisoformat(e['von']), date.fromisoformat(e['bis'])
            require(start <= end, f'{code}: reversed interval')
            require(e['country'] == code, f'{code}: entry has wrong country')
            require(e['regions'] and len(e['regions']) == len(set(e['regions'])) and set(e['regions']) <= regions, f'{code}: invalid entry regions')
            if canonical(e) not in old_entries or e.get('sourceIds'):
                require(e.get('sourceIds') and set(e['sourceIds']) <= set(country_sources), f'{code}: unresolved source')
        for e in additions:
            require(e['nationwide'] is False and e['art'] == 'school-holiday', f'{code}: school facts promoted to nationwide/public dates')
            require(e['providerType'] in {'School', 'BackToSchool', 'EndOfLessons'}, f'{code}: unsupported new provider')
            require(e['temporalScope'] in {'FullDay', 'PartDay'}, f'{code}: unsupported new temporal scope')
            if e.get('regionalFactId'):
                addition_ids.append(e['regionalFactId'])
            if e['providerType'] != 'School':
                require(e['von'] == e['bis'], 'School marker must be a single date')
                require(e['temporalScope'] == 'FullDay', 'Date marker must not encode an invented partial absence')
                for region in e['regions']:
                    require(not matches(catalog['countries'], region, e['von']), f"{region}: student marker also full-day closure on {e['von']}")
                    marker_checks += 1
            if e['temporalScope'] == 'PartDay':
                require(e['providerType'] == 'School' and e['von'] == e['bis'], 'Part-day event became a range or non-school marker')
                for region in e['regions']:
                    require(not matches(catalog['countries'], region, e['von']), f"{region}: partial day also full-day closure")
                partday_checks += 1
            if d := e.get('derivation'):
                if d['method'] == 'between-published-student-term-boundaries':
                    require(date.fromisoformat(e['von']) == date.fromisoformat(d['lastStudentDay']) + timedelta(days=1), 'Derived vacation includes final student day')
                    require(date.fromisoformat(e['bis']) == date.fromisoformat(d['nextStudentDay']) - timedelta(days=1), 'Derived vacation includes returning student day')
                elif d['method'] == 'published-break-start-and-return':
                    require(e['von'] == d['publishedStart'], 'Published break start altered')
                    require(date.fromisoformat(e['bis']) == date.fromisoformat(d['nextStudentDay']) - timedelta(days=1), 'Published-start vacation includes returning student day')
                else:
                    raise AssertionError('Unknown derivation method')
                derivation_checks += 1
        represented = {int(y) for e in country['entries'] if e['providerType'] in {'School', 'BackToSchool', 'EndOfLessons'} for y in range(int(e['von'][:4]), int(e['bis'][:4]) + 1)}
        require(set(country['schoolYears']) == set(original['schoolYears']) | represented, f'{code}: school year inventory inconsistent')
        counts[code] = {'regions': len(regions), 'newRegions': len(new_regions), 'entries': len(country['entries']), 'addedEntries': len(additions)}
    require(set(addition_ids) == fact_ids and len(addition_ids) == 1232, 'Fact ids missing or duplicated')
    require({r.split('-')[1] for r in definitions if r.startswith('CA-')} == CANADIAN_JURISDICTIONS, 'Not all 13 Canadian jurisdictions have actual school scopes')
    require(len([r for r in definitions if r.startswith('CA-NU-')]) == 46, 'Nunavut school count wrong')
    require(len([r for r in definitions if r.startswith('CA-YT-')]) == 20, 'Yukon scope count wrong')
    require(sum(c['addedEntries'] for c in counts.values()) == 1244, 'Expected 1232 new facts plus 12 compatible baseline break copies')
    require(partday_checks == 31, 'Expected 31 explicitly part-day records')
    return {'countries': counts, 'newFacts': len(fact_ids), 'compatibleBaselineBreakCopies': 12,
            'markerRegionDateChecks': marker_checks, 'derivedIntervals': derivation_checks,
            'partDayRecords': partday_checks}


def source_checks(sources, private_captures):
    verified = 0
    indexed = []
    for source in sources['sources']:
        require(source['url'].startswith('https://'), 'Non-HTTPS source')
        require(re.fullmatch('[0-9a-f]{64}', source['sha256']) is not None, 'Invalid source digest')
        require(source['bytes'] > 0 and source['rawFileIncluded'] is False, 'Invalid redistribution/source record')
        require(source['fetchedAt'] and source['publicationMode'], 'Capture metadata incomplete')
        if source['status'] == 'indexed-response':
            indexed.append(source['id'])
            require(source['captureKind'] == 'official-page-indexed-search-response', 'Indexed capture mislabeled')
            require(source.get('originFetchedAt') is None, 'Unknown origin retrieval time invented')
            require(source['rawFile'].endswith('.json'), 'Indexed source must hash the response, not unavailable origin HTML')
        else:
            require(source['status'] == 200, 'Failed source represented as directly captured')
        if private_captures:
            raw = private_captures / Path(source['rawFile']).name
            require(raw.is_file(), f"Private capture missing: {source['id']}")
            require(sha(raw) == source['sha256'] and raw.stat().st_size == source['bytes'], f"Capture hash mismatch: {source['id']}")
            if raw.suffix == '.pdf':
                require(raw.read_bytes().startswith(b'%PDF-'), f"Not a PDF: {source['id']}")
            elif raw.suffix == '.html':
                body = raw.read_text(errors='replace')
                titles = re.findall(r'<title[^>]*>(.*?)</title>', body, re.S | re.I)
                require(titles, f"Missing page title: {source['id']}")
                require(not any(re.search(r'Verifying your browser|Access denied|Just a moment', title, re.I) for title in titles), f"Challenge page represented as source: {source['id']}")
            else:
                decode(raw)
            verified += 1
    require(set(indexed) == {'ca-pe-2026-27', 'ca-nl-schools-2026-27'}, 'Unexpected indexed-source set')
    return {'manifestRecords': len(sources['sources']), 'privateCaptureHashesVerified': verified,
            'indexedOfficialResponses': indexed,
            'originBodyVerifiedForIndexedSources': False,
            'liveHttpRevalidationPerformed': False}


def mutation_checks(catalog, baseline, facts, sources, oracle):
    mutations = []

    def reject(name, change, semantic_only=False):
        altered = copy.deepcopy(catalog)
        change(altered)
        try:
            if not semantic_only:
                structural_checks(altered, baseline, facts, sources)
            semantic_checks(altered, oracle)
        except AssertionError as error:
            mutations.append({'case': name, 'rejected': True, 'reason': str(error)})
        else:
            raise AssertionError('Mutation was not rejected: ' + name)

    def insert(c, region, day):
        e = copy.deepcopy(next(e for e in c['countries'][region[:2]]['entries'] if e.get('regionalFactId') and region in e['regions'] and e['providerType'] == 'School'))
        e.update(von=day, bis=day, regions=[region], temporalScope='FullDay')
        e.pop('derivation', None)
        c['countries'][region[:2]]['entries'].append(e)

    def change_event(c, region, day, field, value, provider='School', temporal=None):
        candidates = [e for e in c['countries'][region[:2]]['entries'] if e.get('regionalFactId') and region in e['regions'] and e['providerType'] == provider and e['von'] <= day <= e['bis'] and (temporal is None or e['temporalScope'] == temporal)]
        require(len(candidates) == 1, f'Mutation target ambiguous: {region}, {day}')
        candidates[0][field] = value

    reject('NYC remote-instruction election day changed to holiday', lambda c: insert(c, 'US-NY-NYCPS-ELEMENTARY-PREK', '2026-11-03'), True)
    reject('NYC inherits federal-employee calendar', lambda c: c['countries']['US']['publicParentRegions'].__setitem__('US-NY-NYCPS-ELEMENTARY-PREK', ['US-FED']))
    reject('NYC federal Juneteenth observation imposed on students', lambda c: insert(c, 'US-NY-NYCPS-HIGH-6-12', '2027-06-18'), True)
    reject('NYC early dismissal promoted to a full day', lambda c: change_event(c, 'US-NY-NYCPS-ELEMENTARY-PREK', '2027-03-03', 'temporalScope', 'FullDay'), True)
    reject('Nunavut winter break includes the returning student day', lambda c: change_event(c, 'CA-NU-QARMARTALIK-SCHOOL', '2027-01-05', 'bis', '2027-01-06'), True)
    reject('Tasmania southern professional day applied in north', lambda c: insert(c, 'AU-TAS-NORTH-K10', '2027-10-22'), True)
    reject('Gunbalanya merged into standard NT calendar', lambda c: insert(c, 'AU-NT-GUNBALANYA', '2027-01-06'), True)
    reject('ACT continuing-student first day collapsed onto new-student first day', lambda c: change_event(c, 'AU-ACT-CONTINUING', '2027-02-01', 'bis', '2027-01-31'), True)
    reject('NB pilot closure leaked into standard K8', lambda c: insert(c, 'CA-NB-ASDE-STANDARD-K8', '2027-01-04'), True)
    reject('Chicago preschool first student marker changed to a closure', lambda c: change_event(c, 'US-IL-CPS-PREK', '2026-08-25', 'providerType', 'School', 'BackToSchool'), True)
    reject('Partial school-year scope promoted to replaceable complete year', lambda c: c['countries']['CA']['schoolCoverage'].__setitem__('CA-ON-TDSB-ELEMENTARY', [2027]))
    reject('Unverified 2028 public-holiday year promoted', lambda c: c['countries']['AU']['publicYears'].append(2028))
    return mutations


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-catalog', type=Path, required=True)
    parser.add_argument('--catalog', type=Path, default=ROOT / CATALOG)
    parser.add_argument('--private-captures', type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    started = time.monotonic()
    facts, sources, oracle = (decode(ROOT / name) for name in ('regional-facts.json', 'sources.json', 'semantic-oracle.json'))
    baseline, catalog = decode(args.base_catalog), decode(args.catalog)
    require(sha(args.base_catalog) == facts['baselineSha256'], 'Wrong baseline bytes')
    stats = structural_checks(catalog, baseline, facts, sources)
    stats['literalSemanticCases'] = semantic_checks(catalog, oracle)
    source_result = source_checks(sources, args.private_captures)
    mutations = mutation_checks(catalog, baseline, facts, sources, oracle)
    with tempfile.TemporaryDirectory(prefix='anglophone-verify-') as temporary:
        rebuilt = Path(temporary) / 'catalog.json'
        subprocess.run([sys.executable, str(ROOT / 'build_catalog.py'), '--base-catalog', str(args.base_catalog), '--output', str(rebuilt)], check=True, capture_output=True, text=True)
        require(rebuilt.read_bytes() == args.catalog.read_bytes(), 'Rebuild differs from reviewed shard bytes')
    report = {'result': 'PASS', 'reviewedOn': '2026-11-30',
              'baselineSha256': sha(args.base_catalog), 'catalogSha256': sha(args.catalog),
              'inputHashes': {name: sha(ROOT / name) for name in ('build_catalog.py', 'verify_catalog.py', 'regional-facts.json', 'sources.json', 'semantic-oracle.json')},
              'checks': stats, 'sources': source_result, 'mutationCases': mutations,
              'byteIdenticalRebuild': True, 'durationSeconds': round(time.monotonic() - started, 3),
              'limitations': ['Selected source-fact oracle and structural/boundary tests; not an exhaustive second independent factual audit of every source cell.',
                              'Source captures were obtained for this review; this verifier performs no live HTTP requests.',
                              'No product generator, GUI, native application, device, installed package or integration CI execution is claimed by this shard verifier.',
                              'New scope completeness stays empty; all remaining coverage work is tracked in monitoring-gaps.json.']}
    if args.report:
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
