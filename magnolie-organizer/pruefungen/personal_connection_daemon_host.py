"""Established test pairing: real FS1 handshake, daemon IPC and encrypted book."""
import base64
import hashlib
import json
import queue
import socket
import sys
import tempfile
import threading
import time
import traceback
import uuid
from contextlib import suppress
from pathlib import Path
from types import MethodType, SimpleNamespace

import pytest

import magnolie_hintergrund as background
import magnolie_personal_sync as personal
import magnolie_telefon as phone
from magnolie_native_book_json import book_hash
from magnolie_personal_actor_store import NativeBookOwnerScope
from test_personal_actor_historical_file_writer import native_store


def gui_book(native, patch, root, proxy):
    path = root / "daten.json"
    current = {"notizen": [], "personalSync": {"applied_batches": []}}
    before = json.dumps(current)
    password = "isolated-fs1-fixture"
    stored, dek, dek_id, wrapper = native.daten_huelle_anlegen(before, password)
    patch.setattr(native, "daten_datei", lambda: str(path))
    patch.setattr(native, "erinnerungsdaten_schreiben", lambda **_kwargs: True)
    native.speichere_text(stored)
    snapshot = native.BaumSyncSnapshot()
    snapshot.ack = hashlib.sha256(before.encode()).hexdigest()
    owner = NativeBookOwnerScope()
    owner.set_ready(True)
    binding = (password, True)
    book = owner.record_saved(*binding, snapshot.ack)
    responses = []
    window = SimpleNamespace(_organizer_vertraut=lambda: True, _darf_schreiben=lambda: True,
        _kennwort=password, _daten_dek=dek, _daten_dek_kennung=dek_id, _daten_umschlag=wrapper,
        _aktuelle_daten=current, _daten_sperre=threading.RLock(), _speicher_auftraege=queue.Queue(),
        _gesperrt=False, _ladefehler="", _telefon=proxy, _baum_sync_snapshot=snapshot,
        _notes_actor_book_owner=owner, _telefon_actor_buchbindung=lambda: binding,
        _notes_actor_saved_data=(book["book_source"], book["sequence"], book_hash(current)),
        _journal_snapshot=lambda _reason: None, antwort=lambda callback, args: responses.append((callback, args)))
    for name in ("_vielleicht_verschluesseln", "_telefon_actor_buchquelle",
                 "_telefon_actor_buchnachweis", "_telefon_connection_primary_witness"):
        setattr(window, name, MethodType(getattr(native.Fenster, name), window))
    proxy.native_actor_book_source = window._telefon_actor_buchquelle
    proxy.native_actor_producer_guard = lambda: window._daten_sperre
    proxy.native_connection_primary = window._telefon_connection_primary_witness
    return window, responses, path


def empty_batch(run_id, reply, wire_format):
    return {"format": wire_format, "run_id": run_id, "batch_id": str(uuid.uuid4()), "sequence": 0,
            "last": True, "reply": reply, "records": [], "records_hash": personal.records_hash([])}


def wire_trace(patch):
    sent, received = {}, {}
    send, receive = phone.SecureChannel.send, phone.SecureChannel.receive

    def record(packet, source, target, direction):
        if packet["type"] == "message":
            kind = packet["kind"]
            if kind == personal.CONNECTION_DATA_KIND:
                kind = packet["body"]["kind"]
            source[packet["message_id"]] = kind
            print(direction, kind, file=sys.stderr, flush=True)
        elif packet["type"] == "ack":
            print(direction, "ACK", target.get(packet["message_id"]), packet["status"], packet["error"],
                  file=sys.stderr, flush=True)

    def traced_send(reader, packet):
        record(packet, sent, received, "Organizer → Notes")
        return send(reader, packet)

    def traced_receive(reader):
        packet = receive(reader)
        record(packet, received, sent, "Notes → Organizer")
        return packet

    patch.setattr(phone.SecureChannel, "send", traced_send)
    patch.setattr(phone.SecureChannel, "receive", traced_receive)


def handle_offer(native, window, responses, event, offer, digest, notes_start, transport, mode, wire_format):
    assert offer["transport"] == transport
    if event == "personal_sync_connection_initial":
        assert not notes_start
        request = offer["request"]
        assert request["format"] == wire_format and request["modules"] == ["notes"] and offer["mode"] == mode
        native.Fenster._personal_connection_reply(window, {
            "cmd": "telefon_personal_connection_content_initial", "kennung": offer["device_id"],
            "messageId": offer["messageId"], "token": offer["token"], "sha256": offer["before"],
            "batches": [empty_batch(request["run_id"], False, wire_format)], "sources": [],
        })
        assert not responses, responses
        return None

    body = offer["body"]
    assert body["format"] == wire_format and body["reply"] is not notes_start
    assert offer["connection_content_mode"] == mode and body["requested_modules"] == ["notes"]
    note, = [record for record in body["records"] if record["kind"] == "note"]
    assert note["id"] == "phone-note"
    assert note["value"].get("origin_app") == ("notes" if wire_format == personal.PROVENANCE_FORMAT else None)
    descriptor, = note["value"]["attachments"]
    assert descriptor["sha256"] == digest
    notebooks = [{"id": record["id"], "name": record["value"]["name"]}
                 for record in body["records"] if record["kind"] == "notebook"]
    notebook_id = note["value"]["notebook_id"]
    assert notebook_id in {notebook["id"] for notebook in notebooks}
    original = body["attachment_data"][digest]
    assert hashlib.sha256(base64.b64decode(original.split(",", 1)[1], validate=True)).hexdigest() == digest
    token = offer["commit_token"]
    claim = {"peer": offer["device_id"], "messageId": offer["pending_message_id"], "token": token,
             "before": offer["connection_book_sha256"]}
    candidate = {"notizbuecher": notebooks,
                 "notizen": [{"id": note["id"], "titel": note["value"]["title"], "text": note["value"]["text"],
                               "notizbuchId": notebook_id,
                               "anhaenge": [{"id": descriptor["attachment_id"], "daten": original}]}],
                 "personalSync": {"applied_batches": [token]}}
    native.Fenster.bei_nachricht(window, json.dumps({"cmd": "speichern", "id": 1, "text": json.dumps(candidate),
                                                   "personalConnectionLauf": claim}))
    window._speicher_auftraege.put(None)
    native.Fenster._speicher_lauf(window)
    (callback, ack), = responses
    assert callback == "App.gespeichert" and ack["ok"] and ack["committed"] and not ack["repairPending"], responses
    if notes_start:
        native.Fenster._personal_connection_reply(window, {
            "cmd": "telefon_personal_connection_content_reply", "kennung": claim["peer"],
            "messageId": claim["messageId"], "token": token, "sha256": ack["standSha256"],
            "batches": [empty_batch(body["run_id"], True, wire_format)], "sources": [],
        })
        assert len(responses) == 1, responses
    return body["run_id"], candidate


def run(root, patch, notes_start, transport):
    bluetooth = transport == "bluetooth"
    mode = "phone_import" if bluetooth else "two_way"
    wire_format = 3 if bluetooth else personal.PROVENANCE_FORMAT
    native = native_store(root, patch)
    patch.setattr(background, "data_directory", lambda: str(root))
    service = phone.PhoneService(str(root / "phone"), "Synthetic Organizer")
    desktop_id = "ffffffff-ffff-4fff-bfff-ffffffffffff" if notes_start else "00000000-0000-4000-8000-000000000000"
    service.store.identity["device_id"] = desktop_id
    capabilities = phone.desktop_capabilities

    def marked(*args, **kwargs):
        value = capabilities(*args, **kwargs)
        notes = value["items"]["personal_notes_sync"]
        versions = set(notes["versions"]) | {personal.AUTO_CONNECTION_VERSION, personal.CONNECTION_CONTENT_VERSION}
        if bluetooth:
            versions.discard(personal.PROVENANCE_FORMAT)  # The other endpoint still offers 14.
        notes["versions"] = sorted(versions)
        return value

    patch.setattr(phone, "desktop_capabilities", marked)
    wire_trace(patch)
    receive_start = service._receive_connection_content_start
    held_request = None

    def traced_start(peer, channel, frame):
        nonlocal held_request
        if held_request is not None:
            assert held_request == (channel, frame), "The retry changed the original reader or Request"
        try:
            return receive_start(peer, channel, frame)
        except PermissionError as error:
            if str(error) == "native_book_not_saved":
                held_request = channel, frame
            print("Organizer held the incoming Request:", error, file=sys.stderr, flush=True)
            raise

    patch.setattr(service, "_receive_connection_content_start", traced_start)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(20)
        print(listener.getsockname()[1], desktop_id, service.store.identity["static_public"], flush=True)
        peer_id, public, digest = input().split()
        assert (peer_id < desktop_id) is notes_start
        local = phone.desktop_grants()
        local["grants"]["personal_notes_sync"] = True
        peer = {"device_id": peer_id, "display_name": "Synthetic Notes", "static_public": public, "state": "paired",
                "grants": phone.desktop_grants(), "local_grants": local, "capabilities": {},
                "last_contact_ms": 0, "bluetooth": {"enabled": False, "address": ""},
                "personal_sync": {"own_device": True, "remote_own_device": True, "auto_wifi": False, "last_report": {}}}
        service.store.peers.append(peer)
        service.store.save_peers()
        service.store.initialize_shared_settings(peer_id, public, phone.shared_sync_contract.DEFAULTS)
        service.store.change_shared_setting(peer_id, public, "content_mode", mode)
        service.store.change_shared_setting(peer_id, public, "auto_mode", "connection")
        service.enabled = True
        socket_path = str(root / "socket" / "daemon.sock")
        daemon = background.IPCServer(None, socket_path, phone_backend=service).start()
        offers = queue.Queue()
        proxy = background.PhoneServiceProxy(socket_path, lambda event, offer: offers.put((event, offer)))
        try:
            daemon.configure_connection_content(service)
            window, responses, path = gui_book(native, patch, root, proxy)
            proxy.start()
            assert proxy.set_visible(True) and proxy.set_ready(True)
            print("Daemon and GUI IPC ready", file=sys.stderr, flush=True)
            with listener.accept()[0] as conn:
                conn.settimeout(15)
                failures = queue.Queue()
                completed = threading.Event()

                def read():
                    try:
                        start = phone.receive_frame(conn, phone.PAIR_FRAME_MAX)
                        print("Received FS1 session_start", file=sys.stderr, flush=True)
                        service._session(conn, start, transport=transport, expected_peer=peer_id if bluetooth else None)
                    except EOFError as error:
                        if not completed.is_set():
                            failures.put(error)
                    except Exception as error:
                        traceback.print_exc()
                        failures.put(error)

                worker = threading.Thread(target=read, daemon=True)
                worker.start()
                saved = None
                try:
                    deadline = time.monotonic() + 60
                    while time.monotonic() < deadline and worker.is_alive():
                        if saved and service.store.personal_success(peer_id):
                            break
                        try:
                            event, offer = offers.get(timeout=0.2)
                        except queue.Empty:
                            continue
                        if event == "personal_sync_connection_initial" or (
                                event == "personal_sync" and offer.get("kind") == "personal_sync.batch"):
                            outcome = handle_offer(native, window, responses, event, offer, digest, notes_start,
                                                   transport, mode, wire_format)
                            if outcome:
                                assert saved is None
                                saved = outcome
                    if not failures.empty():
                        raise failures.get()
                    assert saved and service.store.personal_success(peer_id)["trigger"] == "auto_connection"
                    run_id, candidate = saved
                    run = service.store._personal_run_record(peer_id, run_id)
                    request_ack = "ack_written" if notes_start else "ack_received"
                    start = run["connection_content_start"]
                    assert start[request_ack] is True and start["frame"]["body"]["content_mode"] == mode
                    assert json.loads(native.daten_entschluesseln(path.read_text(), window._kennwort)) == candidate
                    completed.set()
                    service.connections[peer_id].send({"type": "close", "reason": "normal"})
                    print(f"report-acked {transport} {wire_format} {digest}", flush=True)
                finally:
                    with suppress(OSError):
                        conn.shutdown(socket.SHUT_RD)
                    worker.join(timeout=3)
                    assert not worker.is_alive()
        finally:
            proxy.stop()
            daemon.close()


if __name__ == "__main__":
    role, transport = sys.argv[1:]
    assert role in {"notes", "organizer"} and transport in {"wifi", "bluetooth"}
    with tempfile.TemporaryDirectory(prefix="magnolie-daemon-fs1-") as directory, pytest.MonkeyPatch.context() as patch:
        run(Path(directory), patch, role == "notes", transport)
