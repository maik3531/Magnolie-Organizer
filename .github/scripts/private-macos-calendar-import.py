"""Verify the native ICS file round trip through the saved Mac Organizer book."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from zoneinfo import ZoneInfo


def verify_series(book, fixture):
    rows = book["termine"]
    if len(rows) != 1:
        raise ValueError(f"Expected one saved series, found {len(rows)} appointments")
    row = rows[0]
    assert row["titel"] == "Zonenserie"
    assert row["icsSerienUid"] == "cross-platform-series" and row["icsKomplex"] is True
    expected = fixture.read_text(encoding="utf-8").split("BEGIN:VEVENT\n", 1)[1]
    expected = expected.split("\nEND:VEVENT", 1)[0].splitlines()
    # UID and SUMMARY have dedicated fields in the saved document.
    retained = [line for line in expected if not line.startswith(("UID:", "SUMMARY:"))]
    assert all(line in row["icsRoundtrip"] for line in retained), row["icsRoundtrip"]

    # RFC 5545 selects the first occurrence of an ambiguous local start.
    start = datetime(2026, 11, 1, 1, 30, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)
    end = start + timedelta(minutes=90)
    display = ZoneInfo(row["icsAnzeigeZeitzone"])
    start, end = start.astimezone(display), end.astimezone(display)
    assert row["datum"] == start.date().isoformat()
    assert row["zeit"] == start.strftime("%H:%M")
    assert row["endDatum"] == (end.date().isoformat() if end.date() != start.date() else "")
    assert row["endZeit"] == end.strftime("%H:%M")
    assert book["futureRoot"] == {"test": "810-ics"}
    return {field: row[field] for field in ("uid", "titel", "datum", "zeit", "endDatum", "endZeit",
                                            "icsAnzeigeZeitzone", "icsKomplex", "icsSerienUid", "icsRoundtrip")}


def main(bundle, evidence, driver, fixture):
    profile = Path.home() / "Library/Application Support/io.gitlab.maik3531.MagnolieOrganizer.macOSBeta"
    document = profile / "organizer.json"
    runner = evidence.parent / "calendar-import-ui.js"
    extension = """
finders.ics = {roles:button, labels:['Calendar file (.ics/.vcs/.lcs)*']};
finders.imported = {roles:['AXStaticText','AXGroup'], labels:['Imported: 1 appointment.*']};
finders.duplicate = {roles:['AXStaticText','AXGroup'],
                     labels:['Nothing new was found. 1 existing entry skipped.*']};
"""
    runner.write_text(driver.read_text(encoding="utf-8") + extension, encoding="utf-8")

    def ax(action, argument=""):
        output = subprocess.check_output(
            ["/usr/bin/osascript", "-l", "JavaScript", str(runner), str(bundle), action, str(argument)],
            text=True, timeout=55,
        ).strip()
        print(output, flush=True)
        return output

    def book():
        return json.loads(document.read_bytes())

    def launch():
        subprocess.run(["/usr/bin/open", "-n", "-a", str(bundle), "--args", "-AppleLanguages",
                        "(en)", "-AppleLocale", "en_US"], check=True, timeout=15)
        ax("settings", "observe")

    def close():
        ax("quit")
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            if ax("running") == "0":
                return
            time.sleep(0.5)
        raise RuntimeError("The installed application did not close normally")

    def import_file(expected):
        ax("settings")
        ax("import")
        ax("ics")
        ax("openPanel")
        ax("chooseFile", fixture)
        ax(expected, "observe")

    if bundle.suffix != ".app" or not bundle.is_dir() or profile.exists() or ax("running") != "0":
        raise RuntimeError("Expected an installed app without a running instance or prior profile")
    profile.mkdir(mode=0o700)
    document.write_text(json.dumps({
        "termine": [], "aufgaben": [], "kontakte": [], "notizen": [], "futureRoot": {"test": "810-ics"},
        "einstellungen": {"allgemein": {"handbuchHinweisGezeigt": True}},
    }), encoding="utf-8")
    try:
        launch()
        import_file("imported")
        close()
        imported = verify_series(book(), fixture)
        inode = document.stat().st_ino

        launch()
        import_file("duplicate")
        close()
        assert document.stat().st_ino != inode, "Reopened app did not write the book on normal closure"
        assert verify_series(book(), fixture) == imported
    except Exception:
        if ax("running") == "1":
            (evidence / "calendar-ui-tree.txt").write_text(ax("inspect"), encoding="utf-8")
            close()
        raise

    (evidence / "calendar-ui-result.json").write_text(json.dumps({
        "result": "pass", "arch": os.uname().machine, "observedNativePanels": 2,
        "fixtureSha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
        "normalCloseAndReopen": True, "repeatedImportSkipped": True,
        "savedSeries": imported,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(*(Path(value).resolve(strict=True) for value in sys.argv[1:]))
