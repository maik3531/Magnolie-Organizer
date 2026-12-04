import json, sys
from copy import deepcopy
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
def canon(rows): return sorted(json.dumps(row,sort_keys=True,ensure_ascii=False) for row in rows)
def expected_school(scope,year,locale):
    return {key(dict(r,name=r["names"][locale.upper()])) for r in proof["rows"]
            if scope in r["regions"] and r["von"]<=f"{year}-12-31" and r["bis"]>=f"{year}-01-01"}
scopes=["","DK-KALUNDBORG","DK-ROSKILDE","DK-VEJLE","DK-AARHUS","DK-AALBORG","DK-ODENSE"]
targets=["DK-SOENDERBORG"]
records={}
for scope in scopes:
    for year in (2026,2027,2028):
        for locale in ("en","de","da"):
            full=fetch(scope,year,True,locale); off=fetch(scope,year,False,locale)
            assert not school(off)
            records[f"{scope}/{year}/{locale}"]={"full":full,"off":off}
if sys.argv[1]=="baseline":
    Path(sys.argv[2]).write_text(json.dumps(records,ensure_ascii=False))
    for scope in targets:
        try: result=fetch(scope,2027,True,"en")
        except RuntimeError as err: print("Baseline rejects unlisted region:",scope,str(err))
        else: assert not school(result)
    print("Baseline: 63 existing scope/year/language combinations captured")
else:
    old=json.loads(Path(sys.argv[2]).read_text())
    for label,before in old.items():
        now=records[label]
        if not label.startswith("/"):
            assert now==before, "Existing selected region changed: "+label
            continue
        _,year,locale=label.split("/")
        assert now["off"]==before["off"], "Country public-only changed: "+label
        restored=deepcopy(now["full"])
        new_rows={s:[] for s in targets}
        keep=[]
        for row in restored["feiertage"]:
            added=[s for s in targets if s in row["regions"]]
            if not added:
                keep.append(row)
                continue
            assert row["art"]=="school-holiday" and not row["nationwide"], label
            assert row["region"]=="" and row["regionName"]=="", label
            for scope in added:
                new_rows[scope].append(dict(row,regions=[scope]))
            row["regions"]=[s for s in row["regions"] if s not in targets]
            if row["regions"]:
                keep.append(row)
        for scope in targets:
            expected=expected_school(scope,year,locale)
            assert len(new_rows[scope])==len(expected), (label,scope,len(new_rows[scope]),len(expected))
            assert set(map(key,new_rows[scope]))==expected, (label,scope)
        restored["feiertage"]=canon(keep)
        expected=deepcopy(before["full"])
        expected["feiertage"]=canon(expected["feiertage"])
        assert restored==expected, "Country scope differs beyond the scoped Sønderborg school calendar: "+label
    print("DK_BASELINE_OK 54 selected municipality responses unchanged; 9 country-only projections differ exclusively by scoped school rows")
    checks=0
    for scope in targets:
        for year in (2026,2027,2028):
            for locale in ("en","de","da"):
                full=fetch(scope,year,True,locale); off=fetch(scope,year,False,locale)
                actual=school(full); expected=expected_school(scope,year,locale)
                assert set(map(key,actual))==expected and len(actual)==len(expected), (scope,year,locale)
                assert not school(off)
                assert set(map(key,public(full)))==set(map(key,public(off)))==set(map(key,public(records[f"/{year}/{locale}"]["full"])))
                assert not any(s["art"]=="school-holiday" for s in full["abrufbereiche"])
                assert not any(r["von"]=="2026-03-27" or r["von"]=="2026-12-18" or r["von"]=="2028-06-04" for r in actual)
                checks+=5
    print(f"DK_SOENDERBORG_HOST_OK {checks} checks across 9 new scope/year/language combinations; 54 selected municipality combinations unchanged; 9 country-only projections checked")
