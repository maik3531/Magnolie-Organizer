#!/usr/bin/env python3
"""Independent mutation and generated-output checks for the #860 routing change.

Usage: python3 verify_generator.py /path/to/Magnolie-Organizer [--baseline-source FILE]
Does not change product or test files.
"""
import argparse
import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('repository', type=Path)
baseline = parser.add_mutually_exclusive_group()
baseline.add_argument('--baseline-source', type=Path, help='Frozen pre-change generated Python data source')
baseline.add_argument('--baseline-ref', default='HEAD', help='Git baseline when --baseline-source is absent (default HEAD)')
args = parser.parse_args()
ROOT = args.repository.resolve()
OUT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('holiday_generator_under_test', ROOT / 'tools/generate_holiday_catalog.py')
generator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(generator)
catalog, legacy_count = generator.validated_catalog()
provider = json.loads(generator.PROVIDER_REGIONS_SOURCE.read_text())
routing = json.loads(generator.ROUTING_SOURCE.read_text())
checks = []
mutations = []


def require(condition, label):
    if not condition:
        raise AssertionError(label)
    checks.append(label)


def revision(calendar):
    return hashlib.sha256(json.dumps(calendar, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def source(value):
    return value['sources']['pl-men-general']


def calendar(value):
    return source(value)['calendar']


def mutate(label, change, rehash=True):
    value = copy.deepcopy(routing)
    change(value)
    if rehash:
        for item in value['sources'].values():
            item['revision'] = revision(item['calendar'])
    try:
        generator.validated_routing(catalog, provider, value)
    except (AssertionError, TypeError, ValueError, KeyError):
        mutations.append({'case': label, 'rejected': True})
    else:
        raise AssertionError('Mutation accepted: ' + label)


require(generator.validated_routing(catalog, provider, routing) == routing, 'Reviewed profile validates')
sys.path.insert(0, str(ROOT / 'magnolie-organizer/bin'))
import magnolie_holiday_catalog as runtime
for status in ['verified', 'blocked', 'unverified', 'retired']:
    candidate = copy.deepcopy(routing)
    source(candidate)['status'] = status
    require(generator.validated_routing(catalog, provider, candidate) == candidate,
            'Policy remains valid with status ' + status)
    selected = runtime.routed_holidays('PL', [('PL-DS', 'Lower Silesia')], [2026], True,
                                      routing_json=json.dumps(candidate))
    require(selected['managedKinds'] == {'school-holiday'}, 'Policy keeps ownership with status ' + status)
    require(bool(selected['feiertage']) == (status == 'verified'), 'Only verified status produces dated facts: ' + status)


def rename(value, key):
    item = value['sources'].pop('pl-men-general')
    value['sources'][key] = item
    value['policies'][0]['sources'] = [key]


for label, key in [('empty', ''), ('129 ASCII characters', 'a' * 129), ('non-ASCII', 'men-ź'), ('separator injection', 'men|other')]:
    mutate('source ID ' + label, lambda value, key=key: rename(value, key))
maximum = copy.deepcopy(routing)
rename(maximum, 'a' * 128)
require(generator.validated_routing(catalog, provider, maximum) == maximum, '128 ASCII character source ID is accepted')
mutate('wrong canonical revision', lambda value: source(value).update(revision='0' * 64), rehash=False)
mutate('nonhex canonical revision', lambda value: source(value).update(revision='g' * 64), rehash=False)
mutate('uppercase canonical revision', lambda value: source(value).update(revision=source(value)['revision'].upper()), rehash=False)
mutate('non-ASCII scope ID', lambda value: source(value).update(scope='szkoła'))
mutate('foreign row country', lambda value: calendar(value)['entries'][0].update(country='CZ'))
mutate('foreign row region', lambda value: calendar(value)['entries'][0].update(regions=['DE-SN']))
mutate('duplicate row region', lambda value: calendar(value)['entries'][0]['regions'].append('PL-DS'))
mutate('false nationwide scope', lambda value: calendar(value)['entries'][0].update(regions=['PL-DS']))
mutate('empty required-region row', lambda value: calendar(value)['entries'][0].update(regions=[]))
mutate('public kind in school source', lambda value: calendar(value)['entries'][0].update(art='public-holiday'))
mutate('public provider type in school source', lambda value: calendar(value)['entries'][0].update(providerType='Public'))
mutate('unpublished 2029 row', lambda value: calendar(value)['entries'][0].update(von='2029-01-01', bis='2029-01-02'))
mutate('reversed interval', lambda value: calendar(value)['entries'][0].update(von='2025-12-31', bis='2025-12-22'))
mutate('duplicate logical record ID', lambda value: calendar(value)['entries'][1].update(sourceRecordId=calendar(value)['entries'][0]['sourceRecordId']))
mutate('invalid logical record ID', lambda value: calendar(value)['entries'][0].update(sourceRecordId='men record'))
mutate('school-year deletion grant', lambda value: calendar(value)['schoolCoverage'].update({'PL-DS': [2026]}))
mutate('public-year deletion grant in school source', lambda value: calendar(value)['publicCoverage'].update({'PL-DS': [2026]}))
mutate('unknown evidence source', lambda value: calendar(value)['entries'][0].update(sourceIds=['invented']))
mutate('invalid evidence SHA', lambda value: calendar(value)['sources'][0].update(sha256='not-a-sha'))
mutate('missing province name', lambda value: source(value)['regionNames'].pop('PL-DS'))
mutate('foreign parent region', lambda value: source(value)['regionParents']['PL-DS'].append('DE-SN'))
mutate('policy country mismatch', lambda value: value['policies'][0].update(country='DE'))
mutate('policy kind mismatch', lambda value: value['policies'][0].update(art='public-holiday'))
mutate('duplicate policy', lambda value: value['policies'].append(copy.deepcopy(value['policies'][0])))
mutate('unknown policy source', lambda value: value['policies'][0].update(sources=['missing']))
mutate('duplicate policy source', lambda value: value['policies'][0]['sources'].append('pl-men-general'))


def add_unrepresented_year(value):
    source(value)['years'].append(2029)
    calendar(value)['schoolYears'].append(2029)


mutate('advertised year without positive facts', add_unrepresented_year)
not_selected = copy.deepcopy(routing)
not_selected['sources']['pending-review'] = copy.deepcopy(source(not_selected))
not_selected['sources']['pending-review']['status'] = 'unverified'
require(generator.validated_routing(catalog, provider, not_selected) == not_selected,
        'An unselected unverified registry record grants no selection')

generated = generator.generated_files(catalog)
require(len(generated) == 10, 'Existing ten generated destinations retained')
for relative, content in generated.items():
    require((ROOT / relative).read_text() == content, 'Generated output current: ' + relative)


def literal(text, name):
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == name for target in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError('Missing literal ' + name)


python_path = 'magnolie-organizer/bin/magnolie_holiday_catalog_data.py'
current_python = (ROOT / python_path).read_text()
old_python = args.baseline_source.read_text() if args.baseline_source else subprocess.run(
    ['git', 'show', args.baseline_ref + ':' + python_path], cwd=ROOT, check=True, text=True, capture_output=True).stdout
require(literal(current_python, 'CATALOG_JSON') == literal(old_python, 'CATALOG_JSON'), 'Legacy CATALOG_JSON exact bytes unchanged')
require(literal(current_python, 'COUNTRY_REGIONS') == literal(old_python, 'COUNTRY_REGIONS'), 'Legacy official country/region registry unchanged')
require(json.loads(literal(current_python, 'ROUTING_JSON')) == routing, 'Python carries exact routing contract')
old_regions, new_regions = literal(old_python, 'PROVIDER_REGIONS'), literal(current_python, 'PROVIDER_REGIONS')
require(all(new_regions.get(country) == regions for country, regions in old_regions.items()), 'Existing provider regions unchanged')
require(set(new_regions) - set(old_regions) == {'PL'}, 'Only PL added to generated provider registry')
require(new_regions['PL'] == source(routing)['regions'], 'PL setup registry carries exact 16 scopes')
require(len(literal(current_python, 'PROVIDER_REGION_NAMES')['PL']) == 16, 'PL setup registry carries 16 names')
import magnolie_setup_ui as setup
require(sum(len(rows) for rows in setup.REGIONS_BY_COUNTRY.values()) == 861, 'Native setup exposes exactly 861 geographic choices')
require(sum(len(rows) for rows in setup.PROVIDER_REGION_NAMES.values()) == 810, 'Native setup exposes original 794 provider choices plus 16 Polish provinces')
require(all(setup.school_holiday_region('PL', code)[0] == code and setup.school_holiday_region('PL', name)[0] == code
            for code, name in setup.PROVIDER_REGION_NAMES['PL']), 'Every Polish code and source name survives setup normalization')
require(all(setup.school_holiday_region('DE', code) == ('', '') for code, _ in setup.PROVIDER_REGION_NAMES['PL'])
        and setup.school_holiday_region('PL', 'DE-SN') == ('', '')
        and setup.school_holiday_region('PL', 'PL-UNREVIEWED') == ('', ''), 'Native setup rejects foreign and unknown Polish selections')

for relative in ['magnolie-organizer/web/anwendung.js', 'magnolie-organizer-windows/app/web/anwendung.js']:
    text = (ROOT / relative).read_text()
    pattern = r'^  const holidaySourceRouting = Object.freeze\((.+)\);$'
    matches = re.findall(pattern, text, re.MULTILINE)
    require(len(matches) == 1, 'One routing metadata constant: ' + relative)
    metadata = json.loads(matches[0])
    require(metadata['policies'] == routing['policies'], 'JS policy exact: ' + relative)
    require(all('calendar' not in item for item in metadata['sources'].values()), 'No dated calendar embedded in JS: ' + relative)
    rows = re.findall(r'^    \{ code: "PL", name: msgid\([^\n]+$', text, re.MULTILINE)
    require(len(rows) == 1, 'One existing PL country row: ' + relative)
    regions, _ = json.JSONDecoder().raw_decode(rows[0].split('regionen: ', 1)[1])
    require([item[0] for item in regions] == source(routing)['regions'], 'PL UI exact scopes: ' + relative)
    require('"official":true' not in rows[0] and '"allowAllRegions":false' in rows[0] and '"schoolCoverage":{}' in rows[0], 'PL mixed routing retains partial regional semantics: ' + relative)
    require(text.index('BEGIN GENERATED HOLIDAY SOURCE ROUTING') < text.index('  const LAENDER = ['), 'Metadata precedes country registry: ' + relative)

result = {
    'ok': True, 'checks': len(checks), 'checkDescriptions': checks,
    'mutationCount': len(mutations), 'mutations': mutations,
    'legacyCountries': len(catalog['countries']), 'legacyEntries': legacy_count,
    'calendarRevision': source(routing)['revision'],
    'routingContractSha256': hashlib.sha256(generator.ROUTING_SOURCE.read_bytes()).hexdigest(),
    'baselineSourceSha256': hashlib.sha256(old_python.encode()).hexdigest(),
    'baselineMode': 'file' if args.baseline_source else 'git:' + args.baseline_ref,
    'nativeCompilationClaimed': False,
}
(OUT / 'generator-verification.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({key: value for key, value in result.items() if key not in ('checkDescriptions', 'mutations')}, indent=2))
