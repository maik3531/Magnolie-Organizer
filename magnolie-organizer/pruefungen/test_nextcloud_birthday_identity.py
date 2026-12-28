"""#441: a contact elsewhere is not proof of a remote birthday's identity.

These are strict acceptance tests for the real ICS parser, DAV orchestration and
cleanup. Transport, credential access, UI/snapshot callbacks, storage paths and
the encryption key are synthetic. Durable book SaveACK is outside this scope.
Known identity gaps must fail here; they are not converted into expected successes.
"""
import copy
import json

import pytest

from test_calendar_birthday_dedup import event
from test_nextcloud import SyncDav, SyncProbe, empty_data, event_ics, m, nc, task_ics


def _source(name="calendar"):
    href = "https://identity.example.test/" + name + "/"
    return dict(uid=nc.source_id("calendar", href), href=href, name=name,
                art="calendar", supportsVtodo=True)


def _calendar(*components):
    return "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n" + "".join(components) + "END:VCALENDAR\r\n"


def _component(text, kind):
    start = text.index("BEGIN:" + kind)
    end = text.index("END:" + kind, start) + len("END:" + kind)
    return text[start:end] + "\r\n"


def _resource(source, uid="birthday", *, filename=None, text=None):
    return dict(href=source["href"] + (filename or uid) + ".ics",
                etag='"' + (filename or uid) + '-1"',
                data=text if text is not None else _calendar(event(uid)))


def _bound(source, uid="birthday", *, contact="contact-a", date="1980-05-10"):
    resource = _resource(source, uid)
    return dict(id="local-" + uid + "-" + contact, uid=uid, icsSerienUid=uid,
                kontaktId=contact, name="Synthetic Person", datum=date, typ="birthday",
                syncKalenderUid=source["uid"], icsQuelleId=source["uid"],
                davHref=resource["href"], davEtag=resource["etag"],
                notiz="Keep the local personal note",
                syncQuellen={source["uid"]: dict(id=resource["href"], etag=resource["etag"])})


class _IdentityDav(SyncDav):
    def __init__(self, sources, resources):
        super().__init__({"calendar": [], "addressbook": []})
        self.sources = sources
        self.by_collection = copy.deepcopy(resources)
        self.reports = []

    def collections(self, kind):
        assert kind == "calendar"
        return copy.deepcopy(self.sources)

    def report(self, href, kind):
        assert kind == "calendar" and href in self.by_collection
        self.reports.append(href)
        return copy.deepcopy(self.by_collection[href])

    def delete(self, href, etag):
        for resources in self.by_collection.values():
            for resource in list(resources):
                if resource["href"] == href:
                    assert resource["etag"] == etag
                    resources.remove(resource)
                    return super().delete(href, etag)
        raise AssertionError("DELETE of an unknown synthetic resource")


class _Harness:
    def __init__(self, monkeypatch, tmp_path, sources, resources, items, *, initial=False):
        self.sources = sources
        self.dav = _IdentityDav(sources, resources)
        self.storage = tmp_path
        self.probe = SyncProbe()
        self.data = empty_data()
        self.data.update(jahrestage=copy.deepcopy(items), syncEpoch="identity-test-epoch")
        # Every contact reference has an actual local owner; an orphaned ID is
        # not allowed to become a different explanation for these test failures.
        contacts = {}
        for item in items:
            contacts.setdefault(item["kontaktId"], dict(
                id=item["kontaktId"], uid="card-" + item["kontaktId"],
                vorname="Synthetic", nachname="Person", geburtstag=item["datum"]))
        self.data["kontakte"] = list(contacts.values())
        if not initial:
            for source in sources:
                self.data["syncMetadaten"]["nextcloud"]["kalender"][source["uid"]] = dict(
                    initialisiert=True, letzterSync=1, etags={})
                self.data["letzteSyncs"]["kalender"][source["uid"]] = 1
        monkeypatch.setattr(m, "NextcloudDav", lambda _client: self.dav)
        monkeypatch.setattr(m, "configured_client", lambda _store, **kwargs: object())
        monkeypatch.setattr(m, "nextcloud_speicher", lambda: object())
        monkeypatch.setattr(m, "daten_verzeichnis", lambda: str(tmp_path))
        monkeypatch.setattr(m, "_sync_transaktionsschluessel", lambda: bytes([41]) * 32)

    def run(self):
        self.probe = SyncProbe()
        return m.Fenster._nextcloud_sync_ausfuehren(
            self.probe, {"daten": self.data}, [source["uid"] for source in self.sources], "")


def _assert_blocked(harness, *, duplicate_uid=False):
    before = copy.deepcopy(harness.data)
    remote_before = copy.deepcopy(harness.dav.by_collection)
    result, error = None, None
    try:
        result = harness.run()
    except nc.NextcloudError as caught:
        error = caught.code
    except (RuntimeError, ValueError) as caught:
        # A shared UID validator may reject an ambiguous REPORT before the
        # anniversary guard. Accept only these specific identity errors, not
        # arbitrary crashes, transport errors or failed fixture assertions.
        if not duplicate_uid or str(caught) not in {
                m._("The Nextcloud calendar contains missing or duplicate UIDs."),
                "ambiguous calendar resource UID"}:
            raise
        error = "calendar_uid_ambiguous"
    observed = dict(error=error, success_callback=harness.probe.payload is not None,
                    ok=(result or {}).get("ok"),
                    puts=[item[0] for item in harness.dav.puts],
                    deletes=[item[0] for item in harness.dav.deletes],
                    input_changed=harness.data != before,
                    remote_changed=harness.dav.by_collection != remote_before,
                    recovery_files=sorted(path.name for path in harness.storage.rglob("*")
                                          if path.is_file()),
                    returned_birthdays=[dict(uid=item.get("uid"), kontaktId=item.get("kontaktId"))
                                        for item in (result or {}).get("jahrestage", [])],
                    returned_calendar_state=(result or {}).get("syncMetadaten", {}).get(
                        "nextcloud", {}).get("kalender", {}))
    accepted_errors = {"calendar_anniversaries_unsupported"}
    if duplicate_uid:
        accepted_errors.add("calendar_uid_ambiguous")
    assert (error in accepted_errors
            and harness.probe.payload is None and result is None
            and not harness.dav.puts and not harness.dav.deletes
            and harness.data == before and harness.dav.by_collection == remote_before), json.dumps(
                observed, ensure_ascii=False, sort_keys=True, indent=2)
    # A rejected identity must not create a durable cleanup plan. Harmless
    # lock files or diagnostic logs are not provider mutations.
    assert not list(harness.storage.rglob("calendar-cleanup-*.aes"))


@pytest.mark.parametrize("initial", [True, False], ids=["first-import", "initialized"])
@pytest.mark.parametrize("mismatch", [
    "unrelated-contact", "same-name-and-date", "other-calendar", "href-with-different-uid",
    "uid-shaped-href-only", "wrong-day", "wrong-known-year", "conflicting-owners",
])
def test_legacy_birthday_requires_its_own_unambiguous_contact_identity(
        monkeypatch, tmp_path, mismatch, initial):
    source = _source()
    resource = _resource(source)
    parsed = m.ics_lesen(resource["data"])
    assert not parsed["termine"] and len(parsed["jahrestage"]) == 1
    assert {key: parsed["jahrestage"][0][key] for key in ("uid", "typ", "datum")} == dict(
        uid="birthday", typ="birthday", datum="1980-05-10")
    item = _bound(source)
    items = [item]
    if mismatch in {"unrelated-contact", "same-name-and-date"}:
        items = [_bound(source, "different-birthday", contact="different-contact")]
        if mismatch == "unrelated-contact":
            items[0].update(name="An unrelated person", datum="1991-06-11")
    elif mismatch == "other-calendar":
        items = [_bound(_source("other-calendar"))]
    elif mismatch in {"href-with-different-uid", "uid-shaped-href-only"}:
        item.pop("syncKalenderUid")
        item.pop("icsQuelleId")
        # A resource reference must not hide a contradictory logical UID.
        # This does not forbid a future migration using a matching href AND
        # matching UID with a complete, unambiguous source snapshot.
        item.update(uid="different-birthday", icsSerienUid="different-birthday")
        if mismatch == "uid-shaped-href-only":
            item["syncQuellen"][source["uid"]]["id"] = "birthday"
            item.pop("davHref")
            item.pop("davEtag")
    elif mismatch == "wrong-day":
        item["datum"] = "1980-05-11"
    elif mismatch == "wrong-known-year":
        item["datum"] = "1990-05-10"
    elif mismatch == "conflicting-owners":
        items.append(_bound(source, contact="contact-b"))
    harness = _Harness(monkeypatch, tmp_path, [source], {source["href"]: [resource]},
                       items, initial=initial)
    _assert_blocked(harness)


def test_same_birthday_uid_in_two_resources_is_not_unambiguous_identity(monkeypatch, tmp_path):
    source = _source()
    resources = [_resource(source, filename=name) for name in ("one", "two")]
    assert [m.ics_lesen(item["data"])["jahrestage"][0]["uid"] for item in resources] == [
        "birthday", "birthday"]
    harness = _Harness(monkeypatch, tmp_path, [source], {source["href"]: resources}, [_bound(source)])
    _assert_blocked(harness, duplicate_uid=True)


def test_bound_birthday_does_not_authorize_foreign_sibling_in_mixed_resource(monkeypatch, tmp_path):
    source = _source()
    raw = _calendar(event("birthday"), event("foreign"),
                    _component(event_ics(uid="appointment"), "VEVENT"),
                    _component(task_ics("task", "Preserve task"), "VTODO"))
    parsed = m.ics_lesen(raw)
    assert {item["uid"] for item in parsed["jahrestage"]} == {"birthday", "foreign"}
    assert len(parsed["termine"]) == len(parsed["aufgaben"]) == 1
    harness = _Harness(monkeypatch, tmp_path, [source],
                       {source["href"]: [_resource(source, text=raw)]}, [_bound(source)], initial=True)
    _assert_blocked(harness)


@pytest.mark.parametrize("pending", ["upload", "cleanup"])
def test_foreign_birthday_in_second_calendar_blocks_before_first_calendar_mutation(
        monkeypatch, tmp_path, pending):
    first, second = _source("first"), _source("second")
    resources = {first["href"]: [], second["href"]: [_resource(second, "foreign")]}
    items = [_bound(first)]
    if pending == "cleanup":
        items = [_bound(first, uid) for uid in ("original", "copy")]
        resources[first["href"]] = [_resource(first, "original"), _resource(
            first, "copy", text=_calendar(event("copy", created="20260101T000000Z")))]
    harness = _Harness(monkeypatch, tmp_path, [first, second], resources, items)
    if pending == "upload":
        harness.data["termine"] = [dict(uid="pending-upload", titel="Preserve pending upload",
            datum="2026-12-08", zeit="09:00", geaendert=2, syncKalenderUid=first["uid"])]
    _assert_blocked(harness)
    assert second["href"] in harness.dav.reports


@pytest.mark.parametrize("variant", ["exact", "moved-resource", "yearless-leap-day"])
def test_positive_bound_contact_birthday_survives_first_and_repeat_sync(monkeypatch, tmp_path, variant):
    source = _source()
    item = _bound(source)
    resource = _resource(source)
    if variant == "moved-resource":
        resource["href"] = source["href"] + "moved.ics"
        resource["etag"] = '"moved-2"'
    elif variant == "yearless-leap-day":
        item["datum"] = "--02-29"
        resource["data"] = _calendar(event("birthday", "20000229", "20000301",
                                           "X-MAGNOLIE-DATE:--02-29\r\n"))
    assert m.ics_lesen(resource["data"])["jahrestage"][0]["datum"] == item["datum"]
    harness = _Harness(monkeypatch, tmp_path, [source], {source["href"]: [resource]},
                       [item], initial=True)
    fields = ("uid", "icsSerienUid", "kontaktId", "typ", "datum", "name", "notiz",
              "syncKalenderUid", "icsQuelleId")
    identity = {key: item[key] for key in fields}
    for _ in range(2):
        result = harness.run()
        assert result["ok"] and harness.probe.payload == result
        assert len(result["jahrestage"]) == 1 and not result["termine"]
        assert {key: result["jahrestage"][0][key] for key in fields} == identity
        assert result["kontakte"] == harness.data["kontakte"]
        assert result["syncMetadaten"]["nextcloud"]["kalender"][source["uid"]]["initialisiert"]
        harness.data = copy.deepcopy(result)
    assert harness.dav.puts == harness.dav.deletes == []
    assert not list(tmp_path.rglob("calendar-cleanup-*.aes"))


def test_positive_ordinary_yearly_event_does_not_require_a_contact_identity(monkeypatch, tmp_path):
    source = _source()
    raw = event_ics(uid="ordinary-yearly", rrule="RRULE:FREQ=YEARLY\r\n")
    assert not m.ics_lesen(raw)["jahrestage"]
    harness = _Harness(monkeypatch, tmp_path, [source],
                       {source["href"]: [_resource(source, "ordinary-yearly", text=raw)]}, [], initial=True)
    for _ in range(2):
        result = harness.run()
        assert result["ok"] and harness.probe.payload == result
        assert [item["uid"] for item in result["termine"]] == ["ordinary-yearly"]
        assert result["jahrestage"] == result["kontakte"] == []
        harness.data = copy.deepcopy(result)
    assert harness.dav.puts == harness.dav.deletes == []


@pytest.mark.parametrize("variant", ["missing", "ambiguous", "wrong-contact-date", "contradictory-logical-uid"])
def test_identity_guard_requires_actual_local_contact_and_consistent_logical_ids(monkeypatch, tmp_path, variant):
    source = _source()
    item = _bound(source)
    harness = _Harness(monkeypatch, tmp_path, [source], {source["href"]: [_resource(source)]}, [item])
    if variant == "missing":
        harness.data["kontakte"] = []
    elif variant == "ambiguous":
        harness.data["kontakte"].append(copy.deepcopy(harness.data["kontakte"][0]))
    elif variant == "wrong-contact-date":
        harness.data["kontakte"][0]["geburtstag"] = "1990-05-10"
    else:
        harness.data["jahrestage"][0]["icsSerienUid"] = "foreign"
    _assert_blocked(harness)


def test_yearless_duplicate_uses_existing_exact_cleanup_proof(monkeypatch, tmp_path):
    source = _source()
    items = [_bound(source, uid, date="--05-10") for uid in ("correct", "old-copy")]
    resources = [_resource(source, "correct", text=_calendar(event(
        "correct", "20000510", "20000511", "X-MAGNOLIE-DATE:--05-10\r\n"))),
        _resource(source, "old-copy", text=_calendar(event("old-copy", "20260510", "20260511")))]
    harness = _Harness(monkeypatch, tmp_path, [source], {source["href"]: resources}, items)
    result = harness.run()
    assert result["ok"] and all(item["datum"] == "--05-10" for item in result["jahrestage"])
    assert [item["uid"] for item in result["jahrestage"]] == ["correct", "correct"]
    assert len(harness.dav.deletes) == 1

def test_duplicate_report_href_with_different_birthday_uids_is_blocked(monkeypatch, tmp_path):
    source = _source()
    resources = [_resource(source, uid) for uid in ("birthday", "other")]
    resources[1]["href"] = resources[0]["href"]
    harness = _Harness(monkeypatch, tmp_path, [source], {source["href"]: resources},
                       [_bound(source, uid) for uid in ("birthday", "other")])
    _assert_blocked(harness)


def test_other_generic_dav_source_cannot_authorize_contact_birthday(monkeypatch, tmp_path):
    source = _source()
    item = _bound(source)
    item["icsQuelleId"] = nc.source_id("calendar", "https://other.example.test/calendar/",
                                     account_type="generic-dav")
    harness = _Harness(monkeypatch, tmp_path, [source], {source["href"]: [_resource(source)]}, [item])
    _assert_blocked(harness)


def test_yearless_placeholder_without_exact_keeper_is_blocked(monkeypatch, tmp_path):
    source = _source()
    item = _bound(source, date="--05-10")
    harness = _Harness(monkeypatch, tmp_path, [source], {source["href"]: [_resource(source)]}, [item])
    _assert_blocked(harness)
