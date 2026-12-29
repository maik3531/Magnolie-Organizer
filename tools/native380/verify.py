import json
from pathlib import Path
from itertools import product
import sys

data = json.loads(Path("result380.json").read_text(encoding="utf-8-sig"))
pairs = json.loads(Path("tools/waste_exception_date_locales.json").read_text(encoding="utf-8"))
print("RESULT380", json.dumps({k:v for k,v in data.items() if k != "results"}))
rows = data.get("results", [])
for row in rows:
    print("CASE380", json.dumps(row, separators=(",", ":")))
expected = set(product(pairs, ("date", "text")))
if data.get("errors") != [] or data.get("title") != "PASS 40":
    sys.exit("Page exception or failed case")
if len(rows) != 40 or {(row["locale"], row["mode"]) for row in rows} != expected:
    sys.exit("Missing or repeated language/mode")
for row in rows:
    mode = row["mode"]
    if (row["pass"] is not True or row["labels"][::2] != pairs[row["locale"]] or
            row["types"] != [mode, "checkbox", mode] or len(set(row["targets"])) != 3):
        sys.exit("Invalid row: " + repr(row))
print("PASS380", sys.argv[1], "40/40")
