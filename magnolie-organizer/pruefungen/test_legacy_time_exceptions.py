"""#382: real native scheduling/export for structured legacy single actions."""
import copy
import json
from datetime import datetime
from pathlib import Path

import pytest
from modul_laden import quellmodul_laden

m = quellmodul_laden("legacy_time_exceptions_382", Path(__file__).parents[1] / "bin/magnolie-organizer")


@pytest.fixture(autouse=True)
def berlin(monkeypatch):
    monkeypatch.setitem(m._REGIONAL, "timeZone", "Europe/Berlin")


def legacy(**changes):
    value = {
        "id": "legacy-382", "uid": "legacy-382", "titel": "Legacy clocks",
        "datum": "2026-12-01", "zeit": "09:00", "endZeit": "09:30",
        "wiederholung": {"art": "weekly", "intervall": 1},
        "icsZusatzDaten": ["2026-12-08"],
        "icsZusatzTermine": [{"datum": "2026-12-08", "zeit": "15:00"},
                             {"datum": "2026-12-08", "zeit": "15:00:01"}],
    }
    value.update(changes)
    return value


def book(item):
    return {"termine": [item], "einstellungen": {"regional": {"timeZone": "Europe/Berlin"},
            "sicherheit": {"erinnernTrotzKennwort": True}, "erinnerung": {"an": True}}}


def values(item, day="2026-12-08"):
    data = m.termine_mit_wiederholungen(book(item), datetime.fromisoformat(day), tage_zurueck=0, tage_vor=1)
    return sorted((entry["datum"], entry.get("zeit", "")) for entry in data if entry["datum"] == day)


@pytest.mark.parametrize("clock,expected", [
    ("15:00", ["09:00", "15:00:01"]),
    ("15:00:00", ["09:00", "15:00:01"]),
    ("15:00:01", ["09:00", "15:00"]),
    ("09:00", ["15:00", "15:00:01"]),
])
def test_exact_exclusion_survives_native_export_import_and_background_projection(clock, expected):
    item = legacy(icsAusnahmeTermine=[{"datum": "2026-12-08", "zeit": clock}])
    original = copy.deepcopy(item)
    assert values(item) == [("2026-12-08", value) for value in expected]
    projected = m.erinnerungsdaten_auswaehlen(book(item))["termine"][0]
    assert values(projected) == values(item)
    text = m.ics_schreiben_termine([item])
    compact = clock.replace(":", "") + ("00" if len(clock) == 5 else "")
    assert f"EXDATE;TZID=Europe/Berlin:20261208T{compact}" in text
    assert "RDATE;TZID=Europe/Berlin:20261208T150000" in text
    assert "RDATE;TZID=Europe/Berlin:20261208T150001" in text
    imported = m.ics_lesen(text)["termine"][0]
    assert values(imported) == values(item)
    assert item == original


def test_exact_first_occurrence_and_restore_preserve_other_exclusions():
    item = legacy(datum="2026-12-08", icsAusnahmeTermine=[
        {"datum": "2026-12-08", "zeit": "09:00:00"},
        {"datum": "2026-12-08", "zeit": "15:00"}])
    assert values(item) == [("2026-12-08", "15:00:01")]
    item["icsAusnahmeTermine"].pop(1)
    assert values(item) == [("2026-12-08", "15:00"), ("2026-12-08", "15:00:01")]
    assert values(item, "2026-12-15") == [("2026-12-15", "09:00")]


def test_date_exclusion_still_excludes_every_clock_on_that_date():
    item = legacy(icsAusnahmen=["2026-12-08"], icsAusnahmeTermine=[{"datum": "2026-12-08", "zeit": "15:00"}])
    assert values(item) == []
    exported = m.ics_schreiben_termine([item])
    imported = m.ics_lesen(exported)["termine"][0]
    assert values(imported) == []
    assert values(imported, "2026-12-15") == [("2026-12-15", "09:00")]


def test_custom_date_list_does_not_invent_an_additional_default_clock():
    item = legacy(wiederholung={"art": "custom", "daten": ["2026-12-08", "2026-12-15"]},
                  icsAusnahmeTermine=[{"datum": "2026-12-08", "zeit": "15:00"}])
    assert values(item) == [("2026-12-08", "15:00:01")]
    imported = m.ics_lesen(m.ics_schreiben_termine([item]))["termine"][0]
    assert values(imported) == values(item)
    assert values(imported, "2026-12-15") == [("2026-12-15", "09:00")]


def test_only_additional_dates_do_not_require_a_recurrence_rule():
    item = legacy(wiederholung={"art": "none"},
                  icsAusnahmeTermine=[{"datum": "2026-12-08", "zeit": "15:00:01"}])
    assert values(item) == [("2026-12-08", "15:00")]
    assert values(m.ics_lesen(m.ics_schreiben_termine([item]))["termine"][0]) == values(item)


@pytest.mark.parametrize("all_day", [False, True])
def test_empty_additional_clock_inherits_master_time_and_can_be_restored(all_day):
    item = legacy(wiederholung={"art": "none"}, icsZusatzDaten=[],
                  icsZusatzTermine=[{"datum": "2026-12-08", "zeit": ""}])
    if all_day:
        item.update(zeit="", endZeit="")
    expected = [("2026-12-08", "" if all_day else "09:00")]
    assert values(item) == expected
    now = datetime(2026, 12, 8, 7)
    next_alarm = datetime(2026, 12, 8, 8 if all_day else 9)
    assert m.naechster_weckzeitpunkt(book(item), now, vorlauf=0) == next_alarm
    assert values(m.ics_lesen(m.ics_schreiben_termine([item]))["termine"][0]) == expected
    field = "icsAusnahmen" if all_day else "icsAusnahmeTermine"
    item[field] = ["2026-12-08"] if all_day else [{"datum": "2026-12-08", "zeit": "09:00:00"}]
    assert values(item) == []
    assert m.naechster_weckzeitpunkt(book(item), now, vorlauf=0) is None
    assert values(m.ics_lesen(m.ics_schreiben_termine([item]))["termine"][0]) == []
    item[field] = []
    assert values(item) == expected
    assert m.naechster_weckzeitpunkt(book(item), now, vorlauf=0) == next_alarm


@pytest.mark.parametrize("form", ["byday", "bysetpos"])
def test_ordinal_interval_export_does_not_add_an_intermediate_month(form):
    item = legacy(datum="2026-01-13", wiederholung={"art": "monthly", "ordinal": 2,
                  "wochentag": "TU", "intervall": 2, "rruleForm": form}, icsZusatzDaten=[],
                  icsZusatzTermine=[{"datum": "2026-02-10", "zeit": "15:00"}],
                  icsAusnahmeTermine=[{"datum": "2026-02-10", "zeit": "15:00"}])
    imported = m.ics_lesen(m.ics_schreiben_termine([item]))["termine"][0]
    assert values(item, "2026-02-10") == values(imported, "2026-02-10") == []
    assert values(item, "2026-03-10") == values(imported, "2026-03-10") == [("2026-03-10", "09:00")]


@pytest.mark.parametrize("background", [False, True])
def test_reminders_next_wakeup_restart_and_exact_restore(background):
    item = legacy(icsAusnahmeTermine=[{"datum": "2026-12-08", "zeit": "09:00"},
                                     {"datum": "2026-12-08", "zeit": "15:00"}])
    data = m.erinnerungsdaten_auswaehlen(book(item)) if background else book(item)
    assert m.naechster_weckzeitpunkt(data, datetime(2026, 12, 8, 8), vorlauf=0) == datetime(2026, 12, 8, 15, 0, 1)
    no_alarm = m.faellige_erinnerungen(data, datetime(2026, 12, 8, 15), {}, vorlauf=0)
    assert not no_alarm["faellig"] and not no_alarm["verpasst"]
    alarm = m.faellige_erinnerungen(data, datetime(2026, 12, 8, 15, 0, 1), no_alarm["zustand"], vorlauf=0)
    assert len(alarm["faellig"]) == 1 and alarm["faellig"][0]["zeit"] == "15:00:01"
    restarted = json.loads(json.dumps(data))
    assert not m.faellige_erinnerungen(restarted, datetime(2026, 12, 8, 15, 1), alarm["zustand"], vorlauf=0)["faellig"]
    restarted["termine"][0]["icsAusnahmeTermine"].pop()
    restored = m.faellige_erinnerungen(restarted, datetime(2026, 12, 8, 15, 1), alarm["zustand"], vorlauf=0)
    assert len(restored["faellig"]) == 1 and restored["faellig"][0]["zeit"] == "15:00"


def test_extra_clock_preserves_duration_and_end_alarm_across_midnight():
    item = legacy(zeit="09:00", endZeit="11:00", icsZusatzDaten=[],
                  icsZusatzTermine=[{"datum": "2026-12-08", "zeit": "23:30:15"}],
                  icsAusnahmeTermine=[{"datum": "2026-12-08", "zeit": "09:00"}],
                  alarme=[{"offsetMinuten": 0, "related": "END", "aktiviert": True, "aktion": "display"}])
    occurrences = m._ics_vorkommen(item, datetime(2026, 12, 9), datetime(2026, 12, 10), ueberlappung=True)
    assert len(occurrences) == 1
    assert (occurrences[0]["datum"], occurrences[0]["zeit"], occurrences[0]["endDatum"], occurrences[0]["endZeit"]) == (
        "2026-12-08", "23:30:15", "2026-12-09", "01:30:15")
    alarm = m.faellige_erinnerungen(book(item), datetime(2026, 12, 9, 1, 30, 15), {}, vorlauf=0)
    assert any("alarm-END-0" in value["id"] for value in alarm["faellig"])


@pytest.mark.parametrize("anchor,kind,now,expected", [
    ("2026-01-31", "monthly", "2026-02-01T00:00:00", "2026-03-31T09:00:00"),
    ("2024-02-29", "yearly", "2026-01-01T00:00:00", "2027-02-28T09:00:00"),
])
def test_native_month_end_and_leap_day_rules_remain_unchanged(anchor, kind, now, expected):
    item = legacy(datum=anchor, wiederholung={"art": kind}, icsZusatzDaten=[], icsZusatzTermine=[],
                  icsAusnahmeTermine=[{"datum": "2026-02-28", "zeit": "09:00"}])
    assert values(item, "2026-02-28") == []
    assert m.naechster_weckzeitpunkt(book(item), datetime.fromisoformat(now), vorlauf=0) == datetime.fromisoformat(expected)


@pytest.mark.parametrize("anchor,kind,day", [
    ("2026-01-29", "monthly", "2026-02-28"),
    ("2026-01-30", "monthly", "2026-02-28"),
    ("2026-01-31", "monthly", "2026-02-28"),
    ("2024-02-29", "yearly", "2026-02-28"),
    ("2024-02-29", "yearly", "2028-02-29"),
])
def test_exact_action_preserves_native_clamping_after_export_import(anchor, kind, day):
    item = legacy(datum=anchor, wiederholung={"art": kind}, icsZusatzDaten=[day],
                  icsZusatzTermine=[{"datum": day, "zeit": "15:00"}],
                  icsAusnahmeTermine=[{"datum": day, "zeit": "15:00"}])
    assert values(item, day) == [(day, "09:00")]
    text = m.ics_schreiben_termine([item])
    assert ";BYSETPOS=-1" in text
    imported = m.ics_lesen(text)["termine"][0]
    assert values(imported, day) == values(item, day)


@pytest.mark.parametrize("clock", ["09:00", "00:00", "00:00:00"])
def test_all_day_entries_ignore_timed_exclusions_and_raw_sources_keep_their_path(clock):
    all_day = legacy(zeit="", endZeit="", icsZusatzDaten=[], icsZusatzTermine=[],
                     icsAusnahmeTermine=[{"datum": "2026-12-08", "zeit": clock}])
    assert values(all_day) == [("2026-12-08", "")]
    assert values(m.ics_lesen(m.ics_schreiben_termine([all_day]))["termine"][0]) == values(all_day)
    source = m.ics_lesen("BEGIN:VEVENT\nUID:raw\nDTSTART:20261201T090000\nDURATION:PT30M\nRRULE:FREQ=WEEKLY\n"
                        "RDATE:20261208T150001\nEXDATE:20261208T090000\nSUMMARY:Raw\nEND:VEVENT")["termine"][0]
    before = copy.deepcopy(source)
    assert values(source) == [("2026-12-08", "15:00:01")]
    assert source == before
