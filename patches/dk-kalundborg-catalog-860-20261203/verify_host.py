#!/usr/bin/env python3
"""Compare actual Python host results before/after the source patch."""
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"magnolie-organizer/pruefungen"))
from test_holiday_fetch_coverage import product_functions
proof=json.loads(Path(__file__).with_name("evidence.json").read_text())
candidate=proof["rows"]
product=product_functions()
region="DK-KALUNDBORG"
def fetch(scope,year,school,locale):
    product["_REGIONAL"]["language"]=locale
    def forbidden(url):
        raise AssertionError("Unexpected HTTP: "+url)
    return product["feiertage_abrufen"]("DK",scope,[year],school,forbidden,regionen=[])
def school_rows(result):
    return [r for r in result["feiertage"] if r["art"]=="school-holiday"]
def key(row):
    return (row["von"],row["bis"],row["name"],row["providerType"],row["temporalScope"],tuple(row["regions"]))
scopes=["DK-KALUNDBORG","DK-ROSKILDE","DK-VEJLE","DK-AARHUS","DK-AALBORG","DK-ODENSE"]
records={}
for scope in scopes:
    for year in (2026,2027,2028):
        for locale in ("en","de","da"):
            full=fetch(scope,year,True,locale)
            off=fetch(scope,year,False,locale)
            assert not school_rows(off)
            assert not any(s["art"]=="school-holiday" for s in full["abrufbereiche"])
            records[f"{scope}/{year}/{locale}"]={"full":full,"off":off}
if sys.argv[1]=="baseline":
    Path(sys.argv[2]).write_text(json.dumps(records,ensure_ascii=False))
    result=records[f"{region}/2026/en"]["full"]
    assert not any(key(r)==key(candidate[0]) for r in school_rows(result))
    print("Baseline: missing cross-year interval reproduced; 54 scope/year/locale pairs captured")
else:
    old=json.loads(Path(sys.argv[2]).read_text())
    checks=0
    for name,value in records.items():
        scope,year,locale=name.split("/")
        assert value["off"]==old[name]["off"],name
        assert value["full"]["abrufbereiche"]==old[name]["full"]["abrufbereiche"],name
        checks+=2
        if scope!=region:
            assert value==old[name],name
            checks+=1
            continue
        def non_school(result):
            return [r for r in result["feiertage"] if r["art"]!="school-holiday"]
        assert non_school(value["full"])==non_school(old[name]["full"]),name
        expected={key(dict(r,name=r["names"][locale.upper()])) for r in candidate
                    if r["von"]<=year+"-12-31" and r["bis"]>=year+"-01-01"}
        before={key(r) for r in school_rows(old[name]["full"])}
        after={key(r) for r in school_rows(value["full"])}
        assert after-before==expected and before<=after,name
        assert len(school_rows(value["full"]))-len(school_rows(old[name]["full"]))==len(expected),name
        checks+=3
    print(f"Actual Python host: {checks} assertions across 54 scope/year/locale pairs, no HTTP; all eight additions verified, original rows and coverage retained")
