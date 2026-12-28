"""Refs #441: source-qualified anniversary SaveACK, real encrypted journal."""
import copy
import json
import pathlib
import threading

import pytest

from test_nextcloud import m

TX = "a" * 64


def annual(id, source="", uid="same", **fields):
    return dict(id=id, uid=uid, syncKalenderUid=source, name="Synthetic " + id,
                typ="wedding", datum="2000-12-25", notiz=id + " original", **fields)


def cases():
    a, b = annual("a", "calendar-a"), annual("b", "calendar-b")
    edited = dict(b, notiz="b local edit")
    yield "separate-calendars-unchanged", [a,b], [a,b], [a,b], [a,b], True, False
    yield "separate-calendars-late-edit", [a,b], [a,edited], [a,b], [a,edited], True, False
    yield "corrupted-earlier-frontend-output", [a,b], [a,edited], [a,b], [dict(a,notiz="b local edit")], False, False
    yield "delete-A-during-run", [a,b], [b], [a,b], [b], True, False
    yield "wrong-record-kept-after-delete-A", [a,b], [b], [a,b], [a], False, False
    yield "delete-B-during-run", [a,b], [a], [a,b], [a], True, False
    aa, bb = annual("a", icsQuelleId="import-a"), annual("b", icsQuelleId="import-b")
    be = dict(bb, notiz="local edit")
    yield "separate-file-origins", [aa,bb], [aa,be], [aa,bb], [aa,be], True, False
    aa, bb = annual("a", uid="b"), annual("b", uid="")
    yield "UID-and-ID-namespaces", [aa,bb], [aa,bb], [aa,bb], [aa,bb], True, False
    aa = annual("a", icsQuelleId="import-a")
    ae = dict(aa, notiz="local edit")
    remote = dict(aa, syncKalenderUid="calendar-a", sync=True,
                  syncQuellen={"calendar-a": {"id": "/created", "etag": '"created"'}})
    yield "first-binding", [aa], [ae], [remote], [dict(remote,notiz="local edit")], True, False
    bb = annual("b", "calendar-a")
    yield "ambiguous-same-source-rejected", [a,bb], [a,bb], [a,bb], [a], False, False
    yield "contact-only-unrelated-ambiguous-rows", [a,bb], [a,bb], [a,bb], [a,bb], True, True
    new = {"uid": "new-contact-birthday", "name": "Synthetic birthday", "datum": "--02-29", "typ": "birthday", "geaendert": 1}
    yield "contact-only-append-and-local-edit", [a,b], [a,edited], [a,b,new], [a,edited,new], True, True
    yield "contact-only-append-cannot-rewrite-existing", [a,b], [a,b], [dict(a,notiz="wrong"),b], [dict(a,notiz="wrong"),b], False, True
    yield "contact-only-cannot-append-bound-calendar-record", [a,b], [a,b], [a,b,dict(new,syncKalenderUid="calendar-c")], [a,b,dict(new,syncKalenderUid="calendar-c")], False, True
    yield "contact-only-wrong-collapsed-result", [a,b], [a,b], [a,b], [a], False, True
    yield "contact-only-local-delete-and-append", [a,b], [b], [a,b,new], [b,new], True, True
    a, b = annual("a", uid=""), annual("b", uid="")
    yield "ID-only-records", [a,b], [a,b], [a,b], [a,b], True, False
    a = annual("a", "calendar-a", uid="unique")
    yield "ordinary-unique-record", [a], [a], [a], [a], True, False


def collection(rows):
    return dict(termine=[], aufgaben=[], kontakte=[], jahrestage=rows,
                geloescht=dict(termine=[], aufgaben=[], kontakte=[]))


@pytest.mark.parametrize("basis,current,remote,saved,expected,contact_only",
                         [pytest.param(*c[1:], id=c[0]) for c in cases()])
def test_anniversary_saveack(monkeypatch, tmp_path, basis, current, remote, saved, expected, contact_only):
    monkeypatch.setattr(m, "daten_verzeichnis", lambda: str(tmp_path))
    path = tmp_path / "daten.json"
    monkeypatch.setattr(m, "daten_datei", lambda: str(path))
    result = collection(remote)
    result.update(letzterSync=100, letzteSyncs={}, syncMetadaten={"nextcloud": {"pendingCommitId": TX}},
                  syncAbgleichBasis=collection(basis))
    stand = dict(id=TX, phase="complete", zwischenstand=result,
                 kalender=[] if contact_only else ["calendar-a", "calendar-b"],
                 adressbuch="addressbook-a" if contact_only else "")
    m.sync_transaktion_schreiben(stand)
    journal = pathlib.Path(m.sync_transaktionsdatei(TX))
    before = journal.read_bytes()
    book = copy.deepcopy(result)
    book["jahrestage"] = saved
    book["syncAbgleichNachweis"] = dict(collection(current), transactionId=TX)
    m.atomar_text_schreiben(str(path), json.dumps(book))
    saved_before = path.read_bytes()

    class Probe:
        _daten_sperre = threading.RLock()
        _gesperrt = False
        _kennwort = ""
        def antwort(self, callback, value):
            self.response = callback, value

    probe = Probe()
    actual = m.Fenster._sync_bestaetigen(probe, TX, "synthetic-saveack")
    assert actual is expected
    assert probe.response == ("App.syncBestaetigt", {"transactionId": TX, "ok": expected, "requestId": "synthetic-saveack"})
    assert path.read_bytes() == saved_before
    if expected:
        assert not journal.exists()
        assert m.Fenster._sync_bestaetigen(probe, TX)
    else:
        assert journal.read_bytes() == before
