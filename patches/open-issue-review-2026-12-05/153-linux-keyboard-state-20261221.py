"""#153: source-bound regression, synthetic transport and input sink.
Usage: python3 probe.py path/to/magnolie_kde_input.py path/to/magnolie_kdeconnect.py
"""
import ast
import math
import sys
import threading
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock


def load(target_path, backend_path):
    target = ast.parse(Path(target_path).read_text())
    backend = ast.parse(Path(backend_path).read_text())
    nodes = [n for n in target.body if (isinstance(n, ast.ClassDef) and n.name == 'InputTarget')
             or (isinstance(n, ast.FunctionDef) and n.name == 'input_body')
             or (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in ('CLICKS', 'MODIFIERS') for t in n.targets))]
    assert len(nodes) == 4
    methods = [n for n in ast.walk(backend) if isinstance(n, ast.FunctionDef)
               and n.name in ('_input_packet', '_input_keyboard_state')]
    assert len(methods) == 2
    env = dict(math=math, threading=threading, uuid=uuid,
               INPUT_PACKET='kdeconnect.mousepad.request', KEYBOARD_STATE='kdeconnect.mousepad.keyboardstate',
               network_packet=lambda kind, body: {'type': kind, 'body': body})
    exec(compile(ast.Module(body=nodes+methods, type_ignores=[]), '<product excerpts>', 'exec'), env)
    return env


def check(env):
    inp, state = env['INPUT_PACKET'], env['KEYBOARD_STATE']
    def worker(key):
        return SimpleNamespace(identity={'deviceId': key, 'incomingCapabilities': [state], 'outgoingCapabilities': [state]},
                               keyboard_sent=None, remote_keyboard=False, send=Mock())
    def fixture():
        a, b = worker('a'), worker('b')
        sink = Mock(); sink.status.return_value = {'keyboard': True}
        allowed = [True]
        target = env['InputTarget'](sink)
        backend = SimpleNamespace(_input_target=target, _input_sink=sink, _is_confirmed=lambda _: True,
                                  _input_connections=lambda key, incoming: [{'worker': a if key == 'a' else b}])
        backend._input_keyboard_state = lambda w: env['_input_keyboard_state'](backend, w)
        def arm():
            target.arm(a, str(uuid.uuid4()), lambda: allowed[0])
            backend._input_keyboard_state(a)
        def send(w, body, kind=inp):
            env['_input_packet'](backend, w, {'type': kind, 'body': body})
        arm()
        return a, b, sink, allowed, target, arm, send
    def packets(w): return [c.args[0]['body']['state'] for c in w.send.call_args_list]
    cases = []
    def record(name, value): cases.append((name, bool(value)))
    a,b,sink,allowed,target,arm,send=fixture()
    record('initial true', packets(a)==[True])
    send(a, {'singlehold': True})
    allowed[0]=False
    send(a, {'key':'blocked'})
    record('revocation releases', target.owner is None and sink.release.call_count==1 and sink.apply.call_count==1)
    record('immediate false', packets(a)==[True,False] and a.keyboard_sent is False)
    send(a, {'key':'repeat'})
    record('no duplicate false', packets(a)==[True,False])
    allowed[0]=True; arm()
    record('rearm true even without intervening watch', packets(a)==[True,False,True])
    send(a, {'key':'valid'})
    record('rearmed input works', sink.apply.call_count==2)
    a,b,sink,allowed,target,arm,send=fixture()
    send(b, {'key':'foreign'})
    record('foreign cannot revoke or send', target.owner is a and not b.send.called and not sink.apply.called)
    send(a, {'specialKey':33})
    record('malformed still releases and false', target.owner is None and packets(a)==[True,False] and sink.release.call_count==1)
    a,b,sink,allowed,target,arm,send=fixture()
    sink.apply.side_effect=OSError('synthetic sink loss'); send(a, {'key':'x'})
    record('sink exception still releases and false', target.owner is None and packets(a)==[True,False])
    a,b,sink,allowed,target,arm,send=fixture()
    send(b, {'state':True}, state)
    record('remote keyboard state unaffected', b.remote_keyboard and target.owner is a and packets(a)==[True])
    for name, result in cases: print(('PASS' if result else 'FAIL'), name)
    print(f'{sum(ok for _,ok in cases)}/{len(cases)}')
    return all(ok for _,ok in cases)


if __name__ == '__main__':
    sys.exit(0 if check(load(*sys.argv[1:])) else 1)
