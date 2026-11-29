"""Actual private IPC, exact GUI-owner lease and native book provider; no listener."""
import time
import tempfile
from pathlib import Path
import pytest
import threading
import uuid
import base64
import json
import hashlib
import copy
from contextlib import contextmanager
from dataclasses import replace
from test_personal_actor_transport import record, gtk_actor_bridge
from test_personal_actor_source import actor_source_fixture
import magnolie_personal_actor as actor_contract
from magnolie_personal_actor_store import ActorHandle
import magnolie_telefon as phone

import magnolie_hintergrund as background
from magnolie_personal_actor_store import NativeBookOwnerScope
from test_hintergrunddienst import FakeBackend


@contextmanager
def proxy_completion_session(tmp_path, monkeypatch, decision="delete"):
    """Actual private IPC and sealed native stores; GUI writer/phone adapter fixture."""
    from test_personal_actor_transport import frame
    service, peer, channel, fingerprint, manifest = actor_source_fixture(tmp_path, monkeypatch)
    peer["local_grants"]["grants"]["personal_deletions_sync"] = True
    peer["grants"]["grants"]["personal_deletions_sync"] = True
    service.note_controls[channel]["grants.update"] = copy.deepcopy(peer["grants"])
    service.store.save_peers()
    shared = service.store.change_shared_setting(peer["device_id"], peer["static_public"], "skip_deletions", False)
    service.shared_sessions[channel]["sent"] = copy.deepcopy(shared)
    service.shared_sessions[channel]["received"] = copy.deepcopy(shared)
    owner = NativeBookOwnerScope(); owner.set_ready(True)
    profile = ["native-proxy-completion"]
    original_send = channel.send
    def send(value):
        assert not service.lock._is_owned(), "Proxy terminal I/O held the native service guard"
        original_send(value)
    channel.send = send
    with tempfile.TemporaryDirectory(prefix="actor-completion-ipc-") as root:
        path = str(Path(root) / "bridge.sock")
        server = background.IPCServer(FakeBackend(), path, phone_backend=service).start()
        service.personal_sync_available = server.gui_personal_ready
        proxy = background.PhoneServiceProxy(path)
        proxy.native_actor_book_source = lambda: owner.current(profile[0], True)
        proxy.native_actor_saved_book = lambda: owner.save_state(profile[0], True)
        writer_guard = threading.RLock()
        proxy.native_actor_producer_guard = lambda: writer_guard
        handle = None
        try:
            proxy.start(); proxy.set_visible(True); proxy.set_ready(True)
            handle = proxy.create_personal_actor(peer["device_id"], fingerprint)
            proxy.start_personal_actor(handle); channel.sent.clear()
            run = handle.actor_id
            request = {"format": 3, "run_id": run, "trigger": "manual", "modules": ["notes", "tasks"]}
            batch = {"format": 3, "run_id": run, "batch_id": str(uuid.uuid4()), "sequence": 0,
                "last": True, "reply": False, "records": [], "records_hash": phone.personal_sync_contract.records_hash([])}
            proposal_id = str(uuid.uuid4())
            clock = [{"actor_id": peer["device_id"], "counter": 2}]
            proposal = {"format": 1, "run_id": run, "proposal_batch_id": str(uuid.uuid4()), "sequence": 0, "last": True,
                "proposals": [{"proposal_id": proposal_id, "kind": "note", "id": "note-one", "parent_id": "", "clock": clock,
                    "prior_hash": "a" * 64, "deleted_ms": 2, "label": "Synthetic private IPC"}]}
            for kind, body in [("personal_sync.request", request), ("personal_sync.batch", batch), ("personal_sync.deletion_proposals", proposal)]:
                service._payload(peer, channel, actor_contract.wire_message(frame(kind, body), run))
            channel.sent.clear()
            view = proxy.read_personal_actor_staging(handle)
            intent = json.loads(base64.b64decode(view["data_base64"]))["intents"][0]
            plan = {"choices": [{"proposal_id": proposal_id, "decision": decision, "expected_clock": clock, "allow_conflict": False}],
                "intents": [{"kind": intent["kind"], "message_id": intent["pending_message_id"], "commit_token": intent["commit_token"]}]}
            owner.record_saved(profile[0], True, "a" * 64)
            claim = proxy.prepare_personal_actor_commit(handle, view["revision"], "b" * 64, proxy.native_actor_saved_book(), plan)
            owner.record_saved(profile[0], True, "b" * 64)
            proxy.commit_personal_actor(handle, claim["claim_token"], proxy.native_actor_saved_book())
            reply = dict(batch, batch_id=str(uuid.uuid4()), reply=True)
            proxy.queue_personal_actor_reply(handle, claim["claim_token"], [reply], [], proxy.native_actor_saved_book())
            admission = service.personal_actor_admissions[run]
            reply_wire = service.store.outbox_message(peer["device_id"], admission["reply_ids"][0])
            assert service._send_personal_actor_queued(channel, peer["device_id"], reply_wire)
            service._payload(peer, channel, frame(actor_contract.ACK_KIND, actor_contract.ack(run, reply_wire["message_id"])))
            report = service.store.outbox_message(peer["device_id"], admission["completion_report_id"])
            assert service._send_personal_actor_queued(channel, peer["device_id"], report)
            with pytest.raises(background.IPCError): proxy.begin_personal_actor_completion(handle, claim["claim_token"])
            assert not server._phone_actor_book_probes
            service._payload(peer, channel, frame(actor_contract.ACK_KIND, actor_contract.ack(run, report["message_id"])))
            channel.sent.clear()
            yield service, peer, channel, server, proxy, handle, claim, owner, profile, manifest
        finally:
            if handle is not None:
                try: proxy.cancel_personal_actor(handle)
                except background.IPCError: pass
            proxy.stop()
            if proxy._event_thread is not None: proxy._event_thread.join(3)
            server.close()


@pytest.mark.parametrize("decision", ["delete", "restore"])
def test_proxy_terminal_uses_only_operation_live_writer_proof(tmp_path, monkeypatch, decision):
    from test_personal_actor_transport import frame
    from magnolie_personal_actor_completion import NativeBookProofPending
    import magnolie_content_scope as scope
    with proxy_completion_session(tmp_path, monkeypatch, decision) as values:
        service, peer, channel, server, proxy, handle, claim, owner, profile, manifest = values
        forged = proxy.native_actor_saved_book(); forged["sequence"] = True
        with pytest.raises(background.IPCError):
            background.ipc_request("phone_actor_registry", {"subscriber": proxy._subscriber, "book_source": handle.book_source,
                "request": {"action": "begin_completion", "actor_id": handle.actor_id, "owner_token": handle.owner_token,
                    "claim_token": claim["claim_token"], "native_saved_book": forged}}, proxy.path)
        result = proxy.begin_personal_actor_completion(handle, claim["claim_token"])
        assert result["phase"] == "completion" and not result["phone_persisted"]
        wire = channel.sent.pop(); assert wire["kind"] == actor_contract.DATA_KIND
        assert actor_contract.unwrap(wire["body"])[0] == "personal_sync.deletion_decision"
        assert not channel.sent and not server._phone_actor_book_probes
        admission = service.personal_actor_admissions[handle.actor_id]
        completion = admission["completion"]
        with pytest.raises(NativeBookProofPending): completion.current_saved_book()
        with service.lock:
            server._phone_actor_book_probes[handle.actor_id] = ((proxy._subscriber, handle.book_source), proxy.native_actor_saved_book(), time.monotonic() - 1, object())
            try:
                with pytest.raises(NativeBookProofPending): completion.current_saved_book()
            finally:
                server._phone_actor_book_probes.pop(handle.actor_id)
        assert not service._send_personal_actor_queued(channel, peer["device_id"], wire)
        assert proxy.personal_actor_status(handle)["phase"] == "completion", "Missing fresh proof cancelled or reopened the owner"
        registry = server._phone_actor_registry(proxy._subscriber, handle.book_source)
        native_handle = ActorHandle(handle.actor_id, handle.owner_token)
        with pytest.raises(background.IPCError): proxy.read_personal_actor_staging(handle)
        ack = frame(actor_contract.ACK_KIND, actor_contract.ack(handle.actor_id, wire["message_id"]))
        service._payload(peer, channel, ack)
        assert admission["completion_deferred_controls"] and completion.summary()["saved"] == 0
        assert not proxy.personal_actor_status(handle)["phone_persisted"]
        assert not server._phone_actor_book_probes
        if decision == "delete":
            assert not proxy.advance_personal_actor_completion(handle)["phone_persisted"], "Early positive ACK substituted for resulting membership"
            updated = scope.advance(manifest, [], ["task-one"])
            for part in scope.chunks(updated): service._payload(peer, channel, frame(scope.KIND, part))
            channel.sent.clear()
        result = proxy.advance_personal_actor_completion(handle)
        assert result["phase"] == "completed" and result["phone_persisted"]
        assert result["deletion_completion"]["saved"] == 1 and not admission["completion_deferred_controls"]
        assert not server._phone_actor_book_probes
        with pytest.raises(PermissionError): registry.require_current(native_handle)
        assert service.server is None, "Private completion started a personal handset listener"


@pytest.mark.parametrize("change", ["save", "same_hash_save", "profile", "closed_gui"])
def test_proxy_terminal_rejects_changed_native_writer_or_gui_lease(tmp_path, monkeypatch, change):
    from test_personal_actor_transport import frame
    with proxy_completion_session(tmp_path, monkeypatch, "restore") as values:
        service, peer, channel, server, proxy, handle, claim, owner, profile, _ = values
        proxy.begin_personal_actor_completion(handle, claim["claim_token"])
        wire = channel.sent.pop(); channel.sent.clear()
        service._payload(peer, channel, frame(actor_contract.ACK_KIND, actor_contract.ack(handle.actor_id, wire["message_id"])))
        if change == "save": owner.record_saved(profile[0], True, "c" * 64)
        elif change == "same_hash_save": owner.record_saved(profile[0], True, "b" * 64)
        elif change == "profile": profile[0] = "other-native-profile"
        else: proxy.set_ready(False)
        with pytest.raises(background.IPCError): proxy.advance_personal_actor_completion(handle)
        server._retire_inactive_phone_actors()
        assert proxy.personal_actor_status(handle)["phase"] == "cancelled"
        assert not server._phone_actor_book_probes and not channel.sent


def test_proxy_terminal_rejects_foreign_subscriber_and_worker_thread(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    with proxy_completion_session(tmp_path, monkeypatch, "restore") as values:
        service, _, channel, server, proxy, handle, claim, _, _, _ = values
        with ThreadPoolExecutor(max_workers=1) as pool:
            with pytest.raises(background.IPCError): pool.submit(proxy.begin_personal_actor_completion, handle, claim["claim_token"]).result(3)
        other = background.PhoneServiceProxy(proxy.path)
        other.native_actor_book_source = proxy.native_actor_book_source
        other.native_actor_saved_book = proxy.native_actor_saved_book
        try:
            other.start(); other.set_visible(True); other.set_ready(True)
            with pytest.raises(background.IPCError): other.begin_personal_actor_completion(handle, claim["claim_token"])
            assert service.personal_actor_admissions[handle.actor_id].get("completion") is None
            assert not server._phone_actor_book_probes and not channel.sent
        finally:
            other.stop()
            if other._event_thread is not None: other._event_thread.join(3)


def test_proxy_terminal_deferral_is_bounded_and_never_a_saved_receipt(tmp_path, monkeypatch):
    from test_personal_actor_transport import frame
    with proxy_completion_session(tmp_path, monkeypatch, "restore") as values:
        service, peer, channel, server, proxy, handle, claim, _, _, _ = values
        proxy.begin_personal_actor_completion(handle, claim["claim_token"])
        wire = channel.sent.pop(); channel.sent.clear()
        admission = service.personal_actor_admissions[handle.actor_id]
        for _ in range(257):
            service._payload(peer, channel, frame(actor_contract.ACK_KIND, actor_contract.ack(handle.actor_id, wire["message_id"])))
        deferred = admission["completion_deferred_controls"]
        assert len(deferred) == 256
        assert sum(len(phone.canonical(value)) for value in deferred.values()) <= 1024 * 1024
        assert admission["completion"].summary()["saved"] == 0
        assert not proxy.personal_actor_status(handle)["phone_persisted"]
        assert not server._phone_actor_book_probes and not channel.sent
        original=copy.deepcopy(deferred)
        for remaining in (240,224):
            state=proxy.advance_personal_actor_completion(handle)
            assert len(deferred)==remaining and all(value==original[key] for key,value in deferred.items())
            assert state['phone_persisted'] and state['deletion_completion']['saved']==1
            assert not server._phone_actor_book_probes and not channel.sent


def test_proxy_terminal_advance_respects_existing_outbox_backoff(tmp_path, monkeypatch):
    import sqlite3
    with proxy_completion_session(tmp_path, monkeypatch, "restore") as values:
        service, peer, channel, server, proxy, handle, claim, _, _, _ = values
        proxy.begin_personal_actor_completion(handle, claim["claim_token"])
        wire = channel.sent.pop(); channel.sent.clear()
        with sqlite3.connect(service.store.database_path) as db:
            db.execute("UPDATE outbox SET next_attempt_ms=? WHERE message_id=?", (phone.now_ms() + 60000, wire["message_id"]))
        assert proxy.advance_personal_actor_completion(handle)["phase"] == "completion"
        assert not channel.sent and not server._phone_actor_book_probes
        with sqlite3.connect(service.store.database_path) as db:
            db.execute("UPDATE outbox SET next_attempt_ms=0 WHERE message_id=?", (wire["message_id"],))
        assert proxy.advance_personal_actor_completion(handle)["phase"] == "completion"
        assert channel.sent == [wire] and not server._phone_actor_book_probes


def test_private_gtk_bridge_terminal_actions_use_live_native_proxy_writer(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from test_personal_actor_transport import frame
    with proxy_completion_session(tmp_path, monkeypatch, "restore") as values:
        service, peer, channel, server, proxy, handle, claim, _, _, _ = values
        bridge = gtk_actor_bridge()
        host = SimpleNamespace(_telefon_actor_buchnachweis=proxy.native_actor_saved_book)
        request = {"actorId": handle.actor_id, "ownerToken": handle.owner_token, "bookSource": handle.book_source}
        host._telefon_actor_buchnachweis = lambda: None
        with pytest.raises(PermissionError):
            bridge(host, proxy, dict(request, action="notes_actor_begin_completion", claimToken=claim["claim_token"], native_saved_book={"saved": True}))
        assert service.personal_actor_admissions[handle.actor_id].get("completion") is None
        host._telefon_actor_buchnachweis = proxy.native_actor_saved_book
        started = bridge(host, proxy, dict(request, action="notes_actor_begin_completion", claimToken=claim["claim_token"]))
        assert started["ok"] and started["actor"]["phase"] == "completion"
        wire = channel.sent.pop(); channel.sent.clear()
        service._payload(peer, channel, frame(actor_contract.ACK_KIND, actor_contract.ack(handle.actor_id, wire["message_id"])))
        result = bridge(host, proxy, dict(request, action="notes_actor_advance_completion"))
        assert result["ok"] and result["actor"]["phase"] == "completed" and result["actor"]["phone_persisted"]
        assert not server._phone_actor_book_probes


def native_completion_host(proxy):
    """Execute the actual native GUI scheduler methods; fake only GLib timing."""
    import ast
    from types import SimpleNamespace, MethodType
    nodes = ast.parse(Path(phone.__file__).with_name("magnolie-organizer").read_text())
    names = {"_telefon_actor_abschluss_planen", "_telefon_actor_abschluss_schritt"}
    methods = [node for node in ast.walk(nodes) if isinstance(node, ast.FunctionDef) and node.name in names]
    scheduled = []
    namespace = {"time": time, "threading": threading,
        "GLib": SimpleNamespace(timeout_add=lambda interval, callback, *args: scheduled.append((interval, callback, args)))}
    exec(compile(ast.Module(body=methods, type_ignores=[]), "native-actor-completion-scheduler", "exec"), namespace)
    host = SimpleNamespace(_telefon=proxy, _gesperrt=False, _wirklich_beenden=False,
        _organizer_vertraut=lambda: True, _telefon_actor_buchnachweis=proxy.native_actor_saved_book)
    for name in names: setattr(host, name, MethodType(namespace[name], host))
    host._telefon_actor_mcp = MethodType(gtk_actor_bridge(), host)
    return host, scheduled


@pytest.mark.parametrize("decision", ["delete", "restore"])
def test_native_gui_scheduler_advances_proxy_terminal_on_owner_thread(tmp_path, monkeypatch, decision):
    from test_personal_actor_transport import frame
    import magnolie_content_scope as scope
    with proxy_completion_session(tmp_path, monkeypatch, decision) as values:
        service, peer, channel, server, proxy, handle, claim, _, _, manifest = values
        host, scheduled = native_completion_host(proxy)
        request = {"actorId": handle.actor_id, "ownerToken": handle.owner_token, "bookSource": handle.book_source,
            "claimToken": claim["claim_token"]}
        host._telefon_actor_abschluss_planen(proxy, request)
        host._telefon_actor_abschluss_planen(proxy, dict(request))
        assert len(scheduled) == 1 and scheduled[0][0] == 250
        _, tick, args = scheduled[0]
        assert tick(*args)
        wire = channel.sent.pop(); channel.sent.clear()
        service._payload(peer, channel, frame(actor_contract.ACK_KIND, actor_contract.ack(handle.actor_id, wire["message_id"])))
        assert service.personal_actor_admissions[handle.actor_id]["completion"].summary()["saved"] == 0
        if decision == "delete":
            assert tick(*args)  # Old membership must wait, not complete or cancel.
            assert not proxy.personal_actor_status(handle)["phone_persisted"]
            for part in scope.chunks(scope.advance(manifest, [], ["task-one"])):
                service._payload(peer, channel, frame(scope.KIND, part))
        assert tick(*args) is False
        assert proxy.personal_actor_status(handle)["phase"] == "completed"
        assert not host._notes_actor_abschluesse and not server._phone_actor_book_probes
        assert tick(*args) is False  # A stale GLib callback cannot regain rights.


@pytest.mark.parametrize("change", ["book", "locked", "untrusted", "closed", "deadline", "service"])
def test_native_gui_scheduler_cancels_when_its_native_owner_changes(tmp_path, monkeypatch, change):
    with proxy_completion_session(tmp_path, monkeypatch, "restore") as values:
        service, _, channel, server, proxy, handle, claim, owner, profile, _ = values
        host, scheduled = native_completion_host(proxy)
        host._telefon_actor_abschluss_planen(proxy, {"actorId": handle.actor_id, "ownerToken": handle.owner_token,
            "bookSource": handle.book_source, "claimToken": claim["claim_token"]})
        if change == "book": owner.record_saved(profile[0], True, "c" * 64)
        elif change == "locked": host._gesperrt = True
        elif change == "untrusted": host._organizer_vertraut = lambda: False
        elif change == "closed": host._wirklich_beenden = True
        elif change == "deadline": host._notes_actor_abschluesse[handle.actor_id]["deadline"] = time.monotonic() - 1
        else: host._telefon = None
        _, tick, args = scheduled[0]
        assert tick(*args) is False
        assert not host._notes_actor_abschluesse and not server._phone_actor_book_probes
        assert proxy.personal_actor_status(handle)["phase"] == "cancelled"
        assert not service.personal_actor_admissions.get(handle.actor_id, {}).get("phone_persisted")
        assert all(value["kind"] != actor_contract.DATA_KIND for value in channel.sent)


def test_native_gui_scheduler_rejects_worker_start_and_replaced_plan(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    with proxy_completion_session(tmp_path, monkeypatch, "restore") as values:
        _, _, _, _, proxy, handle, claim, _, _, _ = values
        host, scheduled = native_completion_host(proxy)
        request = {"actorId": handle.actor_id, "ownerToken": handle.owner_token, "bookSource": handle.book_source,
            "claimToken": claim["claim_token"]}
        with ThreadPoolExecutor(max_workers=1) as pool:
            with pytest.raises(PermissionError): pool.submit(host._telefon_actor_abschluss_planen, proxy, request).result(3)
        assert not scheduled
        host._telefon_actor_abschluss_planen(proxy, request)
        with pytest.raises(PermissionError):
            host._telefon_actor_abschluss_planen(proxy, dict(request, claimToken="f" * 64))
        assert len(scheduled) == 1


def test_proxy_source_requires_its_exact_live_native_book_owner(tmp_path, monkeypatch):
    service, peer, channel, fingerprint, _ = actor_source_fixture(tmp_path, monkeypatch)
    owner = NativeBookOwnerScope(); owner.set_ready(True)
    with tempfile.TemporaryDirectory(prefix="actor-book-ipc-") as root:
        path = str(Path(root) / "bridge.sock")
        server = background.IPCServer(FakeBackend(), path, phone_backend=service).start()
        service.personal_sync_available = server.gui_personal_ready
        proxy = background.PhoneServiceProxy(path)
        other = background.PhoneServiceProxy(path)
        profile = ["native-profile-a"]
        provider = lambda: owner.current(profile[0], True)
        proxy.native_actor_book_source = provider
        try:
            assert proxy.current_actor_source(peer["device_id"], fingerprint) is None
            assert service.server is None, "A source getter started a handset listener"
            proxy.start(); proxy.set_visible(True); proxy.set_ready(True)
            first = proxy.current_actor_source(peer["device_id"], fingerprint)
            assert first and len(first) == 64
            assert proxy.current_actor_source(peer["device_id"], fingerprint) == first
            bridge = gtk_actor_bridge()
            target = {"peerId": peer["device_id"], "fingerprint": fingerprint}
            selected = bridge(None, proxy, dict(target, action="notes_actor_source"))
            assert selected["ok"] and selected["sourceRevision"] == first
            with pytest.raises(background.IPCError): proxy.create_personal_actor(peer["device_id"], fingerprint, expected_source="f" * 64)
            created = bridge(None, proxy, dict(target, action="notes_actor_create", sourceRevision=selected["sourceRevision"]))
            assert created["ok"]
            handle = background.NativePhoneActorHandle(created["actorId"], created["ownerToken"], created["bookSource"])
            original_send = channel.send
            def guarded_send(value):
                assert not service.lock._is_owned(), "Daemon actor I/O held the native service guard"
                original_send(value)
            channel.send = guarded_send
            dispatched = proxy.start_personal_actor(handle)
            assert dispatched["dispatch_started"] and not dispatched["persisted"]
            assert channel.sent[-1]["kind"] == actor_contract.START_KIND
            assert handle.owner_token not in repr(handle) and handle.book_source not in repr(handle)
            assert not proxy.read_personal_actor_staging(handle)["batch_ready"]
            actor_request = {"format": 3, "run_id": handle.actor_id, "trigger": "manual", "modules": ["notes", "tasks"]}
            image = b"\x89PNG\r\n\x1a\nPrivate IPC attachment"
            image_hash = hashlib.sha256(image).hexdigest()
            note = record(); note["value"]["attachments"] = [{"attachment_id": "private-image", "name": "private.png", "kind": "image",
                "mime": "image/png", "size": len(image), "sha256": image_hash}]
            note["hash"] = phone.personal_sync_contract.projection_hash(note["value"])
            actor_batch = {"format": 3, "run_id": handle.actor_id, "batch_id": str(uuid.uuid4()), "sequence": 0,
                "last": True, "reply": False, "records": [note], "records_hash": phone.personal_sync_contract.records_hash([note])}
            for kind, body in [("personal_sync.request", actor_request), ("personal_sync.batch", actor_batch)]:
                service._payload(peer, channel, actor_contract.wire_message(phone.PhoneService._actor_control_message(kind, body), handle.actor_id))
            staging = proxy.read_personal_actor_staging(handle)
            staged_value = json.loads(base64.b64decode(staging["data_base64"]))
            assert staging["batch_ready"] and staged_value["request"] == actor_request and staged_value["batch"]["records"] == [note]
            with pytest.raises(background.IPCError): proxy.read_personal_actor_staging(handle, expected_revision=staging["revision"], attachment_sha256=image_hash)
            chunk = {"format": 2, "run_id": handle.actor_id, "reply": False, "records_hash": actor_batch["records_hash"],
                "sha256": image_hash, "index": 0, "data": base64.b64encode(image).decode("ascii")}
            service._payload(peer, channel, actor_contract.wire_message(phone.PhoneService._actor_control_message("personal_sync.attachment_chunk", chunk), handle.actor_id))
            file_page = proxy.read_personal_actor_staging(handle, expected_revision=staging["revision"], attachment_sha256=image_hash)
            assert base64.b64decode(file_page["data_base64"]) == image and file_page["mime"] == "image/png"
            from types import SimpleNamespace
            owner.record_saved(profile[0], True, "a" * 64)
            native_window = SimpleNamespace(_telefon_actor_buchnachweis=lambda: owner.save_state(profile[0], True),
                _telefon_actor_buchquelle=provider)
            private_handle = {key: created[key] for key in ("actorId", "ownerToken", "bookSource")}
            claim = bridge(native_window, proxy, dict(private_handle, action="notes_actor_prepare_commit", expectedRevision=staging["revision"], bookSha256="b" * 64))["actor"]
            with pytest.raises(background.IPCError): bridge(native_window, proxy, dict(private_handle, action="notes_actor_commit", claimToken=claim["claim_token"], saved=True))
            owner.record_saved(profile[0], True, "b" * 64)
            committed = bridge(native_window, proxy, dict(private_handle, action="notes_actor_commit", claimToken=claim["claim_token"]))["actor"]
            assert committed["book_persisted"] and committed["core_committed"] and not committed["phone_persisted"]
            reply_image = image + bytes(70000 - len(image))
            reply_hash = hashlib.sha256(reply_image).hexdigest()
            reply_note = json.loads(json.dumps(note)); reply_note["value"]["text"] = "Saved native IPC reply"
            reply_note["value"]["attachments"][0].update(sha256=reply_hash, size=len(reply_image))
            reply_note["hash"] = phone.personal_sync_contract.projection_hash(reply_note["value"])
            reply_batches = [dict(actor_batch, batch_id=str(uuid.uuid4()), reply=True, records=[reply_note], records_hash=phone.personal_sync_contract.records_hash([reply_note]))]
            reply_sources = [{"sha256": reply_hash, "data": "data:image/png;base64," + base64.b64encode(reply_image).decode("ascii")}]
            reply_arguments = dict(private_handle, action="notes_actor_reply", claimToken=claim["claim_token"], batches=reply_batches, sources=reply_sources)
            queued_reply = bridge(native_window, proxy, reply_arguments)["actor"]
            assert queued_reply["reply_queued"] and not queued_reply["phone_persisted"] and not queued_reply["delivery_confirmed"]
            assert queued_reply == bridge(native_window, proxy, reply_arguments)["actor"]
            registry = server._phone_actor_registry(proxy._subscriber, handle.book_source)
            native_handle = ActorHandle(handle.actor_id, handle.owner_token)
            now = phone.now_ms()
            wire = {"type": "message", "v": 1, "message_id": str(uuid.uuid4()), "kind": actor_contract.ACK_KIND,
                "created_ms": now, "expires_ms": now + 60000,
                "body": actor_contract.ack(handle.actor_id, str(uuid.uuid4()))}
            assert registry.put(native_handle, wire)
            assert proxy.read_personal_actor_wire(handle, wire["message_id"]) == wire
            assert service.current_actor_source(peer["device_id"], fingerprint) is None, "Aggregate GUI readiness became book authority"
            other.start(); other.set_visible(True); other.set_ready(True)
            assert other.current_actor_source(peer["device_id"], fingerprint) is None
            with pytest.raises(background.IPCError): other.personal_actor_status(handle)
            with pytest.raises(background.IPCError): background.ipc_request("phone_actor_registry", {
                "subscriber": other._subscriber, "book_source": handle.book_source,
                "request": {"action": "staging", "actor_id": handle.actor_id, "owner_token": handle.owner_token,
                    "offset": 0, "limit": 65536, "expected_revision": ""}}, path)
            raw_book = provider()
            assert background.ipc_request("phone_actor_source", {"peer_id": peer["device_id"], "fingerprint": fingerprint,
                "subscriber": other._subscriber, "book_source": raw_book}, path) is None
            owner.set_ready(False)
            assert proxy.current_actor_source(peer["device_id"], fingerprint) is None
            with pytest.raises(background.IPCError): proxy.read_personal_actor_wire(handle, wire["message_id"])
            with pytest.raises(background.IPCError): proxy.read_personal_actor_staging(handle)
            assert proxy.personal_actor_status(handle)["phase"] == "cancelled"
            assert proxy.cancel_personal_actor(handle)["phase"] == "cancelled"
            assert channel.sent[-1]["kind"] == actor_contract.CANCEL_KIND
            owner.set_ready(True)
            reowned = proxy.current_actor_source(peer["device_id"], fingerprint)
            assert reowned and reowned != first
            proxy.set_ready(False)
            assert proxy.current_actor_source(peer["device_id"], fingerprint) is None
            proxy.set_ready(True)
            refreshed = proxy.current_actor_source(peer["device_id"], fingerprint)
            assert refreshed and refreshed != reowned
            profile[0] = "native-profile-b"
            changed_profile = proxy.current_actor_source(peer["device_id"], fingerprint)
            assert changed_profile and changed_profile != refreshed
            with proxy._state_lock:
                calls = [0]
                def changing_book():
                    calls[0] += 1
                    return "a" * 64 if calls[0] == 1 else "b" * 64
                proxy.native_actor_book_source = changing_book
                assert proxy.current_actor_source(peer["device_id"], fingerprint) is None
                proxy.native_actor_book_source = provider
            refreshed = proxy.current_actor_source(peer["device_id"], fingerprint)
            assert refreshed
            with proxy._state_lock:
                current_book = provider()
                def unavailable_book(): raise RuntimeError("Synthetic unavailable native book")
                proxy.native_actor_book_source = unavailable_book
                assert proxy.current_actor_source(peer["device_id"], fingerprint) is None
                assert server.gui_actor_book_source(proxy._subscriber, current_book) is None
                proxy.native_actor_book_source = provider
            refreshed = proxy.current_actor_source(peer["device_id"], fingerprint)
            assert refreshed
            with server._event_condition:
                lease = server._gui_subscribers[proxy._subscriber]
                server._gui_subscribers[proxy._subscriber] = replace(lease, deadline=time.monotonic() - 1)
                assert server.gui_actor_book_source(proxy._subscriber, provider()) is None
            background.ipc_request("poll_events", {"after": 0, "timeout": 0, "subscriber": proxy._subscriber}, path)
            after_expiry = proxy.current_actor_source(peer["device_id"], fingerprint)
            assert after_expiry and after_expiry != refreshed
            original_call = proxy._call
            def lose_book_after_create(operation, **arguments):
                result = original_call(operation, **arguments)
                if operation == "actor_registry" and arguments["request"]["action"] == "create":
                    owner.set_ready(False)
                return result
            with proxy._state_lock:
                proxy._call = lose_book_after_create
                try:
                    with pytest.raises(background.IPCError): proxy.create_personal_actor(peer["device_id"], fingerprint)
                finally:
                    proxy._call = original_call
            for actor_id, native_handle in server._phone_actor_handles.items():
                native_owner = server._phone_actor_owners[actor_id]
                assert server._phone_actor_registry(*native_owner).status(native_handle)["phase"] == "cancelled"
            proxy.stop()
            assert proxy.current_actor_source(peer["device_id"], fingerprint) is None
            assert service.server is None
        finally:
            for item in (proxy, other):
                item.stop()
                if item._event_thread is not None: item._event_thread.join(timeout=3)
            server.close()


@pytest.mark.parametrize("operation,arguments", [
    ("gui_actor_book_source", {"subscriber": "a" * 32, "source": "client-book-name"}),
    ("phone_actor_source", {"subscriber": "a" * 32, "peer_id": "not-a-peer", "fingerprint": "AAAA-BBBB-CCCC-DDDD", "book_source": "b" * 64}),
    ("phone_actor_source", {"subscriber": "a" * 32, "peer_id": "11111111-1111-4111-8111-111111111111", "fingerprint": "client-revision", "book_source": "b" * 64}),
])
def test_actor_owner_ipc_shape_does_not_accept_display_names_or_client_revisions(operation, arguments):
    with pytest.raises(background.IPCError): background._request_shape(operation, arguments)


@pytest.mark.parametrize("field,value", [("offset", True), ("offset", 1), ("limit", 65537), ("expected_revision", "client-revision"),
    ("attachment_sha256", "a" * 64), ("attachment_sha256", "not-a-file-hash"), ("attachment_sha256", True)])
def test_actor_staging_ipc_requires_bounded_typed_revisioned_continuations(field, value):
    request = {"action": "staging", "actor_id": "11111111-1111-4111-8111-111111111111", "owner_token": "a" * 64,
        "offset": 0, "limit": 65536, "expected_revision": ""}
    request[field] = value
    with pytest.raises(background.IPCError): background._request_shape("phone_actor_registry", {
        "subscriber": "b" * 32, "book_source": "c" * 64, "request": request})


@pytest.mark.parametrize("field,value", [("sequence", True), ("sequence", 0), ("book_source", "d" * 64), ("sha256", "client-saved")])
def test_actor_commit_ipc_cannot_replace_native_saved_book_binding(field, value):
    saved = {"book_source": "c" * 64, "sequence": 1, "sha256": "e" * 64}; saved[field] = value
    with pytest.raises(background.IPCError): background._request_shape("phone_actor_registry", {
        "subscriber": "b" * 32, "book_source": "c" * 64, "request": {"action": "commit", "actor_id": "11111111-1111-4111-8111-111111111111",
            "owner_token": "a" * 64, "claim_token": "f" * 64, "native_saved_book": saved}})


@pytest.mark.parametrize('plan', (None, True, [], {'choices':[], 'intents':[], 'saved':True},
    {'choices':{}, 'intents':[]}, {'choices':[], 'intents':[{}]*257}))
def test_actor_review_ipc_rejects_untyped_or_unbounded_plan(plan):
    request = {'action':'prepare_commit', 'actor_id':'11111111-1111-4111-8111-111111111111',
        'owner_token':'a'*64, 'view_revision':'b'*64, 'after_sha256':'d'*64,
        'native_saved_book':{'book_source':'c'*64, 'sequence':1, 'sha256':'e'*64}, 'deletion_plan':plan}
    with pytest.raises(background.IPCError):
        background._request_shape('phone_actor_registry', {'subscriber':'b'*32, 'book_source':'c'*64, 'request':request})
    request['deletion_plan'] = {'choices':[], 'intents':[]}
    background._request_shape('phone_actor_registry', {'subscriber':'b'*32, 'book_source':'c'*64, 'request':request})
    request.update(action='commit', claim_token='f'*64)
    del request['view_revision']; del request['after_sha256']
    with pytest.raises(background.IPCError):
        background._request_shape('phone_actor_registry', {'subscriber':'b'*32, 'book_source':'c'*64, 'request':request})


def test_existing_large_ipc_whitelist_reaches_server_without_widening_normal_requests(tmp_path):
    received = []
    class Receiver:
        def index_local_attachments(self, peer_id, run_id, reply, aggregate_hash, sources):
            received.append(sources)
            return {"received_bytes": len(sources[0]["data"])}
    path = str(tmp_path / "large-private.sock")
    server = background.IPCServer(FakeBackend(), path, phone_backend=Receiver()).start()
    try:
        arguments = {"peer_id": "11111111-1111-4111-8111-111111111111", "run_id": "22222222-2222-4222-8222-222222222222",
            "reply": True, "aggregate_hash": "a" * 64, "sources": [{"sha256": "b" * 64, "data": "x" * 70000}]}
        result = background.ipc_request("phone_index_local_attachments", arguments, path)
        assert result == {"received_bytes": 70000} and received == [arguments["sources"]]
        with pytest.raises(background.IPCError, match="size limit"):
            background.ipc_request("phone_send_personal_sync", {"peer_id": arguments["peer_id"], "kind": "personal_sync.batch",
                "body": {"owned_oversize_probe": "x" * 70000}, "trigger": "manual"}, path)
        assert len(received) == 1
    finally:
        server.close()


def test_unsupported_actor_metadata_does_not_drop_ordinary_proxy_events(tmp_path, monkeypatch):
    service, peer, _, fingerprint, _ = actor_source_fixture(tmp_path, monkeypatch)
    with tempfile.TemporaryDirectory(prefix="actor-old-daemon-") as root:
        path = str(Path(root) / "bridge.sock")
        server = background.IPCServer(FakeBackend(), path, phone_backend=service).start()
        service.personal_sync_available = server.gui_personal_ready
        delivered = threading.Event()
        server.phone_event_getter = lambda ticket: {"event": "owned-normal-event", "payload": {"ticket": ticket}}
        proxy = background.PhoneServiceProxy(path, callback=lambda event, payload: delivered.set())
        proxy.native_actor_book_source = lambda: "a" * 64
        try:
            proxy.start(); proxy.set_visible(True); proxy.set_ready(True)
            assert proxy.current_actor_source(peer["device_id"], fingerprint)
            original = background.ipc_request
            def previous_daemon(operation, *args, **kwargs):
                if operation == "gui_actor_book_source": raise background.IPCError("Unsupported previous daemon operation")
                return original(operation, *args, **kwargs)
            monkeypatch.setattr(background, "ipc_request", previous_daemon)
            server.publish_event("phone_event", {"ticket": "owned-event-ticket"})
            assert delivered.wait(3), "Actor metadata incompatibility suppressed an ordinary GUI event"
        finally:
            proxy.stop()
            if proxy._event_thread is not None: proxy._event_thread.join(timeout=3)
            server.close()
