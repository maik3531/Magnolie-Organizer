"""Execute the review generator's original validated_routing function and candidate.
The extractor is from the added lines of the frozen multisource diff; fixture profiles are synthetic.
"""
import copy, datetime as dt, hashlib, json, pathlib, re, tempfile, sys
from contextlib import redirect_stdout
import io
root = pathlib.Path(__file__).parent
with redirect_stdout(io.StringIO()):
    import probe
original = (root / 'generator-extract.py').read_text()
assert hashlib.sha256(original.encode()).hexdigest() == 'f106b1b852171721b3412e4a1a72ab2bc8c679e78c4eb61c09a09aac1ca8af35'
assert original.count(probe.BEFORE)==1
candidate = original.replace(probe.BEFORE, probe.AFTER)

def full_fixture(data):
    data=copy.deepcopy(data)
    data['schemaVersion']=1
    for sid, p in data['sources'].items():
        regions=p['regions']; years=p['years']; school=p['art']=='school-holiday'
        p.update(provider='official-catalog', name='Fixture '+sid, url='https://example.invalid/'+sid,
                 reviewedOn='2026-11-30',regionNames={r:{'en':r} for r in regions},regionParents={r:[] for r in regions})
        cal=dict(regions=regions, schoolYears=years if school else [], publicYears=[] if school else years,
                 schoolCoverage={},publicCoverage={},sources=[dict(id='ref',url='https://example.invalid/ref',sha256='0'*64)],entries=[])
        for year in years:
            cal['entries'].append(dict(sourceRecordId=f'{sid}-{year}',country=p['country'],art=p['art'],
                providerType='School' if school else 'Public',temporalScope='FullDay',von=f'{year}-01-01',bis=f'{year}-01-01',
                name='Fixture',comment='',names={'en':'Fixture'},regions=regions,nationwide=not bool(regions),sourceIds=['ref']))
        p['calendar']=cal
        p['revision']=hashlib.sha256(json.dumps(cal,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return data

with tempfile.TemporaryDirectory() as d:
    temp=pathlib.Path(d)
    (temp/'magnolie-organizer/web').mkdir(parents=True)
    (temp/'magnolie-organizer/web/anwendung.js').write_text('code: "DE", name: msgid')
    catalog={'countries':{'DE':{'regions':['DE-SN','DE-BY']}}}
    provider={'countries':{}}
    for name,source in [('before',original),('after',candidate)]:
        ns=dict(json=json,re=re,dt=dt,hashlib=hashlib,ROOT=temp)
        exec(source,ns)
        validate=ns['validated_routing']; passed=0
        for label,fixture,expected in probe.cases:
            data=full_fixture(fixture); backup=copy.deepcopy(data)
            try:
                accepted=validate(catalog,provider,data) is data
                reason='accepted'
            except AssertionError as err:
                accepted=False; reason=str(err)
            assert data==backup
            passed+=accepted==expected
            print(f'{name}: {label}: {"PASS" if accepted==expected else "FAIL"}; {reason}')
        print(f'{name}: {passed}/{len(probe.cases)}')
        if name=='before': assert passed==10
        else: assert passed==17
        # invalid signatures must still be refused in both variants
        bad=full_fixture(probe.fixture(probe.a)); bad['sources']['a']['revision']='1'*64
        try: validate(catalog,provider,bad)
        except AssertionError: print(name+': incorrect revision rejected')
        else: raise AssertionError('invalid revision accepted')
