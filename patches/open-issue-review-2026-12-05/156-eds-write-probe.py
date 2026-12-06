"""Run against the complete Linux product script or the exact three-method extract.
No GI, accounts, provider, or writes to external data. Exit 1 on failed expectations.
"""
import ast
import hashlib
import pathlib
import sys
from types import SimpleNamespace

names = ('eds_event_anlegen', 'eds_event_aendern', 'eds_event_loeschen')
raw = pathlib.Path(sys.argv[1]).read_bytes()
module = ast.parse(raw)
nodes = [n for n in module.body if isinstance(n, ast.FunctionDef) and n.name in names]
assert [n.name for n in nodes] == list(names)

class AkonadiClient:
    def __init__(self): self.calls = []
    def create(self, text): self.calls.append(('create', text)); return 'akonadi-uid'
    def modify_content(self, text): self.calls.append(('modify', text))
    def delete(self, uid): self.calls.append(('delete', uid))

class Native:
    def __init__(self, value, legacy=False):
        self.value, self.legacy, self.calls = value, legacy, []
    def invoke(self, op, args, modern_length):
        if self.legacy and len(args) == modern_length:
            raise TypeError('old signature')
        assert len(args) == modern_length - int(self.legacy)
        self.calls.append((op, args))
        if isinstance(self.value, Exception): raise self.value
        return self.value
    def create_object_sync(self, *args): return self.invoke('create', args, 3)
    def modify_object_sync(self, *args): return self.invoke('modify', args, 4)
    def remove_object_sync(self, *args): return self.invoke('remove', args, 5)

ctx = {'AkonadiClient': AkonadiClient, '_akonadi_ical_text': lambda x: 'converted:'+x,
       '_EDS': {'ECal': SimpleNamespace(OperationFlags=SimpleNamespace(NONE=0),
                                        ObjModType=SimpleNamespace(ALL=9))},
       '_icomp_aus_text': lambda x: x if x != 'invalid' else None, '_': lambda x: x}
exec(compile(ast.Module(body=nodes, type_ignores=[]), '<product methods>', 'exec'), ctx)
checks = []

def check(label, condition):
    checks.append((label, bool(condition)))

def result(op, value, legacy=False, text='synthetic'):
    client = Native(value, legacy)
    try: actual = ('ok', ctx[op](client, text))
    except Exception as e: actual = ('error', type(e).__name__, str(e))
    return actual, len(client.calls)

for legacy in (False, True):
    suffix = 'legacy' if legacy else 'modern'
    for value, expected in [((True, 'new-uid'), 'new-uid'), ('direct-uid', 'direct-uid')]:
        got, count = result(names[0], value, legacy)
        check(f'{suffix} create UID {value!r}', got == ('ok', expected) and count == 1)
    for value in ((False, None), (False, 'unexpected'), (True, None), (True, ''), (), (True,), False, None):
        got, count = result(names[0], value, legacy)
        check(f'{suffix} reject create {value!r}', got == ('error', 'RuntimeError', 'The calendar backend reported an incomplete result.') and count == 1)
    for name in names[1:]:
        got, count = result(name, True, legacy)
        check(f'{suffix} {name} success', got == ('ok', None) and count == 1)
        for value in (False, None):
            got, count = result(name, value, legacy)
            check(f'{suffix} {name} reject {value!r}', got == ('error', 'RuntimeError', 'The calendar backend reported an incomplete result.') and count == 1)
    for name in names:
        got, count = result(name, RuntimeError('provider refusal'), legacy)
        check(f'{suffix} {name} propagates error, no retry', got == ('error', 'RuntimeError', 'provider refusal') and count == 1)
for name in names[:2]:
    got, count = result(name, True, text='invalid')
    check(f'{name} invalid input no write', got == ('error', 'RuntimeError', 'Appointment could not be read') and count == 0)
a = AkonadiClient()
check('Akonadi create UID unchanged', ctx[names[0]](a, 'evt') == 'akonadi-uid')
ctx[names[1]](a, 'evt'); ctx[names[2]](a, 'uid')
check('Akonadi exact dispatch unchanged', a.calls == [('create','converted:evt'), ('modify','converted:evt'), ('delete','uid')])
for label, ok in checks: print(('PASS' if ok else 'FAIL') + ' ' + label)
print(f'SHA256 {hashlib.sha256(raw).hexdigest()}')
print(f'{sum(ok for _,ok in checks)}/{len(checks)} passed')
sys.exit(not all(ok for _,ok in checks))
