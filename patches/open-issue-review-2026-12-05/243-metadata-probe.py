"""Diagnostic for #243; not an OR6 binary or native meeting semantics oracle.
Usage: python probe.py /path/to/magnolie_or6.py
The module may be a verified checkout or the exact extracted helper methods.
"""
from datetime import datetime
import importlib.util
import struct
import sys

spec = importlib.util.spec_from_file_location('or6_under_test', sys.argv[1])
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

def stamp(day, hour):
    return struct.pack('<HBBBBBB', 2026, 10, day, hour, 15, 0, 0)

def fixture(left=None, right=None, fid=32766):
    # 32766 is deliberately arbitrary, not an asserted native meeting field.
    starts = [stamp(d, 10) for d in (24, 31)]
    ends = [stamp(d, 11) for d in (24, 31)]
    definition = (0xfefffff2, {12: b''.join(starts), 13: b''.join(ends)}, 'synthetic-definition', (1, 1), (2, 1))
    members = []
    for i, value in enumerate((left, right)):
        fields = {7: starts[i], 8: ends[i], 9: 'Synthetic appointment'.encode('utf-16le'), 10: b'\x01', 14: struct.pack('<I', i)}
        if value is not None:
            fields[fid] = value
        members.append((0x100, fields, f'synthetic-member-{i}', (i+10, 1), (3, 1)))
    return definition, members

base = m._finite_series(fixture())
assert base is not None and base['wiederholung']['daten'] == ['2026-10-24', '2026-10-31']
print('PASS baseline: 2 occurrences retained')
for fid, a, b, label in [(32766, b'opaque-A', b'opaque-B', 'arbitrary opaque field'), (15, b'\x01', b'\x02', 'field 15; synthetic values, no Busy semantic inference')]:
    x = m._finite_series(fixture(a, a, fid))
    y = m._finite_series(fixture(b, b, fid))
    assert x == y == base
    print('PASS diagnostic: uniform distinct values produce identical target:', label)
    assert m._finite_series(fixture(a, b, fid)) is None
    print('PASS guard: differing values held:', label)
    assert m._finite_series(fixture(a, None, fid)) is None
    print('PASS guard: present/absent difference held:', label)
print('7/7 diagnostic conditions; no native, binary parser, C#, or full product test')
