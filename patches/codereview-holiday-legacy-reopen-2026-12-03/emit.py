"""Refs #860: emit real historical/current Python holiday host envelopes.
No HTTP; the existing AST test loader executes actual product fetch functions.
Run separately for each immutable Git checkout, to avoid module-cache mixing.
"""
import hashlib, json, pathlib, subprocess, sys
root=pathlib.Path(sys.argv[1]).resolve()
mode=sys.argv[2]
sys.path.insert(0,str(root/"magnolie-organizer/pruefungen"))
from test_holiday_fetch_coverage import product_functions
def git(*args):
    return subprocess.check_output(["git","-C",str(root),*args],text=True).strip()
expected={"old":"f74dbc58114361eafa738a458ceaeb87fda4c165","new":"7adceb91c9fbcc00683568d484ea3114e820d6e4"}[mode]
assert git("rev-parse","HEAD")==expected
product=product_functions()
product["_REGIONAL"]["language"]="en"
def forbidden(url):
    raise AssertionError("Unexpected HTTP: "+url)
cases={}
queries=[("parent","GB-SCT",2026)]
if mode=="new":
    queries += [("child","GB-SCT-EDINBURGH",2026),("england","GB-ENG",2026),("country","",2026),("unpublished","GB-SCT-EDINBURGH",2029)]
for label,region,year in queries:
    value=product["feiertage_abrufen"]("GB",region,[year],False,forbidden)
    cases[label]=value
    rows=[r for r in value["feiertage"] if r["von"]=="2026-06-15"]
    print(json.dumps({"mode":mode,"case":label,"total":len(value["feiertage"]),"special":rows,"coverage":value["abrufbereiche"]}))
    if label in ("parent","child"):
        assert len(rows)==1 and rows[0]["art"]=="public-holiday"
        assert ("GB-SCT-EDINBURGH" in rows[0]["regions"])==(mode=="new")
    if label=="england": assert not rows
    if label=="unpublished": assert not value["feiertage"] and not value["abrufbereiche"]
paths=["magnolie-organizer/bin/magnolie-organizer","magnolie-organizer/bin/magnolie_holiday_catalog.py","magnolie-organizer/bin/magnolie_holiday_catalog_data.py","contracts/holiday-official-catalog.json"]
out={"commit":expected,"sha256":{p:hashlib.sha256((root/p).read_bytes()).hexdigest() for p in paths},"cases":cases}
pathlib.Path(sys.argv[3]).write_text(json.dumps(out,indent=2)+"\n")
