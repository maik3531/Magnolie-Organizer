"""Refs #860: actual Linux writer, no installed GTK or test doubles for ODS."""
import json
from pathlib import Path
import sys

root, fixture, output = map(Path, sys.argv[1:])
root = root.resolve()
sys.path.insert(0, str(root / "magnolie-organizer/pruefungen"))
sys.modules["gi"] = None
from modul_laden import quellmodul_laden

data = json.loads(fixture.read_text(encoding="utf-8"))
assert data["schemaVersion"] == 1 and len(data["cases"]) == 20
output.mkdir()
native = quellmodul_laden("scotland_native_ods", root / "magnolie-organizer/bin/magnolie-organizer")
for i, case in enumerate(data["cases"]):
    payload = native.zeiterfassung_ods_bytes(case["sheet"])
    (output / f"case-{i:02}.ods").write_bytes(payload)
print("Actual Python ODS writer emitted 20 archives.")
