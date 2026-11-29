import base64
import copy
import io
import json
import socket
import sys
import uuid
import sqlite3
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
import magnolie_content_scope as scope
import magnolie_personal_sync as personal
import magnolie_shared_sync as shared
import magnolie_telefon as phone
from test_shared_sync_transport import fixture as shared_fixture, Channel, message


def fixture(tmp_path, monkeypatch, *, peer_id=None):
    service, peer, channel, body = shared_fixture(tmp_path, monkeypatch, peer_id=peer_id)
    original = phone.desktop_capabilities
    def capabilities(*args, **kwargs):
        result = original(*args, **kwargs)
        for name in ("personal_notes_sync", "personal_tasks_sync"):
            result["items"][name]["versions"] = sorted(set(result["items"][name]["versions"] + [scope.VERSION]))
        return result
    monkeypatch.setattr(phone, "desktop_capabilities", capabilities)
    peer["capabilities"] = capabilities()
    peer["local_grants"]["grants"]["personal_tasks_sync"] = True
    peer["grants"]["grants"]["personal_tasks_sync"] = True
    service.note_controls[channel]["capabilities.update"] = copy.deepcopy(peer["capabilities"])
    service.note_controls[channel]["grants.update"] = copy.deepcopy(peer["grants"])
    remote = shared.merge(shared.create(peer["device_id"]), body, peer["device_id"], service.store.identity["device_id"])
    service._payload(peer, channel, message(remote))
    assert service.shared_settings_ready(peer["device_id"])
    return service, peer, channel


def frame(part):
    value = message(part); value["kind"] = scope.KIND
    return value


@pytest.mark.parametrize("transport, trigger, accepted", [
    ("wifi", "auto_wifi", True),
    ("bluetooth", "auto_wifi", False),
    ("bluetooth", "manual", True),
])
def test_scoped_request_checks_transport_before_persisting(tmp_path, monkeypatch, transport, trigger, accepted):
    service, peer, channel = fixture(tmp_path, monkeypatch)
    peer_id = peer["device_id"]
    service.connection_transports[peer_id] = transport
    mode = "wifi" if trigger == "auto_wifi" else "manual"
    agreed = service.store.change_shared_setting(peer_id, peer["static_public"], "auto_mode", mode)
    remote = shared.merge(shared.create(peer_id), agreed, peer_id, service.store.identity["device_id"])
    service._payload(peer, channel, message(remote))
    assert service.shared_settings_ready(peer_id)
    manifest = scope.create(["phone-note"], ["phone-task"])
    service._payload(peer, channel, frame(scope.chunks(manifest)[0]))
    assert channel.sent[-1]["status"] == "accepted"

    run = str(uuid.uuid4())
    request = {"format": 3, "run_id": run, "trigger": trigger, "modules": ["notes", "tasks"]}
    packet = dict(message(scope.wrap("personal_sync.request", request, manifest)), kind=scope.DATA_KIND)
    service._payload(peer, channel, packet)
    ack = next(item for item in reversed(channel.sent) if item.get("message_id") == packet["message_id"])
    assert (ack["status"] == "accepted") is accepted, ack
    assert service.store.personal_run(peer_id, run) == (request if accepted else {})
    if not accepted:
        assert ack["error"] == "invalid_schema"
        assert service.store.scoped_run_reference(peer_id, peer["static_public"], run) is None
        assert service.store.active_auto_run(peer_id) == ""


@pytest.mark.parametrize("transport", ["wifi", "bluetooth"])
def test_full_and_import_connection_frames_do_not_enter_the_old_reader(tmp_path, monkeypatch, transport):
    service, peer, channel, _, manifest = connection_automation_fixture(tmp_path, monkeypatch, transport)
    peer_id = peer["device_id"]
    request = {"format": 3, "run_id": str(uuid.uuid4()), "trigger": "auto_connection", "modules": ["notes", "tasks"]}
    wrapper = {"format": 1, "content_mode": "phone_import", "kind": "personal_sync.request", "body": request,
               "settings_sha256": "62ff4324c1c68b6eb1f418ca319b37a154ddd46d21c5a73ee2221f66d6b9a54c"}
    for body, expected in [
        (wrapper, "not_granted"),
        (dict(wrapper, content_mode="two_way"), "not_granted"),
        (dict(wrapper, content_mode="phone_scope"), "invalid_schema"),
        (dict(wrapper, settings_sha256=wrapper["settings_sha256"].upper()), "invalid_schema"),
        (dict(wrapper, format=True), "invalid_schema"),
        (dict(wrapper, body=dict(request, trigger="auto_wifi")), "invalid_schema"),
        (dict(wrapper, body=dict(request, format=2)), "invalid_schema"),
        (dict(wrapper, kind="personal_sync.deletion_proposals"), "invalid_schema"),
    ]:
        packet = dict(message(body), kind=personal.CONNECTION_DATA_KIND)
        service._payload(peer, channel, packet)
        assert channel.sent[-1] == {"type": "ack", "message_id": packet["message_id"], "status": "rejected",
                                    "error": expected}
        assert service.store.personal_run(peer_id, request["run_id"]) == {}
        assert service.store.dedupe_result(peer_id, packet["message_id"]) is None
        assert channel not in service.connection_received_starts

    # Neither a syntactically valid extension nor rejected variants consume
    # the start right on a reader that has negotiated only the scoped contract.
    packet = dict(message(scope.wrap("personal_sync.request", request, manifest)), kind=scope.DATA_KIND)
    service._payload(peer, channel, packet)
    assert channel.sent[-1]["status"] == "accepted"
    assert service.store.personal_run(peer_id, request["run_id"]) == request


def connection_automation_fixture(tmp_path, monkeypatch, transport, gate=None, *, peer_id=None):
    # Inbound fixtures represent the elected phone; GUI start fixtures pass
    # their own peer ID to exercise the desktop's election separately.
    if peer_id is None:
        peer_id = "00000000-0000-4000-8000-000000000000"
    service, peer, channel = fixture(tmp_path, monkeypatch, peer_id=peer_id)
    channel.sid = uuid.uuid4().bytes
    channel.reader_nonce = uuid.uuid4().bytes + uuid.uuid4().bytes
    capabilities = phone.desktop_capabilities

    def marked_capabilities(*args, **kwargs):
        body = capabilities(*args, **kwargs)
        for module in ("personal_notes_sync", "personal_tasks_sync"):
            versions = body["items"][module]["versions"]
            body["items"][module]["versions"] = sorted(set(versions + [personal.AUTO_CONNECTION_VERSION]))
        return body

    if gate != "local_marker":
        monkeypatch.setattr(phone, "desktop_capabilities", marked_capabilities)
    if gate != "remote_marker":
        peer["capabilities"] = marked_capabilities()
        service.note_controls[channel]["capabilities.update"] = copy.deepcopy(peer["capabilities"])
        service.store.save_peers()
    peer_id, public = peer["device_id"], peer["static_public"]
    service.connection_transports[peer_id] = "wifi"
    mode = "wifi" if gate == "mode" else "connection"
    agreed = service.store.change_shared_setting(peer_id, public, "auto_mode", mode)
    remote = shared.merge(shared.create(peer_id), agreed, peer_id, service.store.identity["device_id"])
    service._payload(peer, channel, message(remote))
    assert service.shared_settings_ready(peer_id)
    manifest = scope.create(["phone-note"], ["phone-task"])
    service._payload(peer, channel, frame(scope.chunks(manifest)[0]))
    assert channel.sent[-1]["status"] == "accepted"

    service.connection_transports[peer_id] = transport
    if gate == "settings_echo":
        service.store.change_shared_setting(peer_id, public, "auto_mode", "manual")
        service.store.change_shared_setting(peer_id, public, "auto_mode", "connection")
        assert not service.shared_settings_ready(peer_id)
    elif gate == "grant":
        peer["local_grants"]["grants"]["personal_tasks_sync"] = False
        service.store.save_peers()
    elif gate == "reader":
        service.connections[peer_id] = Channel()
    channel.last_capabilities = phone.desktop_capabilities(service.store.next_revision("capabilities.update"))
    return service, peer, channel, remote, manifest


def reconnect_automation_fixture(service, peer, original, remote, manifest):
    replacement = Channel()
    # Simulate an unchanged advertised session id, but a new native reader.
    replacement.sid = original.sid
    replacement.reader_nonce = uuid.uuid4().bytes + uuid.uuid4().bytes
    replacement.last_capabilities = copy.deepcopy(original.last_capabilities)
    service.connections[peer["device_id"]] = replacement
    service.note_controls[replacement] = copy.deepcopy(service.note_controls[original])
    service._payload(peer, replacement, message(remote))
    assert service.shared_settings_ready(peer["device_id"])
    service._payload(peer, replacement, frame(scope.chunks(manifest)[0]))
    assert replacement.sent[-1]["status"] == "accepted"
    return replacement


def test_grouped_connection_reply_never_uses_ordinary_outbox_policy(tmp_path, monkeypatch):
    service, peer, channel, _, manifest = connection_automation_fixture(tmp_path, monkeypatch, "bluetooth")
    peer_id = peer["device_id"]
    run = str(uuid.uuid4())
    request = {"format": 3, "run_id": run, "trigger": personal.AUTO_CONNECTION_TRIGGER, "modules": ["notes", "tasks"]}
    service._payload(peer, channel, dict(message(scope.wrap("personal_sync.request", request, manifest)), kind=scope.DATA_KIND))
    assert channel.sent[-1]["status"] == "accepted"
    reply = {"format": 3, "run_id": run, "batch_id": str(uuid.uuid4()), "sequence": 0, "last": True,
             "reply": True, "records": [], "records_hash": personal.records_hash([])}
    before_frames = copy.deepcopy(channel.sent)
    with pytest.raises(PermissionError, match="requires the protected batch reply"):
        service.send_personal_sync_run(peer_id, request, [reply], [], request["trigger"])
    assert channel.sent == before_frames
    with sqlite3.connect(service.store.database_path) as db:
        assert not db.execute("SELECT 1 FROM outbox WHERE peer_id=? AND kind='personal_sync.batch'", (peer_id,)).fetchone()


def test_grouped_connection_start_waits_for_original_request_ack(tmp_path, monkeypatch):
    service, peer, reader, remote, manifest = connection_automation_fixture(tmp_path, monkeypatch, "bluetooth")
    peer_id = peer["device_id"]
    run_id = str(uuid.uuid4())
    request = {"format": 3, "run_id": run_id, "trigger": personal.AUTO_CONNECTION_TRIGGER,
               "modules": ["notes", "tasks"]}
    batch = {"format": 3, "run_id": run_id, "batch_id": str(uuid.uuid4()), "sequence": 0,
             "last": True, "reply": False, "records": [], "records_hash": personal.records_hash([])}

    def frames(channel):
        return [item for item in channel.sent if item.get("kind") == scope.DATA_KIND]

    reader.sent.clear()
    with sqlite3.connect(service.store.database_path) as db:
        db.execute("CREATE TRIGGER connection_start_failure BEFORE INSERT ON outbox "
                   "WHEN NEW.kind='personal_sync.batch' AND NEW.transport_policy GLOB 'connection_only:*' "
                   "BEGIN SELECT RAISE(ABORT, 'synthetic initial batch failure'); END")
    try:
        with pytest.raises(sqlite3.IntegrityError, match="synthetic initial batch failure"):
            service.send_personal_sync_run(peer_id, request, [batch], [], request["trigger"])
        assert not frames(reader)
        assert not service.store.personal_run(peer_id, run_id)
        assert service.store.scoped_run_reference(peer_id, peer["static_public"], run_id) is None
        with sqlite3.connect(service.store.database_path) as db:
            assert not db.execute("SELECT 1 FROM outbox WHERE transport_policy GLOB 'connection_only:*'").fetchone()
    finally:
        with sqlite3.connect(service.store.database_path) as db:
            db.execute("DROP TRIGGER connection_start_failure")
    service.send_personal_sync_run(peer_id, request, [batch], [], request["trigger"])
    assert service.store.personal_run(peer_id, run_id) == request
    assert service.store.run_policy(peer_id, run_id) == "connection_only"
    start, = frames(reader)
    assert start["body"] == scope.wrap("personal_sync.request", request, manifest)
    assert service.store.active_auto_run(peer_id) == ""

    def ack(status, error):
        return {"type": "ack", "message_id": start["message_id"], "status": status, "error": error}

    service._payload(peer, reader, ack("rejected", "temporary_failure"))
    assert frames(reader) == [start]
    replacement = reconnect_automation_fixture(service, peer, reader, remote, manifest)
    with pytest.raises(ValueError, match="violates current connection policy"):
        service._payload(peer, replacement, ack("accepted", "none"))
    assert not frames(replacement)
    assert service.store.outbox_message(peer_id, start["message_id"]) is not None

    service.connections[peer_id] = reader
    with sqlite3.connect(service.store.database_path) as db:
        db.execute("UPDATE outbox SET next_attempt_ms=0 WHERE message_id=?", (start["message_id"],))
    service._outbox_actor_windows[reader] = (peer_id, "bluetooth", (start["created_ms"] + 1, 0))
    service._pump_pending(reader, peer_id, "bluetooth",
                          connection_authority=service._connection_automation_authority(peer, reader))
    assert frames(reader) == [start, start] and reader not in service._outbox_actor_windows

    service._payload(peer, reader, ack("accepted", "none"))
    sent_request, sent_retry, sent_batch = frames(reader)
    assert sent_request == start
    assert sent_retry == start
    assert sent_batch["body"] == scope.wrap("personal_sync.batch", batch, manifest)


@pytest.mark.parametrize("change", ["reader", "restore", "stale_save", "manifest", "advertisement", "other_initiator", "none"])
def test_gui_connection_start_rechecks_original_reader_and_saved_book(tmp_path, monkeypatch, change):
    peer_id = ("00000000-0000-4000-8000-000000000000" if change == "other_initiator"
               else "ffffffff-ffff-4fff-bfff-ffffffffffff")
    service, peer, reader, remote, manifest = connection_automation_fixture(tmp_path, monkeypatch, "wifi", peer_id=peer_id)
    peer_id = peer["device_id"]
    source = "a" * 64
    before = {"book_source": source, "sequence": 1, "sha256": "b" * 64}
    current = dict(before)
    service.native_actor_book_source = lambda: current["book_source"]
    service.native_actor_saved_book = lambda: dict(current)
    fingerprint = phone.fingerprint(phone.unb64(peer["static_public"], 32))
    advertised = reader.last_capabilities
    reader.last_capabilities = None
    with pytest.raises(PermissionError, match="not been advertised"):
        service.prepare_gui_connection_start(peer_id, fingerprint)
    reader.last_capabilities = advertised
    if change == "other_initiator":
        assert not service.gui_connection_start_ready(peer_id)
        with pytest.raises(PermissionError, match="elected initiator"):
            service.prepare_gui_connection_start(peer_id, fingerprint)
        return
    plan = service.prepare_gui_connection_start(peer_id, fingerprint)
    assert plan["scope"] == manifest
    assert plan["transport"] == "wifi"
    assert service.prepare_gui_connection_start(peer_id, fingerprint) == plan
    request = {"format": plan["format"], "run_id": plan["run_id"], "trigger": personal.AUTO_CONNECTION_TRIGGER,
               "modules": ["notes", "tasks"]}
    batch = {"format": plan["format"], "run_id": plan["run_id"], "batch_id": str(uuid.uuid4()), "sequence": 0,
             "last": True, "reply": False, "records": [], "records_hash": personal.records_hash([])}
    current.update(sequence=2, sha256="c" * 64)
    if change == "reader":
        reconnect_automation_fixture(service, peer, reader, remote, manifest)
    elif change == "restore":
        current["book_source"] = "d" * 64
    elif change == "manifest":
        updated = scope.create(["phone-note", "new-note"], ["phone-task"],
                               revision=manifest["revision"] + 1)
        service._payload(peer, reader, frame(scope.chunks(updated)[0]))
        assert reader.sent[-1]["status"] == "accepted"
    elif change == "advertisement":
        reader.last_capabilities["revision"] += 1
    claimed = before["sha256"] if change == "stale_save" else current["sha256"]
    reader.sent.clear()
    if change == "none":
        service.start_gui_connection_run(peer_id, plan["token"], claimed, request, [batch], [])
        assert reader.sent[-1]["body"] == scope.wrap("personal_sync.request", request, manifest)
        with pytest.raises(PermissionError):
            service.start_gui_connection_run(peer_id, plan["token"], claimed, request, [batch], [])
    else:
        with pytest.raises(PermissionError):
            service.start_gui_connection_run(peer_id, plan["token"], claimed, request, [batch], [])
        assert not reader.sent
        assert service.store.personal_run(peer_id, request["run_id"]) == {}


def test_expired_connection_run_never_creates_an_unbound_report_or_clears_legacy_reservation(tmp_path, monkeypatch):
    service, peer, channel, _, manifest = connection_automation_fixture(tmp_path, monkeypatch, "bluetooth")
    peer_id = peer["device_id"]
    run_id = str(uuid.uuid4())
    request = {"format": 3, "run_id": run_id, "trigger": personal.AUTO_CONNECTION_TRIGGER, "modules": ["notes", "tasks"]}
    payload = dict(message(scope.wrap("personal_sync.request", request, manifest)), kind=scope.DATA_KIND)
    service._payload(peer, channel, payload)
    assert channel.sent[-1]["status"] == "accepted"
    wlan_run = str(uuid.uuid4())
    service.store.set_active_auto_run(peer_id, wlan_run)
    monkeypatch.setattr(phone, "now_ms", lambda: payload["expires_ms"] + 1)

    service.store.cleanup()
    with sqlite3.connect(service.store.database_path) as db:
        assert not db.execute("SELECT 1 FROM outbox WHERE peer_id=? AND kind='personal_sync.report'", (peer_id,)).fetchone()
        assert not db.execute("SELECT 1 FROM meta WHERE key=?", (f"personal_scope:{peer_id}:{run_id}",)).fetchone()
    assert service.store.active_auto_run(peer_id) == wlan_run
    assert not service.store.personal_run(peer_id, run_id)


@pytest.mark.parametrize("transport, gate", [
    ("wifi", None),
    ("bluetooth", None),
    ("wifi", "local_marker"),
    ("bluetooth", "remote_marker"),
    ("bluetooth", "mode"),
    ("bluetooth", "settings_echo"),
    ("bluetooth", "grant"),
    ("bluetooth", "reader"),
    ("bluetooth", "higher_uuid"),
    ("bluetooth", "equal_uuid"),
    ("unavailable", "transport"),
])
def test_connection_automation_requires_current_negotiated_authority(tmp_path, monkeypatch, transport, gate):
    higher_peer = "ffffffff-ffff-4fff-bfff-ffffffffffff" if gate == "higher_uuid" else None
    service, peer, channel, remote, manifest = connection_automation_fixture(
        tmp_path, monkeypatch, transport, gate, peer_id=higher_peer)
    peer_id, public = peer["device_id"], peer["static_public"]
    if gate == "equal_uuid":
        monkeypatch.setitem(service.store.identity, "device_id", peer_id)
    run = str(uuid.uuid4())
    request = {"format": 3, "run_id": run, "trigger": personal.AUTO_CONNECTION_TRIGGER, "modules": ["notes", "tasks"]}
    # Keep the peer's frame independent of the local encoder, so the baseline
    # reaches the same receiving entry point even when the codec is absent.
    wrapped = {"format": scope.VERSION, "scope": scope.reference(manifest),
               "kind": "personal_sync.request", "body": request}
    packet = dict(message(wrapped), kind=scope.DATA_KIND)
    service._payload(peer, channel, packet)
    ack = next(item for item in reversed(channel.sent) if item.get("message_id") == packet["message_id"])
    if gate is None:
        assert ack["status"] == "accepted", ack
        assert service.store.personal_run(peer_id, run) == request
        assert service.store.scoped_run_reference(peer_id, public, run) == wrapped["scope"]
        authority = service._connection_automation_authority(peer, channel, request)
        assert service.store.active_auto_run(peer_id, connection_authority=authority) == run
        assert service.store.run_policy(peer_id, run) == "connection_only"
        service._payload(peer, channel, packet)
        assert channel.sent[-1]["status"] == "duplicate"
        other_request = dict(request, run_id=str(uuid.uuid4()))
        competing = dict(message(dict(wrapped, body=other_request)), kind=scope.DATA_KIND)
        service._payload(peer, channel, competing)
        assert (channel.sent[-1]["status"], channel.sent[-1]["error"]) == ("rejected", "not_granted")
        assert not service.store.personal_run(peer_id, other_request["run_id"])
        # Reconnection may negotiate the same settings and content, but it
        # must not resurrect the earlier run or its accepted request receipt.
        replacement = reconnect_automation_fixture(service, peer, channel, remote, manifest)
        service._payload(peer, replacement, packet)
        replay_ack = next(item for item in reversed(replacement.sent) if item.get("message_id") == packet["message_id"])
        assert (replay_ack["status"], replay_ack["error"]) == ("rejected", "not_granted"), replay_ack
        assert service.store.personal_run(peer_id, run) == request
        service._payload(peer, replacement, competing)
        assert replacement.sent[-1]["status"] == "accepted"
        assert service.store.personal_run(peer_id, other_request["run_id"]) == other_request
    else:
        assert not service.store.personal_run(peer_id, run)
        assert service.store.scoped_run_reference(peer_id, public, run) is None
        assert not service.store.active_auto_run(peer_id)
        if gate in {"higher_uuid", "equal_uuid"}:
            assert service.store.dedupe_result(peer_id, packet["message_id"]) is None
        expected_error = "temporary_failure" if gate == "settings_echo" else "not_granted"
        assert (ack["status"], ack["error"]) == ("rejected", expected_error), ack


@pytest.mark.parametrize("change", ["repackaged", "completed", "capability_revision"])
def test_connection_reader_accepts_only_one_automatic_request(tmp_path, monkeypatch, change):
    service, peer, reader, remote, manifest = connection_automation_fixture(tmp_path, monkeypatch, "bluetooth")
    peer_id = peer["device_id"]
    run_id = str(uuid.uuid4())
    request = {"format": 3, "run_id": run_id, "trigger": personal.AUTO_CONNECTION_TRIGGER, "modules": ["notes", "tasks"]}
    packet = dict(message(scope.wrap("personal_sync.request", request, manifest)), kind=scope.DATA_KIND)
    service._payload(peer, reader, packet)
    assert reader.sent[-1]["status"] == "accepted"
    if change == "completed":
        service.store.finish_auto_run(peer_id, run_id)
    if change == "capability_revision":
        reader.last_capabilities = phone.desktop_capabilities(service.store.next_revision("capabilities.update"))
    else:
        service._payload(peer, reader, packet)
        assert reader.sent[-1]["status"] == "duplicate"
    competing = dict(request, run_id=str(uuid.uuid4())) if change != "repackaged" else request
    retry = dict(message(scope.wrap("personal_sync.request", competing, manifest)), kind=scope.DATA_KIND)
    service._payload(peer, reader, retry)
    assert (reader.sent[-1]["status"], reader.sent[-1]["error"]) == ("rejected", "not_granted")
    assert service.store.dedupe_result(peer_id, retry["message_id"]) is None
    if change != "repackaged":
        assert service.store.personal_run(peer_id, competing["run_id"]) == {}
    replacement = reconnect_automation_fixture(service, peer, reader, remote, manifest)
    fresh = dict(request, run_id=str(uuid.uuid4()))
    service._payload(peer, replacement, dict(message(scope.wrap("personal_sync.request", fresh, manifest)), kind=scope.DATA_KIND))
    assert replacement.sent[-1]["status"] == "accepted"


def test_connection_request_requires_current_capability_sent_on_the_original_reader(tmp_path, monkeypatch):
    service, peer, original, remote, manifest = connection_automation_fixture(tmp_path, monkeypatch, "bluetooth")
    peer_id, public = peer["device_id"], peer["static_public"]
    run_id = str(uuid.uuid4())
    request = {"format": 3, "run_id": run_id, "trigger": personal.AUTO_CONNECTION_TRIGGER, "modules": ["notes", "tasks"]}
    packet = dict(message(scope.wrap("personal_sync.request", request, manifest)), kind=scope.DATA_KIND)
    outbound_key, outbound_prefix = b"k" * 32, b"p" * 4
    desktop_socket, phone_socket = socket.socketpair()
    with desktop_socket, phone_socket:
        phone_socket.settimeout(2)
        channel = phone.SecureChannel(desktop_socket, original.sid, outbound_key, outbound_prefix, b"r" * 32, b"q" * 4)
        service.connections[peer_id] = channel
        service.note_controls[channel] = copy.deepcopy(service.note_controls[original])

        def receive():
            secured = phone.receive_frame(phone_socket, 1 << 20)
            header = {key: value for key, value in secured.items() if key != "ciphertext"}
            nonce = outbound_prefix + header["seq"].to_bytes(8, "big")
            return json.loads(AESGCM(outbound_key).decrypt(
                nonce, base64.b64decode(secured["ciphertext"]), phone.canonical(header)))

        # Receive the shared choice and phone membership through the same reader.
        service._payload(peer, channel, message(remote))
        service._payload(peer, channel, frame(scope.chunks(manifest)[0]))
        assert service.shared_settings_ready(peer_id)
        for _ in range(channel.send_seq):
            receive()

        def send_advertisement(capabilities):
            wire = dict(message(capabilities), kind="capabilities.update")
            channel.send(wire)
            assert receive() == wire and channel.last_capabilities == capabilities

        def require_rejected():
            service._payload(peer, channel, packet)
            ack = receive()
            assert (ack["status"], ack["error"]) == ("rejected", "not_granted")
            assert service.store.personal_run(peer_id, run_id) == {}
            assert service.store.scoped_run_reference(peer_id, public, run_id) is None
            assert service.store.dedupe_result(peer_id, packet["message_id"]) is None

        require_rejected()
        stale = original.last_capabilities
        missing_format = phone.desktop_capabilities(service.store.next_revision("capabilities.update"))
        missing_format["items"]["personal_tasks_sync"]["versions"].remove(3)
        send_advertisement(stale)
        require_rejected()
        send_advertisement(missing_format)
        require_rejected()
        current = phone.desktop_capabilities(service.store.next_revision("capabilities.update"))
        send_advertisement(current)
        service._payload(peer, channel, packet)
        assert receive()["status"] == "accepted"
        assert service.store.personal_run(peer_id, run_id) == request
        stored = service.store._personal_run_record(peer_id, run_id)
        latest = phone.desktop_capabilities(service.store.next_revision("capabilities.update"))
        with pytest.raises(PermissionError, match="not been advertised"):
            service._connection_run_authority(peer, channel, stored)
        send_advertisement(latest)
        with pytest.raises(PermissionError, match="reader changed"):
            service._connection_run_authority(peer, channel, stored)


@pytest.mark.parametrize("mode, transport, from_phone", [
    ("two_way", "wifi", True), ("two_way", "bluetooth", False),
    ("phone_import", "wifi", False), ("phone_import", "bluetooth", True),
])
def test_full_import_start_uses_the_original_writer_and_current_ack(tmp_path, monkeypatch, mode, transport, from_phone):
    low = "00000000-0000-4000-8000-000000000000"
    high = "ffffffff-ffff-4fff-bfff-ffffffffffff"
    service, peer, original, _, _ = connection_automation_fixture(tmp_path, monkeypatch, transport,
        peer_id=low if from_phone else high)
    peer_id, public = peer["device_id"], peer["static_public"]
    actor = service.store.identity["device_id"]
    marked_capabilities = phone.desktop_capabilities
    modules = ["notes", "tasks"] if transport == "wifi" else ["notes"]

    def extended(*args, **kwargs):
        caps = marked_capabilities(*args, **kwargs)
        for module in modules:
            caps["items"][f"personal_{module}_sync"]["versions"].append(personal.CONNECTION_CONTENT_VERSION)
        return caps

    monkeypatch.setattr(phone, "desktop_capabilities", extended)
    peer["capabilities"] = extended()
    current = service.store.change_shared_setting(peer_id, public, "content_mode", mode)
    echo = shared.merge(shared.create(peer_id), current, peer_id, actor)
    book = {"book_source": "a" * 64, "sequence": 1, "sha256": "b" * 64}
    service.native_actor_book_source = lambda: book["book_source"]
    service.native_actor_saved_book = lambda: book

    outbound_key, outbound_prefix = b"k" * 32, b"p" * 4
    desktop_socket, phone_socket = socket.socketpair()
    with desktop_socket, phone_socket:
        phone_socket.settimeout(2)
        channel = phone.SecureChannel(desktop_socket, original.sid, outbound_key, outbound_prefix, b"r" * 32, b"q" * 4)
        service.connections[peer_id] = channel
        service.note_controls[channel] = service.note_controls[original] | {"capabilities.update": peer["capabilities"]}
        desktop_socket.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 512 * 1024)
        phone_socket.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 512 * 1024)

        def receive():
            secured = phone.receive_frame(phone_socket, 1 << 20)
            header = {key: value for key, value in secured.items() if key != "ciphertext"}
            nonce = outbound_prefix + header["seq"].to_bytes(8, "big")
            return json.loads(AESGCM(outbound_key).decrypt(
                nonce, base64.b64decode(secured["ciphertext"]), phone.canonical(header)))

        def encrypted_from_phone(body):
            sequence = channel.receive_seq
            header = {"p": phone.PROTOCOL, "sid": phone.b64(channel.sid), "seq": sequence, "dir": "phone_to_desktop"}
            ciphertext = AESGCM(b"r" * 32).encrypt(b"q" * 4 + sequence.to_bytes(8, "big"),
                                                   phone.canonical(body), phone.canonical(header))
            phone.send_frame(phone_socket, dict(header, ciphertext=phone.b64(ciphertext)))
            service._payload(peer, channel, channel.receive())

        def wire_ack(message_id, *, status="accepted", error="none"):
            encrypted_from_phone({"type": "ack", "message_id": message_id, "status": status, "error": error})

        service._payload(peer, channel, message(echo))
        sent_settings = next(wire for wire in [receive() for _ in range(channel.send_seq)] if wire.get("kind") == shared.KIND)
        digest = shared.connection_content_hash(service.store.shared_settings(peer_id, public))
        negotiated_format = 14 if transport == "wifi" else 3
        request = {"format": negotiated_format, "run_id": str(uuid.uuid4()),
                   "trigger": personal.AUTO_CONNECTION_TRIGGER, "modules": modules}
        packet = dict(message({"format": 1, "content_mode": mode, "settings_sha256": digest,
                                "kind": "personal_sync.request", "body": request}), kind=personal.CONNECTION_DATA_KIND)

        def batch_frame(outgoing, records=(), *, expires_ms=None, **changes):
            records = list(records)
            body = {"format": negotiated_format, "run_id": request["run_id"], "batch_id": str(uuid.uuid4()),
                    "sequence": 0, "last": True, "reply": outgoing == from_phone, "records": records,
                    "records_hash": personal.records_hash(records)}
            body.update(changes)
            return dict(message(dict(packet["body"], kind="personal_sync.batch", body=body)),
                        kind=personal.CONNECTION_DATA_KIND, expires_ms=expires_ms or packet["expires_ms"])

        def batch_proof(frame, outgoing, source=channel):
            with service.lock:
                return service._connection_content_batch_authority(peer, source, frame, outgoing=outgoing)

        def proof(wire=packet, source=channel, origin_is_phone=from_phone):
            with service.lock:
                return service._connection_content_start_authority(peer, source, wire, from_phone=origin_is_phone)

        def send_controls(kind, body):
            wire = dict(message(body), kind=kind)
            channel.send(wire)
            assert receive() == wire

        with pytest.raises(PermissionError, match="must be written"):
            proof()
        caps = extended(service.store.next_revision("capabilities.update"))
        old = copy.deepcopy(caps)
        old["items"]["personal_notes_sync"]["versions"].remove(personal.CONNECTION_CONTENT_VERSION)
        send_controls("capabilities.update", old)
        send_controls("grants.update", peer["local_grants"])
        with pytest.raises(PermissionError, match="jointly advertised"):
            proof()
        send_controls("capabilities.update", caps)
        with pytest.raises(PermissionError, match="ACK and echo"):
            proof()
        service._payload(peer, channel, {"type": "ack", "message_id": sent_settings["message_id"],
                                       "status": "accepted", "error": "none"})
        authority = proof()
        assert len(authority) == 64 and proof() == authority
        assert proof(dict(packet, message_id=str(uuid.uuid4()))) != authority
        with pytest.raises(PermissionError, match="elect"):
            proof(origin_is_phone=not from_phone)
        with pytest.raises(PermissionError, match="ACK and echo"):
            proof(dict(packet, body=dict(packet["body"], settings_sha256="f" * 64)))
        service.store.change_shared_setting(peer_id, public, "custom_enabled", True)
        assert proof() == authority
        peer["local_grants"]["revision"] += 1
        with pytest.raises(PermissionError, match="must be written"):
            proof()
        send_controls("grants.update", peer["local_grants"])
        authority = proof()
        book["sequence"] += 1
        assert proof() != authority
        run_id = request["run_id"]
        if from_phone:
            def start(wire):
                service._payload(peer, channel, wire)
                return receive()

            with sqlite3.connect(service.store.database_path) as db:
                db.execute("""CREATE TRIGGER fail_extension_run BEFORE INSERT ON meta
                    WHEN NEW.key LIKE 'personal_run:%' BEGIN SELECT RAISE(ABORT,'synthetic extension save failure'); END""")
            try:
                assert start(packet)["error"] == "temporary_failure"
                assert not service.store.personal_run(peer_id, run_id)
                assert channel not in service.connection_received_starts
            finally:
                with sqlite3.connect(service.store.database_path) as db:
                    db.execute("DROP TRIGGER fail_extension_run")

            real_send = channel.send

            def fail_ack(wire):
                if wire.get("message_id") == packet["message_id"] and wire.get("type") == "ack":
                    raise OSError("synthetic physical ACK failure")
                real_send(wire)

            with monkeypatch.context() as failure:
                failure.setattr(channel, "send", fail_ack)
                with pytest.raises(OSError, match="physical ACK failure"):
                    start(packet)
            stored = service.store._personal_run_record(peer_id, run_id)
            assert stored["connection_content_start"] == {"frame": packet, "ack_written": False}
            with pytest.raises(PermissionError, match="ACK is not confirmed"):
                batch_proof(batch_frame(False), False)
            assert service.store.run_policy(peer_id, run_id) == "connection_only"
            assert service.store.scoped_run_reference(peer_id, public, run_id) is None
            competing_run = str(uuid.uuid4())
            competing = dict(packet, message_id=str(uuid.uuid4()),
                body=dict(packet["body"], body=dict(request, run_id=competing_run)))
            assert start(competing)["error"] == "not_granted"
            assert not service.store.personal_run(peer_id, competing_run)
            same_run_new_frame = dict(packet, message_id=str(uuid.uuid4()))
            assert start(same_run_new_frame)["error"] == "not_granted"
            with sqlite3.connect(service.store.database_path) as db:
                db.execute("""CREATE TRIGGER fail_extension_ack BEFORE UPDATE ON meta
                    WHEN NEW.key LIKE 'personal_run:%' BEGIN SELECT RAISE(ABORT,'synthetic ACK receipt failure'); END""")
            try:
                assert start(packet)["status"] == "duplicate"
                assert service.store._personal_run_record(peer_id, run_id)["connection_content_start"]["ack_written"] is False
            finally:
                with sqlite3.connect(service.store.database_path) as db:
                    db.execute("DROP TRIGGER fail_extension_ack")
            assert start(packet)["status"] == "duplicate"
            assert service.store._personal_run_record(peer_id, run_id)["connection_content_start"]["ack_written"] is True
            batch = {"format": 3, "run_id": run_id, "batch_id": str(uuid.uuid4()), "sequence": 0,
                     "last": True, "reply": False, "records": [], "records_hash": personal.records_hash([])}
            plain = dict(message(batch), kind="personal_sync.batch")
            assert start(plain)["status"] == "rejected"
            assert service.store.dedupe_result(peer_id, plain["message_id"]) is None
        else:
            def receipt():
                return service.store._personal_run_record(peer_id, run_id)["connection_content_start"]

            wire_ack(packet["message_id"])
            assert not service.store.personal_run(peer_id, run_id)
            with sqlite3.connect(service.store.database_path) as db:
                db.execute("""CREATE TRIGGER fail_outgoing_start BEFORE INSERT ON meta
                    WHEN NEW.key LIKE 'personal_run:%' BEGIN SELECT RAISE(ABORT,'synthetic start failure'); END""")
            try:
                sequence = channel.send_seq
                with pytest.raises(sqlite3.IntegrityError, match="start failure"):
                    service._send_connection_content_start(peer, channel, packet)
                assert channel.send_seq == sequence and channel not in service.gui_connection_started
            finally:
                with sqlite3.connect(service.store.database_path) as db:
                    db.execute("DROP TRIGGER fail_outgoing_start")

            def fail_after_commit(wire):
                assert wire == packet
                assert receipt() == {"frame": packet, "ack_received": False}
                raise OSError("synthetic frame write failure")

            with monkeypatch.context() as failure:
                failure.setattr(channel, "send", fail_after_commit)
                with pytest.raises(OSError, match="frame write failure"):
                    service._send_connection_content_start(peer, channel, packet)
            wire_ack(packet["message_id"])
            assert not receipt()["ack_received"]
            with pytest.raises(PermissionError, match="ACK is not confirmed"):
                batch_proof(batch_frame(True), True)
            with pytest.raises(PermissionError, match="already owns"):
                service._send_connection_content_start(peer, channel, dict(packet, message_id=str(uuid.uuid4())))
            service._send_connection_content_start(peer, channel, packet)
            assert receive() == packet
            wire_ack(str(uuid.uuid4()))
            wire_ack(packet["message_id"], status="rejected", error="temporary_failure")
            service.connections[peer_id] = original
            wire_ack(packet["message_id"])
            service._payload(peer, original, {"type": "ack", "message_id": packet["message_id"],
                                              "status": "accepted", "error": "none"})
            service.connections[peer_id] = channel
            with monkeypatch.context() as expired:
                expired.setattr(phone, "now_ms", lambda: packet["expires_ms"])
                wire_ack(packet["message_id"])
            book["sequence"] += 1
            wire_ack(packet["message_id"])
            book["sequence"] -= 1
            assert not receipt()["ack_received"]
            with sqlite3.connect(service.store.database_path) as db:
                db.execute("""CREATE TRIGGER fail_outgoing_ack BEFORE UPDATE ON meta
                    WHEN NEW.key LIKE 'personal_run:%' BEGIN SELECT RAISE(ABORT,'synthetic ACK save failure'); END""")
            try:
                wire_ack(packet["message_id"])
                assert not receipt()["ack_received"]
            finally:
                with sqlite3.connect(service.store.database_path) as db:
                    db.execute("DROP TRIGGER fail_outgoing_ack")
            wire_ack(packet["message_id"], status="accepted" if mode == "two_way" else "duplicate")
            assert receipt()["ack_received"]
            assert service.store.run_policy(peer_id, run_id) == "connection_only"
            assert service.store.scoped_run_reference(peer_id, public, run_id) is None
            assert service.store.outbox_message(peer_id, packet["message_id"]) is None
        def record(kind, value):
            if kind != "notebook":
                value = dict(value, title=kind, created_ms=1)
                if negotiated_format == 14:
                    value["origin_app"] = "notes"
            value["modified_ms"] = 2
            return {"kind": kind, "id": kind, "state": "live", "clock": [{"actor_id": peer_id, "counter": 1}],
                    "hash": personal.projection_hash(value), "modified_ms": 2, "value": value}

        note = record("note", {"text": "chosen note", "html": "", "notebook_id": "notebook", "symbol": "note", "attachments": []})
        notebook = record("notebook", {"name": "chosen book"})
        task = record("task", {"note": "", "due": "", "priority": 2, "completed": False, "remind": False,
                               "lead_days": 0, "reminder_minute": 480, "uid": "task", "parent_uid": "", "order": 0})
        for outgoing in (False, True):
            empty = batch_frame(outgoing, expires_ms=packet["expires_ms"] - 1000)
            body, binding, expiry = batch_proof(empty, outgoing)
            assert body == empty["body"]["body"] and binding == proof() and expiry == empty["expires_ms"]
            longer = batch_frame(outgoing, expires_ms=packet["expires_ms"] + 1000)
            assert batch_proof(longer, outgoing)[2] == packet["expires_ms"]
            with pytest.raises(PermissionError, match="mode, format, or leg"):
                batch_proof(batch_frame(outgoing, reply=outgoing != from_phone), outgoing)
            with pytest.raises(PermissionError, match="mode, format, or leg"):
                batch_proof(batch_frame(outgoing, format=14 if negotiated_format == 3 else 3), outgoing)
            with pytest.raises(ValueError, match="sequence-zero"):
                batch_proof(batch_frame(outgoing, sequence=1), outgoing)
            with pytest.raises(ValueError, match="sequence-zero"):
                batch_proof(batch_frame(outgoing, records_hash="f" * 64), outgoing)
            if outgoing and mode == "phone_import":
                for forbidden in (note, notebook):
                    with pytest.raises(PermissionError, match="import direction"):
                        batch_proof(batch_frame(outgoing, [forbidden]), outgoing)
            else:
                batch_proof(batch_frame(outgoing, [note, notebook]), outgoing)
            if "tasks" in modules:
                batch_proof(batch_frame(outgoing, [task]), outgoing)
            else:
                with pytest.raises(PermissionError, match="selected modules"):
                    batch_proof(batch_frame(outgoing, [task]), outgoing)
            assert service.store.dedupe_result(peer_id, empty["message_id"]) is None
        changed_hash = batch_frame(from_phone)
        changed_hash["body"]["settings_sha256"] = "f" * 64
        with pytest.raises(PermissionError, match="mode, format, or leg"):
            batch_proof(changed_hash, from_phone)
        def stage(wire):
            service._payload(peer, channel, wire)
            ack = receive()
            assert ack["type"] == "ack" and ack["message_id"] == wire["message_id"]
            return ack

        def batches_in_storage():
            with sqlite3.connect(service.store.database_path) as db:
                return db.execute("SELECT message_id,expires_ms FROM personal_batch WHERE peer_id=? AND run_id=? ORDER BY sequence",
                                  (peer_id, run_id)).fetchall()

        raw = b"%PDF-1.7\n" + bytes(range(256)) * (personal.CHUNK_RAW // 256 + 1) + b"\n%%EOF\n"
        assert personal.CHUNK_RAW < len(raw) < 2 * personal.CHUNK_RAW
        encoded = "data:application/pdf;base64," + base64.b64encode(raw).decode("ascii")
        attachment, _ = personal.attachment_descriptor({"id": "original", "name": "original.pdf", "data": encoded})
        original_note = record("note", dict(note["value"], attachments=[attachment]))
        source = {"sha256": attachment["sha256"], "data": encoded}
        incoming_digest = personal.records_hash([original_note, notebook])
        part1 = batch_frame(False, [original_note], last=False, records_hash=incoming_digest)
        part2 = batch_frame(False, [notebook], sequence=1, records_hash=incoming_digest, expires_ms=part1["expires_ms"] - 1500)

        def incoming_metadata():
            with sqlite3.connect(service.store.database_path) as db:
                return service.store._load_attachment_metadata(db, peer_id, run_id, not from_phone, incoming_digest,
                                                               source["sha256"], "incoming")

        def begin_incoming_leg():
            initial_deadline = part1["expires_ms"] if from_phone else outbound_deadline - (500 if sources else 0)
            with sqlite3.connect(service.store.database_path) as db:
                db.execute("""CREATE TRIGGER fail_batch BEFORE INSERT ON personal_batch
                    BEGIN SELECT RAISE(ABORT,'synthetic batch save failure'); END""")
            try:
                assert stage(part1)["error"] == "temporary_failure"
                assert not batches_in_storage() and service.store.dedupe_result(peer_id, part1["message_id"]) is None
            finally:
                with sqlite3.connect(service.store.database_path) as db:
                    db.execute("DROP TRIGGER fail_batch")
            assert stage(part1)["status"] == "accepted" and service.store.received_matches(peer_id, part1)
            assert incoming_metadata() is None
            with pytest.raises(PermissionError, match="all incoming batch ACK writes"):
                service._request_connection_content_originals(peer, channel, part1)
            assert stage(part1)["status"] == "duplicate"
            assert service.store.dedupe_result(peer_id, part1["message_id"]) == ("rejected", "invalid_schema")
            assert stage(dict(part2, message_id=part1["message_id"]))["error"] == "invalid_schema"
            wrong_final = batch_frame(False, [note], sequence=1, records_hash=incoming_digest, expires_ms=part2["expires_ms"])
            assert stage(wrong_final)["error"] == "invalid_schema"
            assert service.store.dedupe_result(peer_id, wrong_final["message_id"]) is None
            assert batches_in_storage() == [(part1["message_id"], initial_deadline)]
            assert incoming_metadata() is None
            with sqlite3.connect(service.store.database_path) as db:
                db.execute("""CREATE TRIGGER fail_incoming_original BEFORE INSERT ON personal_attachment_transfer
                    WHEN NEW.direction='incoming' BEGIN SELECT RAISE(ABORT,'synthetic incoming original failure'); END""")
            try:
                assert stage(part2)["error"] == "temporary_failure"
                assert not service.store.received_matches(peer_id, part2) and incoming_metadata() is None
                assert batches_in_storage() == [(part1["message_id"], initial_deadline)]
            finally:
                with sqlite3.connect(service.store.database_path) as db:
                    db.execute("DROP TRIGGER fail_incoming_original")

        if from_phone:
            begin_incoming_leg()
        else:
            assert stage(part1)["error"] == "not_granted"
            assert not service.store.received_matches(peer_id, part1) and incoming_metadata() is None

        sources = []
        if mode == "two_way":
            records = [original_note, notebook]
            digest = personal.records_hash(records)
            outgoing = [batch_frame(True, [original_note], last=False, records_hash=digest),
                        batch_frame(True, [notebook], sequence=1, records_hash=digest)]
            sources = [source]
            with pytest.raises(ValueError, match="do not match the manifest"):
                service._send_connection_content_batches(peer, channel, outgoing)
            wrong = dict(source, data="data:application/pdf;base64," + base64.b64encode(raw[:-1] + b"X").decode("ascii"))
            with pytest.raises(ValueError, match="source changed"):
                service._send_connection_content_batches(peer, channel, outgoing, sources=[wrong])
        elif "tasks" in modules:
            second_task = dict(task, id="task-z")
            digest = personal.records_hash([task, second_task])
            outgoing = [batch_frame(True, [task], last=False, records_hash=digest),
                        batch_frame(True, [second_task], sequence=1, records_hash=digest)]
        else:
            outgoing = [batch_frame(True)]
        if mode == "phone_import":
            with pytest.raises(PermissionError, match="import direction"):
                service._send_connection_content_batches(peer, channel, [batch_frame(True, [original_note])], sources=[source])

        if not from_phone:
            for frame in outgoing:
                frame["expires_ms"] = part1["expires_ms"] - 500
        outbound_deadline = part2["expires_ms"] if from_phone else part1["expires_ms"] - 500

        def send_group():
            return service._send_connection_content_batches(peer, channel, outgoing, sources=sources)

        def original_metadata():
            with sqlite3.connect(service.store.database_path) as db:
                return service.store._load_attachment_metadata(db, peer_id, run_id, from_phone, digest,
                                                               source["sha256"], "outgoing")

        def original_request(ranges, *, sha=None, **changes):
            body = {"format": 2, "run_id": run_id, "reply": from_phone, "records_hash": digest,
                    "wants": [{"sha256": sha or source["sha256"], "ranges": ranges}]}
            body.update(changes)
            return dict(message(dict(packet["body"], kind="personal_sync.attachment_request", body=body)),
                        kind=personal.CONNECTION_DATA_KIND)

        def original_window(wire, reader=channel):
            return service._connection_content_outgoing_original_window(peer, reader, wire)

        def original_result(**changes):
            body = {"format": 2, "run_id": run_id, "reply": from_phone, "records_hash": digest,
                    "sha256": source["sha256"], "state": "complete", "error": "none"}
            body.update(changes)
            return dict(message(dict(packet["body"], kind="personal_sync.attachment_result", body=body)),
                        kind=personal.CONNECTION_DATA_KIND)

        first_outgoing = outgoing[0]

        def stage_outgoing_with_failures():
            with sqlite3.connect(service.store.database_path) as db:
                db.execute(f"""CREATE TRIGGER fail_batch_send BEFORE INSERT ON outbox
                    WHEN NEW.kind='{personal.CONNECTION_DATA_KIND}'
                    BEGIN SELECT RAISE(ABORT,'synthetic outbox failure'); END""")
            try:
                with pytest.raises(sqlite3.IntegrityError, match="outbox failure"):
                    send_group()
                assert service.store.outbox_message(peer_id, first_outgoing["message_id"]) is None
            finally:
                with sqlite3.connect(service.store.database_path) as db:
                    db.execute("DROP TRIGGER fail_batch_send")

            if sources:
                with sqlite3.connect(service.store.database_path) as db:
                    db.execute("""CREATE TRIGGER fail_original_chunk BEFORE INSERT ON personal_attachment_chunk
                        BEGIN SELECT RAISE(ABORT,'synthetic chunk failure'); END""")
                try:
                    with pytest.raises(sqlite3.IntegrityError, match="chunk failure"):
                        send_group()
                    assert service.store.outbox_message(peer_id, first_outgoing["message_id"]) is None
                    assert original_metadata() is None
                finally:
                    with sqlite3.connect(service.store.database_path) as db:
                        db.execute("DROP TRIGGER fail_original_chunk")

            def fail_batch_write(wire):
                assert wire == first_outgoing and service.store.outbox_message(peer_id, wire["message_id"]) == wire
                if sources:
                    assert original_metadata()["expires_ms"] == outbound_deadline
                raise OSError("synthetic batch write failure")

            with monkeypatch.context() as failed:
                failed.setattr(channel, "send", fail_batch_write)
                with pytest.raises(OSError, match="batch write failure"):
                    send_group()

        def finish_incoming_leg():
            def fail_second_batch_ack(wire):
                assert wire["message_id"] == part2["message_id"] and wire["status"] == "accepted"
                assert service.store.received_matches(peer_id, part2)
                raise OSError("synthetic incoming batch ACK failure")

            with monkeypatch.context() as failure:
                failure.setattr(channel, "send", fail_second_batch_ack)
                with pytest.raises(OSError, match="incoming batch ACK failure"):
                    service._payload(peer, channel, part2)
            with pytest.raises(PermissionError, match="does not match the admitted batch"):
                service._request_connection_content_originals(peer, channel, part2)
            with sqlite3.connect(service.store.database_path) as db:
                db.execute("""CREATE TRIGGER fail_incoming_batch_ack BEFORE UPDATE OF state ON inbox
                    WHEN NEW.state='staged_ack_written' BEGIN SELECT RAISE(ABORT,'synthetic batch ACK receipt failure'); END""")
            try:
                assert stage(part2)["status"] == "duplicate"
                with pytest.raises(PermissionError, match="does not match the admitted batch"):
                    service._request_connection_content_originals(peer, channel, part2)
            finally:
                with sqlite3.connect(service.store.database_path) as db:
                    db.execute("DROP TRIGGER fail_incoming_batch_ack")
            native_original = incoming_metadata()
            assert native_original["attachment_id"] == attachment["attachment_id"]
            assert native_original["sha256"] == attachment["sha256"] and native_original["size"] == len(raw)
            assert native_original["mime"] == attachment["mime"] and native_original["total_chunks"] == 2
            assert native_original["transport_policy"] == "connection_only" and not native_original["complete"]
            assert native_original["reply"] is not from_phone and native_original["expires_ms"] == part2["expires_ms"]
            assert stage(part2)["status"] == "duplicate" and incoming_metadata() == native_original

            def book_handoff(final=part2, reader=channel):
                return service._connection_content_book_handoff(peer, reader, final)

            with pytest.raises(PermissionError, match="verified full original"):
                book_handoff()
            with pytest.raises(PermissionError, match="final frame"):
                book_handoff(part1)

            def ask_originals():
                service._request_connection_content_originals(peer, channel, part2)

            def pull_row():
                with sqlite3.connect(service.store.database_path) as db:
                    return db.execute("SELECT message_id,last_error FROM outbox WHERE peer_id=? AND transport_policy LIKE '%:pull'",
                                      (peer_id,)).fetchone()

            with sqlite3.connect(service.store.database_path) as db:
                db.execute("""CREATE TRIGGER fail_request_stage BEFORE INSERT ON outbox
                    WHEN NEW.transport_policy LIKE '%:pull' BEGIN SELECT RAISE(ABORT,'synthetic request stage failure'); END""")
            try:
                with pytest.raises(sqlite3.IntegrityError, match="request stage failure"):
                    ask_originals()
                assert pull_row() is None
            finally:
                with sqlite3.connect(service.store.database_path) as db:
                    db.execute("DROP TRIGGER fail_request_stage")

            def fail_request_write(wire):
                assert pull_row() == (wire["message_id"], "")
                raise OSError("synthetic request write failure")

            with monkeypatch.context() as failure:
                failure.setattr(channel, "send", fail_request_write)
                with pytest.raises(OSError, match="request write failure"):
                    ask_originals()
            pull_id, _ = pull_row()
            wire_ack(pull_id)
            assert pull_row() == (pull_id, "")
            ask_originals()
            request_frame = receive()
            expected_request = {"format": 2, "run_id": run_id, "reply": not from_phone,
                                "records_hash": incoming_digest, "wants": [{"sha256": source["sha256"], "ranges": [[0, 2]]}]}
            assert request_frame["message_id"] == pull_id and request_frame["body"]["body"] == expected_request
            assert request_frame["expires_ms"] == part2["expires_ms"]
            assert not any(wire["message_id"] == pull_id for wire in service.store.pending(peer_id, transport))

            def original_chunk(index, contents, **changes):
                body = {"format": 2, "run_id": run_id, "reply": not from_phone, "records_hash": incoming_digest,
                        "sha256": source["sha256"], "index": index, "data": base64.b64encode(contents).decode("ascii")}
                body.update(changes)
                return dict(message(dict(packet["body"], kind="personal_sync.attachment_chunk", body=body)),
                            kind=personal.CONNECTION_DATA_KIND)

            def receive_chunk(wire):
                encrypted_from_phone(wire)
                ack = receive()
                assert ack["type"] == "ack" and ack["message_id"] == wire["message_id"]
                return ack

            first_bytes, final_bytes = raw[:personal.CHUNK_RAW], raw[personal.CHUNK_RAW:]
            first_input, last_input = original_chunk(0, first_bytes), original_chunk(1, final_bytes)
            assert receive_chunk(first_input)["error"] == "not_granted"
            assert not service.store.received_matches(peer_id, first_input)
            service.connections[peer_id] = original
            wire_ack(pull_id)
            service.connections[peer_id] = channel
            assert pull_row() == (pull_id, "")
            wire_ack(pull_id, status="duplicate")
            assert pull_row() == (pull_id, "connection_content_acked")
            seq = channel.send_seq
            ask_originals()
            assert channel.send_seq == seq
            for wrong_chunk in (original_chunk(0, first_bytes, sha256="f" * 64), original_chunk(2, final_bytes),
                                original_chunk(0, first_bytes, reply=from_phone), original_chunk(0, first_bytes[:-1])):
                assert receive_chunk(wrong_chunk)["status"] == "rejected"
                assert not service.store.received_matches(peer_id, wrong_chunk)
            service.connections[peer_id] = original
            assert receive_chunk(first_input)["error"] == "not_granted"
            service.connections[peer_id] = channel
            with sqlite3.connect(service.store.database_path) as db:
                db.execute("""CREATE TRIGGER fail_incoming_chunk BEFORE INSERT ON personal_attachment_chunk
                    WHEN NEW.direction='incoming' BEGIN SELECT RAISE(ABORT,'synthetic incoming chunk failure'); END""")
            try:
                assert receive_chunk(first_input)["error"] == "temporary_failure"
                assert not service.store.received_matches(peer_id, first_input)
            finally:
                with sqlite3.connect(service.store.database_path) as db:
                    db.execute("DROP TRIGGER fail_incoming_chunk")
            assert receive_chunk(first_input)["status"] == "accepted"
            assert receive_chunk(first_input)["status"] == "duplicate" and not incoming_metadata()["complete"]
            assert receive_chunk(dict(first_input, message_id=str(uuid.uuid4())))["status"] == "rejected"
            bad_end = original_chunk(1, final_bytes[:-1] + b"X")
            assert receive_chunk(bad_end)["error"] == "invalid_schema"
            assert not service.store.received_matches(peer_id, bad_end) and not incoming_metadata()["complete"]

            def fail_last_chunk_ack(wire):
                assert wire["message_id"] == last_input["message_id"] and wire["status"] == "accepted"
                assert incoming_metadata()["complete"] and pull_row() is not None
                raise OSError("synthetic incoming chunk ACK failure")

            with monkeypatch.context() as failure:
                failure.setattr(channel, "send", fail_last_chunk_ack)
                with pytest.raises(OSError, match="incoming chunk ACK failure"):
                    encrypted_from_phone(last_input)
            assert pull_row() is not None and incoming_metadata()["complete"]
            with pytest.raises(PermissionError, match="original window to complete"):
                book_handoff()
            assert receive_chunk(last_input)["status"] == "duplicate"
            assert pull_row() is None
            assert receive_chunk(last_input)["status"] == "duplicate"
            verified = io.BytesIO()
            assert service.store.verify_incoming_attachment(peer_id, run_id, not from_phone, incoming_digest,
                                                           source["sha256"], verified)
            assert verified.getvalue() == raw
            handoff = book_handoff()
            assert handoff["peer"] == peer_id and handoff["reader"] == channel.reader_nonce
            assert handoff["authority"] == proof() and handoff["saved_book"] == book
            assert handoff["batch"]["message_id"] == part2["message_id"] and handoff["batch"]["records"] == [original_note, notebook]
            assert len(phone.unb64(handoff["batch"]["commit_token"], 32)) == 32
            assert handoff["originals"] == {attachment["sha256"]: encoded} and handoff["deadline"] == part2["expires_ms"]
            assert service.store.has_personal_batch(peer_id, part2["message_id"], handoff["batch"]["commit_token"])
            with pytest.raises(PermissionError, match="reader is unavailable"):
                book_handoff(reader=original)
            with monkeypatch.context() as restore:
                restore.setattr(service, "personal_sync_available", lambda: False)
                with pytest.raises(PermissionError, match="reader is unavailable"):
                    book_handoff()
            book["sequence"] += 1
            with pytest.raises(PermissionError, match="authority changed"):
                book_handoff()
            book["sequence"] -= 1
            assert book_handoff() == handoff
            seq = channel.send_seq
            ask_originals()
            assert channel.send_seq == seq
            assert batches_in_storage() == [(part["message_id"], part2["expires_ms"]) for part in (part1, part2)]
            assert service.store.ready_personal_batches() == []
            assert service.store._personal_run_record(peer_id, run_id)["connection_content_start"]["batch_expires_ms"] == part2["expires_ms"]
            if sources and not from_phone:
                assert original_metadata()["expires_ms"] == part2["expires_ms"]
                wants = [{"sha256": source["sha256"], "ranges": [[0, 2]]}]
                chunks = service.store.requested_attachment_chunks(peer_id, run_id, from_phone, digest, wants,
                                                                    transport, connection_bound=True)
                assert [index for _, index, _ in chunks] == [0, 1]
                assert b"".join(chunk for _, _, chunk in chunks) == raw
            else:
                assert original_metadata() is None
            with monkeypatch.context() as expired:
                expired.setattr(phone, "now_ms", lambda: part2["expires_ms"])
                assert stage(part1)["error"] == "not_granted"
            return handoff

        if from_phone:
            with pytest.raises(PermissionError, match="original native book receipt"):
                send_group()
            assert service.store.outbox_message(peer_id, first_outgoing["message_id"]) is None
            handoff = finish_incoming_leg()
            assert handoff["batch"]["records"] == [original_note, notebook]
            book = dict(book, sequence=book["sequence"] + 1, sha256="c" * 64)
            with service.lock:
                service._record_connection_content_book_receipt(peer, channel, part2, handoff, book)
            service._send_connection_content_original_results(peer, channel, part2)
            result_frame = receive()
            assert result_frame["body"]["kind"] == "personal_sync.attachment_result"
            with pytest.raises(PermissionError, match="incoming original results"):
                send_group()
            assert service.store.outbox_message(peer_id, first_outgoing["message_id"]) is None
            wire_ack(result_frame["message_id"])
        else:
            stage_outgoing_with_failures()
            assert stage(part1)["error"] == "not_granted"
            assert not service.store.received_matches(peer_id, part1)

        if from_phone:
            stage_outgoing_with_failures()
        authority = batch_proof(first_outgoing, True)[1]
        sequence = channel.send_seq
        wire_ack(first_outgoing["message_id"])
        assert channel.send_seq == sequence
        assert service.store.next_outbound_connection_batch(peer_id, authority, run_id) == first_outgoing
        assert not any(wire in outgoing for wire in service.store.pending(peer_id, transport, connection_authority=authority))
        assert not service._send_message_locked(channel, peer_id, first_outgoing)
        send_group()
        assert receive() == first_outgoing
        if sources:
            with pytest.raises(PermissionError, match="all outgoing batch"):
                original_window(original_request([[0, 2]]))
        else:
            with pytest.raises(PermissionError, match="outside the selected notes leg"):
                original_window(original_request([[0, 2]]))
        sequence = channel.send_seq
        wire_ack(outgoing[-1]["message_id"] if len(outgoing) > 1 else str(uuid.uuid4()))
        service.connections[peer_id] = original
        wire_ack(first_outgoing["message_id"])
        service.connections[peer_id] = channel
        assert channel.send_seq == sequence
        assert service.store.next_outbound_connection_batch(peer_id, authority, run_id) == first_outgoing
        with sqlite3.connect(service.store.database_path) as db:
            db.execute(f"""CREATE TRIGGER fail_batch_ack BEFORE UPDATE ON outbox
                WHEN NEW.kind='{personal.CONNECTION_DATA_KIND}'
                BEGIN SELECT RAISE(ABORT,'synthetic outbox ACK failure'); END""")
        try:
            wire_ack(first_outgoing["message_id"])
            assert channel.send_seq == sequence
        finally:
            with sqlite3.connect(service.store.database_path) as db:
                db.execute("DROP TRIGGER fail_batch_ack")
        wire_ack(first_outgoing["message_id"], status="duplicate")
        if len(outgoing) > 1:
            assert receive() == outgoing[1]
            if sources:
                with pytest.raises(PermissionError, match="all outgoing batch"):
                    original_window(original_request([[0, 2]]))
            wire_ack(outgoing[1]["message_id"])
        assert service.store.next_outbound_connection_batch(peer_id, authority, run_id) is None
        send_group()
        assert channel.send_seq == sequence + len(outgoing) - 1
        if sources:
            pull = original_request([[0, 2]])
            if not from_phone:
                assert stage(part1)["error"] == "not_granted"
                assert not service.store.received_matches(peer_id, part1)
            result = original_result()
            result["expires_ms"] = outbound_deadline - (1200 if from_phone else 500)
            before_window = channel.send_seq
            chunks, binding, deadline = original_window(pull)
            assert binding == authority and deadline == outbound_deadline
            assert [chunk["index"] for chunk in chunks] == [0, 1]
            assert all(chunk["reply"] == from_phone and chunk["sha256"] == source["sha256"] for chunk in chunks)
            assert b"".join(base64.b64decode(chunk["data"]) for chunk in chunks) == raw
            assert service.store.dedupe_result(peer_id, pull["message_id"]) is None
            assert channel.send_seq == before_window
            assert stage(result)["error"] == "not_granted"
            assert not service.store.received_matches(peer_id, result)
            for bad in (original_request([[0, 1]], sha="f" * 64), original_request([[0, 1]], records_hash="a" * 64)):
                with pytest.raises(PermissionError, match="No current outgoing original"):
                    original_window(bad)
            with pytest.raises(PermissionError, match="selected notes leg"):
                original_window(original_request([[0, 1]], reply=not from_phone))
            with pytest.raises(PermissionError, match="at most eight"):
                original_window(original_request([[0, 9]]))
            with pytest.raises(PermissionError, match="outside the staged file"):
                original_window(original_request([[0, 3]]))
            with pytest.raises(PermissionError, match="reader is unavailable"):
                original_window(pull, original)
            with monkeypatch.context() as expired:
                expired.setattr(phone, "now_ms", lambda: outbound_deadline)
                with pytest.raises(PermissionError, match="group expired"):
                    original_window(pull)

            pull["expires_ms"] = outbound_deadline - (1000 if from_phone else 200)
            competing_pull = dict(pull, message_id=str(uuid.uuid4()))
            with sqlite3.connect(service.store.database_path) as db:
                db.execute("""CREATE TRIGGER fail_window BEFORE INSERT ON outbox
                    WHEN NEW.transport_policy LIKE '%:original:%'
                    BEGIN SELECT RAISE(ABORT,'synthetic original stage failure'); END""")
            try:
                assert stage(pull)["error"] == "temporary_failure"
                assert not service.store.received_matches(peer_id, pull)
            finally:
                with sqlite3.connect(service.store.database_path) as db:
                    db.execute("DROP TRIGGER fail_window")
            sent_frames = []
            real_send = channel.send

            def fail_last_original(wire):
                if wire.get("kind") == personal.CONNECTION_DATA_KIND:
                    sent_frames.append(wire)
                    if wire["body"]["body"]["index"] == 1:
                        raise OSError("synthetic original write failure")
                real_send(wire)

            with monkeypatch.context() as failure:
                failure.setattr(channel, "send", fail_last_original)
                with pytest.raises(OSError, match="original write failure"):
                    service._payload(peer, channel, pull)
            first, unprinted = sent_frames
            initial_ack = receive()
            assert initial_ack["message_id"] == pull["message_id"] and initial_ack["status"] == "accepted"
            assert receive() == first
            assert service.store.received_matches(peer_id, pull)
            assert first["expires_ms"] == unprinted["expires_ms"] == pull["expires_ms"]
            assert original_metadata()["expires_ms"] == pull["expires_ms"]
            wire_ack(unprinted["message_id"])
            assert service.store.outbox_message(peer_id, unprinted["message_id"]) == unprinted
            assert stage(competing_pull)["error"] == "temporary_failure"
            assert not service.store.received_matches(peer_id, competing_pull)
            assert stage(result)["error"] == "not_granted"
            service.connections[peer_id] = original
            wire_ack(first["message_id"])
            service.connections[peer_id] = channel
            assert service.store.outbox_message(peer_id, first["message_id"]) == first
            wire_ack(first["message_id"])
            assert service.store.outbox_message(peer_id, first["message_id"]) is None
            assert stage(result)["error"] == "not_granted"
            assert stage(pull)["status"] == "duplicate"
            assert receive() == unprinted
            wire_ack(unprinted["message_id"], status="duplicate")
            assert service.store.outbox_message(peer_id, unprinted["message_id"]) is None
            sent_sequence = channel.send_seq
            assert stage(pull)["status"] == "duplicate"
            assert channel.send_seq == sent_sequence + 1
            assert b"".join(base64.b64decode(frame["body"]["body"]["data"]) for frame in sent_frames) == raw
            with sqlite3.connect(service.store.database_path) as db:
                for frame in sent_frames:
                    assert service.store._connection_chunk_receipt(db, peer_id, f"connection_only:{authority}:{run_id}",
                                                                  frame["body"]["body"])
            with sqlite3.connect(service.store.database_path) as db:
                key = (peer_id, run_id)
                where = "WHERE peer_id=? AND run_id=? AND direction='outgoing' AND chunk_index=1"
                missing = db.execute("SELECT * FROM personal_attachment_chunk " + where, key).fetchone()
                db.execute("DELETE FROM personal_attachment_chunk " + where, key)
            try:
                with pytest.raises(PermissionError, match="window is incomplete"):
                    original_window(pull)
            finally:
                with sqlite3.connect(service.store.database_path) as db:
                    db.execute("INSERT INTO personal_attachment_chunk VALUES(?,?,?,?,?,?,?,?)", missing)

            for bad in (original_result(reply=not from_phone), original_result(sha256="f" * 64),
                        original_result(records_hash="a" * 64), original_result(state="failed", error="save_failed")):
                assert stage(bad)["error"] == "not_granted"
                assert not service.store.received_matches(peer_id, bad)
            service.connections[peer_id] = original
            assert stage(result)["error"] == "not_granted"
            service.connections[peer_id] = channel
            with sqlite3.connect(service.store.database_path) as db:
                db.execute("""CREATE TRIGGER fail_original_result BEFORE UPDATE OF complete ON personal_attachment_transfer
                    WHEN NEW.complete=1 BEGIN SELECT RAISE(ABORT,'synthetic original result failure'); END""")
            try:
                assert stage(result)["error"] == "temporary_failure"
                assert not original_metadata()["complete"] and not service.store.received_matches(peer_id, result)
            finally:
                with sqlite3.connect(service.store.database_path) as db:
                    db.execute("DROP TRIGGER fail_original_result")

            def fail_result_write(wire):
                assert wire["message_id"] == result["message_id"] and wire["status"] == "accepted"
                assert original_metadata()["complete"] and service.store.received_matches(peer_id, result)
                raise OSError("synthetic result ACK failure")

            with monkeypatch.context() as failure:
                failure.setattr(channel, "send", fail_result_write)
                with pytest.raises(OSError, match="result ACK failure"):
                    service._payload(peer, channel, result)
            if not from_phone:
                assert stage(part1)["error"] == "not_granted"
                assert not service.store.received_matches(peer_id, part1)
            assert stage(result)["status"] == "duplicate"
            assert original_metadata()["expires_ms"] == result["expires_ms"]
            assert stage(dict(result, message_id=str(uuid.uuid4())))["error"] == "not_granted"
            assert stage(dict(result, expires_ms=result["expires_ms"] + 1))["error"] == "invalid_schema"
        else:
            assert stage(original_result())["error"] == "not_granted"

        if not from_phone:
            begin_incoming_leg()
            finish_incoming_leg()

        service.store.change_shared_setting(peer_id, public, "content_mode", mode)
        with pytest.raises(PermissionError, match="ACK and echo"):
            proof()
        with pytest.raises(PermissionError, match="ACK and echo"):
            batch_proof(batch_frame(from_phone), from_phone)
        service.connections[peer_id] = original
        with pytest.raises(PermissionError, match="reader is unavailable"):
            proof()
        if from_phone:
            assert start(packet)["error"] == "not_granted"
        assert stage(part2)["error"] == "not_granted"
        assert service.store.personal_run(peer_id, run_id) == request
        assert service.store.dedupe_result(peer_id, packet["message_id"]) is None


def test_current_phone_membership_arrives_only_after_complete_bound_manifest(tmp_path, monkeypatch):
    service, peer, channel = fixture(tmp_path, monkeypatch)
    manifest = scope.create(["note-%03d" % n for n in range(100)], ["task"])
    parts = scope.chunks(manifest, 32)
    packet = frame(parts[-1]); service._payload(peer, channel, packet)
    assert channel.sent[-1]["status"] == "accepted"
    with pytest.raises(PermissionError):
        service.current_content_scope(peer["device_id"], peer["static_public"], scope.reference(manifest))
    for part in parts[:-1]:
        service._payload(peer, channel, frame(part))
    assert service.current_content_scope(peer["device_id"], peer["static_public"], scope.reference(manifest)) == manifest
    service._payload(peer, channel, packet)
    assert channel.sent[-1]["status"] == "accepted"
    service.connections[peer["device_id"]] = Channel()
    with pytest.raises(PermissionError):
        service.current_content_scope(peer["device_id"], peer["static_public"], scope.reference(manifest))


@pytest.mark.parametrize("change", ["mode", "grants", "task_grant", "key", "capability", "expired", "altered"])
def test_scope_cannot_bypass_current_choice_session_or_message_identity(tmp_path, monkeypatch, change):
    service, peer, channel = fixture(tmp_path, monkeypatch)
    manifest = scope.create(["mobile-note"], [])
    packet = frame(scope.chunks(manifest)[0])
    if change == "mode":
        service.store.change_shared_setting(peer["device_id"], peer["static_public"], "content_mode", "two_way")
    elif change == "grants": service.note_controls[channel].pop("grants.update")
    elif change == "task_grant": peer["local_grants"]["grants"]["personal_tasks_sync"] = False
    elif change == "key":
        previous = copy.deepcopy(peer); peer["static_public"] = phone.b64(b"n" * 32); peer = previous
    elif change == "capability": peer["capabilities"]["items"]["personal_tasks_sync"]["versions"].remove(scope.VERSION)
    elif change == "expired": packet["created_ms"] -= 120000; packet["expires_ms"] -= 120000
    elif change == "altered":
        service._payload(peer, channel, packet)
        packet = copy.deepcopy(packet); packet["body"] = scope.chunks(scope.advance(manifest, ["other-note"], []))[0]
    service._payload(peer, channel, packet)
    assert channel.sent[-1]["status"] == "rejected"


def test_scoped_transfer_requires_current_capabilities_on_both_sides():
    items = phone.desktop_capabilities()["items"]
    assert scope.supported(items, items)
    legacy = copy.deepcopy(items)
    for item in legacy.values():
        item["versions"] = [version for version in item["versions"] if version < 9]
    assert not scope.supported(items, legacy)


def test_manual_single_note_uses_existing_transfer_even_without_phone_membership(tmp_path, monkeypatch):
    service, peer, channel = fixture(tmp_path, monkeypatch)
    import magnolie_personal_sync as personal
    value = {"title": "Selected", "text": "Send again", "html": "", "notebook_id": "", "symbol": "note",
             "created_ms": 1, "modified_ms": 2, "attachments": []}
    record = {"kind": "note", "id": "organizer-note", "state": "live", "clock": [{"actor_id": str(uuid.uuid4()), "counter": 1}],
              "hash": personal.projection_hash(value), "modified_ms": 2, "value": value}
    for _ in range(2):
        run = str(uuid.uuid4())
        request = {"format": 3, "run_id": run, "trigger": "manual", "modules": ["notes"],
                   "send_item": {"kind": "note", "id": "organizer-note"}}
        batch = {"format": 3, "run_id": run, "batch_id": str(uuid.uuid4()), "sequence": 0, "last": True,
                 "reply": False, "records": [record], "records_hash": personal.records_hash([record])}
        service.send_personal_sync_run(peer["device_id"], request, [batch], [])
        outgoing = [item for item in channel.sent if item.get("body", {}).get("run_id") == run]
        assert [item["kind"] for item in outgoing] == ["personal_sync.request", "personal_sync.batch"]
        assert outgoing[-1]["body"]["records"] == [record]


@pytest.mark.parametrize("kind", ["note", "task"])
def test_phone_single_send_requires_scope_and_stages_only_the_selected_entry(tmp_path, monkeypatch, kind):
    import magnolie_personal_sync as personal
    service, peer, channel = fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(phone, "PERSONAL_COMMIT_SECONDS", 0)
    manifest = scope.create(["mobile-note", "other-note"], ["mobile-task", "other-task"])
    service._payload(peer, channel, frame(scope.chunks(manifest)[0]))
    selected = {"kind": kind, "id": "mobile-" + kind}
    request = {"format": 14, "run_id": str(uuid.uuid4()), "trigger": "manual",
               "modules": ["notes" if kind == "note" else "tasks"], "send_item": selected}
    naked = dict(message(request), kind="personal_sync.request")
    service._payload(peer, channel, naked)
    assert channel.sent[-1]["status"] == "rejected"
    assert service.store.personal_run(peer["device_id"], request["run_id"]) == {}
    wrapped = dict(message(scope.wrap("personal_sync.request", request, manifest)), kind=scope.DATA_KIND)
    service._payload(peer, channel, wrapped)
    assert channel.sent[-1]["status"] == "accepted"
    value = {"title": "Chosen entry", "created_ms": 1, "modified_ms": 2, "origin_app": "notes"}
    if kind == "note":
        value.update(text="Chosen text", html="", notebook_id="", symbol="note", attachments=[])
    else:
        value.update(note="Chosen task", due="", priority=2, completed=False, remind=False,
                     lead_days=0, reminder_minute=480, uid="mobile-task-uid", parent_uid="", order=0)
    record = {"kind": kind, "id": selected["id"], "state": "live",
              "clock": [{"actor_id": peer["device_id"], "counter": 1}], "hash": personal.projection_hash(value),
              "modified_ms": 2, "value": value}
    body = {"format": 14, "run_id": request["run_id"], "batch_id": str(uuid.uuid4()), "sequence": 0,
            "last": True, "reply": False, "records": [record], "records_hash": personal.records_hash([record])}
    foreign = copy.deepcopy(body); foreign["records"][0]["id"] = "other-" + kind
    foreign["records_hash"] = personal.records_hash(foreign["records"])
    with pytest.raises(ValueError, match="outside selected"):
        service.store.stage_personal_batch(peer["device_id"], dict(message(foreign), kind="personal_sync.batch"))
    events = []
    service.callback = lambda name, payload: events.append((name, payload))
    service._payload(peer, channel, dict(message(scope.wrap("personal_sync.batch", body, manifest)), kind=scope.DATA_KIND))
    emitted = [payload for name, payload in events if name == "personal_sync" and payload.get("kind") == "personal_sync.batch"]
    assert len(emitted) == 1
    assert emitted[0]["body"]["send_item"] == selected
    assert emitted[0]["body"]["records"] == [record]
    assert emitted[0]["content_scope"] == manifest


def test_settings_agreement_gap_is_retryable_without_raw_content_fallback(tmp_path, monkeypatch):
    service, peer, channel = fixture(tmp_path, monkeypatch)
    manifest = scope.create(["mobile-note"], ["task"])
    service._payload(peer, channel, frame(scope.chunks(manifest)[0]))
    changed = service.store.change_shared_setting(peer["device_id"], peer["static_public"], "time_enabled", True)
    assert not service.shared_settings_ready(peer["device_id"])
    part = frame(scope.chunks(manifest)[0])
    request = {"format": 3, "run_id": str(uuid.uuid4()), "trigger": "manual", "modules": ["notes", "tasks"]}
    wrapped = message(scope.wrap("personal_sync.request", request, manifest)); wrapped["kind"] = scope.DATA_KIND
    for packet in (part, wrapped):
        service._payload(peer, channel, packet)
        assert channel.sent[-1]["status"] == "rejected" and channel.sent[-1]["error"] == "temporary_failure"
    assert service.store.personal_run(peer["device_id"], request["run_id"]) == {}
    raw = dict(message(request), kind="personal_sync.request", body=dict(request, run_id=str(uuid.uuid4())))
    service._payload(peer, channel, raw)
    assert channel.sent[-1]["error"] == "not_granted"
    assert service.store.personal_run(peer["device_id"], raw["body"]["run_id"]) == {}
    legacy = dict(request, run_id=str(uuid.uuid4()))
    service.store.remember_personal_run(peer["device_id"], legacy, phone.now_ms() + 60000)
    outgoing = service.store.queue(peer["device_id"], "personal_sync.request", legacy, 60000)
    count = len(channel.sent)
    assert service._send_message(channel, peer["device_id"], outgoing) is False
    assert len(channel.sent) == count
    service._payload(peer, channel, message(changed))
    assert service.shared_settings_ready(peer["device_id"])
    for packet in (part, wrapped):
        service._payload(peer, channel, packet)
        assert channel.sent[-1]["status"] in {"accepted", "duplicate"}
    assert service.current_content_scope(peer["device_id"], peer["static_public"], scope.reference(manifest)) == manifest


def test_persisted_scope_choice_survives_capability_downgrade_without_raw_fallback(tmp_path, monkeypatch):
    service, peer, channel = fixture(tmp_path, monkeypatch)
    for name in ("personal_notes_sync", "personal_tasks_sync"):
        peer["capabilities"]["items"][name]["versions"].remove(shared.VERSION)
    request = {"format": 3, "run_id": str(uuid.uuid4()), "trigger": "manual", "modules": ["notes", "tasks"]}
    service._payload(peer, channel, dict(message(request), kind="personal_sync.request"))
    assert channel.sent[-1]["status"] == "rejected" and channel.sent[-1]["error"] == "not_granted"
    assert service.store.personal_run(peer["device_id"], request["run_id"]) == {}


def test_scoped_data_dispatch_persists_run_and_never_accepts_unwrapped_reuse(tmp_path, monkeypatch):
    service, peer, channel = fixture(tmp_path, monkeypatch)
    manifest = scope.create(["mobile-note"], ["task"])
    service._payload(peer, channel, frame(scope.chunks(manifest)[0]))
    request = {"format": 3, "run_id": str(uuid.uuid4()), "trigger": "manual", "modules": ["notes", "tasks"]}
    wrapped = message(scope.wrap("personal_sync.request", request, manifest)); wrapped["kind"] = scope.DATA_KIND
    service._payload(peer, channel, wrapped)
    assert channel.sent[-1]["status"] == "accepted"
    assert service.store.scoped_run_reference(peer["device_id"], peer["static_public"], request["run_id"]) == scope.reference(manifest)
    naked = dict(wrapped, kind="personal_sync.request", body=request)
    service._payload(peer, channel, naked)
    assert channel.sent[-1]["status"] == "rejected"
    service._payload(peer, channel, wrapped)
    assert channel.sent[-1]["status"] in {"accepted", "duplicate"}
    altered = copy.deepcopy(wrapped); altered["body"]["body"]["run_id"] = str(uuid.uuid4())
    service._payload(peer, channel, altered)
    assert channel.sent[-1]["status"] == "rejected"
    assert service.store.personal_run(peer["device_id"], altered["body"]["body"]["run_id"]) == {}
    fresh_naked = dict(naked, message_id=str(uuid.uuid4()), body=dict(request, run_id=str(uuid.uuid4())))
    service._payload(peer, channel, fresh_naked)
    assert channel.sent[-1]["status"] == "rejected"
    assert service.store.personal_run(peer["device_id"], fresh_naked["body"]["run_id"]) == {}


def test_outgoing_scoped_data_wraps_current_member_and_blocks_other_notes(tmp_path, monkeypatch):
    service, peer, channel = fixture(tmp_path, monkeypatch)
    manifest = scope.create(["mobile-note"], ["task"])
    service._payload(peer, channel, frame(scope.chunks(manifest)[0]))
    run_id = str(uuid.uuid4()); request = {"format": 3, "run_id": run_id, "trigger": "manual", "modules": ["notes", "tasks"]}
    service.store.remember_scoped_run(peer["device_id"], peer["static_public"], request, scope.reference(manifest), phone.now_ms() + 60000)
    import magnolie_personal_sync as personal
    value = {"title": "Shared", "text": "Organizer addition", "html": "", "notebook_id": "", "symbol": "note",
             "created_ms": 1, "modified_ms": 2, "attachments": []}
    record = {"kind": "note", "id": "mobile-note", "state": "live", "clock": [{"actor_id": str(uuid.uuid4()), "counter": 1}],
              "hash": personal.projection_hash(value), "modified_ms": 2, "value": value}
    body = {"format": 3, "run_id": run_id, "batch_id": str(uuid.uuid4()), "sequence": 0, "last": True,
            "reply": True, "records": [record], "records_hash": personal.records_hash([record])}
    service.send_personal_sync(peer["device_id"], "personal_sync.batch", body)
    sent = channel.sent[-1]
    assert sent["kind"] == scope.DATA_KIND
    assert scope.unwrap(sent["body"], manifest) == ("personal_sync.batch", body)
    foreign = copy.deepcopy(body); foreign["records"][0]["id"] = "organizer-only"
    foreign["records_hash"] = personal.records_hash(foreign["records"])
    before = len(channel.sent)
    with pytest.raises(PermissionError):
        service.send_personal_sync(peer["device_id"], "personal_sync.batch", foreign)
    assert len(channel.sent) == before
    removed = scope.advance(manifest, [], [])
    service._payload(peer, channel, frame(scope.chunks(removed)[0]))
    with pytest.raises(ValueError):
        service._payload(peer, channel, {"type": "ack", "message_id": sent["message_id"], "status": "accepted", "error": "none"})
    with sqlite3.connect(service.store.database_path) as db:
        assert db.execute("SELECT count(*) FROM outbox WHERE peer_id=? AND message_id=?",
                          (peer["device_id"], sent["message_id"])).fetchone()[0] == 1
    with pytest.raises((PermissionError, ValueError)):
        service.send_personal_sync(peer["device_id"], "personal_sync.batch", body)


@pytest.mark.parametrize("trigger, reader_lost", [
    ("manual", None),
    (personal.AUTO_CONNECTION_TRIGGER, None),
    (personal.AUTO_CONNECTION_TRIGGER, "before_staging"),
    (personal.AUTO_CONNECTION_TRIGGER, "before_commit"),
])
def test_complete_phone_batch_reaches_gui_with_scope_and_exact_commit_guard(tmp_path, monkeypatch, trigger, reader_lost):
    remote = None
    if trigger == personal.AUTO_CONNECTION_TRIGGER:
        service, peer, channel, remote, manifest = connection_automation_fixture(tmp_path, monkeypatch, "bluetooth")
    else:
        service, peer, channel = fixture(tmp_path, monkeypatch)
        manifest = scope.create(["mobile-note"], ["task"])
        service._payload(peer, channel, frame(scope.chunks(manifest)[0]))
    run_id = str(uuid.uuid4()); request = {"format": 3, "run_id": run_id, "trigger": trigger, "modules": ["notes", "tasks"]}
    request_message = message(scope.wrap("personal_sync.request", request, manifest)); request_message["kind"] = scope.DATA_KIND
    service._payload(peer, channel, request_message)
    assert channel.sent[-1]["status"] == "accepted"
    value = {"title": "Mobile", "text": "Phone edit", "html": "", "notebook_id": "", "symbol": "note",
             "created_ms": 1, "modified_ms": 2, "attachments": []}
    record = {"kind": "note", "id": manifest["members"]["notes"][0], "state": "live", "clock": [{"actor_id": peer["device_id"], "counter": 1}],
              "hash": personal.projection_hash(value), "modified_ms": 2, "value": value}
    body = {"format": 3, "run_id": run_id, "batch_id": str(uuid.uuid4()), "sequence": 0, "last": True,
            "reply": False, "records": [record], "records_hash": personal.records_hash([record])}
    deliveries = []
    def applied(event, payload):
        if event != "personal_sync": return
        deliveries.append(payload)
        if trigger == personal.AUTO_CONNECTION_TRIGGER:
            assert payload["body"]["trigger"] == trigger
            assert payload["transport"] == "bluetooth"
        assert payload["content_scope"] == manifest
        assert payload["body"]["records"] == [record]
        message_id, token = payload["pending_message_id"], payload["commit_token"]
        if reader_lost == "before_commit":
            reconnect_automation_fixture(service, peer, channel, remote, manifest)
            assert not service.commit_personal_sync(peer["device_id"], message_id, token, True)
            assert service.store.has_personal_batch(peer["device_id"], message_id, token)
            assert service.commit_personal_sync(peer["device_id"], message_id, token, False)
        elif trigger == personal.AUTO_CONNECTION_TRIGGER:
            assert not service.commit_personal_sync(peer["device_id"], message_id, token, True)
            assert service.commit_personal_sync(peer["device_id"], message_id, token, False)
        else:
            assert service.commit_personal_sync(peer["device_id"], message_id, token, True)
    service.callback = applied
    batch_message = message(scope.wrap("personal_sync.batch", body, manifest)); batch_message["kind"] = scope.DATA_KIND
    if reader_lost == "before_staging":
        replacement = reconnect_automation_fixture(service, peer, channel, remote, manifest)
        service._payload(peer, replacement, batch_message)
        assert replacement.sent[-1]["error"] == "not_granted"
        assert not service.store.dedupe_result(peer["device_id"], batch_message["message_id"])
        assert deliveries == []
        return
    service._payload(peer, channel, batch_message)
    assert len(deliveries) == 1
    if reader_lost == "before_commit":
        replacement = service.connections[peer["device_id"]]
        service.replay_personal_sync()
        service._payload(peer, replacement, batch_message)
        assert replacement.sent[-1]["error"] == "not_granted"
    elif trigger == "manual":
        service._payload(peer, channel, batch_message)
    else:
        assert service.store.has_personal_batch(peer["device_id"], batch_message["message_id"], deliveries[0]["commit_token"])
    assert len(deliveries) == 1
