#!/usr/bin/env python3
"""Scoped, manually authored occurrence-deletion catalogs (Refs #379).

Only append the explicitly supplied keys; preserve unrelated catalog bytes. Use each
desktop's existing po_zu_js generator rather than maintaining runtime copies.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--messages', type=Path, default=Path(__file__).with_suffix('.json'))
    parser.add_argument('--comment', default='Single recurring appointment actions (Refs #379, #383).')
    parser.add_argument('--platform', choices=('both', 'linux', 'windows'), default='both')
    args = parser.parse_args()
    translations = json.loads(args.messages.read_text())
    spec = importlib.util.spec_from_file_location('occurrence_catalog', ROOT / 'magnolie-organizer/werkzeuge/desktop_pot_merge.py')
    catalogs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(catalogs)
    assert len(translations) == 20 and all(len(row) == len(translations['en']) and all(row) for row in translations.values())
    for base, tools in ((ROOT / 'magnolie-organizer', ROOT / 'magnolie-organizer/werkzeuge'),
                        (ROOT / 'magnolie-organizer-windows/app', ROOT / 'magnolie-organizer-windows/werkzeuge')):
        if args.platform != 'both' and (base.name == 'app') != (args.platform == 'windows'):
            continue
        assert {p.stem for p in (base / 'po').glob('*.po')} == translations.keys() - {'en'}
        for locale in ['en', *sorted(translations.keys() - {'en'})]:
            target = base / 'po' / ('magnolie-organizer.pot' if locale == 'en' else locale + '.po')
            existing = {entry['msgid']: entry for entry in catalogs.catalog(target) if not entry['obsolete']}
            missing = []
            for key, value in zip(translations['en'], translations[locale]):
                if key in existing:
                    assert existing[key]['msgstr'] == ('' if locale == 'en' else value), (target, key)
                else:
                    missing.append('\n\n#. ' + args.comment.replace('\n', ' ').replace('\r', ' ') + '\nmsgid ' + json.dumps(key, ensure_ascii=False) +
                                   '\nmsgstr ' + json.dumps('' if locale == 'en' else value, ensure_ascii=False) + '\n')
            if args.apply and missing:
                with target.open('a', encoding='utf-8') as stream:
                    stream.write(''.join(missing))
            elif missing:
                raise AssertionError((target, 'Missing occurrence deletion keys'))
            if locale != 'en':
                subprocess.run(['msgfmt', '--check', '--check-format', '-o', '/dev/null', str(target)], check=True)
                if args.apply:
                    subprocess.run([sys.executable, str(tools / 'po_zu_js.py'), locale, str(target), str(base / 'web/i18n' / (locale + '.js'))], check=True)
        if args.apply and base.name == 'app':
            native = base / 'native-i18n.json'
            inputs = [arg for locale in sorted(translations.keys() - {'en'})
                      for arg in (locale, str(base / 'po' / (locale + '.po')))]
            with tempfile.TemporaryDirectory(dir=base) as directory:
                staged = Path(directory) / native.name
                subprocess.run([sys.executable, str(tools / 'po_zu_native.py'), str(staged), *inputs], check=True)
                staged.chmod(native.stat().st_mode & 0o777 if native.exists() else 0o644)
                staged.replace(native)
    print(f'PASS: scoped catalogs, {args.platform}, all 19 translations')


if __name__ == '__main__':
    main()
