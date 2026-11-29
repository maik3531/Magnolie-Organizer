"""Build explicitly reviewed festival identities; never used at product runtime."""
from pathlib import Path
import copy
import hashlib
import json

ROOT = Path(__file__).resolve().parent
SOURCES = ROOT
# Public package: only the explicitly licensed OpenHolidays JSON responses are included.
# Other government/church/culture originals are not rechecked by this builder.

sources = {}
rules = {}


def add_source(source):
    source = copy.deepcopy(source)
    if source['id'] in sources:
        assert sources[source['id']]['url'] == source['url'], source['id']
        return
    sources[source['id']] = source


def add_rule(country, identity, month, day, source_ids, *, scopes=(), first=2026, last=2028, note=''):
    key = (country, tuple(scopes), first, last, month, day)
    if key in rules:
        assert rules[key]['festivalId'] == identity
        rules[key]['sourceIds'] = sorted(set(rules[key]['sourceIds']) | set(source_ids))
        return
    rules[key] = dict(countries=[country], regions=list(scopes), festivalId=identity,
                      month=month, day=day, fromYear=first, toYear=last,
                      sourceIds=list(source_ids), note=note)


# These are individually reviewed literal assignments, not a product-time
# keyword classifier. In particular, Nativity of Mary and substitute Mondays
# are intentionally not Christmas identities.
online = json.loads((ROOT / 'openholidays-christmas-research.json').read_text())
december = 'AD AL AT BE BG BY CH CZ DE EE ES FR HR HU IE IT LI LT LU LV MC MD MT MX NL PL PT RO SE SI SK SM VA ZA'.split()
eve = 'BG CZ EE LT LV PL SK VA'.split()
second = 'BG CZ DE HU LT LV PL RO SK'.split()
for country, capture in online.items():
    assert 'error' not in capture
    original = ROOT / 'raw' / (country + '.json')
    assert hashlib.sha256(original.read_bytes()).hexdigest() == capture['sha256']
    source_id = 'openholidays-christmas-' + country.lower()
    add_source(dict(id=source_id, publisher='OpenHolidays API', url=capture['url'],
                    sha256=capture['sha256'], capturedAt=capture['capturedAt'],
                    license='ODbL-1.0', fact='Reviewed named festival dates; no runtime name matching or substitute-date inheritance.'))
    for identity, month, day, enabled in [
        ('christmas',12,25,country in december),
        ('christmas',1,7,country in ('BY','MD','RS')),
        ('christmas-eve',12,24,country in eve),
        ('christmas',12,26,country in second),
    ]:
        if not enabled:
            continue
        row = next(r for r in capture['matches'] if r['date'] == f'2026-{month:02}-{day:02}' and r['nationwide'])
        assert 'observed' not in row['name'].lower() and 'mary' not in row['name'].lower()
        add_rule(country,identity,month,day,[source_id],note='Reviewed source record ' + row['sourceRecordId'] + '; cultural identity only.')

add_source(dict(id='existing-christmas-eve-scopes', publisher='Magnolie Organizer reviewed appearance contract',
                url='https://github.com/maik3531/Magnolie-Organizer/blob/8b319a8fa90a59f3124554b5275a3b340b1cdc62/contracts/appearance-v1.md',
                fact='Preserve the existing twelve-country Christmas Eve display dates while assigning a common identity.'))
for country in 'DE AT CH LI LU BE NL FR IT PL CZ ES'.split():
    add_rule(country,'christmas-eve',12,24,['existing-christmas-eve-scopes'])

sweden = json.loads((ROOT / 'sweden-cultural-source.json').read_text())
add_source(sweden)
add_rule('SE','christmas-eve',12,24,[sweden['id']])

asia = json.loads((SOURCES / 'asia-ukraine/cultural-date-research.json').read_text())
for source in asia['sources']:
    add_source(source)
for rule in asia['rules']:
    if not rule['proposedCountryDefault']:
        continue
    for field, identity in [('eve','christmas-eve'),('feast','christmas')]:
        month, day = map(int,rule[field].split('-'))
        add_rule(rule['country'],identity,month,day,rule['sources'],note=rule['note'])

oceania = json.loads((SOURCES / 'canada-oceania/cultural-christmas-evidence.json').read_text())
for source in oceania['sources']:
    add_source(source)
for row in oceania['entries']:
    add_rule(row['country'],row['festivalId'],row['month'],row['day'],row['sourceIds'],note=row['reason'])

arabic = json.loads((SOURCES / 'arabic/cultural-christmas-evidence.json').read_text())
for source in arabic['sources']:
    add_source(source)
for row in arabic['recommendedRegistryRules']:
    assert len(row['countries']) == 1
    add_rule(row['countries'][0],row['festivalId'],row['month'],row['day'],row['sourceIds'],
             scopes=row.get('regions',[]), first=row['fromYear'],last=row['toYear'],note=row['evidenceId'])

used = {source for rule in rules.values() for source in rule['sourceIds']}
result = dict(schemaVersion=1,reviewedOn='2026-11-29',
              purpose='Decorative festival identities only; independent from language, holiday names, leave, school coverage and observed substitutes.',
              identities={'christmas':{'motif':'santa','family':'christmas'},
                          'christmas-eve':{'motif':'santa','family':'christmas'}},
              sources=[sources[key] for key in sorted(used)],
              rules=[rules[key] for key in sorted(rules)],
              limits=['New shared rules are bounded to the explicitly reviewed years; existing legacy motifs retain their prior range.',
                      'No generic religious or cultural affiliation is inferred from interface language or the presence of a public holiday.',
                      'No implicit Advent, Saint Nicholas, Easter, Boxing Day, transferred workday or school-period motif follows from Christmas.',
                      'CN and unrepresented community calendars need a separately reviewed explicit cultural scope; absence of a default is not a claim that no one celebrates there.'])
target = ROOT / 'festival-identities.reviewed.json'
expected = json.dumps(result,ensure_ascii=False,indent=2)+'\n'
assert target.read_text() == expected, 'Reviewed festival registry differs from reproducible facts'
print('PASS: registry rebuilt; 35 original OpenHolidays JSON response hashes checked. Other original source bytes NOT rechecked in this public package.')
print(json.dumps({'rules':len(result['rules']),'countries':len({r['countries'][0] for r in result['rules']}),'sources':len(result['sources']),
                  'sha256':hashlib.sha256(target.read_bytes()).hexdigest()},indent=2))
