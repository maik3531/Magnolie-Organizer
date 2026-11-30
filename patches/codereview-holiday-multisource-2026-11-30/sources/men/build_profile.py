#!/usr/bin/env python3
"""Convert verified MEN facts to the requested isolated routing source profile.

No product file is edited. Canonical revision: UTF-8 JSON, sorted keys,
ensure_ascii=False, separators=(',', ':'), no trailing newline.
"""
import copy
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NAMES = {
    'Zimowa przerwa świąteczna': {'pl': 'Zimowa przerwa świąteczna', 'en': 'Christmas break', 'de': 'Weihnachtsferien'},
    'Wiosenna przerwa świąteczna': {'pl': 'Wiosenna przerwa świąteczna', 'en': 'Spring break', 'de': 'Frühjahrsferien'},
    'Ferie letnie': {'pl': 'Ferie letnie', 'en': 'Summer holidays', 'de': 'Sommerferien'},
    'Ferie zimowe': {'pl': 'Ferie zimowe', 'en': 'Winter holidays', 'de': 'Winterferien'},
}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def record_id(row):
    first, second = row['schoolYear'].split('/')
    if '-winter-' in row['id']:
        group = row['id'].rsplit('-', 1)[1]
        return f'winter-{second}-group-{group}'
    kind = row['id'].rsplit('-', 1)[1]
    return f'{kind}-{first}-{second}'


def convert(row, regions):
    return {
        'country': 'PL', 'von': row['start'], 'bis': row['end'],
        'name': row['name'], 'names': NAMES[row['name']],
        'art': 'school-holiday', 'providerType': 'School',
        'temporalScope': 'FullDay', 'nationwide': row['regions'] == regions,
        'regions': row['regions'],
        'comment': 'MEN general public-school calendar, school year ' + row['schoolYear'] +
                   '. School-local additional days and exceptional school calendars are not covered.',
        'sourceRecordId': record_id(row), 'sourceIds': row['evidence'],
        'schoolYear': row['schoolYear'],
    }


def main():
    facts = json.loads((ROOT / 'source-facts.json').read_text())
    fact_results = json.loads((ROOT / 'verification.json').read_text())
    assert fact_results['ok'] and fact_results['dateFactsDoNotDependOnOpenHolidays']
    fact_hash = hashlib.sha256((ROOT / 'source-facts.json').read_bytes()).hexdigest()
    assert fact_results['sourceFactsSha256'] == fact_hash
    regions = [region['code'] for region in facts['regions']]
    sources = []
    for source in facts['sources']:
        item = {
            'id': source['id'], 'url': source['url'], 'sha256': source['sha256'],
            'fetchedAt': source['retrievedAt'], 'resolvedUrl': source['finalUrl'],
            'status': source['httpStatus'], 'bytes': source['bytes'],
            'mime': source['headers']['Content-Type'], 'rawFileIncluded': False,
            'publicationMode': 'Selected factual dates and source metadata only; original HTML, PDF, images and other assets are not redistributed.',
        }
        for key in ['publishedOrFileRevisionOn', 'dateBasis']:
            if key in source:
                item[key] = source[key]
        sources.append(item)
    calendar = {
        'regions': regions, 'publicYears': [], 'schoolYears': [2025, 2026, 2027, 2028],
        'publicCoverage': {}, 'schoolCoverage': {},
        'sources': sources,
        'entries': [convert(row, regions) for row in facts['rows']],
        'displayName': 'Poland',
        'sourceLabel': 'Ministerstwo Edukacji Narodowej (MEN) — general public-school calendar',
        'limitations': [
            'Standard public primary and secondary school holidays only. School-specific, art-school, independent-school and exceptional special/boarding-school calendars are not certified.',
            '2025 includes the December school break only. The 2025/26 and 2026/27 MEN school-year calendars are represented; years identify positive dated facts, not complete replacement coverage.',
            '2027 facts end on 31 August. No general calendar for the later part of 2027 is established by these sources.',
            '2028 contains only the three separately published winter holiday groups. No spring, summer or Christmas dates are inferred.',
            'School-local additional free days, examination-free days and final-class or adult-school end-of-lessons dates are excluded. No complete-year deletion or replacement authority is granted.',
            'The official December 2025 break ends on 31 December 2025. No extension to 1 January 2026 is inferred.',
        ],
        'attribution': facts['reuse']['attribution'],
        'reusePolicyUrl': facts['reuse']['policyUrl'],
    }
    encoded = canonical(calendar)
    revision = hashlib.sha256(encoded).hexdigest()
    profile = {
        'provider': 'official-catalog', 'country': 'PL', 'art': 'school-holiday',
        'status': 'verified', 'revision': revision, 'reviewedOn': facts['reviewedOn'],
        'requiresRegion': True, 'regions': regions, 'years': [2025, 2026, 2027, 2028],
        'scope': 'general-public-school', 'calendar': calendar,
    }
    checks = []
    def check(condition, label):
        assert condition, label
        checks.append(label)
    check(len(regions) == len(set(regions)) == 16, '16 exact existing province identifiers')
    check(len(calendar['entries']) == 15, '15 verified positive date intervals')
    check(calendar['publicCoverage'] == calendar['schoolCoverage'] == {}, 'No public or school deletion authority')
    check(calendar['publicYears'] == [], 'No public-holiday year claim')
    check(profile['scope'] == 'general-public-school' and profile['requiresRegion'], 'Explicit scope and required region')
    ids = [entry['sourceRecordId'] for entry in calendar['entries']]
    check(len(ids) == len(set(ids)), 'Unique source-local logical identities')
    for row, entry in zip(facts['rows'], calendar['entries']):
        check((entry['von'], entry['bis'], entry['regions']) == (row['start'], row['end'], row['regions']), 'Exact fact conversion ' + entry['sourceRecordId'])
        check(entry['art'] == 'school-holiday' and entry['providerType'] == 'School', 'School-only classification ' + entry['sourceRecordId'])
        check(set(entry['names']) == {'pl', 'en', 'de'}, 'PL/EN/DE display names ' + entry['sourceRecordId'])
        changed = copy.deepcopy(row)
        changed['start'] = '2040-01-01'
        changed['end'] = '2040-01-14'
        changed['name'] = 'A translated or revised display name'
        check(record_id(changed) == entry['sourceRecordId'], 'Record identity does not depend on dated bounds or display name ' + entry['sourceRecordId'])
    check(all(entry['sourceRecordId'].startswith('winter-2028-') for entry in calendar['entries'] if entry['von'].startswith('2028')), '2028 winter evidence only')
    check(not any(entry['von'] > '2027-08-31' and entry['von'] < '2028-01-01' for entry in calendar['entries']), 'Late 2027 not inferred')
    check(all(not source['rawFileIncluded'] and 'rawPath' not in source for source in sources), 'Original source assets are not marked for publication')
    (ROOT / 'source-profile.json').write_text(json.dumps(profile, ensure_ascii=False, indent=2) + '\n')
    (ROOT / 'canonical-calendar.json').write_bytes(encoded)
    result = {
        'ok': True, 'checks': len(checks), 'checkDescriptions': checks,
        'calendarRevision': revision, 'sourceFactsSha256': fact_hash,
        'sourceProfileSha256': hashlib.sha256((ROOT / 'source-profile.json').read_bytes()).hexdigest(),
        'canonicalization': "UTF-8 JSON, ensure_ascii=False, sort_keys=True, separators=(',', ':'), no trailing newline",
        'productFilesWritten': False, 'nativeOrProductExecution': False,
    }
    (ROOT / 'profile-verification.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({key: value for key, value in result.items() if key != 'checkDescriptions'}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
