#!/usr/bin/env python3
"""Offline integrity, scope and high-risk calendar regressions (stdlib only)."""
import datetime as dt
import hashlib
import json
import io
from pathlib import Path
import re
import sys
import unittest

import build_catalog
from inspect_sources import extract

ROOT=Path(__file__).resolve().parent
CAT=ROOT/'holiday-official-catalog.canada-oceania.json'
DATA=json.loads(CAT.read_text())
COUNTRIES=DATA['countries']
MANIFEST=json.loads((ROOT/'sources.json').read_text())
WITHOUT_RAW='--without-raw' in sys.argv
if WITHOUT_RAW: sys.argv.remove('--without-raw')
REPORT_PATH=None
if '--report' in sys.argv:
    n=sys.argv.index('--report'); REPORT_PATH=Path(sys.argv[n+1]);del sys.argv[n:n+2]


def rows(country,scope,year=None,school=False):
    return [r for r in COUNTRIES[country]['entries'] if scope in r['regions']
            and r['art']==('school-holiday' if school else 'public-holiday')
            and (year is None or r['von'].startswith(str(year)))]


def dates(country,scope,year=None):
    return {r['von'] for r in rows(country,scope,year)}


class CalendarReview(unittest.TestCase):
    def test_reproducible_bytes(self):
        self.assertEqual(CAT.read_bytes(),build_catalog.encoded(verify_source_bytes=not WITHOUT_RAW))

    def test_source_integrity_and_transparent_fallback(self):
        checked=set()
        for country,p in COUNTRIES.items():
            source_ids={s['id'] for s in p['sources']}
            for source in p['sources']:
                raw=(ROOT/source['rawFile']).resolve()
                self.assertTrue(raw.is_relative_to(ROOT.resolve()))
                if not WITHOUT_RAW:
                    self.assertEqual(hashlib.sha256(raw.read_bytes()).hexdigest(),source['sha256'])
                self.assertRegex(source['sha256'],r'^[a-f0-9]{64}$')
                self.assertTrue(source['url'].startswith('https://'))
                self.assertTrue(source['fetchedAt'].startswith('2026-11-29'))
                if source['id'].endswith('-indexed'):
                    self.assertEqual(source['captureKind'],'official-page-indexed-search-response')
                    self.assertIsNone(source['originFetchedAt'])
                    self.assertEqual(source['directRetrievalStatus'],403)
                else:
                    self.assertEqual(source['status'],200)
                    self.assertIsNot(source.get('contentAvailable'),False)
                    self.assertGreater(source['bytes'],1000)
                    if not WITHOUT_RAW and source.get('mime')=='text/html':
                        visible=extract(raw)
                        self.assertGreater(len(visible),500)
                        for blocked in ('Radware Page','Verifying your browser','Access Denied','Just a moment','403 Forbidden','404 Not Found'):
                            self.assertNotIn(blocked.casefold(),visible[:400].casefold())
                    if not WITHOUT_RAW and source.get('mime')=='application/pdf':
                        self.assertTrue(raw.read_bytes().startswith(b'%PDF-'))
                checked.add(source['id'])
            for row in p['entries']:
                self.assertTrue(set(row['sourceIds']) <= source_ids)
        self.assertGreaterEqual(len(checked),40)

    def test_schema_scopes_dates_and_no_duplicate_records(self):
        for country,p in COUNTRIES.items():
            self.assertFalse(p['allowAllRegions'])
            self.assertEqual(set(p['regionNames']),set(p['regions']))
            self.assertEqual(set(p['publicCoverage']),set(p['regions']))
            self.assertEqual(set(p['schoolCoverage']),set(p['regions']))
            self.assertFalse(any(p['schoolCoverage'].values()))
            self.assertEqual(p['publicYears'],[2026,2027])
            self.assertEqual(p['schoolYears'],[2026,2027])
            keys=set()
            for r in p['entries']:
                self.assertEqual(r['country'],country)
                start=dt.date.fromisoformat(r['von']);end=dt.date.fromisoformat(r['bis'])
                self.assertLessEqual(start,end)
                self.assertLessEqual(start,dt.date(2027,12,31))
                self.assertGreaterEqual(end,dt.date(2026,1,1))
                self.assertTrue(set(r['regions']) <= set(p['regions']))
                self.assertTrue(r['regions']);self.assertFalse(r['nationwide'])
                self.assertIn(r['temporalScope'],('FullDay','PartDay'))
                self.assertTrue(r['comment']);self.assertLessEqual(len(r['comment']),4096)
                self.assertNotIn(r['providerType'],('BackToSchool','EndOfLessons'))
                key=(r['von'],r['bis'],r['art'],r['name'],tuple(r['regions']))
                self.assertNotIn(key,keys);keys.add(key)

    def test_canada_jurisdiction_sets_and_easter_choice(self):
        expected={'AB':9,'BC':11,'MB':9,'NB':8,'NL':6,'NS':6,'NT':11,'NU':11,'ON':9,'PE':8,'QC':7,'SK':10,'YT':11,'FED':10,'QC-GF':8,'QC-EM':8}
        self.assertEqual(set(COUNTRIES['CA']['regions']),{'CA-'+x for x in expected})
        for y in (2026,2027):
            for scope,count in expected.items():
                self.assertEqual(len(rows('CA','CA-'+scope,y)),count,(y,scope))
            gf=f'{y}-'+('04-03' if y==2026 else '03-26')
            em=f'{y}-'+('04-06' if y==2026 else '03-29')
            self.assertIn(gf,dates('CA','CA-QC-GF',y));self.assertNotIn(em,dates('CA','CA-QC-GF',y))
            self.assertIn(em,dates('CA','CA-QC-EM',y));self.assertNotIn(gf,dates('CA','CA-QC-EM',y))
            self.assertNotIn(em,dates('CA','CA-FED',y))
            self.assertNotIn(f'{y}-11-11',dates('CA','CA-NS',y))
            self.assertNotIn(f'{y}-09-30',dates('CA','CA-AB',y))
            self.assertNotIn(f'{y}-12-26',dates('CA','CA-MB',y))
            self.assertIn(f'{y}-09-30',dates('CA','CA-NU',y))
            self.assertIn(f'{y}-07-09',dates('CA','CA-NU',y))
        for r in COUNTRIES['CA']['entries']:
            if r['art']=='public-holiday':
                self.assertEqual(r['holidayRole'],'actual')
                self.assertNotIn(r['von'],('2026-12-28','2027-12-27','2027-12-28'))
        for scope in ('CA-QC','CA-ON','CA-NB'):
            self.assertEqual(COUNTRIES['CA']['publicCoverage'][scope],[])

    def test_australia_anzac_easter_and_christmas_rules(self):
        self.assertIn('2026-04-27',dates('AU','AU-NSW'))
        for scope in ('AU-QLD','AU-NT'):
            self.assertIn('2027-04-26',dates('AU',scope));self.assertNotIn('2027-04-25',dates('AU',scope))
        for scope in ('AU-SA','AU-TAS','AU-VIC'):
            self.assertIn('2027-04-25',dates('AU',scope));self.assertNotIn('2027-04-26',dates('AU',scope))
        for scope in ('AU-ACT','AU-NSW','AU-WA'):
            self.assertIn('2027-04-25',dates('AU',scope));self.assertIn('2027-04-26',dates('AU',scope))
        self.assertNotIn('2026-04-05',dates('AU','AU-TAS'))
        self.assertIn('2027-03-28',dates('AU','AU-TAS'))
        self.assertNotIn('2027-03-27',dates('AU','AU-TAS'))
        self.assertNotIn('2026-04-04',dates('AU','AU-WA'))
        for y in (2026,2027):
            self.assertNotIn(f'{y}-12-26',dates('AU','AU-TAS'))
            self.assertIn(f'{y}-12-28',dates('AU','AU-TAS'))
            self.assertIn(f'{y}-12-25',dates('AU','AU-TAS'))
        self.assertIn('2027-12-27',dates('AU','AU-TAS'))

    def test_part_day_hours_and_local_only_dates(self):
        part=[r for r in COUNTRIES['AU']['entries'] if r['temporalScope']=='PartDay']
        self.assertEqual(len(part),10)
        for r in part:
            expected='18:00' if 'AU-QLD' in r['regions'] else '19:00'
            self.assertEqual(r['startTime'],expected);self.assertEqual(r['endTime'],'24:00')
            self.assertIn(expected,r['comment']);self.assertIn('24:00',r['comment'])
            self.assertEqual(r['von'],r['bis']);self.assertIn('not a full-day',r['comment'])
        self.assertNotIn('2026-08-12',dates('AU','AU-QLD'))
        self.assertIn('2026-08-12',dates('AU','AU-QLD-BRISBANE'))
        self.assertNotIn('2026-07-24',dates('AU','AU-NT'))
        self.assertIn('2026-07-24',dates('AU','AU-NT-DARWIN'))
        self.assertNotIn('2026-08-03',dates('AU','AU-NSW')) # bank holiday excluded
        self.assertNotIn('2026-04-07',dates('AU','AU-TAS'))
        self.assertIn('2026-04-07',dates('AU','AU-TAS-PUBLIC-SERVICE'))

    def test_announced_and_unannounced_regional_replacements(self):
        for scope in ('AU-WA-KARRATHA','AU-WA-PORT-HEDLAND'):
            self.assertIn('2026-08-03',dates('AU',scope));self.assertNotIn('2026-09-28',dates('AU',scope))
            self.assertEqual(COUNTRIES['AU']['publicCoverage'][scope],[2026])
            self.assertNotIn('2027-09-27',dates('AU',scope))
        self.assertIn('2026-09-28',dates('AU','AU-WA-STANDARD'))
        self.assertNotIn('2026-08-03',dates('AU','AU-WA-STANDARD'))
        self.assertIn('2026-11-03',dates('AU','AU-VIC-MELBOURNE'))
        self.assertNotIn('2026-11-03',dates('AU','AU-VIC'))
        for scope in ('AU-VIC','AU-VIC-MELBOURNE'):
            self.assertNotIn(2027,COUNTRIES['AU']['publicCoverage'][scope])
            self.assertFalse(any('Grand Final' in r['name'] for r in rows('AU',scope,2027)))

    def test_local_holidays_do_not_leak_into_other_areas(self):
        # These cases emulate the user's Sachsen/Niedersachsen distinction:
        # selecting a neighbour must not silently import the other area's day.
        for y in (2026,2027):
            def md(a,b): return str(y)+'-'+(a if y==2026 else b)
            hobart_regatta=md('02-09','02-08');hobart_show=md('10-22','10-21')
            launceston_show=md('10-08','10-07');burnie_show=md('10-02','10-01')
            self.assertIn(hobart_regatta,dates('AU','AU-TAS-HOBART'))
            for scope in ('AU-TAS','AU-TAS-LAUNCESTON-SHOW','AU-TAS-BURNIE','AU-TAS-DEVONPORT-SHOW'):
                self.assertNotIn(hobart_regatta,dates('AU',scope));self.assertNotIn(hobart_show,dates('AU',scope))
            self.assertNotIn(launceston_show,dates('AU','AU-TAS-HOBART'))
            self.assertNotIn(burnie_show,dates('AU','AU-TAS-HOBART'))
            self.assertNotIn(md('11-02','11-01'),dates('AU','AU-TAS-HOBART'))
            self.assertIn(md('11-02','11-01'),dates('AU','AU-TAS-DEVONPORT-SHOW'))
            self.assertNotIn(f'{y}-06-24',dates('CA','CA-ON'))
            self.assertIn(f'{y}-06-24',dates('CA','CA-QC-GF'))
            self.assertNotIn(f'{y}-07-09',dates('CA','CA-NT'))
            self.assertIn(f'{y}-07-09',dates('CA','CA-NU'))
            self.assertIn(f'{y}-06-21',dates('CA','CA-NT'))
            self.assertNotIn(f'{y}-06-21',dates('CA','CA-NU'))

    def test_new_zealand_observance_matariki_and_anniversary_scopes(self):
        p=COUNTRIES['NZ']
        self.assertEqual(len([r for r in p['regions'] if r.startswith('NZ-ANN-')]),12)
        for y in (2026,2027):
            self.assertEqual(len(rows('NZ','NZ-ACTUAL',y)),11)
            self.assertEqual(len(rows('NZ','NZ-MF',y)),11)
            self.assertIn(f'{y}-04-25',dates('NZ','NZ-ACTUAL'))
            self.assertNotIn(f'{y}-04-25',dates('NZ','NZ-MF'))
            self.assertNotIn(f'{y}-12-31',dates('NZ','NZ-ACTUAL'))
            for scope in [r for r in p['regions'] if r.startswith('NZ-ANN-')]:
                self.assertEqual(len(rows('NZ',scope,y)),12)
                self.assertEqual(p['publicCoverage'][scope],[])
        self.assertIn('2026-07-10',dates('NZ','NZ-MF'))
        self.assertIn('2027-06-25',dates('NZ','NZ-MF'))
        self.assertIn('2027-02-08',dates('NZ','NZ-MF'));self.assertNotIn('2027-02-06',dates('NZ','NZ-MF'))
        self.assertIn('2027-02-06',dates('NZ','NZ-ACTUAL'));self.assertNotIn('2027-02-08',dates('NZ','NZ-ACTUAL'))
        self.assertIn('2027-02-01',dates('NZ','NZ-ANN-AUCKLAND'))
        self.assertIn('2027-03-30',dates('NZ','NZ-ANN-SOUTHLAND'))
        self.assertNotIn('2027-03-30',dates('NZ','NZ-MF'))
        self.assertTrue(any(r['von']=='2027-03-30' for r in rows('NZ','NZ-MF',school=True)))

    def test_school_intervals_and_no_false_completeness(self):
        for s in ('ACT','NSW','NT','QLD','SA','TAS','VIC','WA'):
            for y in (2026,2027):
                self.assertGreaterEqual(len(rows('AU','AU-'+s,y,school=True)),3)
        for p in COUNTRIES.values():
            for r in p['entries']:
                if 'derivation' in r:
                    d=r['derivation']
                    self.assertEqual(dt.date.fromisoformat(r['von']),dt.date.fromisoformat(d['lastStudentDay'])+dt.timedelta(days=1))
                    self.assertEqual(dt.date.fromisoformat(r['bis']),dt.date.fromisoformat(d['nextStudentDay'])-dt.timedelta(days=1))
                    self.assertNotEqual(r['von'],r['bis'])
        self.assertTrue(any(r['von']=='2027-03-29' and r['bis']=='2027-04-02' for r in rows('CA','CA-MB',school=True)))
        self.assertTrue(any(r['von']=='2026-12-18' and r['bis']=='2027-01-27' for r in rows('AU','AU-NSW-EAST',school=True)))
        self.assertTrue(any(r['von']=='2026-12-18' and r['bis']=='2027-02-03' for r in rows('AU','AU-NSW-WEST',school=True)))
        self.assertFalse(any('Summer' in r['name'] for r in rows('NZ','NZ-MF',school=True)))
        self.assertFalse(any('Summer' in r['name'] for r in rows('AU','AU-SA',school=True)))

    def test_official_source_counterexample_anchors(self):
        if WITHOUT_RAW:
            self.skipTest('source-byte verification not run (--without-raw)')
        # Independent raw-source checks pin the subtle differences from generic
        # holiday algorithms and prevent silently swapping in a stale summary.
        anchors={
            'au-tas-public':['Easter Sunday | - | 28 March | 16 April','both the Saturday and the Monday following are holidays','If Boxing Day falls on a Saturday, then Monday is the public holiday'],
            'au-sa-public':['There is no substitute or additional public holiday when 25 April falls on a Saturday or Sunday'],
            'au-qld-public':['6pm to midnight','if 25 April is a Sunday, it shall be observed on the following Monday'],
            'au-vic-2027':['Subject to AFL schedule','alternate local holiday'],
            'au-wa-public':['dates for 2027 will be published when known','City of Karratha','Monday 3 August 2026'],
            'ca-qc-public':['Good Friday or Easter Monday','employer'],
            'ca-nt-public':['11 statutory holidays','Are Easter Monday and Boxing Day statutory holidays?'],
            'nz-government-public':['Friday 10 July','Friday 25 June','Observed Monday 26 April','includes Waikato, Bay of Plenty, Northland and Gisborne'],
            'nz-school-terms':['Friday 3 April to Sunday 19 April 2026','Saturday 10 April to Monday 26 April 2027','Private schools can have different terms and holidays']}
        for sid,phrases in anchors.items():
            text=re.sub(r'\s+',' ',extract(ROOT/MANIFEST[sid]['rawFile'])).casefold()
            for phrase in phrases:
                self.assertIn(phrase.casefold(),text,(sid,phrase))


if __name__=='__main__':
    stream=io.StringIO()
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(CalendarReview))
    output=stream.getvalue(); print(output,end='')
    source_status='source-byte verification not run (--without-raw)' if WITHOUT_RAW else 'all referenced original/source-response byte hashes verified locally'
    print(source_status)
    report={
        'schemaVersion':1,'reviewedOn':DATA['reviewedOn'],
        'checkedAt':dt.datetime.now(dt.timezone.utc).isoformat(),
        'catalogSha256':hashlib.sha256(CAT.read_bytes()).hexdigest(),
        'builderSha256':hashlib.sha256((ROOT/'build_catalog.py').read_bytes()).hexdigest(),
        'verifierSha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'manifestSha256':hashlib.sha256((ROOT/'sources.json').read_bytes()).hexdigest(),
        'sourceByteVerification':not WITHOUT_RAW,'sourceStatus':source_status,
        'sourceIds':sorted({s['id'] for p in COUNTRIES.values() for s in p['sources']}),
        'testsRun':result.testsRun,'skipped':len(result.skipped),
        'success':result.wasSuccessful(),'outputSha256':hashlib.sha256(output.encode()).hexdigest(),
        'counts':{c:{'entries':len(p['entries']),'regions':len(p['regions'])} for c,p in COUNTRIES.items()}}
    if REPORT_PATH:
        REPORT_PATH.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
        REPORT_PATH.with_suffix('.log').write_text(output+source_status+'\n')
    raise SystemExit(0 if result.wasSuccessful() else 1)
