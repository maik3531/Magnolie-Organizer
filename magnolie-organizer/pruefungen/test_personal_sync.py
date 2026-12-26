import importlib.util
import json
import pathlib
import sys
import uuid
import copy
import io
import hashlib
import base64
import sqlite3
from unittest import mock

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
import magnolie_personal_sync as sync
import magnolie_telefon as phone


def contract():
    return json.loads((ROOT / "pruefungen" / "personal-sync-contract.json").read_text(encoding="utf-8"))


def test_shared_golden_vector():
    value = contract()
    assert sync.canonical(value["value"]).decode() == value["canonical"]
    assert sync.projection_hash(value["value"]) == value["sha256"]
    conflict = value["conflict"]
    assert sync.conflict_id(conflict["kind"], conflict["id"], conflict["loser_hash"]) == conflict["id_v4"]
    assert uuid.UUID(conflict["id_v4"]).version == 4
    assert sync.compare_clock(value["clock"]["left"], value["clock"]["right"]) == "concurrent"
    deletion = value["deletions"]
    assert sync.deletion_proposal_id(deletion["peer_device_id"], deletion["kind"], deletion["id"],
        deletion["parent_id"], deletion["clock"], deletion["prior_hash"]) == deletion["proposal_id"]
    unicode_order = value["unicode_order"]
    assert sync.canonical(unicode_order["value"]).decode() == unicode_order["canonical"]
    format2 = value["format2"]
    assert sync.canonical(format2["value"]).decode() == format2["canonical"]
    assert sync.projection_hash(format2["value"]) == format2["sha256"]
    descriptor, raw = sync.attachment_descriptor({"id": "att-1", "name": "image.png",
        "data": format2["data_url"]})
    assert descriptor == format2["descriptor"] and sync.mime_from_magic(raw) == "image/png"


def test_shared_invalid_vectors_and_utf8_boundaries():
    shared = contract()
    invalid = shared["invalid"]
    value = shared["value"]
    base = {"kind": "note", "id": invalid["id_160_utf8"], "state": "live",
        "clock": shared["clock"]["left"], "hash": sync.projection_hash(value),
        "modified_ms": value["modified_ms"], "value": value}
    assert len(base["id"].encode("utf-8")) == 160
    assert sync.validate_record(base) is base
    mutations = []
    mutations.append(dict(base, id=invalid["whitespace_id"]))
    mutations.append(dict(base, id=invalid["id_162_utf8"]))
    for field in ("modified_ms",):
        mutations.append(dict(base, **{field: invalid["numeric_string"]}))
        mutations.append(dict(base, **{field: invalid["boolean_number"]}))
        mutations.append(dict(base, **{field: invalid["huge_timestamp"]}))
    mutations.append(dict(base, clock=invalid["unsorted_clock"]))
    mutations.append(dict(base, clock=invalid["duplicate_clock"]))
    extra = dict(base); extra[invalid["unexpected_field"]] = 1; mutations.append(extra)
    numeric_value = copy.deepcopy(value); numeric_value["created_ms"] = invalid["numeric_string"]
    mutations.append(dict(base, value=numeric_value, hash=sync.projection_hash(numeric_value)))
    bool_value = copy.deepcopy(value); bool_value["created_ms"] = invalid["boolean_number"]
    mutations.append(dict(base, value=bool_value, hash=sync.projection_hash(bool_value)))
    for mutation in mutations:
        try:
            sync.validate_record(mutation)
        except ValueError:
            pass
        else:
            raise AssertionError("shared invalid vector accepted")
    descriptor = dict(shared["format2"]["descriptor"],
        attachment_id=invalid["whitespace_attachment_id"])
    with __import__("pytest").raises(ValueError):
        sync.validate_attachment_descriptor(descriptor)
    bad_value = dict(value, notebook_id=invalid["whitespace_notebook_id"])
    with __import__("pytest").raises(ValueError):
        sync.validate_value("note", bad_value)
    boundary = [invalid[name] for name in ("leading_space_id", "trailing_space_id",
        "leading_tab_id", "trailing_tab_id")]
    for identifier in boundary:
        with __import__("pytest").raises(ValueError):
            sync.validate_record(dict(base, id=identifier))
        with __import__("pytest").raises(ValueError):
            sync.validate_attachment_descriptor(dict(shared["format2"]["descriptor"], attachment_id=identifier))
        with __import__("pytest").raises(ValueError):
            sync.validate_value("note", dict(value, notebook_id=identifier))
    interior = invalid["interior_space_id"]
    assert sync.validate_record(dict(base, id=interior))["id"] == interior
    assert sync.validate_attachment_descriptor(dict(shared["format2"]["descriptor"],
        attachment_id=interior))["attachment_id"] == interior
    assert sync.validate_value("note", dict(value, notebook_id=interior))["notebook_id"] == interior


def test_exact_batch_and_no_tombstones():
    value = contract()["value"]
    record = {"kind": "note", "id": "note-1", "state": "live",
        "clock": contract()["clock"]["left"], "hash": sync.projection_hash(value),
        "modified_ms": value["modified_ms"], "value": value}
    batch = {"format": 1, "run_id": str(uuid.uuid4()), "batch_id": str(uuid.uuid4()),
        "sequence": 0, "last": True, "reply": False, "records": [record]}
    assert sync.validate_body("personal_sync.batch", batch) is batch
    for mutation in (dict(batch, deletion=True), dict(batch, records=[dict(record, state="deleted")])):
        try:
            sync.validate_body("personal_sync.batch", mutation)
        except ValueError:
            pass
        else:
            raise AssertionError("schema accepted deletion")


def test_format3_task_hierarchy_is_exact_and_format2_stays_unchanged():
    value = {"title": "Kind", "note": "", "due": "", "priority": 2,
        "completed": False, "remind": False, "lead_days": 0,
        "reminder_minute": 0, "created_ms": 1, "modified_ms": 2,
        "uid": "kind-1", "parent_uid": "eltern-1", "order": 7}
    assert sync.validate_value("task", value, 3) is value
    try:
        sync.validate_value("task", value, 2)
        raise AssertionError("format 2 accepted format 3 task fields")
    except ValueError:
        pass
    without_graph = {name: item for name, item in value.items()
                     if name not in {"uid", "parent_uid", "order"}}
    assert sync.validate_value("task", without_graph, 2) is without_graph


def test_settings_default_fail_closed_shape():
    assert sync.validate_body("personal_sync.settings", {"format": 1, "own_device": False})
    for bad in ({"format": 1, "own_device": False, "auto_wifi": False},
                {"format": 1, "own_device": 1}):
        try:
            sync.validate_body("personal_sync.settings", bad)
        except ValueError:
            pass
        else:
            raise AssertionError("non-exact settings accepted")


def test_encrypted_aggregate_is_contiguous_and_committed_after_save(tmp_path):
    store = phone.PhoneStore(str(tmp_path / "phone"), "Test")
    peer = str(uuid.uuid4())
    run = str(uuid.uuid4())
    def message(sequence, last):
        now = phone.now_ms()
        return {"type": "message", "v": 1, "message_id": str(uuid.uuid4()),
            "kind": "personal_sync.batch", "created_ms": now, "expires_ms": now + 60000,
            "body": {"format": 1, "run_id": run, "batch_id": str(uuid.uuid4()),
                "sequence": sequence, "last": last, "reply": False, "records": []}}
    second = message(1, True)
    assert store.stage_personal_batch(peer, second) is None
    first = message(0, False)
    aggregate = store.stage_personal_batch(peer, first)
    assert aggregate and aggregate["records"] == []
    # Transport acceptance is durable staging; semantic apply is committed separately.
    assert store.dedupe_result(peer, first["message_id"]) == ("accepted", "none")
    raw = (tmp_path / "phone" / "phone.db").read_bytes()
    assert b'"records":' not in raw
    committed_peer, ids = store.commit_personal_batch(
        peer, aggregate["message_id"], aggregate["commit_token"])
    assert committed_peer == peer and set(ids) == {first["message_id"], second["message_id"]}
    assert store.dedupe_result(peer, first["message_id"]) == ("accepted", "none")


def test_wifi_policy_and_revocation_purge(tmp_path):
    store = phone.PhoneStore(str(tmp_path / "phone"), "Test")
    peer = str(uuid.uuid4())
    body = {"format": 1, "run_id": str(uuid.uuid4()), "trigger": "auto_wifi", "modules": ["notes"]}
    queued = store.queue(peer, "personal_sync.request", body, 60000, "wifi_only")
    setting = store.queue(peer, "personal_sync.settings",
        {"format": 1, "own_device": False}, 60000)
    call = store.queue(peer, "end_call.command", {"opaque": True}, 60000)
    assert queued["message_id"] not in {
        item["message_id"] for item in store.pending(peer, "bluetooth")}
    assert queued["message_id"] in {
        item["message_id"] for item in store.pending(peer, "wifi")}
    store.purge_personal(peer)
    remaining = {item["message_id"] for item in store.pending(peer, "wifi")}
    assert remaining == {setting["message_id"], call["message_id"]}


def test_module_revocation_keeps_independent_task_run(tmp_path):
    store = phone.PhoneStore(str(tmp_path / "phone"), "Test")
    peer = str(uuid.uuid4())
    notes_run, tasks_run = str(uuid.uuid4()), str(uuid.uuid4())
    for run_id, module in ((notes_run, "notes"), (tasks_run, "tasks")):
        request = {"format": 1, "run_id": run_id, "trigger": "manual", "modules": [module]}
        store.remember_personal_run(peer, request)
        store.queue(peer, "personal_sync.request", request, phone.DAY_MS)
        batch = _empty_batch(run_id)["body"]; batch["reply"] = False
        store.queue(peer, "personal_sync.batch", batch, phone.DAY_MS)
    store.purge_personal_modules(peer, {"notes"})
    remaining = store.pending(peer)
    assert {item["body"]["run_id"] for item in remaining} == {tasks_run}
    assert store.personal_run(peer, notes_run) == {}
    assert store.personal_run(peer, tasks_run)["modules"] == ["tasks"]


def test_deletion_decision_replay_is_idempotent_until_accepted(tmp_path):
    store = phone.PhoneStore(str(tmp_path / "phone"), "Test")
    peer, run, decision = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    body = {"format": 1, "run_id": run, "decision_id": decision, "decisions": [{
        "proposal_id": str(uuid.uuid4()), "decision": "restore",
        "expected_clock": contract()["clock"]["left"]}]}
    first = store.queue_deletion_decision(peer, body, phone.DAY_MS, "any")
    second = store.queue_deletion_decision(peer, body, phone.DAY_MS, "any")
    assert first["message_id"] == second["message_id"]
    assert store.acknowledge(peer, first["message_id"]) == decision
    assert store.pending(peer) == []


def test_expired_auto_run_is_recovered_and_no_longer_blocks(tmp_path):
    root = str(tmp_path / "phone")
    peer, run = str(uuid.uuid4()), str(uuid.uuid4())
    created = 1_700_000_000_000
    with mock.patch.object(phone, "now_ms", return_value=created):
        store = phone.PhoneStore(root, "Test")
        store.remember_personal_run(peer, {"format": 1, "run_id": run,
            "trigger": "auto_wifi", "modules": ["notes"]})
        store.set_active_auto_run(peer, run)
        partial = _empty_batch(run)
        partial["created_ms"] = created; partial["expires_ms"] = created + phone.DAY_MS
        partial["body"].update(sequence=1, last=False, reply=False)
        store.stage_personal_batch(peer, partial)
        with __import__("sqlite3").connect(store.database_path) as db:
            db.execute("DELETE FROM meta WHERE key=?", ("personal_active_auto:" + peer,))
    with mock.patch.object(phone, "now_ms", return_value=created + phone.DAY_MS - 1):
        # The durable run closes the crash window before the separate marker save.
        assert store.active_auto_run(peer) == run
    with mock.patch.object(phone, "now_ms", return_value=created + phone.DAY_MS + 1):
        store.cleanup()
        store.cleanup()
        assert store.active_auto_run(peer) == ""
        assert store.personal_run(peer, run) == {}
        reports = [item for item in store.pending(peer) if item["kind"] == "personal_sync.report"
                   and item["body"]["state"] == "partial"]
        assert len(reports) == 1


def _personal_service(tmp_path, callback, *, peer_id=None):
    # Business protocol fixtures inspect data events, not independent visual
    # wakeups. The actual visual event/projection path has its own native tests.
    service = phone.PhoneService(str(tmp_path / "phone"), "Test", callback=lambda kind, value:
        callback(kind, value) if kind != 'personal_sync_activity' else None)
    peer_id = peer_id or str(uuid.uuid4())
    local = phone.desktop_grants()
    remote = phone.desktop_grants()
    local["grants"]["personal_notes_sync"] = True
    remote["grants"]["personal_notes_sync"] = True
    service.store.peers.append({"device_id": peer_id, "display_name": "Phone",
        "static_public": phone.b64(b"p" * 32), "state": "paired", "grants": remote,
        "local_grants": local, "capabilities": {}, "last_contact_ms": 0,
        "bluetooth": {"enabled": False, "address": ""}, "personal_sync": {
            "own_device": True, "remote_own_device": True, "auto_wifi": False,
            "last_report": {}}})
    service.store.save_peers()
    return service, peer_id


def _empty_batch(run_id=None, message_id=None):
    now = phone.now_ms()
    return {"type": "message", "v": 1, "message_id": message_id or str(uuid.uuid4()),
        "kind": "personal_sync.batch", "created_ms": now, "expires_ms": now + 60000,
        "body": {"format": 1, "run_id": run_id or str(uuid.uuid4()),
            "batch_id": str(uuid.uuid4()), "sequence": 0, "last": True,
            "reply": True, "records": []}}


def _remember_request(service, peer_id, message, trigger="manual", modules=None):
    service.store.remember_personal_run(peer_id, {"format": 1,
        "run_id": message["body"]["run_id"], "trigger": trigger,
        "modules": modules or ["notes"]})


def test_batch_ack_waits_for_exact_durable_commit_and_replay_is_deduped(tmp_path):
    events = []
    service, peer_id = _personal_service(tmp_path, lambda event, payload: events.append(payload))
    message = _empty_batch()
    _remember_request(service, peer_id, message)

    class Channel:
        def __init__(self): self.sent = []
        def send(self, value): self.sent.append(value)
    channel = Channel()

    def commit_after_save(_event, payload):
        if _event == 'personal_sync_activity':return
        assert channel.sent[-1]["status"] == "accepted"
        assert service.store.dedupe_result(peer_id, message["message_id"]) == ("accepted", "none")
        events.append(payload)
        assert not service.commit_personal_sync(peer_id, str(uuid.uuid4()),
                                                payload["commit_token"], True)
        assert service.store.ready_personal_batches()
        assert service.commit_personal_sync(peer_id, payload["pending_message_id"],
                                            payload["commit_token"], True)

    service.callback = commit_after_save
    service._payload(service.store.peer(peer_id), channel, message)
    assert channel.sent == [{"type": "ack", "message_id": message["message_id"],
                             "status": "accepted", "error": "none"}]
    assert service.store.dedupe_result(peer_id, message["message_id"]) == ("accepted", "none")

    service._payload(service.store.peer(peer_id), channel, message)
    assert len(events) == 1
    assert channel.sent[-1]["status"] == "accepted"


@pytest.mark.parametrize("change", ["revision", "target", "direction", "missing"])
def test_batch_duplicate_requires_original_inbox(tmp_path, change):
    events = []
    service, pid = _personal_service(tmp_path, lambda name, data: events.append(name))
    frame = _empty_batch()
    _remember_request(service, pid, frame)
    value = contract()["value"]
    frame["body"]["records"] = [{"kind": "note", "id": "n", "state": "live",
        "clock": contract()["clock"]["left"], "hash": sync.projection_hash(value),
        "modified_ms": value["modified_ms"], "value": value}]
    store = service.store
    assert store.stage_personal_batch(pid, frame)
    channel = mock.Mock(spec=["send"])
    def deliver(message, status, error):
        channel.reset_mock()
        service._payload(store.peer(pid), channel, message)
        channel.send.assert_called_once_with({"type": "ack", "message_id": frame["message_id"],
                                              "status": status, "error": error})
    deliver(frame, "accepted", "none")
    other = copy.deepcopy(frame)
    record = other["body"]["records"][0]
    if change == "revision":
        record["value"]["title"] = "Another revision"
        record["hash"] = sync.projection_hash(record["value"])
    elif change == "target":
        record["id"] = "other"
    elif change == "direction":
        other["body"]["reply"] = False
    else:
        with sqlite3.connect(store.database_path) as db:
            db.execute("DELETE FROM inbox WHERE peer_id=? AND message_id=?", (pid, frame["message_id"]))
    deliver(other, "rejected", "conflict")
    assert store.dedupe_result(pid, frame["message_id"]) == ("accepted", "none")
    if change != "missing":
        assert store.received_matches(pid, frame)
        deliver(frame, "accepted", "none")
    assert "personal_sync" not in events


def test_failed_or_timed_out_save_stays_pending_and_is_redelivered(tmp_path):
    delivered = []
    service, peer_id = _personal_service(tmp_path,
        lambda _event, payload: delivered.append(payload))
    message = _empty_batch()
    _remember_request(service, peer_id, message)

    class Channel:
        def __init__(self): self.sent = []
        def send(self, value): self.sent.append(value)
    first = Channel()
    with mock.patch.object(phone, "PERSONAL_COMMIT_SECONDS", 0.01):
        service._payload(service.store.peer(peer_id), first, message)
    assert first.sent[-1]["status"] == "accepted"
    assert service.store.dedupe_result(peer_id, message["message_id"]) == ("accepted", "none")
    assert service.store.ready_personal_batches()

    def commit_retry(_event, payload):
        delivered.append(payload)
        service.commit_personal_sync(peer_id, payload["pending_message_id"],
                                     payload["commit_token"], True)
    service.callback = commit_retry
    service.replay_personal_sync()
    assert len(delivered) == 2
    assert not service.store.ready_personal_batches()


def test_no_gui_rejects_request_before_run_and_cannot_accept_following_batch(tmp_path):
    delivered = []
    service, peer_id = _personal_service(tmp_path,
        lambda event, payload: delivered.append((event, payload)))
    service.personal_sync_available = lambda: False

    class Channel:
        def __init__(self): self.sent = []
        def send(self, value): self.sent.append(value)

    channel = Channel()
    run = str(uuid.uuid4())
    now = phone.now_ms()
    request = {"type": "message", "v": 1, "message_id": str(uuid.uuid4()),
        "kind": "personal_sync.request", "created_ms": now, "expires_ms": now + 60000,
        "body": {"format": 1, "run_id": run, "trigger": "manual", "modules": ["notes"]}}
    service._payload(service.store.peer(peer_id), channel, request)
    assert channel.sent[-1] == {"type": "ack", "message_id": request["message_id"],
        "status": "rejected", "error": "restore_unavailable"}
    assert service.store.personal_run(peer_id, run) == {}
    assert [event for event, _payload in delivered] == ["personal_sync_offer"]

    batch = _empty_batch(run)
    batch["body"]["reply"] = False
    service._payload(service.store.peer(peer_id), channel, batch)
    assert channel.sent[-1]["status"] == "rejected"
    assert channel.sent[-1]["error"] == "restore_unavailable"
    assert not service.store.ready_personal_batches()
    assert service.store.dedupe_result(peer_id, batch["message_id"]) == (
        "rejected", "restore_unavailable")


def test_explicit_failed_save_has_no_ack_or_dedupe(tmp_path):
    service, peer_id = _personal_service(tmp_path, lambda _event, _payload: None)
    message = _empty_batch()
    _remember_request(service, peer_id, message)

    class Channel:
        def __init__(self): self.sent = []
        def send(self, value): self.sent.append(value)
    channel = Channel()

    def fail_save(_event, payload):
        assert service.commit_personal_sync(peer_id, payload["pending_message_id"],
                                            payload["commit_token"], False)
    service.callback = fail_save
    service._payload(service.store.peer(peer_id), channel, message)
    assert channel.sent[-1]["status"] == "accepted"
    assert service.store.dedupe_result(peer_id, message["message_id"]) == ("accepted", "none")
    assert service.store.ready_personal_batches()


def test_pending_batch_survives_restart_and_body_is_encrypted(tmp_path):
    root = tmp_path / "phone"
    store = phone.PhoneStore(str(root), "Test")
    peer = str(uuid.uuid4())
    sample = "private sample note 7d68308f"
    message = _empty_batch()
    message["body"]["records"] = [{"kind": "note", "sample": sample}]
    aggregate = store.stage_personal_batch(peer, message)
    assert aggregate is not None
    del store

    reopened = phone.PhoneStore(str(root), "Test")
    replay = reopened.ready_personal_batches()
    assert replay and replay[0][1]["records"][0]["sample"] == sample
    for path in root.glob("phone.db*"):
        assert sample.encode() not in path.read_bytes()


def test_auto_run_policy_survives_restart_and_manual_uses_bluetooth(tmp_path):
    service, peer_id = _personal_service(tmp_path, lambda *_: None)
    class Channel:
        def __init__(self): self.sent = []
        def send(self, value): self.sent.append(value)
    channel = Channel()
    service.connections[peer_id] = channel
    service.connection_transports[peer_id] = "bluetooth"
    run = str(uuid.uuid4())
    request = {"format": 1, "run_id": run, "trigger": "auto_wifi", "modules": ["notes"]}
    request_id = service.send_personal_sync(peer_id, "personal_sync.request", request, "auto_wifi")
    batch = _empty_batch(run)["body"]
    batch["reply"] = False
    batch_id = service.send_personal_sync(peer_id, "personal_sync.batch", batch, "manual")
    assert channel.sent == []
    assert {item["message_id"] for item in service.store.pending(peer_id, "bluetooth")} == set()

    reopened = phone.PhoneStore(str(tmp_path / "phone"), "Test")
    assert {item["message_id"] for item in reopened.pending(peer_id, "wifi")} == {request_id, batch_id}
    assert reopened.personal_run(peer_id, run) == request

    manual_run = str(uuid.uuid4())
    service.send_personal_sync(peer_id, "personal_sync.request", {"format": 1,
        "run_id": manual_run, "trigger": "manual", "modules": ["notes"]})
    assert channel.sent[-1]["body"]["run_id"] == manual_run


def test_every_auto_run_message_and_ack_is_rejected_on_bluetooth(tmp_path):
    service, peer = _personal_service(tmp_path, lambda *_: None)
    service.connection_transports[peer] = "bluetooth"
    run = str(uuid.uuid4())
    request = {"format": 1, "run_id": run, "trigger": "auto_wifi", "modules": ["notes"]}
    service.store.remember_personal_run(peer, request)
    service.store.set_active_auto_run(peer, run)
    zero = {"notes": 0, "tasks": 0, "notebooks": 0}
    deletion_counts = {"pending": 0, "deleted": 0, "restored": 0, "conflicts": 0, "blocked": 0,
        "trash": {"notes": 0, "tasks": 0, "notebooks": 0, "attachments": 0}}
    digest = "a" * 64
    proposal = str(uuid.uuid4())
    bodies = {
        "personal_sync.request": request,
        "personal_sync.batch": {"format": 1, "run_id": run, "batch_id": str(uuid.uuid4()),
            "sequence": 0, "last": True, "reply": False, "records": []},
        "personal_sync.report": {"format": 1, "run_id": run, "state": "complete", "trigger": "auto_wifi",
            "transport": "bluetooth", "sent": zero, "received": zero, "conflicts": 0,
            "attachments_omitted": 0, "oversized_skipped": 0, "started_ms": 1, "finished_ms": 1,
            "error": "none", "deletions": deletion_counts},
        "personal_sync.attachment_request": {"format": 2, "run_id": run, "reply": False,
            "records_hash": digest, "wants": [{"sha256": digest, "ranges": [[0, 1]]}]},
        "personal_sync.attachment_chunk": {"format": 2, "run_id": run, "reply": False,
            "records_hash": digest, "sha256": digest, "index": 0, "data": "eA=="},
        "personal_sync.attachment_result": {"format": 2, "run_id": run, "reply": False,
            "records_hash": digest, "sha256": digest, "state": "complete", "error": "none"},
        "personal_sync.deletion_proposals": {"format": 1, "run_id": run,
            "proposal_batch_id": str(uuid.uuid4()), "sequence": 0, "last": True, "proposals": []},
        "personal_sync.deletion_decision": {"format": 1, "run_id": run, "decision_id": str(uuid.uuid4()),
            "decisions": [{"proposal_id": proposal, "decision": "delete",
                "expected_clock": contract()["clock"]["left"]}]},
    }
    class Channel:
        def __init__(self): self.sent = []
        def send(self, value): self.sent.append(value)
    channel = Channel()
    for kind, body in bodies.items():
        now = phone.now_ms()
        message = {"type": "message", "v": 1, "message_id": str(uuid.uuid4()), "kind": kind,
            "created_ms": now, "expires_ms": now + 60_000, "body": body}
        with __import__("pytest").raises(ValueError):
            service._payload(service.store.peer(peer), channel, message)
        assert service.store.dedupe_result(peer, message["message_id"]) is None
    queued = service.store.queue(peer, "personal_sync.report", bodies["personal_sync.report"],
        60_000, "wifi_only")
    with __import__("pytest").raises(ValueError):
        service._payload(service.store.peer(peer), channel, {"type": "ack",
            "message_id": queued["message_id"], "status": "accepted", "error": "none"})
    assert service.store.outbox_policy(peer, queued["message_id"]) == "wifi_only"
    assert service.store.active_auto_run(peer) == run


def test_empty_nonreply_batch_uses_persisted_request_modules_once(tmp_path):
    delivered = []
    service, peer_id = _personal_service(tmp_path, lambda event, payload: delivered.append((event, payload)))
    class Channel:
        def __init__(self): self.sent = []
        def send(self, value): self.sent.append(value)
    channel = Channel()
    run = str(uuid.uuid4())
    now = phone.now_ms()
    request = {"type": "message", "v": 1, "message_id": str(uuid.uuid4()),
        "kind": "personal_sync.request", "created_ms": now, "expires_ms": now + 60000,
        "body": {"format": 1, "run_id": run, "trigger": "manual", "modules": ["notes"]}}
    service._payload(service.store.peer(peer_id), channel, request)
    assert delivered == []

    batch = _empty_batch(run)
    batch["body"]["reply"] = False
    def commit(_event, payload):
        if _event == 'personal_sync_activity':return
        delivered.append(("personal_sync", payload))
        assert payload["body"]["requested_modules"] == ["notes"]
        service.commit_personal_sync(peer_id, payload["pending_message_id"], payload["commit_token"], True)
    service.callback = commit
    service._payload(service.store.peer(peer_id), channel, batch)
    assert len(delivered) == 1
    service._payload(service.store.peer(peer_id), channel, batch)
    assert len(delivered) == 1


def test_conflicting_final_sequence_rolls_back_without_stage_ack(tmp_path):
    store = phone.PhoneStore(str(tmp_path / "phone"), "Test")
    peer, run = str(uuid.uuid4()), str(uuid.uuid4())
    first = _empty_batch(run)
    first["body"].update(sequence=1, last=True, reply=False)
    assert store.stage_personal_batch(peer, first) is None
    conflicting = _empty_batch(run)
    conflicting["body"].update(sequence=2, last=False, reply=False)
    try:
        store.stage_personal_batch(peer, conflicting)
    except ValueError:
        pass
    else:
        raise AssertionError("sequence beyond final batch was accepted")
    assert store.dedupe_result(peer, conflicting["message_id"]) is None


def test_format2_attachment_protocol_and_encrypted_resume(tmp_path):
    shared = contract()["format2"]
    sync.validate_attachment_descriptor(shared["descriptor"])
    for name in shared["invalid_names"]:
        with __import__("pytest").raises(ValueError):
            sync.validate_attachment_descriptor(dict(shared["descriptor"], name=name))
    peer, run, aggregate = str(uuid.uuid4()), str(uuid.uuid4()), "a" * 64
    raw = b"\x89PNG\r\n\x1a\n" + b"private-signature" * 12000
    digest = hashlib.sha256(raw).hexdigest()
    root = tmp_path / "phone"
    store = phone.PhoneStore(str(root), "Test")
    store.stage_incoming_attachment(peer, run, False, aggregate, digest, len(raw), "image/png",
        1, raw[sync.CHUNK_RAW:], "wifi_only", phone.now_ms() + 60000)
    assert store.attachment_missing_ranges(peer, run, False, aggregate, digest) == [[0, 1]]
    store.stage_incoming_attachment(peer, run, False, aggregate, digest, len(raw), "image/png",
        0, raw[:sync.CHUNK_RAW], "wifi_only", phone.now_ms() + 60000)
    # Exact duplicate is idempotent; conflicting bytes are rejected.
    store.stage_incoming_attachment(peer, run, False, aggregate, digest, len(raw), "image/png",
        0, raw[:sync.CHUNK_RAW], "wifi_only", phone.now_ms() + 60000)
    with __import__("pytest").raises(ValueError):
        store.stage_incoming_attachment(peer, run, False, aggregate, digest, len(raw), "image/png",
            0, b"x" * sync.CHUNK_RAW, "wifi_only", phone.now_ms() + 60000)
    reopened = phone.PhoneStore(str(root), "Test")
    assert reopened.attachment_missing_ranges(peer, run, False, aggregate, digest) == []
    sink = io.BytesIO()
    assert reopened.verify_incoming_attachment(peer, run, False, aggregate, digest, sink)
    assert sink.getvalue() == raw
    for path in root.glob("phone.db*"):
        if path.exists():
            assert b"private-signature" not in path.read_bytes()
    reopened.purge_personal(peer)
    assert reopened.attachment_missing_ranges(peer, run, False, aggregate, digest) == []


def test_format2_exact_messages_and_chunk_window(tmp_path):
    run, aggregate, digest = str(uuid.uuid4()), "b" * 64, "c" * 64
    request = {"format": 2, "run_id": run, "reply": False, "records_hash": aggregate,
        "wants": [{"sha256": digest, "ranges": [[0, 9]]}]}
    assert sync.validate_body("personal_sync.attachment_request", request)
    raw = b"\x89PNG\r\n\x1a\n" + b"x" * (sync.CHUNK_RAW * 8)
    digest = hashlib.sha256(raw).hexdigest(); request["wants"][0]["sha256"] = digest
    store = phone.PhoneStore(str(tmp_path / "phone"), "Test")
    peer = str(uuid.uuid4())
    store.stage_outgoing_attachment(peer, run, False, aggregate, digest, "image/png", raw,
        "wifi_only", phone.now_ms() + 60000)
    assert store.requested_attachment_chunks(peer, run, False, aggregate, request["wants"], "bluetooth") == []
    assert len(store.requested_attachment_chunks(peer, run, False, aggregate, request["wants"], "wifi")) == 8
    store.complete_outgoing_attachment(peer, run, False, aggregate, digest)
    assert not store.has_outgoing_attachments(peer, run)
    reuse_run, reuse_aggregate = str(uuid.uuid4()), "d" * 64
    descriptor = {"attachment_id": "same", "name": "same.png", "kind": "image",
        "mime": "image/png", "size": len(raw), "sha256": digest}
    assert store.reuse_staged_attachment(peer, reuse_run, False, reuse_aggregate, descriptor,
        "any", phone.now_ms() + 60000)
    assert store.attachment_missing_ranges(peer, reuse_run, False, reuse_aggregate, digest) == []


def test_attachment_security_metadata_columns_fail_closed_when_tampered(tmp_path):
    raw = b"\x89PNG\r\n\x1a\nsecure"
    digest, aggregate = hashlib.sha256(raw).hexdigest(), "a" * 64
    mutations = {
        "peer_id": "'" + str(uuid.uuid4()) + "'", "run_id": "'" + str(uuid.uuid4()) + "'",
        "reply": "1", "records_hash": "'" + "b" * 64 + "'", "sha256": "'" + "c" * 64 + "'",
        "direction": "'incoming'", "size": str(len(raw) + 1), "mime": "'image/jpeg'",
        "transport_policy": "'any'", "expires_ms": "expires_ms+1", "complete": "1",
        "metadata": "zeroblob(length(metadata))",
    }
    for field, expression in mutations.items():
        root = tmp_path / field
        store = phone.PhoneStore(str(root), "Test")
        peer, run = str(uuid.uuid4()), str(uuid.uuid4())
        store.stage_outgoing_attachment(peer, run, False, aggregate, digest, "image/png", raw,
            "wifi_only", phone.now_ms() + 60_000, "attachment-1")
        with __import__("sqlite3").connect(store.database_path) as db:
            db.execute("UPDATE personal_attachment_transfer SET %s=%s" % (field, expression))
        try:
            chunks = store.requested_attachment_chunks(peer, run, False, aggregate,
                [{"sha256": digest, "ranges": [[0, 1]]}], "wifi")
        except Exception:
            chunks = []
        assert chunks == [], field


def test_android_to_desktop_format2_contract_vector_and_run_barrier(tmp_path):
    vector = contract()["format2_cross_platform"]["android_to_desktop"]
    raw = base64.b64decode(vector["data_base64"], validate=True)
    assert len(raw) == vector["size"]
    assert hashlib.sha256(raw).hexdigest() == vector["sha256"]
    assert sync.mime_from_magic(raw) == vector["mime"]
    scenarios = set(contract()["format2_cross_platform"]["scenarios"])
    assert {"interrupted_chunks_resume_missing", "hash_magic_failure_domain_unchanged",
            "format1_fallback", "empty_attachment_list", "duplicate_hash_reuse",
            "additive_omitted", "concurrent_ownership", "save_failure_retry", "revoke",
            "auto_wifi_policy"} == scenarios

    store = phone.PhoneStore(str(tmp_path / "phone"), "Test")
    peer, run = str(uuid.uuid4()), str(uuid.uuid4())
    descriptor = {"attachment_id": "pdf", "name": "vector.pdf", "kind": "pdf",
        "mime": vector["mime"], "size": vector["size"], "sha256": vector["sha256"]}
    record = {"kind": "note", "id": "note", "state": "live",
        "clock": [{"actor_id": str(uuid.uuid4()), "counter": 1}], "modified_ms": 1,
        "value": {"title": "", "text": "", "html": "", "notebook_id": "book",
            "symbol": "notiz", "created_ms": 1, "modified_ms": 1, "attachments": [descriptor]}}
    record["hash"] = sync.projection_hash(record["value"])
    aggregate = sync.records_hash([record])
    request = {"format": 2, "run_id": run, "trigger": "manual", "modules": ["notes"]}
    batch = {"format": 2, "run_id": run, "batch_id": str(uuid.uuid4()), "sequence": 0,
        "last": True, "reply": False, "records_hash": aggregate, "records": [record]}
    with __import__("pytest").raises(ValueError):
        store.queue_format2_run(peer, [("personal_sync.request", request, 60000),
            ("personal_sync.batch", batch, 60000)], [(descriptor, raw + b"x")], "any")
    assert store.pending(peer) == []
    assert not store.has_outgoing_attachments(peer, run)
    queued = store.queue_format2_run(peer, [("personal_sync.request", request, 60000),
        ("personal_sync.batch", batch, 60000)], [(descriptor, raw)], "any")
    assert [item["kind"] for item in queued] == ["personal_sync.request", "personal_sync.batch"]
    assert store.has_outgoing_attachments(peer, run)


@pytest.mark.parametrize("grouped", [False, True], ids=["request", "request-with-batch"])
def test_failed_outbox_insert_does_not_leave_automatic_run(tmp_path, grouped):
    service, peer = _personal_service(tmp_path, lambda *_: None)
    remote = service.store.peer(peer)
    remote["capabilities"] = phone.desktop_capabilities()
    for name in ("grants", "local_grants"):
        remote[name]["grants"]["personal_tasks_sync"] = True
    service.store.save_peers()
    request = {"format": 3 if grouped else 1, "run_id": str(uuid.uuid4()),
               "trigger": "auto_wifi", "modules": ["tasks"] if grouped else ["notes"]}
    value = {"title": "Child", "note": "", "due": "", "priority": 2, "completed": False,
             "remind": False, "lead_days": 0, "reminder_minute": 0, "created_ms": 1,
             "modified_ms": 2, "uid": "child", "parent_uid": "parent", "order": 7}
    record = {"kind": "task", "id": "child", "state": "live", "clock": contract()["clock"]["left"],
              "hash": sync.projection_hash(value), "modified_ms": 2, "value": value}
    batch = {"format": 3, "run_id": request["run_id"], "batch_id": str(uuid.uuid4()),
             "sequence": 0, "last": True, "reply": False, "records": [record],
             "records_hash": sync.records_hash([record])}

    def submit():
        if grouped:
            return service.send_personal_sync_run(peer, request, [batch], [])
        return service.send_personal_sync(peer, "personal_sync.request", request)

    fail_kind = "personal_sync.batch" if grouped else "personal_sync.request"
    with sqlite3.connect(service.store.database_path) as db:
        db.execute(f"""CREATE TRIGGER fail_test_outbox BEFORE INSERT ON outbox
                   WHEN NEW.kind='{fail_kind}' BEGIN SELECT RAISE(ABORT, 'test failure'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="test failure"):
        submit()
    reopened = phone.PhoneStore(str(tmp_path / "phone"), "Test")
    assert reopened.personal_run(peer, request["run_id"]) == {}
    assert reopened.active_auto_run(peer) == ""
    assert reopened.pending(peer, "wifi") == []
    with sqlite3.connect(service.store.database_path) as db:
        db.execute("DROP TRIGGER fail_test_outbox")
    submit()
    assert reopened.personal_run(peer, request["run_id"]) == request
    assert reopened.active_auto_run(peer) == request["run_id"]
    assert len(reopened.pending(peer, "wifi")) == (2 if grouped else 1)
    assert reopened.pending(peer, "bluetooth") == []


def test_deletion_messages_are_exact_bounded_and_content_free():
    run, proposal = str(uuid.uuid4()), str(uuid.uuid4())
    item = {"proposal_id": proposal, "kind": "attachment", "id": "att-1",
        "parent_id": "note-1", "clock": contract()["clock"]["left"],
        "prior_hash": "a" * 64, "deleted_ms": 1700000000000, "label": "image.png"}
    body = {"format": 1, "run_id": run, "proposal_batch_id": str(uuid.uuid4()),
        "sequence": 0, "last": True, "proposals": [item]}
    assert sync.validate_body("personal_sync.deletion_proposals", body) is body
    decision = {"format": 1, "run_id": run, "decision_id": str(uuid.uuid4()),
        "decisions": [{"proposal_id": proposal, "decision": "delete",
            "expected_clock": item["clock"]}]}
    assert sync.validate_body("personal_sync.deletion_decision", decision) is decision
    with __import__("pytest").raises(ValueError):
        sync.validate_body("personal_sync.deletion_proposals", dict(body, contents="forbidden"))
    whitespace = copy.deepcopy(body)
    whitespace["proposals"][0]["parent_id"] = contract()["invalid"]["whitespace_parent_id"]
    with __import__("pytest").raises(ValueError):
        sync.validate_body("personal_sync.deletion_proposals", whitespace)
    invalid = contract()["invalid"]
    for identifier in [invalid[name] for name in ("leading_space_id", "trailing_space_id",
            "leading_tab_id", "trailing_tab_id")]:
        for field in ("id", "parent_id"):
            altered = copy.deepcopy(body); altered["proposals"][0][field] = identifier
            with __import__("pytest").raises(ValueError):
                sync.validate_body("personal_sync.deletion_proposals", altered)
    interior = copy.deepcopy(body)
    interior["proposals"][0].update(id=invalid["interior_space_id"],
        parent_id=invalid["interior_space_id"])
    assert sync.validate_body("personal_sync.deletion_proposals", interior) is interior


def test_deletion_proposal_id_is_peer_bound_and_deterministic():
    first, second = str(uuid.uuid4()), str(uuid.uuid4())
    clock = contract()["clock"]["left"]
    value = sync.deletion_proposal_id(first, "note", "n", "", clock, "b" * 64)
    assert value == sync.deletion_proposal_id(first, "note", "n", "", clock, "b" * 64)
    assert value != sync.deletion_proposal_id(second, "note", "n", "", clock, "b" * 64)


class _DecisionChannel:
    def __init__(self):
        self.sent = []
        self.sent_decisions = {}
        self.sync_activity = None

    def send(self, value):
        self.sent.append(copy.deepcopy(value))

    def try_send_decision(self, value):
        self.send(value)
        return True


def _admit_decision_reader(service, peer_id, channel):
    # Stand in for session_ready only. Exercise the real persistent admission,
    # peer lookup, active channel check and application dispatch.
    peer = service.store.sole_peer(peer_id)
    epoch = service.store.admit_decision_session(peer)
    assert epoch and epoch == peer["decision_epoch"]
    channel.decision_peer = (service.store, peer_id, peer["static_public"], epoch)
    service.connections[peer_id] = channel
    service.connection_transports[peer_id] = "wifi"
    assert service._decision_channel_current(peer_id, channel)
    return peer


def _proposal_case(tmp_path, events):
    service, peer_id = _personal_service(tmp_path, lambda name, data: events.append((name, data)))
    service.store.peer(peer_id)["local_grants"]["grants"]["personal_deletions_sync"] = True
    service.store.peer(peer_id)["grants"]["grants"]["personal_deletions_sync"] = True
    service.store.save_peers()
    run, proposal = str(uuid.uuid4()), str(uuid.uuid4())
    service.store.remember_personal_run(peer_id, {"format": 1, "run_id": run,
        "trigger": "manual", "modules": ["notes"]})
    body = {"format": 1, "run_id": run, "proposal_batch_id": str(uuid.uuid4()),
        "sequence": 0, "last": True, "proposals": [{"proposal_id": proposal,
            "kind": "note", "id": "n", "parent_id": "", "clock": contract()["clock"]["left"],
            "prior_hash": "a" * 64, "deleted_ms": 1, "label": "Private title"}]}
    now = phone.now_ms()
    message = {"type": "message", "v": 1, "message_id": str(uuid.uuid4()),
        "kind": "personal_sync.deletion_proposals", "created_ms": now,
        "expires_ms": now + 60000, "body": body}
    return service, peer_id, message


def _reopen_decisions(tmp_path, events):
    return phone.PhoneService(str(tmp_path / "phone"), "Test",
                              callback=lambda name, data: events.append((name, data)))


def _proposals(events):
    return [data for name, data in events if name == "personal_sync"
            and data["kind"] == "personal_sync.deletion_proposals"]


def test_deletion_proposal_waits_for_document_commit_and_replays(tmp_path):
    events = []
    service, peer_id, message = _proposal_case(tmp_path, events)
    peer = service.store.peer(peer_id)
    channel = _DecisionChannel()
    rejected = {"type": "ack", "message_id": message["message_id"],
                "status": "rejected", "error": "temporary_failure"}
    with mock.patch.object(phone, "PERSONAL_COMMIT_SECONDS", 0):
        # Original direct call, reader flag alone, and active but derived call.
        service._payload(peer, channel, message)
        service._payload(peer, channel, message, original_reader=True)
        _admit_decision_reader(service, peer_id, channel)
        service._payload(peer, channel, message)
        assert channel.sent == [rejected] * 3
        assert not _proposals(events)
        assert service.store.ready_personal_domains() == []
        assert service.store.dedupe_result(peer_id, message["message_id"]) is None
        with sqlite3.connect(service.store.database_path) as db:
            assert not db.execute("SELECT 1 FROM meta WHERE key LIKE 'personal_proposal_kind:%'").fetchone()
        channel.sent.clear()
        service._payload(peer, channel, message, original_reader=True)
    assert channel.sent == []
    assert service.store.dedupe_result(peer_id, message["message_id"]) is None
    delivered = _proposals(events)
    assert len(delivered) == 1
    first = delivered[0]
    assert first["pending_message_id"] == message["message_id"]
    assert first["body"] == message["body"]
    assert first["decision_epoch"] == peer["decision_epoch"]
    assert first["peer_key"] == hashlib.sha256(b"p" * 32).hexdigest()
    assert (tmp_path / "phone" / "phone.db").is_file()
    for path in (tmp_path / "phone").glob("phone.db*"):
        assert b"Private title" not in path.read_bytes()

    after = []
    reopened = _reopen_decisions(tmp_path, after)
    reopened.replay_personal_sync()
    assert _proposals(after) == [first]
    replay, = _proposals(after)
    assert not reopened.commit_personal_sync(peer_id, replay["pending_message_id"], "wrong-token", True)
    assert reopened.store.dedupe_result(peer_id, message["message_id"]) is None
    assert reopened.commit_personal_sync(peer_id, replay["pending_message_id"], replay["commit_token"], True)
    assert reopened.store.dedupe_result(peer_id, message["message_id"]) == ("accepted", "none")
    assert reopened.store.ready_personal_domains() == []
    reopened.replay_personal_sync()
    assert _proposals(after) == [first]


def _commit_and_queue(service, peer_id, events):
    staged, = _proposals(events)
    source = staged["pending_message_id"]
    assert service.commit_personal_sync(peer_id, source, staged["commit_token"], True)
    proposal, = staged["body"]["proposals"]
    binding = {"epoch": staged["decision_epoch"], "peer_key": staged["peer_key"], "source": source,
               "target": {k: proposal[k] for k in ("proposal_id", "kind", "id", "parent_id", "prior_hash")}}
    body = {"format": 1, "run_id": staged["body"]["run_id"], "decision_id": str(uuid.uuid4()),
            "decisions": [{"proposal_id": proposal["proposal_id"], "decision": "restore",
                           "expected_clock": proposal["clock"]}]}
    service.connections.pop(peer_id)
    service.connection_transports.pop(peer_id)
    kind = "personal_sync.deletion_decision"
    with pytest.raises(PermissionError):
        service.send_personal_sync(peer_id, kind, body)
    mid = service.send_personal_sync(peer_id, kind, dict(body, _local_decision=binding))
    msg = service.store.outbox_message(peer_id, mid)
    assert msg["kind"] == kind and msg["body"] == body and msg["message_id"] == mid
    assert service.store.bound_decision(peer_id, msg) == "note"
    return msg


def _queued_after_restart(tmp_path, events):
    service, pid, proposal = _proposal_case(tmp_path, events)
    channel = _DecisionChannel()
    peer = _admit_decision_reader(service, pid, channel)
    with mock.patch.object(phone, "PERSONAL_COMMIT_SECONDS", 0):
        service._payload(peer, channel, proposal, original_reader=True)
    msg = _commit_and_queue(service, pid, events)
    assert not channel.sent
    reopened = _reopen_decisions(tmp_path, events)
    assert reopened.store.outbox_message(pid, msg["message_id"]) == msg
    assert reopened.store.peer(pid)["decision_epoch"] == peer["decision_epoch"]
    return reopened, pid, msg


def _receipts(events):
    return [data for name, data in events if name == "personal_decision_accepted"]


def _expected_receipt(peer, msg):
    return {"device_id": peer["device_id"], "message_id": msg["message_id"], "body": msg["body"],
            "peer_key": hashlib.sha256(b"p" * 32).hexdigest(), "decision_epoch": peer["decision_epoch"],
            "decision_id": msg["body"]["decision_id"]}


def _switch_decision_epoch(peer):
    peer["decision_epoch"] = ("b" if peer["decision_epoch"][0] == "a" else "a") * 64


@pytest.mark.parametrize("case", [
    "accepted", "duplicate", "unsent", "derived", "scoped", "stale", "repaired",
    "changed", "temporary", "rejected", "wrong_id", "error", "peer", "changed_key",
    "local_revoked", "remote_revoked", "early", "write_failed",
])
def test_epoch_decision_ack(tmp_path, case):
    events = []
    service, pid, msg = _queued_after_restart(tmp_path, events)
    channel = _DecisionChannel()
    peer = _admit_decision_reader(service, pid, channel)
    mid = msg["message_id"]
    ack = {"type": "ack", "message_id": mid, "status": "accepted", "error": "none"}
    early = channel.sent_decisions.get(mid)
    assert early is None
    if case == "unsent":
        service.store.mark_attempt(pid, mid)
    elif case == "write_failed":
        with mock.patch.object(channel, "send", side_effect=OSError("write failed")), pytest.raises(OSError):
            service._send_message(channel, pid, msg)
        assert mid not in channel.sent_decisions
    else:
        service._pump_pending(channel, pid, "wifi")
        assert channel.sent == [msg]
        assert mid in channel.sent_decisions
    if case == "duplicate":
        ack["status"] = "duplicate"
    elif case in {"temporary", "rejected"}:
        ack.update(status="rejected", error="temporary_failure" if case == "temporary" else "permanent_failure")
    elif case == "stale":
        _admit_decision_reader(service, pid, _DecisionChannel())
    elif case == "repaired":
        _switch_decision_epoch(peer)
        service.store.save_peers()
    elif case == "local_revoked":
        peer["local_grants"]["grants"]["personal_deletions_sync"] = False
    elif case == "remote_revoked":
        peer["grants"]["grants"]["personal_notes_sync"] = False
    elif case == "changed_key":
        peer["static_public"] = phone.b64(b"x" * 32)
    elif case == "peer":
        peer = dict(peer, device_id=str(uuid.uuid4()))
    elif case == "wrong_id":
        ack["message_id"] = str(uuid.uuid4())
    elif case == "changed":
        changed = copy.deepcopy(msg)
        changed["body"]["decisions"][0]["decision"] = "delete"
        with sqlite3.connect(service.store.database_path) as db:
            db.execute("UPDATE outbox SET payload=? WHERE message_id=?", (
                service.store._encrypt(phone.canonical(changed), "outbox", mid), mid))
    witness = channel.sent_decisions.get(ack["message_id"])
    if case == "error":
        with pytest.raises(ValueError):
            service._payload(peer, channel, dict(ack, error="conflict"), sent_at_read=witness)
    else:
        service._payload(peer, channel, ack, original_reader=case != "derived",
                         sent_at_read=early if case in {"derived", "early"} else witness,
                         scoped_reference={} if case == "scoped" else None)
    if case in {"accepted", "duplicate"}:
        service._payload(peer, channel, ack, sent_at_read=witness, original_reader=True)
        assert _receipts(events) == [_expected_receipt(peer, msg)]
    else:
        assert _receipts(events) == []
    assert (service.store.outbox_message(pid, mid) is None) == (case in {"accepted", "duplicate", "rejected"})
    if case == "temporary":
        assert mid not in channel.sent_decisions
        success = dict(ack, status="accepted", error="none")
        service._payload(peer, channel, success, sent_at_read=witness, original_reader=True)
        assert not _receipts(events) and service.store.outbox_message(pid, mid) == msg
        assert service._send_message(channel, pid, msg)
        service._payload(peer, channel, success, sent_at_read=channel.sent_decisions[mid], original_reader=True)
        assert _receipts(events) == [_expected_receipt(peer, msg)]


def test_epoch_restart_drops_write_witness_and_skips_unbound_copy(tmp_path):
    events = []
    service, pid, msg = _queued_after_restart(tmp_path, events)
    mid = msg["message_id"]
    # Even a valid sealed copy of the exact same body has another message ID.
    legacy = service.store.queue(pid, msg["kind"], msg["body"], phone.DAY_MS, "any")
    assert legacy["message_id"] != mid
    old = _DecisionChannel()
    _admit_decision_reader(service, pid, old)
    service._pump_pending(old, pid, "wifi")
    assert old.sent == [msg]
    witness = old.sent_decisions[mid]
    reopened = _reopen_decisions(tmp_path, events)
    channel = _DecisionChannel()
    peer = _admit_decision_reader(reopened, pid, channel)
    ack = {"type": "ack", "message_id": mid, "status": "duplicate", "error": "none"}
    reopened._payload(peer, channel, ack, original_reader=True, sent_at_read=witness)
    assert not _receipts(events) and reopened.store.outbox_message(pid, mid) == msg
    assert reopened._send_message(channel, pid, msg)
    reopened._payload(peer, channel, ack, original_reader=True, sent_at_read=witness)
    assert not _receipts(events) and reopened.store.outbox_message(pid, mid) == msg
    reopened._payload(peer, channel, ack, original_reader=True, sent_at_read=channel.sent_decisions[mid])
    assert _receipts(events) == [_expected_receipt(peer, msg)]
    assert reopened.store.outbox_message(pid, mid) is None
    assert reopened.store.outbox_message(pid, legacy["message_id"]) == legacy


@pytest.mark.parametrize("change", ["same_key_new_epoch", "revoked"])
def test_epoch_blocks_old_queue_on_new_reader(tmp_path, change):
    events = []
    service, pid, msg = _queued_after_restart(tmp_path, events)
    peer = service.store.peer(pid)
    if change == "same_key_new_epoch":
        _switch_decision_epoch(peer)
    else:
        peer["grants"]["grants"]["personal_deletions_sync"] = False
    service.store.save_peers()
    reopened = _reopen_decisions(tmp_path, events)
    channel = _DecisionChannel()
    active = _admit_decision_reader(reopened, pid, channel)
    assert active["static_public"] == phone.b64(b"p" * 32)
    assert reopened.store.pending(pid) == [msg]
    reopened._pump_pending(channel, pid, "wifi")
    assert not channel.sent and not channel.sent_decisions and not _receipts(events)
    assert reopened.store.outbox_message(pid, msg["message_id"]) == msg
    assert msg not in reopened.store.pending(pid)


def test_epoch_repair_blocks_staged_proposal_replay_and_commit(tmp_path):
    events = []
    service, pid, proposal = _proposal_case(tmp_path, events)
    channel = _DecisionChannel()
    peer = _admit_decision_reader(service, pid, channel)
    with mock.patch.object(phone, "PERSONAL_COMMIT_SECONDS", 0):
        service._payload(peer, channel, proposal, original_reader=True)
    staged, = _proposals(events)
    _switch_decision_epoch(peer)
    service.store.save_peers()
    after = []
    reopened = _reopen_decisions(tmp_path, after)
    reopened.replay_personal_sync()
    assert not _proposals(after)
    assert not reopened.commit_personal_sync(pid, proposal["message_id"], staged["commit_token"], True)
    assert reopened.store.dedupe_result(pid, proposal["message_id"]) is None
    assert reopened.store.ready_personal_domains()


class _MemoryEndpoint:
    """No sockets: an empty input deterministically simulates a reader poll timeout."""
    def __init__(self):
        self.data = bytearray()

    def recv(self, size):
        if not self.data:
            raise TimeoutError("poll")
        part = bytes(self.data[:size])
        del self.data[:size]
        return part

    def sendall(self, data):
        self.other.data.extend(data)


class _DecisionDuplex:
    """Use the production desktop writer/reader with a synthetic reverse endpoint."""
    def __init__(self):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        self.desktop, self.remote = _MemoryEndpoint(), _MemoryEndpoint()
        self.desktop.other, self.remote.other = self.remote, self.desktop
        self.sid = uuid.uuid4().bytes
        tx, rx = AESGCM.generate_key(bit_length=256), AESGCM.generate_key(bit_length=256)
        self.sender, self.receiver = AESGCM(rx), AESGCM(tx)
        self.channel = phone.SecureChannel(self.desktop, self.sid, tx, b"desk", rx, b"test")
        self.sent = self.read = 0

    def send(self, value):
        header = {"p": phone.PROTOCOL, "sid": phone.b64(self.sid),
                  "seq": self.sent, "dir": "phone_to_desktop"}
        nonce = b"test" + self.sent.to_bytes(8, "big")
        encrypted = self.sender.encrypt(nonce, phone.canonical(value), phone.canonical(header))
        phone.send_frame(self.remote, dict(header, ciphertext=phone.b64(encrypted)))
        self.sent += 1

    def receive(self):
        frame = phone.receive_frame(self.remote, phone.SECURE_FRAME_MAX)
        encrypted = base64.b64decode(frame.pop("ciphertext"), validate=True)
        assert frame == {"p": phone.PROTOCOL, "sid": phone.b64(self.sid),
                         "seq": self.read, "dir": "desktop_to_phone"}
        nonce = b"desk" + self.read.to_bytes(8, "big")
        raw = self.receiver.decrypt(nonce, encrypted, phone.canonical(frame))
        self.read += 1
        value = phone.strict_json(raw)
        assert phone.canonical(value) == raw
        return value


@pytest.mark.parametrize("change", ["none", "local", "remote", "repaired", "removed",
                                    "busy", "lost_race", "reentrant"])
def test_epoch_decision_tray_admission(tmp_path, change):
    events = []
    service, pid, msg = _queued_after_restart(tmp_path, events)
    wire = _DecisionDuplex()
    channel = wire.channel
    peer = _admit_decision_reader(service, pid, channel)
    mid = msg["message_id"]
    writer = channel.lock
    transitions, completed, nested = [], [], []
    held = False

    def changed():
        nonlocal held
        transitions.append((activity.active, writer.locked(), channel.send_seq))
        if not activity.active or len(transitions) != 1:
            return
        if change == "local":
            peer["local_grants"]["grants"]["personal_notes_sync"] = False
            service.store.save_peers()
        elif change == "remote":
            peer["grants"]["grants"]["personal_deletions_sync"] = False
            service.store.save_peers()
        elif change == "repaired":
            _switch_decision_epoch(peer)
            service.store.save_peers()
        elif change == "removed":
            service.store.acknowledge(pid, mid)
        elif change == "lost_race":
            held = writer.acquire(blocking=False)
        elif change == "reentrant":
            nested.append(service._send_message(channel, pid, msg))
        # Observer exceptions are swallowed by NativeSyncActivity. Check outside.
        completed.append(change)

    activity = phone.NativeSyncActivity(changed)
    channel.sync_activity = service._native_sync_activity = activity
    if change == "busy":
        held = writer.acquire(blocking=False)
        assert held

    def acquire(*, blocking):
        if blocking:
            raise AssertionError("decision writer must never wait")
        return writer.acquire(blocking=False)

    try:
        # Delegate to the real lock, but fail immediately on a blocking acquire.
        with mock.patch.object(channel, "lock", wraps=writer) as lock:
            lock.acquire.side_effect = acquire
            sent = service._send_message(channel, pid, msg)
            if change == "busy":
                assert held and writer.locked()
            if change == "lost_race":
                assert held and writer.locked()
                lock.acquire.assert_called_once_with(blocking=False)
    finally:
        if held:
            writer.release()
    assert not writer.locked() and not activity.active
    ok = change in {"none", "reentrant"}
    assert sent is ok
    assert nested == ([False] if change == "reentrant" else [])
    assert completed == ([] if change == "busy" else [change])
    assert transitions == ([] if change == "busy" else [
        (True, False, 0), (False, change == "lost_race", int(ok))])
    assert channel.send_seq == int(ok)
    assert channel.sent_decisions == ({mid: hashlib.sha256(phone.canonical(msg)).digest()} if ok else {})
    assert service.store.outbox_message(pid, mid) == (None if change == "removed" else msg)
    with sqlite3.connect(service.store.database_path) as db:
        row = db.execute("SELECT attempts FROM outbox WHERE peer_id=? AND message_id=?", (pid, mid)).fetchone()
    assert row == (None if change == "removed" else (int(ok),))
    if ok:
        assert wire.receive() == msg
    assert not wire.remote.data and not _receipts(events)
    # A rejected decision must leave sequence zero available for ordinary traffic.
    ping = {"type": "ping", "ping_id": str(uuid.uuid4()), "sent_ms": phone.now_ms()}
    channel.send(ping)
    assert wire.receive() == ping and channel.send_seq == wire.read == int(ok) + 1
    assert not wire.remote.data and not activity.active
    if change in {"busy", "lost_race"}:
        assert service.store.pending(pid) == [msg]
        service._pump_pending(channel, pid, "wifi")
        assert transitions[-2:] == [(True, False, 1), (False, False, 2)]
        assert wire.receive() == msg and channel.send_seq == wire.read == 2
        assert not channel.sync_activity.active and not wire.remote.data
        assert set(channel.sent_decisions) == {mid}
        assert service.store.outbox_message(pid, mid) == msg
        assert not _receipts(events)


@pytest.mark.parametrize("change", ["none", "revoke", "reconnect", "expired"])
def test_epoch_busy_writer_defers_without_attempt(tmp_path, change):
    events = []
    service, pid, msg = _queued_after_restart(tmp_path, events)
    wire = _DecisionDuplex()
    channel = wire.channel
    active = _admit_decision_reader(service, pid, channel)
    mid = msg["message_id"]
    # A blocking acquire would deadlock this test. Reject it explicitly.
    with mock.patch.object(channel, "lock", wraps=channel.lock) as lock:
        lock.acquire.return_value = False
        service._pump_pending(channel, pid, "wifi")
        lock.acquire.assert_called_once_with(blocking=False)
        lock.release.assert_not_called()
    assert not wire.remote.data and channel.send_seq == 0 and not channel.sent_decisions
    assert service.store.pending(pid) == [msg]
    if change == "revoke":
        active["grants"]["grants"]["personal_deletions_sync"] = False
        service.store.save_peers()
    elif change == "reconnect":
        _admit_decision_reader(service, pid, _DecisionDuplex().channel)
    elif change == "expired":
        with mock.patch.object(phone, "now_ms", return_value=msg["expires_ms"]):
            assert not channel.try_send_decision(msg)
        assert not channel.lock.locked() and channel.send_seq == 0 and not wire.remote.data
        return
    service._pump_pending(channel, pid, "wifi")
    if change == "none":
        assert wire.receive() == msg and channel.send_seq == 1
        assert set(channel.sent_decisions) == {mid}
    else:
        assert not wire.remote.data and channel.send_seq == 0 and not channel.sent_decisions
        assert service.store.outbox_message(pid, mid) == msg


@pytest.mark.parametrize("case", ["accepted", "duplicate", "repaired", "revoked", "replaced"])
def test_epoch_secure_duplex_buffered_ack(tmp_path, case):
    events = []
    service, pid, proposal = _proposal_case(tmp_path, events)
    incoming = _DecisionDuplex()
    peer = _admit_decision_reader(service, pid, incoming.channel)
    incoming.send(proposal)
    with mock.patch.object(phone, "PERSONAL_COMMIT_SECONDS", 0):
        service._payload(peer, incoming.channel, incoming.channel.receive(), original_reader=True)
    assert not incoming.remote.data
    msg = _commit_and_queue(service, pid, events)
    mid = msg["message_id"]
    reopened = _reopen_decisions(tmp_path, events)
    wire = _DecisionDuplex()
    channel = wire.channel
    active = _admit_decision_reader(reopened, pid, channel)
    assert active["decision_epoch"] == peer["decision_epoch"]
    assert not channel.sent_decisions
    reopened._pump_pending(channel, pid, "wifi")
    assert wire.receive() == msg
    assert not wire.remote.data and channel.send_seq == 1
    ack = {"type": "ack", "message_id": mid, "error": "none",
           "status": "duplicate" if case == "duplicate" else "accepted"}
    wire.send(ack)
    # Split the encrypted frame after the length prefix and part of the body.
    tail = bytes(wire.desktop.data[11:])
    del wire.desktop.data[11:]
    with pytest.raises(TimeoutError, match="poll"):
        channel.receive()
    assert len(channel._incoming_frame) == 11 and channel.receive_seq == 0
    assert not _receipts(events) and reopened.store.outbox_message(pid, mid) == msg
    if case == "repaired":
        _switch_decision_epoch(active)
        reopened.store.save_peers()
    elif case == "revoked":
        active["local_grants"]["grants"]["personal_notes_sync"] = False
        reopened.store.save_peers()
    wire.desktop.data.extend(tail)
    decoded = channel.receive()
    assert decoded == ack and channel.receive_seq == 1 and not channel._incoming_frame
    # Mirror the authenticated reader's snapshot before handing off to _payload.
    witness = channel.sent_decisions[decoded["message_id"]]
    if case == "replaced":
        _admit_decision_reader(reopened, pid, _DecisionDuplex().channel)
    reopened._payload(active, channel, decoded, original_reader=True, sent_at_read=witness)
    if case in {"accepted", "duplicate"}:
        assert reopened.store.outbox_message(pid, mid) is None
        assert mid not in channel.sent_decisions
        wire.send(ack)
        repeated = channel.receive()
        reopened._payload(active, channel, repeated, original_reader=True,
                          sent_at_read=channel.sent_decisions.get(repeated["message_id"]))
        assert _receipts(events) == [_expected_receipt(active, msg)]
    else:
        assert not _receipts(events)
        assert reopened.store.outbox_message(pid, mid) == msg


def test_expired_personal_classes_are_terminal_before_dedupe_or_dispatch(tmp_path):
    delivered = []
    service, peer = _personal_service(tmp_path, lambda event, value: delivered.append((event, value)))
    service.store.peer(peer)["local_grants"]["grants"]["personal_deletions_sync"] = True
    service.store.peer(peer)["grants"]["grants"]["personal_deletions_sync"] = True
    service.store.save_peers()
    run = str(uuid.uuid4())
    now = phone.now_ms()
    with mock.patch.object(phone, "now_ms", return_value=now - phone.DAY_MS - 1):
        service.store.remember_personal_run(peer, {"format": 1, "run_id": run,
            "trigger": "manual", "modules": ["notes"]})
    zero = {"notes": 0, "tasks": 0, "notebooks": 0}
    digest, proposal = "a" * 64, str(uuid.uuid4())
    bodies = {
        "personal_sync.batch": {"format": 1, "run_id": run, "batch_id": str(uuid.uuid4()),
            "sequence": 0, "last": True, "reply": True, "records": []},
        "personal_sync.attachment_request": {"format": 2, "run_id": run, "reply": True,
            "records_hash": digest, "wants": [{"sha256": digest, "ranges": [[0, 1]]}]},
        "personal_sync.attachment_chunk": {"format": 2, "run_id": run, "reply": True,
            "records_hash": digest, "sha256": digest, "index": 0, "data": "eA=="},
        "personal_sync.attachment_result": {"format": 2, "run_id": run, "reply": True,
            "records_hash": digest, "sha256": digest, "state": "complete", "error": "none"},
        "personal_sync.deletion_proposals": {"format": 1, "run_id": run,
            "proposal_batch_id": str(uuid.uuid4()), "sequence": 0, "last": True, "proposals": []},
        "personal_sync.deletion_decision": {"format": 1, "run_id": run,
            "decision_id": str(uuid.uuid4()), "decisions": [{"proposal_id": proposal,
                "decision": "delete", "expected_clock": contract()["clock"]["left"]}]},
        "personal_sync.report": {"format": 1, "run_id": run, "state": "complete",
            "trigger": "manual", "transport": "wifi", "sent": zero, "received": zero,
            "conflicts": 0, "attachments_omitted": 0, "oversized_skipped": 0,
            "started_ms": 1, "finished_ms": 1, "error": "none", "deletions": {
                "pending": 0, "deleted": 0, "restored": 0, "conflicts": 0, "blocked": 0,
                "trash": {"notes": 0, "tasks": 0, "notebooks": 0, "attachments": 0}}},
    }
    class Channel:
        def __init__(self): self.sent = []
        def send(self, value): self.sent.append(value)
    channel = Channel()
    for kind, body in bodies.items():
        message = {"type": "message", "v": 1, "message_id": str(uuid.uuid4()), "kind": kind,
            "created_ms": now, "expires_ms": now + 60_000, "body": body}
        service._payload(service.store.peer(peer), channel, message)
        assert channel.sent[-1]["status"] == "rejected" and channel.sent[-1]["error"] == "expired"
        assert service.store.dedupe_result(peer, message["message_id"]) == ("rejected", "expired")
    assert delivered == [] and service.store.ready_personal_batches() == []
    assert service.store.ready_personal_domains() == [] and not service.store.has_outgoing_attachments(peer, run)

    queued = service.store.queue(peer, "personal_sync.report", bodies["personal_sync.report"], 60_000, "any")
    with __import__("pytest").raises(ValueError):
        service._payload(service.store.peer(peer), channel, {"type": "ack",
            "message_id": queued["message_id"], "status": "accepted", "error": "none"})
    assert any(item["message_id"] == queued["message_id"] for item in service.store.pending(peer))


def test_report_deletion_counters_are_exact():
    counts = {"notes": 0, "tasks": 0, "notebooks": 0}
    body = {"format": 1, "run_id": str(uuid.uuid4()), "state": "complete", "trigger": "manual",
        "transport": "wifi", "sent": counts, "received": counts, "conflicts": 0,
        "attachments_omitted": 0, "oversized_skipped": 0, "started_ms": 1, "finished_ms": 2,
        "error": "none", "deletions": {"pending": 2, "deleted": 1, "restored": 1,
            "conflicts": 1, "blocked": 0, "trash": {"notes": 1, "tasks": 0,
                "notebooks": 0, "attachments": 0}}}
    assert sync.validate_body("personal_sync.report", body)
    with __import__("pytest").raises(ValueError):
        sync.validate_body("personal_sync.report", dict(body, deletions=dict(body["deletions"], extra=0)))


def test_full_attachment_chunk_fits_body_limit_and_retains_offsets(tmp_path):
    assert sync.CHUNK_RAW == 180000 and sync.MAX_PACKET == 256 * 1024
    peer, run = str(uuid.uuid4()), str(uuid.uuid4())
    raw = b"\x89PNG\r\n\x1a\n" + b"x" * (sync.CHUNK_RAW * 2 - 7)
    digest, aggregate = hashlib.sha256(raw).hexdigest(), "a" * 64
    store = phone.PhoneStore(str(tmp_path / "chunks"), "Test")
    store.stage_outgoing_attachment(peer, run, False, aggregate, digest, "image/png", raw,
                                   "any", phone.now_ms() + 60000)
    reopened = phone.PhoneStore(str(tmp_path / "chunks"), "Test")
    chunks = reopened.requested_attachment_chunks(peer, run, False, aggregate,
        [{"sha256": digest, "ranges": [[0, 3]]}], "wifi")
    chunks = [{"format": 2, "run_id": run, "reply": False, "records_hash": aggregate,
               "sha256": sha, "index": index, "data": base64.b64encode(data).decode()}
              for sha, index, data in chunks]
    assert [len(base64.b64decode(chunk["data"])) for chunk in chunks] == [180000, 180000, 1]
    for chunk in chunks:
        assert sync.validate_body("personal_sync.attachment_chunk", chunk)
    assert len(sync.canonical(chunks[0])) > 192 * 1024
    assert b"".join(base64.b64decode(chunk["data"]) for chunk in chunks) == raw
    with __import__("pytest").raises(ValueError):
        sync.validate_body("personal_sync.attachment_chunk", dict(chunks[0], data=base64.b64encode(b"x" * 180001).decode()))
    with mock.patch.object(sync, "MAX_PACKET", len(sync.canonical(chunks[0])) - 1):
        with __import__("pytest").raises(ValueError):
            sync.validate_body("personal_sync.attachment_chunk", chunks[0])


@pytest.mark.parametrize("reply", [False, True])
@pytest.mark.parametrize("modules,kinds,allowed", [
    (["notes"], ["task"] * 33, False),
    (["tasks"], ["task"] * 33, True),
    (["notes"], ["notebook"] * 32 + ["task"], False),
    (["notes", "tasks"], ["notebook"] * 32 + ["task"], True),
    (["tasks"], ["notebook"], False),
    (["notes"], ["notebook"], True),
    (["tasks"], ["note"], False),
    (["notes"], ["note"], True),
    (["notes", "tasks"], [], True),
])
def test_complete_sender_respects_requested_modules(tmp_path, reply, modules, kinds, allowed):
    service, peer = _personal_service(tmp_path, lambda *_: None)
    remote = service.store.peer(peer)
    remote["capabilities"] = phone.desktop_capabilities()
    for name in ("grants", "local_grants"):
        remote[name]["grants"]["personal_tasks_sync"] = True
    service.store.save_peers()
    request = {"format": 14, "run_id": str(uuid.uuid4()), "trigger": "manual", "modules": modules}
    if reply:
        service.store.remember_personal_run(peer, request)
    clock = contract()["clock"]["left"]
    records = []
    for index, kind in enumerate(kinds):
        key = f"entry-{index:02}"
        if kind == "task":
            value = {"title": key, "note": "", "due": "", "priority": 2, "completed": False,
                "remind": False, "lead_days": 0, "reminder_minute": 0, "created_ms": 1, "modified_ms": 2,
                "uid": key, "parent_uid": "", "order": index, "origin_app": "organizer"}
        elif kind == "note":
            value = dict(contract()["format2"]["value"], attachments=[], origin_app="organizer")
        else:
            value = {"name": key, "modified_ms": 2}
        records.append({"kind": kind, "id": key, "state": "live", "clock": clock,
            "hash": sync.projection_hash(value), "modified_ms": value["modified_ms"], "value": value})
    aggregate = sync.records_hash(records)
    batches = [{"format": 14, "run_id": request["run_id"], "batch_id": str(uuid.uuid4()),
        "sequence": offset // 32, "last": offset + 32 >= len(records), "reply": reply,
        "records": records[offset:offset + 32], "records_hash": aggregate}
        for offset in range(0, max(1, len(records)), 32)]
    if not allowed:
        with pytest.raises(ValueError, match="outside requested personal sync modules"):
            service.send_personal_sync_run(peer, request, batches, [])
        assert service.store.pending(peer) == []
        assert service.store.personal_run(peer, request["run_id"]) == (request if reply else {})
        return
    service.send_personal_sync_run(peer, request, batches, [])
    assert [frame["body"] for frame in service.store.pending(peer)] == ([] if reply else [request]) + batches


def test_format3_run_staging_reply_restart_commit_and_hash_validation(tmp_path):
    delivered = []
    service, peer = _personal_service(tmp_path, lambda event, body: delivered.append((event, body)))
    remote = service.store.peer(peer)
    remote["capabilities"] = phone.desktop_capabilities()
    for name in ("grants", "local_grants"):
        remote[name]["grants"]["personal_tasks_sync"] = True
    service.store.save_peers()
    request = {"format": 3, "run_id": str(uuid.uuid4()), "trigger": "manual", "modules": ["tasks"]}
    value = {"title": "Child", "note": "", "due": "", "priority": 2, "completed": False,
        "remind": False, "lead_days": 0, "reminder_minute": 0, "created_ms": 1, "modified_ms": 2,
        "uid": "child", "parent_uid": "parent", "order": 7}
    record = {"kind": "task", "id": "child", "state": "live", "clock": contract()["clock"]["left"],
        "hash": sync.projection_hash(value), "modified_ms": 2, "value": value}
    batch = {"format": 3, "run_id": request["run_id"], "batch_id": str(uuid.uuid4()),
        "sequence": 0, "last": True, "reply": False, "records": [record], "records_hash": sync.records_hash([record])}
    service.send_personal_sync_run(peer, request, [batch], [])
    queued = service.store.pending(peer)
    assert [item["body"]["format"] for item in queued] == [3, 3]
    reply = dict(batch, batch_id=str(uuid.uuid4()), reply=True)
    service.send_personal_sync_run(peer, request, [reply], [])
    with __import__("pytest").raises(ValueError):
        service.send_personal_sync_run(peer, dict(request, format=2), [dict(reply, format=2)], [])
    now = phone.now_ms()
    message = {"type": "message", "v": 1, "message_id": str(uuid.uuid4()), "kind": "personal_sync.batch",
        "created_ms": now, "expires_ms": now + 60000, "body": reply}
    aggregate = service.store.stage_personal_batch(peer, message)
    assert aggregate["format"] == 3 and aggregate["records"][0]["value"]["parent_uid"] == "parent"
    restarted = phone.PhoneService(str(tmp_path / "phone"), "Test", callback=lambda event, body: delivered.append((event, body)))
    restarted.replay_personal_sync()
    result = next(body for event, body in delivered if event == "personal_sync")
    assert result["body"]["format"] == 3 and result["body"]["records"] == [record]
    assert restarted.commit_personal_sync(peer, result["pending_message_id"], result["commit_token"], True)
    assert restarted.store.ready_personal_batches() == []
    bad = copy.deepcopy(message)
    bad["message_id"] = str(uuid.uuid4())
    bad["body"].update(run_id=str(uuid.uuid4()), records_hash="f" * 64)
    with __import__("pytest").raises(ValueError, match="aggregate records hash"):
        restarted.store.stage_personal_batch(peer, bad)


def test_format3_attachments_block_dispatch_until_received(tmp_path):
    service, peer = _personal_service(tmp_path, lambda *_: None)
    descriptor = contract()["format2"]["descriptor"]
    value = dict(contract()["format2"]["value"], attachments=[descriptor])
    record = {"kind": "note", "id": "note", "state": "live", "clock": contract()["clock"]["left"],
        "hash": sync.projection_hash(value), "modified_ms": value["modified_ms"], "value": value}
    run = str(uuid.uuid4())
    service.store.remember_personal_run(peer, {"format": 3, "run_id": run, "trigger": "manual", "modules": ["notes"]})
    aggregate = {"run_id": run, "reply": True, "records": [record], "messages": [{"body": {
        "format": 3, "records_hash": sync.records_hash([record])}}]}
    assert not service._prepare_format2_aggregate(peer, aggregate, "wifi")
    assert not aggregate.get("attachment_data")
