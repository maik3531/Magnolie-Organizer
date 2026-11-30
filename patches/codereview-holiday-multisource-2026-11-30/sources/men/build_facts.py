#!/usr/bin/env python3
"""Reconstruct dated MEN school-break facts from frozen primary publications.

No inferred future holiday dates, no school-specific free days, and no public
holiday classification. The JSON is an evidence shard, not a runtime provider.
"""
import copy
import datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

from lxml import html
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent
MONTHS = {'stycznia':1,'lutego':2,'marca':3,'kwietnia':4,'maja':5,
          'czerwca':6,'lipca':7,'sierpnia':8,'września':9,'października':10,
          'listopada':11,'grudnia':12}
MONTH_PATTERN = '|'.join(MONTHS)
RANGE = re.compile(rf'(\d{{1,2}})\s*(?:({MONTH_PATTERN})\s*)?-\s*(\d{{1,2}})\s*({MONTH_PATTERN})\s+(20\d{{2}})')
EXPECTED_REGIONS = {
    'dolnośląskie':('PL-DS','PL-02'),'kujawsko-pomorskie':('PL-KP','PL-04'),
    'lubelskie':('PL-LB','PL-06'),'lubuskie':('PL-LU','PL-08'),
    'łódzkie':('PL-LD','PL-10'),'małopolskie':('PL-MA','PL-12'),
    'mazowieckie':('PL-MZ','PL-14'),'opolskie':('PL-OP','PL-16'),
    'podkarpackie':('PL-PD','PL-18'),'podlaskie':('PL-PK','PL-20'),
    'pomorskie':('PL-PM','PL-22'),'śląskie':('PL-SK','PL-24'),
    'świętokrzyskie':('PL-SL','PL-26'),'warmińsko-mazurskie':('PL-WN','PL-28'),
    'wielkopolskie':('PL-WP','PL-30'),'zachodniopomorskie':('PL-ZP','PL-32'),
}
CHECKS=[]

def require(condition,label):
    if not condition:
        raise AssertionError(label)
    CHECKS.append(label)

def norm(text):
    return re.sub(r'\s+',' ',text.replace('\u00ad','').replace('\x02','').replace('–','-').replace('—','-').replace('-\n','-')).strip()

def daterange(text):
    match=RANGE.search(norm(text))
    if not match:
        raise ValueError('Missing dated Polish interval: '+repr(text))
    sd,sm,ed,em,year=match.groups()
    sm=sm or em
    start=datetime.date(int(year),MONTHS[sm],int(sd))
    end=datetime.date(int(year),MONTHS[em],int(ed))
    if end < start:
        raise ValueError('Reversed interval')
    return start.isoformat(),end.isoformat()

def article(source_id):
    root=html.fromstring((ROOT/'raw'/f'{source_id}.html').read_text(encoding='utf-8'))
    matches=root.xpath('//article[@id="main-content"]//div[contains(concat(" ",normalize-space(@class)," ")," editor-content ")]')
    if len(matches)!=1:
        raise ValueError('Expected one authoritative article body: '+source_id)
    return matches[0].text_content()

def winter_groups(text,year):
    text=norm(text).replace('warmińsko- mazurskie','warmińsko-mazurskie')
    if 'Ferie zimowe' in text and 'Podstawa prawna:' in text:
        text=text.split('Ferie zimowe',1)[1].split('Podstawa prawna:',1)[0]
    matches=list(RANGE.finditer(text))
    matches=[m for m in matches if int(m.group(5))==year]
    if len(matches)!=3:
        raise ValueError(f'Expected three winter groups for {year}')
    groups=[]
    seen=[]
    for index,match in enumerate(matches):
        end=matches[index+1].start() if index+1<len(matches) else len(text)
        grouptext=text[match.end():end].split('Podstawa prawna:')[0]
        # Match whole region names; notably śląskie is not part of dolnośląskie.
        names=[n for n in EXPECTED_REGIONS if re.search(r'(?<![\w-])'+re.escape(n)+r'(?![\w-])',grouptext)]
        if not names:
            raise ValueError('Empty or unrecognized region group')
        start,end=daterange(match.group())
        codes=sorted(EXPECTED_REGIONS[n][0] for n in names)
        seen.extend(codes)
        groups.append({'start':start,'end':end,'regions':codes})
    if len(seen)!=16 or len(set(seen))!=16:
        raise ValueError('A region is missing or occurs in multiple winter groups')
    return groups

def calendar_breaks(text):
    text=norm(text).replace('warmińsko- mazurskie','warmińsko-mazurskie')
    result=[]
    for name in ['Zimowa przerwa świąteczna','Wiosenna przerwa świąteczna','Ferie letnie']:
        rest=text.split(name,1)[1]
        start,end=daterange(rest[:160])
        result.append({'name':name,'start':start,'end':end})
    return result

def pdf_text(source_id,engine):
    path=ROOT/'raw'/f'{source_id}.pdf'
    if engine=='pypdf':
        return '\n'.join(page.extract_text() or '' for page in PdfReader(path).pages)
    if engine=='poppler':
        return subprocess.run(['pdftotext','-layout',str(path),'-'],check=True,capture_output=True,text=True).stdout
    raise ValueError(engine)

def validate_rows(rows,regions):
    ids=[]
    for row in rows:
        if row['country']!='PL' or row['types']!=['School']:
            raise ValueError('Wrong country or date type')
        if not row['regions'] or not set(row['regions'])<=set(regions):
            raise ValueError('Missing/foreign region')
        if row['start']>row['end']:
            raise ValueError('Invalid interval')
        if not row['sourceId'].startswith('pl-men-'):
            raise ValueError('Source identity missing')
        if row['start'][:4] not in ['2025','2026','2027','2028']:
            raise ValueError('Unverified year')
        if row['start'][:4]=='2028' and row['name']!='Ferie zimowe':
            raise ValueError('2028 only has winter evidence')
        ids.append(row['id'])
    if len(ids)!=len(set(ids)):
        raise ValueError('Duplicate source identity')

def main():
    manifest=json.loads((ROOT/'source-manifest.json').read_text())
    sources={s['id']:s for s in manifest['sources']}
    for source in sources.values():
        raw=(ROOT/source['rawPath']).read_bytes()
        require(hashlib.sha256(raw).hexdigest()==source['sha256'],'raw hash '+source['id'])
        require(len(raw)==source['bytes'],'raw length '+source['id'])
    registry_path=ROOT/'raw'/'pl-region-identities.json'
    registry_raw=registry_path.read_bytes()
    registry=json.loads(registry_raw)
    region_entries=[]
    for entry in registry:
        pl_name=next(n['text'] for n in entry['name'] if n['language']=='PL')
        require(EXPECTED_REGIONS.get(pl_name.lower())==(entry['code'],entry['isoCode']),'exact existing identity '+pl_name)
        region_entries.append({'code':entry['code'],'isoCode':entry['isoCode'],'name':pl_name,'kind':'voivodeship'})
    regions=sorted(r['code'] for r in region_entries)
    require(len(set(regions))==16,'exactly 16 distinct Polish voivodeships')
    rows=[]
    observations=[]
    for first,second in [(2025,2026),(2026,2027)]:
        sid=f'men-calendar-{first}-{second}-pdf'
        text_a=pdf_text(sid,'pypdf')
        text_b=pdf_text(sid,'poppler')
        breaks_a=calendar_breaks(text_a)
        breaks_b=calendar_breaks(text_b)
        require(breaks_a==breaks_b,f'independent PDF parser intervals {first}/{second}')
        winter_a=winter_groups(text_a,second)
        winter_b=winter_groups(text_b,second)
        winter_c=winter_groups(article(f'men-winter-{second}'),second)
        require(winter_a==winter_b,f'independent PDF parser region groups {second}')
        require(winter_a==winter_c,f'MEN PDF versus separate winter publication {second}')
        for i,b in enumerate(breaks_a):
            row={'id':f'pl-men-{first}-{second}-'+['christmas','spring','summer'][i],
                 'country':'PL',**b,'regions':regions,'types':['School'],
                 'temporalScope':'FullDay','sourceId':f'pl-men-{first}-{second}',
                 'schoolYear':f'{first}/{second}','evidence':[sid]}
            rows.append(row)
        for i,b in enumerate(winter_a):
            rows.append({'id':f'pl-men-{first}-{second}-winter-{i+1}',
                         'country':'PL','name':'Ferie zimowe',**b,'types':['School'],
                         'temporalScope':'FullDay','sourceId':f'pl-men-{first}-{second}',
                         'schoolYear':f'{first}/{second}','evidence':[sid,f'men-winter-{second}']})
        # Keep parser extraction separate from publishable product data.
        (ROOT/f'{sid}.txt').write_text(text_a)
        observations.append({'schoolYear':f'{first}/{second}','primary':sid,'winterComparison':f'men-winter-{second}','pdfParsers':['pypdf','poppler-pdftotext']})
    groups_2028=winter_groups(article('men-winter-2028'),2028)
    for i,b in enumerate(groups_2028):
        rows.append({'id':f'pl-men-2027-2028-winter-{i+1}','country':'PL','name':'Ferie zimowe',**b,
                     'types':['School'],'temporalScope':'FullDay','sourceId':'pl-men-winter-2028',
                     'schoolYear':'2027/2028','evidence':['men-winter-2028']})
    for row in rows:
        if row['name']=='Ferie zimowe':
            require((datetime.date.fromisoformat(row['end'])-datetime.date.fromisoformat(row['start'])).days==13,'winter interval is exactly 14 days '+row['id'])
    announcement=norm(article('men-announcement-2026-2027'))
    require(winter_groups(announcement,2027)==winter_groups(article('men-winter-2027'),2027),'MEN announcement versus separate 2027 winter groups')
    for fragment in ['od 23 do 31 grudnia 2026','od 25 do 30 marca 2027','od 26 czerwca do 31 sierpnia 2027']:
        require(fragment in announcement,'MEN announcement independently contains '+fragment)
    validate_rows(rows,regions)
    require(len(rows)==15,'12 ordinary calendar intervals plus 3 winter-2028 intervals')
    rows.sort(key=lambda r:(r['start'],r['end'],r['id']))
    by_id={r['id']:r for r in rows}
    require(by_id['pl-men-2025-2026-christmas']['end']=='2025-12-31','No invented January 2026 extension')
    require(by_id['pl-men-2026-2027-summer']['start']=='2027-06-26','No final-class April end treated as summer for everybody')
    for year in [2026,2027,2028]:
        for region in regions:
            matching=[r for r in rows if r['name']=='Ferie zimowe' and r['start'].startswith(str(year)) and region in r['regions']]
            require(len(matching)==1,f'exclusive winter selection {year}/{region}')
    # Independent, explicit probes for the provider abbreviation traps.
    expected=[('PL-LB','2026-02-16'),('PL-LU','2026-02-16'),('PL-PD','2026-02-16'),('PL-PK','2026-01-19'),('PL-SK','2026-02-16'),('PL-SL','2026-01-19'),('PL-LB','2027-02-01'),('PL-LU','2027-02-15'),('PL-SK','2027-01-18'),('PL-SL','2027-02-01')]
    for region,start in expected:
        require(any(r['name']=='Ferie zimowe' and r['start']==start and region in r['regions'] for r in rows),'independent region/date probe '+region+' '+start)
    mutations=[]
    for label,change in [
        ('foreign-country',lambda rs:rs[0].update(country='CZ')),
        ('foreign-region',lambda rs:rs[0].update(regions=['DE-SN'])),
        ('public-holiday-type',lambda rs:rs[0].update(types=['Public'])),
        ('unpublished-year',lambda rs:rs[0].update(start='2029-01-01',end='2029-01-02')),
        ('invented-summer-2028',lambda rs:rs[-1].update(name='Ferie letnie')),
    ]:
        mutant=copy.deepcopy(rows);change(mutant)
        try:
            validate_rows(mutant,regions)
        except ValueError:
            mutations.append({'case':label,'rejected':True})
        else:
            raise AssertionError('Mutation accepted: '+label)
    publication={
        'men-calendar-2025-2026-page':'2025-04-29',
        'men-calendar-2025-2026-pdf':'2025-07-08',
        'men-calendar-2026-2027-page':'2026-05-15',
        'men-calendar-2026-2027-pdf':'2026-05-15',
        'men-winter-2026':'2024-06-25','men-winter-2027':'2025-05-16','men-winter-2028':'2026-04-02',
        'men-announcement-2026-2027':'2026-05-15','men-school-year-regulation':'2023-06-27'}
    fact_sources=[]
    for source in sources.values():
        item=copy.deepcopy(source)
        if source['id'] in publication:
            item['publishedOrFileRevisionOn']=publication[source['id']]
            if source['id']=='men-calendar-2025-2026-pdf':
                item['dateBasis']='revision token 20250708 in the attachment filename on the MEN landing page; not a second publication assertion'
        fact_sources.append(item)
    facts={'schemaVersion':1,'reviewedOn':'2026-11-30','country':'PL',
           'sourceFamily':'pl-men','authority':'Ministerstwo Edukacji Narodowej',
           'scope':{'name':'General MEN school holiday periods',
                    'included':'Standard public primary and secondary school holiday periods under the cited school-year regulation, selected by voivodeship.',
                    'excluded':['public art schools','schools in correctional institutions and juvenile shelters','preschools and universities','school-local additional free days','school-specific examination-free days','unverified independent-school calendars','special boarding-school merged winter/Christmas calendars','individual final-class and adult-school end-of-lessons schedules'],
                    'regulationSource':'men-school-year-regulation','allSchoolsOrGroupsComplete':False},
           'calendarAvailability':{'2025':{'positiveFacts':True,'completeCalendarYear':False,'reason':'Only the December break from school year 2025/26 is included.'},
                                   '2026':{'positiveFacts':True,'generalMENPeriodsPublished':True,'completeCalendarYear':False,'reason':'The ordinary MEN periods for 2026 are present; no complete-school/group or local-day coverage is claimed.'},
                                   '2027':{'positiveFacts':True,'completeCalendarYear':False,'reviewedThrough':'2027-08-31','reason':'2026/27 published; the late-2027 school-calendar publication is not established.'},
                                   '2028':{'positiveFacts':True,'completeCalendarYear':False,'reason':'Only the separately announced winter-break groups are published in this shard.'}},
           'coverage':{'public':[],'school':[],'deletionAuthority':False,
                       'supportedOrdinarySchoolYearWindows':[{'schoolYear':'2025/2026','start':'2025-09-01','end':'2026-08-31'},{'schoolYear':'2026/2027','start':'2026-09-01','end':'2027-08-31'}],
                       'note':'School-year publication windows do not certify every school type or grant full-year replacement of existing data.'},
           'regionIdentityEvidence':{'sourceUrl':'https://github.com/maik3531/Magnolie-Organizer/blob/853c6f61d6d39b321ebf061f4d9df6b358556d52/patches/codereview-holiday-regional-2026-11-30/sources/openholidays/raw/PL-Subdivisions.json',
                                    'localPath':'raw/pl-region-identities.json','sha256':hashlib.sha256(registry_raw).hexdigest(),
                                    'purpose':'Compatibility with existing user selections only; no holiday date is taken from OpenHolidays.',
                                    'originalProvider':'OpenHolidays API','license':'ODbL-1.0'},
           'regions':sorted(region_entries,key=lambda r:r['code']),
           'sources':fact_sources,'rows':rows,
           'reuse':{'policyUrl':'https://www.gov.pl/web/gov/prawa-autorskie','policySource':'govpl-copyright',
                    'facts':'Product data are selected dates, province names and calendar classifications with provenance.',
                    'officialMaterials':'Gov.pl states that using official materials does not require permission of the Minister of Digital Affairs.',
                    'textLicense':'Gov.pl identifies ordinary textual content as CC BY-SA 4.0 unless otherwise indicated; third-party and audiovisual materials have distinct conditions.',
                    'attribution':'Ministerstwo Edukacji Narodowej / Gov.pl; selected and normalized for Magnolie Organizer, retrieved 30 November 2026.',
                    'noAudiovisualAssets':True},
           'verification':{'checks':len(CHECKS),'mutations':mutations,'parserAndPublicationComparisons':observations,
                           'independenceLimit':'The MEN PDF, separate winter announcement and news announcement are distinct publications/extractions of the same governmental authority, not independent authorities.'}}
    encoded=json.dumps(facts,ensure_ascii=False,indent=2)+'\n'
    (ROOT/'source-facts.json').write_text(encoded)
    results={'ok':True,'checks':len(CHECKS),'checkDescriptions':CHECKS,'mutations':mutations,
             'rowCount':len(rows),'regionCount':len(regions),'sourceCount':len(fact_sources),
             'sourceFactsSha256':hashlib.sha256(encoded.encode()).hexdigest(),
             'dateFactsDoNotDependOnOpenHolidays':True,'nativeOrProductExecution':False}
    (ROOT/'verification.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:v for k,v in results.items() if k!='checkDescriptions'},ensure_ascii=False,indent=2))

if __name__=='__main__':
    main()
