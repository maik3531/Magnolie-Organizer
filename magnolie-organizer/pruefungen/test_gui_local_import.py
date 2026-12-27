"""Use the real local-import worker and only a synthetic Thunderbird profile."""
import json
import threading

import pytest

from test_mcp_local_import import make_profile
from test_startup_read_failure import Host, native


GUI_ID = "gui-import:1:02000000-0000-4000-8000-000000000003"


@pytest.mark.parametrize("event", ["normal", "contacts", "locked", "relock", "reader", "start"])
def test_gui_local_reply(native, monkeypatch, tmp_path, event):
    profile = tmp_path / "synthetic"
    make_profile(profile)
    host = Host(native)
    host._gesperrt = event == "locked"
    host._mcp_lokal_aktiv = True
    scanner = native.lokal_scannen
    calls = []
    threads = []
    request = {"cmd": "import_lokal", "quelle": "thunderbird", "guiImportId": GUI_ID}
    contacts = event == "contacts"
    if contacts:
        request["bereich"] = "kontakte"

    def scan(**kwargs):
        threads.append(threading.current_thread())
        calls.append(kwargs)
        if event == "reader":
            raise OSError("synthetic read failure")
        payload = scanner(basis=str(profile), **kwargs)
        if event == "relock":
            host._gesperrt = True
        return payload

    def failed_start(_):
        raise RuntimeError("no synthetic thread")

    monkeypatch.setattr(native, "lokal_scannen", scan)
    if event == "start":
        monkeypatch.setattr(native.threading.Thread, "start", failed_start)
    received = threading.Event()
    answer = host.antwort

    def reply(name, data):
        answer(name, data)
        received.set()

    host.antwort = reply
    host.bei_nachricht(json.dumps(request))
    assert received.wait(10)
    for worker in threads:
        assert worker is not threading.current_thread()
        worker.join(timeout=5)
        assert not worker.is_alive()
    assert calls == ([] if event in ("locked", "start") else [
        {"quelle": "thunderbird", "nur_kontakte": contacts}])
    (callback, response), = host.responses
    assert callback == "App.importErgebnis"
    assert response["guiImportId"] == GUI_ID and "requestId" not in response
    assert response["quelle"] == "thunderbird" and response["art"] == "lokal"
    assert response["bereich"] == ("kontakte" if contacts else "alle")
    assert host._mcp_lokal_aktiv is True
    if event in ("normal", "contacts"):
        assert len(response["kontakte"]) == 1
        assert len(response["termine"]) == int(not contacts)
    else:
        assert response["fehler"] and "termine" not in response and "kontakte" not in response


@pytest.mark.parametrize("patch", [
    {"guiImportId": None}, {"guiImportId": ""}, {"guiImportId": GUI_ID + "\n"},
    {"guiImportId": GUI_ID.replace(":1:", ":0:")}, {"quelle": "unknown"}, {"bereich": "unknown"},
    {"requestId": "rpc"}, {"requestId": ""}, {"expectedRevision": ""}, {"pfad": "unused"}])
def test_reject_mixed_gui_messages_before_thread(native, monkeypatch, patch):
    host = Host(native)
    host._gesperrt = False
    starts = []
    monkeypatch.setattr(native.threading.Thread, "start", lambda thread: starts.append(thread))
    host.bei_nachricht(json.dumps({"cmd": "import_lokal", "quelle": "thunderbird",
                                  "guiImportId": GUI_ID, **patch}))
    assert not starts and not host.responses
