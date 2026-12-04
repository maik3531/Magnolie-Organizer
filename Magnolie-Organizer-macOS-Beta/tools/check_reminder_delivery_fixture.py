#!/usr/bin/env python3
"""Refs #680: validate the native-run fixture through actual parser/UI code.

Only the existing host harness supplies synthetic save acknowledgements and
the clock. This is intentionally not an Apple Notification Center test.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import tempfile
from zoneinfo import ZoneInfo

from check_calendar import canonical
from prepare_reminder_delivery import make_fixture
from project_import_helper import canonical_temporary_root
from project_ui import BETA, inputs, inventory, project


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--js-runtime", required=True)
    args = parser.parse_args()
    first = int(datetime(2030, 5, 10, 10, 30, tzinfo=timezone.utc).timestamp())
    fixture, cases = make_fixture("0123456789abcdef0123456789abcdef", first)
    reader = canonical()
    reader._zeitzonenname = lambda: "UTC"
    reader._organizer_zeitzone = lambda: ZoneInfo("UTC")
    parsed = reader.ics_lesen(fixture.decode("ascii"))
    if len(parsed["termine"]) != 1 or len(parsed["aufgaben"]) != 2 or parsed["uebersprungen"]:
        raise AssertionError("Current ICS parser did not preserve all three fixture cases")
    snapshot = inputs()
    with tempfile.TemporaryDirectory(prefix="magnolie-reminder-fixture-") as temporary:
        root = canonical_temporary_root(temporary)
        ui = root / "UI"
        project(snapshot, ui)
        data = root / "fixture.json"
        data.write_text(json.dumps({"firstDueAt": first, "cases": cases, "parsed": parsed}), encoding="utf-8")
        subprocess.run([args.js_runtime, "tests/reminder_delivery_fixture.mjs", str(ui), str(data)],
                       cwd=BETA, check=True, timeout=90)
    if inventory(inputs()) != inventory(snapshot):
        raise RuntimeError("Projection inputs changed during the fixture check")
    print("Current parser and projected import verified; native macOS delivery remains untested.")


if __name__ == "__main__":
    main()
