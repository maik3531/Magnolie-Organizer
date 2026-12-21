"""Source-bound Linux reminder call regression; synthetic data, no OS delivery.

Usage: python3 test_anniversary_hour.py path/to/bin/magnolie-organizer
"""
import ast
import copy
import sys
from datetime import datetime, timedelta
from pathlib import Path


def load(source):
    tree = ast.parse(source)
    methods = [n for n in tree.body if isinstance(n, ast.FunctionDef)
               and n.name in {'_jahrestag_im_jahr', 'jahrestagstext', 'faellige_jahrestage'}]
    assert len(methods) == 3
    blocks = []
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef):
            continue
        for index, stmt in enumerate(fn.body[:-1]):
            if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                    and isinstance(stmt.targets[0], ast.Name) and stmt.targets[0].id == 'jt'
                    and isinstance(fn.body[index+1], ast.If)
                    and any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                            and n.func.id == 'faellige_jahrestage' for n in ast.walk(fn.body[index+1]))):
                blocks.append([stmt, fn.body[index+1]])
    assert len(blocks) == 1, 'Expected one real dispatch block'
    env = {'datetime': datetime, '_maschinen_datum': lambda x: x,
           '_maschinen_monat_tag': lambda x: x[-5:] if isinstance(x, str) else None,
           'gruppen_ausschluss_pruefer': lambda _: lambda item: False,
           '_': lambda x: x, 'ngettext': lambda one, many, n: one if n == 1 else many,
           'jahrestag_typ_id': lambda x: x, 'jahrestag_typ_text': lambda x: x}
    exec(compile(ast.Module(body=methods, type_ignores=[]), '<product functions>', 'exec'), env)
    dispatch = compile(ast.Module(body=blocks[0], type_ignores=[]), '<product dispatch>', 'exec')
    def run(settings, now, previous=None):
        data = {'jahrestage': [{'id': 'fixture', 'name': 'Fixture', 'typ': 'birthday', 'datum': '1980-05-10'}]}
        local = dict(env, daten=data, jetzt=now, wecker={'jahrestage': settings},
                     ergebnis={'faellig': [], 'verpasst': [], 'zustand': {'gemeldet': copy.deepcopy(previous or {})}})
        exec(dispatch, local)
        return local['ergebnis']
    return run


def checks(run):
    cases = []
    def add(name, condition):
        cases.append((name, bool(condition)))
    base = datetime(2030, 5, 10)
    for hour in range(24):
        settings = {'an': True, 'stunde': hour}
        now = base.replace(hour=hour)
        add(f'{hour:02}:00 due', [x['beginn'] for x in run(settings, now)['faellig']] == [now.strftime('%Y-%m-%d %H:%M')])
        add(f'{hour:02}:00 not early', not run(settings, now - timedelta(minutes=1))['faellig'])
    for key, value in [('absent', None), ('null', None), ('empty', ''), ('false', False), ('legacy string zero', '0')]:
        settings = {'an': True}
        if key != 'absent': settings['stunde'] = value
        hour = 0 if key == 'legacy string zero' else 8
        now = base.replace(hour=hour)
        add(key, [x['beginn'] for x in run(settings, now)['faellig']] == [now.strftime('%Y-%m-%d %H:%M')])
    settings = {'an': True, 'stunde': 0, 'tage': 1, 'amTag': True}
    advance = run(settings, base - timedelta(days=1))
    add('advance at midnight', [x['id'] for x in advance['faellig']] == ['jt-fixture-2030-1'])
    add('advance not congratulations', [x['kopf'] for x in advance['faellig']] == ['Birthday'])
    day = run(settings, base, advance['zustand']['gemeldet'])
    add('day at midnight', [x['id'] for x in day['faellig']] == ['jt-fixture-2030-0'])
    add('day heading', [x['kopf'] for x in day['faellig']] == ['Birthday today'])
    add('no second delivery', not run(settings, base + timedelta(hours=8), day['zustand']['gemeldet'])['faellig'])
    add('disabled', not run(dict(settings, an=False), base)['faellig'])
    add('advance only', not run(dict(settings, amTag=False), base, advance['zustand']['gemeldet'])['faellig'])
    return cases


def test_saved_anniversary_hour():
    source = Path(__file__).resolve().parents[1] / 'bin/magnolie-organizer'
    failures = [name for name, passed in checks(load(source.read_text(encoding='utf-8'))) if not passed]
    assert not failures, failures


if __name__ == '__main__':
    results = checks(load(Path(sys.argv[1]).read_text(encoding='utf-8')))
    for name, passed in results:
        if not passed: print('FAIL', name)
    print(f'{sum(passed for _, passed in results)}/{len(results)} passed')
    sys.exit(not all(passed for _, passed in results))
