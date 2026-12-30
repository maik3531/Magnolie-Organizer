"""#441: parsed anniversaries require an unambiguous legacy contact binding."""
import copy

import pytest

from test_dav_birthday_cleanup import COLLECTION, SOURCE, fixture, m
from test_nextcloud import SyncDav, empty_data, event_ics, m as native, nc, run_sync, task_ics


def blocked(run, error=m.NextcloudError):
    with pytest.raises(error) as failed:
        run()
    assert failed.value.code == "calendar_anniversaries_unsupported"


def typed(marker):
    return event_ics(uid="ann", rrule="RRULE:FREQ=YEARLY\r\n" + marker + "\r\n")


@pytest.mark.parametrize("marker", [
    "X-MAGNOLIE-TYP:Geburtstag", "X-MAGNOLIE-TYP:Custom",
    "X-MAGNOLIE-TYPE-ID:birthday", "x-magnolie-type-id:wedding-\r\n anniversary",
])
def test_second_calendar_blocks_before_first_upload(monkeypatch, marker):
    text = typed(marker)
    assert len(native.ics_lesen(text)["jahrestage"]) == 1

    class Multiple(SyncDav):
        def collections(self, kind):
            return [dict(uid=nc.source_id(kind, url), href=url, name=url, supportsVtodo=False)
                    for url in ("https://cloud.example/a/", "https://cloud.example/b/")]

        def report(self, href, kind):
            return [] if href.endswith("/a/") else [dict(href=href + "ann.ics", etag='"1"', data=text)]

    dav = Multiple({})
    ids = [row["uid"] for row in dav.collections("calendar")]
    data = empty_data()
    data["termine"] = [dict(uid="pending", titel="Pending", datum="2026-11-08", zeit="09:00",
                            geaendert=2, syncKalenderUid=ids[0])]
    data["syncMetadaten"]["nextcloud"]["kalender"][ids[0]] = dict(initialisiert=True, letzterSync=1)
    before = copy.deepcopy(data)
    blocked(lambda: run_sync(monkeypatch, dav, data, calendar_ids=ids), nc.NextcloudError)
    assert data == before and not dav.puts and not dav.deletes


@pytest.mark.parametrize("source_field", ["syncKalenderUid", "icsQuelleId"])
@pytest.mark.parametrize("remove", ["X-MAGNOLIE-TYP:Geburtstag", "X-MAGNOLIE-TYPE-ID:birthday"])
def test_single_legacy_contact_and_moved_href(monkeypatch, tmp_path, source_field, remove):
    remote, writes, state, run, _, archive = fixture(monkeypatch, tmp_path)
    del remote["copy"]
    state["jahrestage"].pop()
    state["jahrestage"][0].pop(source_field)
    row = remote["original"]
    row["href"] = COLLECTION + "moved.ics"
    row["data"] = row["data"].replace(remove + "\r\n", "")
    assert len(m.ics_lesen(row["data"])["jahrestage"]) == 1
    assert run()["ok"] and not writes and not archive.exists()


@pytest.mark.parametrize("change", [
    dict(kontaktId=""), dict(kontaktId=" "), dict(typ="other"),
    dict(datum="1981-05-10"), dict(datum="--05-10"), dict(icsSerienUid="different"),
    dict(uid="different"), dict(icsQuelleId="other"), dict(syncKalenderUid="other"),
    dict(syncKalenderUid="other", icsQuelleId="other"),
])
def test_matching_href_and_name_never_repair_incomplete_claim(monkeypatch, tmp_path, change):
    remote, writes, state, run, _, archive = fixture(monkeypatch, tmp_path)
    state["jahrestage"][1].update(change)
    blocked(run)
    assert len(remote) == 2 and not writes and not archive.exists()


@pytest.mark.parametrize("collision", [
    "contact", "date", "type", "invalid", "remote", "href", "duplicate-uid",
    "event", "task", "mixed", "local-event", "local-tombstone",
])
def test_collision_blocks_even_with_one_valid_claim(monkeypatch, tmp_path, collision):
    remote, writes, state, run, _, archive = fixture(monkeypatch, tmp_path)
    row = remote["copy"]
    changes = {"contact": dict(kontaktId="second"), "date": dict(datum="1981-05-10"),
               "type": dict(typ="other"), "invalid": dict(kontaktId="")}
    if collision in changes:
        state["jahrestage"].append(dict(state["jahrestage"][1], **changes[collision]))
    elif collision == "href":
        row["href"] = remote["original"]["href"]
    elif collision == "duplicate-uid":
        row["data"] = row["data"].replace("UID:copy\r\n", "UID:copy\r\nUID:other\r\n", 1)
    elif collision == "mixed":
        row["data"] = row["data"].replace("END:VCALENDAR", "BEGIN:VTODO\r\nUID:task\r\n"
                                           "SUMMARY:Task\r\nEND:VTODO\r\nEND:VCALENDAR")
    elif collision.startswith("local-"):
        target = state if collision == "local-event" else state.setdefault("geloescht", {})
        target["termine"] = [dict(uid="copy", syncKalenderUid=SOURCE)]
    else:
        text = {"remote": row["data"], "event": event_ics("copy"), "task": task_ics("copy")}[collision]
        remote["extra"] = dict(row, href=COLLECTION + "extra.ics", data=text)
    blocked(run)
    assert not writes and not archive.exists()


@pytest.mark.parametrize("marker", [
    "X-MAGNOLIE-JAHRESTAG-TYP:birthday", "X-NEXTCLOUD-BC-FIELD-TYPE:BDAY",
    "X-MAGNOLIE-TYP:Other", "X-MAGNOLIE-DATE:1981-05-10",
])
def test_legacy_binding_does_not_authorize_other_markers(monkeypatch, tmp_path, marker):
    remote, writes, _, run, _, archive = fixture(monkeypatch, tmp_path)
    row = remote["copy"]
    row["data"] = row["data"].replace("CREATED:", marker + "\r\nCREATED:")
    assert len(m.ics_lesen(row["data"])["jahrestage"]) == 1
    blocked(run)
    assert not writes and not archive.exists()


@pytest.mark.parametrize("report_number", [2, 3, 4, 6])
def test_new_anniversary_during_cleanup_or_final_report(monkeypatch, tmp_path, report_number):
    remote, writes, state, run, dav, archive = fixture(monkeypatch, tmp_path)
    original = dav.report
    calls = []

    def changed(href, kind):
        rows = original(href, kind)
        calls.append(href)
        if len(calls) == report_number:
            rows.append(dict(href=COLLECTION + "late.ics", etag='"late"',
                             data=typed("X-MAGNOLIE-TYP:birthday")))
        return rows

    dav.report = changed
    blocked(run)
    assert len(calls) == report_number
    assert len(writes) == (1 if report_number >= 4 else 0)
    assert state["jahrestage"][1]["uid"] == "copy"
    if writes:
        assert archive.exists() and run()["ok"] and len(writes) == 1
        assert state["jahrestage"][1]["uid"] == "original"


def test_task_report_cannot_introduce_silent_anniversary(monkeypatch, tmp_path):
    monkeypatch.setattr(native, "daten_verzeichnis", lambda: str(tmp_path))
    class Late(SyncDav):
        calls = 0

        def report(self, href, kind):
            self.calls += 1
            return [] if self.calls == 1 else [dict(href=href + "late.ics", etag='"late"',
                                                   data=typed("X-MAGNOLIE-TYPE-ID:birthday"))]

    dav = Late({})
    data = empty_data()
    uid = dav.collections("calendar")[0]["uid"]
    data["syncMetadaten"]["nextcloud"]["kalender"][uid] = dict(initialisiert=True, letzterSync=1)
    before = copy.deepcopy(data)
    blocked(lambda: run_sync(monkeypatch, dav, data), nc.NextcloudError)
    assert dav.calls == 2 and data == before and not dav.puts and not dav.deletes
