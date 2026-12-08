"""Controlled host probe of actual nested guard, with parser-result/provider doubles.
Use optional source path to extract original methods directly instead of captured text.
No claim to run the full parser or orchestrator here.
"""
import argparse
import ast
import copy
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument('source', type=Path)
parser.add_argument('--patched', action='store_true')
args = parser.parse_args()
source = args.source.read_text(encoding='utf-8')
# Extract the exact nested function bodies, not a rewritten flow model.
module = ast.parse(source)
functions = {node.name: node for node in ast.walk(module) if isinstance(node, ast.FunctionDef)}
names = ('nextcloud_jahrestag', 'pruefe_jahrestagsbereich')
selected = [functions[name] for name in names]
if args.patched:
    old = 'any(nextcloud_jahrestag(item) for item in gelesen["jahrestage"])'
    new = 'any(item.get("typ") != "birthday" or nextcloud_jahrestag(item) for item in gelesen["jahrestage"])'
    assert source.count(old) == 1
    module = ast.parse(source.replace(old, new))
    functions = {node.name: node for node in ast.walk(module) if isinstance(node, ast.FunctionDef)}
    selected = [functions[name] for name in names]

class NextcloudError(Exception):
    def __init__(self, message, code):
        super().__init__(message)
        self.code = code

def _entfalte_zeilen(text):
    """Hebt die iCalendar-Zeilenfaltung auf (Folgezeilen mit Leerraum)."""
    zeilen = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    aus, teile = [], []
    for z in zeilen:
        if z[:1] in (" ", "\t") and teile:
            teile.append(z[1:])
        else:
            if teile:
                aus.append("".join(teile))
            teile = [z]
    if teile:
        aus.append("".join(teile))
    return [z for z in aus if z.strip()]

# Doubles for the provider-marker classifier and property parser. These cases
# isolate the guard; the full-product regression tests use the real codec.
def _prop_zerlegen(line):
    key, sep, value = line.partition(':')
    return (key.upper(), {}, value) if sep else None

def _nextcloud_geburtstagsdatum(props):
    return '2000-02-03' if ('X-NEXTCLOUD-BC-FIELD-TYPE', {}, 'BDAY') in props else ''

scope = globals().copy()
exec(compile(ast.Module(body=selected, type_ignores=[]), str(args.source), 'exec'), scope)
guard = scope['pruefe_jahrestagsbereich']

def jt(kind, *roundtrip):
    return {'uid': 'fixture', 'typ': kind, 'datum': '2000-02-03', 'icsRoundtrip': list(roundtrip)}

def text(*lines):
    return '\r\n'.join(('BEGIN:VCALENDAR', 'VERSION:2.0', 'BEGIN:VEVENT', 'UID:fixture', *lines, 'END:VEVENT', 'END:VCALENDAR'))

cases = [
    ('legacy wedding', [jt('wedding-anniversary')], text('X-MAGNOLIE-TYP:Hochzeitstag'), True),
    ('legacy work type-id', [jt('work-anniversary')], text('X-MAGNOLIE-TYPE-ID:work-anniversary'), True),
    ('legacy death', [jt('death-anniversary')], text('X-MAGNOLIE-TYP:Todestag'), True),
    ('legacy custom', [jt('legacy-custom')], text('X-MAGNOLIE-TYP:legacy-custom'), True),
    ('legacy other', [jt('other')], text('X-MAGNOLIE-TYP:Sonstiges'), True),
    ('mixed typed and legacy birthday', [jt('birthday'), jt('name-day')], text('X-MAGNOLIE-TYP:Namenstag'), True),
    ('explicit birthday', [jt('birthday')], text('X-MAGNOLIE-JAHRESTAG-TYP:birthday'), True),
    ('folded explicit marker', [jt('birthday')], text('X-MAGNOLIE-JAHRES', ' TAG-TYP:birthday'), True),
    ('provider birthday', [jt('birthday', 'X-NEXTCLOUD-BC-FIELD-TYPE:BDAY')], text('X-NEXTCLOUD-BC-FIELD-TYPE:BDAY'), True),
    ('legacy birthday cleanup path unchanged', [jt('birthday')], text('X-MAGNOLIE-TYP:Geburtstag'), False),
    ('ordinary yearly appointment', [], text('RRULE:FREQ=YEARLY'), False),
    ('normal task', [], 'BEGIN:VTODO\r\nUID:task\r\nEND:VTODO', False),
    ('nested provider marker is not a top-level provider birthday', [jt('birthday', 'BEGIN:VALARM', 'X-NEXTCLOUD-BC-FIELD-TYPE:BDAY', 'END:VALARM')], text('X-MAGNOLIE-TYP:Geburtstag'), False),
    ('legacy birthday with ordinary event', [jt('birthday')], text('X-MAGNOLIE-TYPE-ID:birthday'), False),
]
passed = 0
for name, items, raw, expected in cases:
    data = {'jahrestage': items, 'termine': [{'uid': 'normal'}], 'aufgaben': [{'uid':'task'}]}
    before = copy.deepcopy(data)
    try:
        guard(data, raw)
        blocked = False
    except NextcloudError as e:
        assert e.code == 'calendar_anniversaries_unsupported'
        blocked = True
    ok = blocked == expected and before == data
    passed += ok
    print(f'{"PASS" if ok else "FAIL"} {name}: blocked={blocked} expected={expected}')
print(f'{passed}/{len(cases)} conditions passed')
raise SystemExit(passed != len(cases))
