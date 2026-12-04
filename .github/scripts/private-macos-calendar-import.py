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
from uuid import UUID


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


def verify_restored_book(book, appointment):
    rows = book["termine"]
    assert book["futureRoot"] == {"test": "680-restored"} and len(rows) == 1
    fields = ("id", "uid", "titel", "datum", "zeit", "endZeit", "notiz")
    assert {field: rows[0][field] for field in fields} == appointment
    epoch = UUID(book["syncEpoch"])
    assert UUID(book["syncMetadaten"]["syncEpoch"]) == epoch
    assert book["syncNachRestore"]["loeschungsfrei"] is True
    return str(epoch)


MARKERS = {
    "source-short": ("@utc", "+0300", "09:00"),
    "source-long": ("@magnolie-utc-instant", "+0200", "10:00"),
    "source-utc": ("UTC", "+0100", "11:00"),
    "absolute-utc": (None, None, "12:00"),
}
STAMP = "20270115T120000"


def start_line(zone):
    return f"DTSTART;TZID={zone}:{STAMP}" if zone else f"DTSTART:{STAMP}Z"


def write_marker_fixture(path):
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Magnolie synthetic test//EN"]
    for zone, offset, _ in MARKERS.values():
        if zone:
            lines.extend(["BEGIN:VTIMEZONE", f"TZID:{zone}", "BEGIN:STANDARD", "DTSTART:19700101T000000",
                          f"TZOFFSETFROM:{offset}", f"TZOFFSETTO:{offset}", "END:STANDARD", "END:VTIMEZONE"])
    for uid, (zone, _, _time) in MARKERS.items():
        lines.extend(["BEGIN:VEVENT", f"UID:{uid}", "DTSTAMP:20260101T000000Z",
                      start_line(zone), f"SUMMARY:{uid}", "END:VEVENT"])
    lines.append("END:VCALENDAR")
    path.write_bytes(("\r\n".join(lines) + "\r\n").encode("ascii"))


def verify_marker_book(book):
    assert book["futureRoot"] == {"test": "680-marker-roundtrip"}
    assert book["einstellungen"]["regional"]["timeZone"] == "UTC"
    assert len(book["termine"]) == len(MARKERS)
    verified = {}
    for entry in book["termine"]:
        uid = entry["uid"]
        zone, offset, time = MARKERS[uid]
        assert uid not in verified and entry["titel"] == uid
        assert entry["datum"] == "2027-01-15" and entry["zeit"] == time, entry
        assert start_line(zone) in entry["icsRoundtrip"], entry
        if zone:
            assert any(f"TZID:{zone}" in lines and f"TZOFFSETTO:{offset}" in lines
                       for lines in entry["icsTimezones"]), entry
        verified[uid] = {"time": time, "start": start_line(zone), "offset": offset}
    assert verified.keys() == MARKERS.keys()
    return verified


def verify_marker_export(path):
    lines = path.read_text(encoding="utf-8").replace("\n ", "").replace("\n\t", "").splitlines()
    for uid, (zone, offset, _) in MARKERS.items():
        if zone:
            first = lines.index(f"TZID:{zone}")
            assert f"TZOFFSETTO:{offset}" in lines[first:lines.index("END:VTIMEZONE", first)]
        first = lines.index(f"UID:{uid}")
        assert start_line(zone) in lines[first:lines.index("END:VEVENT", first)]
    assert lines.count("BEGIN:VEVENT") == len(MARKERS)


def main(bundle, evidence, driver, fixture, smoke=None, *, restore=False, markers=False):
    profile = Path.home() / "Library/Application Support/io.gitlab.maik3531.MagnolieOrganizer.macOSBeta"
    document = profile / "organizer.json"
    runner = evidence.parent / "calendar-import-ui.js"
    extension = """
finders.ics = {roles:button, labels:['Calendar file (.ics/.vcs/.lcs)*']};
finders.imported = {roles:['AXStaticText','AXGroup'], labels:['Imported: 1 appointment.*']};
finders.duplicate = {roles:['AXStaticText','AXGroup'],
                     labels:['Nothing new was found. 1 existing entry skipped.*']};
finders.security = {roles:button, labels:['einst-tab-sicherheit', 'Security']};
finders.chooseBackup = {roles:button, labels:['Restore backup …']};
finders.confirmRestore = {roles:button, labels:['sicherung-bestaetigen', 'Restore']};
finders.restored = {roles:['AXStaticText', 'AXGroup'],
                    labels:['Backup restored. The previous data was backed up automatically.']};
finders.export = {roles:button, labels:['einst-tab-export','Export']};
finders.appointmentExport = {roles:button, labels:['Appointments (.ics)']};
finders.markerImported = {roles:['AXStaticText','AXGroup'], labels:['Imported: 4 appointments.*']};
const calendarRun = run;
run = function(args) {
  if (args[1] !== 'saveCalendar') return calendarRun(args);
  const [bundle, , directory] = args;
  const appID = 'io.gitlab.maik3531.MagnolieOrganizer.macOSBeta';
  const matches = array($.NSRunningApplication.runningApplicationsWithBundleIdentifier(appID));
  if (matches.length !== 1 || ObjC.unwrap(matches[0].bundleURL.URLByResolvingSymlinksInPath.path) !== bundle ||
      !$.AXIsProcessTrusted()) throw Error('Expected the exact app and preexisting Accessibility access');
  const app = matches[0], ax = $.AXUIElementCreateApplication(Number(app.processIdentifier));
  const save = {roles:['AXButton'], labels:['Save', 'Sichern']};
  const se = Application('System Events');
  const panels = () => {
    const services = array($.NSWorkspace.sharedWorkspace.runningApplications)
      .filter(item => /OpenAndSavePanelService/i.test(String(ObjC.unwrap(item.bundleIdentifier) || '')));
    const roots = array(attr(ax, 'AXWindows'));
    for (const service of services)
      roots.push(...array(attr($.AXUIElementCreateApplication(Number(service.processIdentifier)), 'AXWindows')));
    return roots.filter(window => controls([window], save, []) && controls([window], finders.cancel, []));
  };
  const until = Date.now() + 20000;
  while (Date.now() < until) {
    const candidates = panels();
    if (candidates.length) {
      se.keystroke('g', {using:['command down','shift down']}); delay(0.8);
      const pb = $.NSPasteboard.generalPasteboard;
      pb.clearContents;
      pb.setStringForType($(directory), $.NSPasteboardTypeString);
      se.keystroke('v', {using:'command down'}); delay(0.8);
      se.keyCode(36); delay(0.9);
      const target = panels().map(panel => controls([panel], save, []))[0];
      if (!target || Number($.AXUIElementPerformAction(target, $('AXPress'))) !== 0)
        throw Error('Could not confirm the native Save panel');
      return 'observed native Save/Cancel and confirmed the selected export directory';
    }
    delay(0.35);
  }
  throw Error('Timed out locating native Save/Cancel');
};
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
        requested = ax("quit")
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            if ax("running") == "0":
                return requested
            time.sleep(0.5)
        raise RuntimeError("The installed application did not close normally")

    def import_file(expected, selected=fixture):
        ax("settings")
        ax("import")
        ax("ics")
        ax("openPanel")
        ax("chooseFile", selected)
        ax(expected, "observe")

    if bundle.suffix != ".app" or not bundle.is_dir() or ax("running") != "0":
        raise RuntimeError("Expected an installed app without a running instance")
    if smoke is not None:
        report = json.loads(smoke.read_text(encoding="utf-8"))
        assert report["normalQuit"] and report["reopenedProfileAtomicallySaved"]
        assert not profile.is_symlink() and not document.is_symlink()
        assert hashlib.sha256(document.read_bytes()).hexdigest() == report["reopenedProfileSHA256"]
        previous = profile.with_name(profile.name + ".hosted-smoke")
        if previous.exists() or previous.is_symlink():
            raise RuntimeError("The isolated smoke profile destination already exists")
        profile.rename(previous)
    if profile.exists() or profile.is_symlink():
        raise RuntimeError("Existing profile refused")
    original_marker = "680-marker-roundtrip" if markers else ("680-live" if restore else "810-ics")
    settings = {"allgemein": {"handbuchHinweisGezeigt": True}}
    if markers:
        settings["regional"] = {"language": "en", "timeZone": "UTC"}
    empty_book = {
        "termine": [], "aufgaben": [], "kontakte": [], "notizen": [], "futureRoot": {"test": original_marker},
        "einstellungen": settings,
    }

    def create_book():
        profile.mkdir(mode=0o700)
        document.write_text(json.dumps(empty_book), encoding="utf-8")
        document.chmod(0o600)

    create_book()
    try:
        launch()
        if markers:
            marker_ics = evidence / "marker-input.ics"
            write_marker_fixture(marker_ics)
            export_directory = evidence / "native-export"
            export_directory.mkdir()
            import_file("markerImported", marker_ics)
            first = close()
            verified = verify_marker_book(book())
            launch()
            ax("settings")
            ax("export")
            ax("appointmentExport")
            ax("saveCalendar", str(export_directory))
            second = close()
            assert first != second and verify_marker_book(book()) == verified
            files = list(export_directory.iterdir())
            assert len(files) == 1 and files[0].suffix == ".ics" and files[0].is_file() and not files[0].is_symlink()
            exported = files[0]
            verify_marker_export(exported)
            original = profile.with_name(profile.name + ".marker-input")
            assert not original.exists() and not original.is_symlink()
            profile.rename(original)
            create_book()
            launch()
            import_file("markerImported", exported)
            third = close()
            assert verify_marker_book(book()) == verified
            inode = document.stat().st_ino
            launch()
            fourth = close()
            assert len({first, second, third, fourth}) == 4 and document.stat().st_ino != inode
            assert verify_marker_book(book()) == verified
            (evidence / "markers-ui-result.json").write_text(json.dumps({
                "result": "pass", "arch": os.uname().machine, "observedNativePanels": 3,
                "normalCloseAndReopen": True, "separateReimportProfile": True,
                "fixtureSha256": hashlib.sha256(marker_ics.read_bytes()).hexdigest(),
                "exportSha256": hashlib.sha256(exported.read_bytes()).hexdigest(),
                "verifiedCases": verified,
            }, indent=2) + "\n", encoding="utf-8")
            return
        if restore:
            appointment = {
                "id": "test-680-calendar", "uid": "test-680-calendar@example.invalid",
                "titel": "Wiederhergestellter Prüftermin", "datum": "2027-01-15",
                "zeit": "10:30", "endZeit": "11:45", "notiz": "Kalenderprüfung #680",
            }
            fixture = evidence.parent / "macos-restore-fixture.json"
            synthetic = book()
            synthetic.update(termine=[appointment], futureRoot={"test": "680-restored"})
            synthetic["einstellungen"]["regional"] = {"language": "en", "timeZone": "UTC"}
            fixture.write_text(json.dumps(synthetic, ensure_ascii=False), encoding="utf-8")
            ax("settings")
            ax("security")
            ax("chooseBackup")
            ax("openPanel")
            ax("chooseFile", fixture)
            ax("confirmRestore")
            ax("restored", "observe")
            restored_epoch = verify_restored_book(book(), appointment)
            recovery = profile / "Recovery-macOS-Beta"
            assert any(json.loads(path.read_bytes()).get("futureRoot") == {"test": original_marker}
                       for path in recovery.glob("*.json")), "Pre-restore book was not retained"
            first = close()
            inode = document.stat().st_ino
            launch()
            second = close()
            assert first != second and document.stat().st_ino != inode
            assert verify_restored_book(book(), appointment) == restored_epoch
            (evidence / "restore-ui-result.json").write_text(json.dumps({
                "result": "pass", "arch": os.uname().machine, "observedNativePanels": 1,
                "priorBookRecovered": True, "separateProcess": True, "normalCloseAndReopen": True,
                "persistedCalendar": appointment, "stableRestoreEpoch": restored_epoch,
            }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            return
        import_file("imported")
        close()
        imported = verify_series(book(), fixture)
        (evidence / "first-saved-series.json").write_text(json.dumps(imported, ensure_ascii=False), encoding="utf-8")
        inode = document.stat().st_ino

        launch()
        import_file("duplicate")
        close()
        assert document.stat().st_ino != inode, "Reopened app did not write the book on normal closure"
        assert verify_series(book(), fixture) == imported
    except Exception:
        try:
            if ax("running") == "1":
                (evidence / "calendar-ui-tree.txt").write_text(ax("inspect"), encoding="utf-8")
                close()
        except (RuntimeError, subprocess.SubprocessError) as error:
            print(f"Cleanup: {error}", file=sys.stderr)
        raise

    (evidence / "calendar-ui-result.json").write_text(json.dumps({
        "result": "pass", "arch": os.uname().machine, "observedNativePanels": 2,
        "fixtureSha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
        "normalCloseAndReopen": True, "repeatedImportSkipped": True,
        "savedSeries": imported,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    args = sys.argv[1:]
    restore, markers = args[0] == "--restore", args[0] == "--markers"
    if restore or markers:
        args = args[1:]
    main(*(Path(value).resolve(strict=True) for value in args), restore=restore, markers=markers)
