#!/usr/bin/env python3
"""Build factual CZ calendars from saved MŠMT HTML/PDF; originals stay private.

Each format is parsed separately, compared structurally, and checked against
the documented school year. No date or exception is copied from OpenHolidays.
"""
import datetime as dt
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
IDENTITY_RELATIVE = Path('patches/codereview-holiday-regional-2026-11-30/sources/openholidays/raw/CZ-Subdivisions.json')

def find_identity_snapshot(start=ROOT):
    """Locate the prior review evidence in an ancestor repository, if present.

    An exported standalone package need not contain original evidence. In that
    case the optional-originals check and builder require an explicit CLI path;
    the default offline verifier remains independent of these files.
    """
    start=Path(start).resolve()
    for ancestor in (start,*start.parents):
        candidate=ancestor / IDENTITY_RELATIVE
        if candidate.is_file(): return candidate
    return None

IDENTITIES_DEFAULT = find_identity_snapshot()
IDENTITY_URL = 'https://github.com/maik3531/Magnolie-Organizer/blob/853c6f61d6d39b321ebf061f4d9df6b358556d52/patches/codereview-holiday-regional-2026-11-30/sources/openholidays/raw/CZ-Subdivisions.json'
IDENTITY_HASH = '3ec26904009b540386a2c7717c135804732813095d77ed6821b6de42f105c308'
SOURCE_ID = 'cz-msmt-general'
SCOPE = 'general-school-calendar'
MONTHS = {'ledna':1,'února':2,'března':3,'dubna':4,'července':7,'srpna':8,'září':9,'října':10,'prosince':12}
DATE = re.compile(r'(\d{1,2})\.\s*('+'|'.join(MONTHS)+r')\s+(\d{4})')
RANGE = re.compile(r'(\d{1,2})\.\s*(\d{1,2})\.\s*[–-]\s*(\d{1,2})\.\s*(\d{1,2})\.\s*(20\d{2})')
PRAGUE = {'Praha 1 až 5':'CZ-PR-1-5','Praha 6 až 10':'CZ-PR-6-10'}

class Plain(HTMLParser):
    def __init__(self): super().__init__(); self.parts=[]; self.ignored=0
    def handle_starttag(self, tag, attrs):
        if tag in ('script','style'): self.ignored+=1
    def handle_endtag(self, tag):
        if tag in ('script','style'): self.ignored-=1
    def handle_data(self, data):
        if not self.ignored: self.parts.append(data)

def normalized(text):
    return ' '.join(text.replace('\u00ad','').split())

def html_text(raw):
    parser=Plain(); parser.feed(raw); return normalized(' '.join(parser.parts))

def named_date(match):
    day, month, year=match.groups()
    return dt.date(int(year), MONTHS[month], int(day)).isoformat()

def section(text, begin, end):
    return text.split(begin,1)[1].split(end,1)[0]

def parse_calendar(text, start_year):
    text=normalized(text); end_year=start_year+1
    assert f'{start_year}/{end_year}' in text
    assert 'podle sídla školy' in text
    assert all(x in text for x in ('základních školách', 'středních školách', 'základních uměleckých školách', 'konzervatořích'))
    autumn=section(text, 'Podzimní prázdniny', 'Vánoční prázdniny')
    days=re.findall(r'(\d{1,2})\.\s*října', autumn)
    assert len(days)==2 and str(start_year) in autumn
    dates=[dt.date(start_year,10,int(x)) for x in days]
    autumn_ranges=[(dates[0].isoformat(),dates[1].isoformat())] if dates[1]-dates[0]==dt.timedelta(days=1) else [(x.isoformat(),x.isoformat()) for x in dates]
    christmas=[named_date(m) for m in DATE.finditer(section(text,'Vánoční prázdniny','Vyučování začne'))]
    half=[named_date(m) for m in DATE.finditer(section(text,'Jednodenní pololetní prázdniny','Jarní prázdniny'))]
    easter=[named_date(m) for m in DATE.finditer(section(text,'Velikonoční prázdniny','Vyučování ve druhém pololetí'))]
    summer=[named_date(m) for m in DATE.finditer(section(text,'Hlavní prázdniny','Vyučování'))]
    assert (len(christmas),len(half),len(easter),len(summer))==(2,1,1,2)
    spring=section(text,'Jarní prázdniny','Poznámky:')
    found=list(RANGE.finditer(spring)); assert len(found)==6
    groups=[]
    for i,m in enumerate(found):
        a,b,c,d,y=map(int,m.groups()); assert y==end_year
        start,end=dt.date(y,b,a),dt.date(y,d,c)
        assert start.weekday()==0 and end-start==dt.timedelta(days=6)
        tail=spring[m.end():found[i+1].start() if i+1<len(found) else len(spring)].strip()
        names=[normalized(x) for x in tail.split(',')]; assert all(names)
        groups.append({'from':start.isoformat(),'to':end.isoformat(),'districtNames':names})
    members={}
    for label in PRAGUE:
        tail=text.split(label+' jsou městské části:',1)[1]
        tail=tail.split('Praha 6 až 10 jsou městské části:',1)[0] if label=='Praha 1 až 5' else tail.split('Velikonoční prázdniny',1)[0]
        members[label]=[normalized(x).rstrip('.') for x in tail.split(',')]
    assert (len(members['Praha 1 až 5']),len(members['Praha 6 až 10']))==(20,37)
    assert not (set(members['Praha 1 až 5']) & set(members['Praha 6 až 10']))
    return {'schoolYear':f'{start_year}/{end_year}', 'autumn':autumn_ranges,'christmas':christmas,'halfTerm':half[0],
            'easter':easter[0],'summer':summer,'springGroups':groups,'pragueMembers':members}

def iso_directory(raw):
    result={}
    for item in re.findall(r'<li\b[^>]*>(.*?)</li>',raw,re.S):
        text=html_text(item); match=re.search(r'\b(CZ-[A-Z0-9]+)\b',text)
        if not match: continue
        name=text[match.end():].replace('°','').replace('✓','').replace('⟐','').strip()
        name=name.split(', varem',1)[0].strip()
        result[match.group(1)]=name
    return result

def dump(path, value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')

def build(identity_path=IDENTITIES_DEFAULT):
    if identity_path is None:
        raise FileNotFoundError('CZ identity snapshot not found in an ancestor repository. Pass the pinned CZ-Subdivisions.json path as the first CLI argument.')
    identity_path=Path(identity_path)
    raw_identity=identity_path.read_bytes(); assert hashlib.sha256(raw_identity).hexdigest()==IDENTITY_HASH
    manifest=json.loads((ROOT/'source-manifest.json').read_text())
    source_by_id={s['id']:s for s in manifest['sources']}
    years=[]; comparisons=[]
    for start in (2026,2027):
        prefix=f'msmt-calendar-{start}-{start+1}'
        h=(ROOT/'raw'/f'{prefix}-page.html').read_text()
        p=ROOT/'raw'/f'{prefix}-pdf.pdf'
        assert hashlib.sha256(p.read_bytes()).hexdigest()==source_by_id[prefix+'-pdf']['sha256']
        pdf_text=subprocess.run(['pdftotext','-layout',str(p),'-'],check=True,stdout=subprocess.PIPE).stdout.decode()
        html_facts=parse_calendar(html_text(h),start); pdf_facts=parse_calendar(pdf_text,start)
        assert html_facts==pdf_facts, ('HTML/PDF disagreement',start)
        years.append(pdf_facts)
        comparisons.append({'schoolYear':f'{start}/{start+1}','formats':['HTML','PDF'],'sameIssuingAuthority':True,'factsEqual':True,'documentDate':'2022-06-15','documentReference':f'MSMT-12071/2022-{5+start-2026}','sourceIds':[prefix+'-page',prefix+'-pdf']})
    assert years[0]['pragueMembers']==years[1]['pragueMembers']
    directory=iso_directory((ROOT/'raw/eki-iso-3166-cz.html').read_text())
    provider=json.loads(raw_identity); identities=[]
    official_names={name for group in years[0]['springGroups'] for name in group['districtNames']} - set(PRAGUE)
    assert len(official_names)==76
    for parent in provider:
        for item in parent.get('children',[]):
            name=directory[item['isoCode']]
            assert name in official_names, (item['code'],name)
            identities.append({'code':item['code'],'isoCode':item['isoCode'],'officialName':name,
                'existingProviderName':next(x['text'] for x in item['name'] if x['language']=='CS'),
                'administrativeParents':[parent['code']],'kind':'existing-provider-district',
                'dateAuthority':'MŠMT','identityEvidence':['openholidays-cz-identities','eki-iso-3166-cz'],
                'matchMethod':'Existing provider ISO code matches EKI ISO entry; EKI local name exactly matches both MŠMT calendars.'})
    assert len(identities)==76 and {x['officialName'] for x in identities}==official_names
    for label,code in PRAGUE.items():
        identities.append({'code':code,'officialName':label,'administrativeParents':[],
            'kind':'magnolie-school-calendar-group','isProviderSubdivision':False,'isIsoCode':False,
            'publicSubdivisionCode':'CZ-PR','memberNames':years[0]['pragueMembers'][label],
            'dateAuthority':'MŠMT','identityEvidence':['msmt-calendar-2026-2027-pdf','msmt-calendar-2027-2028-pdf'],
            'matchMethod':'Application-owned identity for the exact school-calendar group defined in both official MŠMT footnotes; not an administrative district.'})
    identities.sort(key=lambda x:x['code']); mapping={x['officialName']:x['code'] for x in identities}
    codes=sorted(mapping.values())
    common_groups={frozenset(g['districtNames']):chr(97+i) for i,g in enumerate(years[0]['springGroups'])}
    assert len(common_groups)==6
    for year in years:
        seen=[]
        for group in year['springGroups']:
            group['groupKey']='group-'+common_groups[frozenset(group['districtNames'])]
            group['regions']=sorted(mapping[name] for name in group['districtNames']);seen.extend(group['regions'])
        assert sorted(seen)==codes
    attribution='School holiday facts: Ministerstvo školství, mládeže a tělovýchovy (MŠMT), school years 2026/2027 and 2027/2028; school location governs the spring group. Existing provider identifiers only: OpenHolidays, ODbL-1.0; EKI ISO directory used for identity corroboration. No OpenHolidays dates are used.'
    facts={'schemaVersion':1,'country':'CZ','reviewedOn':'2026-11-30','scope':SCOPE,
        'schoolTypes':['základní školy','střední školy','základní umělecké školy','konzervatoře'],
        'regionBasis':'Seat of school, not pupil residence or UI language.',
        'publishedSchoolYears':years,'sourceComparisons':comparisons,
        'scopeExclusions':['Kindergartens, higher vocational institutions, universities and language schools are not covered by this profile.','School-head discretionary days, individual ministerial exceptions and practical/artistic/sports training deviations are not individually resolved.','Course-specific completion, examinations and report-card dates are not holiday intervals.','Public holidays and cultural watermarks are independent and are not inferred from school break names.'],
        'annualCoverage':{'publicCoverage':{},'schoolCoverage':{}},
        'calendarYearLimitations':{'2026':'Only autumn and Christmas periods from the 2026/2027 publication; January-August 2026 not included.','2027':'Published break periods from the two named school years; no individual-school completeness.','2028':'January through 3 September 2028 periods from 2027/2028 only; later 2028 periods not included.'},
        'publicationReview':{'currentIndexLists':['2026/2027','2027/2028'],'pdfDocumentDates':['2022-06-15'],'publishedCorrectionsObserved':False,'claim':'No newer correction was linked from the inspected ministry index on the review date. This is not a guarantee against later amendments.','legacyPdfUrls':'The old /uploads/O201 paths returned HTML through the web retrieval. Use the actual PDF links followed from the current official pages.'},
        'reuse':{'rawOriginalsRedistributed':False,'blanketOpenLicenseClaimed':False,'policy':'Publish normalized dates, names, explicit source URLs, SHA-256 and limited attribution only; keep source HTML/PDF, full extracted text and screenshots in scratch. Copyright-act fetch was only an unreadable application shell and is not relied upon.','attribution':attribution}}
    evidence={'schemaVersion':1,'country':'CZ','regions':identities,'existingProvider':{'sourceUrl':IDENTITY_URL,'sha256':IDENTITY_HASH,'license':'ODbL-1.0','purpose':'Persist existing user-selection identities only; no calendar values are taken from this provider.'},'sourceIds':['msmt-calendar-2026-2027-pdf','msmt-calendar-2027-2028-pdf','eki-iso-3166-cz'],'flatSelection':True,'genericPragueRegionAuthorizedForSchoolDates':False}
    dump(ROOT/'source-facts.json',facts);dump(ROOT/'region-identity-evidence.json',evidence)
    names={x['code']:{'cs':x['officialName'],'en':x['officialName']+' district','de':'Bezirk '+x['officialName']} for x in identities}
    names['CZ-PR-1-5']={'cs':'Praha 1 až 5 (školní prázdniny)','en':'Praha 1 až 5 (school calendar)','de':'Praha 1 až 5 (Schulferien)'}
    names['CZ-PR-6-10']={'cs':'Praha 6 až 10 (školní prázdniny)','en':'Praha 6 až 10 (school calendar)','de':'Praha 6 až 10 (Schulferien)'}
    labels={'autumn':('Podzimní prázdniny','Autumn break','Herbstferien'),'christmas':('Vánoční prázdniny','Christmas break','Weihnachtsferien'),'half-term':('Pololetní prázdniny','Half-term break','Halbjahresferien'),'easter':('Velikonoční prázdniny','Easter school break','Osterferien'),'summer':('Hlavní prázdniny','Summer break','Sommerferien'),'spring':('Jarní prázdniny','Spring break','Frühlingsferien')}
    entries=[]
    def add(year,kind,start,end,regions,record,nationwide):
        sy=year['schoolYear']; slug=sy.replace('/','-'); cs,en,de=labels[kind]
        entries.append({'country':'CZ','von':start,'bis':end,'name':cs,'names':{'cs':cs,'en':en,'de':de},'art':'school-holiday','providerType':'School','temporalScope':'FullDay','nationwide':nationwide,'regions':regions,
            'comment':f'MŠMT general calendar for ZŠ, SŠ, ZUŠ and conservatories, school year {sy}; school location defines the spring group. School-local days and individual/course-specific deviations are not included.',
            'sourceRecordId':record,'sourceIds':[f'msmt-calendar-{slug}-pdf',f'msmt-calendar-{slug}-page'],'schoolYear':sy})
    for year in years:
        slug=year['schoolYear'].replace('/','-')
        for index,(start,end) in enumerate(year['autumn'],1): add(year,'autumn',start,end,codes,f'autumn-{slug}-{index}',True)
        for key,kind in [('christmas','christmas'),('summer','summer')]:add(year,kind,*year[key],codes,f'{kind}-{slug}',True)
        for key,kind in [('halfTerm','half-term'),('easter','easter')]:add(year,kind,year[key],year[key],codes,f'{kind}-{slug}',True)
        for group in year['springGroups']:add(year,'spring',group['from'],group['to'],group['regions'],f'spring-{group["groupKey"]}-{slug}',False)
    entries.sort(key=lambda x:(x['von'],x['bis'],x['sourceRecordId']))
    used_sources=[x for x in manifest['sources'] if x['id']!='cz-copyright-act']
    calendar={'regions':codes,'publicYears':[],'schoolYears':[2026,2027,2028],'publicCoverage':{},'schoolCoverage':{},'sources':used_sources,'entries':entries,'displayName':'Czechia','sourceLabel':'MŠMT – general school calendar','limitations':facts['scopeExclusions']+list(facts['calendarYearLimitations'].values()),'attribution':attribution,'schoolScope':SCOPE}
    revision=hashlib.sha256(json.dumps(calendar,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    profile={'provider':'official-catalog','country':'CZ','art':'school-holiday','status':'verified','revision':revision,'reviewedOn':'2026-11-30','requiresRegion':True,'regions':codes,'years':[2026,2027,2028],'scope':SCOPE,'name':'Ministerstvo školství, mládeže a tělovýchovy (MŠMT)','url':'https://msmt.gov.cz/vzdelavani/organizace-roku','regionNames':names,'regionParents':{code:[] for code in codes},'regionIdentityEvidence':evidence['existingProvider'],
        'sourceNoticeMaps':{'en':'Public holidays: OpenHolidays. School breaks: MŠMT general calendar for ZŠ, SŠ, ZUŠ and conservatories, based on the school location. Only the published school years 2026/27 and 2027/28: 2026 autumn and Christmas periods, published periods in 2027, and 2028 periods through 3 September. No complete calendar-year or individual-school coverage. School-local days and exceptional calendars are not included.','de':'Feiertage: OpenHolidays. Schulferien: allgemeiner MŠMT-Kalender für ZŠ, SŠ, ZUŠ und Konservatorien nach dem Sitz der Schule. Nur die veröffentlichten Schuljahre 2026/27 und 2027/28: 2026 Herbst- und Weihnachtsferien, veröffentlichte Ferien 2027 und Ferien 2028 bis 3. September. Keine vollständige Kalenderjahr- oder Einzelschulabdeckung. Schulinterne freie Tage und abweichende Sonderkalender sind nicht enthalten.','cs':'Státní svátky: OpenHolidays. Prázdniny: obecný kalendář MŠMT pro ZŠ, SŠ, ZUŠ a konzervatoře podle sídla školy. Pouze zveřejněné školní roky 2026/27 a 2027/28: podzimní a vánoční prázdniny 2026, zveřejněné termíny 2027 a termíny 2028 do 3. září. Nejde o úplné pokrytí kalendářních let ani jednotlivých škol. Ředitelské volno a odlišná organizace školního roku nejsou zahrnuty.'},'calendar':calendar}
    profile['scopeNoticeMaps']={}
    for label,code in PRAGUE.items():
        members=', '.join(years[0]['pragueMembers'][label])
        profile['scopeNoticeMaps'][code]={
            'cs':f'Skupina MŠMT „{label}“ se určuje podle sídla školy, nikoli podle bydliště žáka. Patří sem tyto městské části: {members}. Název skupiny není pouhý číselný rozsah.',
            'en':f'MŠMT group “{label}” follows the location of the school, not the pupil’s residence. Its boroughs are: {members}. The group title is not a simple numerical range.',
            'de':f'Die MŠMT-Gruppe „{label}“ richtet sich nach dem Sitz der Schule, nicht nach dem Wohnort des Kindes. Zugehörige Stadtteile: {members}. Der Gruppentitel bezeichnet keine bloße Nummernspanne.'}
    dump(ROOT/'source-profile.json',profile)
    dump(ROOT/'routing-fragment.json',{'schemaVersion':1,'sources':{SOURCE_ID:profile},'policies':[{'country':'CZ','art':'school-holiday','sources':[SOURCE_ID]}]})
    (ROOT/'canonical-calendar.json').write_bytes(json.dumps(calendar,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())
    print(json.dumps({'sourceId':SOURCE_ID,'regions':len(codes),'entries':len(entries),'revision':revision,'sourceComparisons':comparisons},ensure_ascii=False,indent=2))

if __name__=='__main__':build(Path(sys.argv[1]) if len(sys.argv)>1 else IDENTITIES_DEFAULT)
