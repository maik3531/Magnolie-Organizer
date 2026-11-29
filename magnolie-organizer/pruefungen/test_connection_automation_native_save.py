import base64
import hashlib
import json
import os
import queue
import re
import select
import socket
import sqlite3
import subprocess
import sys
import threading
import uuid
from types import MethodType, SimpleNamespace

import pytest

import magnolie_content_scope as scope
import magnolie_personal_sync as personal
import magnolie_shared_sync as shared
import magnolie_telefon as phone
from magnolie_native_book_json import book_hash
from magnolie_personal_actor_store import NativeBookOwnerScope, NativeProducerBookSnapshot
from test_content_scope_transport import connection_automation_fixture, message, reconnect_automation_fixture
from test_personal_actor_historical_file_writer import native_store
from test_personal_attachment_manifest import RAW, _descriptor


def test_phone_store_closes_owned_sqlite_connections_and_preserves_borrowed_transactions(tmp_path):
    store = phone.PhoneStore(str(tmp_path / "phone"), "Test")
    with store._open_database() as committed:
        committed.execute("INSERT INTO meta(key,value) VALUES('close-test',1)")
    with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
        committed.execute("SELECT 1")

    with pytest.raises(RuntimeError, match="synthetic rollback"):
        with store._open_database() as rolled_back:
            rolled_back.execute("UPDATE meta SET value=2 WHERE key='close-test'")
            raise RuntimeError("synthetic rollback")
    with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
        rolled_back.execute("SELECT 1")

    with store._open_database() as owner:
        assert owner.execute("SELECT value FROM meta WHERE key='close-test'").fetchone() == (1,)
        owner.execute("BEGIN")
        with store._open_database(owner) as borrowed:
            borrowed.execute("UPDATE meta SET value=3 WHERE key='close-test'")
        assert owner.in_transaction
        owner.rollback()
        assert owner.execute("SELECT value FROM meta WHERE key='close-test'").fetchone() == (1,)


def test_primary_book_writer_is_exclusive_across_processes_and_respects_restore_journal(tmp_path, monkeypatch):
    native = native_store(tmp_path, monkeypatch)
    path = tmp_path / "daten.json"
    monkeypatch.setattr(native, "daten_datei", lambda: str(path))
    before, restored = '{"syncEpoch":"old"}', '{"syncEpoch":"restored"}'
    transaction = native.kennwort_transaktion_ordner(str(tmp_path))
    native.speichere_text(before)
    child = subprocess.Popen([sys.executable, "-B", "-c", """
import sys
from magnolie_connection_book_file import primary_book_write_lock

with primary_book_write_lock(sys.argv[1]):
    print("locked", flush=True)
    sys.stdin.read()
""", str(tmp_path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert select.select([child.stdout], [], [], 5)[0]
        assert child.stdout.readline().strip() == "locked"
        with pytest.raises(native.AlreadyRunning):
            native.speichere_text(before)
        with pytest.raises(native.AlreadyRunning):
            native.speichere_text(restored, vor_ersetzung=lambda: pytest.fail("Guard ran under a foreign lock"))
        with pytest.raises(native.AlreadyRunning):
            native.kennwort_transaktion_ausfuehren({"daten.json": restored}, "wiederherstellen", str(tmp_path))
        with pytest.raises(native.AlreadyRunning):
            native.kennwort_transaktion_reparieren(str(tmp_path))
        assert path.read_text() == before
        assert not os.path.lexists(transaction)
    finally:
        child.communicate(timeout=5)
    assert child.returncode == 0

    def interrupt_after_journal(phase):
        if phase == "nach-journal":
            raise OSError("synthetic journal interruption")

    with monkeypatch.context() as interrupted:
        interrupted.setitem(native._KENNWORT_TRANSAKTION_HAKEN, "funktion", interrupt_after_journal)
        with pytest.raises(OSError, match="journal interruption"):
            native.kennwort_transaktion_ausfuehren({"daten.json": restored}, "wiederherstellen", str(tmp_path))
    assert path.read_text() == before and os.path.isdir(transaction)
    with pytest.raises(PermissionError, match="transaction needs recovery"):
        native.speichere_text(before, vor_ersetzung=lambda: pytest.fail("Guard ran before recovery"))
    assert native.kennwort_transaktion_reparieren(str(tmp_path))
    assert not os.path.lexists(transaction)
    assert path.read_text() == restored
    native.speichere_text(before, vor_ersetzung=lambda: None)
    assert path.read_text() == before


def test_daemon_binds_only_the_exact_gui_and_encrypted_primary_book(tmp_path, monkeypatch):
    import magnolie_hintergrund as background
    from magnolie_phone_screen_local import peer_pidfd_available

    if not peer_pidfd_available():
        pytest.skip("Kernel does not provide an exact Unix peer pidfd")
    native = native_store(tmp_path, monkeypatch)
    path = tmp_path / "daten.json"
    monkeypatch.setattr(native, "daten_datei", lambda: str(path))
    monkeypatch.setattr(background, "data_directory", lambda: str(tmp_path))
    book = {"syncEpoch": "synthetic-GUI-book"}
    text = json.dumps(book)
    ciphertext, dek, key_id, _wrapper = native.daten_huelle_anlegen(text, "synthetic")
    native.speichere_text(ciphertext)
    owner = NativeBookOwnerScope()
    owner.set_ready(True)
    window = SimpleNamespace(_daten_sperre=threading.RLock(), _aktuelle_daten=book, _daten_dek=dek,
                             _daten_dek_kennung=key_id, _notes_actor_book_owner=owner, _gesperrt=False,
                             _operation_laeuft=False, _sync_laeuft=False, _wirklich_beenden=False)
    for name in ("_telefon_actor_buchbindung", "_telefon_actor_buchquelle", "_telefon_actor_buchnachweis",
                 "_telefon_connection_primary_witness"):
        setattr(window, name, MethodType(getattr(native.Fenster, name), window))

    def record_saved():
        saved = owner.record_saved(*window._telefon_actor_buchbindung(), hashlib.sha256(text.encode()).hexdigest())
        window._notes_actor_saved_data = (saved["book_source"], saved["sequence"], book_hash(book))
        return saved

    saved = record_saved()
    socket_path = str(tmp_path / "socket" / "background.sock")
    service, _, _, _, _ = connection_automation_fixture(tmp_path / "phone", monkeypatch, "wifi")
    server = background.IPCServer(None, socket_path, phone_backend=service).start()
    service.native_connection_saved_book = lambda: server.connection_saved_book(service)
    proxy = background.PhoneServiceProxy(socket_path)
    proxy.native_actor_book_source = window._telefon_actor_buchquelle
    proxy.native_actor_producer_guard = lambda: window._daten_sperre
    proxy.native_connection_primary = window._telefon_connection_primary_witness
    subscriber = {"subscriber": proxy._subscriber}
    try:
        with pytest.raises(PermissionError, match="native_book_not_saved"):
            service._gui_connection_saved_book()
        background.ipc_request("gui_subscribe", subscriber, socket_path)
        assert proxy.set_visible(True) and proxy.set_ready(True)
        token = proxy.prove_connection_book()
        assert re.fullmatch(r"[0-9a-f]{64}", token) and proxy.prove_connection_book() == token
        assert service._gui_connection_saved_book() == saved
        proof = window._telefon_connection_primary_witness()
        assert proof["primary_sha256"] == hashlib.sha256(ciphertext.encode()).hexdigest()
        assert proof["primary_sha256"] != proof["sha256"]
        with pytest.raises(background.IPCError, match="does not match"):
            background.ipc_request("gui_connection_book_witness",
                dict(proof, **subscriber, primary_sha256="a" * 64), socket_path)
        with pytest.raises(background.IPCError, match="sequence requires a new file"):
            background.ipc_request("gui_connection_book_witness",
                dict(proof, **subscriber, sequence=proof["sequence"] + 1), socket_path)

        other = {"subscriber": "a" * 32}
        background.ipc_request("gui_subscribe", other, socket_path)
        background.ipc_request("gui_visibility", dict(other, visible=True), socket_path)
        background.ipc_request("gui_readiness", dict(other, ready=True), socket_path)
        background.ipc_request("gui_actor_book_source", dict(other, source=saved["book_source"]), socket_path)
        background.ipc_request("gui_connection_book_witness", dict(proof, **other), socket_path)
        with pytest.raises(PermissionError, match="native_book_not_saved"):
            service._gui_connection_saved_book()
        background.ipc_request("gui_unsubscribe", other, socket_path)
        assert service._gui_connection_saved_book() == saved

        native.speichere_text(ciphertext)  # Same cipher bytes, new physical file.
        with pytest.raises(PermissionError, match="native_book_not_saved"):
            service._gui_connection_saved_book()
        with pytest.raises(background.IPCError, match="witness changed"):
            proxy.prove_connection_book()
        record_saved()
        assert proxy.prove_connection_book() != token
        with pytest.raises(background.IPCError, match="witness changed"):
            background.ipc_request("gui_connection_book_witness", dict(proof, **subscriber), socket_path)

        transaction = native.kennwort_transaktion_ordner(str(tmp_path))
        os.mkdir(transaction)
        with pytest.raises(PermissionError, match="native_book_not_saved"):
            service._gui_connection_saved_book()
        with pytest.raises(background.IPCError, match="transaction needs recovery"):
            proxy.prove_connection_book()
        os.rmdir(transaction)
        original_provider = proxy.native_connection_primary
        proxy.native_connection_primary = lambda: proof
        proxy.set_ready(False)
        with pytest.raises(background.IPCError, match="owner changed"):
            proxy.prove_connection_book()
        proxy.native_connection_primary = original_provider
        assert proxy.set_ready(True)
        assert proxy.prove_connection_book() != token
        assert path.read_bytes() == ciphertext.encode()
    finally:
        proxy.stop()
        server.close()


def test_daemon_book_bootstrap_does_not_wait_in_the_event_loop(tmp_path, monkeypatch):
    import magnolie_hintergrund as background
    from magnolie_phone_screen_local import peer_pidfd_available

    if not peer_pidfd_available():
        pytest.skip("Kernel does not provide an exact Unix peer pidfd")
    monkeypatch.setattr(background, "data_directory", lambda: str(tmp_path))
    path = tmp_path / "daten.json"
    text = b'{"syncEpoch":"boot-witness"}'
    path.write_bytes(text)
    path.chmod(0o600)
    digest = hashlib.sha256(text).hexdigest()
    native_book = {"book_source": "b" * 64, "sequence": 1, "sha256": digest, "primary_sha256": digest}
    guard = threading.RLock()
    collecting, release = threading.Event(), threading.Event()
    tokens, events = queue.Queue(), queue.Queue()
    service, _, _, _, _ = connection_automation_fixture(tmp_path / "phone", monkeypatch, "wifi")
    socket_path = str(tmp_path / "socket" / "background.sock")

    def run_daemon():
        daemon = background.IPCServer(None, socket_path, phone_backend=service,
            phone_event_getter=lambda ticket: {"event": "status", "payload": {"test": ticket}}).start()
        daemon.configure_connection_content(service)
        return daemon

    daemon = run_daemon()
    proxy = background.PhoneServiceProxy(socket_path, callback=lambda *_args: events.put(_args))
    proxy.native_actor_book_source = lambda: native_book["book_source"]
    proxy.native_actor_producer_guard = lambda: guard

    def collect_book():
        collecting.set()
        assert release.wait(8), "Bootstrap test did not release the native book"
        return dict(native_book)

    proxy.native_connection_primary = collect_book
    bind = proxy.publish_connection_book_witness

    def publish(book):
        token = bind(book)
        tokens.put(token)
        return token

    proxy.publish_connection_book_witness = publish
    sender = threading.Thread(target=proxy._event_loop, daemon=True)
    try:
        background.ipc_request("gui_subscribe", {"subscriber": proxy._subscriber}, socket_path)
        assert proxy.set_visible(True) and proxy.set_ready(True)
        assert daemon.publish_event("phone_event", {"ticket": "ordinary"})
        sender.start()
        assert events.get(timeout=5) == ("status", {"test": "ordinary"})
        assert not collecting.is_set()

        capabilities = phone.desktop_capabilities

        def extended(*args, **kwargs):
            entry = capabilities(*args, **kwargs)
            versions = entry["items"]["personal_notes_sync"]["versions"]
            for marker in (personal.AUTO_CONNECTION_VERSION, personal.CONNECTION_CONTENT_VERSION):
                if marker not in versions:
                    versions.append(marker)
            return entry

        monkeypatch.setattr(phone, "desktop_capabilities", extended)
        assert collecting.wait(6)
        assert daemon.publish_event("phone_event", {"ticket": "during-book-read"})
        assert events.get(timeout=5) == ("status", {"test": "during-book-read"})
        release.set()
        first = tokens.get(timeout=6)
        assert service._gui_connection_saved_book()["sequence"] == 1

        with guard:
            moved = tmp_path / "same-primary-bytes"
            moved.write_bytes(text)
            moved.chmod(0o600)
            os.replace(moved, path)
            native_book["sequence"] = 2
        second = tokens.get(timeout=6)
        assert second != first and service._gui_connection_saved_book()["sequence"] == 2

        daemon.close()
        daemon = run_daemon()
        assert tokens.get(timeout=8) not in {first, second}
        assert service._gui_connection_saved_book()["sequence"] == 2
        assert path.read_bytes() == text
    finally:
        release.set()
        proxy.stop()
        if sender.is_alive():
            sender.join(timeout=4)
        daemon.close()


@pytest.mark.parametrize("mode, transport", [("two_way", "wifi"), ("phone_import", "bluetooth")])
def test_local_reader_starts_only_after_advertisement_and_exact_settings_ack(tmp_path, monkeypatch, mode, transport):
    phone_id = "ffffffff-ffff-4fff-bfff-ffffffffffff"
    service, peer, reader, _, _ = connection_automation_fixture(tmp_path, monkeypatch, transport, peer_id=phone_id)
    assert all(personal.CONNECTION_CONTENT_VERSION not in item["versions"]
               for item in reader.last_capabilities["items"].values())
    service.native_connection_content_batch_ready = lambda offer: pytest.fail(f"Unexpected batch offer: {offer}")
    offers = []
    service.native_connection_content_initial_ready = offers.append
    source = {"book_source": "a" * 64, "sequence": 1, "sha256": "b" * 64}
    service.native_actor_book_source = lambda: source["book_source"]
    service.native_actor_saved_book = lambda: source
    capabilities = phone.desktop_capabilities

    def extended(*args, **kwargs):
        values = capabilities(*args, **kwargs)
        for module in ("notes", "tasks"):
            versions = values["items"][f"personal_{module}_sync"]["versions"]
            if transport == "bluetooth" and 14 in versions:
                versions.remove(14)
            versions.append(personal.CONNECTION_CONTENT_VERSION)
        return values

    monkeypatch.setattr(phone, "desktop_capabilities", extended)
    peer["capabilities"] = extended()
    if mode == "phone_import":
        peer["grants"]["grants"]["personal_tasks_sync"] = False
    service.note_controls[reader]["capabilities.update"] = peer["capabilities"]
    service.note_controls[reader]["grants.update"] = peer["grants"]
    reader.last_grants = json.loads(json.dumps(peer["local_grants"]))
    preferences = service.store.change_shared_setting(phone_id, peer["static_public"], "content_mode", mode)
    echo = shared.merge(shared.create(phone_id), preferences, phone_id, service.store.identity["device_id"])
    service._payload(peer, reader, message(echo))
    settings = next(frame for frame in reversed(reader.sent) if frame.get("kind") == shared.KIND)

    def tick(*, retry=False):
        if retry:
            service.connection_content_start_retries[reader] = 0
        service._pump_gui_connection_content_start(peer, reader)

    def acknowledge(frame, status="accepted"):
        service._payload(peer, reader, {"type": "ack", "message_id": frame["message_id"], "status": status, "error": "none"})

    tick()
    assert reader not in service.connection_content_sent_starts
    reader.last_capabilities = extended(service.store.next_revision("capabilities.update"))
    tick()
    assert reader not in service.connection_content_sent_starts
    acknowledge(settings)
    with sqlite3.connect(service.store.database_path) as db:
        db.execute("""CREATE TRIGGER fail_start BEFORE INSERT ON meta WHEN NEW.key LIKE 'personal_run:%'
                      BEGIN SELECT RAISE(ABORT,'synthetic start rollback'); END""")
    tick(retry=True)
    assert reader not in service.gui_connection_started
    assert reader not in service.connection_content_sent_starts
    with sqlite3.connect(service.store.database_path) as db:
        db.execute("DROP TRIGGER fail_start")

    def fail_request(frame):
        run_id = frame["body"]["body"]["run_id"]
        assert service.store._personal_run_record(phone_id, run_id)["connection_content_start"]["frame"] == frame
        raise OSError("synthetic request writer failure")

    with monkeypatch.context() as failed:
        failed.setattr(reader, "send", fail_request)
        tick(retry=True)
    pending = service.connection_content_sent_starts[reader]
    wire = pending["frame"]
    request = wire["body"]["body"]
    assert wire["body"]["content_mode"] == mode and wire["expires_ms"] - wire["created_ms"] == 3_600_000
    assert request["format"] == (14 if mode == "two_way" else 3)
    assert request["modules"] == (["notes", "tasks"] if mode == "two_way" else ["notes"])
    acknowledge(wire)
    assert not pending["confirmed"]
    tick()
    assert reader.sent[-1] != wire
    tick(retry=True)
    assert reader.sent[-1] == wire
    with sqlite3.connect(service.store.database_path) as db:
        db.execute("""CREATE TRIGGER fail_ack BEFORE UPDATE ON meta WHEN NEW.key LIKE 'personal_run:%'
                      BEGIN SELECT RAISE(ABORT,'synthetic ACK rollback'); END""")
    acknowledge(wire)
    assert not pending["confirmed"]
    assert not service.store._personal_run_record(phone_id, request["run_id"])["connection_content_start"]["ack_received"]
    with sqlite3.connect(service.store.database_path) as db:
        db.execute("DROP TRIGGER fail_ack")
    service.connections.pop(phone_id)
    acknowledge(wire, "duplicate")
    assert not pending["confirmed"]
    service.connections[phone_id] = reader
    tick(retry=True)
    assert reader.sent[-1] == wire
    acknowledge(wire, "duplicate")
    assert pending["confirmed"]
    assert service.store._personal_run_record(phone_id, request["run_id"])["connection_content_start"]["ack_received"]
    assert service.store.scoped_run_reference(phone_id, peer["static_public"], request["run_id"]) is None
    sent = len(reader.sent)
    tick(retry=True)
    assert len(reader.sent) == sent
    offer, = offers
    assert offer["before"] == source["sha256"] and offer["request"] == request and offer["messageId"] == wire["message_id"]
    descriptor = _descriptor(RAW, "pc-original.png")
    records, originals = [], []
    if mode == "two_way":
        value = {"title": "Organizer note", "text": "", "html": "", "notebook_id": "", "symbol": "note",
                 "created_ms": 1, "modified_ms": 2, "attachments": [descriptor], "origin_app": "organizer"}
        records.append({"kind": "note", "id": "pc-note", "state": "live", "clock": [
            {"actor_id": service.store.identity["device_id"], "counter": 1}],
            "hash": personal.projection_hash(value), "modified_ms": 2, "value": value})
        originals.append({"sha256": descriptor["sha256"], "data": "data:image/png;base64," + base64.b64encode(RAW).decode()})
    entities = {record["kind"] + "\0" + record["id"]: {field: record[field] for field in ("state", "clock", "hash", "modified_ms")}
                for record in records}
    native_book = {"personalSync": {"entities": entities}}
    service.native_actor_producer_book = lambda: NativeProducerBookSnapshot(source["book_source"], source["sequence"],
        source["sha256"], book_hash(native_book), json.dumps(native_book))
    initial = {"format": request["format"], "run_id": request["run_id"], "batch_id": str(uuid.uuid4()),
               "sequence": 0, "last": True, "reply": False, "records": records, "records_hash": personal.records_hash(records)}
    with pytest.raises(PermissionError, match="unused current offer"):
        service.queue_gui_connection_content_initial(phone_id, offer["messageId"], "bad", offer["before"], [initial], originals)
    service.queue_gui_connection_content_initial(phone_id, offer["messageId"], offer["token"], offer["before"], [initial], originals)
    plan = service.connection_content_gui_batches[reader]
    initial_frame, = plan.frames
    assert service.store.outbox_message(phone_id, initial_frame["message_id"]) is None
    service._pump_gui_connection_content_batches(peer, reader)
    assert reader.sent[-1] == initial_frame and initial_frame["body"]["body"] == initial
    acknowledge(initial_frame)
    if originals:
        with sqlite3.connect(service.store.database_path) as db:
            data = service.store._load_attachment_metadata(db, phone_id, request["run_id"], False,
                initial["records_hash"], descriptor["sha256"], "outgoing")
        assert data["size"] == len(RAW) and data["transport_policy"] == "connection_only"
    plan.next_attempt = 0
    service._pump_gui_connection_content_batches(peer, reader)
    assert len(offers) == 1 and service.store.personal_success(phone_id) is None


@pytest.mark.parametrize("case", ["saved", "saved_as_initiator", "saved_automatic", "reader_changed", "restore", "independent_save",
                                  "reader_changed_at_replace", "expired_at_replace", "primary_changed_at_replace",
                                  "empty", "empty_as_initiator", "empty_ack_rollback", "empty_receipt_rollback",
                                  "empty_book_changed", "empty_reader_changed", "empty_projection",
                                  "empty_projection_document_edit", "empty_projection_reader_lost",
                                  "daemon_saved", "daemon_reader_lost", "daemon_receipt_failed",
                                  "daemon_gui_saved", "daemon_gui_reply_lost", "daemon_gui_receipt_failed",
                                  "daemon_gui_outcome_unknown", "daemon_gui_offer", "daemon_gui_reply", "daemon_gui_initial",
                                  "initial_projection", "initial_projection_reader_lost"])
def test_full_import_batch_rechecks_the_native_writer_and_exact_book(tmp_path, monkeypatch, case, request):
    native = native_store(tmp_path, monkeypatch)
    daemon_initial = case == "daemon_gui_initial"
    initial_projection = case.startswith("initial_projection") or daemon_initial
    initiator = initial_projection or case in {"saved_as_initiator", "empty_as_initiator"}
    empty = case.startswith("empty")
    mode = "two_way" if case == "empty_as_initiator" else "phone_import"
    projection = case.startswith("empty_projection")
    outgoing_task = case in {"saved_automatic", "daemon_gui_reply"} or projection or initial_projection
    modules = ["notes", "tasks"] if outgoing_task else ["notes"]
    phone_id = "ffffffff-ffff-4fff-bfff-ffffffffffff" if initiator else None
    service, peer, reader, _, _ = connection_automation_fixture(tmp_path / "phone", monkeypatch, "wifi", peer_id=phone_id)
    peer_id, public = peer["device_id"], peer["static_public"]
    capabilities = phone.desktop_capabilities

    def extended(*args, **kwargs):
        current = capabilities(*args, **kwargs)
        for module in modules:
            current["items"][f"personal_{module}_sync"]["versions"].append(personal.CONNECTION_CONTENT_VERSION)
        return current

    monkeypatch.setattr(phone, "desktop_capabilities", extended)
    peer["capabilities"] = extended()
    service.note_controls[reader]["capabilities.update"] = peer["capabilities"]
    reader.last_capabilities = extended(service.store.next_revision("capabilities.update"))
    reader.last_grants = json.loads(json.dumps(peer["local_grants"]))
    preferences = service.store.change_shared_setting(peer_id, public, "content_mode", mode)
    echo = shared.merge(shared.create(peer_id), preferences, peer_id, service.store.identity["device_id"])
    service._payload(peer, reader, message(echo))
    settings_wire = next(frame for frame in reversed(reader.sent) if frame.get("kind") == shared.KIND)
    service._payload(peer, reader, {"type": "ack", "message_id": settings_wire["message_id"],
                                    "status": "accepted", "error": "none"})
    digest = shared.connection_content_hash(preferences)

    current = {"notizen": [{"id": "phone-note", "titel": "Before"}], "personalSync": {"applied_batches": []}}
    if projection or initial_projection:
        current["aufgaben"] = [{"id": "local-task", "titel": "Organizer task"}]
        current["personalSync"].update(entities={}, counter=0)
    before = json.dumps(current)
    password = "synthetic-full-import-writer"
    encrypted, dek, dek_id, wrapper = native.daten_huelle_anlegen(before, password)
    path = tmp_path / "daten.json"
    monkeypatch.setattr(native, "daten_datei", lambda: str(path))
    monkeypatch.setattr(native, "erinnerungsdaten_schreiben", lambda **_kwargs: True)
    native.speichere_text(encrypted)
    original = path.read_bytes()
    lease = native.BaumSyncSnapshot()
    lease.ack = hashlib.sha256(before.encode()).hexdigest()
    owner = NativeBookOwnerScope()
    owner.set_ready(True)
    binding = ("synthetic-full-import-book", True)
    observed_before = owner.record_saved(*binding, lease.ack)
    responses = []
    window = SimpleNamespace(_organizer_vertraut=lambda: True, _darf_schreiben=lambda: True,
        _kennwort=password, _daten_dek=dek, _daten_dek_kennung=dek_id, _daten_umschlag=wrapper,
        _aktuelle_daten=current, _daten_sperre=threading.RLock(), _speicher_auftraege=queue.Queue(),
        _gesperrt=False, _ladefehler="", _telefon=service, _baum_sync_snapshot=lease,
        _notes_actor_book_owner=owner, _telefon_actor_buchbindung=lambda: binding,
        _notes_actor_saved_data=(observed_before["book_source"], observed_before["sequence"], book_hash(current)),
        _journal_snapshot=lambda _reason: None, antwort=lambda callback, args: responses.append((callback, args)))
    for name in ("_vielleicht_verschluesseln", "_telefon_actor_buchquelle", "_telefon_actor_buchnachweis",
                 "_telefon_actor_producer_buch", "_telefon_connection_primary_witness"):
        setattr(window, name, MethodType(getattr(native.Fenster, name), window))
    service.native_actor_book_source = window._telefon_actor_buchquelle
    service.native_actor_saved_book = window._telefon_actor_buchnachweis
    service.native_actor_producer_book = window._telefon_actor_producer_buch
    run_id = str(uuid.uuid4())

    if daemon_initial:
        import magnolie_hintergrund as background
        from magnolie_phone_screen_local import peer_pidfd_available

        if not peer_pidfd_available():
            pytest.skip("Kernel does not provide an exact Unix peer pidfd")
        monkeypatch.setattr(background, "data_directory", lambda: str(tmp_path))
        socket_path = str(tmp_path / "socket" / "background.sock")
        daemon = background.IPCServer(None, socket_path, phone_backend=service).start()
        request.addfinalizer(daemon.close)
        initial_events = []
        proxy = background.PhoneServiceProxy(socket_path, callback=lambda event, offer: initial_events.append((event, offer)))
        request.addfinalizer(proxy.stop)
        proxy.native_actor_book_source = window._telefon_actor_buchquelle
        proxy.native_actor_producer_guard = lambda: window._daten_sperre
        proxy.native_connection_primary = window._telefon_connection_primary_witness
        window._telefon = proxy
        service.native_actor_producer_book = None
        daemon.configure_connection_content(service)
        background.ipc_request("gui_subscribe", {"subscriber": proxy._subscriber}, socket_path)
        assert proxy.set_visible(True) and proxy.set_ready(True) and proxy.prove_connection_book()
        initial_cursor = background.ipc_request("event_cursor", path=socket_path)["cursor"]

        def poll_initial():
            return background.ipc_request("poll_events", {"after": initial_cursor, "timeout": 0,
                "subscriber": proxy._subscriber}, socket_path)["events"]

    def wrapped(kind, body):
        return dict(message({"format": 1, "content_mode": mode, "settings_sha256": digest,
                             "kind": kind, "body": body}), kind=personal.CONNECTION_DATA_KIND)

    def exchange(kind, body):
        packet = wrapped(kind, body)
        if kind == "personal_sync.request":
            with service.lock:
                service._connection_content_start_authority(peer, reader, packet, from_phone=True)
        first_output = len(reader.sent)
        service._payload(peer, reader, packet)
        ack = reader.sent[first_output]
        assert ack["message_id"] == packet["message_id"] and ack["status"] == "accepted", ack
        return packet

    def acknowledge(frame, status="accepted"):
        service._payload(peer, reader, {"type": "ack", "message_id": frame["message_id"], "status": status, "error": "none"})

    start = {"format": 3, "run_id": run_id, "trigger": "auto_connection", "modules": modules}
    if initiator:
        if daemon_initial:
            service._pump_gui_connection_content_start(peer, reader)
            request_frame = reader.sent[-1]
            assert request_frame["body"]["kind"] == "personal_sync.request"
            run_id = request_frame["body"]["body"]["run_id"]
            assert not poll_initial()
        else:
            request_frame = wrapped("personal_sync.request", start)
            service._send_connection_content_start(peer, reader, request_frame)
        acknowledge(request_frame)
    else:
        exchange("personal_sync.request", start)
    wire_format = request_frame["body"]["body"]["format"] if daemon_initial else 3
    attachment = _descriptor(RAW, "phone.png")
    note = {"title": "Phone edit", "text": "Changed", "html": "", "notebook_id": "", "symbol": "note",
            "created_ms": 1, "modified_ms": 2, "attachments": [attachment]}
    if wire_format == personal.PROVENANCE_FORMAT:
        note["origin_app"] = "notes"
    record = {"kind": "note", "id": "phone-note", "state": "live", "clock": [{"actor_id": peer_id, "counter": 1}],
              "hash": personal.projection_hash(note), "modified_ms": 2, "value": note}
    records = [] if empty else [record]
    input_batch = {"format": wire_format, "run_id": run_id, "batch_id": str(uuid.uuid4()),
        "sequence": 0, "last": True, "reply": initiator, "records": records, "records_hash": personal.records_hash(records)}
    local_task = {"title": "Organizer task", "note": "", "due": "", "priority": 2, "completed": False,
                  "remind": False, "lead_days": 0, "reminder_minute": 480, "created_ms": 1, "modified_ms": 2,
                  "uid": "local-task-uid", "parent_uid": "", "order": 0}
    if wire_format == personal.PROVENANCE_FORMAT:
        local_task["origin_app"] = "organizer"
    task_record = {"kind": "task", "id": "local-task", "state": "live", "clock": [
        {"actor_id": service.store.identity["device_id"], "counter": 1}],
        "hash": personal.projection_hash(local_task), "modified_ms": 2, "value": local_task}
    outgoing_records = [task_record] if outgoing_task else []
    reply_body = {"format": wire_format, "run_id": run_id, "batch_id": str(uuid.uuid4()),
        "sequence": 0, "last": True, "reply": not initiator,
        "records": outgoing_records, "records_hash": personal.records_hash(outgoing_records)}
    output_batch = wrapped("personal_sync.batch", reply_body)
    if initiator:
        premature = wrapped("personal_sync.batch", input_batch)
        service._payload(peer, reader, premature)
        assert reader.sent[-1]["error"] == "not_granted" and not service.store.received_matches(peer_id, premature)
        if initial_projection:
            initial_offers = []
            if not daemon_initial:
                service.native_connection_content_batch_ready = lambda _offer: None
                service.native_connection_content_initial_ready = initial_offers.append
            service._pump_gui_connection_content_start(peer, reader)
            if daemon_initial:
                item, = [item for item in poll_initial() if item["event"] == "connection_content_offer"]
                assert set(item["payload"]) == {"ticket"}
                proxy._dispatch_connection_content_offer(item["payload"]["ticket"])
                (event, offer), = initial_events
                assert event == "personal_sync_connection_initial"
            else:
                offer, = initial_offers
            assert offer["messageId"] == request_frame["message_id"] and offer["before"] == lease.ack
            projected = json.loads(before)
            projected["personalSync"].update(actor_id=service.store.identity["device_id"], counter=1,
                entities={"task\0local-task": {field: task_record[field] for field in ("state", "clock", "hash", "modified_ms")}})
            projected["aufgaben"][0]["personalGeaendert"] = 2
            text = json.dumps(projected)
            native.Fenster.bei_nachricht(window, json.dumps({"cmd": "speichern", "id": 77, "text": text,
                "personalConnectionLauf": {"peer": peer_id, "messageId": offer["messageId"], "token": offer["token"],
                                           "before": lease.ack, "initialProjection": True}}))
            assert window._speicher_auftraege.qsize() == 1
            with monkeypatch.context() as stage:
                if case == "initial_projection_reader_lost":
                    fsync = os.fsync

                    def retire_reader(fd):
                        fsync(fd)
                        if os.path.basename(os.readlink(f"/proc/self/fd/{fd}")).startswith(".magnolie-"):
                            service.connections.pop(peer_id, None)

                    stage.setattr(os, "fsync", retire_reader)
                window._speicher_auftraege.put(None)
                native.Fenster._speicher_lauf(window)
            ack = responses[-1][1]
            claim = service.store._personal_run_record(peer_id, run_id)["connection_content_start"]
            if case == "initial_projection_reader_lost":
                assert not ack["ok"] and path.read_bytes() == original and "initial_projection" not in claim
                return
            saved = window._telefon_actor_buchnachweis()
            assert ack["ok"] and ack["standSha256"] == hashlib.sha256(text.encode()).hexdigest()
            assert saved == dict(observed_before, sequence=observed_before["sequence"] + 1, sha256=ack["standSha256"])
            assert claim["initial_projection"] == {"before": observed_before, "after": saved}
            assert json.loads(native.daten_entschluesseln(path.read_text(), password)) == projected
            observed_before = saved  # The subsequent incoming Reply must follow this exact book.
            native.Fenster._personal_connection_reply(window, {"cmd": "telefon_personal_connection_content_initial",
                "kennung": peer_id, "messageId": offer["messageId"], "token": offer["token"], "sha256": saved["sha256"],
                "batches": [reply_body], "sources": []})
            plan = service.connection_content_gui_batches[reader]
            output_batch, = plan.frames
            service._pump_gui_connection_content_batches(peer, reader)
            service.native_connection_content_batch_ready = None  # The existing test explicitly drives the Reply handoff.
        else:
            service._send_connection_content_batches(peer, reader, [output_batch])
        assert reader.sent[-1] == output_batch
        acknowledge(output_batch)
    offered = []
    if case == "saved_automatic" or empty:
        service.native_connection_content_batch_ready = offered.append
    if empty:
        def application():
            return service.store._personal_run_record(peer_id, run_id)["connection_content_start"].get("application")

        with monkeypatch.context() as change:
            send_ack = reader.send

            def check_ack(frame):
                assert application() is None  # An observed writer call is not yet a durable ACK.
                send_ack(frame)
            change.setattr(reader, "send", check_ack)

            record_receipt = service.store.record_connection_content_book_save

            def during_receipt(peer_arg, final, token, authority, book_before, book_after, require_current):
                checks = 0

                def before_commit():
                    nonlocal checks
                    checks += 1
                    if checks == 2:
                        if case == "empty_receipt_rollback":
                            raise sqlite3.OperationalError("synthetic application rollback")
                        if case == "empty_book_changed":
                            other = owner.record_saved(*binding, lease.ack)
                            window._notes_actor_saved_data = (other["book_source"], other["sequence"], book_hash(current))
                        if case == "empty_reader_changed":
                            service.connections.pop(peer_id)
                    require_current()
                record_receipt(peer_arg, final, token, authority, book_before, book_after, before_commit)

            def fail_ack_record(*_args):
                raise sqlite3.OperationalError("synthetic batch ACK rollback")

            if case == "empty_ack_rollback":
                change.setattr(service.store, "mark_connection_content_batch_ack_written", fail_ack_record)
            elif case in {"empty_receipt_rollback", "empty_book_changed", "empty_reader_changed"}:
                change.setattr(service.store, "record_connection_content_book_save", during_receipt)
            final = exchange("personal_sync.batch", input_batch)

        held = case in {"empty_book_changed", "empty_reader_changed"}
        if held or case.endswith("_rollback"):
            assert application() is None
        else:
            assert application()["message_id"] == final["message_id"]
        if case.endswith("_rollback"):
            with pytest.raises(PermissionError, match="original native book receipt"):
                service._send_connection_content_batches(peer, reader, [output_batch])
            assert service.store.outbox_message(peer_id, output_batch["message_id"]) is None
        if case == "empty_receipt_rollback":
            handoff = service._connection_content_book_handoff(peer, reader, final)
            with pytest.raises(PermissionError, match="does not match"):
                service.prepare_connection_batch_save({"peer": peer_id, "messageId": final["message_id"],
                    "token": handoff["batch"]["commit_token"], "before": lease.ack},
                    before, observed_before["book_source"])
        if not held:
            service._payload(peer, reader, final)  # Exact replay may repair an interrupted commit.
            assert reader.sent[-1] == {"type": "ack", "message_id": final["message_id"],
                                       "status": "duplicate", "error": "none"}
            receipt = application()
            assert receipt["message_id"] == final["message_id"] and receipt["no_write"] is True
            assert receipt["before"] == receipt["after"] == observed_before
            service._payload(peer, reader, final)
            assert application() == receipt
            assert window._telefon_actor_buchnachweis() == observed_before
            if projection:
                assert path.read_bytes() == original
                projected = json.loads(before)
                projected["personalSync"].update(actor_id=service.store.identity["device_id"], counter=1,
                    entities={"task\0local-task": {field: task_record[field] for field in ("state", "clock", "hash", "modified_ms")}})
                projected["aufgaben"][0]["personalGeaendert"] = 2
                if case == "empty_projection_document_edit":
                    projected["aufgaben"][0]["titel"] = "Unrelated edit"
                text = json.dumps(projected)
                native.Fenster.bei_nachricht(window, json.dumps({"cmd": "speichern", "id": 1, "text": text,
                    "personalConnectionLauf": {"peer": peer_id, "messageId": final["message_id"], "token": receipt["token"],
                                               "before": lease.ack, "replyProjection": True}}))
                assert window._speicher_auftraege.qsize() == 1, responses
                with monkeypatch.context() as staged:
                    if case == "empty_projection_reader_lost":
                        fsync = os.fsync

                        def retire_reader(fd):
                            fsync(fd)
                            if os.path.basename(os.readlink(f"/proc/self/fd/{fd}")).startswith(".magnolie-"):
                                service.connections.pop(peer_id, None)

                        staged.setattr(os, "fsync", retire_reader)
                    window._speicher_auftraege.put(None)
                    native.Fenster._speicher_lauf(window)
                ack = responses[-1][1]
                if case != "empty_projection":
                    assert ack["ok"] is False and window._speicher_auftraege.empty()
                    assert path.read_bytes() == original and application() == receipt
                    return
                assert ack["ok"] and ack["standSha256"] == hashlib.sha256(text.encode()).hexdigest()
                saved = window._telefon_actor_buchnachweis()
                assert saved == dict(observed_before, sequence=observed_before["sequence"] + 1, sha256=ack["standSha256"])
                assert application() == dict(receipt, projection_after=saved)
                assert json.loads(native.daten_entschluesseln(path.read_text(), password)) == projected
                service._payload(peer, reader, final)
            if not initiator:
                offer = offered[-1]
                assert offer["connection_empty"] is True and offer["body"]["records"] == []
                assert offer["commit_token"] == receipt["token"] and offer["connection_book_sha256"] == lease.ack
                response_count = len(responses)
                native.Fenster._personal_connection_reply(window, {"cmd": "telefon_personal_connection_content_reply",
                    "kennung": peer_id, "messageId": final["message_id"], "token": receipt["token"],
                    "sha256": lease.ack, "batches": [reply_body], "sources": [], "oversized": int(projection)})
                assert len(responses) == response_count
                plan = service.connection_content_gui_batches[reader]
                service._pump_gui_connection_content_batches(peer, reader)
                assert reader.sent[-1] == plan.frames[0] and plan.frames[0]["body"]["body"] == reply_body
                acknowledge(plan.frames[0])
                plan.next_attempt = 0
                service._pump_gui_connection_content_batches(peer, reader)
                report_frame = reader.sent[-1]
                assert report_frame["body"]["kind"] == "personal_sync.report"
                report_body = report_frame["body"]["body"]
                assert report_body["state"] == ("partial" if projection else "complete")
                assert report_body["oversized_skipped"] == int(projection)
                assert report_body["sent"]["tasks"] == len(outgoing_records)
                assert not any(report_body["received"].values()) and not any(report_body["attachments"].values())
                assert service.store.personal_success(peer_id) is None
                acknowledge(report_frame)
                assert bool(service.store.personal_success(peer_id)) is not projection
                assert reader not in service.connection_content_gui_batches
                offers_before_replay = len(offered)
                service._payload(peer, reader, final)
                assert len(offered) == offers_before_replay
            else:
                assert not offered
        else:
            service._payload(peer, reader, final)
            assert reader.sent[-1]["status"] == "rejected" and application() is None
            assert not offered
        service._pump_connection_content_original_results(peer, reader)
        assert window._speicher_auftraege.empty()
        if not projection:
            assert path.read_bytes() == original
        assert not any(frame.get("body", {}).get("kind") == "personal_sync.attachment_result" for frame in reader.sent)
        return

    if case in {"daemon_gui_offer", "daemon_gui_reply"}:
        service.native_connection_content_batch_ready = lambda _offer: None
    final_batch = exchange("personal_sync.batch", input_batch)
    if case != "saved_automatic" and not daemon_initial:
        service._request_connection_content_originals(peer, reader, final_batch)
    request = reader.sent[-1]
    assert request["body"]["kind"] == "personal_sync.attachment_request"

    acknowledge(request)
    assert not offered
    exchange("personal_sync.attachment_chunk", {"format": 2, "run_id": run_id, "reply": initiator,
        "records_hash": personal.records_hash([record]), "sha256": attachment["sha256"], "index": 0,
        "data": base64.b64encode(RAW).decode("ascii")})
    handoff = service._connection_content_book_handoff(peer, reader, final_batch)
    token = handoff["batch"]["commit_token"]
    if case == "saved_automatic":
        offer, = offered
        assert offer["connection_content_mode"] == "phone_import" and "content_scope" not in offer
        assert offer["connection_book_sha256"] == lease.ack and offer["pending_message_id"] == final_batch["message_id"]
        assert offer["commit_token"] == token and offer["body"]["requested_modules"] == modules
        assert offer["body"]["attachment_data"] == handoff["originals"]
    assert not service.commit_personal_sync(peer_id, final_batch["message_id"], token, True)

    def send_result():
        service._send_connection_content_original_results(peer, reader, final_batch)

    with pytest.raises(PermissionError, match="native saved book receipt"):
        send_result()
    service._pump_connection_content_original_results(peer, reader)
    assert not any(frame.get("kind") == personal.CONNECTION_DATA_KIND and frame["body"]["kind"] == "personal_sync.attachment_result"
                   for frame in reader.sent)
    original_bytes = handoff["originals"][attachment["sha256"]]
    candidate = {"notizen": [{"id": "phone-note", "titel": note["title"],
                              "anhaenge": [{"id": attachment["attachment_id"], "daten": original_bytes}]}],
                 "personalSync": {"applied_batches": [token]}}
    if initial_projection:
        candidate = projected | candidate
        candidate["personalSync"] = projected["personalSync"] | candidate["personalSync"]
    if case in {"saved_automatic", "daemon_gui_reply"}:
        candidate["aufgaben"] = [{"id": "local-task", "titel": local_task["title"]}]
        candidate["personalSync"]["entities"] = {
            "task\0local-task": {field: task_record[field] for field in ("state", "clock", "hash", "modified_ms")}}
    payload = {"cmd": "speichern", "id": 1, "text": json.dumps(candidate),
               "personalConnectionLauf": {"peer": peer_id, "messageId": final_batch["message_id"], "token": token, "before": lease.ack}}
    if case.startswith("daemon_") and not daemon_initial:
        import magnolie_hintergrund as background
        from magnolie_phone_screen_local import peer_pidfd_available

        if not peer_pidfd_available():
            pytest.skip("Kernel does not provide an exact Unix peer pidfd")
        monkeypatch.setattr(background, "data_directory", lambda: str(tmp_path))
        socket_path = str(tmp_path / "socket" / "background.sock")
        daemon = background.IPCServer(None, socket_path, phone_backend=service).start()
        proxy = background.PhoneServiceProxy(socket_path)
        proxy.native_actor_book_source = window._telefon_actor_buchquelle
        proxy.native_actor_producer_guard = lambda: window._daten_sperre
        proxy.native_connection_primary = window._telefon_connection_primary_witness
        if case in {"daemon_gui_offer", "daemon_gui_reply"}:
            service.native_connection_content_batch_ready = None
            daemon.configure_connection_content(service)
        else:
            service.native_connection_saved_book = lambda: daemon.connection_saved_book(service)
        try:
            background.ipc_request("gui_subscribe", {"subscriber": proxy._subscriber}, socket_path)
            assert proxy.set_visible(True) and proxy.set_ready(True)
            witness = proxy.prove_connection_book()
            assert service._gui_connection_saved_book() == observed_before
            stored = window._vielleicht_verschluesseln(payload["text"])
            source, claim = observed_before["book_source"], payload["personalConnectionLauf"]

            if case == "daemon_gui_offer":
                received = []
                proxy.callback = lambda event, offer: received.append((event, offer))
                cursor = background.ipc_request("event_cursor", path=socket_path)["cursor"]

                def next_offer(after):
                    service._advance_incoming_connection_content(peer, reader)
                    polled = background.ipc_request("poll_events", {"after": after, "timeout": 0,
                        "subscriber": proxy._subscriber}, socket_path)
                    item, = [item for item in polled["events"] if item["event"] == "connection_content_offer"]
                    assert set(item["payload"]) == {"ticket"}
                    return polled["cursor"], item["payload"]["ticket"]

                cursor, offer_ticket = next_offer(cursor)
                with pytest.raises(background.IPCError, match="offer is unavailable"):
                    background.ipc_request("phone_connection_content_offer",
                        {"subscriber": "a" * 32, "ticket": offer_ticket}, socket_path)
                replacement_reader = type("ReplacementReader", (), {"reader_nonce": b"x" * 32})()
                service.connections[peer_id] = replacement_reader
                try:
                    with pytest.raises(background.IPCError, match="original connection content offer was replaced"):
                        proxy._dispatch_connection_content_offer(offer_ticket)
                finally:
                    service.connections[peer_id] = reader
                assert not received
                with pytest.raises(background.IPCError, match="offer is unavailable"):
                    proxy._dispatch_connection_content_offer(offer_ticket)

                _, new_ticket = next_offer(cursor)
                assert new_ticket != offer_ticket
                proxy._dispatch_connection_content_offer(new_ticket)
                (event, offer), = received
                assert event == "personal_sync"
                assert offer["pending_message_id"] == final_batch["message_id"] and offer["commit_token"] == token
                assert offer["body"]["attachment_data"] == handoff["originals"]
                with pytest.raises(background.IPCError, match="offer is unavailable"):
                    proxy._dispatch_connection_content_offer(new_ticket)

            def commit(ciphertext):
                with window._daten_sperre:
                    return proxy.write_connection_book(source, witness, claim, before, payload["text"], ciphertext)

            if case.endswith("receipt_failed"):
                def fail_receipt(*_args, **_kwargs):
                    raise sqlite3.OperationalError("synthetic receipt failure after daemon Replace")
                monkeypatch.setattr(service.store, "record_connection_content_book_save", fail_receipt)
            if case.startswith("daemon_gui_"):
                window._telefon = proxy
                if case == "daemon_gui_reply_lost":
                    write_message = background._write_message

                    def drop_reply(connection, value, *args):
                        if value.get("ok") is True and (value.get("result") or {}).get("receipt") is True:
                            connection.shutdown(socket.SHUT_WR)
                            raise BrokenPipeError("synthetic lost daemon SaveACK")
                        return write_message(connection, value, *args)

                    monkeypatch.setattr(background, "_write_message", drop_reply)
                if case == "daemon_gui_outcome_unknown":
                    unrelated = window._vielleicht_verschluesseln(json.dumps({"notizen": [{"id": "another-book"}]}))

                    def lose_primary(*_args):
                        native.speichere_text(unrelated)
                        raise background.IPCError("synthetic lost outcome at another primary")

                    monkeypatch.setattr(proxy, "write_connection_book", lose_primary)
                native.Fenster.bei_nachricht(window, json.dumps(payload))
                assert window._speicher_auftraege.qsize() == 1
                window._speicher_auftraege.put(None)
                native.Fenster._speicher_lauf(window)
                ack, = [value for callback, value in responses if callback == "App.gespeichert"]
                run = service.store._personal_run_record(peer_id, run_id)
                receipt = run["connection_content_start"].get("application")
                if case == "daemon_gui_outcome_unknown":
                    assert ack["ok"] is False and window._ladefehler
                    assert receipt is None and path.read_text() == unrelated
                    assert window._aktuelle_daten == current
                    return
                assert ack["ok"] is True and ack["committed"] is True
                assert ack["repairPending"] is (case not in {"daemon_gui_saved", "daemon_gui_offer", "daemon_gui_reply"})
                assert native.daten_entschluesseln(path.read_text(), password) == payload["text"]
                saved = window._telefon_actor_buchnachweis()
                assert saved == dict(observed_before, sequence=observed_before["sequence"] + 1,
                                     sha256=ack["standSha256"])
                assert window._aktuelle_daten == candidate
                if case == "daemon_gui_receipt_failed":
                    assert receipt is None
                else:
                    assert receipt["after"] == saved
                if case == "daemon_gui_reply":
                    reply_command = {"cmd": "telefon_personal_connection_content_reply", "kennung": peer_id,
                                     "messageId": final_batch["message_id"], "token": token,
                                     "sha256": saved["sha256"], "sources": []}
                    changed = dict(local_task, title="A draft which was never saved")
                    changed_record = dict(task_record, value=changed, hash=personal.projection_hash(changed))
                    for unapproved in (changed_record, record):
                        rejected = dict(reply_body, records=[unapproved], records_hash=personal.records_hash([unapproved]))
                        native.Fenster._personal_connection_reply(window, dict(reply_command, batches=[rejected]))
                        assert responses[-1][0] == "App.personalSyncFehler"
                        assert reader not in service.connection_content_gui_batches

                    previous_responses = len(responses)
                    native.Fenster._personal_connection_reply(window, dict(reply_command, batches=[reply_body]))
                    assert len(responses) == previous_responses
                    plan = service.connection_content_gui_batches[reader]
                    reply_frame, = plan.frames
                    assert reply_frame["body"]["body"]["records"] == [task_record]
                    service._pump_gui_connection_content_batches(peer, reader)
                    assert service.store.outbox_message(peer_id, reply_frame["message_id"]) is None
                    send_result()
                    original_result = reader.sent[-1]
                    assert original_result["body"]["kind"] == "personal_sync.attachment_result"
                    acknowledge(original_result)
                    service._pump_gui_connection_content_batches(peer, reader)
                    assert reader.sent[-1] == reply_frame
                    acknowledge(reply_frame)
                    plan.next_attempt = 0
                    service._pump_gui_connection_content_batches(peer, reader)
                    report = reader.sent[-1]
                    assert report["body"]["kind"] == "personal_sync.report"
                    counts = report["body"]["body"]
                    assert counts["sent"]["tasks"] == counts["received"]["notes"] == 1
                    assert counts["sent"]["notes"] == 0 and counts["attachments"]["bytes"] == len(RAW)
                    assert service.store.personal_success(peer_id) is None
                    acknowledge(report)
                    assert service.store.personal_success(peer_id)["trigger"] == "auto_connection"
                return

            if case == "daemon_saved":
                wrong_key, *_ = native.daten_huelle_anlegen(payload["text"], password)
                with pytest.raises(background.IPCError, match="rejected"):
                    commit(wrong_key)
                assert path.read_bytes() == original
            if case == "daemon_reader_lost":
                fsync = os.fsync
                staged_files = []

                def lose_reader_after_stage(fd):
                    fsync(fd)
                    staged_path = os.readlink(f"/proc/self/fd/{fd}")
                    if os.path.dirname(staged_path) == str(tmp_path) and os.path.basename(staged_path).startswith(".magnolie-"):
                        staged_files.append(staged_path)
                        assert path.read_bytes() == original
                        service.connections[peer_id] = SimpleNamespace(reader_nonce="new-reader")

                monkeypatch.setattr(os, "fsync", lose_reader_after_stage)
                with pytest.raises(background.IPCError, match="rejected"):
                    commit(stored)
                assert len(staged_files) == 1 and not os.path.exists(staged_files[0])
                run = service.store._personal_run_record(peer_id, run_id)
                assert path.read_bytes() == original and run["connection_content_start"].get("application") is None
                return
            outcome = commit(stored)
            assert outcome["committed"] is True and outcome["receipt"] is (case == "daemon_saved")
            saved_book = outcome["saved_book"]
            assert saved_book == dict(observed_before, sequence=observed_before["sequence"] + 1,
                                      sha256=hashlib.sha256(payload["text"].encode()).hexdigest())
            assert path.read_bytes() == stored.encode()
            assert native.daten_entschluesseln(path.read_text(), password) == payload["text"]
            with pytest.raises(background.IPCError, match="rejected"):
                commit(stored)
            receipt = service.store._personal_run_record(peer_id, run_id)["connection_content_start"].get("application")
            if case == "daemon_receipt_failed":
                assert receipt is None
                with pytest.raises(PermissionError):
                    send_result()
                assert not any(frame.get("body", {}).get("kind") == "personal_sync.attachment_result" for frame in reader.sent)
            else:
                assert receipt == {"message_id": final_batch["message_id"], "token": token,
                                   "before": observed_before, "after": saved_book}
                send_result()
                assert reader.sent[-1]["body"]["kind"] == "personal_sync.attachment_result"
            return
        finally:
            proxy.stop()
            daemon.close()
    native.Fenster.bei_nachricht(window, json.dumps(payload))
    assert window._speicher_auftraege.qsize() == 1, responses
    if case == "reader_changed":
        service.connections.pop(peer_id)
    elif case == "restore":
        service.personal_sync_available = lambda: False
    elif case == "independent_save":
        newer = owner.record_saved(*binding, lease.ack)  # Same bytes, a different native writer sequence.
        window._notes_actor_saved_data = (newer["book_source"], newer["sequence"], book_hash(current))
    changes_at_replace = []
    if case == "primary_changed_at_replace":
        alternate = tmp_path / "restored"
        alternate.write_bytes(original)
        alternate.chmod(0o600)
        restored_inode = alternate.stat().st_ino
    if case.endswith("_at_replace"):
        fsync = os.fsync

        def change_after_staging(fd):
            fsync(fd)
            staged = os.readlink(f"/proc/self/fd/{fd}")
            if os.path.dirname(staged) != str(tmp_path) or not os.path.basename(staged).startswith(".magnolie-"):
                return
            changes_at_replace.append(staged)
            assert path.read_bytes() == original
            if case == "reader_changed_at_replace":
                replacement = SimpleNamespace(reader_nonce="replacement-reader")
                service.connections[peer_id] = replacement
            elif case == "primary_changed_at_replace":
                os.replace(alternate, path)
            else:
                monkeypatch.setattr(phone, "now_ms", lambda: handoff["deadline"])

        monkeypatch.setattr(os, "fsync", change_after_staging)
    window._speicher_auftraege.put(None)
    worker = threading.Thread(target=native.Fenster._speicher_lauf, args=(window,), daemon=True)
    worker.start()
    worker.join(timeout=15)
    assert not worker.is_alive()
    if case.endswith("_at_replace"):
        assert len(changes_at_replace) == 1 and not os.path.exists(changes_at_replace[0])
    ack, = [result for callback, result in responses if callback == "App.gespeichert" and result["id"] == 1]
    application = service.store._personal_run_record(peer_id, run_id)["connection_content_start"].get("application")
    if case.startswith("saved") or initial_projection:
        assert ack["committed"] is True and native.daten_entschluesseln(path.read_text(), password) == payload["text"]
        assert application == {"message_id": final_batch["message_id"], "token": token, "before": observed_before,
                               "after": window._telefon_actor_buchnachweis()}
        assert application["after"]["sha256"] == ack["standSha256"]
        assert base64.b64decode(json.loads(native.daten_entschluesseln(path.read_text(), password))
                                ["notizen"][0]["anhaenge"][0]["daten"].split(",", 1)[1]) == RAW
        with pytest.raises(PermissionError, match="already saved"):
            service._connection_content_book_handoff(peer, reader, final_batch)
        zero = dict.fromkeys(("notes", "tasks", "notebooks"), 0)
        report = {"format": wire_format, "run_id": run_id, "state": "complete", "trigger": "auto_connection", "transport": "wifi",
                  "sent": dict(zero, notes=int(initiator), tasks=0 if initiator else len(outgoing_records)),
                  "received": dict(zero, notes=int(not initiator), tasks=len(outgoing_records) if initiator else 0),
                  "conflicts": 0, "attachments_omitted": 0, "oversized_skipped": 0, "started_ms": 1, "finished_ms": 2, "error": "none",
                  "deletions": dict.fromkeys(("pending", "deleted", "restored", "conflicts", "blocked"), 0) |
                      {"trash": dict(zero, attachments=0)},
                  "attachments": {"declared": int(initiator), "sent": int(initiator), "requested": int(not initiator),
                                  "received": int(not initiator), "reused": 0, "preserved": 0, "failed": 0,
                                  "bytes": 0 if initiator else len(RAW)}}
        remote_report = wrapped("personal_sync.report", report)

        def reject_early_report(error):
            assert service.store.personal_success(peer_id) is None
            if initiator:
                service._payload(peer, reader, remote_report)
                assert reader.sent[-1]["error"] == "not_granted" and not service.store.received_matches(peer_id, remote_report)
            else:
                with pytest.raises(PermissionError, match=error):
                    service._send_connection_content_report(peer, reader, final_batch, report)

        if not initiator:
            reject_early_report("outgoing batch ACKs")
            with pytest.raises(PermissionError, match="incoming original results"):
                service._send_connection_content_batches(peer, reader, [output_batch])
            assert service.store.outbox_message(peer_id, output_batch["message_id"]) is None
            if case == "saved_automatic":
                changed_value = dict(local_task, title="Unrelated draft")
                changed_record = dict(task_record, value=changed_value, hash=personal.projection_hash(changed_value))
                changed_body = dict(reply_body, records=[changed_record], records_hash=personal.records_hash([changed_record]))
                with pytest.raises(PermissionError, match="saved projection"):
                    service.queue_gui_connection_content_reply(peer_id, final_batch["message_id"], token,
                        ack["standSha256"], [changed_body], [])
                response_count = len(responses)
                native.Fenster._personal_connection_reply(window, {"cmd": "telefon_personal_connection_content_reply",
                    "kennung": peer_id, "messageId": final_batch["message_id"], "token": token,
                    "sha256": ack["standSha256"], "batches": [reply_body], "sources": [], "conflicts": 1})
                assert len(responses) == response_count
                plan = service.connection_content_gui_batches[reader]
                assert plan.frames[0]["body"]["body"] == reply_body
                service._pump_gui_connection_content_batches(peer, reader)
                assert service.store.outbox_message(peer_id, plan.frames[0]["message_id"]) is None
        else:
            reject_early_report("original results")
        def fail_result_write(frame):
            assert frame["body"]["kind"] == "personal_sync.attachment_result"
            assert service.store.outbox_message(peer_id, frame["message_id"]) == frame
            raise OSError("synthetic result writer failure")

        with monkeypatch.context() as failure:
            failure.setattr(reader, "send", fail_result_write)
            if case == "saved_automatic":
                service._pump_connection_content_original_results(peer, reader)
            else:
                with pytest.raises(OSError, match="result writer failure"):
                    send_result()
        staged = service.store.next_connection_content_original_result(peer_id, handoff["authority"], run_id)
        acknowledge(staged)
        assert service.store.next_connection_content_original_result(peer_id, handoff["authority"], run_id) == staged
        if case == "saved_automatic":
            last = reader.sent[-1]
            service._pump_connection_content_original_results(peer, reader)
            assert reader.sent[-1] == last
            service.connection_content_pending_results[reader] = (final_batch, 0)
            service._pump_connection_content_original_results(peer, reader)
        else:
            send_result()
        assert reader.sent[-1] == staged
        assert staged["body"]["body"] == {"format": 2, "run_id": run_id, "reply": initiator,
            "records_hash": request["body"]["body"]["records_hash"], "sha256": attachment["sha256"],
            "state": "complete", "error": "none"}
        service.connections.pop(peer_id)
        acknowledge(staged)
        service.connections[peer_id] = reader
        assert service.store.next_connection_content_original_result(peer_id, handoff["authority"], run_id) == staged
        with sqlite3.connect(service.store.database_path) as db:
            db.execute("""CREATE TRIGGER fail_result_ack BEFORE UPDATE ON outbox
                          WHEN NEW.transport_policy LIKE '%:result' BEGIN SELECT RAISE(ABORT,'synthetic result ACK'); END""")
        try:
            acknowledge(staged)
            assert service.store.next_connection_content_original_result(peer_id, handoff["authority"], run_id) == staged
            if not initiator:
                with pytest.raises(PermissionError, match="incoming original results"):
                    service._send_connection_content_batches(peer, reader, [output_batch])
                assert service.store.outbox_message(peer_id, output_batch["message_id"]) is None
        finally:
            with sqlite3.connect(service.store.database_path) as db:
                db.execute("DROP TRIGGER fail_result_ack")
        acknowledge(staged, "duplicate")
        assert service.store.next_connection_content_original_result(peer_id, handoff["authority"], run_id) is None
        written = len(reader.sent)
        send_result()
        assert len(reader.sent) == written
        if not initiator:
            if case == "saved_automatic":
                output_batch = plan.frames[0]
                def fail_reply_write(frame):
                    assert frame == output_batch and service.store.outbox_message(peer_id, frame["message_id"]) == frame
                    raise OSError("synthetic queued reply writer failure")
                with monkeypatch.context() as failure:
                    failure.setattr(reader, "send", fail_reply_write)
                    service._pump_gui_connection_content_batches(peer, reader)
                last = reader.sent[-1]
                service._pump_gui_connection_content_batches(peer, reader)
                assert reader.sent[-1] == last
                plan.next_attempt = 0
                service._pump_gui_connection_content_batches(peer, reader)
            else:
                service._send_connection_content_batches(peer, reader, [output_batch])
            assert reader.sent[-1] == output_batch
            reject_early_report("outgoing batch ACKs")
            acknowledge(output_batch)
        authority = handoff["authority"]
        for wrong in (dict(report, sent=dict(report["sent"], notes=4)),
                      dict(report, received=dict(report["received"], tasks=4)),
                      dict(report, attachments=dict(report["attachments"], bytes=len(RAW) + 1)),
                      dict(report, attachments_omitted=1)):
            if initiator:
                forged = wrapped("personal_sync.report", wrong)
                assert forged["message_id"] != remote_report["message_id"]
                service._payload(peer, reader, forged)
                assert reader.sent[-1]["error"] == "invalid_schema"
                assert not service.store.received_matches(peer_id, forged)
            else:
                with pytest.raises(ValueError, match="counts do not match"):
                    service._send_connection_content_report(peer, reader, final_batch, wrong)
            assert service.store.personal_success(peer_id) is None
        if initiator:
            def fail_report_ack(frame):
                assert frame["message_id"] == remote_report["message_id"] and frame["status"] == "accepted"
                assert service.store.personal_success(peer_id) is None
                raise OSError("synthetic report ACK writer failure")

            with monkeypatch.context() as failure:
                failure.setattr(reader, "send", fail_report_ack)
                with pytest.raises(OSError, match="report ACK writer failure"):
                    service._payload(peer, reader, remote_report)
            assert service.store.personal_success(peer_id) is None and service.store.received_matches(peer_id, remote_report)
            changed = dict(remote_report, message_id=str(uuid.uuid4()))
            service._payload(peer, reader, changed)
            assert reader.sent[-1]["status"] == "rejected"
            service._payload(peer, reader, remote_report)
            assert reader.sent[-1]["status"] == "duplicate"
            assert service.store.personal_success(peer_id)["trigger"] == "auto_connection"
            service._payload(peer, reader, remote_report)
            assert reader.sent[-1]["status"] == "duplicate"
        else:
            def send_report():
                if case == "saved_automatic":
                    plan.next_attempt = 0
                    service._pump_gui_connection_content_batches(peer, reader)
                else:
                    service._send_connection_content_report(peer, reader, final_batch, report)

            def fail_report_write(frame):
                assert frame["body"]["kind"] == "personal_sync.report" and service.store.personal_success(peer_id) is None
                assert service.store.outbox_message(peer_id, frame["message_id"]) == frame
                raise OSError("synthetic report writer failure")

            with monkeypatch.context() as failure:
                failure.setattr(reader, "send", fail_report_write)
                if case == "saved_automatic":
                    send_report()
                else:
                    with pytest.raises(OSError, match="report writer failure"):
                        send_report()
            with sqlite3.connect(service.store.database_path) as db:
                report_id = db.execute("SELECT message_id FROM outbox WHERE peer_id=? AND transport_policy=?",
                                       (peer_id, f"connection_only:{authority}:{run_id}:report")).fetchone()[0]
            report_frame = service.store.outbox_message(peer_id, report_id)
            if case == "saved_automatic":
                body = report_frame["body"]["body"]
                assert all(body[field] == report[field] for field in ("sent", "received", "attachments"))
                assert body["conflicts"] == 1 and body["state"] == "complete"
            acknowledge(report_frame)
            assert service.store.personal_success(peer_id) is None
            send_report()
            assert reader.sent[-1] == report_frame
            service.connections.pop(peer_id)
            acknowledge(report_frame)
            service.connections[peer_id] = reader
            assert service.store.personal_success(peer_id) is None
            if case == "saved_automatic":
                with sqlite3.connect(service.store.database_path) as db:
                    db.execute("""CREATE TRIGGER fail_report_ack BEFORE UPDATE ON meta
                                  WHEN NEW.key LIKE 'personal_run:%'
                                  BEGIN SELECT RAISE(ABORT,'synthetic report ACK rollback'); END""")
                try:
                    acknowledge(report_frame)
                    assert service.store._personal_run_record(peer_id, run_id).get("finished_ms") is None
                    assert service.store.personal_success(peer_id) is None
                finally:
                    with sqlite3.connect(service.store.database_path) as db:
                        db.execute("DROP TRIGGER fail_report_ack")
                send_report()
                assert reader.sent[-1] == report_frame
            acknowledge(report_frame, "duplicate")
            assert service.store.personal_success(peer_id)["trigger"] == "auto_connection"
        assert service.store._personal_run_record(peer_id, run_id)["finished_ms"]
        with service.lock:
            follow_on = remote_report if initiator else report_frame
            if initiator:
                assert service._connection_content_report_authority(peer, reader, follow_on, outgoing=False)[0] == authority
            newer = owner.record_saved(*binding, ack["standSha256"])
            window._notes_actor_saved_data = (newer["book_source"], newer["sequence"], book_hash(window._aktuelle_daten))
            if daemon_initial:
                native.speichere_text(path.read_text())
            expected_error = "native_book_not_saved" if daemon_initial else ("no longer current" if initiator else "No current")
            with pytest.raises(PermissionError, match=expected_error):
                service._connection_content_report_authority(peer, reader, follow_on, outgoing=not initiator)
    else:
        assert ack["ok"] is False and path.read_bytes() == original
        assert application is None
        if case == "primary_changed_at_replace":
            assert path.stat().st_ino == restored_inode
            assert window._telefon_actor_buchnachweis() == observed_before


@pytest.mark.parametrize("stale", [False, True])
def test_connection_gui_start_uses_exact_native_writer_ack(tmp_path, monkeypatch, stale):
    native = native_store(tmp_path, monkeypatch)
    service, peer, reader, _, manifest = connection_automation_fixture(tmp_path / "phone", monkeypatch, "bluetooth",
        peer_id="ffffffff-ffff-4fff-bfff-ffffffffffff")
    reader.last_capabilities = phone.desktop_capabilities()
    peer_id = peer["device_id"]
    current = {"notizen": [{"id": "phone-note", "titel": "Before"}], "personalSync": {"applied_batches": []}}
    before = json.dumps(current)
    password = "synthetic-connection-start"
    encrypted, dek, dek_id, wrapper = native.daten_huelle_anlegen(before, password)
    path = tmp_path / "daten.json"
    monkeypatch.setattr(native, "daten_datei", lambda: str(path))
    monkeypatch.setattr(native, "erinnerungsdaten_schreiben", lambda **_kwargs: True)
    native.speichere_text(encrypted)
    owner = NativeBookOwnerScope()
    owner.set_ready(True)
    replies = queue.Queue()
    window = SimpleNamespace(_organizer_vertraut=lambda: True, _darf_schreiben=lambda: True,
        _kennwort=password, _daten_dek=dek, _daten_dek_kennung=dek_id, _daten_umschlag=wrapper,
        _aktuelle_daten=current, _daten_sperre=threading.RLock(), _speicher_auftraege=queue.Queue(),
        _gesperrt=False, _ladefehler="", _telefon=service, _baum_sync_snapshot=native.BaumSyncSnapshot(),
        _notes_actor_book_owner=owner, _telefon_actor_buchbindung=lambda: ("synthetic-native-book", True),
        _journal_snapshot=lambda _reason: None, antwort=lambda callback, args: replies.put((callback, args)))
    for name in ("_vielleicht_verschluesseln", "_telefon_actor_buchquelle", "_telefon_actor_buchnachweis"):
        setattr(window, name, MethodType(getattr(native.Fenster, name), window))
    service.native_actor_book_source = window._telefon_actor_buchquelle
    service.native_actor_saved_book = window._telefon_actor_buchnachweis

    def bridge(cmd, **data):
        native.Fenster.bei_nachricht(window, json.dumps({"cmd": cmd, **data}))
        return replies.get(timeout=10)

    worker = threading.Thread(target=native.Fenster._speicher_lauf, args=(window,), daemon=True)
    worker.start()
    try:
        callback, first = bridge("speichern", id=1, text=before)
        assert callback == "App.gespeichert" and first["committed"] is True
        peer_status, = service.report()["peers"]
        assert peer_status["gui_connection_start"] is True
        callback, prepared = bridge("telefon_personal_connection_prepare", requestId="prepare", kennung=peer_id,
                                    fingerprint=peer_status["fingerprint"])
        assert callback == "App.personalConnectionStartErgebnis" and prepared["ok"]
        plan = prepared["plan"]
        assert plan["scope"] == manifest
        after = json.dumps(dict(current, notizen=[{"id": "phone-note", "titel": "After"}]))
        callback, second = bridge("speichern", id=2, text=after)
        assert callback == "App.gespeichert" and second["committed"] is True
        assert native.daten_entschluesseln(path.read_text(), password) == after
        assert second["standSha256"] != first["standSha256"]
        request = {"format": plan["format"], "run_id": plan["run_id"], "trigger": "auto_connection",
                   "modules": ["notes", "tasks"]}
        batch = {"format": plan["format"], "run_id": plan["run_id"], "batch_id": str(uuid.uuid4()), "sequence": 0,
                 "last": True, "reply": False, "records": [], "records_hash": personal.records_hash([])}
        reader.sent.clear()
        callback, started = bridge("telefon_personal_connection_start", requestId="start", kennung=peer_id,
            token=plan["token"], savedHash=(first if stale else second)["standSha256"], request=request,
            batches=[batch], sources=[])
        assert callback == "App.personalConnectionStartErgebnis" and started["ok"] is not stale
        if stale:
            assert reader.sent == []
        else:
            assert reader.sent[-1]["body"] == scope.wrap("personal_sync.request", request, manifest)
    finally:
        window._speicher_auftraege.put(None)
        worker.join(timeout=10)
        assert not worker.is_alive()


@pytest.mark.parametrize("case", ["current", "reader_replaced", "book_reopened", "independent_save",
                                  "reader_replaced_after_save", "reply", "reply_rejected",
                                  "reply_report_replaced", "reply_sql_retry", "received_attachment", "outgoing_attachment",
                                  "attachment_reader_replaced", "manual", "initiator_report"])
def test_connection_batch_save_checks_original_reader_at_the_native_worker(tmp_path, monkeypatch, case):
    native = native_store(tmp_path, monkeypatch)
    service, peer, reader, remote, manifest = connection_automation_fixture(tmp_path / "phone", monkeypatch, "bluetooth")
    peer_id = peer["device_id"]
    run = str(uuid.uuid4())
    request = {"format": 3, "run_id": run, "trigger": personal.AUTO_CONNECTION_TRIGGER, "modules": ["notes", "tasks"]}

    def send(kind, body):
        packet = dict(message(scope.wrap(kind, body, manifest)), kind=scope.DATA_KIND)
        service._payload(peer, reader, packet)
        ack = next(item for item in reader.sent if item.get("message_id") == packet["message_id"])
        assert ack["status"] == "accepted"

    if case == "initiator_report":
        initial = {"format": 3, "run_id": run, "batch_id": str(uuid.uuid4()), "sequence": 0, "last": True,
                   "reply": False, "records": [], "records_hash": personal.records_hash([])}
        service.send_personal_sync_run(peer_id, request, [initial], [], request["trigger"])
        for kind in ("personal_sync.request", "personal_sync.batch"):
            frame = next(item for item in reader.sent if item.get("kind") == scope.DATA_KIND and item["body"]["kind"] == kind)
            service._payload(peer, reader, {"type": "ack", "message_id": frame["message_id"], "status": "accepted", "error": "none"})
    else:
        send("personal_sync.request", request)
    value = {"title": "Phone edit", "text": "Changed", "html": "", "notebook_id": "", "symbol": "note",
             "created_ms": 1, "modified_ms": 2, "attachments": []}
    if case == "received_attachment":
        attachment = _descriptor(RAW, "phone.png")
        value["attachments"].append(attachment)
    record = {"kind": "note", "id": "phone-note", "state": "live", "clock": [{"actor_id": peer_id, "counter": 1}],
              "hash": personal.projection_hash(value), "modified_ms": 2, "value": value}
    delivered = []

    def stage(event, payload):
        if event == "personal_sync":
            delivered.append(payload)
            if payload["kind"] == "personal_sync.batch":
                assert service.commit_personal_sync(peer_id, payload["pending_message_id"], payload["commit_token"], False)

    service.callback = stage
    send("personal_sync.batch", {"format": 3, "run_id": run, "batch_id": str(uuid.uuid4()),
          "sequence": 0, "last": True, "reply": case in {"current", "reader_replaced_after_save", "received_attachment", "initiator_report"},
         "records": [record], "records_hash": personal.records_hash([record])})
    if case == "received_attachment":
        assert delivered == []
        send("personal_sync.attachment_chunk", {"format": 2, "run_id": run, "reply": True,
            "records_hash": personal.records_hash([record]), "sha256": attachment["sha256"],
            "index": 0, "data": base64.b64encode(RAW).decode("ascii")})
    batch, = delivered
    message_id, token = batch["pending_message_id"], batch["commit_token"]
    if case == "initiator_report":
        zero = dict.fromkeys(("notes", "tasks", "notebooks"), 0)
        report = {"format": 3, "run_id": run, "state": "complete", "trigger": request["trigger"], "transport": "bluetooth",
                  "sent": dict(zero, notes=1), "received": zero, "conflicts": 0, "attachments_omitted": 0,
                  "oversized_skipped": 0, "started_ms": 1, "finished_ms": 2, "error": "none",
                  "deletions": dict.fromkeys(("pending", "deleted", "restored", "conflicts", "blocked"), 0) |
                      {"trash": dict(zero, attachments=0)},
                  "attachments": dict.fromkeys(("declared", "requested", "sent", "received", "reused", "preserved", "failed", "bytes"), 0)}
        report_frame = dict(message(scope.wrap("personal_sync.report", report, manifest)), kind=scope.DATA_KIND)
        service._payload(peer, reader, report_frame)
        assert reader.sent[-1]["status"] == "rejected"
        assert service.store.personal_success(peer_id) is None
        assert service.store.dedupe_result(peer_id, report_frame["message_id"]) is None

    current = {"notizen": [{"id": "phone-note", "titel": "Before"}], "personalSync": {"applied_batches": []}}
    before = json.dumps(current)
    password = "synthetic-connection-work"
    encrypted, dek, dek_id, wrapper = native.daten_huelle_anlegen(before, password)
    path = tmp_path / "daten.json"
    monkeypatch.setattr(native, "daten_datei", lambda: str(path))
    monkeypatch.setattr(native, "erinnerungsdaten_schreiben", lambda **_kwargs: True)
    native.speichere_text(encrypted)
    original = path.read_bytes()
    save_lease = native.BaumSyncSnapshot()
    save_lease.ack = hashlib.sha256(before.encode()).hexdigest()
    owner = NativeBookOwnerScope()
    owner.set_ready(True)
    responses = []
    window = SimpleNamespace(_organizer_vertraut=lambda: True, _darf_schreiben=lambda: True,
        _kennwort=password, _daten_dek=dek, _daten_dek_kennung=dek_id, _daten_umschlag=wrapper,
        _aktuelle_daten=current, _daten_sperre=threading.RLock(), _speicher_auftraege=queue.Queue(),
        _gesperrt=False, _ladefehler="", _telefon=service, _baum_sync_snapshot=save_lease,
        _notes_actor_book_owner=owner, _telefon_actor_buchbindung=lambda: ("synthetic-native-book", True),
        _journal_snapshot=lambda _reason: None, antwort=lambda callback, args: responses.append((callback, args)))
    for name in ("_vielleicht_verschluesseln", "_telefon_actor_buchquelle", "_telefon_actor_buchnachweis"):
        setattr(window, name, MethodType(getattr(native.Fenster, name), window))
    service.native_actor_saved_book = window._telefon_actor_buchnachweis
    assert not service.commit_personal_sync(peer_id, message_id, token, True), "A Boolean receipt bypassed the native book writer."
    candidate = {"notizen": [{"id": "phone-note", "titel": "Manual edit" if case == "manual" else value["title"]}],
                 "personalSync": {"applied_batches": [] if case == "manual" else [token]}}
    if case == "received_attachment":
        original_data = batch["body"]["attachment_data"][attachment["sha256"]]
        candidate["notizen"][0]["anhaenge"] = [{"id": attachment["attachment_id"], "daten": original_data}]
        assert not any(item.get("kind") == scope.DATA_KIND and item["body"]["kind"] == "personal_sync.attachment_result" for item in reader.sent)
    payload = {"cmd": "speichern", "id": 1, "text": json.dumps(candidate)}
    if case != "manual":
        payload["personalConnectionLauf"] = {"peer": peer_id, "messageId": message_id, "token": token,
                                            "before": save_lease.ack}
    native.Fenster.bei_nachricht(window, json.dumps(payload))
    assert window._speicher_auftraege.qsize() == 1, responses
    if case == "reader_replaced":
        reconnect_automation_fixture(service, peer, reader, remote, manifest)
    elif case == "book_reopened":
        owner.invalidate()
    elif case == "independent_save":
        private_job = window._speicher_auftraege.get_nowait()
        window._speicher_auftraege.task_done()
        independently_saved = dict(current, notizen=[{"id": "phone-note", "titel": "Independent edit"}])
        native.Fenster.bei_nachricht(window, json.dumps({"cmd": "speichern", "id": 2, "text": json.dumps(independently_saved)}))
        window._speicher_auftraege.put(private_job)
    window._speicher_auftraege.put(None)
    worker = threading.Thread(target=native.Fenster._speicher_lauf, args=(window,), daemon=True)
    worker.start()
    worker.join(timeout=15)
    assert not worker.is_alive()
    ack, = [result for callback, result in responses if callback == "App.gespeichert" and result["id"] == 1]
    if case in {"reader_replaced", "book_reopened", "independent_save"}:
        assert ack["ok"] is False
        if case == "independent_save":
            assert native.daten_entschluesseln(path.read_text(), password) == json.dumps(independently_saved)
            assert window._aktuelle_daten == independently_saved
        else:
            assert path.read_bytes() == original
            assert window._aktuelle_daten == current
        assert service.store.has_personal_batch(peer_id, message_id, token)
    else:
        assert ack["ok"] is True, ack
        assert native.daten_entschluesseln(path.read_text(), password) == payload["text"]
        if case in {"outgoing_attachment", "attachment_reader_replaced"}:
            attachment = _descriptor(RAW, "organizer.png")
            value = dict(record["value"], attachments=[attachment])
            original = dict(record, value=value, hash=personal.projection_hash(value))
            digest = personal.records_hash([original])
            reply = {"format": 3, "run_id": run, "batch_id": str(uuid.uuid4()), "sequence": 0, "last": True,
                     "reply": True, "records": [original], "records_hash": digest}
            sources = [{"sha256": attachment["sha256"], "data": "data:image/png;base64," + base64.b64encode(RAW).decode("ascii")}]
            with pytest.raises(ValueError, match="sources do not match"):
                service.finish_connection_batch_reply(peer_id, message_id, token, [reply])
            with sqlite3.connect(service.store.database_path) as db:
                db.execute("""CREATE TRIGGER fail_connection_chunk BEFORE INSERT ON personal_attachment_chunk
                    WHEN NEW.direction='outgoing' BEGIN SELECT RAISE(ABORT,'test encrypted chunk fault'); END""")
            with pytest.raises(sqlite3.IntegrityError, match="test encrypted chunk fault"):
                service.finish_connection_batch_reply(peer_id, message_id, token, [reply], sources=sources)
            assert service.store.has_personal_batch(peer_id, message_id, token)
            with sqlite3.connect(service.store.database_path) as db:
                assert not db.execute("SELECT 1 FROM personal_attachment_transfer WHERE direction='outgoing'").fetchone()
                assert not db.execute("SELECT 1 FROM outbox WHERE kind IN ('personal_sync.batch','personal_sync.report')").fetchone()
                db.execute("DROP TRIGGER fail_connection_chunk")
            reply_id, = service.finish_connection_batch_reply(peer_id, message_id, token, [reply], sources=sources)
            receipt = {"type": "ack", "message_id": reply_id, "status": "accepted", "error": "none"}
            service._payload(peer, reader, receipt)
            with sqlite3.connect(service.store.database_path) as db:
                report_id, = db.execute("SELECT message_id FROM outbox WHERE kind='personal_sync.report'").fetchone()
                encrypted, = db.execute("SELECT payload FROM personal_attachment_chunk WHERE direction='outgoing'").fetchone()
                assert RAW not in encrypted
            report = service.store.outbox_message(peer_id, report_id)
            result = {"format": 2, "run_id": run, "reply": True, "records_hash": digest,
                      "sha256": attachment["sha256"], "state": "complete", "error": "none"}
            request_attachment = {key: result[key] for key in ("format", "run_id", "reply", "records_hash")}
            request_attachment["wants"] = [{"sha256": attachment["sha256"], "ranges": [[0, 1]]}]
            assert not service._send_message(reader, peer_id, report)

            def attachment_packet(kind, body):
                return dict(message(scope.wrap(kind, body, manifest)), kind=scope.DATA_KIND)

            early = attachment_packet("personal_sync.attachment_result", result)
            service._payload(peer, reader, early)
            assert reader.sent[-1]["error"] == "not_granted"
            assert service.store.requested_attachment_chunks(peer_id, run, True, digest, request_attachment["wants"], "bluetooth") == []
            service._payload(peer, reader, attachment_packet("personal_sync.attachment_request", request_attachment))
            chunks = [item for item in reader.sent if item.get("kind") == scope.DATA_KIND
                      and item["body"]["kind"] == "personal_sync.attachment_chunk"]
            chunk, = chunks
            assert base64.b64decode(chunk["body"]["body"]["data"]) == RAW
            assert service.store.outbox_policy(peer_id, chunk["message_id"]) == "connection_only"
            if case == "attachment_reader_replaced":
                replacement = reconnect_automation_fixture(service, peer, reader, remote, manifest)
                with pytest.raises(ValueError, match="connection policy"):
                    service._payload(peer, replacement, dict(receipt, message_id=chunk["message_id"]))
                service._payload(peer, replacement, early)
                assert replacement.sent[-1]["error"] == "not_granted"
                assert not service._send_message(replacement, peer_id, report)
                assert not service.store.outgoing_attachment_complete(peer_id, run, True, digest, attachment["sha256"])
                return
            service._payload(peer, reader, early)
            assert reader.sent[-1]["error"] == "not_granted"
            assert not service._send_message(reader, peer_id, report)
            service._payload(peer, reader, dict(receipt, message_id=chunk["message_id"]))
            service._payload(peer, reader, early)
            assert reader.sent[-1]["status"] == "accepted"
            assert service._send_message(reader, peer_id, report)
            assert scope.unwrap(reader.sent[-1]["body"], manifest)[1]["attachments"]["sent"] == 1
            return
        if case in {"reply", "reply_rejected", "reply_report_replaced", "reply_sql_retry"}:
            reply = {"format": 3, "run_id": run, "batch_id": str(uuid.uuid4()), "sequence": 0, "last": True,
                     "reply": True, "records": [record], "records_hash": personal.records_hash([record])}
            if case != "reply_sql_retry":
                task_value = {"title": "Scoped task", "note": "", "due": "", "priority": 2, "completed": False,
                              "remind": False, "lead_days": 0, "reminder_minute": 480, "created_ms": 1, "modified_ms": 2,
                              "uid": "phone-task", "parent_uid": "", "order": 0}
                task = dict(record, kind="task", id="phone-task", value=task_value, hash=personal.projection_hash(task_value))
                reply.update(last=False, records_hash=personal.records_hash([record, task]))
                batches = [reply, dict(reply, sequence=1, last=True, records=[task], batch_id=str(uuid.uuid4()))]
            else:
                batches = [reply]
            assert not service.commit_personal_sync(peer_id, message_id, token, True)
            if case == "reply_sql_retry":
                for kind in ("personal_sync.batch", "personal_sync.report"):
                    with sqlite3.connect(service.store.database_path) as db:
                        db.execute(f"""CREATE TRIGGER fail_connection_reply BEFORE INSERT ON outbox
                            WHEN NEW.kind='{kind}' BEGIN SELECT RAISE(ABORT,'test reply fault'); END""")
                    with pytest.raises(sqlite3.IntegrityError, match="test reply fault"):
                        service.finish_connection_batch_reply(peer_id, message_id, token, [reply])
                    assert service.store.has_personal_batch(peer_id, message_id, token)
                    with sqlite3.connect(service.store.database_path) as db:
                        assert not db.execute("SELECT 1 FROM outbox WHERE kind IN ('personal_sync.batch','personal_sync.report')").fetchone()
                        db.execute("DROP TRIGGER fail_connection_reply")
                outgoing, = service.finish_connection_batch_reply(peer_id, message_id, token, [reply])
            else:
                sent = threading.Event()
                send_frame = reader.send

                def observe(frame):
                    send_frame(frame)
                    sent.set()

                reader.send = observe
                native.Fenster.bei_nachricht(window, json.dumps({"cmd": "telefon_personal_connection_reply",
                    "kennung": peer_id, "messageId": message_id, "token": token, "batches": batches, "conflicts": 1}))
                assert sent.wait(4), responses
                with service.lock:  # The real background worker also records the send attempt.
                    outgoing = reader.sent[-len(batches)]["message_id"]
            assert not service.store.has_personal_batch(peer_id, message_id, token)
            wire = reader.sent[-len(batches)]
            assert wire["message_id"] == outgoing and scope.unwrap(wire["body"], manifest) == ("personal_sync.batch", reply)
            assert service.store.outbox_policy(peer_id, outgoing) == "connection_only"
            queued = service.store.outbox_message(peer_id, outgoing)
            assert not service._send_message(reader, peer_id, dict(queued, message_id=str(uuid.uuid4())))
            with sqlite3.connect(service.store.database_path) as db:
                report_id, = db.execute("SELECT message_id FROM outbox WHERE kind='personal_sync.report'").fetchone()
            report_frame = service.store.outbox_message(peer_id, report_id)
            authority = service._connection_automation_authority(peer, reader, request)
            assert not service._send_message(reader, peer_id, report_frame)
            assert service.store.personal_success(peer_id) is None
            receipt = {"type": "ack", "message_id": outgoing, "status": "accepted", "error": "none"}
            if case == "reply_sql_retry":
                replacement = reconnect_automation_fixture(service, peer, reader, remote, manifest)
                with pytest.raises(ValueError, match="connection policy"):
                    service._payload(peer, replacement, receipt)
                assert service.store.outbox_message(peer_id, outgoing)
                assert not service._send_message(replacement, peer_id, service.store.outbox_message(peer_id, outgoing))
                assert not service._send_message(replacement, peer_id, report_frame)
            else:
                with sqlite3.connect(service.store.database_path) as db:
                    db.execute("UPDATE outbox SET attempts=0, next_attempt_ms=0 WHERE message_id=?", (outgoing,))
                with pytest.raises(ValueError, match="connection policy"):
                    service._payload(peer, reader, receipt)
                assert not any(item["message_id"] == outgoing for item in service.store.pending(peer_id, "bluetooth"))
                retry, = [item for item in service.store.pending(peer_id, "bluetooth", connection_authority=authority)
                          if item["message_id"] == outgoing]
                assert service._send_message(reader, peer_id, retry)
                service._payload(peer, reader, receipt)
                assert service.store.outbox_message(peer_id, outgoing) is None
                second_id = next(item["message_id"] for item in reader.sent
                                 if item.get("kind") == scope.DATA_KIND and item["body"]["kind"] == "personal_sync.batch"
                                 and item["body"]["body"]["sequence"] == 1)
                second_ack = dict(receipt, message_id=second_id)
                service._payload(peer, reader, dict(second_ack, status="rejected", error="temporary_failure"))
                assert not service._send_message(reader, peer_id, report_frame)
                if case == "reply_rejected":
                    service._payload(peer, reader, dict(second_ack, status="rejected", error="not_granted"))
                    service._payload(peer, reader, second_ack)
                    assert not service._send_message(reader, peer_id, report_frame)
                    assert service.store.personal_success(peer_id) is None
                    return
                service._payload(peer, reader, second_ack)
                assert service._send_message(reader, peer_id, report_frame)
                kind, body = scope.unwrap(reader.sent[-1]["body"], manifest)
                assert kind == "personal_sync.report" and body["trigger"] == request["trigger"] and body["transport"] == "bluetooth"
                assert body["sent"] == {"notes": 1, "tasks": 1, "notebooks": 0} and body["conflicts"] == 1
                assert service.store.personal_success(peer_id) is None
                report_ack = dict(receipt, message_id=report_id)
                if case == "reply_report_replaced":
                    replacement = reconnect_automation_fixture(service, peer, reader, remote, manifest)
                    with pytest.raises(ValueError, match="connection policy"):
                        service._payload(peer, replacement, report_ack)
                    assert service.store.outbox_message(peer_id, report_id) == report_frame
                    assert service.store.personal_success(peer_id) is None
                    return
                service._payload(peer, reader, report_ack)
                assert service.store.personal_success(peer_id)["trigger"] == request["trigger"]
                assert not service.store.active_auto_run(peer_id, connection_authority=authority)
            return
        if case == "reader_replaced_after_save":
            reconnect_automation_fixture(service, peer, reader, remote, manifest)
        if case == "received_attachment":
            with sqlite3.connect(service.store.database_path) as db:
                db.execute("""CREATE TRIGGER fail_attachment_result BEFORE INSERT ON outbox
                    WHEN NEW.kind='personal_sync.attachment_result' BEGIN SELECT RAISE(ABORT,'test attachment receipt fault'); END""")
            with pytest.raises(sqlite3.IntegrityError, match="test attachment receipt fault"):
                service.commit_personal_sync(peer_id, message_id, token, True)
            assert service.store.has_personal_batch(peer_id, message_id, token)
            assert not any(item.get("kind") == scope.DATA_KIND and item["body"]["kind"] == "personal_sync.attachment_result" for item in reader.sent)
            with sqlite3.connect(service.store.database_path) as db:
                db.execute("DROP TRIGGER fail_attachment_result")
        assert service.commit_personal_sync(peer_id, message_id, token, True) is (case in {"current", "received_attachment", "initiator_report"})
        if case == "initiator_report":
            replacement = reconnect_automation_fixture(service, peer, reader, remote, manifest)
            service._payload(peer, replacement, report_frame)
            assert replacement.sent[-1]["status"] == "rejected"
            assert service.store.dedupe_result(peer_id, report_frame["message_id"]) is None
            service.connections[peer_id] = reader
            wrong_transport = dict(message(scope.wrap("personal_sync.report", dict(report, transport="wifi"), manifest)),
                                   kind=scope.DATA_KIND)
            service._payload(peer, reader, wrong_transport)
            assert reader.sent[-1]["error"] == "not_granted"
            assert service.store.dedupe_result(peer_id, wrong_transport["message_id"]) is None
            with sqlite3.connect(service.store.database_path) as db:
                db.execute("CREATE TRIGGER fail_connection_report_receipt BEFORE INSERT ON inbox "
                           "WHEN NEW.kind='personal_sync.report' BEGIN SELECT RAISE(ABORT,'test report receipt fault'); END")
            try:
                service._payload(peer, reader, report_frame)
                assert reader.sent[-1]["error"] == "temporary_failure"
                assert service.store.dedupe_result(peer_id, report_frame["message_id"]) is None
                assert service.store.personal_success(peer_id) is None
                assert "finished_ms" not in service.store._personal_run_record(peer_id, run)
            finally:
                with sqlite3.connect(service.store.database_path) as db:
                    db.execute("DROP TRIGGER fail_connection_report_receipt")
            service._payload(peer, reader, report_frame)
            assert reader.sent[-1]["status"] == "accepted"
            assert service.store.personal_success(peer_id)["trigger"] == request["trigger"]
            service._payload(peer, reader, report_frame)
            assert reader.sent[-1]["status"] == "duplicate"
            assert [item["body"] for item in delivered if item["kind"] == "personal_sync.report"] == [report]
            return
        if case == "received_attachment":
            stored_attachment = json.loads(native.daten_entschluesseln(path.read_text(), password))["notizen"][0]["anhaenge"][0]["daten"]
            assert base64.b64decode(stored_attachment.split(",", 1)[1]) == RAW
            wire = reader.sent[-1]
            kind, result = scope.unwrap(wire["body"], manifest)
            assert kind == "personal_sync.attachment_result" and result == {"format": 2, "run_id": run, "reply": True,
                "records_hash": personal.records_hash([record]), "sha256": attachment["sha256"], "state": "complete", "error": "none"}
            service._payload(peer, reader, {"type": "ack", "message_id": wire["message_id"], "status": "accepted", "error": "none"})
            assert service.store.outbox_message(peer_id, wire["message_id"]) is None
