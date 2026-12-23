"""Independent Linux password journal / normal writer regression, synthetic profiles only."""
import copy
import hashlib
import json
from pathlib import Path
import queue
import threading
from types import MethodType, SimpleNamespace

import pytest

from test_contact_source_saved_book import native, data
from magnolie_contact_source_book import NativeContactSourceBook
from magnolie_personal_actor_store import NativeBookOwnerScope

@pytest.mark.parametrize("operation", ["change", "remove"])
@pytest.mark.parametrize("phase", ["nach-journal", "nach-daten.json"])
@pytest.mark.parametrize("followup", [False, True])
def test_pending_password_journal_survives_normal_save(native, monkeypatch, operation, phase, followup):
    before = data()
    old_password = "synthetic-old-password"
    target = "synthetic-new-password" if operation == "change" else ""
    raw, dek, dek_id, wrapper = native.daten_huelle_anlegen(json.dumps(before), old_password)
    native.speichere_text(raw)
    primary = Path(native.daten_datei())
    contact_book = NativeContactSourceBook()
    contact_book.set_ready(True)
    owner = NativeBookOwnerScope()
    owner.set_ready(True)
    replies = []
    host = SimpleNamespace(_kennwort=old_password, _daten_dek=dek, _daten_dek_kennung=dek_id,
        _daten_umschlag=wrapper, _aktuelle_daten=before, _daten_sperre=threading.RLock(),
        _baum_sperre=threading.RLock(), _speicher_auftraege=queue.Queue(), _gesperrt=False,
        _ladefehler="", _operation_laeuft=False, _sync_laeuft=False, _wirklich_beenden=False,
        _kontakt_quellen_buch=contact_book, _notes_actor_book_owner=owner,
        _journal_snapshot=lambda reason: None, _erinnerungsprojektion_aktualisieren=lambda **kw: None,
        antwort=lambda callback, value: replies.append((callback, value)))
    for name in ("_vielleicht_verschluesseln", "_kontakt_quellen_buchbindung",
                 "_kontakt_quellen_buchnachweis", "_kontakt_quellen_buchaufnahme",
                 "_telefon_actor_buchbindung", "_telefon_actor_buchnachweis"):
        setattr(host, name, MethodType(getattr(native.Fenster, name), host))
    contact_book.record_saved(*host._kontakt_quellen_buchbindung(), json.dumps(before))
    phone_state = owner.record_saved(*host._telefon_actor_buchbindung(), hashlib.sha256(json.dumps(before).encode()).hexdigest())
    from magnolie_native_book_json import book_hash
    host._notes_actor_saved_data = (phone_state["book_source"], phone_state["sequence"], book_hash(before))
    monkeypatch.setattr(native, "erinnerungsdaten_schreiben", lambda **kw: True)
    monkeypatch.setattr(native, "sicherungen_umschluesseln", lambda *args: {})
    monkeypatch.setattr(native, "journal_umschluesseln", lambda *args: {})
    seen = []
    def hook(value):
        if value == phase and not seen:
            seen.append(value)
            raise OSError("synthetic transaction interruption")
    with monkeypatch.context() as m:
        m.setitem(native._KENNWORT_TRANSAKTION_HAKEN, "funktion", hook)
        if operation == "change":
            native.Fenster._kennwort_setzen(host, target, old_password, False)
        else:
            native.Fenster._kennwort_entfernen(host, old_password)
    assert seen == [phase], replies
    response, = [v for k,v in replies if k == "App.kennwortStand"]
    assert not response["ok"], response
    journal = Path(native.kennwort_transaktion_ordner()) / "journal.json"
    assert journal.is_file()
    pending_bytes = primary.read_bytes()
    proposed = copy.deepcopy(before)
    proposed["notizen"][0]["text"] = "new ordinary edit after interrupted password operation"
    ack = None
    if followup:
        host._speicher_auftraege.put((1, json.dumps(proposed), None))
        host._speicher_auftraege.put(None)
        worker = threading.Thread(target=native.Fenster._speicher_lauf, args=(host,), daemon=True)
        worker.start()
        worker.join(timeout=15)
        assert not worker.is_alive()
        ack, = [v for k,v in replies if k == "App.gespeichert"]
        print("followup ACK ok=%r committed=%r primary_changed=%r" % (
            ack.get("ok"), ack.get("committed"), primary.read_bytes() != pending_bytes))
    # A rejected save must not damage the pending transaction. An accepted
    # save must remain recoverable and preserve the acknowledged edit.
    try:
        native.kennwort_transaktion_reparieren()
    except Exception as exc:
        pytest.fail("password recovery failed after followup=%r ACK=%r primary_changed=%r: %s" % (
            followup, ack, primary.read_bytes() != pending_bytes, exc))
    assert not journal.exists()
    stored = primary.read_text()
    actual = json.loads(native.entschluesseln(stored, target) if target else stored)
    if ack and ack.get("ok") and ack.get("committed"):
        assert actual == proposed, "acknowledged edit lost during password recovery"
    else:
        assert actual == before
