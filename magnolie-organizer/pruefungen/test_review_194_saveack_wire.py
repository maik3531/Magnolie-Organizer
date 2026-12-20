"""#194: actual native bridge/worker and exact journal, no GUI or user data."""
import copy
import hashlib
import json
from pathlib import Path
from types import MethodType

import pytest
from test_save_restore_boundary import native, Probe, fixture_data


@pytest.mark.parametrize("protected", [False, True])
def test_exact_contact_merge_snapshot_after_real_save(native, monkeypatch, protected):
    m = native
    old = fixture_data("old synthetic book")
    current = copy.deepcopy(old)
    current["kontakte"][0]["notiz"] = "new synthetic detail"
    current["einstellungen"]["allgemein"]["wiederherstellungsmodus"] = "weekly"
    probe = Probe(m, old)
    probe._gesperrt = False
    probe._ladefehler = ""
    probe._organizer_vertraut = lambda: True
    probe._darf_schreiben = MethodType(m.Fenster._darf_schreiben, probe)
    probe._journal_snapshot = MethodType(m.Fenster._journal_snapshot, probe)
    probe._vielleicht_verschluesseln = MethodType(m.Fenster._vielleicht_verschluesseln, probe)
    # Reminder projection is independently tested; keep this test on the book and archive.
    monkeypatch.setattr(m, "erinnerungsdaten_schreiben", lambda **_: True)
    password = "synthetic-only-194-password" if protected else ""
    probe._kennwort = password
    initial = json.dumps(old, ensure_ascii=False)
    if protected:
        initial, probe._daten_dek, probe._daten_dek_kennung, probe._daten_umschlag = m.daten_huelle_anlegen(initial, password)
    m.speichere_text(initial)
    older = m.journal_snapshot_erzeugen(old, "pre-contact-merge", password, exakt=True)
    payload = json.dumps(current, ensure_ascii=False, indent=2)
    m.Fenster.bei_nachricht(probe, json.dumps({"cmd": "speichern", "id": 19, "text": payload}))
    assert probe._speicher_auftraege.qsize() == 1
    probe._speicher_auftraege.put(None)
    m.Fenster._speicher_lauf(probe)
    ack = next(value for name, value in probe.responses if name == "App.gespeichert")
    assert ack["id"] == 19 and ack["ok"] and ack["committed"] and not ack["repairPending"], ack
    assert ack["standSha256"] == hashlib.sha256(payload.encode("utf-8")).hexdigest()
    primary = Path(m.daten_datei()).read_bytes()
    assert m.ist_verschluesselt(primary.decode("utf-8")) == protected
    if not protected:
        assert primary == payload.encode("utf-8")
    assert probe._aktuelle_daten == current

    def snapshot(token):
        m.Fenster.bei_nachricht(probe, json.dumps({"cmd": "mutations_snapshot", "reason": "pre-contact-merge", "token": token}))
        name, result = probe.responses[-1]
        assert name == "App.mutationsSnapshot" and result["token"] == token
        return result

    assert snapshot("synthetic-19")["ok"]
    candidates = [s for s in m.journal_liste(kennwort=password) if s.get("exactBook") is True]
    matched = []
    for entry in candidates:
        manifest, actual = m.journal_snapshot_lesen(entry["snapshotId"], password, exakt=True)
        if actual["daten"] == current:
            matched.append(entry["snapshotId"])
            assert actual["verschluesselt"] == protected and manifest["exactBook"] is True
    assert len(matched) == 1 and matched[0] != older["snapshotId"]
    assert snapshot("synthetic-repeat")["ok"]
    assert Path(m.daten_datei()).read_bytes() == primary

    # A rejected archive read must reach the native bridge as failure, not success.
    def failed_read(*args, **kwargs):
        raise OSError("synthetic archive read failure")
    monkeypatch.setattr(m, "journal_snapshot_lesen", failed_read)
    assert snapshot("synthetic-failure")["ok"] is False
    assert Path(m.daten_datei()).read_bytes() == primary
