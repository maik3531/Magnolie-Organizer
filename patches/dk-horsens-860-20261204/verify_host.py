import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"magnolie-organizer/pruefungen"))
from test_holiday_fetch_coverage import product_functions
proof=json.loads(Path(__file__).with_name("evidence.json").read_text())
p=product_functions()
def fetch(scope,year,school,locale):
    p["_REGIONAL"]["language"]=locale
    def forbidden(url): raise AssertionError("Unexpected HTTP: "+url)
    return p["feiertage_abrufen"]("DK",scope,[year],school,forbidden,regionen=[])
def school(r): return [x for x in r["feiertage"] if x["art"]=="school-holiday"]
def public(r): return [x for x in r["feiertage"] if x["art"]=="public-holiday"]
def key(r): return (r["von"],r["bis"],r["name"],r["providerType"],r["temporalScope"],tuple(r["regions"]))
scopes=["","DK-KALUNDBORG","DK-ROSKILDE","DK-VEJLE","DK-AARHUS","DK-AALBORG","DK-ODENSE"]
records={}
for scope in scopes:
    for year in (2026,2027,2028):
        for locale in ("en","de","da"):
            full=fetch(scope,year,True,locale); off=fetch(scope,year,False,locale)
            assert not school(off)
            records[f"{scope}/{year}/{locale}"]={"full":full,"off":off}
if sys.argv[1]=="baseline":
    Path(sys.argv[2]).write_text(json.dumps(records,ensure_ascii=False))
    try: result=fetch("DK-HORSENS",2027,True,"en")
    except RuntimeError as err: print("Baseline rejects unlisted region:",str(err))
    else: assert not school(result)
    print("Baseline: 63 existing scope/year/language combinations captured")
else:
    old=json.loads(Path(sys.argv[2]).read_text())
    assert records==old,"Existing scope responses changed"
    checks=0
    for year in (2026,2027,2028):
        for locale in ("en","de","da"):
            full=fetch("DK-HORSENS",year,True,locale)
            off=fetch("DK-HORSENS",year,False,locale)
            actual=school(full)
            expected={key(dict(r,name=r["names"][locale.upper()])) for r in proof["rows"]
                      if r["von"]<=f"{year}-12-31" and r["bis"]>=f"{year}-01-01"}
            assert set(map(key,actual))==expected and len(actual)==len(expected)
            assert not school(off)
            assert set(map(key,public(full)))==set(map(key,public(off)))==set(map(key,public(records[f"/{year}/{locale}"]["full"])))
            assert not any(s["art"]=="school-holiday" for s in full["abrufbereiche"])
            checks+=5
    print(f"HORSENS_HOST_OK {checks} checks across 9 new scope/year/language combinations; 63 existing combinations unchanged")
