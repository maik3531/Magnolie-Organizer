"""Synthetic test of actual extracted reminder functions; no OS delivery."""
import ast, sys
from pathlib import Path
from datetime import datetime

def load(path):
    tree = ast.parse(Path(path).read_text(encoding='utf-8'))
    names = {'_jahrestag_im_jahr', 'jahrestagstext', 'faellige_jahrestage'}
    methods = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert len(methods) == 3
    labels = {'birthday': 'Birthday', 'wedding-anniversary': 'Wedding anniversary',
              'death-anniversary': 'Todestag'}
    env = {'datetime': datetime, '_maschinen_datum': lambda x: x,
           '_maschinen_monat_tag': lambda x: x[-5:] if isinstance(x,str) else None,
           'gruppen_ausschluss_pruefer': lambda _: lambda item: False,
           '_': lambda x: x, 'ngettext': lambda one,many,n: one if n==1 else many,
           'jahrestag_typ_id': lambda x:x, 'jahrestag_typ_text': lambda x: labels.get(x, x)}
    exec(compile(ast.Module(body=methods,type_ignores=[]), str(path),'exec'), env)
    return env['faellige_jahrestage']

def checks(run):
    cases=[]
    def add(name,condition): cases.append((name,bool(condition)))
    def schedule(now, lead, on=True, typ='birthday', date='--05-10', state=None):
        data={'jahrestage':[{'id':'synthetic','name':'Fixture','typ':typ,'datum':date}]}
        return run(data,datetime.fromisoformat(now),ergebnis=state,tage_vorher=lead,auch_am_tag=on,stunde=23)
    def verify(name, now, lead, title, head, ident, **kw):
        r=schedule(now,lead,**kw); a=r['faellig']; add(name,len(a)==1 and a[0]['titel']==title and a[0]['kopf']==head and a[0]['id']==ident); return r
    verify('punctual advance','2030-05-08T23:00',2,'Fixture has a birthday the day after tomorrow.','Birthday','jt-synthetic-2030-2')
    r=verify('advance across midnight','2030-05-09T01:00',2,'Fixture has a birthday tomorrow.','Birthday','jt-synthetic-2030-2')
    add('advance receipt preserved','jt-synthetic-2030-2' in r['zustand']['gemeldet'])
    r['faellig']=[]; add('no second delivery of same advance',not schedule('2030-05-09T02:00',2,state=r)['faellig'])
    verify('late advance actual birthday, advance only','2030-05-10T01:00',1,'Fixture has a birthday today.','Birthday today','jt-synthetic-2030-1',on=False)
    verify('late wedding advance','2030-05-09T01:00',2,'Fixture: Wedding anniversary tomorrow.','Wedding anniversary','jt-synthetic-2030-2',typ='wedding-anniversary')
    verify('late birthday day notice','2030-05-11T01:00',0,'Fixture: Birthday — 2030-05-10','Birthday','jt-synthetic-2030-0')
    verify('late wedding day notice','2030-05-11T01:00',0,'Fixture: Wedding anniversary — 2030-05-10','Wedding anniversary','jt-synthetic-2030-0',typ='wedding-anniversary')
    verify('late translated death anniversary','2030-05-11T01:00',0,'Fixture: Todestag — 2030-05-10','Anniversary','jt-synthetic-2030-0',typ='death-anniversary')
    verify('late custom occasion','2030-05-11T01:00',0,'Fixture: Reunion — 2030-05-10','Anniversary','jt-synthetic-2030-0',typ='Reunion')
    verify('punctual birthday','2030-05-10T23:00',0,'Fixture has a birthday today.','Birthday today','jt-synthetic-2030-0')
    add('not delivered early',not schedule('2030-05-10T22:59',0)['faellig'])
    add('expired delivery unchanged',not schedule('2030-05-11T13:01',0)['faellig'])
    verify('new year advance on same day','2029-12-30T23:00',2,'Fixture has a birthday the day after tomorrow.','Birthday','jt-synthetic-2030-2',date='--01-01')
    verify('new year advance crossed midnight','2029-12-31T01:00',2,'Fixture has a birthday tomorrow.','Birthday','jt-synthetic-2030-2',date='--01-01')
    return cases

if __name__=='__main__':
    results=checks(load(sys.argv[1]))
    for name,ok in results: print(('PASS' if ok else 'FAIL')+' '+name)
    print(f'{sum(ok for _,ok in results)}/{len(results)} passed')
    sys.exit(not all(ok for _,ok in results))


def test_anniversary_catchup():
    source = Path(__file__).resolve().parents[1] / 'bin/magnolie-organizer'
    failures = [name for name, ok in checks(load(source)) if not ok]
    assert not failures, failures
