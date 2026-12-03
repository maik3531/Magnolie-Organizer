#!/usr/bin/env python3
"""#860: actual Python host projection, no live provider or GUI."""
import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"magnolie-organizer/pruefungen"))
from test_holiday_fetch_coverage import product_functions
facts=json.loads(Path(__file__).with_name("facts.json").read_text())
product=product_functions()
cat=json.loads((ROOT/"contracts/holiday-official-catalog.json").read_text())["countries"]["DK"]
region=facts["region"]
existing=["","DK-VEJLE","DK-AARHUS","DK-AALBORG","DK-ODENSE","DK-ROSKILDE","DK-KALUNDBORG"]
def fetch(scope,year,school,locale):
    product["_REGIONAL"]["language"]=locale
    def forbidden(url): raise AssertionError("Unexpected HTTP: "+url)
    return product["feiertage_abrufen"]("DK",scope,[year],school,forbidden,regionen=[])
def school(r): return [x for x in r["feiertage"] if x["art"]=="school-holiday"]
def public(r): return [x for x in r["feiertage"] if x["art"]!="school-holiday"]
def key(r): return (r["von"],r["bis"],r["name"],r["providerType"],r["temporalScope"],tuple(r["regions"]))
records={}
for scope in existing:
    for year in (2026,2027,2028):
        for locale in ("en","de","da"):
            full=fetch(scope,year,True,locale);off=fetch(scope,year,False,locale)
            assert not school(off)
            records[f"{scope}/{year}/{locale}"]={"full":full,"off":off}
if sys.argv[1]=="baseline":
    assert region not in cat["regions"]
    Path(sys.argv[2]).write_text(json.dumps(records,ensure_ascii=False))
    print("ESBJERG_BASELINE 63 existing scope/year/locale pairs; new scope absent")
else:
    old=json.loads(Path(sys.argv[2]).read_text())
    assert records==old,"existing scopes changed"
    rows=[r for r in cat["entries"] if region in r["regions"]]
    assert len(rows)==20
    for year in (2026,2027,2028):
        for locale in ("en","de","da"):
            full=fetch(region,year,True,locale);off=fetch(region,year,False,locale)
            expected={key(dict(r,name=r["names"][locale.upper()])) for r in rows if r["von"]<=f"{year}-12-31" and r["bis"]>=f"{year}-01-01"}
            assert expected=={key(r) for r in school(full)},(year,locale)
            assert len(school(full))==len(expected)
            assert not school(off)
            assert not any(s["art"]=="school-holiday" for s in full["abrufbereiche"])
            national=old[f"/{year}/{locale}"]["full"]
            assert {key(r) for r in public(full)}=={key(r) for r in public(national)}
            assert {key(r) for r in public(off)}=={key(r) for r in public(national)}
    print("ESBJERG_HOST_OK 63 existing scope/year/locale pairs unchanged; 9 new scope/year/locale pairs; exact rows, no HTTP, no school deletion authority")
