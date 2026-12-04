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
    try: result=fetch("DK-HERNING",2027,True,"en")
    except RuntimeError as err: print("Baseline rejects unlisted region:",str(err))
    else: assert not school(result)
    print("Baseline: 63 existing scope/year/language combinations captured")
else:
    old=json.loads(Path(sys.argv[2]).read_text())
    # A country-only response is an informational catalogue of all known
    # regions; adding a municipality legitimately changes its school rows.
    # Compare every existing selected municipality byte-for-byte, and restore
    # the country-only projection by stripping ONLY the new regional scope.
    # Do not discard any existing row, public holiday, or coverage change.
    from copy import deepcopy
    def canon(rows):
        return sorted(json.dumps(row,sort_keys=True,ensure_ascii=False) for row in rows)
    def expected_school(year,locale):
        return {key(dict(r,name=r["names"][locale.upper()])) for r in proof["rows"]
                if r["von"]<=f"{year}-12-31" and r["bis"]>=f"{year}-01-01"}
    for label,before in old.items():
        now=records[label]
        if not label.startswith("/"):
            assert now==before, "Existing selected region changed: "+label
            continue
        _,year,locale=label.split("/")
        assert now["off"]==before["off"], "Country public-only changed: "+label
        restored=deepcopy(now["full"])
        new_rows=[]
        keep=[]
        for row in restored["feiertage"]:
            if "DK-HERNING" not in row["regions"]:
                keep.append(row)
                continue
            assert row["art"]=="school-holiday" and not row["nationwide"], label
            assert row["region"]=="" and row["regionName"]=="", label
            new_rows.append(dict(row,regions=["DK-HERNING"]))
            row["regions"].remove("DK-HERNING")
            if row["regions"]:
                keep.append(row)
        assert len(new_rows)==len(expected_school(year,locale)), label
        assert set(map(key,new_rows))==expected_school(year,locale), label
        restored["feiertage"]=canon(keep)
        expected=deepcopy(before["full"])
        expected["feiertage"]=canon(expected["feiertage"])
        assert restored==expected, "Country scope differs beyond Herning rows: "+label
    print("HERNING_BASELINE_OK 54 selected municipality responses unchanged; 9 country-only projections differ exclusively by scoped Herning school rows")
    checks=0
    for year in (2026,2027,2028):
        for locale in ("en","de","da"):
            full=fetch("DK-HERNING",year,True,locale)
            off=fetch("DK-HERNING",year,False,locale)
            actual=school(full)
            expected={key(dict(r,name=r["names"][locale.upper()])) for r in proof["rows"]
                      if r["von"]<=f"{year}-12-31" and r["bis"]>=f"{year}-01-01"}
            assert set(map(key,actual))==expected and len(actual)==len(expected)
            assert not school(off)
            assert set(map(key,public(full)))==set(map(key,public(off)))==set(map(key,public(records[f"/{year}/{locale}"]["full"])))
            assert not any(s["art"]=="school-holiday" for s in full["abrufbereiche"])
            checks+=5
    print(f"HERNING_HOST_OK {checks} checks across 9 new scope/year/language combinations; 54 selected municipality combinations unchanged; 9 country-only projections checked")
