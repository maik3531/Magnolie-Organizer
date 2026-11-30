#!/usr/bin/env python3
"""Independent semantic expectations and adversarial checks for the CZ source.

Default: offline facts/profile/evidence consistency and mutation rejection.
--originals: additionally verify all saved source hashes and reparse both formats.
--live: fetch the four current ministry calendar resources and compare semantic
facts without overwriting reviewed facts or redistributing the fetched originals.
"""
import argparse
import concurrent.futures
import copy
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import urllib.request
from build_facts import ROOT, html_text, parse_calendar, iso_directory, IDENTITY_HASH, IDENTITIES_DEFAULT

SOURCE_ID='cz-msmt-general'
PDF_HASHES={'msmt-calendar-2026-2027-pdf':'b78ff9cd2783701124d61b6bbd18bbfc465309d13e3da377d1f5dc2f39c00f47','msmt-calendar-2027-2028-pdf':'f6a57bd49c0d74c5109a1286b9862cb4a8f2b5eabdb3e6b5c002f67a875a7387'}
# Independently transcribed from the issuing ministry documents, not generated
# from profile entries or numeric date formulas.
NATIONAL={
 '2026-2027':{'autumn-1':('2026-10-29','2026-10-30'),'christmas':('2026-12-23','2027-01-03'),'half-term':('2027-01-29','2027-01-29'),'easter':('2027-03-25','2027-03-25'),'summer':('2027-07-01','2027-08-31')},
 '2027-2028':{'autumn-1':('2027-10-27','2027-10-27'),'autumn-2':('2027-10-29','2027-10-29'),'christmas':('2027-12-23','2028-01-02'),'half-term':('2028-02-04','2028-02-04'),'easter':('2028-04-13','2028-04-13'),'summer':('2028-07-01','2028-09-03')},
}
GROUPS={
 'a':'Česká Lípa, Jablonec nad Nisou, Liberec, Semily, Havlíčkův Brod, Jihlava, Pelhřimov, Třebíč, Žďár nad Sázavou, Kladno, Kolín, Kutná Hora, Písek, Náchod, Bruntál',
 'b':'Mladá Boleslav, Příbram, Tábor, Prachatice, Strakonice, Ústí nad Labem, Chomutov, Most, Jičín, Rychnov nad Kněžnou, Olomouc, Šumperk, Opava, Jeseník',
 'c':'Benešov, Beroun, Rokycany, České Budějovice, Český Krumlov, Klatovy, Trutnov, Pardubice, Chrudim, Svitavy, Ústí nad Orlicí, Ostrava-město, Prostějov',
 'd':'Praha 1 až 5, Blansko, Brno-město, Brno-venkov, Břeclav, Hodonín, Vyškov, Znojmo, Domažlice, Tachov, Louny, Karviná',
 'e':'Praha 6 až 10, Cheb, Karlovy Vary, Sokolov, Nymburk, Jindřichův Hradec, Litoměřice, Děčín, Přerov, Frýdek-Místek',
 'f':'Kroměříž, Uherské Hradiště, Vsetín, Zlín, Praha-východ, Praha-západ, Mělník, Rakovník, Plzeň-město, Plzeň-sever, Plzeň-jih, Hradec Králové, Teplice, Nový Jičín',
}
SPRING={
 '2026-2027':{'a':('2027-02-01','2027-02-07'),'b':('2027-02-08','2027-02-14'),'c':('2027-02-15','2027-02-21'),'d':('2027-02-22','2027-02-28'),'e':('2027-03-01','2027-03-07'),'f':('2027-03-08','2027-03-14')},
 '2027-2028':{'a':('2028-02-14','2028-02-20'),'b':('2028-02-21','2028-02-27'),'c':('2028-02-28','2028-03-05'),'d':('2028-03-06','2028-03-12'),'e':('2028-03-13','2028-03-19'),'f':('2028-02-07','2028-02-13')},
}
PRAGUE_MEMBERS={
 'CZ-PR-1-5':'Praha 1, Praha 2, Praha 3, Praha 4, Praha 5, Praha 11, Praha 12, Praha 13, Praha 16, Praha-Kunratice, Praha-Libuš, Praha-Lipence, Praha-Lochkov, Praha-Řeporyje, Praha-Slivenec, Praha-Šeberov, Praha-Újezd, Praha-Velká Chuchle, Praha-Zbraslav, Praha-Zličín',
 'CZ-PR-6-10':'Praha 6, Praha 7, Praha 8, Praha 9, Praha 10, Praha 14, Praha 15, Praha 17, Praha 18, Praha 19, Praha 20, Praha 21, Praha 22, Praha-Kolovraty, Praha-Běchovice, Praha-Benice, Praha-Březiněves, Praha-Čakovice, Praha-Ďáblice, Praha-Dolní Chabry, Praha-Dolní Měcholupy, Praha-Dolní Počernice, Praha-Dubeč, Praha-Klánovice, Praha-Koloděje, Praha-Královice, Praha-Křeslice, Praha-Lysolaje, Praha-Nebušice, Praha-Nedvězí, Praha-Petrovice, Praha-Přední Kopanina, Praha-Satalice, Praha-Suchdol, Praha-Štěrboholy, Praha-Troja, Praha-Vinoř',
}

def digest(value): return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def canonical_facts(facts):
    result=copy.deepcopy(facts)
    for group in result['springGroups']:
        group.pop('groupKey',None);group.pop('regions',None)
    # JSON turns tuple-like intervals into lists.
    return json.loads(json.dumps(result,ensure_ascii=False))

def expected_records():
    result={}
    for year,breaks in NATIONAL.items():
        for key,dates in breaks.items():
            ident=f'autumn-{year}-{key[-1]}' if key.startswith('autumn-') else f'{key}-{year}'
            result[ident]={'dates':dates,'year':year,'group':None}
        for group,dates in SPRING[year].items():result[f'spring-group-{group}-{year}']={'dates':dates,'year':year,'group':group}
    return result

def verify(profile,facts,evidence,manifest):
    checks=[]
    def check(ok,name):
        assert ok,name
        checks.append(name)
    check(profile['country']=='CZ' and profile['provider']=='official-catalog' and profile['art']=='school-holiday','CZ school-only profile')
    check(profile['status']=='verified' and profile['scope']=='general-school-calendar','Reviewed general scope')
    check(profile['requiresRegion'] is True,'Exact selected region required')
    check(profile['years']==[2026,2027,2028],'Only represented calendar years')
    check(profile['calendar']['schoolCoverage']=={} and profile['calendar']['publicCoverage']=={},'No annual deletion authority')
    check(profile['calendar']['publicYears']==[] and profile['calendar']['schoolYears']==profile['years'],'No public-holiday source generation')
    check(profile['revision']==digest(profile['calendar']),'Exact canonical calendar revision')
    identities=evidence['regions'];codes=[r['code'] for r in identities]
    check(len(codes)==len(set(codes))==78 and sorted(codes)==profile['regions']==profile['calendar']['regions'],'78 unique exact region identities')
    check('CZ-PR' not in codes and all(len(c.split('-'))>=3 for c in codes),'No broad Prague or kraj school scope')
    check(profile['regionParents']=={c:[] for c in codes},'Flat school-location selectors')
    check(set(profile['regionNames'])==set(codes),'Exactly one visible region label per selectable scope')
    check(all(set(v)>={'cs','en','de'} and all(0<len(s)<=256 for s in v.values()) for v in profile['regionNames'].values()),'Bounded three-language labels')
    mapped={r['officialName']:r['code'] for r in identities}
    check(len(mapped)==78,'Unambiguous authority-name-to-identity mapping')
    districts=[r for r in identities if r['kind']=='existing-provider-district']
    check(len(districts)==76 and len({r['isoCode'] for r in districts})==76,'76 existing distinct district ISO identities')
    check(evidence['existingProvider']['sha256']==IDENTITY_HASH,'Pinned preexisting provider identity snapshot')
    check(evidence['existingProvider']['license']=='ODbL-1.0','Identity attribution retained')
    check(mapped['Znojmo']=='CZ-JM-ZN' and mapped['Hradec Králové']=='CZ-KR-HK','Authority names bound through independent ISO corroboration')
    check(set(profile['scopeNoticeMaps'])==set(PRAGUE_MEMBERS),'Only exact Prague scope help entries')
    for code,members in PRAGUE_MEMBERS.items():
        row=next(r for r in identities if r['code']==code)
        check(row['kind']=='magnolie-school-calendar-group' and row['isProviderSubdivision'] is False and row['isIsoCode'] is False and row['publicSubdivisionCode']=='CZ-PR',f'{code} explicitly application-owned')
        check(row['memberNames']==members.split(', '),f'{code} exact ministry footnote membership')
        for language in ('cs','en','de'):
            check(members in profile['scopeNoticeMaps'][code][language],f'{code} complete {language} membership help')
    check(set(PRAGUE_MEMBERS['CZ-PR-1-5'].split(', ')).isdisjoint(PRAGUE_MEMBERS['CZ-PR-6-10'].split(', ')),'Prague group membership disjoint')
    sources={s['id']:s for s in profile['calendar']['sources']};listed={s['id']:s for s in manifest['sources']}
    check(len(sources)==len(profile['calendar']['sources']) and sources==listed,'Profile sources exactly match evidence manifest')
    check(all(s['rawFileIncluded'] is False for s in sources.values()),'No redistributed originals')
    for source_id,hash_value in PDF_HASHES.items():check(sources[source_id]['sha256']==hash_value,f'{source_id} pinned actual PDF hash')
    expected=expected_records();rows=profile['calendar']['entries'];records={r['sourceRecordId']:r for r in rows}
    check(len(rows)==len(records)==23 and set(records)==set(expected),'Exactly 23 stable semantic break records')
    for record,exp in expected.items():
        row=records[record];group=exp['group'];year=exp['year']
        check((row['von'],row['bis'])==exp['dates'],record+' exact interval')
        check(row['schoolYear']==year.replace('-','/') and row['country']=='CZ' and row['art']=='school-holiday' and row['providerType']=='School' and row['temporalScope']=='FullDay',record+' bound kind and school year')
        check(row['sourceIds']==[f'msmt-calendar-{year}-pdf',f'msmt-calendar-{year}-page'],record+' direct ministry provenance')
        expected_codes=sorted(mapped[n] for n in GROUPS[group].split(', ')) if group else codes
        check(row['regions']==expected_codes and row['nationwide']==(group is None),record+' exact applicability')
    for year in SPRING:
        seen=[c for g in SPRING[year] for c in records[f'spring-group-{g}-{year}']['regions']]
        check(sorted(seen)==codes,year+' spring partition exactly once per scope')
    for year,count in [(2026,2),(2027,8),(2028,5)]:
        for code in codes:
            selected=[r for r in rows if code in r['regions'] and r['von']<=f'{year}-12-31' and r['bis']>=f'{year}-01-01']
            check(len(selected)==count,f'{code} {year} selected intervals={count}')
    for forbidden in ('2027-10-28','2027-03-26','2027-03-29','2028-04-14','2028-04-17'):
        check(not any(r['von']<=forbidden<=r['bis'] for r in rows),'No invented school interval for '+forbidden)
    for y in facts['publishedSchoolYears']:
        slug=y['schoolYear'].replace('/','-');check(slug in NATIONAL,'Only published school years')
        common=NATIONAL[slug]
        check(y['autumn']==[list(dates) for key,dates in common.items() if key.startswith('autumn-')],slug+' normalized exact autumn segments')
        check(y['christmas']==list(common['christmas']) and y['summer']==list(common['summer']),slug+' normalized exact Christmas and summer')
        check(y['halfTerm']==common['half-term'][0] and y['easter']==common['easter'][0],slug+' normalized exact one-day breaks')
        for group in y['springGroups']:
            key=group['groupKey'].removeprefix('group-')
            check(group['districtNames']==GROUPS[key].split(', ') and (group['from'],group['to'])==SPRING[slug][key],slug+' normalized '+key+' matches independent transcription')
            check(group['regions']==records[f'spring-group-{key}-{slug}']['regions'],slug+' normalized '+key+' region binding')
        check(y['pragueMembers']=={label:PRAGUE_MEMBERS[code].split(', ') for label,code in [('Praha 1 až 5','CZ-PR-1-5'),('Praha 6 až 10','CZ-PR-6-10')]},slug+' normalized complete Prague membership')
    check(facts['annualCoverage']=={'publicCoverage':{},'schoolCoverage':{}},'Facts cannot grant annual coverage')
    check(facts['reuse']['rawOriginalsRedistributed'] is False and facts['reuse']['blanketOpenLicenseClaimed'] is False,'Bounded reuse statement')
    check(all(x['sameIssuingAuthority'] is True for x in facts['sourceComparisons']),'HTML/PDF not misrepresented as independent issuers')
    return checks

def mutations(profile,facts,evidence,manifest):
    cases=[]
    def add(name,fn,which='profile',rehash=True):cases.append((name,fn,which,rehash))
    add('shift Prague spring by one day',lambda p:next(r for r in p['calendar']['entries'] if r['sourceRecordId']=='spring-group-d-2026-2027').update(von='2027-02-23',bis='2027-03-01'))
    add('add unsupported annual school coverage',lambda p:p['calendar'].update(schoolCoverage={'CZ-ST-BN':[2027]}))
    add('add public authority to school source',lambda p:p['calendar'].update(publicCoverage={'CZ-ST-BN':[2027]}))
    add('advertise unpublished 2029',lambda p:p['years'].append(2029))
    add('remove exact region requirement',lambda p:p.update(requiresRegion=False))
    add('inflate source to all school types',lambda p:p.update(scope='all-schools'))
    add('drop a verified break',lambda p:p['calendar']['entries'].pop())
    add('duplicate a break identity',lambda p:p['calendar']['entries'].append(copy.deepcopy(p['calendar']['entries'][0])))
    add('wrong holiday kind',lambda p:p['calendar']['entries'][0].update(art='public-holiday'))
    add('unknown external record provenance',lambda p:p['calendar']['entries'][0].update(sourceIds=['openholidays-values']))
    add('bridge autumn 2027 public holiday',lambda p:next(r for r in p['calendar']['entries'] if r['sourceRecordId']=='autumn-2027-2028-1').update(bis='2027-10-29'))
    add('extend Easter into public holidays',lambda p:next(r for r in p['calendar']['entries'] if r['sourceRecordId']=='easter-2026-2027').update(bis='2027-03-29'))
    add('truncate September 2028 summer tail',lambda p:next(r for r in p['calendar']['entries'] if r['sourceRecordId']=='summer-2027-2028').update(bis='2028-08-31'))
    add('exchange Prague spring groups',lambda p:next(r for r in p['calendar']['entries'] if r['sourceRecordId']=='spring-group-d-2026-2027')['regions'].__setitem__(next(r for r in p['calendar']['entries'] if r['sourceRecordId']=='spring-group-d-2026-2027')['regions'].index('CZ-PR-1-5'),'CZ-PR-6-10'))
    add('broaden one group nationwide',lambda p:next(r for r in p['calendar']['entries'] if r['sourceRecordId'].startswith('spring-')).update(nationwide=True))
    add('bad PDF source hash',lambda p:next(s for s in p['calendar']['sources'] if s['id']=='msmt-calendar-2026-2027-pdf').update(sha256='0'*64))
    add('publish raw originals',lambda p:p['calendar']['sources'][0].update(rawFileIncluded=True))
    add('stale canonical revision',lambda p:p.update(revision='0'*64),rehash=False)
    add('omit Prague member in help',lambda p:p['scopeNoticeMaps']['CZ-PR-1-5'].update(en='Praha 1 to 5 only'))
    add('pretend Prague ID is ISO',lambda e:next(r for r in e['regions'] if r['code']=='CZ-PR-1-5').update(isIsoCode=True),'evidence')
    add('misassign Praha 11',lambda e:next(r for r in e['regions'] if r['code']=='CZ-PR-1-5')['memberNames'].remove('Praha 11'),'evidence')
    add('wrong normalized spring week',lambda f:f['publishedSchoolYears'][0]['springGroups'][0].update(**{'from':'2027-02-08','to':'2027-02-14'}),'facts')
    add('wrong normalized national period',lambda f:f['publishedSchoolYears'][0]['christmas'].__setitem__(0,'2026-12-22'),'facts')
    add('falsely independent PDF issuer',lambda f:f['sourceComparisons'][0].update(sameIssuingAuthority=False),'facts')
    results=[]
    for name,fn,which,rehash in cases:
        p,f,e,m=map(copy.deepcopy,(profile,facts,evidence,manifest));obj={'profile':p,'facts':f,'evidence':e,'manifest':m}[which];fn(obj)
        if rehash:p['revision']=digest(p['calendar'])
        try:verify(p,f,e,m)
        except (AssertionError,KeyError,ValueError) as error:results.append({'case':name,'rejected':True,'reason':str(error)})
        else:raise AssertionError('MUTATION SURVIVED: '+name)
    return results

def originals(facts,manifest,identity_path):
    if identity_path is None:
        raise FileNotFoundError('CZ identity snapshot not found in an ancestor repository. Use --identities /path/to/CZ-Subdivisions.json with --originals.')
    identity_path=Path(identity_path)
    outcomes=[]
    for source in manifest['sources']:
        extension='pdf' if source['id'].endswith('-pdf') or source['id']=='msmt-regulation-2022' else 'html'
        path=ROOT/'raw'/f'{source["id"]}.{extension}'
        assert hashlib.sha256(path.read_bytes()).hexdigest()==source['sha256'],source['id']+' original hash'
        outcomes.append(source['id']+' snapshot hash')
    for year in facts['publishedSchoolYears']:
        slug=year['schoolYear'].replace('/','-');start=int(slug[:4]);prefix='msmt-calendar-'+slug
        for fmt in ('page','pdf'):
            path=ROOT/'raw'/f'{prefix}-{fmt}.{"html" if fmt=="page" else "pdf"}'
            text=html_text(path.read_text()) if fmt=='page' else subprocess.run(['pdftotext','-layout',str(path),'-'],check=True,stdout=subprocess.PIPE).stdout.decode()
            assert canonical_facts(parse_calendar(text,start))==canonical_facts(year),prefix+' '+fmt
            outcomes.append(prefix+' '+fmt+' semantic equality')
    raw=identity_path.read_bytes();assert hashlib.sha256(raw).hexdigest()==IDENTITY_HASH
    directory=iso_directory((ROOT/'raw/eki-iso-3166-cz.html').read_text())
    source={r['code']:r for parent in json.loads(raw) for r in parent.get('children',[])}
    evidence=json.loads((ROOT/'region-identity-evidence.json').read_text())
    for row in evidence['regions']:
        if row['kind']!='existing-provider-district':continue
        actual=source[row['code']]
        assert actual['isoCode']==row['isoCode'] and directory[row['isoCode']]==row['officialName']
        outcomes.append(row['code']+' original ISO identity corroboration')
    return outcomes

def live(facts,manifest):
    chosen=[s for s in manifest['sources'] if re.fullmatch(r'msmt-calendar-202[67]-202[78]-(?:page|pdf)',s['id'])]
    expected={y['schoolYear'].replace('/','-'):y for y in facts['publishedSchoolYears']}
    def one(source):
        request=urllib.request.Request(source['url'],headers={'User-Agent':'Magnolie-Organizer source verification (+https://github.com/maik3531/Magnolie-Organizer/issues/860)'})
        with urllib.request.urlopen(request,timeout=40) as response:
            raw=response.read();status=response.status;resolved=response.url;mime=response.headers.get('Content-Type')
        assert status==200
        if source['id'].endswith('-pdf'):
            assert raw.startswith(b'%PDF-')
            with tempfile.TemporaryDirectory(dir=ROOT) as temp:
                p=Path(temp)/'source.pdf';p.write_bytes(raw)
                text=subprocess.run(['pdftotext','-layout',str(p),'-'],check=True,stdout=subprocess.PIPE).stdout.decode()
        else:text=html_text(raw.decode('utf-8'))
        match=re.search(r'(202\d-202\d)',source['id']);slug=match.group(1)
        assert canonical_facts(parse_calendar(text,int(slug[:4])))==canonical_facts(expected[slug]),source['id']+' changed semantics'
        return {'id':source['id'],'status':status,'resolvedUrl':resolved,'mime':mime,'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'semanticFactsEqual':True,'sameIssuingAuthority':'MŠMT'}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:result=list(pool.map(one,chosen))
    assert len(result)==4
    return result

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--originals',action='store_true');parser.add_argument('--live',action='store_true');parser.add_argument('--output',default='verification.json');parser.add_argument('--identities',type=Path,default=IDENTITIES_DEFAULT);args=parser.parse_args()
    profile,facts,evidence,manifest=[json.loads((ROOT/name).read_text()) for name in ('source-profile.json','source-facts.json','region-identity-evidence.json','source-manifest.json')]
    checks=verify(profile,facts,evidence,manifest);adversarial=mutations(profile,facts,evidence,manifest)
    result={'schemaVersion':1,'ok':True,'verifiedAt':dt.datetime.now(dt.timezone.utc).isoformat(),'positiveChecks':len(checks),'positiveCheckNames':checks,'mutationsRejected':len(adversarial),'mutationCases':adversarial,'profileRevision':profile['revision'],'profileFileSha256':hashlib.sha256((ROOT/'source-profile.json').read_bytes()).hexdigest(),'originalChecks':originals(facts,manifest,args.identities) if args.originals else [],'liveSourceChecks':live(facts,manifest) if args.live else []}
    (ROOT/args.output).write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:result[k] for k in ('ok','positiveChecks','mutationsRejected','profileRevision','profileFileSha256')},indent=2));print(json.dumps({'originalChecks':len(result['originalChecks']),'liveSourceChecks':len(result['liveSourceChecks'])}))

if __name__=='__main__':main()
