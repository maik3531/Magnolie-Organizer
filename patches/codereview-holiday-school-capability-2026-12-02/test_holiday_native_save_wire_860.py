"""Refs #860: actual Linux source-host dispatch, writer and fresh native load.

Inputs are the exact synthetic GUI/MCP save envelopes emitted by the composed
JS probe in this CI run. The existing headless Host substitutes the window and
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
    cases = json.loads(Path(os.environ["MAGNOLIE_860_JS_RESULT"]).read_text(encoding="utf-8"))
    assert len(cases) == 12 and all(case["pass"] is True for case in cases)
    successes = [case for case in cases if case["case"] == "success"]
    assert {(c["lane"], c["capability"]) for c in successes} == {
        ("GUI", False), ("GUI", True), ("MCP", False), ("MCP", True)}
    case, = [c for c in successes if c["lane"] == lane and c["capability"] is capability]
    assert len(successes) == 4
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


@pytest.mark.parametrize("lane", ["GUI", "MCP"])
@pytest.mark.parametrize("capability", [False, True])
@pytest.mark.parametrize("encrypted", [False, True])
@pytest.mark.parametrize("mode", ["success", "stale-epoch", "write-error"])
def test_linux_calendar_wire_native_persistence(native, monkeypatch, lane, capability, encrypted, mode):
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
    print(json.dumps({"lane": lane, "capability": capability, "encrypted": encrypted,
                      "mode": mode, "ack": ack["ok"], "fileSha256": digest(persisted),
                      "ackSha256": ack.get("standSha256"), "reopened": True}, sort_keys=True))
