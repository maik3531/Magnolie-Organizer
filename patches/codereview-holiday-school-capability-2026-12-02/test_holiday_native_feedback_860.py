"""Refs #860: actual Linux source-host dispatch, writer and fresh native load.

Inputs are the current GUI/MCP save envelope from the still-running JS probe.
Return the actual dispatcher ACK and fresh native App.init payload. The existing headless Host substitutes the window and
callback sink, not the dispatcher, save worker, atomic file writer or loader.
No live provider, installed GUI, Windows native writer or product release.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
from unittest import mock

import pytest

from test_startup_read_failure import native, Host


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read_case(lane, capability):
    case = json.loads(Path(os.environ["MAGNOLIE_860_LIVE_INPUT"]).read_text(encoding="utf-8"))
    assert case["lane"] == lane and case["capability"] is capability
    request, save = case["request"], case["save"]
    assert request["cmd"] == "feiertage" and request["ferien"] is capability
    assert save["cmd"] == "speichern" and type(save["id"]) is int and save["id"] > 0
    assert isinstance(save["text"], str)
    baseline, candidate = json.loads(case["baseline"]), json.loads(save["text"])
    assert baseline["syncEpoch"] == candidate["syncEpoch"] == "fixture-epoch"
    assert candidate["termine"] == baseline["termine"]
    assert candidate["einstellungen"]["ort"]["schulbereichAuswahl"] == baseline["einstellungen"]["ort"]["schulbereichAuswahl"]
    assert any(row["id"] == "old-school" and row["sourceRecordId"] == "fixture-old" for row in candidate["feiertage"])
    assert any(row["name"] == "Fixture public holiday" for row in candidate["feiertage"])
    if not capability:
        receipt = candidate["einstellungen"]["ort"]["abrufNachweis"]
        assert receipt["ferienNichtAbgerufen"] is True and 2027 in receipt["offeneJahre"]
    return baseline, candidate, save


def test_linux_calendar_wire_feedback(native, monkeypatch):
    case = json.loads(Path(os.environ["MAGNOLIE_860_LIVE_INPUT"]).read_text(encoding="utf-8"))
    lane, capability, encrypted, mode = (case[k] for k in ("lane", "capability", "encrypted", "mode"))
    assert lane in ("GUI", "MCP") and type(capability) is bool and type(encrypted) is bool
    assert mode in ("success", "stale-epoch", "write-error")
    baseline, candidate, save = read_case(lane, capability)
    password = "Synthetic-only-860-native-wire"
    baseline = copy.deepcopy(baseline)
    if mode == "stale-epoch":
        # Model an already restored book with a new epoch, not the restore UI.
        baseline["syncEpoch"] = "fixture-restored-epoch"
        baseline["syncMetadaten"]["syncEpoch"] = baseline["syncEpoch"]
    clear = json.dumps(baseline, ensure_ascii=False)
    initial = native.daten_huelle_anlegen(clear, password)[0] if encrypted else clear
    path = Path(native.daten_datei())
    native.speichere_text(initial)
    initial_bytes = path.read_bytes()

    def reopen():
        host = Host(native)
        host._oeffnen_oder_sperren()
        if encrypted:
            assert host._gesperrt
            host._entsperren(password)
        assert not host._gesperrt
        assert host._aktuelle_daten is not None
        init = [data for name, data in host.responses if name == "App.init"][-1]
        assert init["daten"] == host._aktuelle_daten
        return host

    host = reopen()
    assert host._aktuelle_daten == baseline
    assert path.read_bytes() == initial_bytes
    host.responses.clear()

    # Inject a failure only before the real primary write. A post-rename
    # uncertain write is a different contract and is not simulated here.
    with monkeypatch.context() as faults:
        failure = mock.Mock(side_effect=OSError("synthetic 860 pre-write failure"))
        if mode == "write-error":
            faults.setattr(native, "speichere_text", failure)
        host.bei_nachricht(json.dumps(save, ensure_ascii=False))
        host._speicher_auftraege.put(None)
        native.Fenster._speicher_lauf(host)
        if mode == "write-error":
            assert failure.call_count == 1

    replies = [data for name, data in host.responses if name == "App.gespeichert"]
    assert len(replies) == 1 and replies[0]["id"] == save["id"]
    ack = replies[0]
    persisted = path.read_bytes()
    if mode == "success":
        assert ack["ok"] is True and ack["committed"] is True and ack["repairPending"] is False, ack
        assert ack["standSha256"] == digest(save["text"].encode("utf-8"))
        assert persisted != initial_bytes
        assert native.ist_verschluesselt(persisted.decode("utf-8")) is encrypted
        actual = native.daten_entschluesseln(persisted.decode("utf-8"), password) if encrypted else persisted.decode("utf-8")
        assert actual == save["text"]
        expected = candidate
    else:
        assert ack["ok"] is False and ack.get("committed") is not True, ack
        assert persisted == initial_bytes
        expected = baseline
    assert host._aktuelle_daten == expected
    fresh = reopen()
    assert fresh._aktuelle_daten == expected
    assert path.read_bytes() == persisted
    init = [data for name, data in fresh.responses if name == "App.init"][-1]
    result = {"ack": ack, "init": init, "fileSha256": digest(persisted)}
    Path(os.environ["MAGNOLIE_860_LIVE_OUTPUT"]).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"lane": lane, "capability": capability, "encrypted": encrypted,
                      "mode": mode, "ack": ack["ok"], "fileSha256": digest(persisted),
                      "ackSha256": ack.get("standSha256"), "reopened": True}, sort_keys=True))
