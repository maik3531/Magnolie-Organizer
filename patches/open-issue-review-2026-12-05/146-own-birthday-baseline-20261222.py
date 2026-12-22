import ast, copy, json, sys
from datetime import datetime
from pathlib import Path

def load(path):
    raw=Path(path).read_text(encoding='utf-8')
    start=raw.index('def _jahrestag_im_jahr(')
    end=raw.find('def _alter_fester_aufgabenalarm(',start)
    excerpt=raw[start:end if end!=-1 else None].rstrip()+'\n'
    h=2166136261
    for c in excerpt:
        h=((h^ord(c))*16777619)&0xffffffff
    assert (len(excerpt),h)==(4201,1280336443), (len(excerpt),h)
    env={'datetime':datetime,'_maschinen_datum':lambda x:x,'_maschinen_monat_tag':lambda x:x[-5:] if isinstance(x,str) else None,'gruppen_ausschluss_pruefer':lambda _:lambda item:False,'_':lambda x:x,'ngettext':lambda one,many,n:one if n==1 else many,'jahrestag_typ_id':lambda x:x,'jahrestag_typ_text':lambda x:x}
    exec(compile(ast.parse(excerpt),'<verified excerpt>','exec'),env)
    return env['faellige_jahrestage']

def check(run):
    results=[]
    for date in ['1980-05-10','--05-10']:
        profile={'version':1,'kind':'own_profile','id':'self-fixture','data':{'vorname':'Fixture','geburtstag':date,'profilJahrestage':[{'typ':'birthday','datum':date}]}}
        for day in [9,10]:
            now=datetime(2030,5,day,8)
            ordinary={'id':'ordinary','name':'Fixture','typ':'birthday','datum':date}
            for label, rows, expected in [('profile-only',[],0),('same-name-and-date-unconfirmed',[ordinary],1),('ordinary-control',[ordinary],1)]:
                data={'jahrestage':copy.deepcopy(rows)}
                if label!='ordinary-control':data['eigenesProfil']=copy.deepcopy(profile)
                before=copy.deepcopy(data)
                result=run(data,now,tage_vorher=1)
                assert data==before
                due=result['faellig']
                assert len(due)==expected,(label, due)
                if expected:
                    assert due[0]['titel']==f'Fixture has a birthday {"tomorrow" if day==9 else "today"}.'
                results.append({'date':date,'day':day,'case':label,'actual_count':len(due),'personal_reminder_missing':label=='profile-only'})
    return results
if __name__=='__main__':
    print(json.dumps(check(load(sys.argv[1])),indent=2))
