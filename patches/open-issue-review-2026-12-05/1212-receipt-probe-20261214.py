#!/usr/bin/env python3
"""Refs #919 / PR #1212: isolated host probe of actual receipt validators.
Usage: python3 1212-receipt-probe-20261214.py PATH_TO_EMULATOR_SESSION_PY
No emulator, ADB, filesystem writes by the validators or device data.
"""
import ast
import copy
import hashlib
import json
import pathlib
import re
import sys

path = pathlib.Path(sys.argv[1])
source = path.read_text(encoding='utf-8')
parsed = ast.parse(source)
names = ('calendar_metadata_candidate', 'verify_calendar_metadata_receipt')
methods = [node for node in parsed.body if isinstance(node, ast.FunctionDef) and node.name in names]
assert {node.name for node in methods} == set(names)
namespace = {'re': re, 'BETA_PACKAGE': 'io.gitlab.maik3531.magnolieorganizer.tablet.beta'}
exec(compile(ast.Module(body=methods, type_ignores=[]), str(path), 'exec'), namespace)
candidate, verify = (namespace[name] for name in names)
expected = dict(sourceHash='a'*64, applicationId=namespace['BETA_PACKAGE'], appSha256='b'*64, testApkSha256='c'*64)
state = dict(expectedSourceHash=expected['sourceHash'], expectedCalendarMetadataBinding=expected)
binding = dict(expected, schema=1, fixtureHash='d'*64, case='synthetic-case')
proof = dict(sourceHash=expected['sourceHash'], applicationId=expected['applicationId'], case=binding['case'], calendarMetadataBinding=binding)
results = []
def run(name, check):
    try:
        result = bool(check())
    except Exception as exc:
        results.append(dict(name=name, passed=False, exception=type(exc).__name__))
    else:
        results.append(dict(name=name, passed=result))
def rejects(fn, argument, exception):
    try:
        fn(argument)
    except exception:
        return True
    return False
run('valid candidate exact copy', lambda: candidate(state) == expected and candidate(state) is not expected)
for key in expected:
    bad = copy.deepcopy(state)
    del bad['expectedCalendarMetadataBinding'][key]
    run('candidate missing '+key, lambda bad=bad: rejects(candidate, bad, ValueError))
bad = copy.deepcopy(state); bad['expectedCalendarMetadataBinding']['unexpected'] = 'SYNTHETIC'
run('candidate extra field rejected', lambda: rejects(candidate, bad, ValueError))
bad = copy.deepcopy(state); bad['expectedSourceHash'] = 'e'*64
run('candidate different source rejected', lambda: rejects(candidate, bad, ValueError))
run('valid receipt exact copy', lambda: verify(proof, expected) == binding and verify(proof, expected) is not binding)
for key in expected:
    bad = copy.deepcopy(proof); bad['calendarMetadataBinding'][key] = 'e'*64
    run('receipt different '+key, lambda bad=bad: rejects(lambda p: verify(p, expected), bad, RuntimeError))
for key, value in [('schema', True), ('schema', 2), ('fixtureHash', 'wrong'), ('case', 'other')]:
    bad = copy.deepcopy(proof); bad['calendarMetadataBinding'][key] = value
    run('receipt invalid '+key+' '+str(value), lambda bad=bad: rejects(lambda p: verify(p, expected), bad, RuntimeError))
for key in ['sourceHash', 'applicationId']:
    bad = copy.deepcopy(proof); bad[key] = 'wrong'
    run('outer '+key+' mismatch', lambda bad=bad: rejects(lambda p: verify(p, expected), bad, RuntimeError))
# Integration requirement: only approved scalar binding fields may be retained in owner.record.
# Reject or remove arbitrary additional nested payload fields; either is acceptable.
def restrict_extra():
    bad = copy.deepcopy(proof)
    bad['calendarMetadataBinding']['unexpected'] = {'book': 'SYNTHETIC_DO_NOT_RETAIN'}
    try:
        actual = verify(bad, expected)
    except RuntimeError:
        return True
    return actual == binding
run('restricted evidence excludes arbitrary nested fields', restrict_extra)
print(json.dumps(dict(python=sys.version.split()[0], source_sha256=hashlib.sha256(source.encode()).hexdigest(), methods_sha256=hashlib.sha256(('\n\n\n'.join(ast.get_source_segment(source, n) for n in methods)+'\n').encode()).hexdigest(), passed=sum(x['passed'] for x in results), total=len(results), results=results), indent=2))
sys.exit(0 if all(x['passed'] for x in results) else 1)
