#!/usr/bin/env python3
"""Build the reviewed CA/AU/NZ calendar shard without network or third-party code.

All published dates and rules below were checked against the pinned official
responses in sources.json. This is a reviewed snapshot, not an extrapolating
perpetual holiday algorithm. Only 2026 and 2027 are emitted. School periods are
inclusive. Coverage is deliberately separate from positive date availability.
"""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
YEARS = (2026, 2027)
REVIEWED = '2026-11-29'
EASTER = {2026: dt.date(2026, 4, 5), 2027: dt.date(2027, 3, 28)}


def iso(year, md):
    return f'{year}-{md}'


def monday(year, month, ordinal=1):
    first = dt.date(year, month, 1)
    return first + dt.timedelta(days=(-first.weekday()) % 7 + 7 * (ordinal - 1))


def profile():
    return dict(regions=[], regionNames={}, allowAllRegions=False,
                publicYears=list(YEARS), schoolYears=list(YEARS),
                publicCoverage={}, schoolCoverage={}, sources=[], entries=[],
                workingDayOverrides=[], limitations=[],
                sourceNoticeMaps={}, scopeNoticeMaps={})


def region(p, code, en, fr=None, coverage=(), notice=None):
    p['regions'].append(code)
    p['regionNames'][code] = {'en': en, 'fr': fr or en}
    p['publicCoverage'][code] = list(coverage)
    p['schoolCoverage'][code] = []
    if notice:
        p['scopeNoticeMaps'][code] = notice


def add(p, country, date, name, regions, source_ids, *, end=None,
        school=False, comment='', role='actual', scope=None, names=None, **extra):
    date = str(date)
    row = dict(country=country, von=date, bis=str(end or date), name=name,
               art='school-holiday' if school else 'public-holiday',
               providerType='School' if school else 'Public',
               temporalScope='FullDay', comment=(f'Dates: {date}–{end}. ' if end and str(end)!=date else f'Date: {date}. ')+comment, nationwide=False,
               regions=list(regions), sourceIds=list(source_ids))
    if scope:
        row['calendarScope'] = scope
    if not school:
        row['holidayRole'] = role
    if names:
        row['names'] = {'EN': name, **names}
    row.update(extra)
    p['entries'].append(row)


def canada():
    p = profile()
    notice = {
        'en': 'Statutory calendar dates for the selected employment jurisdiction. Eligibility, substitute days and employer agreements vary. These are not a federal public-service closure calendar. School dates are a partial regional selection; keep local school imports.',
        'fr': 'Dates légales des jours fériés pour le régime d’emploi choisi. L’admissibilité, les jours de remplacement et les accords avec l’employeur varient. Ce calendrier ne correspond pas aux fermetures de la fonction publique fédérale. Les vacances scolaires sont une sélection régionale partielle ; conservez les imports locaux.'}
    p['sourceNoticeMaps'] = notice
    jurisdictions = {
        'AB': ('Alberta', 'Alberta', 'ca-ab-public', ['ny','family','good','victoria','canada','labour','thanks','remembrance','christmas']),
        'BC': ('British Columbia', 'Colombie-Britannique', 'ca-bc-public', ['ny','family','good','victoria','canada','bc','labour','truth','thanks','remembrance','christmas']),
        'MB': ('Manitoba', 'Manitoba', 'ca-mb-public', ['ny','riel','good','victoria','canada','labour','orange','thanks','christmas']),
        'NB': ('New Brunswick', 'Nouveau-Brunswick', 'ca-nb-public-indexed', ['ny','family','good','canada','nb','labour','remembrance','christmas']),
        'NL': ('Newfoundland and Labrador', 'Terre-Neuve-et-Labrador', 'ca-nl-public', ['ny','good','memorial','labour','remembrance','christmas']),
        'NS': ('Nova Scotia', 'Nouvelle-Écosse', 'ca-ns-public', ['ny','heritage','good','canada','labour','christmas']),
        'NT': ('Northwest Territories', 'Territoires du Nord-Ouest', 'ca-nt-public', ['ny','good','victoria','indigenous','canada','august','labour','truth','thanks','remembrance','christmas']),
        'NU': ('Nunavut', 'Nunavut', 'ca-nu-public', ['ny','good','victoria','canada','nunavut','august','labour','truth','thanks','remembrance','christmas']),
        'ON': ('Ontario', 'Ontario', 'ca-on-definitions-indexed', ['ny','family','good','victoria','canada','labour','thanks','christmas','boxing']),
        'PE': ('Prince Edward Island', 'Île-du-Prince-Édouard', 'ca-pe-guide', ['ny','islander','good','canada','labour','truth','remembrance','christmas']),
        'QC': ('Québec — common dates; Easter choice required', 'Québec — dates communes ; choix de Pâques nécessaire', 'ca-qc-public', ['ny','patriots','quebec','canada','labour','thanks','christmas']),
        'SK': ('Saskatchewan', 'Saskatchewan', 'ca-sk-public', ['ny','family','good','victoria','canada','sk','labour','thanks','remembrance','christmas']),
        'YT': ('Yukon', 'Yukon', 'ca-yt-public', ['ny','good','victoria','indigenous','canada','discovery','labour','truth','thanks','remembrance','christmas'])}
    for short, (en, fr, source, keys) in jurisdictions.items():
        # ON/NB have authoritative indexed evidence but direct retrieval was 403.
        # A complete source-capture claim is intentionally withheld for these two.
        coverage = YEARS if short not in ('QC','ON','NB') else ()
        region(p, 'CA-'+short, en+' — employment-standards holiday dates' if short!='QC' else en,
               fr+' — jours fériés selon les normes d’emploi' if short!='QC' else fr, coverage, notice)
    region(p, 'CA-FED', 'Federally regulated employment — statutory dates',
           'Emploi de compétence fédérale — dates légales', YEARS, notice)
    region(p, 'CA-QC-GF', 'Québec — Good Friday chosen by employer',
           'Québec — Vendredi saint choisi par l’employeur', YEARS, notice)
    region(p, 'CA-QC-EM', 'Québec — Easter Monday chosen by employer',
           'Québec — Lundi de Pâques choisi par l’employeur', YEARS, notice)
    p['mutuallyExclusiveRegions'] = [p['regions'].copy()]
    labels = {
        'ny': ("New Year's Day", 'Jour de l’An'), 'family': ('Family Day', 'Jour de la famille'),
        'good': ('Good Friday', 'Vendredi saint'), 'easter': ('Easter Monday', 'Lundi de Pâques'),
        'victoria': ('Victoria Day', 'Fête de la Reine'), 'canada': ('Canada Day', 'Fête du Canada'),
        'labour': ('Labour Day', 'Fête du Travail'), 'thanks': ('Thanksgiving', 'Action de grâce'),
        'remembrance': ('Remembrance Day', 'Jour du Souvenir'), 'christmas': ('Christmas Day', 'Noël'),
        'boxing': ('Boxing Day', 'Lendemain de Noël'),
        'truth': ('National Day for Truth and Reconciliation', 'Journée nationale de la vérité et de la réconciliation'),
        'orange': ('Orange Shirt Day', 'Journée du chandail orange'),
        'riel': ('Louis Riel Day', 'Journée Louis Riel'), 'bc': ('B.C. Day', 'Fête de la Colombie-Britannique'),
        'nb': ('New Brunswick Day', 'Fête du Nouveau-Brunswick'),
        'sk': ('Saskatchewan Day', 'Fête de la Saskatchewan'),
        'heritage': ('Nova Scotia Heritage Day', 'Journée du patrimoine de la Nouvelle-Écosse'),
        'islander': ('Islander Day', 'Fête des Insulaires'),
        'memorial': ('Memorial Day (Canada Day)', 'Jour commémoratif (fête du Canada)'),
        'indigenous': ('National Indigenous Peoples Day', 'Journée nationale des peuples autochtones'),
        'nunavut': ('Nunavut Day', 'Fête du Nunavut'),
        'august': ('August Civic Holiday', 'Congé civique d’août'),
        'discovery': ('Discovery Day', 'Jour de la Découverte'),
        'patriots': ('National Patriots’ Day', 'Journée nationale des patriotes'),
        'quebec': ('Québec National Holiday', 'Fête nationale du Québec')}
    for y in YEARS:
        dates = {k: dt.date(y, m, d) for k,m,d in [
            ('ny',1,1),('canada',7,1),('memorial',7,1),('truth',9,30),('orange',9,30),
            ('remembrance',11,11),('christmas',12,25),('boxing',12,26),
            ('indigenous',6,21),('nunavut',7,9),('quebec',6,24)]}
        for key in ('family','riel','heritage','islander'): dates[key] = monday(y,2,3)
        for key in ('bc','nb','sk','august'): dates[key] = monday(y,8)
        dates.update(good=EASTER[y]-dt.timedelta(days=2), easter=EASTER[y]+dt.timedelta(days=1),
                     labour=monday(y,9), thanks=monday(y,10,2), discovery=monday(y,8,3))
        dates['victoria'] = dates['patriots'] = max(dt.date(y,5,d) for d in range(18,25) if dt.date(y,5,d).weekday()==0)
        for short, (en, fr, source, keys) in jurisdictions.items():
            scope = 'CA-'+short
            regions = [scope, 'CA-QC-GF', 'CA-QC-EM'] if short=='QC' else [scope]
            for key in keys:
                sources = [source]
                if short=='NS' and key=='heritage': sources.append('ca-ns-heritage')
                if short=='NT' and key=='indigenous': sources.append('ca-nt-indigenous-act')
                if short=='NU': sources.append('ca-nu-dates')
                if short=='PE':
                    sources.append('ca-pe-act-old' if dates[key]<dt.date(2026,6,30) else 'ca-pe-act-current')
                    if key=='islander':sources.append('ca-pe-islander')
                if short=='NB': sources.append('ca-nb-dates-indexed')
                # Common calendar-date rules are documented explicitly by Ontario;
                # year-specific dates are cross-checked against AB/BC/Yukon tables.
                if short in ('NL','NS','NT','NU','PE','SK'):
                    sources.append('ca-yt-public' if key not in ('family','heritage','islander','august','sk','nunavut') else 'ca-ab-public')
                add(p, 'CA', dates[key], labels[key][0], regions, sources,
                    scope=scope+'-STATUTORY', names={'FR':labels[key][1]},
                    comment=f'{en.split(" —")[0]}: statutory date under the provincial/territorial employment-standards calendar. Entitlement and substitute leave depend on the applicable law and work schedule; no automatic Monday substitute is asserted.')
        for scope, key in [('CA-QC-GF','good'),('CA-QC-EM','easter')]:
            add(p,'CA',dates[key],labels[key][0],[scope],['ca-qc-public'],scope=scope,
                names={'FR':labels[key][1]}, comment='Québec employment standards: the employer chooses Good Friday OR Easter Monday. This scope includes only the selected alternative; do not combine both scopes.')
        for key in ['ny','good','victoria','canada','labour','truth','thanks','remembrance','christmas','boxing']:
            add(p,'CA',dates[key],labels[key][0],['CA-FED'],['ca-federal-general','ca-yt-public'],
                scope='CA-FEDERAL-LABOUR-CODE', names={'FR':labels[key][1]},
                comment='Canada Labour Code general-holiday date for federally regulated employment. This is not the federal public-service or CRA closure calendar. A replacement may be before or after the statutory date or arranged by agreement; no Monday substitute is assumed.')
    # The Manitoba regulation fixes the last-Monday-in-March school vacation.
    for y in YEARS:
        begin=max(dt.date(y,3,d) for d in range(25,32) if dt.date(y,3,d).weekday()==0)
        add(p,'CA',begin,'Spring vacation',['CA-MB'],['ca-mb-school-law','ca-mb-school'],
            end=begin+dt.timedelta(days=4),school=True,scope='CA-MB-SCHOOL-REGULATION',
            names={'FR':'Semaine de relâche'},comment='Manitoba school vacation: the week beginning on the last Monday in March; published school days Monday–Friday inclusive. Christmas, summer and local school-board calendars are not asserted complete.')
    for begin,end in [('2026-12-21','2027-01-01'),('2027-03-15','2027-03-19'),('2027-12-20','2028-01-02')]:
        add(p,'CA',begin,'Mid-winter break' if begin[5:7]=='03' else 'Christmas break',
            ['CA-ON'],['ca-on-school-indexed'],end=end,school=True,scope='CA-ON-MINISTRY-SCHOOL-DATES',
            comment='Ontario Ministry of Education published school-calendar vacation interval, inclusive. Local board calendars and other school-year dates require separate verification. Source evidence is an indexed official-page response because direct retrieval returned HTTP 403.')
    p['limitations'] = [
        'Public coverage means the statutory-date list for the chosen employment jurisdiction, not an individual employee entitlement or substitute-leave calendar.',
        'No province-wide employer closure or nationwide school-completeness claim. Federal public service and CRA calendars are not used as general public-holiday lists.',
        'Québec requires one Easter choice; CA-QC alone is intentionally incomplete. Nova Scotia Remembrance Day has separate legislation and is not a general Labour Standards Code paid holiday.',
        'Ontario and New Brunswick direct source downloads returned HTTP 403. Authoritative indexed official-page evidence is retained transparently; complete-source verification is withheld for those scopes.',
        'No invented Monday observances. Newfoundland and Labrador government-only additional holidays, Alberta optional holidays, Manitoba Boxing Day and other non-general observances are not promoted to statutory status.',
        'Only Manitoba spring vacations and the available Ontario ministry intervals are included for schools; all schoolCoverage values remain empty.']
    return p


def australia():
    p=profile()
    p['sourceNoticeMaps']={
        'en':'Official state/territory dates for 2026–2027. Choose the precise area. Statewide scopes exclude local show holidays and regional replacements. Part-day holidays include their hours. School entries are standard public-school breaks, not complete calendars for every school.',
        'fr':'Dates officielles des États et territoires pour 2026–2027. Choisissez la zone précise. Les périmètres communs à un État excluent les fêtes locales et les remplacements régionaux. Les jours fériés partiels indiquent leurs horaires. Les vacances suivent le calendrier public standard et ne constituent pas un calendrier complet pour chaque école.'}
    states={'ACT':'Australian Capital Territory','NSW':'New South Wales','NT':'Northern Territory','QLD':'Queensland','SA':'South Australia','TAS':'Tasmania','VIC':'Victoria','WA':'Western Australia'}
    for s,n in states.items():
        region(p,'AU-'+s,n+' — statewide dates',coverage=YEARS if s in ('ACT','SA') else (),notice=p['sourceNoticeMaps'])
    extra={
        'AU-NSW-EAST':('NSW — Eastern Division public-school calendar','NSW'),
        'AU-NSW-WEST':('NSW — Western Division public-school calendar','NSW'),
        'AU-QLD-BRISBANE':('Queensland — Brisbane show-holiday area','QLD'),
        'AU-NT-ALICE':('Northern Territory — Alice Springs show region','NT'),
        'AU-NT-TENNANT':('Northern Territory — Tennant Creek show region','NT'),
        'AU-NT-KATHERINE':('Northern Territory — Katherine show region','NT'),
        'AU-NT-DARWIN':('Northern Territory — Darwin show region','NT'),
        'AU-NT-BORROLOOLA':('Northern Territory — Borroloola show region','NT'),
        'AU-VIC-MELBOURNE':('Victoria — Melbourne Cup date applies','VIC'),
        'AU-WA-STANDARD':('Western Australia — standard King’s Birthday date','WA'),
        'AU-WA-KARRATHA':('Western Australia — Karratha local-government district','WA'),
        'AU-WA-PORT-HEDLAND':('Western Australia — Port Hedland local-government district','WA'),
        'AU-TAS-HOBART':('Tasmania — Hobart municipal area','TAS'),
        'AU-TAS-KING-ISLAND':('Tasmania — King Island municipal area','TAS'),
        'AU-TAS-CIRCULAR-HEAD':('Tasmania — Circular Head municipal area','TAS'),
        'AU-TAS-BURNIE':('Tasmania — Burnie / Waratah-Wynyard / West Coast','TAS'),
        'AU-TAS-LAUNCESTON-SHOW':('Tasmania — Royal Launceston Show area','TAS'),
        'AU-TAS-FLINDERS':('Tasmania — Flinders Island municipal area','TAS'),
        'AU-TAS-DEVONPORT-SHOW':('Tasmania — Devonport / Kentish / Latrobe','TAS'),
        'AU-TAS-PUBLIC-SERVICE':('Tasmania — public service statewide dates','TAS')}
    for code,(name,s) in extra.items():
        coverage = YEARS if code=='AU-QLD-BRISBANE' or code.startswith('AU-NT-') else ()
        if code in ('AU-VIC-MELBOURNE','AU-WA-KARRATHA','AU-WA-PORT-HEDLAND'): coverage=(2026,)
        # Standard WA exceptions for 2027 are not fully published; no regional completeness inferred.
        region(p,code,name,coverage=coverage,notice=p['sourceNoticeMaps'])
    def regions(s): return ['AU-'+s]+[c for c,(_,parent) in extra.items() if parent==s]
    def pub(s,y,md,name,role='actual',rs=None,comment='',original=None,**kwargs):
        source='au-vic-'+str(y) if s=='VIC' else 'au-'+s.lower()+'-public'
        add(p,'AU',iso(y,md),name,rs or regions(s),[source],role=role,
            scope='AU-'+s+'-PUBLISHED-DATES',
            comment=comment or f'{states[s]} official published public-holiday date. Statewide scope excludes locality-only holidays and employer-specific substitutions.',
            **({'originalDate':iso(y,original)} if original else {}),**kwargs)
    for y in YEARS:
        e=EASTER[y]
        for s in states:
            pub(s,y,'01-01',"New Year's Day"); pub(s,y,'01-26','Australia Day')
            pub(s,y,(e-dt.timedelta(days=2)).strftime('%m-%d'),'Good Friday')
            if s in ('ACT','NSW','NT','QLD','SA','VIC'):
                pub(s,y,(e-dt.timedelta(days=1)).strftime('%m-%d'),'Easter Saturday')
            if s!='TAS' or y==2027:
                pub(s,y,e.strftime('%m-%d'),'Easter Sunday')
            pub(s,y,(e+dt.timedelta(days=1)).strftime('%m-%d'),'Easter Monday')
            if y==2027 and s in ('NT','QLD'):
                pub(s,y,'04-26','Anzac Day (observed)',role='observed',original='04-25')
            elif y==2027 and s=='ACT':
                pub(s,y,'04-25','Additional public holiday for Anzac Day',role='additional',original='04-26')
                pub(s,y,'04-26','Anzac Day',role='observed',original='04-25')
            else:
                pub(s,y,'04-25','Anzac Day')
                if s in ('ACT','NSW','WA'):
                    pub(s,y,'04-27' if y==2026 else '04-26','Additional public holiday for Anzac Day',role='additional',original='04-25')
            if s not in ('QLD','WA'):
                pub(s,y,'06-08' if y==2026 else '06-14','King’s Birthday')
            pub(s,y,'12-25','Christmas Day')
            if y==2027:
                pub(s,y,'12-27','Additional public holiday for Christmas Day',role='additional',original='12-25')
            if s=='TAS':
                pub(s,y,'12-28','Boxing Day (observed)',role='observed',original='12-26')
            else:
                box='Proclamation Day' if s=='SA' else 'Boxing Day'
                pub(s,y,'12-26',box)
                pub(s,y,'12-28','Additional public holiday for '+box,role='additional',original='12-26')
        for s,name,dates in [
            ('ACT','Canberra Day',('03-09','03-08')),
            ('ACT','Reconciliation Day',('06-01','05-31')),
            ('ACT','Labour Day',('10-05','10-04')),
            ('NSW','Labour Day',('10-05','10-04')),
            ('NT','May Day',('05-04','05-03')),
            ('NT','Picnic Day',('08-03','08-02')),
            ('QLD','Labour Day',('05-04','05-03')),
            ('QLD','King’s Birthday',('10-05','10-04')),
            ('SA','Adelaide Cup Day',('03-09','03-08')),
            ('SA','Labour Day',('10-05','10-04')),
            ('TAS','Eight Hours Day',('03-09','03-08')),
            ('VIC','Labour Day',('03-09','03-08')),
            ('WA','Labour Day',('03-02','03-01')),
            ('WA','Western Australia Day',('06-01','06-07'))]:
            pub(s,y,dates[y-2026],name)
        for s,start,tz in [('NT','19:00','Australia/Darwin'),('SA','19:00','Australia/Adelaide'),('QLD','18:00','Australia/Brisbane')]:
            for md,name in [('12-24','Christmas Eve'), *([] if s=='QLD' else [('12-31',"New Year's Eve")])]:
                pub(s,y,md,name+f' ({start}–24:00)',temporalScope='PartDay',startTime=start,endTime='24:00',timeZone=tz,
                    comment=f'{states[s]} statutory part-day holiday from {start} to midnight (24:00) local time, {tz}. It is not a full-day holiday; no full-day leave deduction.')
        pub('QLD',y,'08-12' if y==2026 else '08-11','Royal Queensland Show',rs=['AU-QLD-BRISBANE'],
            comment='Royal Queensland Show public holiday: Brisbane show-holiday area only. Other Queensland localities have different show dates.')
        for code,name,dates in [
            ('ALICE','Alice Springs',('07-03','07-02')),('TENNANT','Tennant Creek',('07-10','07-09')),
            ('KATHERINE','Katherine',('07-17','07-16')),('DARWIN','Darwin',('07-24','07-23')),
            ('BORROLOOLA','Borroloola',('08-14','08-13'))]:
            pub('NT',y,dates[y-2026],name+' Show Day',rs=['AU-NT-'+code],
                comment=f'Northern Territory {name} show-day region only, as defined by the official NT show-day regions map; not a territory-wide holiday.')
        pub('VIC',y,'11-03' if y==2026 else '11-02','Melbourne Cup',rs=['AU-VIC-MELBOURNE'],
            comment='Victoria: standard Melbourne Cup public-holiday date. Select this scope only if the local council has not arranged an alternative non-metro holiday.')
        pub('WA',y,'09-28' if y==2026 else '09-27','King’s Birthday',rs=['AU-WA-STANDARD'],
            comment='Western Australia: standard King’s Birthday date only. This date is not a public holiday in local-government areas that observe an alternative. 2027 regional alternatives were not yet published at review.')
        # Ordinary workplaces only. Public-service-only cup days are not promoted.
        pub('TAS',y,'02-09' if y==2026 else '02-08','Royal Hobart Regatta',rs=['AU-TAS-HOBART'],
            comment='Royal Hobart Regatta: Hobart municipal scope within the published southern area. The wider source boundary has exclusions; this row is not statewide.')
        pub('TAS',y,'10-22' if y==2026 else '10-21','Royal Hobart Show',rs=['AU-TAS-HOBART'],
            comment='Royal Hobart Show: Hobart municipal scope. Other southern and exception areas require their matching local calendar.')
        tas_local=[
            ('KING-ISLAND','King Island Show',('03-03','03-02')),
            ('CIRCULAR-HEAD','Agfest',('05-08','05-07')),
            ('BURNIE','Burnie Show',('10-02','10-01')),
            ('LAUNCESTON-SHOW','Royal Launceston Show',('10-08','10-07')),
            ('FLINDERS','Flinders Island Show',('10-16','10-15')),
            ('DEVONPORT-SHOW','Devonport Show',('11-27','11-26'))]
        for code,name,dates in tas_local:
            pub('TAS',y,dates[y-2026],name,rs=['AU-TAS-'+code],comment='Tasmania local public holiday, restricted to the municipal area(s) named by this selected scope and WorkSafe Tasmania. It is not statewide.')
            pub('TAS',y,'11-02' if y==2026 else '11-01','Recreation Day',rs=['AU-TAS-'+code],
                comment='Tasmania Recreation Day: areas that do not observe Royal Hobart Regatta. This selected northern/island/west-coast scope is outside the Regatta area.')
        pub('TAS',y,(e+dt.timedelta(days=2)).strftime('%m-%d'),'Easter Tuesday',rs=['AU-TAS-PUBLIC-SERVICE'],
            comment='Easter Tuesday is generally a Tasmanian Public Service holiday only. This scope does not imply entitlement at other workplaces and omits locality-specific service cup holidays.')
    pub('VIC',2026,'09-25','Friday before the AFL Grand Final')
    pub('WA',2026,'08-03','King’s Birthday — regional replacement',role='substitute',
        rs=['AU-WA-KARRATHA','AU-WA-PORT-HEDLAND'],original='09-28',
        comment='Western Australia 2026: Karratha and Port Hedland local-government districts observe 3 August instead of 28 September. The September date must not also be imported for these districts.')
    # Explicitly published school-holiday intervals, not term-end event markers.
    breaks={
        'NSW':{2026:[('04-07','04-17'),('07-06','07-17'),('09-28','10-09')],2027:[('04-12','04-23'),('07-05','07-16'),('09-27','10-08')]},
        'QLD':{2026:[('04-03','04-19'),('06-27','07-12'),('09-19','10-05')],2027:[('03-26','04-11'),('06-26','07-11'),('09-18','10-04')]},
        'SA':{2026:[('04-11','04-26'),('07-04','07-19'),('09-26','10-11')],2027:[('04-10','04-25'),('07-03','07-18'),('09-25','10-10')]},
        'TAS':{2026:[('04-18','05-03'),('07-11','07-26'),('10-03','10-18')],2027:[('04-10','04-25'),('07-03','07-18'),('09-25','10-10')]},
        'WA':{2026:[('04-03','04-19'),('07-04','07-19'),('09-26','10-11')],2027:[('04-10','04-25'),('07-03','07-18'),('09-25','10-10')]}}
    for s,yearmap in breaks.items():
        for y,intervals in yearmap.items():
            source='au-qld-school-'+str(y) if s=='QLD' else ('au-nsw-school-'+str(y) if s=='NSW' else 'au-'+s.lower()+'-school')
            for i,(begin,end) in enumerate(intervals,1):
                add(p,'AU',iso(y,begin),f'Term {i} school holidays',regions(s),[source],end=iso(y,end),school=True,
                    scope='AU-'+s+'-PUBLIC-SCHOOLS',
                    comment=f'{states[s]} standard public-school holiday interval, inclusive as published. School development days, border-school exceptions, private schools and local variations require the local calendar.')
    # Official student term boundaries provide real BETWEEN-term intervals.
    # This is explicitly a derivation from both edges, never a term-end marker.
    edges={
        'ACT':{2026:[('04-02','04-21'),('07-03','07-21'),('09-25','10-13')],2027:[('04-09','04-28'),('07-02','07-20'),('09-24','10-12')]},
        'NT':{2026:[('04-02','04-14'),('06-19','07-14'),('09-18','10-06')],2027:[('04-02','04-13'),('06-18','07-13'),('09-17','10-05')]},
        'VIC':{2026:[('04-02','04-20'),('06-26','07-13'),('09-18','10-05')],2027:[('03-25','04-12'),('06-25','07-12'),('09-17','10-04')]}}
    for s,yearmap in edges.items():
        for y,intervals in yearmap.items():
            source='au-act-public' if s=='ACT' else 'au-'+s.lower()+'-school'
            for i,(last,first) in enumerate(intervals,1):
                start=dt.date.fromisoformat(iso(y,last))+dt.timedelta(days=1)
                end=dt.date.fromisoformat(iso(y,first))-dt.timedelta(days=1)
                add(p,'AU',start,f'Between-term student break {i}',regions(s),[source],end=end,school=True,
                    scope='AU-'+s+'-PUBLIC-SCHOOL-STUDENTS',
                    derivation={'method':'between-published-student-term-boundaries','lastStudentDay':iso(y,last),'nextStudentDay':iso(y,first)},
                    comment=f'{states[s]} standard public-school students: interval strictly between the published last and next first student days, inclusive; it may include staff-only days. '+('Gunbalanya and non-government schools use separate calendars.' if s=='NT' else 'Individual-school variations and exam calendars are not asserted complete.'))
    for code,end1,end2,end3 in [('AU-NSW-EAST','2026-01-26','2027-01-27','2028-01-28'),('AU-NSW-WEST','2026-02-02','2027-02-03','2028-02-04')]:
        for begin,end in [('2025-12-22',end1),('2026-12-18',end2),('2027-12-21',end3)]:
            add(p,'AU',begin,'Summer school holidays',[code],['au-nsw-school'],end=end,school=True,
                scope=code+'-PUBLIC-SCHOOLS',comment='NSW published summer vacation for the selected Eastern/Western Division, inclusive. Development days and the different first day for students are separate; border schools can vary.')
    for begin,end in [('2026-12-12','2027-01-26'),('2027-12-11','2028-01-23')]:
        add(p,'AU',begin,'Summer school holidays',regions('QLD'),['au-qld-school-'+begin[:4]],end=end,school=True,
            scope='AU-QLD-PUBLIC-SCHOOLS',comment='Queensland standard state-school summer vacation, inclusive. Some Far North and Western Queensland schools start summer holidays earlier; local calendars remain separate.')
    p['limitations']=[
        'No national all-region union: public-holiday dates, regional substitutions and school calendars differ.',
        '2027 Victorian AFL Grand Final Friday remains unannounced. No guessed September date and no 2027 Victorian complete-year coverage.',
        '2027 Western Australian alternative regional King’s Birthday dates were not yet published; Karratha and Port Hedland only have a certified 2026 regional replacement.',
        'NSW bank holiday is not a general public holiday. Tasmania Easter Tuesday is confined to the explicit public-service scope. Devonport/Launceston service cup days are not promoted to ordinary public holidays.',
        'Tasmania’s current official state table adds Easter Sunday in 2027; the older federal summary omits it. State source prevails. Tasmania Boxing Day is the observed weekday, not an additional weekend public holiday.',
        'Queensland and NT Anzac Day 2027 is the published Monday 26 April; South Australia, Victoria and Tasmania do not receive an invented Monday holiday.',
        'Part-day Christmas Eve and New Year’s Eve retain 18:00/19:00–24:00 local-time boundaries. These are not full-day or arbitrary half-day closures.',
        'Only ACT, SA and precisely listed fully published local holiday scopes receive publicCoverage. Other base/statewide scopes have positive dates without local-completeness claims.',
        'School data cover all eight state/territory systems positively, but all schoolCoverage values are empty. School-specific summer boundaries, staff days, border exceptions, NT Gunbalanya and private-school calendars require local imports.',
        'South Australian 2026 summer end conflicts between official published pages (27 January versus next term starting 27 January); the ambiguous summer interval is omitted.']
    return p


def new_zealand():
    p=profile()
    notice={
        'en':'Choose actual statutory dates or the published Monday–Friday observance calendar. Weekend substitution depends on the employee’s normal work pattern. Anniversary areas follow historical/local practice, not current administrative-region borders. Confirm your locality. School entries are fixed state/state-integrated-school breaks only.',
        'fr':'Choisissez les dates légales réelles ou le calendrier publié pour une semaine du lundi au vendredi. Le report dépend du rythme de travail habituel. Les zones de fêtes anniversaires suivent les usages historiques et locaux, pas les frontières administratives actuelles. Vérifiez votre localité. Les vacances concernent les périodes fixes des écoles publiques et intégrées.'}
    p['sourceNoticeMaps']=notice
    region(p,'NZ-ACTUAL','New Zealand — national holidays, actual dates','Nouvelle-Zélande — jours fériés nationaux, dates réelles',YEARS,notice)
    region(p,'NZ-MF','New Zealand — national holidays, Monday–Friday observance','Nouvelle-Zélande — jours fériés nationaux, semaine du lundi au vendredi',YEARS,notice)
    anniversaries=[
        ('AUCKLAND','Auckland anniversary area (incl. Waikato, Bay of Plenty, Northland, Gisborne)','01-26','02-01'),
        ('TARANAKI','Taranaki anniversary area','03-09','03-08'),
        ('HAWKES-BAY','Hawke’s Bay anniversary area','10-23','10-22'),
        ('WELLINGTON','Wellington anniversary area (incl. Manawatū, Whanganui)','01-19','01-25'),
        ('MARLBOROUGH','Marlborough anniversary area','11-02','11-01'),
        ('NELSON','Nelson anniversary area (incl. Tasman, Buller)','02-02','02-01'),
        ('CANTERBURY','Canterbury anniversary area','11-13','11-12'),
        ('SOUTH-CANTERBURY','South Canterbury anniversary area','09-28','09-27'),
        ('WESTLAND','Westland published anniversary date — confirm locally','11-30','11-29'),
        ('OTAGO','Otago published anniversary date — confirm locally','03-23','03-22'),
        ('SOUTHLAND','Southland anniversary area','04-07','03-30'),
        ('CHATHAM','Chatham Islands anniversary area','11-30','11-29')]
    for short,name,*dates in anniversaries:
        region(p,'NZ-ANN-'+short,name,coverage=(),notice=notice)
    p['mutuallyExclusiveRegions']=[p['regions'].copy()]
    observed_regions=['NZ-MF']+[x for x in p['regions'] if x.startswith('NZ-ANN-')]
    common=[('01-01',"New Year's Day"),('01-02',"Day after New Year's Day"),('02-06','Waitangi Day'),('04-25','Anzac Day'),('12-25','Christmas Day'),('12-26','Boxing Day')]
    observed={2026:{'04-25':'04-27','12-26':'12-28'},2027:{'01-02':'01-04','02-06':'02-08','04-25':'04-26','12-25':'12-27','12-26':'12-28'}}
    for y in YEARS:
        dates=common+[((EASTER[y]-dt.timedelta(days=2)).strftime('%m-%d'),'Good Friday'),((EASTER[y]+dt.timedelta(days=1)).strftime('%m-%d'),'Easter Monday'),('06-01' if y==2026 else '06-07','King’s Birthday'),('07-10' if y==2026 else '06-25','Matariki'),('10-26' if y==2026 else '10-25','Labour Day')]
        for md,name in dates:
            add(p,'NZ',iso(y,md),name,['NZ-ACTUAL'],['nz-government-public','nz-employment-public'],
                scope='NZ-ACTUAL-STATUTORY',comment='New Zealand actual statutory date. A person’s observed holiday may move when it falls on a non-working weekend; this scope does not assert a universal day off.')
            obs=observed[y].get(md,md)
            add(p,'NZ',iso(y,obs),name+(' (observed)' if obs!=md else ''),observed_regions,
                ['nz-government-public','nz-employment-public'],role='observed' if obs!=md else 'actual',
                originalDate=iso(y,md),scope='NZ-PUBLISHED-MONDAY-FRIDAY',
                comment='New Zealand published Monday–Friday observance calendar. Weekend substitution applies only when the weekend holiday is not an otherwise working day for the employee. Select NZ-ACTUAL for the original statutory dates; do not combine both calendars.')
        for short,name,d26,d27 in anniversaries:
            day_name={'WESTLAND':'Westland','OTAGO':'Otago'}.get(short,name.split(' anniversary')[0])+' Anniversary Day'
            add(p,'NZ',iso(y,d26 if y==2026 else d27),day_name,
                ['NZ-ANN-'+short],['nz-government-public','nz-employment-public'],role='observed',scope='NZ-HISTORIC-ANNIVERSARY-AREA',
                comment='Published New Zealand anniversary observance for the historical/local area named by this scope. Areas do not match modern administrative borders. Local custom or employer agreement can differ, especially Otago and Westland; check the local council. No complete regional year is asserted.')
    schools={2026:[('04-03','04-19'),('07-04','07-19'),('09-26','10-11')],2027:[('04-10','04-26'),('07-03','07-18'),('09-25','10-10')]}
    for y,intervals in schools.items():
        for i,(begin,end) in enumerate(intervals,1):
            add(p,'NZ',iso(y,begin),f'Term {i} school holidays',p['regions'],['nz-school-terms'],end=iso(y,end),school=True,
                scope='NZ-STATE-STATE-INTEGRATED-SCHOOLS',comment='Ministry of Education fixed school-holiday interval for state and state-integrated schools and kura, inclusive. Private schools, local anniversary closures, teacher-only days and flexible summer boundaries are not a complete nationwide school calendar.')
    add(p,'NZ','2027-03-30','Easter Tuesday — school holiday',p['regions'],['nz-school-terms'],school=True,
        scope='NZ-STATE-STATE-INTEGRATED-SCHOOLS',comment='Easter Tuesday is a school holiday for state and state-integrated schools and kura; it is not a national public holiday. Private schools can open. In 2026 it is already inside the Term 1 school-holiday interval.')
    p['limitations']=[
        'National coverage is explicitly for NZ-ACTUAL or NZ-MF. Anniversary regions have positive published dates but no local-completeness certificate.',
        'Historical anniversary areas are not mapped to modern ISO administrative-region codes. Local council/employer confirmation is required where customs differ.',
        'No double import of actual and Mondayised dates. Matariki uses the officially published dates 10 July 2026 and 25 June 2027, with no lunar-calendar extrapolation.',
        'New Year’s Eve is not a New Zealand public holiday. Easter Tuesday is school-only unless a separately selected regional anniversary coincides.',
        'School summer dates depend on each school’s closing/opening date; no invented exact summer range or nationwide schoolCoverage.',
        'The Employment NZ 2027 Anzac actual-date weekday label says Saturday, but 25 April 2027 is Sunday. The independent Govt.nz date and calendar arithmetic agree on the date; no weekday typo is propagated.']
    return p


def localize_regions(countries):
    ca=countries['CA'];au=countries['AU'];nz=countries['NZ']
    ca['sourceNoticeMaps']['de']='Gesetzliche Feiertagsdaten des gewählten Arbeitsrechtsbereichs. Anspruch, Ersatzruhetage und Vereinbarungen mit dem Arbeitgeber können abweichen. Dies ist kein Schließkalender des Bundesdienstes. Die Schulferien sind eine regionale Teilauswahl; lokale Schulimporte bleiben nötig.'
    au['sourceNoticeMaps']['de']='Amtliche Feiertagsdaten der Bundesstaaten und Territorien 2026–2027. Wählen Sie den passenden Bereich. Allgemeine Landesdaten enthalten keine örtlichen Show-Feiertage oder regionalen Ersatztermine. Teilfeiertage nennen ihre Uhrzeiten. Schulferien folgen ausgewählten öffentlichen Standardkalendern; einzelne Schulen können abweichen.'
    nz['sourceNoticeMaps']['de']='Wählen Sie die gesetzlichen Originaldaten oder den veröffentlichten Kalender für eine Arbeitswoche von Montag bis Freitag. Wochenendersatz hängt vom üblichen Arbeitsrhythmus ab. Die Jubiläumsgebiete folgen historischen und örtlichen Regeln, nicht heutigen Verwaltungsgrenzen. Schulferien enthalten nur die fest veröffentlichten Zwischenferien öffentlicher und integrierter Schulen.'
    ca_de={'AB':'Alberta','BC':'British Columbia','MB':'Manitoba','NB':'New Brunswick','NL':'Neufundland und Labrador','NS':'Nova Scotia','NT':'Nordwest-Territorien','NU':'Nunavut','ON':'Ontario','PE':'Prince Edward Island','SK':'Saskatchewan','YT':'Yukon'}
    for short,name in ca_de.items():ca['regionNames']['CA-'+short]['de']=name+' — Feiertage nach Arbeitsrecht'
    for code,name in {'CA-QC':'Québec — gemeinsame Tage, Osterwahl erforderlich','CA-QC-GF':'Québec — Arbeitgeber wählt Karfreitag','CA-QC-EM':'Québec — Arbeitgeber wählt Ostermontag','CA-FED':'Arbeitsverhältnisse unter Bundesrecht — gesetzliche Feiertagsdaten'}.items():ca['regionNames'][code]['de']=name
    state_names={
        'ACT':('Territoire de la capitale australienne','Australisches Hauptstadtterritorium'),
        'NSW':('Nouvelle-Galles du Sud','New South Wales'), 'NT':('Territoire du Nord','Northern Territory'),
        'QLD':('Queensland','Queensland'), 'SA':('Australie-Méridionale','South Australia'),
        'TAS':('Tasmanie','Tasmanien'), 'VIC':('Victoria','Victoria'), 'WA':('Australie-Occidentale','Western Australia')}
    for s,(fr,de) in state_names.items():
        au['regionNames']['AU-'+s]['fr']=fr+' — jours communs au territoire'
        au['regionNames']['AU-'+s]['de']=de+' — landesweite Daten'
    translated={
        'AU-NSW-EAST':('Nouvelle-Galles du Sud — écoles publiques, division Est','New South Wales — öffentliche Schulen, Eastern Division'),
        'AU-NSW-WEST':('Nouvelle-Galles du Sud — écoles publiques, division Ouest','New South Wales — öffentliche Schulen, Western Division'),
        'AU-QLD-BRISBANE':('Queensland — zone de Brisbane pour la fête agricole','Queensland — Brisbane, Show-Feiertagsgebiet'),
        'AU-VIC-MELBOURNE':('Victoria — date standard de la Melbourne Cup','Victoria — regulärer Melbourne-Cup-Termin'),
        'AU-WA-STANDARD':('Australie-Occidentale — date standard de l’anniversaire du Roi','Western Australia — regulärer Termin des Königsgeburtstags'),
        'AU-WA-KARRATHA':('Australie-Occidentale — district de Karratha','Western Australia — Verwaltungsgebiet Karratha'),
        'AU-WA-PORT-HEDLAND':('Australie-Occidentale — district de Port Hedland','Western Australia — Verwaltungsgebiet Port Hedland'),
        'AU-TAS-HOBART':('Tasmanie — municipalité de Hobart','Tasmanien — Stadtgebiet Hobart'),
        'AU-TAS-KING-ISLAND':('Tasmanie — municipalité de King Island','Tasmanien — Gemeinde King Island'),
        'AU-TAS-CIRCULAR-HEAD':('Tasmanie — municipalité de Circular Head','Tasmanien — Gemeinde Circular Head'),
        'AU-TAS-BURNIE':('Tasmanie — Burnie / Waratah-Wynyard / West Coast','Tasmanien — Burnie / Waratah-Wynyard / West Coast'),
        'AU-TAS-LAUNCESTON-SHOW':('Tasmanie — zone du Royal Launceston Show','Tasmanien — Gebiet des Royal Launceston Show'),
        'AU-TAS-FLINDERS':('Tasmanie — municipalité de Flinders Island','Tasmanien — Gemeinde Flinders Island'),
        'AU-TAS-DEVONPORT-SHOW':('Tasmanie — Devonport / Kentish / Latrobe','Tasmanien — Devonport / Kentish / Latrobe'),
        'AU-TAS-PUBLIC-SERVICE':('Tasmanie — fonction publique, dates communes','Tasmanien — Öffentlicher Dienst, landesweite Daten')}
    for code,place in [('ALICE','Alice Springs'),('TENNANT','Tennant Creek'),('KATHERINE','Katherine'),('DARWIN','Darwin'),('BORROLOOLA','Borroloola')]:
        translated['AU-NT-'+code]=('Territoire du Nord — zone du Show de '+place,'Northern Territory — Show-Gebiet '+place)
    for code,(fr,de) in translated.items():au['regionNames'][code].update(fr=fr,de=de)
    nz['regionNames']['NZ-ACTUAL']['de']='Neuseeland — nationale Feiertage, Originaldaten'
    nz['regionNames']['NZ-MF']['de']='Neuseeland — nationale Feiertage, Montag-bis-Freitag-Kalender'
    places={'AUCKLAND':'Auckland','TARANAKI':'Taranaki','HAWKES-BAY':'Hawke’s Bay','WELLINGTON':'Wellington','MARLBOROUGH':'Marlborough','NELSON':'Nelson','CANTERBURY':'Canterbury','SOUTH-CANTERBURY':'South Canterbury','WESTLAND':'Westland','OTAGO':'Otago','SOUTHLAND':'Southland','CHATHAM':'Chatham Islands'}
    for short,place in places.items():
        nz['regionNames']['NZ-ANN-'+short].update(fr='Fête anniversaire : '+place+' — zone historique, vérifier localement',de='Jubiläumsgebiet '+place+' — örtliche Zuordnung prüfen')
    # Share the country-level scope explanation in all supported notice maps;
    # the concrete geographic/alternative choice is always in the region name.
    for p in countries.values():
        for code in p['regions']:p['scopeNoticeMaps'][code]['de']=p['sourceNoticeMaps']['de']


def build(*, verify_source_bytes=True):
    manifest=json.loads((ROOT/'sources.json').read_text())
    countries={'CA':canada(),'AU':australia(),'NZ':new_zealand()}
    localize_regions(countries)
    for country,p in countries.items():
        source_ids=sorted({s for row in p['entries'] for s in row['sourceIds']})
        for source_id in source_ids:
            source=manifest[source_id]
            if source.get('contentAvailable') is False:
                raise ValueError(f'Blocked/challenge response cannot be used as a source: {source_id}')
            if verify_source_bytes:
                raw=ROOT/source['rawFile']
                if hashlib.sha256(raw.read_bytes()).hexdigest()!=source['sha256']:
                    raise ValueError(f'Source digest mismatch: {source_id}')
            p['sources'].append({'id':source_id,**source})
        p['entries'].sort(key=lambda r:(r['von'],r['bis'],r['art'],r['name'],','.join(r['regions'])))
    return dict(schemaVersion=1,reviewedOn=REVIEWED,countries=countries)


def encoded(*, verify_source_bytes=True):
    return (json.dumps(build(verify_source_bytes=verify_source_bytes),ensure_ascii=False,indent=2)+'\n').encode()


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--check',action='store_true');ap.add_argument('--output',type=Path,default=ROOT/'holiday-official-catalog.canada-oceania.json')
    ap.add_argument('--without-raw',action='store_true',help='Build reviewed facts only; explicitly do not verify original source bytes.')
    a=ap.parse_args()
    data=encoded(verify_source_bytes=not a.without_raw)
    if a.without_raw: print('source-byte verification not run (--without-raw)')
    if a.check:
        if not a.output.exists() or a.output.read_bytes()!=data: raise SystemExit('Catalog is missing or not reproducible; run build_catalog.py')
        print('Reproducible catalog: OK')
    else:
        a.output.write_bytes(data);print(f'Wrote {a.output.name} ({len(data)} bytes)')


if __name__=='__main__': main()
