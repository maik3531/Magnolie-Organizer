"""Issue #161: real ICS import, source policy, scheduling and native callback.

No desktop notification is sent. The historical OpenHolidays file is the
repository's original fixture, not a calendar-date approval for a new release.
"""
import copy
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from modul_laden import quellmodul_laden

APP_ROOT = Path(__file__).resolve().parents[1]
ROOT = APP_ROOT.parent
m = quellmodul_laden("school_holiday_sources_161", APP_ROOT / "bin/magnolie-organizer")
CONTRACTS = ROOT / "contracts" if (ROOT / "contracts").is_dir() else APP_ROOT / "contracts"
VECTORS = json.loads((CONTRACTS / "fixtures/holiday-reminder-sources-161.json").read_text())
ICS = (Path(__file__).parent / "fixtures/openholidays-schulferien-bw-2026.ics").read_text()


@pytest.fixture(autouse=True)
def utc(monkeypatch):
    monkeypatch.setitem(m._REGIONAL, "timeZone", "UTC")


def book(rows, rules=()):
    return {"termine": copy.deepcopy(rows), "einstellungen": {
        "erinnerung": {"an": True, "schulferienQuellen": list(rules) if isinstance(rules, tuple) else copy.deepcopy(rules)},
        "sicherheit": {"erinnernTrotzKennwort": True}}}


def imported(source="school-source", text=ICS):
    result = m.ics_lesen(text, "calendar.ics", source)
    for row in result["termine"]:
        row["id"] = source + ":" + row["uid"]
    return result["termine"]


@pytest.mark.parametrize("case", VECTORS["sourceCases"], ids=lambda c: c["name"])
def test_source_contract(case):
    assert m.schulferien_quelle(case["item"]) == case["expectedSource"]


@pytest.mark.parametrize("case", VECTORS["matchCases"], ids=lambda c: c["name"])
def test_source_match_contract(case):
    assert m.schulferien_quellen_pruefer(book([], case["rules"]))(case["item"]) is case["expectedMatch"]


@pytest.mark.parametrize("case", VECTORS["normalizationCases"], ids=lambda c: c["name"])
def test_registry_contract(case):
    assert m.saubere_schulferien_quellen(case["rules"]) == case["expectedRules"]


@pytest.mark.parametrize("background", [False, True])
def test_real_ics_keeps_private_same_name_category_uid_and_calendar_data(background):
    school, private = imported(), imported("private-source")
    assert len(school) == len(private) == 7
    rule = m.schulferien_quelle(school[0])
    for holiday, personal in zip(school, private):
        now = datetime.fromisoformat(holiday["datum"]) + timedelta(hours=8)
        data = book([holiday, personal], [rule])
        data["feiertage"] = [{"art": "school-holiday", "von": holiday["datum"], "bis": holiday["datum"], "name": holiday["titel"]}]
        before = copy.deepcopy(data)
        snapshot = m.erinnerungsdaten_auswaehlen(data) if background else data
        due = m.faellige_erinnerungen(snapshot, now, {}, vorlauf=0)
        assert len(due["faellig"]) == 1
        assert due["faellig"][0]["titel"] == personal["titel"]
        assert "private-source" in due["faellig"][0]["id"]
        assert data == before
        if background:
            assert len(snapshot["termine"]) == 1
            assert "schulferienQuellen" not in json.dumps(snapshot)
        # Withdrawing a local rule restores the unmodified original alarms.
        data["einstellungen"]["erinnerung"]["schulferienQuellen"] = []
        snapshot = m.erinnerungsdaten_auswaehlen(data) if background else data
        assert len(m.faellige_erinnerungen(snapshot, now, {}, vorlauf=0)["faellig"]) == 2


@pytest.mark.parametrize("background", [False, True])
def test_daily_rows_native_holidays_and_same_title_other_source(background):
    rows = []
    for day in (27, 28, 29):
        rows.extend(imported(text="BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\n"
            f"UID:day-{day}\nDTSTART;VALUE=DATE:202607{day}\nSUMMARY:Sommerferien\n"
            "CATEGORIES:School\nEND:VEVENT\nEND:VCALENDAR"))
    personal = dict(rows[-1], id="personal", icsQuelleId="personal-calendar")
    data = book(rows + [personal], [m.schulferien_quelle(rows[0])])
    before = copy.deepcopy(data)
    snapshot = m.erinnerungsdaten_auswaehlen(data) if background else data
    due = m.faellige_erinnerungen(snapshot, datetime(2026, 7, 29, 8), {}, vorlauf=0)
    assert len(due["faellig"]) == 1 and not due["verpasst"]
    assert due["faellig"][0]["id"].startswith("personal@")
    assert data == before


@pytest.mark.parametrize("background", [False, True])
def test_absolute_relative_individual_and_wakeup_paths_are_silent(background):
    rows = imported(text="""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:holiday-alarms
DTSTART;VALUE=DATE:20260730
DTEND;VALUE=DATE:20260803
SUMMARY:Holiday fixture
RRULE:FREQ=YEARLY;COUNT=2
X-MAGNOLIE-ERINNERUNG-TAGE:1
BEGIN:VALARM
ACTION:DISPLAY
TRIGGER:-PT15M
END:VALARM
BEGIN:VALARM
ACTION:DISPLAY
TRIGGER;RELATED=END:-PT5M
END:VALARM
BEGIN:VALARM
ACTION:DISPLAY
TRIGGER;VALUE=DATE-TIME:20260730T074500Z
END:VALARM
END:VEVENT
END:VCALENDAR""")
    data = book(rows, [m.schulferien_quelle(rows[0])])
    before = copy.deepcopy(data)
    snapshot = m.erinnerungsdaten_auswaehlen(data) if background else data
    for now in (datetime(2026, 7, 29, 8), datetime(2026, 7, 30, 7, 45), datetime(2026, 8, 2, 23, 55)):
        due = m.faellige_erinnerungen(snapshot, now, {})
        assert not due["faellig"] and not due["verpasst"] and not due["recurrenceErrors"]
    assert m.naechster_weckzeitpunkt(snapshot, datetime(2026, 7, 28)) is None
    assert data == before
    unmuted = book(rows)
    assert m.naechster_weckzeitpunkt(unmuted, datetime(2026, 7, 28)) is not None
    due = m.faellige_erinnerungen(unmuted, datetime(2026, 7, 30, 7, 45), {})
    assert due["faellig"] or due["verpasst"]


def test_saved_registry_and_receipt_roundtrip(tmp_path):
    rows = imported()
    personal = dict(rows[3], id="private", icsQuelleId="private-source")
    data = book(rows + [personal], [m.schulferien_quelle(rows[0])])
    path = tmp_path / "synthetic-book.json"
    path.write_text(json.dumps(data))
    restored = json.loads(path.read_text())
    result = m.faellige_erinnerungen(restored, datetime(2026, 7, 30, 8), {}, vorlauf=0)
    assert len(result["faellig"]) == 1
    receipt = tmp_path / "reminder-state.json"
    m.erinnerung_zustand_schreiben(result["zustand"], str(receipt))
    again = m.faellige_erinnerungen(json.loads(path.read_text()), datetime(2026, 7, 30, 8),
                                   m.erinnerung_zustand_lesen(str(receipt)), vorlauf=0)
    assert not again["faellig"] and not again["verpasst"]


@pytest.mark.parametrize("outcome", ["success", "cancel", "error"])
def test_native_import_echoes_only_the_ui_token(tmp_path, outcome):
    source = tmp_path / "school.ics"
    source.write_text(ICS + "\nX-SCHULFERIENTOKEN:untrusted-file-value\n")
    replies = []
    class Window:
        def _datei_oeffnen(self, *_):
            return None if outcome == "cancel" else str(source if outcome == "success" else tmp_path / "missing.ics")

        def antwort(self, callback, payload):
            replies.append((callback, payload))
    m.Fenster.bei_import(Window(), {"art": "ics", "schulferienToken": "ui-fixture-token"})
    callback, payload = replies.pop()
    assert callback == "App.importErgebnis" and payload["schulferienToken"] == "ui-fixture-token"
    if outcome == "success":
        assert len(payload["termine"]) == 7
    elif outcome == "cancel":
        assert payload["abgebrochen"] is True
    else:
        assert payload["fehler"]
