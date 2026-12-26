"""Refs #161: real import, period identity, scheduling and durable claims.

All books are synthetic. Notification output is replaced with a recorder;
these tests make no claim about installed desktop notification delivery.
"""
import copy
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from modul_laden import quellmodul_laden

ROOT = Path(__file__).resolve().parents[1]
m = quellmodul_laden("school_holiday_once_161", ROOT / "bin/magnolie-organizer")
SOURCE = {"feld": "icsQuelleId", "id": "school-source"}


@pytest.fixture(autouse=True)
def utc(monkeypatch):
    monkeypatch.setitem(m._REGIONAL, "timeZone", "UTC")


def event(**changes):
    return {"id": "local-id", "uid": "period-uid", "icsQuelleId": "school-source",
            "datum": "2026-07-30", "endDatum": "2026-09-12", "zeit": "", "endZeit": "",
            "titel": "Summer holidays", **changes}


def native(**changes):
    return {"id": "local-native-id", "ferienPeriodenId": "provider-period", "country": "DE",
            "regions": ["DE-BW"], "nationwide": False, "art": "school-holiday",
            "providerType": "School", "temporalScope": "FullDay", "von": "2026-07-30",
            "bis": "2026-09-12", "name": "Summer holidays", **changes}


def book(rows=(), holidays=(), enabled=True):
    rows = list(rows)
    source = m.schulferien_quelle(rows[0]) if rows else None
    return {"termine": copy.deepcopy(list(rows)), "feiertage": copy.deepcopy(list(holidays)),
            "einstellungen": {"ort": {"land": "DE", "region": "DE-BW", "ferien": True},
                "erinnerung": {"an": True, "vorlauf": 0, "schulferienQuellen": [source or dict(SOURCE)],
                               "schulferienEinmal": enabled},
                "sicherheit": {"erinnernTrotzKennwort": True}}}


def scan(data, now=datetime(2026, 7, 30, 8), state=None, background=False, **kwargs):
    return m.faellige_erinnerungen(m.erinnerungsdaten_auswaehlen(data) if background else data,
                                  now, state or {}, vorlauf=0, **kwargs)


def notices(result):
    return result["faellig"] + result["verpasst"]


def imported(body):
    data = m.ics_lesen("BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nUID:holiday-series\n" +
                      body + "\nEND:VEVENT\nEND:VCALENDAR", "holidays.ics", "school-source")
    return data["termine"]


@pytest.mark.parametrize("enabled", [False, None, 1, "true", {}, []])
def test_stays_silent_without_strict_opt_in(enabled):
    assert not notices(scan(book([event()], [native()], enabled)))


@pytest.mark.parametrize("background", [False, True])
@pytest.mark.parametrize("kind", ["import", "native"])
def test_one_receipt_survives_repeat_day_reimport_correction_and_long_restart(background, kind):
    data = book([event()] if kind == "import" else [], [native()] if kind == "native" else [])
    before = copy.deepcopy(data)
    first = scan(data, background=background)
    assert len(notices(first)) == 1 and notices(first)[0]["schulferienEinmal"]
    key = notices(first)[0]["id"]
    assert key.startswith("school-holiday-once:")
    assert data == before
    for now in [datetime(2026, 7, 30, 8, 1), datetime(2026, 7, 31, 8), datetime(2026, 8, 28, 8)]:
        again = scan(data, now, first["zustand"], background)
        assert not notices(again) and key in again["zustand"]["gemeldet"]
    corrected = copy.deepcopy(data)
    row = corrected["termine"][0] if kind == "import" else corrected["feiertage"][0]
    row.update(id="new-local-id", titel="Translation", name="Translation")
    row["datum" if kind == "import" else "von"] = "2026-08-28"
    again = scan(corrected, datetime(2026, 8, 28, 8), first["zustand"], background)
    assert not notices(again) and key in again["zustand"]["gemeldet"]
    assert len(notices(scan(corrected, datetime(2026, 8, 28, 8), background=background))) == 1


@pytest.mark.parametrize("background", [False, True])
def test_real_ics_multiday_keeps_private_alarms(background):
    text = (ROOT / "pruefungen/fixtures/openholidays-schulferien-bw-2026.ics").read_text()
    rows = m.ics_lesen(text, "calendar.ics", "school-source")["termine"]
    row = next(t for t in rows if t["datum"] == "2026-07-30")
    private = dict(row, id="private", icsQuelleId="personal-calendar")
    result = scan(book([row, private]), background=background)
    assert len(notices(result)) == 2
    assert sum(bool(t.get("schulferienEinmal")) for t in notices(result)) == 1
    assert any("private" in t["id"] for t in notices(result))


def test_daily_rows_require_explicit_shared_period_and_conflicts_stay_silent():
    rows = [event(id=f"day-{n}", uid=f"day-{n}", datum=f"2026-07-{n}", endDatum=f"2026-07-{n}")
            for n in (30, 31)]
    assert not notices(scan(book(rows)))
    for row in rows:
        row["schulferienPeriode"] = {"id": "joint-period", "von": "2026-07-30", "bis": "2026-07-31"}
    assert len(notices(scan(book(rows)))) == 1
    rows[-1]["schulferienPeriode"]["bis"] = "2026-08-01"
    assert not notices(scan(book(rows)))
    rows[-1]["schulferienPeriode"]["bis"] = "bad-date"
    assert not notices(scan(book(rows)))


@pytest.mark.parametrize("change", [{"icsQuelleId": "different"}, {"icsQuelleId": None, "syncKalenderUid": "school-source"}])
def test_sources_and_source_fields_are_separate(change):
    a, b = event(), event(id="second", **change)
    data = book([a, b])
    data["einstellungen"]["erinnerung"]["schulferienQuellen"].append(m.schulferien_quelle(b))
    result = scan(data)
    assert len(notices(result)) == 2
    assert len({n["id"] for n in notices(result)}) == 2


@pytest.mark.parametrize("invalid", [7, {}, [], "", "bad\nuid", "bad\ud800uid"])
def test_bad_uid_never_becomes_period_identity(invalid):
    assert not notices(scan(book([event(uid=invalid)])))
    if invalid != "":
        assert not notices(scan(book([event(icsSerienUid=invalid, uid="valid")])))


def test_uid_normalization_marker_and_cancelled_rows_are_silent():
    for row in [event(schulferienUidUngueltig=True), event(icsStatus="CANCELLED"),
                event(icsRoundtrip=["STATUS:CANCELLED"])]:
        assert not notices(scan(book([row])))


@pytest.mark.parametrize("background", [False, True])
def test_annual_series_and_original_detached_identity(background):
    rows = imported("DTSTART;VALUE=DATE:20260730\nDTEND;VALUE=DATE:20260803\nRRULE:FREQ=YEARLY;COUNT=3")
    data = book(rows)
    first = scan(data, background=background)
    assert len(notices(first)) == 1
    second = scan(data, datetime(2027, 7, 30, 8), first["zustand"], background)
    assert len(notices(second)) == 1
    assert notices(first)[0]["id"] != notices(second)[0]["id"]
    detached = imported("RECURRENCE-ID;VALUE=DATE:20260730\nDTSTART;VALUE=DATE:20260810\nDTEND;VALUE=DATE:20260814")
    moved = book(rows + detached)
    assert not notices(scan(moved, background=background))
    assert not notices(scan(moved, datetime(2026, 8, 10, 8), first["zustand"], background))
    fresh = scan(moved, datetime(2026, 8, 10, 8), background=background)
    assert len(notices(fresh)) == 1 and notices(fresh)[0]["id"] == notices(first)[0]["id"]


@pytest.mark.parametrize("zone,utc_hour", [("Europe/Berlin", 6), ("America/New_York", 12), ("Asia/Tokyo", 23)])
def test_all_day_uses_organizer_zone_without_changing_key(monkeypatch, zone, utc_hour):
    data = book([event()])
    expected = notices(scan(data))[0]["id"]
    monkeypatch.setitem(m._REGIONAL, "timeZone", zone)
    stamp = datetime(2026, 7, 29 if zone == "Asia/Tokyo" else 30, utc_hour, tzinfo=timezone.utc)
    result = scan(data, stamp)
    assert len(notices(result)) == 1 and notices(result)[0]["id"] == expected


@pytest.mark.parametrize("background", [False, True])
def test_privacy_and_wakeup(background):
    data = book([event()])
    selected = m.erinnerungsdaten_auswaehlen(data)
    assert selected["termine"] == []
    assert "school-source" not in json.dumps(selected)
    assert "period-uid" not in json.dumps(selected)
    target = m.erinnerungsdaten_auswaehlen(data) if background else data
    assert m.naechster_weckzeitpunkt(target, datetime(2026, 7, 29), vorlauf=15) == datetime(2026, 7, 30, 7, 45)
    data["termine"][0]["vertraulich"] = True
    assert not notices(scan(data, background=True))
    data["einstellungen"]["sicherheit"]["vertraulicheErinnerungen"] = True
    assert len(notices(scan(data, background=True))) == 1


def test_native_region_filter_and_correction_before_delivery():
    data = book(holidays=[native()])
    assert len(notices(scan(data))) == 1
    data["einstellungen"]["ort"]["region"] = "DE-SN"
    assert not notices(scan(data))
    data["einstellungen"]["ort"]["alleRegionen"] = True
    assert len(notices(scan(data))) == 1
    data["einstellungen"]["ort"]["land"] = "AT"
    assert not notices(scan(data))


def test_native_country_parent_relation_is_directional():
    data = book(holidays=[native(country="IT", regions=["IT-TO"])])
    data["einstellungen"]["ort"].update(land="IT", region="IT-TO-FI")
    assert len(notices(scan(data))) == 1
    data["feiertage"][0]["regions"] = ["IT-TO-FI"]
    data["einstellungen"]["ort"]["region"] = "IT-TO"
    assert not notices(scan(data))


def test_native_conflicting_identity_not_resolved_by_order_or_title():
    a, b = native(), native(name="Translated", bis="2026-09-13")
    assert not notices(scan(book(holidays=[a, b])))
    assert not notices(scan(book(holidays=[b, a])))


@pytest.mark.parametrize("body", ["DTSTART;VALUE=DATE:broken", "DTSTART:20260730T000000Z",
                                  "DTSTART;VALUE=DATE:20260230"])
def test_invalid_or_timed_rfc_data_does_not_authorize_group(body):
    row = event(endDatum="2026-07-30", icsRoundtrip=[body],
                schulferienPeriode={"id": "period", "von": "2026-07-30", "bis": "2026-08-03"})
    assert not notices(scan(book([row])))


def test_raw_private_flag_and_invalid_native_origin_never_leak_to_once():
    assert not notices(scan(book([event(icsRoundtrip=["CLASS:PRIVATE"])]), background=True))
    for changed in [{"sourceRecordId": "orphan"}, {"sourceId": 7}, {"schulferienHerkunftUngueltig": True}]:
        assert not notices(scan(book(holidays=[native(**changed)])))


def test_next_series_wake_skips_elapsed_today():
    data = book(imported("DTSTART;VALUE=DATE:20260730\nDTEND;VALUE=DATE:20260803\nRRULE:FREQ=YEARLY;COUNT=3"))
    assert m.naechster_weckzeitpunkt(data, datetime(2026, 7, 30, 9), vorlauf=0) == datetime(2027, 7, 30, 8)


def test_openholidays_period_id_survives_parser_and_fetch():
    row = {"id": "trusted-provider-record", "startDate": "2026-07-30", "endDate": "2026-09-12",
           "name": [{"language": "DE", "text": "Sommerferien"}], "type": "School",
           "temporalScope": "FullDay", "nationwide": False, "subdivisions": [{"code": "DE-BW"}]}
    parsed = m._openholidays_auswerten(json.dumps([row]), "school-holiday")
    assert parsed[0]["ferienPeriodenId"] == row["id"]
    fetched = m.feiertage_abrufen("DE", "DE-BW", [2026], holer=lambda url: json.dumps([row]) if "SchoolHolidays" in url else "[]")
    assert fetched["feiertage"][0]["ferienPeriodenId"] == row["id"]
    row["endDate"] = "not-a-date"
    assert "ferienPeriodenId" not in m._openholidays_auswerten(json.dumps([row]), "school-holiday")[0]


def test_off_and_on_and_source_withdrawal_keep_receipt():
    data = book([event()])
    first = scan(data)
    data["einstellungen"]["erinnerung"]["schulferienEinmal"] = False
    off = scan(data, state=first["zustand"])
    assert not notices(off)
    data["einstellungen"]["erinnerung"]["schulferienEinmal"] = True
    assert not notices(scan(data, state=off["zustand"]))
    data["einstellungen"]["erinnerung"]["schulferienQuellen"] = []
    normal = scan(data)
    assert len(notices(normal)) == 1 and not notices(normal)[0].get("schulferienEinmal")


def configure_runtime(monkeypatch, tmp_path):
    path = tmp_path / "reminder-state.json"
    monkeypatch.setattr(m, "erinnerung_zustand_datei", lambda: str(path))
    monkeypatch.setattr(m, "wecker_notiz", lambda *a, **k: None)
    monkeypatch.setattr(m, "ton_abspielen", lambda **k: None)
    return path


def test_actual_file_persisted_before_notify_and_restart(monkeypatch, tmp_path):
    path = configure_runtime(monkeypatch, tmp_path)
    data = book([event()])
    delivered = []
    def show(*args):
        assert any(k.startswith(m.SCHULFERIEN_EINMAL_PREFIX) for k in json.loads(path.read_text())["gemeldet"])
        delivered.append(args)
        return "system"
    monkeypatch.setattr(m, "melden", show)
    assert m._erinnerungslauf_aus_daten(data, datetime(2026, 7, 30, 8), data["einstellungen"]["erinnerung"])["gemeldet"] == 1
    assert m._erinnerungslauf_aus_daten(data, datetime(2026, 7, 30, 8), data["einstellungen"]["erinnerung"])["gemeldet"] == 0
    assert len(delivered) == 1


@pytest.mark.parametrize("raw", ["{broken", "[]", '{"gemeldet":[]}', "{}"])
def test_corrupt_store_stays_untouched_and_blocks_once(monkeypatch, tmp_path, raw):
    path = configure_runtime(monkeypatch, tmp_path)
    path.write_text(raw)
    delivered = []
    monkeypatch.setattr(m, "melden", lambda *a: delivered.append(a) or "system")
    data = book([event()])
    result = m._erinnerungslauf_aus_daten(data, datetime(2026, 7, 30, 8), data["einstellungen"]["erinnerung"])
    assert not delivered and result["fehler"]
    assert path.read_text() == raw


def test_failed_reservation_does_not_notify_or_overwrite_uncertain_store(monkeypatch, tmp_path):
    configure_runtime(monkeypatch, tmp_path)
    data, delivered, saves = book([event()]), [], []
    monkeypatch.setattr(m, "erinnerung_zustand_schreiben", lambda state: saves.append(copy.deepcopy(state)) or False)
    monkeypatch.setattr(m, "melden", lambda *a: delivered.append(a) or "system")
    result = m._erinnerungslauf_aus_daten(data, datetime(2026, 7, 30, 8), data["einstellungen"]["erinnerung"])
    assert not delivered and result["fehler"]
    assert saves[-1].get("schulferienZustandFehler") is True


def test_crash_after_claim_never_replays(monkeypatch, tmp_path):
    configure_runtime(monkeypatch, tmp_path)
    data = book([event()])
    def crash(*args):
        raise RuntimeError("synthetic crash after durable claim")
    monkeypatch.setattr(m, "melden", crash)
    with pytest.raises(RuntimeError):
        m._erinnerungslauf_aus_daten(data, datetime(2026, 7, 30, 8), data["einstellungen"]["erinnerung"])
    monkeypatch.setattr(m, "melden", lambda *a: pytest.fail("must not replay claimed period"))
    assert m._erinnerungslauf_aus_daten(data, datetime(2026, 7, 30, 8), data["einstellungen"]["erinnerung"])["gemeldet"] == 0


def test_identity_framing_has_no_delimiter_collisions_and_handles_unicode():
    for parts in [["v1", "native", "å🙂", "DE", "", "a:b"], ["a", "bc"], ["ab", "c"]]:
        raw = b"".join(str(len(s.encode())).encode() + b":" + s.encode() for s in parts)
        assert m.schulferien_einmal_id(parts) == "school-holiday-once:" + hashlib.sha256(raw).hexdigest()
    assert m.schulferien_einmal_id(["a", "bc"]) != m.schulferien_einmal_id(["ab", "c"])


def test_invalid_normalized_native_bounds_poison_known_identity():
    good = native()
    bad = native(schulferienZeitraumUngueltig=True)
    for rows in ([good, bad], [bad, good]):
        assert not notices(scan(book(holidays=rows)))


def test_unbounded_weekly_series_uses_bounded_next_wake_search():
    data = book(imported("DTSTART;VALUE=DATE:20260730\nDTEND;VALUE=DATE:20260803\nRRULE:FREQ=WEEKLY"))
    errors = []
    assert m.naechster_weckzeitpunkt(data, datetime(2026, 7, 29), vorlauf=0, fehler=errors) == datetime(2026, 7, 30, 8)
    assert not errors


@pytest.mark.parametrize("privacy", ["class", "flag", "excluded"])
def test_hidden_detached_instance_still_withdraws_original_period(privacy):
    rows = imported("DTSTART;VALUE=DATE:20260730\nDTEND;VALUE=DATE:20260803\nRRULE:FREQ=YEARLY;COUNT=3")
    detached = imported("RECURRENCE-ID;VALUE=DATE:20260730\nDTSTART;VALUE=DATE:20260810\nDTEND;VALUE=DATE:20260814\nSUMMARY:PRIVATE-TITLE")
    if privacy == "class":
        detached[0]["icsRoundtrip"].append("CLASS:PRIVATE")
    elif privacy == "flag":
        detached[0]["vertraulich"] = True
    else:
        detached[0]["syncKalenderUid"] = "excluded-calendar"
    data = book(rows + detached)
    data["einstellungen"]["adressen"] = {"gruppenAusschluss": {"enabled": True,
        "notifications": {"scope": "appointments", "calendars": ["excluded-calendar"]}}}
    projected = m.erinnerungsdaten_auswaehlen(data)
    assert "PRIVATE-TITLE" not in json.dumps(projected)
    assert not notices(scan(projected))
    assert not notices(scan(projected, datetime(2026, 8, 10, 8)))
    assert len(notices(scan(projected, datetime(2027, 7, 30, 8)))) == 1


@pytest.mark.parametrize("privacy", ["class", "flag", "excluded"])
def test_hidden_future_range_keeps_public_past_without_disclosing_future(privacy):
    rows = imported("DTSTART;VALUE=DATE:20260730\nDTEND;VALUE=DATE:20260803\nRRULE:FREQ=YEARLY;COUNT=3")
    detached = imported("RECURRENCE-ID;VALUE=DATE;RANGE=THISANDFUTURE:20270730\nDTSTART;VALUE=DATE:20270810\nDTEND;VALUE=DATE:20270814\nSUMMARY:PRIVATE-RANGE-TITLE")
    if privacy == "class":
        detached[0]["icsRoundtrip"].append("CLASS:PRIVATE")
    elif privacy == "flag":
        detached[0]["vertraulich"] = True
    else:
        detached[0]["syncKalenderUid"] = "excluded-calendar"
    # Also exercise a saved/imported master that already embeds its override.
    data = book(m._ics_serien_abstimmen(rows + detached))
    data["einstellungen"]["adressen"] = {"gruppenAusschluss": {"enabled": True,
        "notifications": {"scope": "appointments", "calendars": ["excluded-calendar"]}}}
    projected = m.erinnerungsdaten_auswaehlen(data)
    assert "PRIVATE-RANGE-TITLE" not in json.dumps(projected)
    assert len(notices(scan(projected))) == 1
    assert not notices(scan(projected, datetime(2027, 7, 30, 8)))
    assert not notices(scan(projected, datetime(2027, 8, 10, 8)))
    assert not notices(scan(projected, datetime(2028, 8, 10, 8)))
