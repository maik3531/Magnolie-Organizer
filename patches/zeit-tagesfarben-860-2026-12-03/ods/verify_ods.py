"""Run on a clean checkout with Node, Python and the product dependencies.

python -B verify_ods.py /path/to/checkout /new/output-dir > results.json
Creates and independently reads actual Linux ODS files from both desktop payloads.
"""
import hashlib
import io
import json
import math
from pathlib import Path
import subprocess
import sys
from datetime import date
from xml.etree import ElementTree as ET
import zipfile

root, dest = (Path(x).resolve() for x in sys.argv[1:])
dest.mkdir()
style = '{urn:oasis:names:tc:opendocument:xmlns:style:1.0}'
table = '{urn:oasis:names:tc:opendocument:xmlns:table:1.0}'
office = '{urn:oasis:names:tc:opendocument:xmlns:office:1.0}'
fo = '{urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0}'
git = lambda *args: subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()
ref = git('rev-parse', 'HEAD')
writer = 'magnolie-organizer/bin/magnolie-organizer'
assert git('hash-object', writer) == git('rev-parse', ref + ':' + writer)
fixtures = json.loads(subprocess.check_output(['node', str(Path(__file__).with_name('fixtures.cjs')), str(root), ref]))
assert ref == fixtures['ref']
sys.modules['gi'] = None
sys.path.insert(0, str(root / 'magnolie-organizer/pruefungen'))
from modul_laden import quellmodul_laden
host = quellmodul_laden('ods_marking_probe', root / writer)

def cell_value(cell, expected):
    value = cell.get(office + 'value')
    if expected is None:
        assert value is None
    else:
        assert cell.get(office + 'value-type') == 'float'
        assert math.isclose(float(value), expected, rel_tol=0, abs_tol=1e-10)

out = []
example = {}
for index, item in enumerate(fixtures['cases']):
    label, mode, sheet = item['label'], item['mode'], item['sheet']
    types = {'work': ['Arbeit/Schicht'], 'meeting': ['Meeting'], 'both': ['Arbeit/Schicht','Meeting'], 'none': ['']}[mode]
    data = host.zeiterfassung_ods_bytes(sheet)
    (dest / f'case-{index:02}.ods').write_bytes(data)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.testzip() is None
        xml = ET.fromstring(z.read('content.xml'))
    tbl = xml.find('.//' + table + 'table')
    styles = {n.get(style+'name'):n for n in xml.findall('.//' + style + 'style')}
    cols = tbl.findall(table + 'table-column')
    hidden = [i for i,c in enumerate(cols) if c.get(table + 'visibility') == 'collapse']
    assert hidden == [1,3,8,9,10]
    rows = tbl.findall(table+'table-row')
    dayrows = rows[4:-3]
    assert len(dayrows) == 3 * len(types)
    expected_daily = {'work': (240,15,225), 'meeting': (90,0,90), 'both': (330,15,315), 'none': (0,0,0)}[mode]
    for i, day in enumerate(item['dates']):
        is_holiday = ((label in {'Scotland','Edinburgh'} and day == '2026-06-15') or
                      (label == 'RU holiday on Sunday' and day == '2026-01-04'))
        sunday = date.fromisoformat(day).weekday() == 6
        suffix = 'Holiday' if is_holiday else 'Sunday' if sunday else ''
        expected_date_bg = {'Holiday':'#e8f0eb','Sunday':'#f4efe5','':'#ffffcc'}[suffix]
        expected_name = ('World Cup bank holiday' if day.startswith('2026-06') else 'New Year holidays')
        for j, kind in enumerate(types):
            row = dayrows[i*len(types)+j].findall(table+'table-cell')
            texts = [''.join(c.itertext()) for c in row]
            assert row[0].get(office+'date-value') == day and texts[1] == kind
            assert texts[0].startswith(sheet['weekdays'][(date.fromisoformat(day).weekday()+1)%7])
            assert (expected_name in texts[8]) == is_holiday
            expected_styles = ['date','cell','clock','date','clock','duration','integer','duration','cell','integer','duration']
            fills = {}
            for k, cell in enumerate(row):
                key = cell.get(table+'style-name')
                assert key == expected_styles[k] + suffix
                css = styles[key]
                fills[chr(65+k)] = css.find(style+'table-cell-properties').get(fo+'background-color')
                if k in [0,2,4,5,6,7]:
                    assert css.find(style+'text-properties').get(fo+'color') == '#000000'
            for k, color in {'A':expected_date_bg,'D':expected_date_bg,'C':'#ffffcc','E':'#ffffcc','F':'#ffcc99','G':'#ccffff','H':'#ffcc99'}.items():
                assert fills[k] == color
            amounts = {'Arbeit/Schicht':(240,15,225),'Meeting':(90,0,90),'':(None,None,None)}[kind]
            for k,minutes in zip([5,6,7],amounts):
                cell_value(row[k], None if minutes is None else minutes if k==6 else minutes/1440)
            assert row[5].get(table+'formula') and row[7].get(table+'formula')
            if mode == 'both' and item['edition'] == 'linux':
                example[label+' '+day] = {'date_text':texts[0],'date_style':row[0].get(table+'style-name'),
                                         'fills_A_to_K':fills, 'visible_columns':['A','C','E','F','G','H'],
                                         'stored_note':texts[8]}
    total = rows[-3].findall(table+'table-cell')
    for k,minutes in zip([5,6,7],expected_daily):
        cell_value(total[k], 3*minutes if k==6 else 3*minutes/1440)
    out.append({'case':index,'edition':item['edition'],'location':label,'mode':mode,
                'rows':len(dayrows),'totals_minutes':[3*x for x in expected_daily],
                'sha256':hashlib.sha256(data).hexdigest()})
assert len(out) == 48 and sum(x['rows'] for x in out) == 180
print(json.dumps({'source':ref,'python_writer_blob':git('rev-parse',ref+':'+writer),
                  'windows_writer_blob':git('rev-parse',ref+':magnolie-organizer-windows/DocumentExportService.Time.cs'),
                  'ods_archives':len(out),'date_rows':sum(x['rows'] for x in out),
                  'colors_and_visibility':example,'archives':out},indent=2,ensure_ascii=False))
