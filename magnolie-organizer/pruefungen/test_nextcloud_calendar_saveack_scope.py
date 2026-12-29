"""Refs #441: unselected calendar collections in address-book-only SaveACK."""
import copy
import json
import pathlib
import threading

import pytest

from test_nextcloud import m

TX = "b" * 64


def book(field, rows, deleted):
    data = dict(termine=[], aufgaben=[], kontakte=[], jahrestage=[],
                geloescht=dict(termine=[], aufgaben=[], kontakte=[]))
    data[field] = copy.deepcopy(rows)
    data["geloescht"][field] = copy.deepcopy(deleted)
    return data


@pytest.mark.parametrize("field", ["termine", "aufgaben"])
@pytest.mark.parametrize("case", ["unchanged", "edit", "delete", "reorder",
                                  "remote-edit", "remote-delete", "tombstones",
                                  "remote-tombstone", "unique-control"])
def test_addressbook_only_calendar_saveack(monkeypatch, tmp_path, field, case):
    a = dict(id="a", uid="shared", syncKalenderUid="calendar-a",
             titel="A", datum="2026-12-29", sync=True)
    b = dict(id="b", uid="shared", syncKalenderUid="calendar-b",
             titel="B", datum="2026-12-29", sync=True)
    alt, lokal, fern = [a,b], [a,b], [a,b]
    old_deleted, local_deleted, remote_deleted = [], [], []
    expected = True
    if case == "edit":
        lokal = [a, dict(b, titel="Local B edit")]
    elif case == "delete":
        lokal = [b]
    elif case == "reorder":
        lokal = [b,a]
    elif case in ("remote-edit", "remote-delete", "remote-tombstone", "unique-control"):
        # Unique IDs isolate remote-scope checking from identity collisions.
        b = dict(b, uid="unique-b")
        alt = lokal = fern = [a,b]
        if case == "remote-edit":
            fern = [dict(a, titel="Unexpected remote rewrite"), b]
            expected = False
        elif case == "remote-delete":
            fern = [b]
            expected = False
        elif case == "remote-tombstone":
            remote_deleted = [dict(uid="unexpected", syncKalenderUid="calendar-a", zeit=3)]
            expected = False
    elif case == "tombstones":
        alt = lokal = fern = []
        old_deleted = remote_deleted = [
            dict(uid="shared", syncKalenderUid="calendar-a", zeit=1),
            dict(uid="shared", syncKalenderUid="calendar-b", zeit=2)]
        local_deleted = copy.deepcopy(old_deleted)
    # For negative cases the persisted payload mirrors the unauthorized remote
    # change, not the current local collection. ACK must still fail closed.
    saved_rows = lokal if expected else fern
    saved_deleted = local_deleted if expected else remote_deleted

    monkeypatch.setattr(m, "daten_verzeichnis", lambda: str(tmp_path))
    path = tmp_path / "daten.json"
    monkeypatch.setattr(m, "daten_datei", lambda: str(path))
    result = book(field, fern, remote_deleted)
    result.update(letzterSync=100, letzteSyncs={},
                  syncMetadaten={"nextcloud": {"pendingCommitId": TX}},
                  syncAbgleichBasis=book(field, alt, old_deleted))
    m.sync_transaktion_schreiben(dict(id=TX, phase="complete", zwischenstand=result,
                                     kalender=[], adressbuch="addressbook-a"))
    journal = pathlib.Path(m.sync_transaktionsdatei(TX))
    before = journal.read_bytes()
    saved = book(field, saved_rows, saved_deleted)
    saved.update(letzterSync=100, letzteSyncs={},
                 syncMetadaten=copy.deepcopy(result["syncMetadaten"]),
                 syncAbgleichNachweis=dict(book(field, lokal, local_deleted), transactionId=TX))
    m.atomar_text_schreiben(str(path), json.dumps(saved))
    saved_before = path.read_bytes()

    class Probe:
        _daten_sperre = threading.RLock()
        _gesperrt = False
        _kennwort = ""
        def antwort(self, callback, value):
            self.response = callback, value

    probe = Probe()
    actual = m.Fenster._sync_bestaetigen(probe, TX, "synthetic-calendar-saveack")
    assert path.read_bytes() == saved_before
    assert probe.response == ("App.syncBestaetigt", {"transactionId": TX,
        "ok": actual, "requestId": "synthetic-calendar-saveack"})
    if actual:
        assert not journal.exists()
    else:
        assert journal.read_bytes() == before
    assert actual is expected, f"{field}/{case}: ACK={actual}, expected={expected}"
