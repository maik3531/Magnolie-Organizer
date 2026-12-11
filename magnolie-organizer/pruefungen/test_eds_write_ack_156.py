"""Run the real calendar sync and wrappers with only a synthetic ECal backend."""
import pytest
from types import SimpleNamespace
from test_eds_calendar_dedup import m, Registry, Probe

@pytest.mark.parametrize("operation", ["create", "modify", "delete", "anniversary"])
@pytest.mark.parametrize("ack", [True, False])
def test_integrated_eds_write_ack(monkeypatch, operation, ack):
    now = 1_800_000_000_000
    cursor = 100
    calls = []
    class Client:
        def is_readonly(self): return False
        def create_object_sync(self, *args):
            calls.append("create")
            return ack, "server-uid" if ack else ""
        def modify_object_sync(self, *args):
            calls.append("modify")
            return ack
        def remove_object_sync(self, *args):
            calls.append("delete")
            return ack
    client = Client()
    remote = {"uid": "meeting", "datum": "2026-09-01", "zeit": "10:00",
              "titel": "Remote", "geaendert": 100}
    # The remote provider fixture must not inherit the runner wall clock.
    # Both iCalendar stamps are older than the expired deletion marker.
    wire = "\r\n".join(("BEGIN:VEVENT", "UID:meeting",
        "DTSTAMP:20260901T080000Z", "LAST-MODIFIED:20260901T080000Z",
        "DTSTART:20260901T100000", "DTEND:20260901T103000",
        "SUMMARY:Remote", "END:VEVENT", ""))
    remote_time = m.ics_lesen(wire)["termine"][0]["geaendert"]
    assert remote_time == 1788249600000
    local, tombstones, anniversaries = [], [], []
    if operation == "create":
        local = [dict(remote, uid="new-local", sync=False,
                      syncKalenderUid="google-calendar", geaendert=now-1000)]
    elif operation == "modify":
        local = [dict(remote, titel="Local", geaendert=remote_time+100000,
                      sync=True, syncKalenderUid="google-calendar")]
    elif operation == "delete":
        # An expired grace-period marker still has to survive a failed delete.
        tombstones = [{"uid": "meeting", "zeit": now-m.GRABSTEIN_SCHONFRIST_MS-1000,
                       "syncKalenderUid": "google-calendar"}]
        assert tombstones[0]["zeit"] >= remote_time
    else:
        anniversaries = [{"uid": "birthday-local", "name": "Alex",
                          "datum": "--05-17", "typ": "birthday"}]
    monkeypatch.setattr(m, "jetzt_ms", lambda: now)
    monkeypatch.setattr(m, "eds_laden", lambda: True)
    monkeypatch.setattr(m, "eds_registry", Registry)
    monkeypatch.setattr(m, "eds_kalender_client", lambda *_: client)
    monkeypatch.setattr(m, "eds_events_lesen", lambda _: [wire] if operation in ("modify", "delete") else [])
    monkeypatch.setattr(m, "_icomp_aus_text", lambda text: text)
    monkeypatch.setitem(m._EDS, "ECal", SimpleNamespace(
        OperationFlags=SimpleNamespace(NONE=0), ObjModType=SimpleNamespace(ALL=0)))
    # This fixture does not test the independent birthday-duplicate cleanup.
    monkeypatch.setattr(m, "eds_geburtstagsdubletten_bereinigen",
                        lambda *_: {"removed": 0, "recovered": 0})
    probe = Probe()
    m.Fenster._sync_ausfuehren(probe, {
        "wahl": {"kalenderUid": "google-calendar", "kalenderUids": ["google-calendar"]},
        "daten": {"termine": local, "kontakte": [], "jahrestage": anniversaries,
                  "geloescht": {"termine": tombstones, "kontakte": []},
                  "letzterSync": cursor, "letzteSyncs": {"kalender": {"google-calendar": cursor}}}})
    result = probe.nutzlast
    assert calls == ["create" if operation == "anniversary" else operation]
    assert result["ok"] is ack
    assert result["letzterSync"] == (now if ack else cursor)
    if operation != "anniversary":
        assert result["letzteSyncs"]["kalender"]["google-calendar"] == (now if ack else cursor)
    if operation == "create":
        assert result["termine"][0]["uid"] == ("server-uid" if ack else "new-local")
        assert result["termine"][0]["sync"] is ack
    elif operation == "modify":
        assert result["termine"][0]["titel"] == "Local"
        assert result["termine"][0]["sync"] is ack
    elif operation == "delete":
        assert result["geloescht"]["termine"] == ([] if ack else tombstones)
    else:
        item = result["jahrestage"][0]
        assert item["uid"] == ("server-uid" if ack else "birthday-local")
        assert bool(item.get("syncQuellen")) is ack
