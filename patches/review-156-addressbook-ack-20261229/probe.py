import ast
import sys
from pathlib import Path
from types import SimpleNamespace

names = ('eds_kontakt_anlegen','eds_kontakt_aendern','eds_kontakt_loeschen')
source = ast.parse(Path(sys.argv[1]).read_text(encoding='utf-8'))
methods = ast.Module(body=[node for node in source.body if isinstance(node, ast.FunctionDef) and node.name in names], type_ignores=[])
assert {n.name for n in methods.body} == set(names)
class AkonadiClient:
    def __init__(self): self.calls = []
    def create(self, value): self.calls.append(('create',value)); return 'akonadi-id'
    def modify_content(self, value): self.calls.append(('modify',value))
    def delete(self, value): self.calls.append(('delete',value))
class Client:
    def __init__(self, value, legacy): self.value=value; self.legacy=legacy; self.calls=[]
    def call(self, *args):
        if self.legacy and len(args)==3: raise TypeError('legacy signature')
        self.calls.append(args)
        if isinstance(self.value, Exception): raise self.value
        return self.value
    add_contact_sync=modify_contact_sync=remove_contact_by_uid_sync=call
requests=[]
def deadline(call, **kw):
    requests.append(kw)
    return call(None)
env={'AkonadiClient':AkonadiClient,'_EDS':{'EBookContacts':SimpleNamespace(Contact=SimpleNamespace(new_from_vcard=lambda s:s))},'_eds_vcard_transportstand':lambda s:s,'_buch_flags':lambda:0,'_eds_mit_frist':deadline,'_':lambda s:s}
exec(compile(methods,'<product methods>','exec'),env)
passed=failed=0
for name in names:
    cases = [(('ok',),False)] # overwritten below
    if name==names[0]:
        cases=[((True,'remote-id'),True),('remote-id',True),((False,'remote-id'),False),((True,''),False),((True,None),False),((1,'remote-id'),False),((True,'extra','remote-id'),False),(False,False),(None,False),('',False),(' ',False),(RuntimeError('native failure'),False)]
    else:
        cases=[(True,True),(False,False),(None,False),(1,False),((True,),False),(RuntimeError('native failure'),False)]
    for legacy in (False,True):
        for value,want in cases:
            requests.clear(); client=Client(value,legacy)
            try:
                result=env[name](client,'synthetic')
                accepted=True
            except RuntimeError:
                accepted=False
            except Exception:
                accepted=False
            ok=accepted==want and len(requests)==1 and requests[0]['versuche']==1 and len(client.calls)==1
            if ok and want and name==names[0]: ok=result=='remote-id'
            if ok: passed+=1
            else: failed+=1; print('FAIL',name,'legacy=',legacy,'return=',repr(value),'accepted=',accepted,'expected=',want)
for name,op in zip(names,('create','modify','delete')):
    requests.clear(); client=AkonadiClient(); result=env[name](client,'synthetic')
    ok=client.calls==[(op,'synthetic')] and not requests and (name!=names[0] or result=='akonadi-id')
    if ok: passed+=1
    else: failed+=1
print(f'passed={passed} failed={failed} total={passed+failed}')
sys.exit(bool(failed))
