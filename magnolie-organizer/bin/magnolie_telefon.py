#!/usr/bin/env python3
"""Unabhaengige Magnolie-Telefonverbindung (Protokollfassung 1)."""

import base64
import contextlib
import copy
import hashlib
import hmac
import importlib
import secrets
import io
import json
import os
import re
import socket
import sqlite3
import struct
import subprocess
import tempfile
import threading
import magnolie_personal_sync as personal_sync_contract
import magnolie_phone_contacts as phone_contacts
from magnolie_personal_sync import CUSTOM_KINDS, validate_custom_body, accept_custom_settings, custom_scope_allowed
import magnolie_time_sync as time_sync_contract
import magnolie_time_control as time_control_contract
import magnolie_shared_sync as shared_sync_contract
import magnolie_content_scope as content_scope_contract
import magnolie_personal_actor as personal_actor_contract
import magnolie_phone_ack as phone_ack_contract
import time
import unicodedata
import uuid
import weakref
import magnolie_optional_phone as optional_phone
from collections import deque
from dataclasses import dataclass

from magnolie_personal_sync import (CHUNK_RAW, MAX_ATTACHMENT, MAX_ATTACHMENTS, MIMES,
                                    decode_attachment_data_url, mime_from_magic, records_hash,
                                    validate_body as validate_personal_sync_body)
from magnolie_phone_region import enrich_call

PROTOCOL = "magnolie-phone/1"
PORT = 8741
MDNS_TYPE = "_magnolie-phone._tcp.local."
BLUETOOTH_UUID = "7b1d9e2a-5c43-4f68-a172-9d30e6b4c851"
PAIRING_SECONDS = 120
PAIR_FRAME_MAX = 65536
SECURE_FRAME_MAX = 1048576
APPLICATION_MAX = 262144
CONTROL_FIELDS = {"p", "type"}
PAIR_COMMIT_MS = 10 * 60 * 1000
CLOCK_SKEW_MS = 5 * 60 * 1000
DAY_MS = 24 * 60 * 60 * 1000
EVENT_RETENTION_MS = 7 * DAY_MS
CAPABILITY_NAMES = {"device_status", "selected_notifications_readonly", "dial_request",
                    "incoming_call_state", "incoming_call_number", "answer_call", "end_call",
                    "transport.bluetooth_rfcomm", "personal_notes_sync", "personal_tasks_sync",
                    "personal_deletions_sync"}
GRANT_NAMES = {"device_status", "selected_notifications_readonly", "dial_request",
               "incoming_call_state", "incoming_call_number", "answer_call", "end_call",
                "personal_notes_sync", "personal_tasks_sync", "personal_deletions_sync"}
LEGACY_CAPABILITY_NAMES = CAPABILITY_NAMES | {"sms_send", "sms_received", "call_control"}
LEGACY_GRANT_NAMES = GRANT_NAMES | {"sms_send", "sms_received", "call_control"}
CAPABILITY_REASONS = {"available", "not_implemented", "no_hardware", "disabled",
                      "permission_missing", "os_restricted"}
ACK_ERRORS = phone_ack_contract.ERRORS
RETRY_MS = (1000, 2000, 5000, 10000, 30000, 60000)
OUTBOX_PRIORITY_KINDS = ("capabilities.update", "grants.update", "personal_sync.settings",
                         "personal_sync.note_settings", "personal_sync.desktop_features",
                         "personal_sync.custom_settings")
BLUETOOTH_FALLBACK_SECONDS = 15
BLUETOOTH_RETRY_SECONDS = 60
PERSONAL_COMMIT_SECONDS = 30
PERSONAL_ATTACHMENT_KINDS = {"personal_sync.attachment_request", "personal_sync.attachment_chunk",
                             "personal_sync.attachment_result"}
PERSONAL_DATA_KINDS = {"personal_sync.request", "personal_sync.batch", "personal_sync.report"} | PERSONAL_ATTACHMENT_KINDS
PERSONAL_DELETION_KINDS = {"personal_sync.deletion_proposals", "personal_sync.deletion_decision"}
PERSONAL_DATA_KINDS |= PERSONAL_DELETION_KINDS
BLUETOOTH_ADDRESS = re.compile(r"^[0-9A-F]{2}(?::[0-9A-F]{2}){5}$")


def now_ms():
    return int(time.time() * 1000)


def desktop_capabilities(revision=1, bluetooth_available=False,
                         bluetooth_reason="not_implemented"):
    items = {}
    for name in sorted(CAPABILITY_NAMES):
        available = name in {"device_status", "dial_request", "incoming_call_state",
                             "incoming_call_number", "answer_call", "end_call",
                              "personal_notes_sync", "personal_tasks_sync"} or (
            name == "personal_deletions_sync" or
            name == "transport.bluetooth_rfcomm" and bluetooth_available)
        items[name] = {"available": available,
                       "reason": "available" if available else (
                           bluetooth_reason if name == "transport.bluetooth_rfcomm"
                           else "not_implemented"),
                          "versions": [1, 2, 3, 4, 6, 7, 9, 10, 13, 14] if name == "personal_tasks_sync" else
                                        [1, 2, 3, 4, 5, 7, 8, 12, 17, 19, 20] if name == "device_status" else
                                       [1, 2, 3, 5, 9, 10, 14] if name == "personal_notes_sync" else
                                     [2] if name == "incoming_call_state" else [1]}
    if optional_phone.available('photo_sync'):
        native=importlib.import_module('magnolie_file_desktop_connection')
        if native.NativeDesktopFileConnection._data_handlers_ready:
            items['device_status']['versions'].append(21)
            if optional_phone.private_pc_video() and native.NativeDesktopFileConnection._video_data_handlers_ready:
                items['device_status']['versions'].append(22)
    return {"revision": revision, "items": items}


def native_file_pairing_epoch(transcript):
    """Local code-confirmed relationship identity, never file consent.

    Called by the actual pairing path only, not peer loading or migration.
    Fresh pairing material prevents old file-policy reuse for the same ID/key.
    """
    if type(transcript) is not bytes or len(transcript) != 32:
        raise ValueError("invalid native file pairing transcript")
    return hashlib.sha256(b"magnolie-native-file-pairing-v1\0" + canonical(b64(transcript))).hexdigest()


def current_native_file_pairing_epoch(peer):
    if type(peer) is not dict or peer.get("state") != "paired":
        return None
    personal = peer.get("personal_sync")
    epoch = peer.get("file_pairing_epoch")
    if (type(personal) is not dict or personal.get("own_device") is not True
            or personal.get("remote_own_device") is not True or type(epoch) is not str
            or re.fullmatch(r"[0-9a-f]{64}", epoch) is None):
        return None
    return epoch


def desktop_grants(revision=1):
    return {"revision": revision,
            "grants": {name: name in {"device_status", "dial_request"}
                       for name in sorted(GRANT_NAMES)}}


def canonical(value):
    """Canonical JSON subset used by phone protocol version 1."""
    def check(item):
        if item is None or isinstance(item, (str, bool)):
            return
        if isinstance(item, int) and not isinstance(item, bool) and -(2**63) <= item < 2**63:
            return
        if isinstance(item, list):
            for child in item:
                check(child)
            return
        if isinstance(item, dict) and all(isinstance(key, str) for key in item):
            for child in item.values():
                check(child)
            return
        raise ValueError("unsupported canonical JSON value")
    check(value)
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def personal_sync_grants_needed(kind, body):
    if kind in PERSONAL_DELETION_KINDS:
        return {"personal_deletions_sync"}
    if kind in {"personal_sync.attachment_request", "personal_sync.attachment_chunk",
                "personal_sync.attachment_result"}:
        return {"personal_notes_sync"}
    if kind == "personal_sync.batch":
        modules = {record.get("kind") for record in body.get("records", [])}
    elif kind == "personal_sync.request":
        modules = set(body.get("modules", []))
    else:
        counts = [body.get(name, {}) for name in ("sent", "received")]
        modules = set()
        if any(count.get("notes", 0) or count.get("notebooks", 0) for count in counts):
            modules.add("notes")
        if any(count.get("tasks", 0) for count in counts):
            modules.add("tasks")
    return {"personal_notes_sync" if item in {"note", "notebook", "notes"}
            else "personal_tasks_sync" for item in modules}


def negotiated_personal_notes_format(peer):
    versions = (((peer or {}).get("capabilities") or {}).get("items") or {}).get(
        "personal_notes_sync", {}).get("versions", [])
    return max((version for version in versions if version in (1, 2, 3, 14)), default=1)


class _AttachmentManifestConflict(ValueError):
    pass


def _check_attachment_manifest(records, descriptors):
    for record in records:
        if record["kind"] != "note":
            continue
        for item in record["value"].get("attachments", []):
            digest = item["sha256"]
            previous = descriptors.get(digest)
            if previous is not None and (previous["size"], previous["mime"]) != (item["size"], item["mime"]):
                raise _AttachmentManifestConflict("conflicting attachment manifest")
            descriptors[digest] = item


def supports_personal_format(peer, capability, format):
    versions = (((peer or {}).get("capabilities") or {}).get("items") or {}).get(
        capability, {}).get("versions", [])
    return format in versions


def strict_json(raw):
    duplicates = []
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                duplicates.append(key)
            result[key] = value
        return result
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs,
                       parse_float=lambda _value: (_ for _ in ()).throw(
                           ValueError("fractions are forbidden")),
                       parse_constant=lambda _value: (_ for _ in ()).throw(
                           ValueError("non-finite number")))
    if duplicates or not isinstance(value, dict):
        raise ValueError("invalid JSON object")
    canonical(value)
    return value


def b64(data):
    return base64.b64encode(data).decode("ascii")


def unb64(value, length):
    if not isinstance(value, str):
        raise ValueError("invalid base64")
    data = base64.b64decode(value, validate=True)
    if len(data) != length or b64(data) != value:
        raise ValueError("invalid base64")
    return data


def valid_uuid(value, version=None):
    if type(value) is not str:
        return False
    try:
        parsed = uuid.UUID(value)
        return str(parsed) == value and (version is None or parsed.version == version)
    except (AttributeError, ValueError):
        return False


def hkdf(ikm, salt, info, length):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    return HKDF(hashes.SHA256(), length, salt, info).derive(ikm)


def fingerprint(public):
    digest = hashlib.sha256(b"magnolie-phone-fingerprint-v1\0" + public).hexdigest()
    text = digest[:16].upper()
    return "-".join(text[index:index + 4] for index in range(0, 16, 4))


def pairing_material(pair_init, pair_response, own_ephemeral, own_static):
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey
    transcript = hashlib.sha256(canonical(pair_init) + canonical(pair_response)).digest()
    ephemeral = own_ephemeral.exchange(X25519PublicKey.from_public_bytes(
        unb64(pair_init["ephemeral_public"], 32)))
    shared = own_static.exchange(X25519PublicKey.from_public_bytes(
        unb64(pair_init["static_public"], 32)))
    if ephemeral == b"\0" * 32 or shared == b"\0" * 32:
        raise ValueError("invalid X25519 peer key")
    key = hkdf(ephemeral + shared,
               hashlib.sha256(b"magnolie-phone-pair-v1/salt\0" + transcript).digest(),
               b"magnolie-phone-pair-v1/key\0" + transcript, 32)
    code_hash = hmac.new(key, b"magnolie-phone-pair-v1/code\0" + transcript,
                         hashlib.sha256).digest()
    code = int.from_bytes(code_hash[:4], "big") % 1000000
    return transcript, key, "%03d %03d" % (code // 1000, code % 1000)


def proof(key, label, side, transcript):
    return hmac.new(key, label + side.encode("utf-8") + transcript,
                    hashlib.sha256).digest()


def _atomic(path, data, mode=0o600):
    folder = os.path.dirname(path)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    os.chmod(folder, 0o700)
    descriptor, temporary = tempfile.mkstemp(prefix=".phone-", dir=folder)
    try:
        os.fchmod(descriptor, mode)
        with os.fdopen(descriptor, "wb") as target:
            descriptor = -1
            target.write(data)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, path)
        os.chmod(path, mode)
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        try:
            os.unlink(temporary)
        except OSError:
            pass


def _personal_success_record(value):
    if (type(value) is not dict or set(value) != {"format", "run_id", "peer_fingerprint", "trigger", "finished_ms"}
            or type(value["format"]) is not int or value["format"] != 1 or not valid_uuid(value["run_id"], 4)
            or type(value["peer_fingerprint"]) is not str or re.fullmatch("[0-9a-f]{64}", value["peer_fingerprint"]) is None
            or type(value["trigger"]) is not str or value["trigger"] not in ("manual", "auto_wifi", "auto_connection")
            or type(value["finished_ms"]) is not int or not 0 < value["finished_ms"] <= 253402300799999):
        raise ValueError("invalid_personal_success_record")
    return dict(value)


class PhoneStore:
    """Phone-only identity, peer blob and SQLite queue."""

    def __init__(self, root, display_name):
        from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
        from cryptography.hazmat.primitives.serialization import (Encoding, NoEncryption,
                                                                  PrivateFormat, PublicFormat)
        self.root = root
        os.makedirs(root, mode=0o700, exist_ok=True)
        os.chmod(root, 0o700)
        self.identity_path = os.path.join(root, "identity.json")
        self.private_path = os.path.join(root, "identity.key")
        self.storage_path = os.path.join(root, "storage.key")
        self.peers_path = os.path.join(root, "peers.json")
        self.database_path = os.path.join(root, "phone.db")
        self.settings_path = os.path.join(root, "settings.json")
        if os.path.exists(self.storage_path):
            self.storage_key = self._read_exact(self.storage_path, 32)
        else:
            self.storage_key = os.urandom(32)
            _atomic(self.storage_path, self.storage_key)
        if os.path.exists(self.identity_path):
            with open(self.identity_path, "r", encoding="utf-8") as source:
                self.identity = json.load(source)
            expected = {"storage_version", "device_id", "role", "display_name",
                        "static_public"}
            if (set(self.identity) != expected or self.identity["storage_version"] != 1
                    or self.identity["role"] != "desktop"
                    or not valid_uuid(self.identity["device_id"])
                    or len(self.identity["display_name"]) not in range(1, 61)):
                raise RuntimeError("Telefonidentitaet ist beschaedigt.")
            public = unb64(self.identity["static_public"], 32)
            private_raw = self._decrypt_file(self.private_path, "identity", "private")
            self.private = X25519PrivateKey.from_private_bytes(private_raw)
            own_public = self.private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
            if not hmac.compare_digest(public, own_public):
                raise RuntimeError("Telefonidentitaet ist beschaedigt.")
            aktueller_name = display_name[:60] or "Magnolie"
            if self.identity["display_name"] != aktueller_name:
                self.identity["display_name"] = aktueller_name
                _atomic(self.identity_path, json.dumps(self.identity, ensure_ascii=False,
                        indent=1).encode("utf-8"))
        else:
            self.private = X25519PrivateKey.generate()
            private_raw = self.private.private_bytes(Encoding.Raw, PrivateFormat.Raw,
                                                     NoEncryption())
            public = self.private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
            self.identity = {"storage_version": 1, "device_id": str(uuid.uuid4()),
                             "role": "desktop", "display_name": display_name[:60] or "Magnolie",
                             "static_public": b64(public)}
            _atomic(self.identity_path, json.dumps(self.identity, ensure_ascii=False,
                    indent=1).encode("utf-8"))
            self._encrypt_file(self.private_path, private_raw, "identity", "private")
        self.peers = self._load_peers()
        self._database()
        self.cleanup()

    @staticmethod
    def _read_exact(path, length):
        with open(path, "rb") as source:
            data = source.read(length + 1)
        if len(data) != length:
            raise RuntimeError("Telefon-Speicherschluessel ist beschaedigt.")
        return data

    def _encrypt(self, data, object_type, primary):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        nonce = os.urandom(12)
        aad = b"magnolie-phone-storage-v1\0" + object_type.encode() + primary.encode()
        return nonce + AESGCM(self.storage_key).encrypt(nonce, data, aad)

    def _decrypt(self, data, object_type, primary):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        if len(data) < 29:
            raise RuntimeError("Telefonablage ist beschaedigt.")
        aad = b"magnolie-phone-storage-v1\0" + object_type.encode() + primary.encode()
        return AESGCM(self.storage_key).decrypt(data[:12], data[12:], aad)

    def _encrypt_file(self, path, data, object_type, primary):
        _atomic(path, self._encrypt(data, object_type, primary))

    def _decrypt_file(self, path, object_type, primary):
        with open(path, "rb") as source:
            return self._decrypt(source.read(), object_type, primary)

    def _load_peers(self):
        if not os.path.exists(self.peers_path):
            return []
        raw = self._decrypt_file(self.peers_path, "peers", "all")
        peers = strict_json(raw)
        if set(peers) != {"storage_version", "items"} or peers["storage_version"] != 1:
            raise RuntimeError("Telefon-Gegenstellenliste ist beschaedigt.")
        if not isinstance(peers["items"], list) or len(peers["items"]) > 8:
            raise RuntimeError("Telefon-Gegenstellenliste ist beschaedigt.")
        now = now_ms()
        result = []
        migrated = False
        for peer in peers["items"]:
            grants = peer.get("grants", {})
            if isinstance(grants, dict) and "revision" not in grants:
                if not set(grants) <= LEGACY_GRANT_NAMES or "device_status" not in grants:
                    raise RuntimeError("Telefon-Gegenstellenliste ist beschaedigt.")
                grants = {"revision": 1, "grants": grants}
                peer["grants"] = grants
                migrated = True
            migrated |= self._migrate_grants(grants, False)
            if "bluetooth" not in peer:
                peer["bluetooth"] = {"enabled": False, "address": ""}
                migrated = True
            if "local_grants" not in peer:
                peer["local_grants"] = desktop_grants()
                migrated = True
            else:
                migrated |= self._migrate_grants(peer["local_grants"], True)
            if "personal_sync" not in peer:
                peer["personal_sync"] = {"own_device": peer.get("state") == "paired", "remote_own_device": peer.get("state") == "paired",
                                         "auto_wifi": True,
                                         "last_report": {}}
                migrated = True
            if peer.get("state") == "paired":
                personal = peer["personal_sync"]
                if personal.get("own_device") is not True or personal.get("remote_own_device") is not True:
                    personal["own_device"] = personal["remote_own_device"] = True
                    migrated = True
            capabilities = peer.get("capabilities", {})
            if capabilities:
                items = capabilities.get("items")
                if not isinstance(items, dict):
                    raise RuntimeError("Telefon-Gegenstellenliste ist beschaedigt.")
                for name in LEGACY_CAPABILITY_NAMES - CAPABILITY_NAMES:
                    if items.pop(name, None) is not None:
                        migrated = True
                for name in CAPABILITY_NAMES - set(items):
                    items[name] = {"available": False, "reason": "not_implemented",
                                   "versions": [1]}
                    migrated = True
                if items["incoming_call_state"].get("versions") != [2]:
                    items["incoming_call_state"]["versions"] = [2]
                    migrated = True
            self._validate_peer(peer)
            if peer["state"] != "pair_commit_pending" or peer["pending_expires_ms"] > now:
                result.append(peer)
        if migrated or len(result) != len(peers["items"]):
            self.peers = result
            self.save_peers()
        return result

    @staticmethod
    def _migrate_grants(container, local):
        if (not isinstance(container, dict) or set(container) != {"revision", "grants"}
                or not isinstance(container["grants"], dict)
                or not set(container["grants"]) <= LEGACY_GRANT_NAMES):
            raise RuntimeError("Telefon-Gegenstellenliste ist beschaedigt.")
        grants = container["grants"]
        changed = False
        for name in LEGACY_GRANT_NAMES - GRANT_NAMES:
            if name in grants:
                grants.pop(name)
                changed = True
        defaults = {"device_status": True, "selected_notifications_readonly": False,
                    "dial_request": local, "incoming_call_state": False,
                    "incoming_call_number": False, "answer_call": False,
                    "end_call": False, "personal_notes_sync": False,
                    "personal_tasks_sync": False, "personal_deletions_sync": False}
        for name, value in defaults.items():
            if name not in grants:
                grants[name] = value
                changed = True
        return changed

    @staticmethod
    def _validate_peer(peer):
        common = {"device_id", "display_name", "static_public", "state", "grants",
                  "local_grants", "capabilities", "last_contact_ms", "bluetooth",
                  "personal_sync"}
        if isinstance(peer, dict) and "file_pairing_epoch" in peer:
            common.add("file_pairing_epoch")
            if (type(peer["file_pairing_epoch"]) is not str
                    or re.fullmatch(r"[0-9a-f]{64}", peer["file_pairing_epoch"]) is None):
                raise RuntimeError("Invalid native file pairing epoch.")
        if isinstance(peer, dict) and "call_audio" in peer:
            common.add("call_audio")
            if (not isinstance(peer["call_audio"], dict)
                    or "prefer_pc" not in peer["call_audio"]
                    or set(peer["call_audio"]) - {"prefer_pc", "address", "echo_cancel"}
                    or not isinstance(peer["call_audio"]["prefer_pc"], bool)
                    or "echo_cancel" in peer["call_audio"] and not isinstance(peer["call_audio"]["echo_cancel"], bool)
                    or "address" in peer["call_audio"] and (
                        not isinstance(peer["call_audio"]["address"], str)
                        or not BLUETOOTH_ADDRESS.fullmatch(peer["call_audio"]["address"]))):
                raise RuntimeError("Telefon-Gegenstellenliste ist beschaedigt.")
        if isinstance(peer, dict) and "custom_sync" in peer:
            common.add("custom_sync")
            custom = peer["custom_sync"]
            if not isinstance(custom, dict) or not set(custom) <= {"local", "remote"}:
                raise RuntimeError("Telefon-Gegenstellenliste ist beschaedigt.")
            for settings in custom.values():
                validate_custom_body("personal_sync.custom_settings", settings)
        if isinstance(peer, dict) and "note_sync" in peer:
            common.add("note_sync")
            settings = peer["note_sync"]
            if not isinstance(settings, dict) or not set(settings) <= {"local", "remote"}:
                raise RuntimeError("Telefon-Gegenstellenliste ist beschaedigt.")
            for policy in settings.values():
                personal_sync_contract.validate_note_settings(policy)
        if isinstance(peer, dict) and "time_sync" in peer:
            common.add("time_sync")
            settings = peer["time_sync"]
            if not isinstance(settings, dict) or not set(settings) <= {"local", "remote"}:
                raise RuntimeError("Invalid time synchronization settings.")
            for policy in settings.values():
                time_sync_contract.validate_settings(policy)
        pending = {"pending_transcript", "pending_phone_finish_proof",
                   "pending_desktop_finish_proof", "pending_expires_ms"}
        if (not isinstance(peer, dict) or peer.get("state") not in {
                "paired", "pair_commit_pending"}
                or set(peer) != common | (pending if peer.get("state") ==
                                          "pair_commit_pending" else set())
                or not valid_uuid(peer.get("device_id"))
                or not valid_text(peer.get("display_name"), 1, 60)
                or isinstance(peer.get("last_contact_ms"), bool)
                or not isinstance(peer.get("last_contact_ms"), int)):
            raise RuntimeError("Telefon-Gegenstellenliste ist beschaedigt.")
        bluetooth = peer.get("bluetooth")
        if (not isinstance(bluetooth, dict) or set(bluetooth) != {"enabled", "address"}
                or not isinstance(bluetooth["enabled"], bool)
                or (bluetooth["address"] and not BLUETOOTH_ADDRESS.fullmatch(
                    bluetooth["address"]))
                or bluetooth["enabled"] != bool(bluetooth["address"])):
            raise RuntimeError("Telefon-Gegenstellenliste ist beschaedigt.")
        personal = peer.get("personal_sync")
        if (not isinstance(personal, dict) or not {"own_device", "remote_own_device", "auto_wifi", "last_report"}<=set(personal)
                or not set(personal)<={"own_device", "remote_own_device", "auto_wifi", "last_report", "last_success"}
                or not isinstance(personal["own_device"], bool)
                or not isinstance(personal["remote_own_device"], bool)
                or not isinstance(personal["auto_wifi"], bool)
                or not isinstance(personal["last_report"], dict)):
            raise RuntimeError("Telefon-Gegenstellenliste ist beschaedigt.")
        unb64(peer["static_public"], 32)
        validate_grants(peer["grants"])
        validate_grants(peer["local_grants"])
        if peer["capabilities"]:
            try:
                validate_capabilities(peer["capabilities"])
            except ValueError as error:
                raise RuntimeError("Telefon-Gegenstellenliste ist beschaedigt.") from error
        if peer["state"] == "pair_commit_pending":
            unb64(peer["pending_transcript"], 32)
            unb64(peer["pending_phone_finish_proof"], 32)
            unb64(peer["pending_desktop_finish_proof"], 32)
            if (isinstance(peer["pending_expires_ms"], bool)
                    or not isinstance(peer["pending_expires_ms"], int)):
                raise RuntimeError("Telefon-Gegenstellenliste ist beschaedigt.")

    def save_peers(self):
        for peer in self.peers:
            personal = peer.get("personal_sync")
            if peer.get("state") == "paired" and isinstance(personal, dict):
                personal["own_device"] = personal["remote_own_device"] = True
        raw = canonical({"storage_version": 1, "items": self.peers})
        self._encrypt_file(self.peers_path, raw, "peers", "all")

    def note_settings(self, peer_id):
        if peer_id in getattr(self, "note_policy_failed", set()):
            raise RuntimeError("Note direction could not be saved.")
        peer = self.sole_peer(peer_id)
        if not peer or peer.get("state") != "paired":
            raise RuntimeError("Das Telefon ist nicht gekoppelt.")
        return json.loads(json.dumps(peer.get("note_sync", {})))

    def desktop_features(self):
        with sqlite3.connect(self.database_path) as db:
            row = db.execute("SELECT value FROM meta WHERE key='desktop_features:local'").fetchone()
        if not row:
            return {}
        value = strict_json(self._decrypt(row[0], "desktop_features", "local"))
        return personal_sync_contract.validate_desktop_features(value)

    def time_settings(self, peer_id, allow_failed=False):
        if not allow_failed and peer_id in getattr(self, "time_policy_failed", set()):
            raise RuntimeError("Time synchronization settings could not be saved.")
        peer = self.sole_peer(peer_id)
        if not peer or peer.get("state") != "paired":
            raise RuntimeError("Das Telefon ist nicht gekoppelt.")
        return json.loads(json.dumps(peer.get("time_sync", {})))

    def set_time_settings(self, peer_id, policy, remote=False):
        """Peer-bound encrypted policy; a changed epoch invalidates queued work."""
        peer = self.sole_peer(peer_id)
        if not peer or peer.get("state") != "paired":
            raise RuntimeError("Das Telefon ist nicht gekoppelt.")
        previous = peer.get("time_sync")
        settings = dict(previous or {})
        side = "remote" if remote else "local"
        settings[side] = time_sync_contract.accept_settings(settings.get(side), policy)
        peer["time_sync"] = json.loads(json.dumps(settings))
        try:
            self.save_peers()
            if settings != previous or not policy["enabled"]:
                self.purge_time(peer_id)
        except Exception:
            if previous is None:
                peer.pop("time_sync", None)
            else:
                peer["time_sync"] = previous
            self.time_policy_failed = getattr(self, "time_policy_failed", set()) | {peer_id}
            raise
        self.time_policy_failed = getattr(self, "time_policy_failed", set()) - {peer_id}

    def purge_time(self, peer_id):
        with sqlite3.connect(self.database_path) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM time_batch WHERE peer_id=?", (peer_id,))
            db.execute("DELETE FROM inbox WHERE peer_id=? AND kind=? AND state='staged'",
                       (peer_id, time_sync_contract.BATCH))
            db.execute("DELETE FROM outbox WHERE peer_id=? AND kind IN (?,?)",
                       (peer_id, time_sync_contract.REQUEST, time_sync_contract.BATCH))

    def time_records_export_allowed(self, peer):
        shared = self.shared_settings(peer["device_id"], peer["static_public"])
        return shared is None or shared_sync_contract.effective(shared)["time_mode"] == "two_way"

    def _discard_time_entry_batches(self, db, peer_id):
        rows = db.execute("SELECT message_id,payload FROM outbox WHERE peer_id=? AND kind=?",
                          (peer_id, time_sync_contract.BATCH)).fetchall()
        discarded = [(peer_id, message_id) for message_id, payload in rows
                     if strict_json(self._decrypt(payload, "outbox", message_id))["body"].get("entries")]
        db.executemany("DELETE FROM outbox WHERE peer_id=? AND message_id=?", discarded)

    def time_batch_turn(self, peer_id, message_id=None, *, discard_entries=False):
        """One unacknowledged desktop batch keeps calendar projections ordered."""
        with sqlite3.connect(self.database_path) as db:
            if discard_entries:
                # An older shipment may predate native enforcement. It must
                # not block the ordered calendar stream or a phone import.
                db.execute("BEGIN IMMEDIATE")
                self._discard_time_entry_batches(db, peer_id)
            row = db.execute("SELECT message_id FROM outbox WHERE peer_id=? AND kind=? AND expires_ms>? ORDER BY created_ms,rowid LIMIT 1",
                             (peer_id, time_sync_contract.BATCH, now_ms())).fetchone()
        return row is None if message_id is None else row is not None and row[0] == message_id

    def supersede_wifi_time(self, peer_id):
        with sqlite3.connect(self.database_path) as db:
            db.execute("DELETE FROM outbox WHERE peer_id=? AND transport_policy='wifi_only' AND kind IN (?,?)",
                       (peer_id, time_sync_contract.BATCH, time_sync_contract.REQUEST))

    def stage_time_batch(self, peer_id, message):
        """No receipt is accepted until the document-save callback commits this token."""
        peer = self.sole_peer(peer_id)
        self.time_settings(peer_id)  # Failed policy persistence blocks new work.
        if (set(message) != {"type", "v", "message_id", "kind", "created_ms", "expires_ms", "body"}
                or message["type"] != "message" or type(message["v"]) is not int or message["v"] != 1
                or message["kind"] != time_sync_contract.BATCH or not valid_uuid(message["message_id"], 4)
                or not valid_timestamp(message["created_ms"]) or not valid_timestamp(message["expires_ms"])
                or not 0 < message["expires_ms"] - message["created_ms"] <= DAY_MS
                or message["created_ms"] > now_ms() + CLOCK_SKEW_MS or message["expires_ms"] <= now_ms()):
            raise ValueError("invalid time batch envelope")
        time_sync_contract.validate(time_sync_contract.BATCH, message["body"], False)
        message_id = message["message_id"]
        primary = peer_id + ":" + message_id
        value = {"message": message, "owner": peer["static_public"], "token": b64(os.urandom(32))}
        with sqlite3.connect(self.database_path) as db:
            db.execute("BEGIN IMMEDIATE")
            seen = db.execute("SELECT payload,state FROM inbox WHERE peer_id=? AND message_id=?",
                              (peer_id, message_id)).fetchone()
            if seen and strict_json(self._decrypt(seen[0], "inbox", message_id)) != message:
                raise ValueError("conflicting time batch identity")
            if seen and seen[1] == "accepted":
                raise RuntimeError("Time batch already committed.")
            old = db.execute("SELECT payload FROM time_batch WHERE peer_id=? AND message_id=?",
                             (peer_id, message_id)).fetchone()
            if old:
                value = strict_json(self._decrypt(old[0], "time_batch", primary))
                if value["message"] != message or value["owner"] != peer["static_public"]:
                    raise ValueError("conflicting time batch identity")
            else:
                if db.execute("SELECT COUNT(*) FROM time_batch WHERE peer_id=?", (peer_id,)).fetchone()[0] >= 128:
                    raise RuntimeError("Too many uncommitted time batches.")
                db.execute("INSERT INTO time_batch VALUES(?,?,?,?)", (peer_id, message_id, message["expires_ms"],
                    self._encrypt(canonical(value), "time_batch", primary)))
                db.execute("INSERT OR IGNORE INTO inbox VALUES(?,?,?,?,?,?,?)", (message_id, peer_id,
                    message["kind"], now_ms(), message["expires_ms"], self._encrypt(canonical(message), "inbox", message_id), "staged"))
        return {"device_id": peer_id, "body": json.loads(json.dumps(message["body"])),
                "pending_message_id": message_id, "commit_token": value["token"]}

    def commit_time_batch(self, peer_id, message_id, token, authorize):
        """Caller holds the session lock and rechecks live authorization before ACK."""
        peer = self.sole_peer(peer_id)
        policies = self.time_settings(peer_id)
        with sqlite3.connect(self.database_path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload,expires_ms FROM time_batch WHERE peer_id=? AND message_id=?",
                             (peer_id, message_id)).fetchone()
            if not row or row[1] <= now_ms():
                return False
            value = strict_json(self._decrypt(row[0], "time_batch", peer_id + ":" + message_id))
            message = value["message"]
            personal = peer.get("personal_sync", {})
            policy_current = (personal.get("own_device") is True and personal.get("remote_own_device") is True and
                all(policies.get(side, {}).get("enabled") is True and
                    all(message["body"].get(direction + "_" + key) == policies[side][key] for key in ("epoch", "revision"))
                    for side, direction in (("local", "receiver"), ("remote", "sender"))))
            if (not isinstance(token, str) or not hmac.compare_digest(value["token"], token)
                    or value["owner"] != peer["static_public"] or message["message_id"] != message_id
                    or message["expires_ms"] <= now_ms() or not policy_current or not authorize(message)):
                return False
            db.execute("UPDATE inbox SET state='accepted' WHERE peer_id=? AND message_id=?", (peer_id, message_id))
            db.execute("INSERT OR REPLACE INTO dedupe VALUES(?,?,?,?,?)", (message_id, peer_id, "accepted", "none", now_ms()))
            db.execute("DELETE FROM time_batch WHERE peer_id=? AND message_id=?", (peer_id, message_id))
        return True

    def set_desktop_features(self, custom_tab, tree):
        if type(custom_tab) is not bool or type(tree) is not bool:
            raise ValueError("invalid desktop features")
        previous = self.desktop_features()
        if previous and previous["custom_tab"] == custom_tab and previous["tree"] == tree:
            return previous
        value = personal_sync_contract.validate_desktop_features({"format": 6,
            "revision": self.next_revision("desktop_features"), "custom_tab": custom_tab, "tree": tree})
        with sqlite3.connect(self.database_path) as db:
            db.execute("INSERT OR REPLACE INTO meta VALUES('desktop_features:local',?)",
                (self._encrypt(canonical(value), "desktop_features", "local"),))
        return value

    def set_note_settings(self, peer_id, policy, remote=False):
        """Persist peer-bound consent before a settings ACK; caller holds service lock."""
        peer = self.sole_peer(peer_id)
        if not peer or peer.get("state") != "paired":
            raise RuntimeError("Das Telefon ist nicht gekoppelt.")
        previous = peer.get("note_sync")
        settings = dict(previous or {})
        side = "remote" if remote else "local"
        settings[side] = personal_sync_contract.accept_note_settings(settings.get(side), policy)
        peer["note_sync"] = settings
        try:
            self.save_peers()
        except Exception:
            if previous is None:
                peer.pop("note_sync", None)
            else:
                peer["note_sync"] = previous
            self.note_policy_failed = getattr(self, "note_policy_failed", set()) | {peer_id}
            raise
        self.note_policy_failed = getattr(self, "note_policy_failed", set()) - {peer_id}

    def remember_personal_proposal_kinds(self, peer_id, body, outgoing):
        validate_personal_sync_body("personal_sync.deletion_proposals", body)
        with sqlite3.connect(self.database_path) as db:
            db.execute("BEGIN IMMEDIATE")
            self._remember_personal_proposal_kinds(db, peer_id, body, outgoing, now_ms())

    def _remember_personal_proposal_kinds(self, db, peer_id, body, outgoing, now):
        """Caller owns the single proposal-proof/outbox transaction."""
        for proposal in body["proposals"]:
            key = "personal_proposal_kind:%s:%s:%s" % (peer_id, "out" if outgoing else "in", proposal["proposal_id"])
            target = {name: copy.deepcopy(proposal[name]) for name in ("proposal_id", "kind", "id", "parent_id", "prior_hash")}
            value = {"kind": proposal["kind"], "clock": proposal["clock"], "expires_ms": now + 30 * DAY_MS,
                     "target": target}
            previous = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
            if previous:
                saved = strict_json(self._decrypt(previous[0], "personal_proposal_kind", key))
                if (any(saved.get(field) != value[field] for field in ("kind", "clock")) or
                        "target" in saved and saved["target"] != target):
                    raise ValueError("conflicting personal proposal identity")
                value["expires_ms"] = saved.get("expires_ms", value["expires_ms"])
            elif db.execute("SELECT COUNT(*) FROM meta WHERE key LIKE 'personal_proposal_kind:%'").fetchone()[0] >= 10000:
                raise RuntimeError("queue_full")
            db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key,
                self._encrypt(canonical(value), "personal_proposal_kind", key)))

    def personal_decision_kinds(self, peer_id, body, outgoing):
        proofs = self._personal_decision_proofs(peer_id, body, outgoing)
        return None if proofs is None else [proof["kind"] for proof in proofs]

    def personal_decision_targets(self, peer_id, body, outgoing):
        """Native identity proof only; current source/grants remain caller gates.

        Old kind-only rows cannot authorize a membership transition. A fresh
        admitted proposal must have captured its exact target and prior hash.
        """
        validate_personal_sync_body("personal_sync.deletion_decision", body)
        proofs = self._personal_decision_proofs(peer_id, body, outgoing)
        if proofs is None:
            return None
        result = []
        for decision, proof in zip(body["decisions"], proofs):
            target = proof.get("target")
            if (not isinstance(target, dict) or set(target) != {"proposal_id", "kind", "id", "parent_id", "prior_hash"} or
                    target["proposal_id"] != decision["proposal_id"] or target["kind"] != proof["kind"]):
                return None
            proposal = dict(target, clock=proof["clock"], deleted_ms=0, label="")
            try:
                validate_personal_sync_body("personal_sync.deletion_proposals", {"format":1, "run_id":body["run_id"],
                    "proposal_batch_id":body["decision_id"], "sequence":0, "last":True, "proposals":[proposal]})
            except ValueError:
                return None
            result.append(copy.deepcopy(dict(target, clock=proof["clock"])))
        return result

    def _personal_decision_proofs(self, peer_id, body, outgoing):
        decisions = body.get("decisions")
        if not isinstance(decisions, list):
            return None
        result = []
        with sqlite3.connect(self.database_path) as db:
            for decision in decisions:
                if not isinstance(decision, dict):
                    return None
                key = "personal_proposal_kind:%s:%s:%s" % (peer_id, "in" if outgoing else "out", decision.get("proposal_id", ""))
                row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
                if not row:
                    return None
                value = strict_json(self._decrypt(row[0], "personal_proposal_kind", key))
                if value["clock"] != decision.get("expected_clock") or value.get("expires_ms", 0) <= now_ms():
                    return None
                result.append(value)
        return result

    def set_bluetooth(self, peer_id, enabled, address=""):
        peer = self.peer(peer_id)
        if not peer or peer.get("state") != "paired":
            raise RuntimeError("Das Telefon ist nicht gekoppelt.")
        normalized = str(address or "").strip().upper()
        if enabled and not BLUETOOTH_ADDRESS.fullmatch(normalized):
            raise ValueError("invalid Bluetooth address")
        peer["bluetooth"] = {"enabled": bool(enabled),
                             "address": normalized if enabled else ""}
        self.save_peers()

    def settings(self):
        try:
            with open(self.settings_path, "r", encoding="utf-8") as source:
                value = json.load(source)
            return {"enabled": value.get("enabled") is True}
        except (OSError, ValueError, AttributeError):
            return {"enabled": False}

    def save_settings(self, enabled):
        _atomic(self.settings_path, canonical({"enabled": bool(enabled)}))

    def peer(self, device_id):
        peer = next((peer for peer in self.peers if peer.get("device_id") == device_id), None)
        if peer is not None and peer.get("state") == "paired":
            personal = peer.setdefault("personal_sync", {"auto_wifi": True, "last_report": {}})
            personal["own_device"] = personal["remote_own_device"] = True
        return peer

    def binding_conflict(self):
        return len(self.peers) > 1

    def sole_peer(self, device_id=None):
        if len(self.peers) != 1:
            return None
        peer = self.peer(self.peers[0]["device_id"])
        return peer if device_id is None or peer.get("device_id") == device_id else None

    @contextlib.contextmanager
    def _open_database(self, existing=None):
        if existing is not None:
            yield existing
            return
        # sqlite3's own context commits or rolls back, but does not close.
        with contextlib.closing(sqlite3.connect(self.database_path)) as connection, connection:
            yield connection

    def _database(self):
        with self._open_database() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
              CREATE TABLE IF NOT EXISTS outbox(
                message_id TEXT PRIMARY KEY, peer_id TEXT NOT NULL, kind TEXT NOT NULL,
                created_ms INTEGER NOT NULL, expires_ms INTEGER NOT NULL, payload BLOB NOT NULL,
                attempts INTEGER NOT NULL, next_attempt_ms INTEGER NOT NULL, last_error TEXT NOT NULL,
                transport_policy TEXT NOT NULL DEFAULT 'any');
              CREATE TABLE IF NOT EXISTS inbox(
                message_id TEXT NOT NULL, peer_id TEXT NOT NULL, kind TEXT NOT NULL,
                received_ms INTEGER NOT NULL, expires_ms INTEGER NOT NULL, payload BLOB NOT NULL,
                state TEXT NOT NULL, PRIMARY KEY(peer_id,message_id));
              CREATE TABLE IF NOT EXISTS dedupe(
                message_id TEXT NOT NULL, peer_id TEXT NOT NULL, result TEXT NOT NULL,
                error TEXT NOT NULL, seen_ms INTEGER NOT NULL, PRIMARY KEY(peer_id,message_id));
              CREATE TABLE IF NOT EXISTS command_effect(client_ref TEXT PRIMARY KEY,
                state TEXT NOT NULL, first_seen_ms INTEGER NOT NULL, peer_id TEXT NOT NULL DEFAULT '',
                origin TEXT NOT NULL DEFAULT 'gui');
              CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value BLOB NOT NULL);
              CREATE TABLE IF NOT EXISTS personal_batch(
                peer_id TEXT NOT NULL,run_id TEXT NOT NULL,reply INTEGER NOT NULL,
                sequence INTEGER NOT NULL,batch_id TEXT NOT NULL UNIQUE,message_id TEXT NOT NULL UNIQUE,
                received_ms INTEGER NOT NULL,expires_ms INTEGER NOT NULL,payload BLOB NOT NULL,last INTEGER NOT NULL,
                commit_token TEXT NOT NULL,
                PRIMARY KEY(peer_id,run_id,reply,sequence));
              CREATE TABLE IF NOT EXISTS personal_domain(
                peer_id TEXT NOT NULL,message_id TEXT NOT NULL,kind TEXT NOT NULL,
                received_ms INTEGER NOT NULL,expires_ms INTEGER NOT NULL,payload BLOB NOT NULL,
                commit_token TEXT NOT NULL,PRIMARY KEY(peer_id,message_id));
              CREATE TABLE IF NOT EXISTS time_batch(
                peer_id TEXT NOT NULL,message_id TEXT NOT NULL,expires_ms INTEGER NOT NULL,
                payload BLOB NOT NULL,PRIMARY KEY(peer_id,message_id));
               CREATE TABLE IF NOT EXISTS personal_attachment_transfer(
                peer_id TEXT NOT NULL,run_id TEXT NOT NULL,reply INTEGER NOT NULL,
                records_hash TEXT NOT NULL,sha256 TEXT NOT NULL,direction TEXT NOT NULL,
                size INTEGER NOT NULL,mime TEXT NOT NULL,transport_policy TEXT NOT NULL,
                 expires_ms INTEGER NOT NULL,complete INTEGER NOT NULL DEFAULT 0,metadata BLOB,
                PRIMARY KEY(peer_id,run_id,reply,records_hash,sha256,direction));
              CREATE TABLE IF NOT EXISTS personal_attachment_chunk(
                peer_id TEXT NOT NULL,run_id TEXT NOT NULL,reply INTEGER NOT NULL,
                records_hash TEXT NOT NULL,sha256 TEXT NOT NULL,direction TEXT NOT NULL,
                chunk_index INTEGER NOT NULL,payload BLOB NOT NULL,
                PRIMARY KEY(peer_id,run_id,reply,records_hash,sha256,direction,chunk_index));
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(outbox)")}
            if "transport_policy" not in columns:
                db.execute("ALTER TABLE outbox ADD COLUMN transport_policy TEXT NOT NULL DEFAULT 'any'")
            personal_columns = {row[1] for row in db.execute("PRAGMA table_info(personal_batch)")}
            if "commit_token" not in personal_columns:
                db.execute("ALTER TABLE personal_batch ADD COLUMN commit_token TEXT NOT NULL DEFAULT ''")
            attachment_columns = {row[1] for row in db.execute("PRAGMA table_info(personal_attachment_transfer)")}
            if "metadata" not in attachment_columns:
                db.execute("ALTER TABLE personal_attachment_transfer ADD COLUMN metadata BLOB")
            command_columns = {row[1] for row in db.execute("PRAGMA table_info(command_effect)")}
            if "peer_id" not in command_columns:
                db.execute("ALTER TABLE command_effect ADD COLUMN peer_id TEXT NOT NULL DEFAULT ''")
            if "origin" not in command_columns:
                db.execute("ALTER TABLE command_effect ADD COLUMN origin TEXT NOT NULL DEFAULT 'gui'")
        os.chmod(self.database_path, 0o600)
        with sqlite3.connect(self.database_path) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sms_effect'").fetchone():
                db.execute("INSERT OR IGNORE INTO command_effect(client_ref,state,first_seen_ms) "
                           "SELECT client_ref,state,first_seen_ms FROM sms_effect")
                db.execute("DROP TABLE sms_effect")
        for suffix in ("-wal", "-shm"):
            if os.path.exists(self.database_path + suffix):
                os.chmod(self.database_path + suffix, 0o600)

    def cache_status(self, peer_id, status):
        status = without_device_identifiers(status)
        encrypted = self._encrypt(canonical({"cached_ms": now_ms(), "status": status}),
                                  "device_status", peer_id)
        with sqlite3.connect(self.database_path) as db:
            db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)",
                       ("device_status:" + peer_id, encrypted))

    def register_status_request(self, peer_id, request_id, expires_ms):
        key = "status_request:%s:%s" % (peer_id, request_id)
        encrypted = self._encrypt(canonical({"expires_ms": expires_ms}),
                                  "status_request", key)
        with sqlite3.connect(self.database_path) as db:
            db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", (key, encrypted))

    def consume_status_request(self, peer_id, request_id):
        key = "status_request:%s:%s" % (peer_id, request_id)
        with sqlite3.connect(self.database_path) as db:
            row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
            db.execute("DELETE FROM meta WHERE key=?", (key,))
        if not row:
            return False
        value = strict_json(self._decrypt(row[0], "status_request", key))
        return value["expires_ms"] + CLOCK_SKEW_MS >= now_ms()

    def status(self, peer_id):
        with sqlite3.connect(self.database_path) as db:
            row = db.execute("SELECT value FROM meta WHERE key=?",
                             ("device_status:" + peer_id,)).fetchone()
        if not row:
            return {}
        value = strict_json(self._decrypt(row[0], "device_status", peer_id))
        if set(value) == {"cached_ms", "status"}:
            cached, status = value["cached_ms"], value["status"]
        else:
            cached, status = value.get("captured_ms", 0), value
        if now_ms() - cached > DAY_MS:
            return {}
        return status

    def queue(self, peer_id, kind, body, ttl_ms, transport_policy="any", actor_run_id=None, *,
              remember_request=False, connection_authority=None, db=None):
        if kind == personal_sync_contract.CONNECTION_DATA_KIND:
            raise PermissionError("Full/import data requires the original-reader queue.")
        if remember_request and (kind != "personal_sync.request" or actor_run_id is not None):
            raise ValueError("invalid ordinary run registration")
        if is_reserved_ephemeral_phone_control({'kind': kind, 'body': body}):
            raise ValueError('ephemeral phone controls cannot enter a persistent queue')
        if kind.startswith("device_status.") and ("identifiers" in body or body.get("version") == 4):
            raise ValueError("device identifiers cannot enter a persistent queue")
        now = now_ms()
        if not isinstance(ttl_ms, int) or not 0 < ttl_ms <= 30 * DAY_MS:
            raise ValueError("invalid message lifetime")
        if transport_policy not in {"any", "wifi_only", "connection_only"}:
            raise ValueError("invalid transport policy")
        if (transport_policy == "connection_only") != (connection_authority is not None):
            raise PermissionError("Connection queue authority is required.")
        if connection_authority is not None:
            if kind not in {"personal_sync.attachment_request", "personal_sync.attachment_chunk"} or actor_run_id is not None or remember_request:
                raise PermissionError("Invalid connection attachment request.")
            validate_personal_sync_body(kind, body)
            run_id = body["run_id"]
            run = self._personal_run_record(peer_id, run_id, db=db)
            if not run or run.get("connection_authority") != connection_authority or run["expires_ms"] <= now:
                raise PermissionError("Connection attachment request does not match its stored run.")
            ttl_ms = min(ttl_ms, run["expires_ms"] - now)
            transport_policy = f"connection_only:{connection_authority}:{run_id}"
        if kind in {personal_sync_contract.NOTE_MODE_KIND, personal_sync_contract.DESKTOP_FEATURES_KIND}:
            validate_personal_sync_body(kind, body)
            if ttl_ms > DAY_MS:
                raise ValueError("invalid personal control lifetime")
        if kind == shared_sync_contract.KIND:
            shared_sync_contract.validate(body)
            if ttl_ms > DAY_MS:
                raise ValueError("invalid shared settings lifetime")
        if kind == shared_sync_contract.START_KIND:
            shared_sync_contract.validate_start(body)
            if ttl_ms > 60000:
                raise ValueError("invalid shared start lifetime")
        if personal_actor_contract.is_reserved_kind(kind):
            raise ValueError("Actor frames require an explicit semantic message and actor context")
        message = {"type": "message", "v": 1, "message_id": str(uuid.uuid4()),
                   "kind": kind, "created_ms": now, "expires_ms": now + ttl_ms,
                    "body": body}
        if actor_run_id is not None:
            message = personal_actor_contract.wire_message(message, actor_run_id)
        if kind == "personal_sync.deletion_proposals":
            validate_personal_sync_body(kind, body)
        encrypted = self._encrypt(canonical(message), "outbox", message["message_id"])
        with (sqlite3.connect(self.database_path) if db is None else contextlib.nullcontext(db)) as connection:
            if db is None and (remember_request or kind == "personal_sync.deletion_proposals" or connection_authority is not None):
                connection.execute("BEGIN IMMEDIATE")
            db = connection
            if connection_authority is not None:
                run = self._personal_run_record(peer_id, run_id, db=db)
                if not run or run.get("connection_authority") != connection_authority or now + ttl_ms > run["expires_ms"]:
                    raise PermissionError("Connection attachment request run changed before queueing.")
                existing = db.execute("SELECT message_id,payload FROM outbox WHERE peer_id=? AND kind=? AND transport_policy=?",
                                      (peer_id, kind, transport_policy)).fetchall()
                for existing_id, encrypted_existing in existing:
                    previous = strict_json(self._decrypt(encrypted_existing, "outbox", existing_id))
                    if kind == "personal_sync.attachment_request" or previous["body"] == body:
                        return previous
            if kind == "personal_sync.deletion_proposals":
                self._remember_personal_proposal_kinds(db,
                    personal_actor_contract.storage_peer(actor_run_id) if actor_run_id is not None else peer_id, body, True, now)
            if kind in {personal_sync_contract.NOTE_MODE_KIND, personal_sync_contract.DESKTOP_FEATURES_KIND, shared_sync_contract.KIND}:
                db.execute("DELETE FROM outbox WHERE peer_id=? AND kind=?", (peer_id, kind))
            size = db.execute("SELECT COALESCE(SUM(length(payload)),0) FROM outbox").fetchone()[0]
            if size + len(encrypted) > 50 * 1024 * 1024:
                raise RuntimeError("queue_full")
            if remember_request:
                self.remember_personal_run(peer_id, body, db=db)
            db.execute("INSERT INTO outbox(message_id,peer_id,kind,created_ms,expires_ms,payload,attempts,next_attempt_ms,last_error,transport_policy) VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (message["message_id"], peer_id, kind, now, now + ttl_ms,
                         encrypted, 0, now, "", transport_policy))
        return message

    def queue_actor_deletion_proposals(self, peer_id, run_id, bodies, *, expected_source, saved_book,
                                      current_source, current_saved_book):
        """Native caller holds source/owner gates; persist the whole prepared group.

        No wire/caller-supplied target list is admitted by this primitive alone.
        The native producer must supply its pinned source and actual saved book;
        both are reobserved inside this one SQL transaction before/after writes.
        """
        personal_actor_contract.start(run_id)
        if (not isinstance(peer_id, str) or not personal_sync_contract.UUID4.fullmatch(peer_id) or
                not isinstance(expected_source, str) or re.fullmatch(r'[a-f0-9]{64}', expected_source) is None or
                not callable(current_source) or not callable(current_saved_book) or
                not isinstance(saved_book, dict) or set(saved_book) != {'book_source', 'sequence', 'sha256'} or
                type(saved_book['sequence']) is not int or saved_book['sequence'] <= 0 or
                any(not isinstance(saved_book[key], str) or re.fullmatch(r'[a-f0-9]{64}', saved_book[key]) is None for key in ('book_source', 'sha256'))):
            raise ValueError('invalid_native_proposal_group_binding')
        witness = copy.deepcopy(saved_book)
        bodies = copy.deepcopy(bodies)
        if not isinstance(bodies, list) or not 1 <= len(bodies) <= 8:
            raise ValueError('invalid_native_proposal_group')
        proposal_ids, targets = [], []
        for index, body in enumerate(bodies):
            validate_personal_sync_body('personal_sync.deletion_proposals', body)
            if (body['run_id'] != run_id or body['proposal_batch_id'] != bodies[0]['proposal_batch_id'] or
                    body['sequence'] != index or body['last'] != (index == len(bodies) - 1) or
                    not 1 <= len(body['proposals']) <= 32 or index < len(bodies) - 1 and len(body['proposals']) != 32):
                raise ValueError('incomplete_native_proposal_group')
            proposal_ids.extend(value['proposal_id'] for value in body['proposals'])
            targets.extend((value['kind'], value['id'], value['parent_id']) for value in body['proposals'])
        if (proposal_ids != sorted(set(proposal_ids), key=lambda value: value.encode('utf-8')) or len(set(targets)) != len(targets)):
            raise ValueError('ambiguous_native_proposal_group')
        now = now_ms(); prepared = []
        for body in bodies:
            message = personal_actor_contract.wire_message({'type': 'message', 'v': 1, 'message_id': str(uuid.uuid4()),
                'kind': 'personal_sync.deletion_proposals', 'created_ms': now, 'expires_ms': now + DAY_MS, 'body': body}, run_id)
            prepared.append((message, self._encrypt(canonical(message), 'outbox', message['message_id']), body))
        private = personal_actor_contract.storage_peer(run_id)
        ledger_key = 'personal_actor_producer:%s:%s' % (private, run_id)
        identity = hashlib.sha256(canonical({'peer_id': peer_id, 'run_id': run_id, 'source': expected_source,
            'saved_book': witness, 'bodies': bodies})).hexdigest()
        def require_current():
            if current_source() != expected_source or current_saved_book() != witness:
                raise PermissionError('actor_producer_source_changed')
        with sqlite3.connect(self.database_path) as db:
            db.execute('BEGIN IMMEDIATE'); require_current()
            previous = db.execute('SELECT value FROM meta WHERE key=?', (ledger_key,)).fetchone()
            if previous:
                recorded = strict_json(self._decrypt(previous[0], 'personal_actor_producer', ledger_key))
                if (not isinstance(recorded, dict) or set(recorded) != {'identity', 'expires_ms', 'frames'} or
                        recorded['identity'] != identity or type(recorded['expires_ms']) is not int or recorded['expires_ms'] <= now or
                        not isinstance(recorded['frames'], list) or len(recorded['frames']) != len(bodies)):
                    raise PermissionError('actor_producer_group_identity_changed')
                for wire, body in zip(recorded['frames'], bodies):
                    if (wire.get('kind') != personal_actor_contract.DATA_KIND or
                            not isinstance(wire.get('message_id'), str) or not personal_sync_contract.UUID4.fullmatch(wire['message_id']) or
                            wire.get('expires_ms') != recorded['expires_ms'] or
                            personal_actor_contract.unwrap(wire['body']) != ('personal_sync.deletion_proposals', body)):
                        raise ValueError('actor_producer_group_frame_changed')
                if len({wire['message_id'] for wire in recorded['frames']}) != len(recorded['frames']):
                    raise ValueError('actor_producer_group_frame_changed')
                require_current()
                return copy.deepcopy(recorded['frames'])
            if db.execute("SELECT COUNT(*) FROM meta WHERE key LIKE 'personal_actor_producer:%'").fetchone()[0] >= 32:
                raise RuntimeError('queue_full')
            size = db.execute('SELECT COALESCE(SUM(length(payload)),0) FROM outbox').fetchone()[0]
            if size + sum(len(payload) for _, payload, _ in prepared) > 50 * 1024 * 1024:
                raise RuntimeError('queue_full')
            for wire, payload, body in prepared:
                self._remember_personal_proposal_kinds(db, private, body, True, now)
                db.execute("INSERT INTO outbox(message_id,peer_id,kind,created_ms,expires_ms,payload,attempts,next_attempt_ms,last_error,transport_policy) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (wire['message_id'], peer_id, 'personal_sync.deletion_proposals', now, now + DAY_MS, payload, 0, now, '', 'any'))
            recorded = {'identity': identity, 'expires_ms': now + DAY_MS, 'frames': [wire for wire, _, _ in prepared]}
            db.execute('INSERT INTO meta(key,value) VALUES(?,?)', (ledger_key,
                self._encrypt(canonical(recorded), 'personal_actor_producer', ledger_key)))
            require_current()
        return [copy.deepcopy(wire) for wire, _, _ in prepared]

    def queue_actor_fixed_decisions(self, peer_id, run_id, choices, *, expected_source, saved_claim,
                                    current_source, current_confirmed_claim):
        """Native original ordinary-saved choices, atomically prepared as a group.

        The caller must hold the native actor owner/source guard. current_source
        must include its owner/epoch/TTLs and exact accepted scope; the confirmed
        claim callback is the original actual ordinary SaveACK, not book bytes
        or a caller saved Boolean. No send authority is created here. Each
        target is read again from the protected incoming-proposal namespace.
        """
        personal_actor_contract.start(run_id)
        from magnolie_personal_actor_completion import DecisionAckCompletion
        witness = DecisionAckCompletion._checked_saved_book(saved_claim)
        if (not isinstance(peer_id, str) or not personal_sync_contract.UUID4.fullmatch(peer_id) or
                not isinstance(expected_source, str) or re.fullmatch(r'[a-f0-9]{64}', expected_source) is None or
                not callable(current_source) or not callable(current_confirmed_claim) or
                not isinstance(choices, list) or not 1 <= len(choices) <= 256):
            raise ValueError('invalid_native_fixed_decision_binding')
        choices = copy.deepcopy(choices)
        identifiers = [value.get('proposal_id') if isinstance(value, dict) else None for value in choices]
        if (any(not isinstance(value, str) for value in identifiers) or identifiers != sorted(set(identifiers), key=lambda value: value.encode('utf-8'))):
            raise ValueError('ambiguous_native_fixed_decisions')
        for start in range(0, len(choices), 32):
            validate_personal_sync_body('personal_sync.deletion_decision', {'format': 1, 'run_id': run_id,
                'decision_id': run_id, 'decisions': choices[start:start + 32]})
        private = personal_actor_contract.storage_peer(run_id)
        ledger_key = 'personal_actor_fixed:%s:%s' % (private, run_id)
        now = now_ms()
        def require_current():
            if current_source() != expected_source or current_confirmed_claim() != witness:
                raise PermissionError('actor_fixed_decision_source_changed')
        with sqlite3.connect(self.database_path) as db:
            db.execute('BEGIN IMMEDIATE'); require_current()
            targets, identities = [], set()
            for choice in choices:
                key = 'personal_proposal_kind:%s:in:%s' % (private, choice['proposal_id'])
                row = db.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
                proof = strict_json(self._decrypt(row[0], 'personal_proposal_kind', key)) if row else None
                if (not isinstance(proof, dict) or proof.get('expires_ms', 0) <= now or
                        proof.get('clock') != choice['expected_clock'] or not isinstance(proof.get('target'), dict)):
                    raise PermissionError('actor_fixed_decision_target_proof_missing')
                target = dict(copy.deepcopy(proof['target']), clock=copy.deepcopy(proof['clock']))
                if (set(target) != {'proposal_id', 'kind', 'id', 'parent_id', 'prior_hash', 'clock'} or
                        target['proposal_id'] != choice['proposal_id'] or target['kind'] != proof.get('kind') or
                        target['kind'] not in {'note', 'task', 'attachment'}):
                    raise PermissionError('actor_fixed_decision_target_proof_changed')
                validate_personal_sync_body('personal_sync.deletion_proposals', {'format': 1, 'run_id': run_id,
                    'proposal_batch_id': run_id, 'sequence': 0, 'last': True, 'proposals': [dict(target, deleted_ms=0, label='')]})
                identity = (target['kind'], target['parent_id'], target['id'])
                if identity in identities:
                    raise ValueError('ambiguous_native_fixed_targets')
                identities.add(identity); targets.append(target)
            identity = hashlib.sha256(canonical({'peer_id': peer_id, 'run_id': run_id, 'source': expected_source,
                'saved_claim': witness, 'choices': choices, 'targets': targets})).hexdigest()
            previous = db.execute('SELECT value FROM meta WHERE key=?', (ledger_key,)).fetchone()
            if previous:
                recorded = strict_json(self._decrypt(previous[0], 'personal_actor_fixed', ledger_key))
                if (not isinstance(recorded, dict) or set(recorded) != {'identity', 'expires_ms', 'frames'} or recorded['identity'] != identity or
                        type(recorded['expires_ms']) is not int or recorded['expires_ms'] <= now or not isinstance(recorded['frames'], list) or
                        len(recorded['frames']) != (len(choices) + 31) // 32):
                    raise PermissionError('actor_fixed_decision_group_identity_changed')
                received, frame_ids = [], set()
                for index, wire in enumerate(recorded['frames']):
                    if (not isinstance(wire, dict) or set(wire) != {'type', 'v', 'message_id', 'kind', 'created_ms', 'expires_ms', 'body'} or
                            wire.get('type') != 'message' or type(wire.get('v')) is not int or wire['v'] != 1 or
                            type(wire.get('created_ms')) is not int or wire['created_ms'] != recorded['expires_ms'] - DAY_MS or
                            wire.get('kind') != personal_actor_contract.DATA_KIND or
                            not isinstance(wire.get('message_id'), str) or not personal_sync_contract.UUID4.fullmatch(wire['message_id']) or
                            wire['message_id'] in frame_ids or wire.get('expires_ms') != recorded['expires_ms']):
                        raise ValueError('actor_fixed_decision_group_frame_changed')
                    kind, body = personal_actor_contract.unwrap(wire['body'])
                    if (kind != 'personal_sync.deletion_decision' or body['run_id'] != run_id or
                            body['decisions'] != choices[index * 32:(index + 1) * 32]):
                        raise ValueError('actor_fixed_decision_group_frame_changed')
                    frame_ids.add(wire['message_id']); received.extend(body['decisions'])
                if received != choices:
                    raise ValueError('actor_fixed_decision_group_frame_changed')
                require_current()
                return copy.deepcopy(recorded['frames'])  # Never requeue an already acknowledged original.
            if db.execute("SELECT COUNT(*) FROM meta WHERE key LIKE 'personal_actor_fixed:%'").fetchone()[0] >= 32:
                raise RuntimeError('queue_full')
            prepared = []
            for start in range(0, len(choices), 32):
                body = {'format': 1, 'run_id': run_id, 'decision_id': str(uuid.uuid4()), 'decisions': choices[start:start + 32]}
                wire = personal_actor_contract.wire_message({'type': 'message', 'v': 1, 'message_id': str(uuid.uuid4()),
                    'kind': 'personal_sync.deletion_decision', 'created_ms': now, 'expires_ms': now + DAY_MS, 'body': body}, run_id)
                prepared.append((wire, self._encrypt(canonical(wire), 'outbox', wire['message_id'])))
            size = db.execute('SELECT COALESCE(SUM(length(payload)),0) FROM outbox').fetchone()[0]
            if size + sum(len(payload) for _, payload in prepared) > 50 * 1024 * 1024:
                raise RuntimeError('queue_full')
            for wire, payload in prepared:
                db.execute('INSERT INTO outbox(message_id,peer_id,kind,created_ms,expires_ms,payload,attempts,next_attempt_ms,last_error,transport_policy) VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (wire['message_id'], peer_id, 'personal_sync.deletion_decision', now, now + DAY_MS, payload, 0, now, '', 'any'))
            recorded = {'identity': identity, 'expires_ms': now + DAY_MS, 'frames': [wire for wire, _ in prepared]}
            db.execute('INSERT INTO meta(key,value) VALUES(?,?)', (ledger_key, self._encrypt(canonical(recorded), 'personal_actor_fixed', ledger_key)))
            require_current()
        return copy.deepcopy(recorded['frames'])

    def queue_format2_run(self, peer_id, messages, attachments, transport_policy, actor_run_id=None,
                          storage_peer_id=None, *, remember_request=False, connection_start=None):
        """Atomically encrypt-stage every source before record messages enter outbox."""
        if transport_policy not in {"any", "wifi_only", "connection_only"} or not messages:
            raise ValueError("invalid format 2 run")
        if (transport_policy == "connection_only") != (connection_start is not None):
            raise PermissionError("A connection start requires its current scope and reader.")
        if connection_start is not None and not remember_request:
            raise PermissionError("Connection start requires a bound initial request.")
        if remember_request and (actor_run_id is not None or storage_peer_id is not None
                or messages[0][0] != "personal_sync.request" or messages[-1][1].get("reply")):
            raise ValueError("invalid ordinary run registration")
        storage_peer = storage_peer_id or peer_id
        if (storage_peer_id is not None and actor_run_id is None or
                actor_run_id is not None and storage_peer != personal_actor_contract.storage_peer(actor_run_id)):
            raise ValueError("invalid actor attachment namespace")
        now = now_ms()
        prepared = []
        for kind, body, ttl_ms in messages:
            message = {"type": "message", "v": 1, "message_id": str(uuid.uuid4()),
                       "kind": kind, "created_ms": now, "expires_ms": now + ttl_ms, "body": body}
            if actor_run_id is not None:
                message = personal_actor_contract.wire_message(message, actor_run_id)
            prepared.append((message, self._encrypt(canonical(message), "outbox", message["message_id"]), kind))
        run_id = messages[0][1]["run_id"]
        reply = bool(messages[-1][1].get("reply", False))
        aggregate_hash = messages[-1][1]["records_hash"]
        staged = []
        for descriptor, raw in attachments:
            if (len(raw) != descriptor["size"] or hashlib.sha256(raw).hexdigest() != descriptor["sha256"]
                    or mime_from_magic(raw) != descriptor["mime"]):
                raise ValueError("attachment source changed after snapshot")
            for index, offset in enumerate(range(0, len(raw), CHUNK_RAW)):
                primary = self._attachment_primary(storage_peer, run_id, reply, aggregate_hash, descriptor["sha256"], index, "outgoing")
                staged.append((descriptor, index, self._encrypt(raw[offset:offset + CHUNK_RAW],
                    "personal_attachment_chunk", primary)))
        with sqlite3.connect(self.database_path) as db:
            db.execute("BEGIN IMMEDIATE")
            outbox_used = db.execute("SELECT COALESCE(SUM(length(payload)),0) FROM outbox").fetchone()[0]
            used = db.execute("SELECT COALESCE(SUM(length(payload)),0) FROM personal_attachment_chunk").fetchone()[0]
            run_used = db.execute("SELECT COALESCE(SUM(length(payload)),0) FROM personal_attachment_chunk WHERE peer_id=? AND run_id=?", (storage_peer, run_id)).fetchone()[0]
            rows = db.execute("SELECT COUNT(*) FROM personal_attachment_chunk").fetchone()[0]
            active = db.execute("SELECT COUNT(DISTINCT run_id||':'||reply||':'||direction) FROM personal_attachment_transfer WHERE peer_id=?", (storage_peer,)).fetchone()[0]
            hashes = db.execute("SELECT COUNT(DISTINCT sha256) FROM personal_attachment_transfer WHERE peer_id=? AND run_id=?", (storage_peer, run_id)).fetchone()[0]
            added = sum(len(item[2]) for item in staged)
            unique = {item[0]["sha256"] for item in staged}
            if (outbox_used + sum(len(item[1]) for item in prepared) > 50 * 1024 * 1024
                    or staged and active >= 4 or hashes + len(unique) > 256
                    or rows + len(staged) > 4096 or used + added > 100 * 1024 * 1024
                    or run_used + added > 50 * 1024 * 1024):
                raise RuntimeError("attachment staging capacity")
            if remember_request:
                if connection_start is None:
                    self.remember_personal_run(peer_id, messages[0][1], db=db)
                else:
                    public, reference, authority = connection_start
                    start = prepared[0][0]
                    self.remember_scoped_run(peer_id, public, start["body"], reference, start["expires_ms"],
                        connection_authority=authority, start_id=start["message_id"], db=db)
                    transport_policy = f"connection_only:{authority}:{run_id}"
            attachment_policy = "connection_only" if connection_start is not None else transport_policy
            attachment_expiry = prepared[0][0]["expires_ms"] if connection_start is not None else now + DAY_MS
            for descriptor in {item["sha256"]: item for item, _raw in attachments}.values():
                metadata = self._attachment_metadata(storage_peer, run_id, reply, aggregate_hash, descriptor["sha256"],
                    "outgoing", descriptor["size"], descriptor["mime"], attachment_policy, attachment_expiry, False,
                    descriptor["attachment_id"])
                db.execute("INSERT INTO personal_attachment_transfer VALUES(?,?,?,?,?,?,?,?,?,?,0,?)",
                    (storage_peer, run_id, int(reply), aggregate_hash, descriptor["sha256"], "outgoing",
                      descriptor["size"], descriptor["mime"], attachment_policy, attachment_expiry,
                     self._encrypt_attachment_metadata(metadata)))
            for descriptor, index, encrypted in staged:
                db.execute("INSERT INTO personal_attachment_chunk VALUES(?,?,?,?,?,?,?,?)",
                    (storage_peer, run_id, int(reply), aggregate_hash, descriptor["sha256"], "outgoing", index, encrypted))
            for message, encrypted, semantic_kind in prepared:
                held = connection_start is not None and semantic_kind == "personal_sync.batch"
                db.execute("INSERT INTO outbox(message_id,peer_id,kind,created_ms,expires_ms,payload,attempts,next_attempt_ms,last_error,transport_policy) VALUES(?,?,?,?,?,?,?,?,?,?)",
                     (message["message_id"], peer_id, semantic_kind, now, message["expires_ms"],
                      encrypted, 0, message["expires_ms"] if held else now, "connection_held" if held else "", transport_policy))
        return [item[0] for item in prepared]

    def pending(self, peer_id, transport="wifi", *, connection_authority=None):
        messages, _ = self.pump_window(peer_id, transport, connection_authority=connection_authority)
        return messages

    def pump_window(self, peer_id, transport, after=None, *, connection_authority=None):
        """Read one bounded page without moving the original reader's position."""
        if transport not in {"wifi", "bluetooth"}:
            raise ValueError("invalid current transport")
        now = now_ms()
        priority = ",".join("?" for _ in OUTBOX_PRIORITY_KINDS)
        query = ("SELECT rowid,message_id,payload,kind,created_ms FROM outbox WHERE peer_id=? AND kind<>? AND "
                 "expires_ms>? AND next_attempt_ms<=? AND (transport_policy='any' "
                 "OR (transport_policy='wifi_only' AND ?='wifi') OR transport_policy GLOB ?) ")
        arguments = [peer_id, personal_sync_contract.CONNECTION_DATA_KIND, now, now, transport,
                     f"connection_only:{connection_authority}:*" if connection_authority else None]
        if after is not None:
            query += "AND (kind IN (" + priority + ") OR (created_ms,rowid)>(?,?)) "
            arguments.extend((*OUTBOX_PRIORITY_KINDS, *after))
        query += "ORDER BY CASE WHEN kind IN (" + priority + ") THEN 0 ELSE 1 END,created_ms,rowid LIMIT 32"
        arguments.extend(OUTBOX_PRIORITY_KINDS)
        with self._open_database() as db:
            rows = db.execute(query, arguments).fetchall()
        messages, last_data, actors_only = [], None, True
        for row_id, message_id, payload, kind, created in rows:
            message = strict_json(self._decrypt(payload, "outbox", message_id))
            is_actor = message.get("kind") == personal_actor_contract.DATA_KIND
            if is_actor and personal_actor_contract.unwrap(message["body"])[0] != kind:
                raise ValueError("Actor wire/semantic outbox identity mismatch")
            if kind not in OUTBOX_PRIORITY_KINDS:
                last_data = (created, row_id)
                actors_only = actors_only and is_actor
            messages.append(message)
        advance = last_data if len(rows) == 32 and actors_only else None
        return messages, advance

    def mark_attempt(self, peer_id, message_id):
        with sqlite3.connect(self.database_path) as db:
            row = db.execute("SELECT attempts,kind,expires_ms FROM outbox WHERE peer_id=? AND message_id=?",
                             (peer_id, message_id)).fetchone()
            if not row:
                return
            attempts = row[0] + 1
            if row[1] in {"dial_request.command", "answer_call.command", "end_call.command"}:
                db.execute("UPDATE outbox SET attempts=?,next_attempt_ms=?,last_error=? "
                           "WHERE peer_id=? AND message_id=?",
                           (attempts, row[2], "missing_ack", peer_id, message_id))
                return
            base = RETRY_MS[attempts - 1] if attempts <= len(RETRY_MS) else 300000
            jitter = 1.0 if attempts <= len(RETRY_MS) else 0.8 + int.from_bytes(
                os.urandom(2), "big") / 65535 * 0.4
            db.execute("UPDATE outbox SET attempts=?,next_attempt_ms=?,last_error=? "
                       "WHERE peer_id=? AND message_id=?",
                       (attempts, now_ms() + int(base * jitter), "missing_ack",
                        peer_id, message_id))

    def acknowledge(self, peer_id, message_id, custom_accepted=None):
        with sqlite3.connect(self.database_path) as db:
            row = db.execute("SELECT kind,payload FROM outbox WHERE peer_id=? AND message_id=?",
                              (peer_id, message_id)).fetchone()
            if row and row[0] == "personal_sync.custom_batch" and custom_accepted is not None:
                body = strict_json(self._decrypt(row[1], "outbox", message_id))["body"]
                if body["deletions"]:
                    custom_accepted({key: body[key] for key in ("source_id", "revision", "deletions")})
            db.execute("DELETE FROM outbox WHERE peer_id=? AND message_id=?",
                        (peer_id, message_id))
        if row and row[0] == "personal_sync.deletion_decision":
            message = strict_json(self._decrypt(row[1], "outbox", message_id))
            return personal_actor_contract.semantic_message(message)["body"]["decision_id"]
        return ""

    def acknowledge_connection_reply(self, peer_id, message_id, status, error):
        with sqlite3.connect(self.database_path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT transport_policy,kind,last_error,payload FROM outbox WHERE peer_id=? AND message_id=?",
                             (peer_id, message_id)).fetchone()
            if not row or row[2] == "connection_rejected":
                return False
            policy, kind, _, encrypted = row
            if error == "temporary_failure":
                return False
            if status == "rejected":
                db.execute("UPDATE outbox SET next_attempt_ms=expires_ms,last_error='connection_rejected' "
                           "WHERE peer_id=? AND message_id=?", (peer_id, message_id))
                return False
            if kind == "personal_sync.request":
                request = strict_json(self._decrypt(encrypted, "outbox", message_id))["body"]
                run_id = request["run_id"]
                run = self._personal_run_record(peer_id, run_id, db=db)
                if not run or run.get("connection_start_id") != message_id or run.get("connection_start_accepted") is not False:
                    return False
                run["connection_start_accepted"] = True
                key = f"personal_run:{peer_id}:{run_id}"
                db.execute("UPDATE meta SET value=? WHERE key=?",
                           (self._encrypt(canonical(run), "personal_run", key), key))
                db.execute("UPDATE outbox SET next_attempt_ms=?,last_error='' WHERE peer_id=? AND transport_policy=? "
                           "AND kind='personal_sync.batch' AND last_error='connection_held'", (now_ms(), peer_id, policy))
            if kind == "personal_sync.attachment_request":
                # The ACK acknowledges the request, not receipt of its window.
                # Keep its durable identity until those chunks are staged.
                db.execute("UPDATE outbox SET next_attempt_ms=expires_ms WHERE peer_id=? AND message_id=?",
                           (peer_id, message_id))
                return True
            if kind == "personal_sync.attachment_chunk":
                frame = strict_json(self._decrypt(encrypted, "outbox", message_id))
                body = frame["body"]
                self._remember_connection_chunk_receipt(db, peer_id, policy, body)
            db.execute("DELETE FROM outbox WHERE peer_id=? AND message_id=?", (peer_id, message_id))
            if kind in {"personal_sync.batch", "personal_sync.attachment_result"}:
                self._release_connection_report(db, peer_id, policy)
            elif kind == "personal_sync.report":
                run_id = policy.rsplit(":", 1)[-1]
                run = self._personal_run_record(peer_id, run_id, db=db)
                if not run:
                    raise PermissionError("Connection report run was removed.")
                run["finished_ms"] = now_ms()
                key = f"personal_run:{peer_id}:{run_id}"
                db.execute("UPDATE meta SET value=? WHERE key=?",
                           (self._encrypt(canonical(run), "personal_run", key), key))
            return True

    @staticmethod
    def _release_connection_report(db, peer_id, policy):
        run_id = policy.rsplit(":", 1)[-1]
        db.execute("UPDATE outbox SET next_attempt_ms=? WHERE peer_id=? AND kind='personal_sync.report' "
                   "AND transport_policy=? AND NOT EXISTS(SELECT 1 FROM outbox "
                   "WHERE peer_id=? AND kind IN ('personal_sync.batch','personal_sync.attachment_result') AND transport_policy=?) "
                   "AND NOT EXISTS(SELECT 1 FROM personal_attachment_transfer WHERE peer_id=? AND run_id=? "
                   "AND direction='outgoing' AND complete=0)",
                   (now_ms(), peer_id, policy, peer_id, policy, peer_id, run_id))

    @staticmethod
    def _connection_chunk_receipt_key(peer_id, body, *, incoming=False):
        key = f"personal_connection_chunk:{peer_id}:{body['run_id']}:{body['records_hash']}:{body['sha256']}:{body['index']}"
        return key + ":incoming" if incoming else key

    def _connection_chunk_receipt(self, db, peer_id, policy, body, *, incoming=False):
        key = self._connection_chunk_receipt_key(peer_id, body, incoming=incoming)
        result = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        if not result:
            return False
        receipt = strict_json(self._decrypt(result[0], "personal_connection_chunk", key))
        return receipt.get("policy") == policy and receipt.get("expires_ms", 0) > now_ms()

    def _remember_connection_chunk_receipt(self, db, peer_id, policy, body, *, expires_ms=None, incoming=False):
        key = self._connection_chunk_receipt_key(peer_id, body, incoming=incoming)
        if expires_ms is None:
            expires_ms = self._personal_run_record(peer_id, body["run_id"], db=db)["expires_ms"]
        db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)",
                   (key, self._encrypt(canonical({"policy": policy, "expires_ms": expires_ms}), "personal_connection_chunk", key)))

    def outbox_policy(self, peer_id, message_id, scope_check=None, *, require_attempt=False, require_released=False):
        with self._open_database() as db:
            row = db.execute("SELECT transport_policy,kind,payload,expires_ms,attempts,next_attempt_ms FROM outbox WHERE peer_id=? AND message_id=?",
                              (peer_id, message_id)).fetchone()
        if not row:
            return None
        policy = row[0]
        bound = isinstance(policy, str) and policy.startswith("connection_only:")
        if bound:
            if (row[1] not in {"personal_sync.request", "personal_sync.batch", "personal_sync.report", "personal_sync.attachment_request",
                               "personal_sync.attachment_result", "personal_sync.attachment_chunk"}
                    or require_attempt and row[4] < 1 or require_released and row[5] >= row[3]):
                return "invalid"
            policy = "connection_only"
        elif policy not in {"any", "wifi_only"}:
            return "invalid"
        if row[3] <= now_ms():
            return "expired"
        if row[1] not in PERSONAL_DATA_KINDS:
            return row[0]
        message = strict_json(self._decrypt(row[2], "outbox", message_id))
        body = message.get("body", {})
        try:
            durable = self.run_policy(peer_id, body.get("run_id", ""))
            if bound and durable == "connection_only":
                run = self._personal_run_record(peer_id, body["run_id"])
                initial = "connection_start_id" in run
                if (row[0] != f"connection_only:{run['connection_authority']}:{body['run_id']}"
                        or row[1] == "personal_sync.request" and (run.get("connection_start_id") != message_id
                            or run.get("connection_start_accepted") is not False or run["body"] != body)
                        or row[1] == "personal_sync.batch" and (bool(body.get("reply")) == initial
                            or initial and require_released and run.get("connection_start_accepted") is not True)
                        or row[1] == "personal_sync.report" and body.get("trigger") != personal_sync_contract.AUTO_CONNECTION_TRIGGER):
                    return "invalid"
            peer = self.peer(peer_id)
            if peer is not None:
                reference = self.scoped_run_reference(peer_id, peer["static_public"], body.get("run_id", ""))
                if reference is not None and scope_check is not None:
                    scope_check(reference)
        except (ValueError, PermissionError):
            return "invalid"
        if durable == "expired":
            return "expired"
        trigger_bound = row[1] in {"personal_sync.request", "personal_sync.report"}
        expected = durable or ("wifi_only" if trigger_bound and body.get("trigger") == "auto_wifi"
                               else "any" if trigger_bound and body.get("trigger") == "manual" else None)
        return policy if expected == policy else "invalid"

    def personal_success(self, peer_id):
        peers = [peer for peer in self.peers if peer.get("device_id") == peer_id and peer.get("state") == "paired"]
        if len(peers) != 1:
            return None
        peer = peers[0]
        stored = peer.get("personal_sync", {}).get("last_success")
        if stored is None:
            return None
        try:
            record = _personal_success_record(stored)
        except ValueError:
            return None  # Display metadata cannot renew or revoke data grants.
        if record["peer_fingerprint"] != hashlib.sha256(unb64(peer["static_public"], 32)).hexdigest():
            return None
        return {key: record[key] for key in ("format", "trigger", "finished_ms")}

    def remember_personal_success(self, peer_id, static_public, run_id, trigger, finished_ms):
        """Native confirmed-completion sink only; no queue/report receive calls."""
        if len(self.peers) != 1:
            return False
        peer = self.peers[0]
        if peer.get("device_id") != peer_id or peer.get("static_public") != static_public or peer.get("state") != "paired":
            return False
        value = _personal_success_record(dict(format=1, run_id=run_id, trigger=trigger, finished_ms=finished_ms,
            peer_fingerprint=hashlib.sha256(unb64(static_public, 32)).hexdigest()))
        old = peer["personal_sync"].get("last_success")
        if old is not None:
            old = _personal_success_record(old)
            if old["peer_fingerprint"] == value["peer_fingerprint"] and (
                    old["run_id"] == run_id or old["finished_ms"] >= finished_ms):
                return False
        peer["personal_sync"]["last_success"] = value
        self.save_peers()
        return True

    def outbox_message(self, peer_id, message_id):
        with self._open_database() as db:
            row = db.execute("SELECT payload FROM outbox WHERE peer_id=? AND message_id=?", (peer_id, message_id)).fetchone()
        return strict_json(self._decrypt(row[0], "outbox", message_id)) if row else None

    def run_policy(self, peer_id, run_id):
        stored = self._personal_run_record(peer_id, run_id)
        if not stored:
            return None
        if stored["expires_ms"] <= now_ms():
            return "expired"
        run = stored["body"]
        if run.get("trigger") == personal_sync_contract.AUTO_CONNECTION_TRIGGER:
            return "connection_only"
        if run.get("trigger") == "auto_wifi":
            return "wifi_only"
        if run.get("trigger") == "manual":
            return "any"
        return None

    def remove_kind(self, peer_id, kind):
        with sqlite3.connect(self.database_path) as db:
            db.execute("DELETE FROM outbox WHERE peer_id=? AND kind=?", (peer_id, kind))

    def connection_attachment_window_ready(self, peer_id, run_id, authority, reply, aggregate_hash, wants):
        missing = {item["sha256"]: item["ranges"] for item in wants}
        with sqlite3.connect(self.database_path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT message_id,payload,last_error FROM outbox WHERE peer_id=? AND kind='personal_sync.attachment_request' "
                             "AND transport_policy=?", (peer_id, f"connection_only:{authority}:{run_id}")).fetchone()
            if row is None:
                return True
            message_id, encrypted, error = row
            pending = strict_json(self._decrypt(encrypted, "outbox", message_id))["body"]
            if (error == "connection_rejected" or (pending["reply"], pending["records_hash"]) != (reply, aggregate_hash)
                    or any(left < end and start < right for item in pending["wants"] for left, right in item["ranges"]
                           for start, end in missing.get(item["sha256"], ()))):
                return False
            db.execute("DELETE FROM outbox WHERE peer_id=? AND message_id=?", (peer_id, message_id))
            return True

    def has_kind(self, peer_id, kind):
        with sqlite3.connect(self.database_path) as db:
            return db.execute("SELECT 1 FROM outbox WHERE peer_id=? AND kind=? AND expires_ms>? LIMIT 1",
                              (peer_id, kind, now_ms())).fetchone() is not None

    def queue_deletion_decision(self, peer_id, body, ttl_ms, transport_policy):
        with sqlite3.connect(self.database_path) as db:
            rows = db.execute("SELECT message_id,payload FROM outbox WHERE peer_id=? AND kind=?",
                              (peer_id, "personal_sync.deletion_decision")).fetchall()
        for message_id, encrypted in rows:
            message = strict_json(self._decrypt(encrypted, "outbox", message_id))
            if message["body"]["decision_id"] == body["decision_id"]:
                return message
        return self.queue(peer_id, "personal_sync.deletion_decision", body, ttl_ms, transport_policy)

    def purge_personal(self, peer_id):
        kinds = ("personal_sync.request", "personal_sync.batch", "personal_sync.report",
                  "personal_sync.attachment_request", "personal_sync.attachment_chunk",
                  "personal_sync.attachment_result", "personal_sync.deletion_proposals",
                  "personal_sync.deletion_decision")
        with sqlite3.connect(self.database_path) as db:
            db.execute("BEGIN IMMEDIATE")
            # A private actor's complete fixed group may have been prepared
            # before its metadata-owner handoff. Remove only byte-identical
            # actor frames proved by that exact sealed private ledger.
            fixed_rows = db.execute('SELECT key,value FROM meta WHERE key LIKE ?', ('personal_actor_fixed:%s:%%' % peer_id,)).fetchall()
            for key, sealed in fixed_rows:
                recorded = strict_json(self._decrypt(sealed, 'personal_actor_fixed', key))
                for wire in recorded['frames']:
                    kind, body = personal_actor_contract.unwrap(wire['body'])
                    if kind != 'personal_sync.deletion_decision' or personal_actor_contract.storage_peer(body['run_id']) != peer_id:
                        raise ValueError('actor_fixed_decision_cleanup_namespace_changed')
                    row = db.execute('SELECT kind,payload FROM outbox WHERE message_id=?', (wire['message_id'],)).fetchone()
                    if row is not None:
                        if row[0] != kind or self._decrypt(row[1], 'outbox', wire['message_id']) != canonical(wire):
                            raise ValueError('actor_fixed_decision_cleanup_frame_changed')
                        db.execute('DELETE FROM outbox WHERE message_id=? AND kind=?', (wire['message_id'], kind))
            db.execute("DELETE FROM dedupe WHERE peer_id=? AND message_id IN (SELECT message_id FROM inbox "
                        "WHERE peer_id=? AND kind IN (%s))" % ",".join("?" for _ in kinds), (peer_id, peer_id, *kinds))
            for table in ("outbox", "inbox"):
                db.execute("DELETE FROM %s WHERE peer_id=? AND kind IN (%s)" % (table, ",".join("?" for _ in kinds)),
                           (peer_id, *kinds))
            db.execute("DELETE FROM personal_batch WHERE peer_id=?", (peer_id,))
            db.execute("DELETE FROM personal_domain WHERE peer_id=?", (peer_id,))
            db.execute("DELETE FROM time_batch WHERE peer_id=?", (peer_id,))
            db.execute("DELETE FROM personal_attachment_chunk WHERE peer_id=?", (peer_id,))
            db.execute("DELETE FROM personal_attachment_transfer WHERE peer_id=?", (peer_id,))
            db.execute("DELETE FROM meta WHERE key LIKE ?", ("personal_run:%s:%%" % peer_id,))
            db.execute("DELETE FROM meta WHERE key LIKE ?", ("personal_scope:%s:%%" % peer_id,))
            db.execute("DELETE FROM meta WHERE key LIKE ?", ("personal_applied:%s:%%" % peer_id,))
            db.execute("DELETE FROM meta WHERE key LIKE ?", ("personal_connection_chunk:%s:%%" % peer_id,))
            db.execute("DELETE FROM meta WHERE key LIKE ?", ("personal_report:%s:%%" % peer_id,))
            db.execute("DELETE FROM meta WHERE key LIKE ?", ("personal_proposal_kind:%s:%%" % peer_id,))
            db.execute("DELETE FROM meta WHERE key LIKE ?", ("personal_actor_producer:%s:%%" % peer_id,))
            db.execute("DELETE FROM meta WHERE key LIKE ?", ("personal_actor_fixed:%s:%%" % peer_id,))
            db.execute("DELETE FROM meta WHERE key LIKE ?", ("personal_local_index:%s:%%" % peer_id,))
            db.execute("DELETE FROM meta WHERE key=?", ("personal_active_auto:" + peer_id,))

    def purge_personal_modules(self, peer_id, revoked):
        revoked = set(revoked)
        with sqlite3.connect(self.database_path) as db:
            run_rows = db.execute("SELECT key,value FROM meta WHERE key LIKE ?",
                                  ("personal_run:%s:%%" % peer_id,)).fetchall()
        runs = set()
        for key, encrypted in run_rows:
            stored = strict_json(self._decrypt(encrypted, "personal_run", key))
            body = stored.get("body", stored)
            if revoked.intersection(body.get("modules", [])):
                runs.add(body["run_id"])
        if not runs:
            return
        with sqlite3.connect(self.database_path) as db:
            db.execute("BEGIN IMMEDIATE")
            for run_id in runs:
                for table in ("personal_batch", "personal_attachment_chunk", "personal_attachment_transfer"):
                    db.execute("DELETE FROM %s WHERE peer_id=? AND run_id=?" % table, (peer_id, run_id))
                for prefix in ("personal_run", "personal_scope", "personal_report", "personal_local_index",
                               "personal_applied", "personal_connection_chunk"):
                    db.execute("DELETE FROM meta WHERE key LIKE ?", ("%s:%s:%s%%" % (prefix, peer_id, run_id),))
            for table in ("outbox", "inbox", "personal_domain"):
                rows = db.execute("SELECT message_id,payload FROM %s WHERE peer_id=?" % table,
                                  (peer_id,)).fetchall()
                for message_id, encrypted in rows:
                    try:
                        message = strict_json(self._decrypt(encrypted, table, message_id))
                    except Exception:
                        message = {}
                    body = message.get("body", {})
                    if message.get("kind") == personal_sync_contract.CONNECTION_DATA_KIND:
                        body = body.get("body", {})
                    if message.get("kind", "").startswith("personal_sync.") and body.get("run_id") in runs:
                        db.execute("DELETE FROM %s WHERE peer_id=? AND message_id=?" % table,
                                   (peer_id, message_id))
                        if table == "inbox":
                            db.execute("DELETE FROM dedupe WHERE peer_id=? AND message_id=?", (peer_id, message_id))

    def purge_personal_deletion_wire(self, peer_id):
        kinds = tuple(sorted(PERSONAL_DELETION_KINDS))
        with sqlite3.connect(self.database_path) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM dedupe WHERE peer_id=? AND message_id IN (SELECT message_id FROM inbox WHERE peer_id=? AND kind IN (?,?))",
                       (peer_id, peer_id, *kinds))
            db.execute("DELETE FROM outbox WHERE peer_id=? AND kind IN (?,?)", (peer_id, *kinds))
            db.execute("DELETE FROM inbox WHERE peer_id=? AND kind IN (?,?)", (peer_id, *kinds))
            db.execute("DELETE FROM personal_domain WHERE peer_id=?", (peer_id,))

    def stage_personal_batch(self, peer_id, message, *, connection_content=None):
        body = message["body"]
        request = self.personal_run(peer_id, body["run_id"])
        personal_sync_contract.validate_selected_records(request, body["records"])
        if (message["kind"] == personal_sync_contract.CONNECTION_DATA_KIND) != (connection_content is not None):
            raise PermissionError("Full/import batches require original-reader admission.")
        primary = "%s:%s:%d:%d" % (peer_id, body["run_id"], body["reply"], body["sequence"])
        encrypted = self._encrypt(canonical(message), "personal_batch", primary)
        now = now_ms()
        with self._open_database() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM meta WHERE key=?", (
                    "personal_applied:%s:%s:%d" % (peer_id, body["run_id"], body["reply"]),)).fetchone():
                raise ValueError("personal batch already committed")
            if not 0 <= body["sequence"] < 4096:
                raise ValueError("invalid personal batch sequence")
            old = db.execute("SELECT batch_id,message_id,payload,last FROM personal_batch WHERE peer_id=? AND run_id=? AND reply=? AND sequence=?",
                (peer_id, body["run_id"], int(body["reply"]), body["sequence"])).fetchone()
            if old:
                old_message = strict_json(self._decrypt(old[2], "personal_batch", primary))
                if (old[0], old[1], old[3], old_message) != (
                        body["batch_id"], message["message_id"], int(body["last"]), message):
                    raise ValueError("conflicting personal batch sequence")
            deadline = message["expires_ms"]
            if connection_content is not None:
                wire, authority, require_current = connection_content
                require_current()
                deadline = self._bind_connection_content_batch(db, peer_id, message, authority, old is not None)
            token_row = db.execute("SELECT commit_token FROM personal_batch WHERE peer_id=? AND run_id=? "
                "AND reply=? AND commit_token<>'' LIMIT 1",
                (peer_id, body["run_id"], int(body["reply"]))).fetchone()
            token = token_row[0] if token_row else b64(os.urandom(32))
            db.execute("UPDATE personal_batch SET commit_token=? WHERE peer_id=? AND run_id=? AND reply=? "
                       "AND commit_token=''", (token, peer_id, body["run_id"], int(body["reply"])))
            db.execute("INSERT OR IGNORE INTO personal_batch VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (peer_id, body["run_id"], int(body["reply"]), body["sequence"], body["batch_id"],
                  message["message_id"], now, deadline, encrypted, int(body["last"]), token))
            inbox = self._encrypt(canonical(message if connection_content is None else wire), "inbox", message["message_id"])
            db.execute("INSERT OR IGNORE INTO inbox VALUES(?,?,?,?,?,?,?)", (message["message_id"], peer_id,
                 message["kind"], now, deadline, inbox, "staged"))
            db.execute("INSERT OR IGNORE INTO dedupe VALUES(?,?,?,?,?)",
                (message["message_id"], peer_id, "accepted", "none", now))
            rows = db.execute("SELECT sequence,batch_id,message_id,payload,last FROM personal_batch "
                "WHERE peer_id=? AND run_id=? AND reply=? ORDER BY sequence",
                (peer_id, body["run_id"], int(body["reply"]))).fetchall()
            if len(rows) > 4096 or sum(len(row[3]) for row in rows) > 50 * 1024 * 1024:
                raise ValueError("personal run too large")
            final_sequences = [row[0] for row in rows if row[4]]
            if (len(final_sequences) > 1 or final_sequences and
                    any(row[0] > final_sequences[0] for row in rows)):
                raise ValueError("conflicting personal batch final sequence")
            record_count = 0
            descriptors = {}
            check_manifest = not personal_actor_contract.is_storage_peer(peer_id)
            for staged_sequence, _batch, _message, staged_payload, _last in rows:
                staged_primary = "%s:%s:%d:%d" % (peer_id, body["run_id"], body["reply"], staged_sequence)
                staged = strict_json(self._decrypt(staged_payload, "personal_batch", staged_primary))
                staged_body = staged["body"]
                if connection_content is not None and staged_body["records_hash"] != body["records_hash"]:
                    raise ValueError("Conflicting connection batch group hash.")
                record_count += len(staged_body["records"])
                if check_manifest and staged_body.get("format", 1) >= 2:
                    _check_attachment_manifest(staged_body["records"], descriptors)
            if record_count > 100000:
                raise ValueError("personal run too large")
            if connection_content is not None:
                aggregate = self._assemble_personal_batch(peer_id, body, rows, token)
                if aggregate and descriptors:
                    self._register_connection_incoming_originals(db, peer_id, body, descriptors, deadline)
                require_current()
                if deadline <= now_ms():
                    raise PermissionError("The connection batch group expired during staging.")
                return "duplicate" if old else "accepted"
        return self._assemble_personal_batch(peer_id, body, rows, token)

    def _assemble_personal_batch(self, peer_id, body, rows, token):
        if len(rows) > 4096:
            raise ValueError("too many personal batches")
        last = [row[0] for row in rows if row[4]]
        if len(last) != 1 or [row[0] for row in rows] != list(range(last[0] + 1)):
            return None
        messages, records = [], []
        total = 0
        for sequence, _batch_id, _message_id, payload, _last in rows:
            item_primary = "%s:%s:%d:%d" % (peer_id, body["run_id"], body["reply"], sequence)
            item = strict_json(self._decrypt(payload, "personal_batch", item_primary))
            if item["body"].get("format", 1) != body.get("format", 1):
                raise ValueError("conflicting personal sync format")
            messages.append(item)
            records.extend(item["body"]["records"])
            total += len(payload)
        if body.get("format", 1) >= 2:
            advertised = {item["body"]["records_hash"] for item in messages}
            if len(advertised) != 1 or records_hash(records) != body["records_hash"]:
                raise ValueError("invalid aggregate records hash")
        if len(records) > 100000 or total > 50 * 1024 * 1024:
            raise ValueError("personal run too large")
        return {"format": body.get("format", 1), "commit_token": token,
                 "run_id": body["run_id"], "reply": body["reply"],
                 "message_id": messages[-1]["message_id"], "records": records, "messages": messages}

    def _register_connection_incoming_originals(self, db, peer_id, body, descriptors, deadline):
        if len(descriptors) > 256 or sum(item["size"] for item in descriptors.values()) > 50 * 1024 * 1024:
            raise ValueError("Incoming connection originals exceed the run capacity.")
        run_id, reply, aggregate = body["run_id"], body["reply"], body["records_hash"]
        for item in descriptors.values():
            self.register_incoming_attachment(peer_id, run_id, reply, aggregate, item["sha256"],
                item["size"], item["mime"], "connection_only", deadline, item["attachment_id"], db=db)

    def mark_connection_content_batch_ack_written(self, peer_id, frame):
        identifier = frame["message_id"]
        with self._open_database() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM inbox WHERE peer_id=? AND message_id=? AND expires_ms>?",
                             (peer_id, identifier, now_ms())).fetchone()
            if not row or strict_json(self._decrypt(row[0], "inbox", identifier)) != frame:
                raise PermissionError("The original incoming batch receipt changed.")
            db.execute("UPDATE inbox SET state='staged_ack_written' WHERE peer_id=? AND message_id=? AND state='staged'",
                       (peer_id, identifier))

    def stage_incoming_connection_original_request(self, peer_id, batch_frame, authority, deadline, require_current):
        wrapper = batch_frame["body"]
        batch = wrapper["body"]
        run_id, reply, aggregate = batch["run_id"], batch["reply"], batch["records_hash"]
        policy = f"connection_only:{authority}:{run_id}:pull"
        with self._open_database() as db:
            db.execute("BEGIN IMMEDIATE")
            require_current()
            now = now_ms()
            self._require_incoming_connection_manifest(db, peer_id, batch_frame)
            row = db.execute("SELECT message_id,payload,last_error FROM outbox WHERE peer_id=? AND transport_policy=? AND expires_ms>?",
                             (peer_id, policy, now)).fetchone()
            if row:
                frame = strict_json(self._decrypt(row[1], "outbox", row[0]))
                if frame["body"]["body"]["records_hash"] != aggregate:
                    raise PermissionError("The active original request has a different manifest.")
                return None if row[2] == "connection_content_acked" else frame
            staged = db.execute("SELECT p.sequence,p.last,i.state FROM personal_batch p LEFT JOIN inbox i "
                                "ON p.peer_id=i.peer_id AND p.message_id=i.message_id "
                                "WHERE p.peer_id=? AND p.run_id=? AND p.reply=? AND p.expires_ms>? ORDER BY p.sequence",
                                (peer_id, run_id, int(reply), now)).fetchall()
            if (not staged or not staged[-1][1] or [row[0] for row in staged] != list(range(len(staged)))
                    or any(row[2] != "staged_ack_written" for row in staged)):
                raise PermissionError("Original request is waiting for all incoming batch ACK writes.")
            rows = db.execute("SELECT peer_id,run_id,reply,records_hash,sha256,direction,size,mime,transport_policy,"
                              "expires_ms,complete,metadata FROM personal_attachment_transfer WHERE peer_id=? AND run_id=? AND "
                              "reply=? AND records_hash=? AND direction='incoming' AND complete=0 AND expires_ms>? ORDER BY sha256",
                              (peer_id, run_id, int(reply), aggregate, now)).fetchall()
            wants, remaining = [], 8
            for row in rows:
                original = self._decode_attachment_row(row)
                digest = original["sha256"]
                deadline = min(deadline, original["expires_ms"])
                have = {row[0] for row in db.execute("SELECT chunk_index FROM personal_attachment_chunk WHERE "
                        "peer_id=? AND run_id=? AND reply=? AND records_hash=? AND sha256=? AND direction='incoming'",
                        (peer_id, run_id, int(reply), aggregate, digest))}
                ranges = []
                for index in range(original["total_chunks"]):
                    if index in have:
                        continue
                    if ranges and ranges[-1][1] == index:
                        ranges[-1][1] += 1
                    else:
                        ranges.append([index, index + 1])
                    remaining -= 1
                    if remaining == 0:
                        break
                if ranges:
                    wants.append({"sha256": digest, "ranges": ranges})
                if remaining == 0:
                    break
            if not wants:
                return None
            body = {"format": 2, "run_id": run_id, "reply": reply, "records_hash": aggregate, "wants": wants}
            kind = personal_sync_contract.CONNECTION_DATA_KIND
            identifier = str(uuid.uuid4())
            frame = {"type": "message", "v": 1, "kind": kind, "message_id": identifier, "created_ms": now,
                     "expires_ms": deadline, "body": dict(wrapper, kind="personal_sync.attachment_request", body=body)}
            db.execute("INSERT INTO outbox(message_id,peer_id,kind,created_ms,expires_ms,payload,attempts,"
                       "next_attempt_ms,last_error,transport_policy) VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (identifier, peer_id, kind, now, deadline, self._encrypt(canonical(frame), "outbox", identifier),
                        0, deadline, "", policy))
            require_current()
            if deadline <= now_ms():
                raise PermissionError("Original request expired during staging.")
            return frame

    def _require_incoming_connection_manifest(self, db, peer_id, batch_frame):
        identifier = batch_frame["message_id"]
        row = db.execute("SELECT payload FROM inbox WHERE peer_id=? AND message_id=? AND state='staged_ack_written'",
                         (peer_id, identifier)).fetchone()
        if not row or strict_json(self._decrypt(row[0], "inbox", identifier)) != batch_frame:
            raise PermissionError("Original request does not match the admitted batch.")

    def acknowledge_incoming_connection_original_request(self, peer_id, frame, authority, require_current):
        identifier, run_id = frame["message_id"], frame["body"]["body"]["run_id"]
        policy = f"connection_only:{authority}:{run_id}:pull"
        with self._open_database() as db:
            db.execute("BEGIN IMMEDIATE")
            require_current()
            row = db.execute("SELECT payload,last_error FROM outbox WHERE peer_id=? AND message_id=? AND "
                             "transport_policy=? AND expires_ms>?", (peer_id, identifier, policy, now_ms())).fetchone()
            if not row or row[1] or strict_json(self._decrypt(row[0], "outbox", identifier)) != frame:
                return False
            db.execute("UPDATE outbox SET last_error='connection_content_acked' WHERE peer_id=? AND message_id=?",
                       (peer_id, identifier))
            require_current()
            return True

    def _active_incoming_original_request(self, db, peer_id, policy):
        row = db.execute("SELECT message_id,payload,expires_ms FROM outbox WHERE peer_id=? AND transport_policy=? "
                         "AND last_error='connection_content_acked' AND expires_ms>?", (peer_id, policy, now_ms())).fetchone()
        if row is None:
            return None
        identifier, payload, deadline = row
        frame = strict_json(self._decrypt(payload, "outbox", identifier))
        return identifier, frame["body"]["body"], deadline

    def stage_incoming_connection_original_chunk(self, peer_id, frame, authority, deadline, require_current):
        body = frame["body"]["body"]
        run_id, reply, aggregate, digest, index = (body[key] for key in ("run_id", "reply", "records_hash", "sha256", "index"))
        identifier, policy = frame["message_id"], f"connection_only:{authority}:{run_id}:pull"
        with self._open_database() as db:
            db.execute("BEGIN IMMEDIATE")
            require_current()
            existing = db.execute("SELECT payload,expires_ms FROM inbox WHERE peer_id=? AND message_id=?",
                                  (peer_id, identifier)).fetchone()
            if existing:
                if existing[1] <= now_ms() or strict_json(self._decrypt(existing[0], "inbox", identifier)) != frame:
                    raise ValueError("Conflicting incoming original chunk ID.")
                return "duplicate"
            if db.execute("SELECT 1 FROM dedupe WHERE peer_id=? AND message_id=?", (peer_id, identifier)).fetchone():
                raise ValueError("The incoming chunk receipt is no longer available.")
            window = self._active_incoming_original_request(db, peer_id, policy)
            if not window:
                raise PermissionError("The incoming original request ACK is not confirmed.")
            _, requested, request_deadline = window
            if (requested["reply"] != reply or requested["records_hash"] != aggregate or
                    not any(want["sha256"] == digest and any(start <= index < end for start, end in want["ranges"])
                            for want in requested["wants"])):
                raise PermissionError("The incoming original chunk is outside the acknowledged window.")
            transfer = self._load_attachment_metadata(db, peer_id, run_id, reply, aggregate, digest, "incoming")
            if not transfer or transfer["transport_policy"] != "connection_only" or transfer["complete"] or transfer["expires_ms"] <= now_ms():
                raise PermissionError("The incoming original manifest is not current.")
            key = (peer_id, run_id, int(reply), aggregate, digest)
            if db.execute("SELECT 1 FROM personal_attachment_chunk WHERE peer_id=? AND run_id=? AND reply=? "
                          "AND records_hash=? AND sha256=? AND direction='incoming' AND chunk_index=?", (*key, index)).fetchone():
                raise ValueError("The incoming original index already has another receipt.")
            run = self._personal_run_record(peer_id, run_id, db=db)
            if not run or run.get("connection_authority") != authority or identifier == run["connection_content_start"]["frame"]["message_id"]:
                raise PermissionError("The incoming chunk does not belong to this start.")
            deadline = self._limit_connection_batch_group(db, peer_id, run, min(deadline, request_deadline, transfer["expires_ms"]))
            raw = base64.b64decode(body["data"], validate=True)
            self.stage_incoming_attachment(peer_id, run_id, reply, aggregate, digest, transfer["size"], transfer["mime"],
                index, raw, "connection_only", deadline, transfer["attachment_id"], db=db)
            count = db.execute("SELECT COUNT(*) FROM personal_attachment_chunk WHERE peer_id=? AND run_id=? AND reply=? "
                               "AND records_hash=? AND sha256=? AND direction='incoming'", key).fetchone()[0]
            if count == transfer["total_chunks"] and not self.verify_incoming_attachment(
                    peer_id, run_id, reply, aggregate, digest, None, db=db):
                raise ValueError("The complete incoming original failed size, MIME or SHA verification.")
            self.remember_message(peer_id, frame, "accepted", "none", db=db)
            db.execute("UPDATE inbox SET expires_ms=? WHERE peer_id=? AND message_id=?", (deadline, peer_id, identifier))
            require_current()
            if deadline <= now_ms():
                raise PermissionError("The incoming chunk expired during staging.")
            return "accepted"

    def mark_incoming_original_chunk_ack_written(self, peer_id, frame, authority, require_current):
        body = frame["body"]["body"]
        identifier, policy = frame["message_id"], f"connection_only:{authority}:{body['run_id']}:pull"
        with self._open_database() as db:
            db.execute("BEGIN IMMEDIATE")
            require_current()
            row = db.execute("SELECT payload,expires_ms FROM inbox WHERE peer_id=? AND message_id=?",
                             (peer_id, identifier)).fetchone()
            if not row or row[1] <= now_ms() or strict_json(self._decrypt(row[0], "inbox", identifier)) != frame:
                raise PermissionError("The incoming original chunk receipt changed.")
            self._remember_connection_chunk_receipt(db, peer_id, policy, body, expires_ms=row[1], incoming=True)
            window = self._active_incoming_original_request(db, peer_id, policy)
            if window:
                request_id, requested, _ = window
                if all(self._connection_chunk_receipt(db, peer_id, policy,
                            dict(requested, sha256=want["sha256"], index=index), incoming=True)
                        for want in requested["wants"] for start, end in want["ranges"] for index in range(start, end)):
                    db.execute("DELETE FROM outbox WHERE peer_id=? AND message_id=?", (peer_id, request_id))
            require_current()

    def read_connection_content_for_book(self, peer_id, batch_frame, authority, deadline, *, include_originals=True, db=None):
        body = batch_frame["body"]["body"]
        run_id, reply, digest = body["run_id"], body["reply"], body["records_hash"]
        policy = f"connection_only:{authority}:{run_id}:pull"
        own_transaction = db is None
        with self._open_database(db) as db:
            if own_transaction:
                db.execute("BEGIN")
            self._require_incoming_connection_manifest(db, peer_id, batch_frame)
            rows = db.execute("SELECT p.sequence,p.batch_id,p.message_id,p.payload,p.last,p.commit_token,i.state,p.expires_ms "
                              "FROM personal_batch p LEFT JOIN inbox i ON p.peer_id=i.peer_id AND p.message_id=i.message_id "
                              "WHERE p.peer_id=? AND p.run_id=? AND p.reply=? ORDER BY p.sequence", (peer_id, run_id, int(reply))).fetchall()
            if (not rows or not rows[0][5] or any(row[5] != rows[0][5] or row[6] != "staged_ack_written" for row in rows)
                    or any(row[7] <= now_ms() for row in rows)):
                raise PermissionError("The book is waiting for current incoming batch ACKs.")
            aggregate = self._assemble_personal_batch(peer_id, body, [row[:5] for row in rows], rows[0][5])
            if aggregate is None or aggregate["message_id"] != batch_frame["message_id"]:
                raise PermissionError("The book requires the final frame of a complete incoming batch.")
            if db.execute("SELECT 1 FROM outbox WHERE peer_id=? AND transport_policy=?",
                          (peer_id, policy)).fetchone():
                raise PermissionError("The book is waiting for the incoming original window to complete.")
            descriptors, originals = {}, {}
            _check_attachment_manifest(aggregate["records"], descriptors)
            deadline = min(deadline, *(row[7] for row in rows))
            for sha, descriptor in descriptors.items():
                original = self._load_attachment_metadata(db, peer_id, run_id, reply, digest, sha, "incoming")
                if (not original or original["transport_policy"] != "connection_only" or not original["complete"]
                        or original["expires_ms"] <= now_ms() or not all(
                            self._connection_chunk_receipt(db, peer_id, policy, dict(body, sha256=sha, index=index), incoming=True)
                            for index in range(original["total_chunks"]))):
                    raise PermissionError("The book is waiting for a verified full original and all its ACKs.")
                if include_originals:
                    with io.BytesIO() as sink:
                        if not self.verify_incoming_attachment(peer_id, run_id, reply, digest, sha, sink, db=db, mark_complete=False):
                            raise PermissionError("An incoming original changed after verification.")
                        originals[sha] = "data:%s;base64,%s" % (descriptor["mime"], base64.b64encode(sink.getvalue()).decode("ascii"))
                deadline = min(deadline, original["expires_ms"])
            if deadline <= now_ms():
                raise PermissionError("The original book handoff expired.")
            aggregate.pop("messages")
            return aggregate, originals, deadline

    def connection_content_final_batch(self, peer_id, message_id, token):
        with self._open_database() as db:
            row = db.execute("SELECT i.payload FROM personal_batch p JOIN inbox i ON p.peer_id=i.peer_id AND p.message_id=i.message_id "
                             "WHERE p.peer_id=? AND p.message_id=? AND p.commit_token=? AND p.last=1 AND p.expires_ms>? "
                             "AND i.kind=? AND i.state='staged_ack_written'",
                             (peer_id, message_id, token, now_ms(), personal_sync_contract.CONNECTION_DATA_KIND)).fetchone()
        return strict_json(self._decrypt(row[0], "inbox", message_id)) if row else None

    def record_connection_content_book_save(self, peer_id, final_batch, token, authority, before, after, require_current):
        batch = final_batch["body"]["body"]
        run_id = batch["run_id"]
        no_write = not batch["records"]
        if (before == after) != no_write:
            raise PermissionError("Only the canonical empty connection batch has a no-write receipt.")
        message_id = final_batch["message_id"]
        key = f"personal_run:{peer_id}:{run_id}"
        with self._open_database() as db:
            db.execute("BEGIN IMMEDIATE")
            require_current()
            run = self._personal_run_record(peer_id, run_id, db=db)
            claim = (run or {}).get("connection_content_start")
            if (not claim or "application" in claim or run["connection_authority"] != authority or
                    not db.execute("SELECT 1 FROM personal_batch WHERE peer_id=? AND run_id=? AND message_id=? "
                                   "AND commit_token=? AND last=1 AND expires_ms>?",
                                   (peer_id, run_id, message_id, token, now_ms())).fetchone()):
                raise PermissionError("The saved full/import batch no longer owns its run.")
            self._require_incoming_connection_manifest(db, peer_id, final_batch)
            receipt = {"message_id": message_id, "token": token, "before": before, "after": after}
            if no_write:
                receipt["no_write"] = True
            claim["application"] = receipt
            db.execute("UPDATE meta SET value=? WHERE key=?",
                       (self._encrypt(canonical(run), "personal_run", key), key))
            require_current()

    def record_connection_reply_projection(self, peer_id, final, authority, receipt, saved, require_current):
        run_id = final["body"]["body"]["run_id"]
        key = f"personal_run:{peer_id}:{run_id}"
        with self._open_database() as db:
            db.execute("BEGIN IMMEDIATE")
            require_current()
            run = self._personal_run_record(peer_id, run_id, db=db)
            claim = (run or {}).get("connection_content_start")
            if (not claim or run["connection_authority"] != authority or not claim.get("ack_written")
                    or receipt != claim.get("application") or not receipt.get("no_write") or "projection_after" in receipt):
                raise PermissionError("The reply projection lost its original no-write receipt.")
            self._require_incoming_connection_manifest(db, peer_id, final)
            claim["application"] = dict(receipt, projection_after=saved)
            db.execute("UPDATE meta SET value=? WHERE key=?",
                       (self._encrypt(canonical(run), "personal_run", key), key))
            require_current()

    def record_connection_initial_projection(self, peer_id, start, authority, before, after, require_current):
        run_id = start["body"]["body"]["run_id"]
        key = f"personal_run:{peer_id}:{run_id}"
        with self._open_database() as db:
            db.execute("BEGIN IMMEDIATE")
            require_current()
            run = self._personal_run_record(peer_id, run_id, db=db)
            claim = (run or {}).get("connection_content_start")
            if (not claim or run["connection_authority"] != authority or claim["frame"] != start
                    or not claim.get("ack_received") or "initial_projection" in claim or "application" in claim):
                raise PermissionError("The initial projection lost its original Request ACK.")
            claim["initial_projection"] = {"before": before, "after": after}
            db.execute("UPDATE meta SET value=? WHERE key=?",
                       (self._encrypt(canonical(run), "personal_run", key), key))
            require_current()

    def stage_connection_content_original_results(self, peer_id, final_batch, authority, application, frames, require_current):
        run_id = final_batch["body"]["body"]["run_id"]
        policy = f"connection_only:{authority}:{run_id}:result"
        with self._open_database() as db:
            db.execute("BEGIN IMMEDIATE")
            require_current()
            run = self._personal_run_record(peer_id, run_id, db=db)
            if (not run or run["connection_content_start"].get("application") != application
                    or run["connection_authority"] != authority):
                raise PermissionError("Original results require the native saved book receipt.")
            if db.execute("SELECT 1 FROM outbox WHERE peer_id=? AND transport_policy=?", (peer_id, policy)).fetchone():
                return
            for frame in frames:
                identifier = frame["message_id"]
                db.execute("INSERT INTO outbox(message_id,peer_id,kind,created_ms,expires_ms,payload,attempts,"
                           "next_attempt_ms,last_error,transport_policy) VALUES(?,?,?,?,?,?,?,?,?,?)",
                           (identifier, peer_id, frame["kind"], frame["created_ms"], frame["expires_ms"],
                            self._encrypt(canonical(frame), "outbox", identifier), 0, frame["expires_ms"], "", policy))
            require_current()

    def next_connection_content_original_result(self, peer_id, authority, run_id):
        with self._open_database() as db:
            row = db.execute("SELECT message_id,payload FROM outbox WHERE peer_id=? AND transport_policy=? "
                             "AND expires_ms>? AND last_error='' ORDER BY rowid LIMIT 1",
                             (peer_id, f"connection_only:{authority}:{run_id}:result", now_ms())).fetchone()
        return strict_json(self._decrypt(row[1], "outbox", row[0])) if row else None

    def acknowledge_connection_content_original_result(self, peer_id, frame, authority, require_current):
        identifier, run_id = frame["message_id"], frame["body"]["body"]["run_id"]
        with self._open_database() as db:
            db.execute("BEGIN IMMEDIATE")
            require_current()
            row = db.execute("SELECT payload FROM outbox WHERE peer_id=? AND message_id=? AND transport_policy=? "
                             "AND expires_ms>? AND last_error=''",
                             (peer_id, identifier, f"connection_only:{authority}:{run_id}:result", now_ms())).fetchone()
            if not row or strict_json(self._decrypt(row[0], "outbox", identifier)) != frame:
                return False
            db.execute("UPDATE outbox SET last_error='connection_content_acked' WHERE peer_id=? AND message_id=?",
                       (peer_id, identifier))
            require_current()
            return True

    def _require_connection_content_report_ready(self, db, peer_id, run_id, authority):
        run = self._personal_run_record(peer_id, run_id, db=db)
        if (not run or run.get("connection_authority") != authority
                or not run["connection_content_start"].get("application")):
            raise PermissionError("The connection report requires a native saved book.")
        policy = f"connection_only:{authority}:{run_id}"
        self._require_outgoing_connection_content_leg(db, peer_id, run_id, policy)
        if db.execute("SELECT 1 FROM outbox WHERE peer_id=? AND transport_policy GLOB ?",
                       (peer_id, policy + ":original:*")).fetchone():
            raise PermissionError("The connection report is waiting for original chunk ACKs.")
        self._require_connection_content_incoming_results(db, peer_id, run_id, policy)
        return run

    def _require_connection_content_incoming_results(self, db, peer_id, run_id, policy):
        if db.execute("SELECT 1 FROM outbox WHERE peer_id=? AND transport_policy=?",
                       (peer_id, policy + ":pull")).fetchone():
            raise PermissionError("The connection is waiting for incoming original chunk ACKs.")
        now = now_ms()
        originals = [self._decode_attachment_row(row) for row in db.execute(
            "SELECT peer_id,run_id,reply,records_hash,sha256,direction,size,mime,transport_policy,expires_ms,complete,metadata "
            "FROM personal_attachment_transfer WHERE peer_id=? AND run_id=? AND direction='incoming'", (peer_id, run_id))]
        results = db.execute("SELECT COUNT(*) FROM outbox WHERE peer_id=? AND transport_policy=? AND "
                             "expires_ms>? AND last_error='connection_content_acked'", (peer_id, policy + ":result", now)).fetchone()[0]
        if (results != len(originals) or any(not original["complete"] or original["expires_ms"] <= now
                                            for original in originals)):
            raise PermissionError("The connection is waiting for the incoming original results.")

    def _require_outgoing_connection_content_leg(self, db, peer_id, run_id, policy):
        now = now_ms()
        batch = db.execute("SELECT COUNT(*),COUNT(CASE WHEN last_error='connection_content_acked' THEN 1 END) FROM outbox "
                           "WHERE peer_id=? AND transport_policy=? AND expires_ms>?",
                           (peer_id, policy, now)).fetchone()
        if not batch[0] or batch[0] != batch[1]:
            raise PermissionError("The connection is waiting for the outgoing batch ACKs.")
        originals = db.execute("SELECT peer_id,run_id,reply,records_hash,sha256,direction,size,mime,transport_policy,"
                               "expires_ms,complete,metadata FROM personal_attachment_transfer WHERE peer_id=? "
                               "AND run_id=? AND direction='outgoing'", (peer_id, run_id))
        for row in originals:
            original = self._decode_attachment_row(row)
            if (not original["complete"] or original["expires_ms"] <= now or
                    not self._connection_chunk_receipt(db, peer_id, policy, dict(original, index="result_ack"))):
                raise PermissionError("The connection is waiting for the outgoing original results.")

    def _connection_content_report_counts(self, db, peer_id, run, deadline, *, outgoing):
        claim = run["connection_content_start"]
        receipt = claim["application"]
        run_id, authority = run["body"]["run_id"], run["connection_authority"]
        message_id = receipt["message_id"]
        row = db.execute("SELECT payload FROM inbox WHERE peer_id=? AND message_id=? AND state='staged_ack_written'",
                         (peer_id, message_id)).fetchone()
        if not row:
            raise PermissionError("The connection report has no original incoming batch.")
        final = strict_json(self._decrypt(row[0], "inbox", message_id))
        aggregate, _, _ = self.read_connection_content_for_book(
            peer_id, final, authority, deadline, include_originals=False, db=db)
        if aggregate["commit_token"] != receipt["token"]:
            raise PermissionError("The connection report is not bound to the saved batch token.")
        policy = f"connection_only:{authority}:{run_id}"
        rows = db.execute("SELECT message_id,payload FROM outbox WHERE peer_id=? AND kind=? AND transport_policy=? "
                          "AND expires_ms>? AND last_error='connection_content_acked' ORDER BY rowid",
                          (peer_id, personal_sync_contract.CONNECTION_DATA_KIND, policy, now_ms()))
        sent_records = []
        for identifier, payload in rows:
            sent_records.extend(strict_json(self._decrypt(payload, "outbox", identifier))["body"]["body"]["records"])
        sent, received = (sent_records, aggregate["records"]) if outgoing else (aggregate["records"], sent_records)

        def counts(records):
            result = dict.fromkeys(("notes", "tasks", "notebooks"), 0)
            for record in records:
                result[record["kind"] + "s"] += 1
            return result

        sent_files, received_files = {}, {}
        _check_attachment_manifest(sent, sent_files)
        _check_attachment_manifest(received, received_files)
        byte_count = sum(item["size"] for item in received_files.values())
        if outgoing:
            byte_count += sum(item["size"] for item in sent_files.values())
        return {"sent": counts(sent), "received": counts(received), "attachments_omitted": 0,
                "attachments": {"declared": len(sent_files), "requested": len(received_files),
                                "sent": len(sent_files), "received": len(received_files),
                                "reused": 0, "preserved": 0, "failed": 0, "bytes": byte_count}}

    def _require_connection_content_report_counts(self, db, peer_id, run, frame, deadline, *, outgoing):
        expected = self._connection_content_report_counts(db, peer_id, run, deadline, outgoing=outgoing)
        report = frame["body"]["body"]
        if (any(report.get(field) != value for field, value in expected.items())
                or (not outgoing and report["oversized_skipped"] != 0)
                or report["finished_ms"] > frame["created_ms"]):
            raise ValueError("The connection report counts do not match the acknowledged legs.")

    def stage_connection_content_report(self, peer_id, run_id, authority, deadline, require_current, *, frame=None, make_report=None):
        policy = f"connection_only:{authority}:{run_id}:report"
        with self._open_database() as db:
            db.execute("BEGIN IMMEDIATE")
            require_current()
            run = self._require_connection_content_report_ready(db, peer_id, run_id, authority)
            row = db.execute("SELECT message_id,payload FROM outbox WHERE peer_id=? AND transport_policy=? AND expires_ms>?",
                             (peer_id, policy, now_ms())).fetchone()
            if row:
                original = strict_json(self._decrypt(row[1], "outbox", row[0]))
                if frame is not None and original["body"] != frame["body"]:
                    raise PermissionError("The report differs from the staged report.")
                return original
            if frame is None:
                counts = self._connection_content_report_counts(db, peer_id, run, deadline, outgoing=True)
                frame = make_report(run, counts)
            else:
                self._require_connection_content_report_counts(db, peer_id, run, frame, deadline, outgoing=True)
            deadline = self._limit_connection_batch_group(db, peer_id, run, deadline)
            identifier = frame["message_id"]
            db.execute("INSERT INTO outbox(message_id,peer_id,kind,created_ms,expires_ms,payload,attempts,"
                       "next_attempt_ms,last_error,transport_policy) VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (identifier, peer_id, frame["kind"], frame["created_ms"], deadline,
                        self._encrypt(canonical(frame), "outbox", identifier), 0, deadline, "", policy))
            require_current()
            if deadline <= now_ms():
                raise PermissionError("Connection report expired during staging.")
            return frame

    def receive_connection_content_report(self, peer_id, frame, authority, deadline, require_current, *, ack_written=False):
        run_id, identifier = frame["body"]["body"]["run_id"], frame["message_id"]
        with self._open_database() as db:
            db.execute("BEGIN IMMEDIATE")
            require_current()
            run = self._require_connection_content_report_ready(db, peer_id, run_id, authority)
            self._require_connection_content_report_counts(db, peer_id, run, frame, deadline, outgoing=False)
            claim = run["connection_content_start"]
            prior = claim.get("report_received")
            if prior is not None and prior != frame:
                raise ValueError("The received connection report changed.")
            if ack_written and prior is None:
                raise PermissionError("The report has no admitted receive frame.")
            if prior is None:
                if identifier == claim["frame"]["message_id"] or db.execute(
                        "SELECT 1 FROM dedupe WHERE peer_id=? AND message_id=?", (peer_id, identifier)).fetchone():
                    raise ValueError("The report reused a prior frame ID.")
                self._limit_connection_batch_group(db, peer_id, run, deadline)
                claim["report_received"] = frame
                self.remember_message(peer_id, frame, "accepted", "none", db=db)
            elif ack_written and not run.get("finished_ms"):
                run["finished_ms"] = now_ms()
            key = f"personal_run:{peer_id}:{run_id}"
            db.execute("UPDATE meta SET value=? WHERE key=?",
                       (self._encrypt(canonical(run), "personal_run", key), key))
            require_current()
            return "duplicate" if prior is not None else "accepted"

    def acknowledge_outbound_connection_report(self, peer_id, frame, authority, require_current):
        run_id, identifier = frame["body"]["body"]["run_id"], frame["message_id"]
        with self._open_database() as db:
            db.execute("BEGIN IMMEDIATE")
            require_current()
            run = self._require_connection_content_report_ready(db, peer_id, run_id, authority)
            row = db.execute("SELECT payload FROM outbox WHERE peer_id=? AND message_id=? AND transport_policy=? AND expires_ms>?",
                             (peer_id, identifier, f"connection_only:{authority}:{run_id}:report", now_ms())).fetchone()
            if not row or run.get("finished_ms") or strict_json(self._decrypt(row[0], "outbox", identifier)) != frame:
                return False
            run["finished_ms"] = now_ms()
            key = f"personal_run:{peer_id}:{run_id}"
            db.execute("UPDATE meta SET value=? WHERE key=?", (self._encrypt(canonical(run), "personal_run", key), key))
            db.execute("DELETE FROM outbox WHERE peer_id=? AND message_id=?", (peer_id, identifier))
            require_current()
            return True

    def _bind_connection_content_batch(self, db, peer_id, message, authority, repeated):
        body, message_id = message["body"], message["message_id"]
        run_id = body["run_id"]
        run = self._personal_run_record(peer_id, run_id, db=db)
        claim = (run or {}).get("connection_content_start")
        if (not claim or run["connection_authority"] != authority or run.get("finished_ms")
                or not claim.get("ack_written", claim.get("ack_received"))):
            raise PermissionError("The original connection batch start is not acknowledged.")
        if body["reply"]:
            self._require_outgoing_connection_content_leg(db, peer_id, run_id, f"connection_only:{authority}:{run_id}")
        if not repeated and (claim["frame"]["message_id"] == message_id or db.execute(
                "SELECT 1 FROM personal_batch WHERE batch_id=? OR message_id=?",
                (body["batch_id"], message_id)).fetchone() or db.execute(
                "SELECT 1 FROM inbox WHERE peer_id=? AND message_id=? UNION ALL "
                "SELECT 1 FROM dedupe WHERE peer_id=? AND message_id=?",
                (peer_id, message_id, peer_id, message_id)).fetchone()):
            raise ValueError("Connection batch reused a message or batch ID.")
        return self._limit_connection_batch_group(db, peer_id, run, message["expires_ms"])

    def _limit_connection_batch_group(self, db, peer_id, run, expires_ms):
        claim = run["connection_content_start"]
        previous = claim.get("batch_expires_ms", run["expires_ms"])
        deadline = min(previous, expires_ms)
        if deadline <= now_ms():
            raise PermissionError("The connection batch group expired.")
        if deadline != previous:
            run_id = run["body"]["run_id"]
            claim["batch_expires_ms"] = deadline
            key = "personal_run:%s:%s" % (peer_id, run_id)
            db.execute("UPDATE meta SET value=? WHERE key=?",
                       (self._encrypt(canonical(run), "personal_run", key), key))
            db.execute("UPDATE inbox SET expires_ms=? WHERE peer_id=? AND message_id IN "
                       "(SELECT message_id FROM personal_batch WHERE peer_id=? AND run_id=?)",
                       (deadline, peer_id, peer_id, run_id))
            db.execute("UPDATE personal_batch SET expires_ms=? WHERE peer_id=? AND run_id=?",
                       (deadline, peer_id, run_id))
            db.execute("UPDATE outbox SET expires_ms=?,next_attempt_ms=? WHERE peer_id=? AND kind=? AND transport_policy=?",
                       (deadline, deadline, peer_id, personal_sync_contract.CONNECTION_DATA_KIND,
                        f"connection_only:{run['connection_authority']}:{run_id}"))
            db.execute("UPDATE outbox SET expires_ms=?,next_attempt_ms=? WHERE peer_id=? AND kind=? AND transport_policy GLOB ?",
                       (deadline, deadline, peer_id, personal_sync_contract.CONNECTION_DATA_KIND,
                       f"connection_only:{run['connection_authority']}:{run_id}:*"))
            rows = db.execute("SELECT peer_id,run_id,reply,records_hash,sha256,direction,size,mime,transport_policy,"
                              "expires_ms,complete,metadata FROM personal_attachment_transfer "
                              "WHERE peer_id=? AND run_id=? AND transport_policy='connection_only' AND expires_ms>?",
                              (peer_id, run_id, deadline)).fetchall()
            for row in rows:
                metadata = self._decode_attachment_row(row)
                metadata["expires_ms"] = deadline
                db.execute("UPDATE personal_attachment_transfer SET expires_ms=?,metadata=? WHERE "
                           "peer_id=? AND run_id=? AND reply=? AND records_hash=? AND sha256=? AND direction=?",
                           (deadline, self._encrypt_attachment_metadata(metadata), *row[:6]))
        return deadline

    def stage_outbound_connection_batches(self, peer_id, frames, authority, require_current, originals):
        kind = personal_sync_contract.CONNECTION_DATA_KIND
        batch = frames[0]["body"]["body"]
        run_id = batch["run_id"]
        policy = f"connection_only:{authority}:{run_id}"
        with self._open_database() as db:
            db.execute("BEGIN IMMEDIATE")
            require_current()
            run = self._personal_run_record(peer_id, run_id, db=db)
            if not run or run.get("connection_authority") != authority:
                raise PermissionError("The original connection batch start has changed.")
            if batch["reply"]:
                claim = run["connection_content_start"]
                application = claim.get("application")
                if not claim.get("ack_written") or not application or not db.execute(
                        "SELECT 1 FROM personal_batch p JOIN inbox i ON p.peer_id=i.peer_id AND p.message_id=i.message_id "
                        "WHERE p.peer_id=? AND p.run_id=? AND p.message_id=? AND p.commit_token=? "
                        "AND p.reply=0 AND p.last=1 AND p.expires_ms>? AND i.kind=? AND i.state='staged_ack_written'",
                        (peer_id, run_id, application["message_id"], application["token"], now_ms(), kind)).fetchone():
                    raise PermissionError("The connection reply requires the original native book receipt.")
                self._require_connection_content_incoming_results(db, peer_id, run_id, policy)
            existing = db.execute("SELECT message_id,payload FROM outbox WHERE peer_id=? AND kind=? AND transport_policy=? ORDER BY rowid",
                                  (peer_id, kind, policy)).fetchall()
            if existing:
                if [strict_json(self._decrypt(payload, "outbox", identifier)) for identifier, payload in existing] != frames:
                    raise PermissionError("An outgoing connection batch group was already staged.")
                return
            deadline = self._limit_connection_batch_group(db, peer_id, run, min(frame["expires_ms"] for frame in frames))
            prepared = [(frame, self._encrypt(canonical(frame), "outbox", frame["message_id"])) for frame in frames]
            used = db.execute("SELECT COALESCE(SUM(length(payload)),0) FROM outbox").fetchone()[0]
            if used + sum(len(payload) for _, payload in prepared) > 50 * 1024 * 1024:
                raise ValueError("Outgoing connection batch capacity exceeded.")
            for frame, payload in prepared:
                if frame["message_id"] == run["connection_content_start"]["frame"]["message_id"]:
                    raise ValueError("Outgoing batch reused the request ID.")
                db.execute("INSERT INTO outbox(message_id,peer_id,kind,created_ms,expires_ms,payload,attempts,"
                           "next_attempt_ms,last_error,transport_policy) VALUES(?,?,?,?,?,?,?,?,?,?)",
                           (frame["message_id"], peer_id, kind, frame["created_ms"], deadline,
                            payload, 0, deadline, "", policy))
            self._stage_connection_outgoing_attachments(db, peer_id, run_id, batch["records_hash"], originals,
                                                        deadline, reply=batch["reply"])
            require_current()
            if deadline <= now_ms():
                raise PermissionError("The connection batch group expired during staging.")

    def _first_pending_connection_batch(self, db, peer_id, authority, run_id):
        return db.execute("SELECT message_id,payload,attempts FROM outbox WHERE peer_id=? AND kind=? AND "
                          "transport_policy=? AND expires_ms>? AND last_error<>? ORDER BY rowid LIMIT 1",
                          (peer_id, personal_sync_contract.CONNECTION_DATA_KIND, f"connection_only:{authority}:{run_id}",
                           now_ms(), "connection_content_acked")).fetchone()

    def next_outbound_connection_batch(self, peer_id, authority, run_id):
        with self._open_database() as db:
            row = self._first_pending_connection_batch(db, peer_id, authority, run_id)
        return strict_json(self._decrypt(row[1], "outbox", row[0])) if row else None

    def has_outbound_connection_batches(self, peer_id, authority, run_id):
        with self._open_database() as db:
            return db.execute("SELECT 1 FROM outbox WHERE peer_id=? AND kind=? AND transport_policy=? LIMIT 1",
                              (peer_id, personal_sync_contract.CONNECTION_DATA_KIND,
                               f"connection_only:{authority}:{run_id}")).fetchone() is not None

    def read_outbound_connection_original_window(self, peer_id, body, authority, deadline):
        """Return exactly the requested indices from an acknowledged outgoing leg."""
        run_id, reply, aggregate = body["run_id"], body["reply"], body["records_hash"]
        policy = f"connection_only:{authority}:{run_id}"
        with self._open_database() as db:
            db.execute("BEGIN")
            stages = db.execute("SELECT COUNT(*), SUM(CASE WHEN last_error='connection_content_acked' THEN 1 ELSE 0 END) "
                                "FROM outbox WHERE peer_id=? AND kind=? AND transport_policy=? AND expires_ms>?",
                                (peer_id, personal_sync_contract.CONNECTION_DATA_KIND, policy, now_ms())).fetchone()
            if not stages[0] or stages[0] != stages[1]:
                raise PermissionError("Originals are waiting for all outgoing batch acknowledgements.")
            chunks = []
            for want in body["wants"]:
                digest = want["sha256"]
                transfer = self._load_attachment_metadata(db, peer_id, run_id, reply, aggregate, digest, "outgoing")
                if (not transfer or transfer["transport_policy"] != "connection_only" or transfer["complete"]
                        or transfer["expires_ms"] <= now_ms()):
                    raise PermissionError("No current outgoing original matches this window.")
                deadline = min(deadline, transfer["expires_ms"])
                for start, end in want["ranges"]:
                    if end > transfer["total_chunks"]:
                        raise PermissionError("Original range lies outside the staged file.")
                    rows = db.execute("SELECT chunk_index,payload FROM personal_attachment_chunk WHERE peer_id=? AND "
                                      "run_id=? AND reply=? AND records_hash=? AND sha256=? AND direction='outgoing' AND "
                                      "chunk_index>=? AND chunk_index<? ORDER BY chunk_index",
                                      (peer_id, run_id, int(reply), aggregate, digest, start, end)).fetchall()
                    if [index for index, _ in rows] != list(range(start, end)):
                        raise PermissionError("The outgoing original window is incomplete.")
                    for index, payload in rows:
                        primary = self._attachment_primary(peer_id, run_id, reply, aggregate, digest, index, "outgoing")
                        raw = self._decrypt(payload, "personal_attachment_chunk", primary)
                        size = min(CHUNK_RAW, transfer["size"] - index * CHUNK_RAW)
                        if len(raw) != size:
                            raise ValueError("Staged original chunk size changed.")
                        chunks.append({"format": 2, "run_id": run_id, "reply": reply, "records_hash": aggregate,
                                       "sha256": digest, "index": index, "data": base64.b64encode(raw).decode("ascii")})
            return chunks, deadline

    def stage_outbound_connection_original_window(self, peer_id, request, frames, authority, deadline, require_current):
        run_id = request["body"]["body"]["run_id"]
        identifier = request["message_id"]
        policy = f"connection_only:{authority}:{run_id}:original:"
        kind = personal_sync_contract.CONNECTION_DATA_KIND
        with self._open_database() as db:
            db.execute("BEGIN IMMEDIATE")
            require_current()
            seen = db.execute("SELECT payload FROM inbox WHERE peer_id=? AND message_id=?", (peer_id, identifier)).fetchone()
            if seen:
                if strict_json(self._decrypt(seen[0], "inbox", identifier)) != request:
                    raise ValueError("Conflicting original window request ID.")
                rows = db.execute("SELECT message_id,payload FROM outbox WHERE peer_id=? AND transport_policy=? "
                                  "AND expires_ms>? ORDER BY rowid", (peer_id, policy + identifier, now_ms())).fetchall()
                pending = [strict_json(self._decrypt(payload, "outbox", message_id)) for message_id, payload in rows]
                return "duplicate", pending
            if db.execute("SELECT 1 FROM dedupe WHERE peer_id=? AND message_id=?", (peer_id, identifier)).fetchone():
                raise ValueError("The original window receipt is no longer available.")
            if db.execute("SELECT 1 FROM outbox WHERE peer_id=? AND transport_policy GLOB ? "
                          "AND expires_ms>?", (peer_id, policy + "*", now_ms())).fetchone():
                return "rejected", []
            run = self._personal_run_record(peer_id, run_id, db=db)
            if (not run or run.get("connection_authority") != authority or
                    identifier == run["connection_content_start"]["frame"]["message_id"]):
                raise PermissionError("Original window does not belong to this start.")
            deadline = self._limit_connection_batch_group(db, peer_id, run, deadline)
            prepared = [(frame, self._encrypt(canonical(frame), "outbox", frame["message_id"])) for frame in frames]
            used = db.execute("SELECT COALESCE(SUM(length(payload)),0) FROM outbox").fetchone()[0]
            if used + sum(len(payload) for _, payload in prepared) > 50 * 1024 * 1024:
                return "rejected", []
            for frame, payload in prepared:
                db.execute("INSERT INTO outbox(message_id,peer_id,kind,created_ms,expires_ms,payload,attempts,"
                           "next_attempt_ms,last_error,transport_policy) VALUES(?,?,?,?,?,?,?,?,?,?)",
                           (frame["message_id"], peer_id, kind, frame["created_ms"], deadline, payload, 0,
                            deadline, "", policy + identifier))
            self.remember_message(peer_id, request, "accepted", "none", db=db)
            require_current()
            if deadline <= now_ms():
                raise PermissionError("Original window expired during staging.")
            return "accepted", frames

    def acknowledge_outbound_connection_original(self, peer_id, frame, authority, require_current):
        body = frame["body"]["body"]
        identifier, run_id = frame["message_id"], body["run_id"]
        policy = f"connection_only:{authority}:{run_id}"
        with self._open_database() as db:
            db.execute("BEGIN IMMEDIATE")
            require_current()
            row = db.execute("SELECT payload,expires_ms FROM outbox WHERE peer_id=? AND message_id=? "
                             "AND transport_policy GLOB ?", (peer_id, identifier, policy + ":original:*")).fetchone()
            if not row or row[1] <= now_ms() or strict_json(self._decrypt(row[0], "outbox", identifier)) != frame:
                return False
            self._remember_connection_chunk_receipt(db, peer_id, policy, body, expires_ms=row[1])
            db.execute("DELETE FROM outbox WHERE peer_id=? AND message_id=?", (peer_id, identifier))
            require_current()
            return True

    def finish_outbound_connection_original(self, peer_id, frame, authority, deadline, require_current):
        body = frame["body"]["body"]
        run_id, identifier = body["run_id"], frame["message_id"]
        policy = f"connection_only:{authority}:{run_id}"
        with self._open_database() as db:
            db.execute("BEGIN IMMEDIATE")
            require_current()
            existing = db.execute("SELECT payload FROM inbox WHERE peer_id=? AND message_id=?", (peer_id, identifier)).fetchone()
            if existing:
                if strict_json(self._decrypt(existing[0], "inbox", identifier)) != frame:
                    raise ValueError("Conflicting original result ID.")
                return "duplicate"
            run = self._personal_run_record(peer_id, run_id, db=db)
            if (not run or run.get("connection_authority") != authority or
                    identifier == run["connection_content_start"]["frame"]["message_id"] or db.execute(
                        "SELECT 1 FROM dedupe WHERE peer_id=? AND message_id=?", (peer_id, identifier)).fetchone()):
                raise PermissionError("Original result does not belong to this start.")
            if db.execute("SELECT 1 FROM outbox WHERE peer_id=? AND transport_policy GLOB ? AND expires_ms>?",
                          (peer_id, policy + ":original:*", now_ms())).fetchone():
                raise PermissionError("Original result is waiting for the pending chunk ACKs.")
            self.complete_connection_attachment(peer_id, body, authority, db=db, full_content=True)
            self._limit_connection_batch_group(db, peer_id, run, deadline)
            self.remember_message(peer_id, frame, "accepted", "none", db=db)
            require_current()
            return "accepted"

    def mark_outbound_connection_original_result_ack_written(self, peer_id, frame, authority, require_current):
        body = frame["body"]["body"]
        identifier, run_id = frame["message_id"], body["run_id"]
        policy = f"connection_only:{authority}:{run_id}"
        with self._open_database() as db:
            db.execute("BEGIN IMMEDIATE")
            require_current()
            row = db.execute("SELECT payload FROM inbox WHERE peer_id=? AND message_id=?", (peer_id, identifier)).fetchone()
            original = self._load_attachment_metadata(db, peer_id, run_id, body["reply"], body["records_hash"], body["sha256"], "outgoing")
            if (not row or strict_json(self._decrypt(row[0], "inbox", identifier)) != frame or
                    not original or not original["complete"] or original["expires_ms"] <= now_ms()):
                raise PermissionError("The outgoing original result receipt changed.")
            self._remember_connection_chunk_receipt(db, peer_id, policy, dict(body, index="result_ack"),
                                                     expires_ms=original["expires_ms"])
            require_current()

    def mark_outbound_connection_batch(self, peer_id, frame, authority, require_current, *, acknowledged=False):
        run_id, identifier = frame["body"]["body"]["run_id"], frame["message_id"]
        with self._open_database() as db:
            db.execute("BEGIN IMMEDIATE")
            require_current()
            row = self._first_pending_connection_batch(db, peer_id, authority, run_id)
            if (not row or row[0] != identifier or strict_json(self._decrypt(row[1], "outbox", identifier)) != frame
                    or acknowledged and row[2] < 1):
                return False
            if acknowledged:
                db.execute("UPDATE outbox SET last_error=? WHERE peer_id=? AND message_id=?",
                           ("connection_content_acked", peer_id, identifier))
            else:
                db.execute("UPDATE outbox SET attempts=attempts+1 WHERE peer_id=? AND message_id=?", (peer_id, identifier))
            require_current()
            return True

    def stage_personal_domain(self, peer_id, message):
        """Durably stage a deletion domain mutation until the document save commits it."""
        if message.get("kind") not in PERSONAL_DELETION_KINDS:
            raise ValueError("invalid personal domain kind")
        message_id = message["message_id"]
        encrypted = self._encrypt(canonical(message), "personal_domain", message_id)
        token = b64(os.urandom(32))
        with sqlite3.connect(self.database_path) as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT payload,commit_token FROM personal_domain WHERE peer_id=? AND message_id=?",
                             (peer_id, message_id)).fetchone()
            if old:
                if strict_json(self._decrypt(old[0], "personal_domain", message_id)) != message:
                    raise ValueError("conflicting personal domain message")
                token = old[1]
            else:
                db.execute("INSERT INTO personal_domain VALUES(?,?,?,?,?,?,?)", (peer_id, message_id,
                    message["kind"], now_ms(), message["expires_ms"], encrypted, token))
                inbox = self._encrypt(canonical(message), "inbox", message_id)
                db.execute("INSERT OR IGNORE INTO inbox VALUES(?,?,?,?,?,?,?)", (message_id, peer_id,
                    message["kind"], now_ms(), message["expires_ms"], inbox, "staged"))
        return {"device_id": peer_id, "kind": message["kind"], "body": message["body"],
                "pending_message_id": message_id, "commit_token": token}

    def commit_personal_domain(self, peer_id, message_id, token):
        with sqlite3.connect(self.database_path) as db:
            db.execute("BEGIN IMMEDIATE")
            return self._commit_personal_domain_in_transaction(db, peer_id, message_id, token, now_ms())

    @staticmethod
    def _commit_personal_domain_in_transaction(db, peer_id, message_id, token, seen):
        row = db.execute("SELECT 1 FROM personal_domain WHERE peer_id=? AND message_id=? AND commit_token=?",
                         (peer_id, message_id, token)).fetchone()
        if not row:
            return False
        db.execute("UPDATE inbox SET state='accepted' WHERE peer_id=? AND message_id=?", (peer_id, message_id))
        db.execute("INSERT OR REPLACE INTO dedupe VALUES(?,?,?,?,?)",
                   (message_id, peer_id, "accepted", "none", seen))
        db.execute("DELETE FROM personal_domain WHERE peer_id=? AND message_id=? AND commit_token=?",
                   (peer_id, message_id, token))
        return True

    def ready_personal_domains(self):
        with sqlite3.connect(self.database_path) as db:
            rows = db.execute("SELECT peer_id,message_id,payload,commit_token FROM personal_domain ORDER BY received_ms").fetchall()
        return [(peer_id, {"device_id": peer_id, "kind": message["kind"], "body": message["body"],
                "pending_message_id": message_id, "commit_token": token})
                for peer_id, message_id, payload, token in rows
                for message in [strict_json(self._decrypt(payload, "personal_domain", message_id))]]

    @staticmethod
    def _attachment_primary(peer_id, run_id, reply, aggregate_hash, digest, index, direction):
        return "%s:%s:%d:%s:%s:%s:%d" % (peer_id, run_id, int(reply), direction, aggregate_hash, digest, index)

    @staticmethod
    def _attachment_transfer_primary(peer_id, run_id, reply, aggregate_hash, digest, direction):
        return "%s:%s:%d:%s:%s:%s" % (peer_id, run_id, int(reply), direction, aggregate_hash, digest)

    def _attachment_metadata(self, peer_id, run_id, reply, aggregate_hash, digest, direction,
                             size, mime, policy, expires_ms, complete, attachment_id):
        return {"peer_id": peer_id, "run_id": run_id, "reply": bool(reply),
                "attachment_id": attachment_id, "records_hash": aggregate_hash,
                "sha256": digest, "direction": direction, "total_chunks": (size + CHUNK_RAW - 1) // CHUNK_RAW,
                "size": size, "mime": mime, "expires_ms": expires_ms,
                "complete": bool(complete), "transport_policy": policy}

    def _encrypt_attachment_metadata(self, metadata):
        primary = self._attachment_transfer_primary(metadata["peer_id"], metadata["run_id"], metadata["reply"],
            metadata["records_hash"], metadata["sha256"], metadata["direction"])
        return self._encrypt(canonical(metadata), "personal_attachment_transfer", primary)

    def _decode_attachment_row(self, row):
        if not row or row[-1] is None:
            raise ValueError("unauthenticated attachment metadata")
        columns = ("peer_id", "run_id", "reply", "records_hash", "sha256", "direction", "size", "mime",
                   "transport_policy", "expires_ms", "complete")
        visible = dict(zip(columns, row[:-1]))
        primary = self._attachment_transfer_primary(visible["peer_id"], visible["run_id"], visible["reply"],
            visible["records_hash"], visible["sha256"], visible["direction"])
        metadata = strict_json(self._decrypt(row[-1], "personal_attachment_transfer", primary))
        expected = self._attachment_metadata(visible["peer_id"], visible["run_id"], bool(visible["reply"]),
            visible["records_hash"], visible["sha256"], visible["direction"], visible["size"], visible["mime"],
            visible["transport_policy"], visible["expires_ms"], bool(visible["complete"]), metadata.get("attachment_id"))
        if metadata != expected or not isinstance(metadata["attachment_id"], str) or not metadata["attachment_id"].strip():
            raise ValueError("tampered attachment metadata")
        return metadata

    def _load_attachment_metadata(self, db, peer_id, run_id, reply, aggregate_hash, digest, direction):
        row = db.execute("SELECT peer_id,run_id,reply,records_hash,sha256,direction,size,mime,transport_policy,expires_ms,complete,metadata FROM personal_attachment_transfer WHERE peer_id=? AND run_id=? AND reply=? AND records_hash=? AND sha256=? AND direction=?",
            (peer_id, run_id, int(reply), aggregate_hash, digest, direction)).fetchone()
        return self._decode_attachment_row(row) if row else None

    def stage_outgoing_attachment(self, peer_id, run_id, reply, aggregate_hash, digest,
                                  mime, raw, transport_policy, expires_ms, attachment_id=None):
        """Snapshot source bytes durably before a descriptor may be advertised."""
        if (transport_policy not in {"any", "wifi_only"} or len(raw) > MAX_ATTACHMENT
                or not raw or hashlib.sha256(raw).hexdigest() != digest or mime_from_magic(raw) != mime):
            raise ValueError("invalid outgoing attachment")
        chunks = ((index, raw[offset:offset + CHUNK_RAW]) for index, offset in
                  enumerate(range(0, len(raw), CHUNK_RAW)))
        self._stage_attachment_chunks(peer_id, run_id, reply, aggregate_hash, digest, "outgoing",
                                      len(raw), mime, chunks, transport_policy, expires_ms, attachment_id or digest)

    def _stage_connection_outgoing_attachments(self, db, peer_id, run_id, aggregate_hash, sources, expires, *, reply):
        if not sources:
            return
        global_count, global_bytes = db.execute(
            "SELECT COUNT(*),COALESCE(SUM(length(payload)),0) FROM personal_attachment_chunk").fetchone()
        run_count, run_bytes = db.execute("SELECT COUNT(DISTINCT sha256),COALESCE(SUM(length(payload)),0) "
            "FROM personal_attachment_chunk WHERE peer_id=? AND run_id=?", (peer_id, run_id)).fetchone()
        active = db.execute("SELECT COUNT(DISTINCT run_id||':'||reply||':'||direction) "
                            "FROM personal_attachment_transfer WHERE peer_id=?", (peer_id,)).fetchone()[0]
        chunks = []
        for item, raw in sources:
            digest = item["sha256"]
            metadata = self._attachment_metadata(peer_id, run_id, reply, aggregate_hash, digest, "outgoing",
                len(raw), item["mime"], "connection_only", expires, False, item["attachment_id"])
            db.execute("INSERT INTO personal_attachment_transfer VALUES(?,?,?,?,?,?,?,?,?,?,0,?)",
                       (peer_id, run_id, int(reply), aggregate_hash, digest, "outgoing", len(raw), item["mime"],
                        "connection_only", expires, self._encrypt_attachment_metadata(metadata)))
            for index, offset in enumerate(range(0, len(raw), CHUNK_RAW)):
                primary = self._attachment_primary(peer_id, run_id, reply, aggregate_hash, digest, index, "outgoing")
                encrypted = self._encrypt(raw[offset:offset + CHUNK_RAW], "personal_attachment_chunk", primary)
                chunks.append((peer_id, run_id, int(reply), aggregate_hash, digest, "outgoing", index, encrypted))
        added = sum(len(row[-1]) for row in chunks)
        if (active >= 4 or run_count + len(sources) > 256 or global_count + len(chunks) > 4096
                or global_bytes + added > 100 * 1024 * 1024 or run_bytes + added > 50 * 1024 * 1024):
            raise ValueError("Connection attachment staging capacity.")
        db.executemany("INSERT INTO personal_attachment_chunk VALUES(?,?,?,?,?,?,?,?)", chunks)

    def stage_incoming_attachment(self, peer_id, run_id, reply, aggregate_hash, digest,
                                  size, mime, index, raw, transport_policy, expires_ms, attachment_id=None, *, db=None):
        if (isinstance(size, bool) or not isinstance(size, int) or not 1 <= size <= MAX_ATTACHMENT
                or mime not in {"image/jpeg", "image/png", "image/webp", "image/gif", "application/pdf"}
                or not re.fullmatch(r"[0-9a-f]{64}", digest) or not re.fullmatch(r"[0-9a-f]{64}", aggregate_hash)
                 or transport_policy not in {"any", "wifi_only", "connection_only"}
                or not 0 <= index < (size + CHUNK_RAW - 1) // CHUNK_RAW or not raw
                or len(raw) != (CHUNK_RAW if index + 1 < (size + CHUNK_RAW - 1) // CHUNK_RAW
                                else size - index * CHUNK_RAW)):
            raise ValueError("invalid incoming attachment chunk")
        self._stage_attachment_chunks(peer_id, run_id, reply, aggregate_hash, digest, "incoming",
                                      size, mime, [(index, raw)], transport_policy, expires_ms, attachment_id or digest, db=db)

    def _stage_attachment_chunks(self, peer_id, run_id, reply, aggregate_hash, digest,
                                 direction, size, mime, chunks, policy, expires_ms, attachment_id, *, db=None):
        indexed = chunks
        with self._open_database(db) as connection:
            if db is None:
                connection.execute("BEGIN IMMEDIATE")
            db = connection
            old_metadata = self._load_attachment_metadata(db, peer_id, run_id, reply, aggregate_hash, digest, direction)
            transfer_exists = old_metadata is not None
            metadata = self._attachment_metadata(peer_id, run_id, reply, aggregate_hash, digest, direction,
                size, mime, policy, old_metadata["expires_ms"] if old_metadata else expires_ms,
                old_metadata["complete"] if old_metadata else False,
                old_metadata["attachment_id"] if old_metadata else attachment_id)
            if old_metadata is not None and old_metadata != metadata:
                raise ValueError("conflicting attachment metadata")
            active = db.execute("SELECT COUNT(DISTINCT run_id||':'||reply||':'||direction) FROM personal_attachment_transfer WHERE peer_id=?", (peer_id,)).fetchone()[0]
            hashes = db.execute("SELECT COUNT(DISTINCT sha256) FROM personal_attachment_transfer WHERE peer_id=? AND run_id=?", (peer_id, run_id)).fetchone()[0]
            used = db.execute("SELECT COALESCE(SUM(length(payload)),0) FROM personal_attachment_chunk").fetchone()[0]
            run_used = db.execute("SELECT COALESCE(SUM(length(payload)),0) FROM personal_attachment_chunk WHERE peer_id=? AND run_id=?", (peer_id, run_id)).fetchone()[0]
            rows = db.execute("SELECT COUNT(*) FROM personal_attachment_chunk").fetchone()[0]
            added = 0
            inserted = 0
            db.execute("INSERT OR IGNORE INTO personal_attachment_transfer VALUES(?,?,?,?,?,?,?,?,?,?,0,?)",
                       (peer_id, run_id, int(reply), aggregate_hash, digest, direction, size, mime, policy,
                        expires_ms, self._encrypt_attachment_metadata(metadata)))
            for index, raw in indexed:
                primary = self._attachment_primary(peer_id, run_id, reply, aggregate_hash, digest, index, direction)
                old = db.execute("SELECT payload FROM personal_attachment_chunk WHERE peer_id=? AND run_id=? AND reply=? AND records_hash=? AND sha256=? AND direction=? AND chunk_index=?",
                    (peer_id, run_id, int(reply), aggregate_hash, digest, direction, index)).fetchone()
                if old:
                    if not hmac.compare_digest(self._decrypt(old[0], "personal_attachment_chunk", primary), raw):
                        raise ValueError("conflicting attachment chunk")
                else:
                    value = self._encrypt(raw, "personal_attachment_chunk", primary)
                    if ((not transfer_exists and (active >= 4 or hashes >= 256)) or rows + inserted + 1 > 4096):
                        raise ValueError("attachment staging limit")
                    if used + added + len(value) > 100 * 1024 * 1024 or run_used + added + len(value) > 50 * 1024 * 1024:
                        raise ValueError("attachment staging capacity")
                    db.execute("INSERT INTO personal_attachment_chunk VALUES(?,?,?,?,?,?,?,?)",
                        (peer_id, run_id, int(reply), aggregate_hash, digest, direction, index, value))
                    added += len(value); inserted += 1

    def register_incoming_attachment(self, peer_id, run_id, reply, aggregate_hash, digest,
                                     size, mime, policy, expires_ms, attachment_id=None, *, db=None):
        if (not 1 <= size <= MAX_ATTACHMENT or mime not in MIMES or policy not in {"any", "wifi_only", "connection_only"}):
            raise ValueError("invalid incoming attachment manifest")
        with (sqlite3.connect(self.database_path) if db is None else contextlib.nullcontext(db)) as connection:
            if db is None:
                connection.execute("BEGIN IMMEDIATE")
            db = connection
            old = self._load_attachment_metadata(db, peer_id, run_id, reply, aggregate_hash, digest, "incoming")
            metadata = self._attachment_metadata(peer_id, run_id, reply, aggregate_hash, digest, "incoming",
                size, mime, policy, old["expires_ms"] if old else expires_ms,
                old["complete"] if old else False, attachment_id or digest)
            if old and old != metadata:
                raise ValueError("conflicting attachment manifest")
            db.execute("INSERT OR IGNORE INTO personal_attachment_transfer VALUES(?,?,?,?,?,?,?,?,?,?,0,?)",
                (peer_id, run_id, int(reply), aggregate_hash, digest, "incoming", size, mime,
                 policy, expires_ms, self._encrypt_attachment_metadata(metadata)))

    def complete_outgoing_attachment(self, peer_id, run_id, reply, aggregate_hash, digest):
        with sqlite3.connect(self.database_path) as db:
            args = (peer_id, run_id, int(reply), aggregate_hash, digest)
            metadata = self._load_attachment_metadata(db, peer_id, run_id, reply, aggregate_hash, digest, "outgoing")
            if not metadata:
                return
            metadata["complete"] = True
            db.execute("UPDATE personal_attachment_transfer SET complete=1,metadata=? WHERE peer_id=? AND run_id=? "
                       "AND reply=? AND records_hash=? AND sha256=? AND direction='outgoing'",
                       (self._encrypt_attachment_metadata(metadata), *args))

    def has_outgoing_attachments(self, peer_id, run_id):
        with sqlite3.connect(self.database_path) as db:
            rows = db.execute("SELECT peer_id,run_id,reply,records_hash,sha256,direction,size,mime,transport_policy,expires_ms,complete,metadata FROM personal_attachment_transfer WHERE peer_id=? AND run_id=? AND direction='outgoing'",
                (peer_id, run_id)).fetchall()
        return any(not self._decode_attachment_row(row)["complete"] for row in rows)

    def complete_connection_attachment(self, peer_id, body, authority, *, db=None, full_content=False):
        run_id, digest, sha = body["run_id"], body["records_hash"], body["sha256"]
        policy = f"connection_only:{authority}:{run_id}"
        with (sqlite3.connect(self.database_path) if db is None else contextlib.nullcontext(db)) as connection:
            if db is None:
                connection.execute("BEGIN IMMEDIATE")
            db = connection
            run = self._personal_run_record(peer_id, run_id, db=db)
            claim = (run or {}).get("connection_content_start")
            if (claim is not None) != full_content:
                raise PermissionError("Connection attachment result does not match its run type.")
            outgoing_reply = "ack_written" in claim if full_content else "connection_start_id" not in (run or {})
            reply = body["reply"]
            metadata = self._load_attachment_metadata(db, peer_id, run_id, reply, digest, sha, "outgoing")
            if (not run or run.get("connection_authority") != authority or run["expires_ms"] <= now_ms()
                    or reply != outgoing_reply or not metadata or metadata["transport_policy"] != "connection_only"
                    or metadata["expires_ms"] <= now_ms()
                    or full_content and metadata["complete"]
                    or any(not self._connection_chunk_receipt(db, peer_id, policy, dict(body, index=index))
                           for index in range(metadata["total_chunks"]))):
                raise PermissionError("Connection attachment result has no completed chunk acknowledgements.")
            if body["state"] == "complete" and body["error"] == "none":
                metadata["complete"] = True
                db.execute("UPDATE personal_attachment_transfer SET complete=1,metadata=? WHERE peer_id=? AND run_id=? "
                           "AND reply=? AND records_hash=? AND sha256=? AND direction='outgoing'",
                           (self._encrypt_attachment_metadata(metadata), peer_id, run_id, int(reply), digest, sha))
                if not full_content:
                    self._release_connection_report(db, peer_id, policy)

    def outgoing_attachment_complete(self, peer_id, run_id, reply, aggregate_hash, digest):
        with sqlite3.connect(self.database_path) as db:
            metadata = self._load_attachment_metadata(db, peer_id, run_id, reply, aggregate_hash, digest, "outgoing")
        return metadata is not None and metadata["complete"] is True

    def begin_local_attachment_index(self, peer_id, run_id, reply):
        key = "personal_local_index:%s:%s:%d" % (peer_id, run_id, int(reply))
        with sqlite3.connect(self.database_path) as db:
            return db.execute("INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)",
                (key, str(now_ms()).encode("ascii"))).rowcount == 1

    def hold_personal_report(self, peer_id, body):
        key = "personal_report:%s:%s" % (peer_id, body["run_id"])
        encrypted = self._encrypt(canonical(body), "personal_report", key)
        with sqlite3.connect(self.database_path) as db:
            db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", (key, encrypted))

    def release_personal_report(self, peer_id, run_id):
        if self.has_outgoing_attachments(peer_id, run_id):
            return None
        key = "personal_report:%s:%s" % (peer_id, run_id)
        with sqlite3.connect(self.database_path) as db:
            row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        if not row:
            return None
        report = strict_json(self._decrypt(row[0], "personal_report", key))
        with sqlite3.connect(self.database_path) as db:
            db.execute("DELETE FROM meta WHERE key=? AND value=?", (key, row[0]))
        return report

    def reuse_staged_attachment(self, peer_id, run_id, reply, aggregate_hash, descriptor,
                                policy, expires_ms):
        """Reuse an exact encrypted local snapshot without exposing it to the domain layer."""
        with sqlite3.connect(self.database_path) as db:
            source = db.execute("SELECT run_id,reply,records_hash,size,mime FROM personal_attachment_transfer "
                "WHERE peer_id=? AND sha256=? AND direction='outgoing' AND expires_ms>? "
                "ORDER BY expires_ms DESC LIMIT 1", (peer_id, descriptor["sha256"], now_ms())).fetchone()
            if not source or source[3:] != (descriptor["size"], descriptor["mime"]):
                return False
            source_metadata = self._load_attachment_metadata(db, peer_id, source[0], bool(source[1]),
                source[2], descriptor["sha256"], "outgoing")
            if not source_metadata:
                return False
            rows = db.execute("SELECT chunk_index,payload FROM personal_attachment_chunk WHERE peer_id=? "
                "AND run_id=? AND reply=? AND records_hash=? AND sha256=? AND direction='outgoing' ORDER BY chunk_index",
                (peer_id, source[0], source[1], source[2], descriptor["sha256"])).fetchall()
        expected = (descriptor["size"] + CHUNK_RAW - 1) // CHUNK_RAW
        if [row[0] for row in rows] != list(range(expected)):
            return False
        self.register_incoming_attachment(peer_id, run_id, reply, aggregate_hash,
            descriptor["sha256"], descriptor["size"], descriptor["mime"], policy, expires_ms,
            descriptor["attachment_id"])
        for index, encrypted in rows:
            old_primary = self._attachment_primary(peer_id, source[0], bool(source[1]),
                source[2], descriptor["sha256"], index, "outgoing")
            raw = self._decrypt(encrypted, "personal_attachment_chunk", old_primary)
            self.stage_incoming_attachment(peer_id, run_id, reply, aggregate_hash,
                descriptor["sha256"], descriptor["size"], descriptor["mime"], index, raw,
                policy, expires_ms, descriptor["attachment_id"])
        return True

    def attachment_missing_ranges(self, peer_id, run_id, reply, aggregate_hash, digest):
        with sqlite3.connect(self.database_path) as db:
            transfer = self._load_attachment_metadata(db, peer_id, run_id, reply, aggregate_hash, digest, "incoming")
            present = {row[0] for row in db.execute("SELECT chunk_index FROM personal_attachment_chunk WHERE peer_id=? AND run_id=? AND reply=? AND records_hash=? AND sha256=? AND direction='incoming'",
                (peer_id, run_id, int(reply), aggregate_hash, digest))}
        if not transfer:
            return []
        missing = [index for index in range(transfer["total_chunks"]) if index not in present]
        ranges = []
        for index in missing:
            if ranges and ranges[-1][1] == index:
                ranges[-1][1] += 1
            else:
                ranges.append([index, index + 1])
        return ranges

    def requested_attachment_chunks(self, peer_id, run_id, reply, aggregate_hash, wants,
                                    transport="wifi", *, connection_bound=False):
        """Scheduler window; callers still perform grant/own-device checks before send."""
        if transport not in {"wifi", "bluetooth"}:
            raise ValueError("invalid transport")
        result = []
        with sqlite3.connect(self.database_path) as db:
            for want in wants:
                digest = want["sha256"]
                metadata = self._load_attachment_metadata(db, peer_id, run_id, reply, aggregate_hash, digest, "outgoing")
                if (not metadata or (metadata["transport_policy"] == "connection_only") != connection_bound
                        or metadata["transport_policy"] == "wifi_only" and transport != "wifi"):
                    continue
                for start, end in want["ranges"]:
                    for index in range(start, end):
                        row = db.execute("SELECT payload FROM personal_attachment_chunk WHERE peer_id=? AND run_id=? AND reply=? AND records_hash=? AND sha256=? AND direction='outgoing' AND chunk_index=?",
                            (peer_id, run_id, int(reply), aggregate_hash, digest, index)).fetchone()
                        if row:
                            primary = self._attachment_primary(peer_id, run_id, reply, aggregate_hash, digest, index, "outgoing")
                            result.append((digest, index, self._decrypt(row[0], "personal_attachment_chunk", primary)))
                        if len(result) == 8:
                            return result
        return result

    def receive_connection_start_attachment(self, peer_id, message, authority):
        kind = message["kind"]
        body = validate_personal_sync_body(kind, message["body"])
        run_id, aggregate = body["run_id"], body["records_hash"]
        policy = f"connection_only:{authority}:{run_id}"
        with sqlite3.connect(self.database_path) as db:
            db.execute("BEGIN IMMEDIATE")
            now = now_ms()
            run = self._personal_run_record(peer_id, run_id, db=db)
            if (not run or run.get("connection_authority") != authority or run.get("connection_start_accepted") is not True
                    or "finished_ms" in run or run["expires_ms"] <= now or message["expires_ms"] <= now or body["reply"]):
                raise PermissionError("Initial attachment does not match its connection run.")
            if db.execute("SELECT 1 FROM outbox WHERE peer_id=? AND transport_policy=? "
                          "AND kind IN ('personal_sync.batch','personal_sync.attachment_chunk')", (peer_id, policy)).fetchone():
                raise PermissionError("Initial attachment is waiting for current acknowledgements.")
            frames = []
            if kind == "personal_sync.attachment_request":
                count = sum(end - start for item in body["wants"] for start, end in item["ranges"])
                if not 1 <= count <= 8:
                    raise PermissionError("Initial attachment must request one bounded window.")
                for item in body["wants"]:
                    sha = item["sha256"]
                    transfer = self._load_attachment_metadata(db, peer_id, run_id, False, aggregate, sha, "outgoing")
                    if (not transfer or transfer["transport_policy"] != "connection_only" or transfer["complete"]
                            or transfer["expires_ms"] <= now):
                        raise PermissionError("No initial original matches this window.")
                    for start, end in item["ranges"]:
                        if end > transfer["total_chunks"]:
                            raise PermissionError("Initial attachment range is outside the saved original.")
                        for index in range(start, end):
                            row = db.execute("SELECT payload FROM personal_attachment_chunk WHERE peer_id=? AND run_id=? "
                                             "AND reply=0 AND records_hash=? AND sha256=? AND direction='outgoing' AND chunk_index=?",
                                             (peer_id, run_id, aggregate, sha, index)).fetchone()
                            if not row:
                                raise PermissionError("Initial original chunk is no longer available.")
                            primary = self._attachment_primary(peer_id, run_id, False, aggregate, sha, index, "outgoing")
                            raw = self._decrypt(row[0], "personal_attachment_chunk", primary)
                            chunk = {"format": 2, "run_id": run_id, "reply": False, "records_hash": aggregate,
                                     "sha256": sha, "index": index, "data": base64.b64encode(raw).decode("ascii")}
                            frames.append(self.queue(peer_id, "personal_sync.attachment_chunk", chunk, DAY_MS,
                                "connection_only", connection_authority=authority, db=db))
            elif kind == "personal_sync.attachment_result" and body["state"] == "complete" and body["error"] == "none":
                self.complete_connection_attachment(peer_id, body, authority, db=db)
            else:
                raise PermissionError("Unsupported completion for an initial connection attachment.")
            self.remember_message(peer_id, message, "accepted", "none", db=db)
            return frames

    def verify_incoming_attachment(self, peer_id, run_id, reply, aggregate_hash, digest, sink, *, db=None, mark_complete=True):
        """Stream a complete file into sink while checking size, hash and magic."""
        with self._open_database(db) as connection:
            if db is None:
                connection.execute("BEGIN IMMEDIATE")
            db = connection
            transfer = self._load_attachment_metadata(db, peer_id, run_id, reply, aggregate_hash, digest, "incoming")
            rows = db.execute("SELECT chunk_index,payload FROM personal_attachment_chunk WHERE peer_id=? AND run_id=? AND reply=? AND records_hash=? AND sha256=? AND direction='incoming' ORDER BY chunk_index",
                (peer_id, run_id, int(reply), aggregate_hash, digest)).fetchall()
            if not transfer or [index for index, _ in rows] != list(range(transfer["total_chunks"])):
                return False
            hasher, total, prefix = hashlib.sha256(), 0, bytearray()
            for index, payload in rows:
                primary = self._attachment_primary(peer_id, run_id, reply, aggregate_hash, digest, index, "incoming")
                raw = self._decrypt(payload, "personal_attachment_chunk", primary)
                if len(prefix) < 16:
                    prefix.extend(raw[:16 - len(prefix)])
                hasher.update(raw)
                total += len(raw)
                if sink is not None:
                    sink.write(raw)
            valid = total == transfer["size"] and hasher.hexdigest() == digest and mime_from_magic(bytes(prefix)) == transfer["mime"]
            if valid and mark_complete:
                transfer["complete"] = True
                db.execute("UPDATE personal_attachment_transfer SET complete=1,metadata=? WHERE peer_id=? AND run_id=? AND reply=? AND records_hash=? AND sha256=? AND direction='incoming'",
                    (self._encrypt_attachment_metadata(transfer), peer_id, run_id, int(reply), aggregate_hash, digest))
            return valid

    def _personal_run_record(self, peer_id, run_id, *, db=None):
        key = "personal_run:%s:%s" % (peer_id, run_id)
        with self._open_database(db) as connection:
            row = connection.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        if not row:
            return None
        stored = strict_json(self._decrypt(row[0], "personal_run", key))
        if (not isinstance(stored, dict) or set(stored) - {"body", "created_ms", "expires_ms", "finished_ms", "connection_authority",
                                                         "connection_start_id", "connection_start_accepted", "connection_content_start"}
                or set(stored) < {"body", "created_ms", "expires_ms"}
                or not isinstance(stored["body"], dict) or stored["body"].get("run_id") != run_id
                or not valid_timestamp(stored["created_ms"]) or not valid_timestamp(stored["expires_ms"])
                or stored["expires_ms"] <= stored["created_ms"]):
            raise ValueError("invalid durable personal sync run")
        trigger = stored["body"].get("trigger")
        if (trigger not in personal_sync_contract.SYNC_TRIGGERS
                or (trigger == personal_sync_contract.AUTO_CONNECTION_TRIGGER) != ("connection_authority" in stored)
                or ("connection_authority" in stored and (not isinstance(stored["connection_authority"], str)
                    or not re.fullmatch(r"[0-9a-f]{64}", stored["connection_authority"])))):
            raise ValueError("invalid durable personal sync policy")
        if ("connection_start_id" in stored) != ("connection_start_accepted" in stored) or (
                "connection_start_id" in stored and (trigger != personal_sync_contract.AUTO_CONNECTION_TRIGGER
                    or not valid_uuid(stored["connection_start_id"], 4) or type(stored["connection_start_accepted"]) is not bool)):
            raise ValueError("invalid connection start receipt")
        if "connection_content_start" in stored:
            claim = stored["connection_content_start"]
            if (trigger != personal_sync_contract.AUTO_CONNECTION_TRIGGER or "connection_start_id" in stored
                    or not isinstance(claim, dict) or set(claim) - {"batch_expires_ms", "application", "report_received",
                        "initial_projection"} not in ({"frame", "ack_written"}, {"frame", "ack_received"})
                    or not isinstance(claim["frame"], dict) or type(claim.get("ack_written", claim.get("ack_received"))) is not bool
                    or claim["frame"].get("kind") != personal_sync_contract.CONNECTION_DATA_KIND
                    or not valid_uuid(claim["frame"].get("message_id"), 4)
                    or claim["frame"].get("expires_ms") != stored["expires_ms"]
                    or ("batch_expires_ms" in claim and (not valid_timestamp(claim["batch_expires_ms"]) or
                        not stored["created_ms"] < claim["batch_expires_ms"] <= stored["expires_ms"]))
                    or personal_sync_contract.validate_connection_data(claim["frame"].get("body"))["body"] != stored["body"]):
                raise ValueError("invalid full/import connection start receipt")
            initial = claim.get("initial_projection")
            if "initial_projection" in claim:
                if (not claim.get("ack_received") or not isinstance(initial, dict) or set(initial) != {"before", "after"}):
                    raise ValueError("invalid full/import initial projection receipt")
                before = self._connection_saved_book_receipt(initial["before"])
                after = self._connection_saved_book_receipt(initial["after"])
                if (after["book_source"] != before["book_source"] or after["sequence"] != before["sequence"] + 1
                        or after["sha256"] == before["sha256"]):
                    raise ValueError("invalid full/import initial projection transition")
            if "application" in claim:
                saved = claim["application"]
                if (not isinstance(saved, dict) or
                        set(saved) - {"no_write", "projection_after"} != {"message_id", "token", "before", "after"}
                        or ("no_write" in saved and saved["no_write"] is not True)
                        or not valid_uuid(saved["message_id"], 4) or not isinstance(saved["token"], str) or
                        len(unb64(saved["token"], 32)) != 32):
                    raise ValueError("invalid full/import connection application receipt")
                points = ("before", "after", "projection_after") if "projection_after" in saved else ("before", "after")
                for point in points:
                    self._connection_saved_book_receipt(saved[point])
                before, after = saved["before"], saved["after"]
                if initial and initial["after"] != before:
                    raise ValueError("the full/import reply does not continue its initial projection")
                if saved.get("no_write"):
                    valid_transition = before == after
                else:
                    valid_transition = (after["book_source"] == before["book_source"] and
                                        after["sequence"] == before["sequence"] + 1)
                if not valid_transition:
                    raise ValueError("invalid full/import connection saved book transition")
                if "projection_after" in saved:
                    projected = saved["projection_after"]
                    if (not saved.get("no_write") or not claim.get("ack_written") or projected["book_source"] != after["book_source"]
                            or projected["sequence"] != after["sequence"] + 1 or projected["sha256"] == after["sha256"]):
                        raise ValueError("invalid full/import reply projection transition")
            if "report_received" in claim:
                report = claim["report_received"]
                if (not claim.get("ack_received") or "application" not in claim or not isinstance(report, dict)
                        or report.get("kind") != personal_sync_contract.CONNECTION_DATA_KIND
                        or not valid_uuid(report.get("message_id"), 4)
                        or personal_sync_contract.validate_connection_data(report.get("body"))["kind"] != "personal_sync.report"
                        or report["body"]["body"]["run_id"] != run_id):
                    raise ValueError("invalid full/import report receipt")
        return stored

    @staticmethod
    def _connection_saved_book_receipt(book):
        if (not isinstance(book, dict) or set(book) != {"book_source", "sequence", "sha256"}
                or not all(isinstance(book[field], str) and re.fullmatch(r"[0-9a-f]{64}", book[field])
                           for field in ("book_source", "sha256"))
                or type(book["sequence"]) is not int or book["sequence"] <= 0):
            raise ValueError("invalid full/import connection saved book")
        return book

    def remember_connection_content_start(self, peer_id, frame, authority, require_current, *, outgoing=False, confirmed=False):
        """Store the exact initial frame and run together, apart from scope and legacy receipts."""
        request = frame["body"]["body"]
        run_id = request["run_id"]
        key = "personal_run:%s:%s" % (peer_id, run_id)
        receipt = "ack_received" if outgoing else "ack_written"
        with self._open_database() as db:
            db.execute("BEGIN IMMEDIATE")
            require_current()
            now = now_ms()
            stored = self._personal_run_record(peer_id, run_id, db=db)
            if stored is not None:
                claim = stored.get("connection_content_start")
                if (not claim or receipt not in claim or claim["frame"] != frame or stored.get("connection_authority") != authority
                        or claim.get("batch_expires_ms", stored["expires_ms"]) <= now or stored.get("finished_ms")):
                    raise PermissionError("The run is not this connection content start.")
                if confirmed and not claim[receipt]:
                    claim[receipt] = True
                    db.execute("UPDATE meta SET value=? WHERE key=?",
                        (self._encrypt(canonical(stored), "personal_run", key), key))
                require_current()
                return "duplicate"
            if confirmed or frame["expires_ms"] <= now:
                raise PermissionError("An ACK cannot create a run.")
            stored = {"body": request, "created_ms": now, "expires_ms": frame["expires_ms"],
                      "connection_authority": authority,
                      "connection_content_start": {"frame": frame, receipt: False}}
            db.execute("INSERT INTO meta(key,value) VALUES(?,?)",
                (key, self._encrypt(canonical(stored), "personal_run", key)))
            require_current()
            return "accepted"

    def remember_personal_run(self, peer_id, body, claimed_expires_ms=None, *, db=None):
        if body.get("trigger") == personal_sync_contract.AUTO_CONNECTION_TRIGGER:
            raise ValueError("connection automation requires an authenticated run binding")
        if db is None:
            with sqlite3.connect(self.database_path) as connection:
                connection.execute("BEGIN IMMEDIATE")
                return self.remember_personal_run(peer_id, body, claimed_expires_ms, db=connection)
        key = "personal_run:%s:%s" % (peer_id, body["run_id"])
        existing = self._personal_run_record(peer_id, body["run_id"], db=db)
        if existing:
            if existing["body"] != body:
                raise ValueError("conflicting personal sync run")
            if claimed_expires_ms is not None and claimed_expires_ms > existing["expires_ms"]:
                raise ValueError("personal sync run lifetime extension")
            return
        created = now_ms()
        expires = created + DAY_MS
        if claimed_expires_ms is not None:
            if not valid_timestamp(claimed_expires_ms) or claimed_expires_ms <= created:
                raise ValueError("expired personal sync run")
            expires = min(expires, claimed_expires_ms)
        value = self._encrypt(canonical({"body": body, "created_ms": created,
            "expires_ms": expires}), "personal_run", key)
        db.execute("INSERT INTO meta(key,value) VALUES(?,?)", (key, value))

    def remember_scoped_run(self, peer_id, expected_public, request, reference, claimed_expires_ms, *,
                            connection_authority=None, start_id=None, db=None):
        """Atomically bind the ordinary run to the current paired content preference.

        Current-connection scope evidence is checked by the service before calling;
        this persisted record cannot reconstruct that evidence after reconnect.
        """
        validate_personal_sync_body("personal_sync.request", request)
        connection_automation = request["trigger"] == personal_sync_contract.AUTO_CONNECTION_TRIGGER
        if (connection_automation != (connection_authority is not None)
                or (connection_automation and (not isinstance(connection_authority, str)
                    or not re.fullmatch(r"[0-9a-f]{64}", connection_authority)))):
            raise PermissionError("Invalid connection automation authority.")
        if request.get("format") not in (3, 14):
            raise ValueError("scoped runs require record format 3 or 14")
        content_scope_contract.validate_reference(reference)
        shared_key, local = self._shared_settings_binding(peer_id, expected_public)
        run_id = request["run_id"]
        run_key = "personal_run:%s:%s" % (peer_id, run_id)
        scope_key = "personal_scope:%s:%s" % (peer_id, run_id)
        now = now_ms()
        if not valid_timestamp(claimed_expires_ms) or claimed_expires_ms <= now:
            raise ValueError("expired scoped run")
        if start_id is not None and (not connection_automation or not valid_uuid(start_id, 4) or db is None):
            raise ValueError("invalid original connection request")
        with self._open_database(db) as connection:
            if db is None:
                connection.execute("BEGIN IMMEDIATE")
            db = connection
            row = db.execute("SELECT value FROM meta WHERE key=?", (shared_key,)).fetchone()
            if row is None:
                raise PermissionError("shared preferences unavailable")
            settings = strict_json(self._decrypt(row[0], "shared_settings", shared_key))
            shared_sync_contract.scoped(settings, local, peer_id)
            if shared_sync_contract.effective(settings).get("content_mode") != "phone_scope":
                raise PermissionError("current content mode is not scoped")
            # Time changes must not invalidate a note/task membership run.
            policy = hashlib.sha256(canonical(settings["settings"]["content_mode"])).hexdigest()
            binding = {"peer_key": expected_public, "local_actor": local, "scope": reference, "content_policy": policy}
            existing_run = db.execute("SELECT value FROM meta WHERE key=?", (run_key,)).fetchone()
            existing_scope = db.execute("SELECT value FROM meta WHERE key=?", (scope_key,)).fetchone()
            if bool(existing_run) != bool(existing_scope):
                raise ValueError("run identity cannot change between scoped and legacy")
            if existing_run:
                stored_run = strict_json(self._decrypt(existing_run[0], "personal_run", run_key))
                stored_scope = strict_json(self._decrypt(existing_scope[0], "personal_scope", scope_key))
                if stored_run.get("connection_authority") != connection_authority or start_id is not None or "connection_start_id" in stored_run:
                    raise PermissionError("Connection automation run belongs to another session.")
                if (stored_run.get("body") != request or stored_scope != binding or
                        stored_run.get("expires_ms", 0) <= now or claimed_expires_ms > stored_run["expires_ms"]):
                    raise ValueError("conflicting or expired scoped run")
                return
            run = {"body": request, "created_ms": now, "expires_ms": min(now + DAY_MS, claimed_expires_ms)}
            if connection_automation:
                run["connection_authority"] = connection_authority
            if start_id is not None:
                run.update(connection_start_id=start_id, connection_start_accepted=False)
            self._shared_settings_binding(peer_id, expected_public)
            db.execute("INSERT INTO meta(key,value) VALUES(?,?)", (run_key, self._encrypt(canonical(run), "personal_run", run_key)))
            db.execute("INSERT INTO meta(key,value) VALUES(?,?)", (scope_key, self._encrypt(canonical(binding), "personal_scope", scope_key)))

    def scoped_run_reference(self, peer_id, expected_public, run_id):
        shared_key, local = self._shared_settings_binding(peer_id, expected_public)
        scope_key = "personal_scope:%s:%s" % (peer_id, run_id)
        with self._open_database() as db:
            row = db.execute("SELECT value FROM meta WHERE key=?", (scope_key,)).fetchone()
            if row is None:
                return None
            stored = strict_json(self._decrypt(row[0], "personal_scope", scope_key))
            if set(stored) != {"peer_key", "local_actor", "scope", "content_policy"}:
                raise ValueError("invalid scoped run binding")
            content_scope_contract.validate_reference(stored["scope"])
            settings_row = db.execute("SELECT value FROM meta WHERE key=?", (shared_key,)).fetchone()
            if settings_row is None:
                raise PermissionError("shared preferences unavailable")
            settings = strict_json(self._decrypt(settings_row[0], "shared_settings", shared_key))
        shared_sync_contract.scoped(settings, local, peer_id)
        run = self._personal_run_record(peer_id, run_id)
        if (stored["peer_key"] != expected_public or stored["local_actor"] != local or
                shared_sync_contract.effective(settings).get("content_mode") != "phone_scope" or
                stored["content_policy"] != hashlib.sha256(canonical(settings["settings"]["content_mode"])).hexdigest() or
                run is None or run["expires_ms"] <= now_ms()):
            raise PermissionError("scoped run is no longer current")
        return stored["scope"]

    def active_auto_run(self, peer_id, *, connection_authority=None):
        key = "personal_active_auto:" + peer_id
        with self._open_database() as db:
            row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
            runs = db.execute("SELECT key,value FROM meta WHERE key LIKE ?",
                              ("personal_run:%s:%%" % peer_id,)).fetchall()
        if row:
            marker = strict_json(self._decrypt(row[0], "personal_active_auto", key))
            if marker.get("expires_ms", 0) > now_ms():
                return marker["run_id"]
        for run_key, encrypted in runs:
            stored = strict_json(self._decrypt(encrypted, "personal_run", run_key))
            body = stored.get("body", stored)
            if ((body.get("trigger") == "auto_wifi" or
                    (connection_authority is not None and body.get("trigger") == personal_sync_contract.AUTO_CONNECTION_TRIGGER
                     and stored.get("connection_authority") == connection_authority)) and not stored.get("finished_ms")
                    and stored.get("expires_ms", 0) > now_ms()):
                return body["run_id"]
        return ""

    def set_active_auto_run(self, peer_id, run_id):
        key = "personal_active_auto:" + peer_id
        created = now_ms()
        value = self._encrypt(canonical({"run_id": run_id, "created_ms": created,
            "expires_ms": created + DAY_MS}), "personal_active_auto", key)
        with sqlite3.connect(self.database_path) as db:
            db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", (key, value))

    def finish_auto_run(self, peer_id, run_id):
        run_key = "personal_run:%s:%s" % (peer_id, run_id)
        with sqlite3.connect(self.database_path) as db:
            row = db.execute("SELECT value FROM meta WHERE key=?", (run_key,)).fetchone()
            if row:
                stored = strict_json(self._decrypt(row[0], "personal_run", run_key))
                if "body" in stored:
                    stored["finished_ms"] = now_ms()
                    db.execute("UPDATE meta SET value=? WHERE key=?", (
                        self._encrypt(canonical(stored), "personal_run", run_key), run_key))
            db.execute("DELETE FROM meta WHERE key=?", ("personal_active_auto:" + peer_id,))

    def personal_run(self, peer_id, run_id):
        stored = self._personal_run_record(peer_id, run_id)
        return stored["body"] if stored else {}

    def commit_personal_batch(self, peer_id, message_id, token, *, actor_intents=None, connection_messages=None,
                              connection_attachments=None):
        if not all(isinstance(value, str) and value for value in (peer_id, message_id, token)):
            raise ValueError("invalid personal commit token")
        with sqlite3.connect(self.database_path) as db:
            identity = db.execute("SELECT run_id,reply FROM personal_batch WHERE peer_id=? AND message_id=? "
                "AND commit_token=?", (peer_id, message_id, token)).fetchone()
            if not identity:
                return peer_id, []
            run_id, reply = identity
            rows = db.execute("SELECT sequence,payload FROM personal_batch WHERE peer_id=? AND run_id=? AND reply=? "
                "AND commit_token=? ORDER BY sequence", (peer_id, run_id, reply, token)).fetchall()
        messages = []
        for sequence, payload in rows:
            primary = "%s:%s:%d:%d" % (peer_id, run_id, reply, sequence)
            messages.append(strict_json(self._decrypt(payload, "personal_batch", primary)))
        if (not messages or [row[0] for row in rows] != list(range(len(rows))) or
                not messages[-1]["body"]["last"] or messages[-1]["message_id"] != message_id or
                any(item["body"]["last"] for item in messages[:-1]) or
                any(item["kind"] == personal_sync_contract.CONNECTION_DATA_KIND for item in messages) or
                any(item["expires_ms"] <= now_ms() for item in messages)):
            return peer_id, []
        with sqlite3.connect(self.database_path) as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT COUNT(*) FROM personal_batch WHERE peer_id=? AND run_id=? AND reply=? "
                "AND commit_token=?", (peer_id, run_id, reply, token)).fetchone()[0]
            if current != len(messages):
                return peer_id, []
            if connection_messages is not None:
                outgoing, authority = connection_messages
                stored = self._personal_run_record(peer_id, run_id, db=db)
                if (reply and any(item["kind"] != "personal_sync.attachment_result" for item in outgoing)
                        or actor_intents is not None or not stored or stored.get("connection_authority") != authority):
                    raise PermissionError("Connection batch reply does not match its stored run.")
                if connection_attachments is not None:
                    reply_hash, sources = connection_attachments
                    if reply:
                        raise PermissionError("An incoming reply cannot start another attachment transfer.")
                    self._stage_connection_outgoing_attachments(db, peer_id, run_id, reply_hash, sources,
                                                                stored["expires_ms"], reply=True)
                items = [(item, self._encrypt(canonical(item), "outbox", item["message_id"])) for item in outgoing]
                used = db.execute("SELECT COALESCE(SUM(length(payload)),0) FROM outbox").fetchone()[0]
                if used + sum(len(encrypted) for _item, encrypted in items) > 50 * 1024 * 1024:
                    raise RuntimeError("connection reply staging capacity")
                for item, encrypted in items:
                    db.execute("INSERT INTO outbox(message_id,peer_id,kind,created_ms,expires_ms,payload,attempts,next_attempt_ms,last_error,transport_policy) "
                               "VALUES(?,?,?,?,?,?,0,?,'',?)",
                               (item["message_id"], peer_id, item["kind"], item["created_ms"], item["expires_ms"],
                                encrypted, item["expires_ms"] if item["kind"] == "personal_sync.report" else item["created_ms"],
                                f"connection_only:{authority}:{run_id}"))
            # A native actor must consume exactly its reviewed intents in the
            # same core transaction as its saved batch. No partial acceptance
            # or successful deletion receipt can survive a stale/foreign token.
            if actor_intents is not None or (personal_actor_contract.is_storage_peer(peer_id) and not reply):
                if (peer_id != personal_actor_contract.storage_peer(run_id) or reply or
                        actor_intents is not None and (not isinstance(actor_intents, list) or len(actor_intents) > 256)):
                    raise ValueError("invalid_actor_commit_intents")
                expected = [] if actor_intents is None else actor_intents
                if any(not isinstance(item, (list, tuple)) or len(item) != 2 or
                        any(not isinstance(value, str) or not value for value in item) for item in expected):
                    raise ValueError("invalid_actor_commit_intents")
                expected = [tuple(item) for item in expected]
                if len({item[0] for item in expected}) != len(expected):
                    raise ValueError("duplicate_actor_commit_intents")
                staged = db.execute("SELECT message_id,commit_token,payload,expires_ms FROM personal_domain WHERE peer_id=?",
                                    (peer_id,)).fetchall()
                seen = now_ms()
                if ({(row[0], row[1]) for row in staged} != set(expected) or any(
                        row[3] <= seen or strict_json(self._decrypt(row[2], "personal_domain", row[0]))["body"]["run_id"] != run_id
                        for row in staged)):
                    return peer_id, []
                for intent_id, intent_token in expected:
                    if not self._commit_personal_domain_in_transaction(db, peer_id, intent_id, intent_token, seen):
                        raise PermissionError("actor_commit_intent_changed")
            db.execute("UPDATE inbox SET state='accepted' WHERE peer_id=? AND message_id IN (%s)" %
                ",".join("?" for _ in messages), (peer_id, *[item["message_id"] for item in messages]))
            applied_key = "personal_applied:%s:%s:%d" % (peer_id, run_id, reply)
            applied = self._encrypt(canonical({"commit_token": token, "applied_ms": now_ms()}),
                                    "personal_applied", applied_key)
            db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", (applied_key, applied))
            db.execute("DELETE FROM personal_batch WHERE peer_id=? AND run_id=? AND reply=? AND commit_token=?",
                       (peer_id, run_id, reply, token))
        return peer_id, [message["message_id"] for message in messages]

    def completed_incoming_for_batch(self, peer_id, message_id, token):
        with sqlite3.connect(self.database_path) as db:
            identity = db.execute("SELECT run_id,reply FROM personal_batch WHERE peer_id=? AND message_id=? "
                "AND commit_token=?", (peer_id, message_id, token)).fetchone()
            if not identity:
                return []
            rows = db.execute("SELECT peer_id,run_id,reply,records_hash,sha256,direction,size,mime,transport_policy,expires_ms,complete,metadata FROM personal_attachment_transfer WHERE peer_id=? AND run_id=? AND reply=? AND direction='incoming'",
                (peer_id, identity[0], identity[1])).fetchall()
            return [(identity[0], bool(identity[1]), metadata["records_hash"], metadata["sha256"])
                    for row in rows for metadata in [self._decode_attachment_row(row)] if metadata["complete"]]

    def has_personal_batch(self, peer_id, message_id, token):
        with sqlite3.connect(self.database_path) as db:
            return db.execute("SELECT 1 FROM personal_batch WHERE peer_id=? AND message_id=? "
                              "AND commit_token=?", (peer_id, message_id, token)).fetchone() is not None

    def ready_personal_batches(self):
        with sqlite3.connect(self.database_path) as db:
            groups = db.execute("SELECT peer_id,run_id,reply,MAX(sequence) FROM personal_batch GROUP BY peer_id,run_id,reply").fetchall()
        ready = []
        for peer_id, run_id, reply, sequence in groups:
            primary = "%s:%s:%d:%d" % (peer_id, run_id, reply, sequence)
            with sqlite3.connect(self.database_path) as db:
                row = db.execute("SELECT payload FROM personal_batch WHERE peer_id=? AND run_id=? AND reply=? AND sequence=?",
                    (peer_id, run_id, reply, sequence)).fetchone()
            if row:
                try:
                    message = strict_json(self._decrypt(row[0], "personal_batch", primary))
                    if message["kind"] == personal_sync_contract.CONNECTION_DATA_KIND:
                        continue  # Full/import batches require their own original-reader apply path.
                    aggregate = self.stage_personal_batch(peer_id, message)
                except _AttachmentManifestConflict:
                    # Keep old conflicting rows for expiry without replaying them.
                    continue
                if aggregate:
                    ready.append((peer_id, aggregate))
        return ready

    def dedupe_result(self, peer_id, message_id):
        with self._open_database() as db:
            row = db.execute("SELECT d.result,d.error,i.kind FROM dedupe d LEFT JOIN inbox i "
                             "ON d.peer_id=i.peer_id AND d.message_id=i.message_id WHERE d.peer_id=? AND d.message_id=?",
                             (peer_id, message_id)).fetchone()
        if row and row[2] == personal_sync_contract.CONNECTION_DATA_KIND:
            # The original-reader stage has its own exact replay check.
            return "rejected", "invalid_schema"
        return tuple(row[:2]) if row else None

    def received_matches(self, peer_id, message):
        with self._open_database() as db:
            row = db.execute("SELECT payload FROM inbox WHERE peer_id=? AND message_id=?",
                             (peer_id, message["message_id"])).fetchone()
        return bool(row and strict_json(self._decrypt(row[0], "inbox", message["message_id"])) == message)

    def remember_result(self, peer_id, message_id, result, error):
        with sqlite3.connect(self.database_path) as db:
            db.execute("INSERT OR REPLACE INTO dedupe VALUES(?,?,?,?,?)",
                        (message_id, peer_id, result, error, int(time.time() * 1000)))

    def remember_message(self, peer_id, message, result, error, *, db=None):
        if is_reserved_ephemeral_phone_control(message):
            raise ValueError('ephemeral phone controls cannot enter persistent replay history')
        if message.get("kind") == "device_status.report":
            message = dict(message, body=without_device_identifiers(message["body"]))
        seen = now_ms()
        encrypted = self._encrypt(canonical(message), "inbox", message["message_id"])
        with self._open_database(db) as connection:
            if db is None:
                connection.execute("BEGIN IMMEDIATE")
            db = connection
            db.execute("INSERT OR REPLACE INTO inbox VALUES(?,?,?,?,?,?,?)",
                       (message["message_id"], peer_id, message["kind"], seen,
                        message["expires_ms"], encrypted, result))
            db.execute("INSERT OR REPLACE INTO dedupe VALUES(?,?,?,?,?)",
                        (message["message_id"], peer_id, result, error, seen))

    def receive_connection_report(self, peer_id, message, authority):
        body = validate_personal_sync_body("personal_sync.report", message["body"])
        run_id = body["run_id"]
        run_key = f"personal_run:{peer_id}:{run_id}"
        applied_key = f"personal_applied:{peer_id}:{run_id}:1"
        with sqlite3.connect(self.database_path) as db:
            db.execute("BEGIN IMMEDIATE")
            run = self._personal_run_record(peer_id, run_id, db=db)
            now = now_ms()
            if (not run or run.get("connection_authority") != authority or
                    run.get("connection_start_accepted") is not True or run["expires_ms"] <= now or
                    message["expires_ms"] <= now or run["body"]["trigger"] != body["trigger"] or
                    run["body"]["format"] != body["format"] or body["state"] != "complete" or body["error"] != "none"):
                raise PermissionError("Connection report does not match its original start.")
            existing = db.execute("SELECT state,payload FROM inbox WHERE peer_id=? AND message_id=?",
                                  (peer_id, message["message_id"])).fetchone()
            if existing:
                if (existing[0] == "accepted" and "finished_ms" in run and
                        strict_json(self._decrypt(existing[1], "inbox", message["message_id"])) == message):
                    return "duplicate"
                raise ValueError("Conflicting connection report receipt.")
            policy = f"connection_only:{authority}:{run_id}"
            if ("finished_ms" in run or db.execute("SELECT 1 FROM outbox WHERE peer_id=? AND transport_policy=?",
                                                   (peer_id, policy)).fetchone()
                    or db.execute("SELECT 1 FROM personal_attachment_transfer WHERE peer_id=? AND run_id=? "
                                  "AND direction='outgoing' AND complete=0", (peer_id, run_id)).fetchone()):
                raise PermissionError("Connection report still has outstanding data.")
            applied = db.execute("SELECT value FROM meta WHERE key=?", (applied_key,)).fetchone()
            if not applied:
                raise PermissionError("Connection reply has no saved book receipt.")
            proof = strict_json(self._decrypt(applied[0], "personal_applied", applied_key))
            if (set(proof) != {"commit_token", "applied_ms"} or
                    len(unb64(proof["commit_token"], 32)) != 32 or
                    not valid_timestamp(proof["applied_ms"]) or
                    not run["created_ms"] <= proof["applied_ms"] < run["expires_ms"]):
                raise PermissionError("Connection reply save receipt changed.")
            run["finished_ms"] = now
            db.execute("UPDATE meta SET value=? WHERE key=?",
                       (self._encrypt(canonical(run), "personal_run", run_key), run_key))
            self.remember_message(peer_id, message, "accepted", "none", db=db)
            return "accepted"

    def cleanup(self):
        now = now_ms()
        expired_runs = []
        retired_connection_runs = set()
        with self._open_database() as db:
            partial = db.execute("SELECT DISTINCT peer_id,run_id FROM personal_batch WHERE expires_ms<=?", (now,)).fetchall()
            db.execute("DELETE FROM outbox WHERE expires_ms<=?", (now,))
            db.execute("DELETE FROM inbox WHERE received_ms<?", (now - 30 * DAY_MS,))
            db.execute("DELETE FROM inbox WHERE kind='selected_notifications_readonly.event' "
                       "AND received_ms<?",
                       (now - EVENT_RETENTION_MS,))
            db.execute("DELETE FROM dedupe WHERE seen_ms<?", (now - 90 * DAY_MS,))
            db.execute("DELETE FROM personal_batch WHERE expires_ms<=? OR received_ms<?", (now, now - DAY_MS))
            db.execute("DELETE FROM personal_domain WHERE expires_ms<=? OR received_ms<?", (now, now - DAY_MS))
            db.execute("DELETE FROM time_batch WHERE expires_ms<=?", (now,))
            db.execute("DELETE FROM personal_attachment_chunk WHERE EXISTS (SELECT 1 FROM personal_attachment_transfer t WHERE t.peer_id=personal_attachment_chunk.peer_id AND t.run_id=personal_attachment_chunk.run_id AND t.reply=personal_attachment_chunk.reply AND t.records_hash=personal_attachment_chunk.records_hash AND t.sha256=personal_attachment_chunk.sha256 AND t.direction=personal_attachment_chunk.direction AND t.expires_ms<=?)", (now,))
            db.execute("DELETE FROM personal_attachment_transfer WHERE expires_ms<=?", (now,))
            db.execute("DELETE FROM command_effect WHERE first_seen_ms<?", (now - 90 * DAY_MS,))
            for table, order, limit in (("inbox", "received_ms", 10000),
                                        ("command_effect", "first_seen_ms", 100000)):
                db.execute("DELETE FROM %s WHERE rowid IN (SELECT rowid FROM %s ORDER BY %s "
                           "DESC LIMIT -1 OFFSET ?)" % (table, table, order), (limit,))
            peers = [row[0] for row in db.execute("SELECT DISTINCT peer_id FROM dedupe")]
            for peer_id in peers:
                db.execute("DELETE FROM dedupe WHERE rowid IN (SELECT rowid FROM dedupe "
                           "WHERE peer_id=? ORDER BY seen_ms DESC LIMIT -1 OFFSET 100000)",
                           (peer_id,))
            request_rows = db.execute("SELECT key,value FROM meta WHERE key LIKE 'status_request:%'").fetchall()
            for key, value in request_rows:
                try:
                    expired = strict_json(self._decrypt(value, "status_request", key))[
                        "expires_ms"] + CLOCK_SKEW_MS < now
                except Exception:
                    expired = True
                if expired:
                    db.execute("DELETE FROM meta WHERE key=?", (key,))
            for key, encrypted in db.execute("SELECT key,value FROM meta WHERE key LIKE 'personal_proposal_kind:%'").fetchall():
                try:
                    expired = strict_json(self._decrypt(encrypted, "personal_proposal_kind", key)).get("expires_ms", 0) <= now
                except Exception:
                    expired = True
                if expired:
                    db.execute("DELETE FROM meta WHERE key=?", (key,))
            for key, encrypted in db.execute("SELECT key,value FROM meta WHERE key LIKE 'personal_connection_chunk:%'").fetchall():
                try:
                    expired = strict_json(self._decrypt(encrypted, "personal_connection_chunk", key)).get("expires_ms", 0) <= now
                except ValueError:
                    expired = True
                if expired:
                    db.execute("DELETE FROM meta WHERE key=?", (key,))
            db.execute("DELETE FROM meta WHERE key LIKE 'personal_local_index:%' AND CAST(value AS INTEGER)<?",
                       (now - DAY_MS,))
            for key, encrypted in db.execute("SELECT key,value FROM meta WHERE key LIKE 'personal_run:%'").fetchall():
                try:
                    stored = strict_json(self._decrypt(encrypted, "personal_run", key))
                    body = stored.get("body", stored)
                    if stored.get("expires_ms", now + 1) <= now:
                        if body.get("trigger") == personal_sync_contract.AUTO_CONNECTION_TRIGGER:
                            retired_connection_runs.add((key.split(":", 2)[1], body["run_id"]))
                            db.execute("DELETE FROM meta WHERE key=?", (key,))
                        elif stored.get("finished_ms"):
                            db.execute("DELETE FROM meta WHERE key=?", (key,))
                        else:
                            expired_runs.append((key.split(":", 2)[1], body["run_id"]))
                except Exception:
                    db.execute("DELETE FROM meta WHERE key=?", (key,))
            for peer_id, run_id in expired_runs:
                db.execute("DELETE FROM meta WHERE key=?", ("personal_active_auto:" + peer_id,))
                if (peer_id, run_id) not in partial:
                    partial.append((peer_id, run_id))
        for peer_id, run_id in set(partial) - retired_connection_runs:
            run = self.personal_run(peer_id, run_id)
            trigger = run.get("trigger", "manual")
            if trigger == personal_sync_contract.AUTO_CONNECTION_TRIGGER:
                continue  # No connection authority may be created from cleanup.
            counts = {"notes": 0, "tasks": 0, "notebooks": 0}
            report = {"format": run.get("format", 1), "run_id": run_id, "state": "partial", "trigger": trigger,
                "transport": "wifi", "sent": counts, "received": dict(counts), "conflicts": 0,
                "attachments_omitted": 0, "oversized_skipped": 0, "started_ms": now,
                "finished_ms": now, "error": "protocol", "deletions": {
                    "pending": 0, "deleted": 0, "restored": 0, "conflicts": 0, "blocked": 0,
                    "trash": {"notes": 0, "tasks": 0, "notebooks": 0, "attachments": 0}}}
            if report["format"] >= 2:
                report["attachments"] = dict.fromkeys(("declared", "requested", "sent", "received",
                                                       "reused", "preserved", "failed", "bytes"), 0)
            shaped = bytearray(hashlib.sha256(("magnolie-expiry:%s:%s" % (peer_id, run_id)).encode()).digest()[:16])
            shaped[6] = (shaped[6] & 0x0f) | 0x40
            shaped[8] = (shaped[8] & 0x3f) | 0x80
            message_id = str(uuid.UUID(bytes=bytes(shaped)))
            message = {"type": "message", "v": 1, "message_id": message_id,
                       "kind": "personal_sync.report", "created_ms": now,
                       "expires_ms": now + DAY_MS, "body": report}
            encrypted = self._encrypt(canonical(message), "outbox", message_id)
            with sqlite3.connect(self.database_path) as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("INSERT OR IGNORE INTO outbox(message_id,peer_id,kind,created_ms,expires_ms,payload,attempts,next_attempt_ms,last_error,transport_policy) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (message_id, peer_id, message["kind"], now, now + DAY_MS, encrypted, 0, now, "",
                     "wifi_only" if trigger == "auto_wifi" else "any"))
                db.execute("DELETE FROM meta WHERE key IN (?,?)", (
                    "personal_active_auto:" + peer_id, "personal_run:%s:%s" % (peer_id, run_id)))

        with sqlite3.connect(self.database_path) as db:
            db.execute("DELETE FROM meta WHERE key LIKE 'personal_scope:%' AND substr(key,16) NOT IN "
                       "(SELECT substr(key,14) FROM meta WHERE key LIKE 'personal_run:%')")

    def remember_command(self, peer_id, client_ref, state, origin="gui"):
        if origin not in ("gui", "mcp"):
            raise ValueError("invalid_call_command_origin")
        with sqlite3.connect(self.database_path) as db:
            db.execute("INSERT INTO command_effect(client_ref,state,first_seen_ms,peer_id,origin) VALUES(?,?,?,?,?)",
                       (client_ref, state, now_ms(), peer_id, origin))

    def command_state(self, client_ref):
        with sqlite3.connect(self.database_path) as db:
            row = db.execute("SELECT state FROM command_effect WHERE client_ref=?",
                             (client_ref,)).fetchone()
        return row[0] if row else ""

    def update_command(self, peer_id, client_ref, state):
        return self.update_command_origin(peer_id, client_ref, state) is not None

    def command_origin(self, peer_id, client_ref):
        with sqlite3.connect(self.database_path) as db:
            row = db.execute("SELECT origin FROM command_effect WHERE peer_id=? AND client_ref=?", (peer_id, client_ref)).fetchone()
        return row[0] if row and row[0] in ("gui", "mcp") else None

    def update_command_origin(self, peer_id, client_ref, state):
        # Classify and update in one transaction: deleting/replacing a command
        # between two separate lookups must not turn a private reply into GUI data.
        with sqlite3.connect(self.database_path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT origin FROM command_effect WHERE peer_id=? AND client_ref=?", (peer_id, client_ref)).fetchone()
            if not row or row[0] not in ("gui", "mcp"):
                return None
            db.execute("UPDATE command_effect SET state=? WHERE peer_id=? AND client_ref=?", (state, peer_id, client_ref))
            return row[0]

    def next_revision(self, name):
        key = "own_revision:" + name
        with sqlite3.connect(self.database_path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
            revision = int(bytes(row[0]).decode("ascii")) + 1 if row else 1
            db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)",
                       (key, str(revision).encode("ascii")))
        return revision

    def current_revision(self, name):
        with self._open_database() as db:
            row = db.execute("SELECT value FROM meta WHERE key=?", ("own_revision:" + name,)).fetchone()
        return int(bytes(row[0]).decode("ascii")) if row else 0

    def initial_skip_deletions(self, peer_id):
        peer = self.peer(peer_id)
        if peer is None:
            raise ValueError("unknown phone")
        key = "personal_deletion_choice:" + peer_id + ":" + hashlib.sha256(unb64(peer["static_public"], 32)).hexdigest()
        with sqlite3.connect(self.database_path) as db:
            row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        # Historical explicit choices cannot be distinguished from old defaults:
        # preserve those grants. Newly paired relationships record the new default.
        return bytes(row[0]) == b"1" if row else peer.get("local_grants", {}).get("grants", {}).get("personal_deletions_sync") is not True

    def remember_initial_skip_deletions(self, peer_id, skip):
        peer = self.peer(peer_id)
        if peer is None or type(skip) is not bool:
            raise ValueError("invalid phone preference")
        key = "personal_deletion_choice:" + peer_id + ":" + hashlib.sha256(unb64(peer["static_public"], 32)).hexdigest()
        with sqlite3.connect(self.database_path) as db:
            db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", (key, b"1" if skip else b"0"))

    def _shared_settings_binding(self, peer_id, expected_public):
        peer = self.peer(peer_id)
        if (not peer or peer.get("state") != "paired" or peer.get("static_public") != expected_public):
            raise PermissionError("shared_settings_peer_changed")
        public = unb64(expected_public, 32)
        key = "shared_settings:%s:%s" % (peer_id, hashlib.sha256(public).hexdigest())
        return key, self.identity["device_id"]

    def shared_settings(self, peer_id, expected_public):
        """Read private preference metadata only; never initialize or grant on preview."""
        key, local = self._shared_settings_binding(peer_id, expected_public)
        with self._open_database() as db:
            row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        if row is None:
            return None
        body = strict_json(self._decrypt(row[0], "shared_settings", key))
        return shared_sync_contract.scoped(body, local, peer_id)

    def _shared_settings_update(self, peer_id, expected_public, apply, initial=None):
        key, local = self._shared_settings_binding(peer_id, expected_public)
        with sqlite3.connect(self.database_path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
            previous = (strict_json(self._decrypt(row[0], "shared_settings", key)) if row else
                        shared_sync_contract.create(local, initial))
            updated = apply(previous, local)
            shared_sync_contract.scoped(updated, local, peer_id)
            # The caller holds the service's peer/session lock. Also fail closed
            # if the current binding changed while decoding/merging metadata.
            if self._shared_settings_binding(peer_id, expected_public)[0] != key:
                raise PermissionError("shared_settings_peer_changed")
            if row is None or updated != previous:
                old_mode = shared_sync_contract.effective(previous)["time_mode"]
                values = shared_sync_contract.effective(updated)
                new_mode = values["time_mode"]
                if (row is None or old_mode != new_mode) and "phone_import" in (old_mode, new_mode):
                    self._discard_time_entry_batches(db, peer_id)
                if values["custom_enabled"] is False:
                    db.execute("DELETE FROM outbox WHERE peer_id=? AND kind IN (?,?)",
                               (peer_id, "personal_sync.custom_batch", "personal_sync.custom_request"))
                sealed = self._encrypt(canonical(updated), "shared_settings", key)
                db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", (key, sealed))
        return updated

    def initialize_shared_settings(self, peer_id, expected_public, initial):
        """Explicit controller migration; a saved choice always wins over a new seed."""
        return self._shared_settings_update(peer_id, expected_public, lambda body, _local: body, initial)

    def change_shared_setting(self, peer_id, expected_public, field, value, initial=None):
        return self._shared_settings_update(peer_id, expected_public,
            lambda body, local: shared_sync_contract.change(body, local, peer_id, field, value), initial)

    def merge_shared_settings(self, peer_id, expected_public, incoming, initial=None):
        return self._shared_settings_update(peer_id, expected_public,
            lambda body, local: shared_sync_contract.merge_current_choices(body, incoming, local, peer_id), initial)


TRAY_SYNC_DATA_KINDS = frozenset((
    'personal_sync.request', 'personal_sync.batch', 'personal_sync.report',
    'personal_sync.attachment_request', 'personal_sync.attachment_chunk', 'personal_sync.attachment_result',
    'personal_sync.deletion_proposals', 'personal_sync.deletion_decision', 'personal_sync.scoped_data',
    'personal_sync.custom_request', 'personal_sync.custom_batch',
    'personal_sync.time_request', 'personal_sync.time_batch',
    'personal_sync.actor_start', 'personal_sync.actor_data', 'personal_sync.actor_ack', 'personal_sync.actor_cancel'))


def tray_sync_data_frame(message):
    return (isinstance(message, dict) and message.get('type') == 'message' and
            isinstance(message.get('kind'), str) and message['kind'] in TRAY_SYNC_DATA_KINDS)


class NativeSyncActivity:
    """Only admitted in-process IO leases; observer failures never change IO."""
    def __init__(self, changed):
        self.lock = threading.Lock()
        self.owners = set()
        self.changed = changed

    @property
    def active(self):
        with self.lock:return bool(self.owners)

    def _notify(self):
        try:self.changed()
        except Exception:pass

    def enter(self):
        activity = self
        class Lease:
            def __enter__(self):return self
            def __exit__(self, *_error):self.dispose()
            def dispose(self):
                with activity.lock:
                    if self not in activity.owners:return
                    activity.owners.remove(self)
                activity._notify()
        lease = Lease()
        with self.lock:self.owners.add(lease)
        self._notify()
        return lease


class SecureChannel:
    def __init__(self, sock, sid, send_key, send_prefix, receive_key, receive_prefix):
        self.sock, self.sid = sock, sid
        self.reader_nonce = os.urandom(32)
        self.send_key, self.send_prefix = send_key, send_prefix
        self.receive_key, self.receive_prefix = receive_key, receive_prefix
        self.send_seq = self.receive_seq = 0
        self.lock = threading.Lock()
        self.last_send = time.monotonic()
        self.sync_activity = None
        self.last_capabilities = None  # Original outbound wire witness, never saved readiness.
        self.last_grants = None

    def send(self, payload):
        raw = canonical(payload)
        if len(raw) > APPLICATION_MAX:
            raise ValueError("application message too large")
        with self.lock:
            self._send_locked(payload, raw)

    def send_ephemeral(self, payload, current, *, timeout=2, at_write=None):
        """Bounded live control send, never an outbox/replay entry.

        current must be a NONBLOCKING original-owner check: no PhoneService
        monitor or callbacks under this channel's writer lock. Never change the
        socket's shared receive timeout to implement a private write deadline.
        at_write is an optional nonblocking one-shot admission callback, after
        acquiring the writer and encrypting but before consuming a sequence.
        """
        raw = canonical(payload)
        # A whole-batch readback challenge carries exact historical metadata
        # for every member. It uses the same bounded writer and application cap.
        saved_readback = isinstance(payload, dict) and payload.get('kind') == 'file_transfer.published.recover'
        limit = APPLICATION_MAX if saved_readback else 4096
        if (len(raw) > limit or not callable(current) or type(timeout) not in (int, float) or not 0 < timeout <= 2 or
                (at_write is not None and not callable(at_write))):
            raise ValueError('invalid ephemeral control send')
        deadline = time.monotonic() + timeout
        current()
        if not self.lock.acquire(timeout=max(0, deadline - time.monotonic())):
            raise TimeoutError('ephemeral_control_writer_busy')
        try:
            def admitted():
                current()
                native_timeout = self.sock.gettimeout()
                # send_frame uses ONE sendall, whose existing socket timeout is
                # an absolute bound on the complete frame, not per-byte retries.
                if (native_timeout is None or native_timeout <= 0 or
                        native_timeout > deadline - time.monotonic()):
                    raise TimeoutError('ephemeral_control_write_not_bounded')
            admitted()
            sequence = self.send_seq
            try:
                self._send_locked(payload, raw, admitted, at_write)
            except BaseException:
                if self.send_seq != sequence:
                    # After an attempted frame write, a timeout may mean partial
                    # ciphertext. Never reuse that sequence/parent as if no IO
                    # happened. Only this original failed socket is retired.
                    try: self.sock.shutdown(socket.SHUT_RDWR)
                    except OSError: pass
                    self.sock.close()
                raise
        finally:
            self.lock.release()

    def _send_locked(self, payload, raw, current=None, at_write=None):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        aad_object = {"p": PROTOCOL, "sid": b64(self.sid), "seq": self.send_seq,
                      "dir": "desktop_to_phone"}
        encrypted = AESGCM(self.send_key).encrypt(
            self.send_prefix + self.send_seq.to_bytes(8, "big"), raw,
            canonical(aad_object))
        if current is not None:
            current()  # No sequence/frame publication after a wait/owner loss.
        if at_write is not None:
            at_write()
            current()
        self.send_seq += 1
        activity = self.sync_activity.enter() if self.sync_activity is not None and tray_sync_data_frame(payload) else None
        try:
            send_frame(self.sock, dict(aad_object, ciphertext=b64(encrypted)))
            self.last_send = time.monotonic()
            if isinstance(payload, dict) and payload.get('kind') == 'capabilities.update':
                self.last_capabilities = copy.deepcopy(payload['body'])
            if isinstance(payload, dict) and payload.get('kind') == 'grants.update':
                self.last_grants = copy.deepcopy(payload['body'])
        finally:
            if activity is not None:activity.dispose()

    def receive(self):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        frame = receive_frame(self.sock, SECURE_FRAME_MAX)
        expected = {"p": PROTOCOL, "sid": b64(self.sid), "seq": self.receive_seq,
                    "dir": "phone_to_desktop"}
        if set(frame) != set(expected) | {"ciphertext"} or any(
                frame.get(key) != value for key, value in expected.items()):
            raise ValueError("secure envelope mismatch")
        ciphertext = base64.b64decode(frame["ciphertext"], validate=True)
        if b64(ciphertext) != frame["ciphertext"] or len(ciphertext) < 16:
            raise ValueError("invalid secure ciphertext")
        raw = AESGCM(self.receive_key).decrypt(
            self.receive_prefix + self.receive_seq.to_bytes(8, "big"), ciphertext,
            canonical(expected))
        self.receive_seq += 1
        if len(raw) > APPLICATION_MAX:
            raise ValueError("application message too large")
        value = strict_json(raw)
        if not hmac.compare_digest(raw, canonical(value)):
            raise ValueError("secure plaintext is not canonical JSON")
        return value


def discover_setup_phones(timeout=4):
    """Untrusted NSD candidates, bounded to 16 resolutions and IPv4 LAN addresses."""
    import ipaddress
    from zeroconf import IPVersion, ServiceBrowser, Zeroconf
    found, seen = {}, set()
    lock = threading.Lock()
    service_type = "_magnolie-invite._tcp.local."

    class Listener:
        def add_service(self, zc, kind, name):
            with lock:
                if name in seen or len(seen) >= 16:
                    return
                seen.add(name)
            info = zc.get_service_info(kind, name, timeout=250)
            if not info or not 1024 <= info.port <= 65535:
                return
            try:
                fields = {key.decode("ascii"): value.decode("utf-8") for key, value in info.properties.items()}
                if set(fields) != {"v", "id", "name", "nonce"} or fields["v"] != "1" or not valid_uuid(fields["id"]):
                    return
                unb64(fields["nonce"], 16)
                display = fields["name"]
                if not 1 <= len(display) <= 60 or any(ord(c) < 32 or unicodedata.category(c) == "Cf" for c in display):
                    return
                for raw in info.addresses:
                    address = ipaddress.ip_address(raw)
                    if address.version == 4 and (address in ipaddress.ip_network("10.0.0.0/8") or
                            address in ipaddress.ip_network("172.16.0.0/12") or address in ipaddress.ip_network("192.168.0.0/16") or
                            address in ipaddress.ip_network("169.254.0.0/16")):
                        with lock:
                            found.setdefault(fields["id"], {"uid": fields["id"], "name": display,
                                "address": str(address), "port": info.port, "nonce": fields["nonce"]})
                        break
            except (ValueError, UnicodeError, AttributeError):
                return
        update_service = add_service
        def remove_service(self, *_args):
            pass

    with Zeroconf(ip_version=IPVersion.V4Only) as zc:
        browser = ServiceBrowser(zc, service_type, Listener())
        try:
            time.sleep(min(5, max(0, timeout)))
        finally:
            browser.cancel()
    with lock:
        return list(found.values())


class BlueZBluetoothBackend:
    """Native BlueZ pairing and selected-device RFCOMM client profiles."""

    @staticmethod
    def _bluetoothctl(*arguments):
        return subprocess.run(["bluetoothctl", *arguments], stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=3,
            check=False, text=True)

    def availability(self):
        if not hasattr(socket, "AF_BLUETOOTH"):
            return False, "no_hardware"
        try:
            result = self._bluetoothctl("show")
            if result.returncode == 0 and "Powered: yes" in result.stdout:
                return True, "available"
            return False, "no_hardware"
        except (OSError, subprocess.SubprocessError):
            return False, "os_restricted"

    def paired(self, address):
        try:
            result = self._bluetoothctl("info", address)
            return result.returncode == 0 and "Paired: yes" in result.stdout
        except (OSError, subprocess.SubprocessError):
            return False

    def paired_devices(self):
        try:
            result = self._bluetoothctl("devices", "Paired")
        except (OSError, subprocess.SubprocessError):
            return []
        if result.returncode:
            return []
        devices = []
        for line in result.stdout.splitlines():
            match = re.fullmatch(r"Device\s+([0-9A-Fa-f:]{17})\s+(.+)", line.strip())
            if not match:
                continue
            address, name = match.groups()
            name = "".join(char for char in name if ord(char) >= 32).strip()[:60]
            if not any(device["address"] == address.upper() for device in devices):
                devices.append({"address": address.upper(), "name": name or address.upper()})
        return devices

    @staticmethod
    def _bluez():
        from gi.repository import Gio
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        objects = bus.call_sync("org.bluez", "/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects",
            None, None, Gio.DBusCallFlags.NONE, 3000, None).unpack()[0]
        return bus, objects

    @staticmethod
    def _register_bluez_object(bus, path, xml, callback):
        from gi.repository import Gio, GLib
        context = GLib.MainContext.new()
        context.push_thread_default()
        try:
            registration = bus.register_object(path, Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0], callback, None, None)
        finally:
            context.pop_thread_default()
        loop = GLib.MainLoop.new(context, False)
        ready = threading.Event()
        def started(*_args):
            ready.set()
            return False
        source = GLib.idle_source_new()
        source.set_callback(started)
        source.attach(context)
        threading.Thread(target=loop.run, name="magnolie-phone-bluez", daemon=True).start()
        if not ready.wait(2):
            bus.unregister_object(registration)
            loop.quit()
            raise TimeoutError("BlueZ callback loop did not start")
        return registration, loop

    def discover_devices(self, cancelled):
        from gi.repository import Gio
        bus, objects = self._bluez()
        adapter = next((path for path, interfaces in sorted(objects.items())
                        if interfaces.get("org.bluez.Adapter1", {}).get("Powered")), None)
        if not adapter:
            return []
        owned = False
        try:
            bus.call_sync("org.bluez", adapter, "org.bluez.Adapter1", "StartDiscovery", None, None,
                          Gio.DBusCallFlags.NONE, 3000, None)
            owned = True
            cancelled.wait(8)
            if cancelled.is_set():
                raise InterruptedError("Bluetooth discovery cancelled")
            _bus, objects = self._bluez()
            result = []
            for path, interfaces in objects.items():
                device = interfaces.get("org.bluez.Device1", {})
                address = str(device.get("Address", "")).upper()
                if device.get("Adapter") != adapter or not BLUETOOTH_ADDRESS.fullmatch(address) or device.get("Blocked") or any(item["address"] == address for item in result):
                    continue
                name = str(device.get("Alias", device.get("Name", address)))
                name = "".join(c for c in name if not unicodedata.category(c).startswith("C"))[:60] or address
                result.append({"id": path, "address": address, "name": name, "paired": bool(device.get("Paired"))})
                if len(result) == 32:
                    break
            return result
        finally:
            if owned:
                try:
                    bus.call_sync("org.bluez", adapter, "org.bluez.Adapter1", "StopDiscovery", None, None,
                                  Gio.DBusCallFlags.NONE, 3000, None)
                except Exception:
                    pass

    def pair_device(self, selected, prompt, cancelled):
        from gi.repository import Gio, GLib
        bus, objects = self._bluez()
        path = selected["id"]
        owner = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "GetNameOwner",
            GLib.Variant("(s)", ("org.bluez",)), None, Gio.DBusCallFlags.NONE, 3000, None).unpack()[0]
        device = objects.get(path, {}).get("org.bluez.Device1", {})
        if str(device.get("Address", "")).upper() != selected["address"]:
            raise ValueError("Wrong Bluetooth device.")
        if device.get("Paired"):
            return
        agent_path = "/io/gitlab/magnolie/phone_setup_" + uuid.uuid4().hex
        xml = """<node><interface name='org.bluez.Agent1'>
          <method name='Release'/><method name='Cancel'/>
          <method name='RequestConfirmation'><arg type='o' direction='in'/><arg type='u' direction='in'/></method>
          <method name='RequestAuthorization'><arg type='o' direction='in'/></method>
          <method name='AuthorizeService'><arg type='o' direction='in'/><arg type='s' direction='in'/></method>
          <method name='RequestPinCode'><arg type='o' direction='in'/><arg type='s' direction='out'/></method>
          <method name='RequestPasskey'><arg type='o' direction='in'/><arg type='u' direction='out'/></method>
        </interface></node>"""
        finished = threading.Event()
        prompting = threading.Event()
        operation = Gio.Cancellable()
        def call(_bus, _sender, _path, _interface, method, parameters, invocation):
            args = parameters.unpack()
            if _sender != owner:
                invocation.return_dbus_error("org.bluez.Error.Rejected", "Unexpected agent caller")
                return
            if method in ("Cancel", "Release"):
                operation.cancel()
                invocation.return_value(None)
                return
            if method not in ("RequestConfirmation", "RequestAuthorization") or not args or args[0] != path or prompting.is_set():
                invocation.return_dbus_error("org.bluez.Error.Rejected", "Unexpected pairing request")
                return
            prompting.set()
            def confirm():
                try:
                    answer = prompt({"kind": "confirm", "devices": [{"uid": selected["address"], "name": selected["name"]}],
                                     "code": "%06d" % args[1] if method == "RequestConfirmation" else ""})
                    if answer != "accept" or cancelled.is_set() or finished.is_set() or operation.is_cancelled():
                        raise PermissionError()
                    invocation.return_value(None)
                except Exception:
                    invocation.return_dbus_error("org.bluez.Error.Rejected", "Pairing not confirmed")
                finally:
                    prompting.clear()
            threading.Thread(target=confirm, daemon=True).start()
        registration, loop = self._register_bluez_object(bus, agent_path, xml, call)
        registered = False
        def watch():
            until = time.monotonic() + 60
            while not finished.wait(.2):
                if cancelled.is_set() or time.monotonic() >= until:
                    operation.cancel()
                    return
        threading.Thread(target=watch, daemon=True).start()
        try:
            registered = True
            bus.call_sync("org.bluez", "/org/bluez", "org.bluez.AgentManager1", "RegisterAgent",
                          GLib.Variant("(os)", (agent_path, "DisplayYesNo")), None, Gio.DBusCallFlags.NONE, 3000, None)
            bus.call_sync("org.bluez", path, "org.bluez.Device1", "Pair", None, None, Gio.DBusCallFlags.NONE, 60000, operation)
            if cancelled.is_set() or not self.paired(selected["address"]):
                raise PermissionError("Bluetooth system pairing was not confirmed.")
        finally:
            finished.set()
            if operation.is_cancelled():
                try:
                    bus.call_sync("org.bluez", path, "org.bluez.Device1", "CancelPairing", None, None, Gio.DBusCallFlags.NONE, 2000, None)
                except Exception:
                    pass
            if registered:
                try:
                    bus.call_sync("org.bluez", "/org/bluez", "org.bluez.AgentManager1", "UnregisterAgent",
                                  GLib.Variant("(o)", (agent_path,)), None, Gio.DBusCallFlags.NONE, 2000, None)
                except Exception:
                    pass
            bus.unregister_object(registration)
            loop.quit()

    def connect(self, address, service_uuid, cancelled=None):
        if not BLUETOOTH_ADDRESS.fullmatch(address) or service_uuid != BLUETOOTH_UUID or not self.paired(address):
            raise PermissionError("Bluetooth device is not system-paired")
        from gi.repository import Gio, GLib
        bus, objects = self._bluez()
        paths = [path for path, interfaces in objects.items() if
                 str(interfaces.get("org.bluez.Device1", {}).get("Address", "")).upper() == address and
                 interfaces.get("org.bluez.Device1", {}).get("Paired")]
        if len(paths) != 1:
            raise ValueError("Wrong Bluetooth device.")
        device_path = paths[0]
        owner = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "GetNameOwner",
            GLib.Variant("(s)", ("org.bluez",)), None, Gio.DBusCallFlags.NONE, 3000, None).unpack()[0]
        profile_path = "/io/gitlab/magnolie/phone_rfcomm_" + uuid.uuid4().hex
        xml = """<node><interface name='org.bluez.Profile1'>
          <method name='Release'/>
          <method name='NewConnection'><arg type='o' direction='in'/><arg type='h' direction='in'/><arg type='a{sv}' direction='in'/></method>
          <method name='RequestDisconnection'><arg type='o' direction='in'/></method>
        </interface></node>"""
        received = [None]
        closed = threading.Event()
        ownership = threading.Lock()
        registered = [False]
        def call(_bus, sender, _path, _interface, method, parameters, invocation):
            args = parameters.unpack()
            if sender != owner or method != "Release" and (not args or args[0] != device_path):
                invocation.return_dbus_error("org.bluez.Error.Rejected", "Wrong Bluetooth device")
                return
            if method == "NewConnection":
                ownership.acquire()
                if received[0] is not None or closed.is_set():
                    ownership.release()
                    invocation.return_dbus_error("org.bluez.Error.Rejected", "Unexpected RFCOMM connection")
                    return
                fd = None
                raw = None
                try:
                    fd = invocation.get_message().get_unix_fd_list().get(args[1])
                    raw = socket.socket(fileno=fd)
                    if str(raw.getpeername()[0]).upper() != address:
                        raw.close()
                        raise ValueError("Wrong Bluetooth device")
                    received[0] = raw
                    invocation.return_value(None)
                except Exception:
                    if raw is not None:
                        raw.close()
                    elif fd is not None:
                        os.close(fd)
                    invocation.return_dbus_error("org.bluez.Error.Rejected", "Invalid RFCOMM stream")
                finally:
                    ownership.release()
            elif method in ("Release", "RequestDisconnection"):
                if received[0] is not None:
                    received[0].close()
                invocation.return_value(None)
            else:
                invocation.return_dbus_error("org.bluez.Error.Rejected", "Unexpected RFCOMM connection")
        registration, loop = self._register_bluez_object(bus, profile_path, xml, call)
        class ProfileSocket:
            def __getattr__(self, name): return getattr(received[0], name)
            def close(self):
                with ownership:
                    if closed.is_set(): return
                    closed.set()
                    if received[0] is not None: received[0].close()
                if registered[0]:
                    try:
                        bus.call_sync("org.bluez", "/org/bluez", "org.bluez.ProfileManager1", "UnregisterProfile",
                            GLib.Variant("(o)", (profile_path,)), None, Gio.DBusCallFlags.NONE, 2000, None)
                    except Exception:
                        pass
                bus.unregister_object(registration)
                loop.quit()
        stream = ProfileSocket()
        operation = Gio.Cancellable()
        connected = threading.Event()
        def cancel_connect():
            while not connected.wait(.1):
                if cancelled.is_set():
                    operation.cancel()
                    return
        if cancelled is not None:
            threading.Thread(target=cancel_connect, daemon=True).start()
        try:
            options = {"Role": GLib.Variant("s", "client"), "RequireAuthentication": GLib.Variant("b", True),
                       "AutoConnect": GLib.Variant("b", False)}
            registered[0] = True
            bus.call_sync("org.bluez", "/org/bluez", "org.bluez.ProfileManager1", "RegisterProfile",
                GLib.Variant("(osa{sv})", (profile_path, service_uuid, options)), None, Gio.DBusCallFlags.NONE, 3000, operation)
            # BlueZ resolves the 128-bit SDP UUID and hands over its connected fd.
            bus.call_sync("org.bluez", device_path, "org.bluez.Device1", "ConnectProfile",
                GLib.Variant("(s)", (service_uuid,)), None, Gio.DBusCallFlags.NONE, 10000, operation)
            if cancelled is not None and cancelled.is_set():
                raise InterruptedError("Bluetooth connection cancelled")
            if received[0] is None:
                raise OSError("Open the phone connection screen and try again.")
            return stream
        except Exception:
            stream.close()
            raise
        finally:
            connected.set()


def send_frame(sock, value):
    raw = canonical(value)
    sock.sendall(struct.pack(">I", len(raw)) + raw)


def receive_exact(sock, length):
    parts = []
    while length:
        part = sock.recv(length)
        if not part:
            raise EOFError("incomplete frame")
        parts.append(part)
        length -= len(part)
    return b"".join(parts)


def receive_frame(sock, maximum):
    length = struct.unpack(">I", receive_exact(sock, 4))[0]
    if not 0 < length <= maximum:
        raise ValueError("invalid frame length")
    return strict_json(receive_exact(sock, length))


def is_reserved_file_message(value):
    # Always present even when optional implementations are absent from a build.
    # Reserved data must never fall through into personal staging or replay.
    return isinstance(value, dict) and isinstance(value.get('kind'), str) and value['kind'].startswith('file_transfer.')


def is_reserved_webcam_control(value):
    """Recognize/reject the optional namespace WITHOUT importing its modules."""
    return (type(value) is dict and value.get('kind') in ('device_status.request', 'device_status.report') and
        type(value.get('body')) is dict and value['body'].get('version') in (24, '24'))


def is_reserved_screen_control(value):
    return (type(value) is dict and value.get('kind') in ('device_status.request', 'device_status.report') and
        type(value.get('body')) is dict and value['body'].get('version') in (26, '26'))


def is_reserved_ephemeral_phone_control(value):
    return is_reserved_webcam_control(value) or is_reserved_screen_control(value)


@dataclass(frozen=True)
class NativeConnectionBatchSave:
    phone: object
    peer_id: str
    message_id: str
    token: str
    book_source: str
    before: str
    candidate_hash: str
    content_frame: dict | None = None
    content_book: dict | None = None
    content_authority: str | None = None
    projection: str = ""


@dataclass(frozen=True)
class NativeConnectionStart:
    authority: str
    reference: dict
    saved_book: dict
    capabilities: dict
    run_id: str
    token: str
    format: int
    deadline: float


@dataclass
class NativeConnectionOutgoingBatches:
    final: dict
    frames: list
    authority: str
    originals: list
    conflicts: int
    oversized: int
    next_attempt: float = 0
    staged: bool = False


class PhoneService:
    """Own listener, pairing state, status cache and phone sessions."""

    # Private native readiness gate, never an IPC/request setting. Remains off
    # until both controllers and frontend review/receipt union are accepted.
    _actor_mixed_ready = False

    def __init__(self, root, display_name, callback=None, bluetooth_backend=None, call_audio=None, *, native_screen_ui=False):
        self.store = PhoneStore(root, display_name)
        self._native_photo_built = optional_phone.available('photo_sync')
        self._native_camera_built = optional_phone.available('phone_camera')
        self._native_webcam_owner = None
        self._native_webcam_ui = None
        self._webcam_ephemeral_acks = weakref.WeakKeyDictionary()
        self._webcam_probe_tokens = weakref.WeakKeyDictionary()
        from magnolie_phone_screen_control import PhoneScreenDesktopDispatch
        self._screen_dispatch = PhoneScreenDesktopDispatch(self)
        self._desktop_screen_draft_dispatch = None  # No installed/native caller yet.
        self.native_screen_included = native_screen_ui is True
        self._mcp_worker = threading.local()
        self._mcp_operations = threading.Lock()
        emit = callback or (lambda _event, _payload: None)
        self.callback = lambda event, payload: self._mcp_emit(emit, event, payload)
        self._mcp_revision_key = os.urandom(32)
        self.enabled = self.store.settings()["enabled"]
        self.server = self.thread = self.mdns = None
        self.stop_event = threading.Event()
        self.pairing_token = None
        self.pairing_until = 0
        self.pairings = {}
        self.pairing_attempt_active = False
        self.connections = {}
        self._file_channel_bindings = weakref.WeakKeyDictionary()
        self._native_file_connections = weakref.WeakKeyDictionary()
        self._native_sending_setups = weakref.WeakKeyDictionary()
        self._native_file_controls = weakref.WeakKeyDictionary()
        self._native_file_control_receipts = weakref.WeakKeyDictionary()
        self._native_pc_video_checked = self._native_photo_built and optional_phone.private_pc_video()
        self._native_pc_image_batch_checked = self._native_photo_built and optional_phone.private_pc_image_batch()
        self._native_pc_mixed_checked = (self._native_pc_video_checked and self._native_pc_image_batch_checked
            and optional_phone.private_pc_mixed())
        self._native_media_support_checked = self._native_pc_video_checked or self._native_pc_image_batch_checked
        self._native_media_support = weakref.WeakKeyDictionary()
        self._native_pc_image_batch_support = weakref.WeakKeyDictionary()
        self._native_media_settings_previews = weakref.WeakKeyDictionary()
        self._native_media_support_projected = weakref.WeakSet()
        self._native_photo_activity = {}
        self._native_sync_activity = NativeSyncActivity(lambda:self.callback('personal_sync_activity', {}))
        self.note_sessions = weakref.WeakKeyDictionary()
        self.time_sessions = weakref.WeakKeyDictionary()
        self.shared_sessions = weakref.WeakKeyDictionary()
        self.content_scope_sessions = weakref.WeakKeyDictionary()
        self.gui_connection_starts = weakref.WeakKeyDictionary()
        self.gui_connection_started = weakref.WeakSet()
        self.connection_received_starts = weakref.WeakKeyDictionary()
        self.connection_content_sent_starts = weakref.WeakKeyDictionary()
        self.connection_content_start_retries = weakref.WeakKeyDictionary()
        self.connection_content_sent_batches = weakref.WeakKeyDictionary()
        self.connection_content_sent_originals = weakref.WeakKeyDictionary()
        self.connection_content_sent_pulls = weakref.WeakKeyDictionary()
        self.connection_content_received_finals = weakref.WeakKeyDictionary()
        self.connection_content_gui_batches = weakref.WeakKeyDictionary()
        self.connection_content_sent_results = weakref.WeakKeyDictionary()
        self.connection_content_pending_results = weakref.WeakKeyDictionary()
        self.connection_content_sent_reports = weakref.WeakKeyDictionary()
        self.note_controls = weakref.WeakKeyDictionary()
        self.actor_source_channels = weakref.WeakKeyDictionary()
        self.native_actor_book_source = None
        self.native_actor_saved_book = None
        self.native_connection_saved_book = None
        self.native_actor_producer_book = None
        self.native_connection_content_batch_ready = None
        self.native_connection_content_offer_ready = None
        self.native_connection_content_initial_ready = None
        self._personal_actor_registry = None
        self.personal_actor_admissions = {}
        self._outbox_actor_windows = weakref.WeakKeyDictionary()
        self.status_requests = {}
        self.contact_requests = {}
        self.contact_group_preparations = {}
        self.contact_group_title_writes_enabled = phone_contacts.GROUP_TITLE_RUNTIME_ENABLED
        self.developer_requests = {}
        self.mcp_status_requests = {}
        self.time_control_requests = {}
        self.time_control_retired = {}
        self.mcp_status_retired = {}
        self.mcp_status_results = {}
        self.identifier_requests = {}
        self.transient_identifiers = {}
        self.lock = threading.RLock()
        self._lifecycle_lock = threading.RLock()
        self._workers = set()
        self._sockets = set()
        self._generation = 0
        self.active_by_ip = {}
        self.connection_transports = {}
        self.connection_errors = {}
        self.bluetooth_backend = bluetooth_backend or BlueZBluetoothBackend()
        self.bluetooth_thread = None
        self.wifi_missing_since = {}
        self.bluetooth_retry_at = {}
        self.incoming_calls = {}
        self.incoming_call_channels = {}
        self.call_context_receipts = {}
        from magnolie_call_actors import NativeCallActors
        self.call_actors = NativeCallActors(self)
        self.private_call_result_observer = self.call_actors.receive
        from magnolie_anruf_audio import AnrufBluetooth
        self.call_audio = call_audio or AnrufBluetooth()
        self.call_audio.foreign_connection = self._audio_data_connection_in_use
        self.audio_thread = None
        self.audio_observations = {}
        self.audio_retired_calls = deque(maxlen=128)
        self.audio_capability = self.call_audio.snapshot("unavailable", "not_probed")
        self.audio_capability_at = 0
        self.audio_capability_address = ""
        self.call_action_tickets = {}
        self.personal_commit_events = {}
        self.connection_batch_saves = deque(maxlen=32)
        self.personal_dispatched = set()
        self.personal_sync_available = lambda: True
        # Contact operations need a loaded, trusted book, not a visible notes
        # review window. The daemon supplies its separate readiness predicate.
        self.contact_access_available = lambda: self.personal_sync_available()
        self.personal_offers = deque(maxlen=256)
        self.personal_offer_keys = set()

    @staticmethod
    def _webcam_control_message(kind, body):
        created = now_ms()
        return dict(type='message', v=1, message_id=str(uuid.uuid4()), kind=kind,
            created_ms=created, expires_ms=created + 60_000, body=body)

    @staticmethod
    def validate_webcam_action(request):
        if type(request) is not dict or type(request.get('action')) is not str:
            raise ValueError('invalid webcam action')
        fields = {'prepare': {'provider'}, 'start': {'action_token', 'choice_token', 'muted', 'front'},
            'cancel': {'action_token'}, 'stop': {'lease'}, 'install_driver': {'install_token'}}
        action = request['action']
        if action not in fields or set(request) != fields[action] | {'action'}:
            raise ValueError('invalid webcam action')
        if action == 'prepare' and request['provider'] not in ('auto', 'notes', 'kdeconnect'):
            raise ValueError('invalid webcam provider')
        for key in ('action_token', 'choice_token', 'lease', 'install_token'):
            if key in request and (type(request[key]) is not str or not re.fullmatch(r'[a-f0-9]{64}', request[key])):
                raise ValueError('invalid webcam token')
        if action == 'start' and any(type(request[key]) is not bool for key in ('muted', 'front')):
            raise ValueError('invalid webcam capture choice')

    def webcam_notes_connected(self):
        # Live authenticated Notes state only; no optional imports/device probes.
        with self.lock:
            return bool(self.enabled and not self.stop_event.is_set() and any(
                peer.get('state') == 'paired' and
                type(self.connections.get(peer.get('device_id'))) is SecureChannel and
                self.connections[peer['device_id']].last_capabilities is not None
                for peer in self.store.peers))

    def webcam_status(self):
        manager = self._native_webcam_ui
        if manager is None:
            return dict(included=self._native_camera_built, visible=self.webcam_notes_connected(), enabled=False, active=False, phase='off',
                reason='' if self._native_camera_built else 'not_in_build', lease='')
        return manager.status()

    def webcam_action(self, request):
        self.validate_webcam_action(request)
        if not self._native_camera_built:
            raise PermissionError('webcam_feature_not_in_build')
        with self.lock:
            manager = self._native_webcam_ui
            if manager is None:
                if request['action'] != 'prepare':
                    raise PermissionError('webcam_original_choice_required')
                manager = importlib.import_module('magnolie_phone_camera_ui').NativeWebcamUi(self)
                self._native_webcam_ui = manager
        action = request['action']
        if action == 'prepare': return manager.prepare(request['provider'])
        if action == 'install_driver': return manager.install_driver(request['install_token'])
        if action == 'start': return manager.start(request['action_token'], request['choice_token'], request['muted'], request['front'])
        if action == 'cancel': return manager.cancel(request['action_token'])
        return manager.stop(request['lease'])

    def begin_native_webcam(self, peer_id, *, device, muted=False, front=False, _output_factory=None, _prepared_cleanup=None, _source_guard=None):
        """Explicit native user-confirmation entry ONLY; never startup, raw IPC
        metadata, incoming packets, saved flags or a photo-sync setting.
        Advanced functions reaches this via one-use native choices, not paths.
        """
        if not self._native_camera_built:
            raise ValueError('webcam_feature_not_in_build')
        if (type(device) is not str or not device.startswith('/dev/video') or
                type(muted) is not bool or type(front) is not bool):
            raise ValueError('invalid native webcam choice')
        with self.lock:
            if _source_guard is not None:
                _source_guard()
            peer = next((value for value in self.store.peers if value.get('device_id') == peer_id), None)
            channel = self.connections.get(peer_id)
            previous = self._native_webcam_owner
            if previous is not None and not previous.is_completely_stopped():
                raise PermissionError('webcam_original_capture_owner_busy')
            if (not self.enabled or self.stop_event.is_set() or not peer or peer.get('state') != 'paired' or
                    type(channel) is not SecureChannel or self.connection_transports.get(peer_id) != 'wifi' or
                    channel.last_capabilities is None):
                raise PermissionError('webcam_original_live_wifi_required')
            NativePhoneWebcamOwner = importlib.import_module('magnolie_phone_camera_runtime').NativePhoneWebcamOwner
            owner = NativePhoneWebcamOwner(self, peer, channel, device, muted=muted, front=front,
                output_factory=_output_factory, prepared_cleanup=_prepared_cleanup)
            self._native_webcam_owner = owner
            self._workers.add(owner.worker)
            try: owner.worker.start()
            except BaseException:
                owner.retire(); self._workers.discard(owner.worker)
                self._native_webcam_owner = previous
                raise
            return owner

    def _signal_native_webcam_retire(self, channel=None):
        owner = getattr(self, '_native_webcam_owner', None)
        if owner is not None and (channel is None or owner.channel is channel):
            owner.retire()  # No join/callback/service-monitor acquisition.

    def _signal_native_screen_retire(self, channel=None):
        dispatch = getattr(self, '_screen_dispatch', None)
        if dispatch is not None:
            dispatch.retire(channel)
        draft = getattr(self, '_desktop_screen_draft_dispatch', None)
        if draft is not None:
            draft.retire(channel)

    def native_screen_available(self, peer_id):
        return self._screen_dispatch.available(peer_id)

    def native_screen_candidate(self, peer_id):
        return self._screen_dispatch.candidate(peer_id)

    def begin_native_screen(self, peer_id, width, height, density, native_start, *, expected=None):
        return self._screen_dispatch.begin(peer_id, width, height, density, native_start, expected=expected)

    def end_native_webcam(self, original_owner):
        with self.lock:
            if self._native_webcam_owner is not original_owner:
                return False
            original_owner.retire()
            return True

    def _send_native_webcam_ephemeral(self, owner, kind, body, *, stopping=False, expected_capabilities=None):
        original = owner.context_current if stopping else owner.current
        def current():
            original()
            if expected_capabilities is not None and owner.channel.last_capabilities is not expected_capabilities:
                raise PermissionError('webcam_outbound_control_changed')
        current()
        message = self._webcam_control_message(kind, body)
        with self.lock:
            history = self._webcam_ephemeral_acks.setdefault(owner.channel, deque(maxlen=16))
            history.append([message['message_id'], owner.ack_token, None])
        owner.channel.send_ephemeral(message, current)

    def _consume_native_webcam_ack(self, channel, payload):
        with self.lock:
            history = getattr(self, '_webcam_ephemeral_acks', {}).get(channel, ())
            match = next((item for item in history if item[0] == payload['message_id']), None)
            if match is None:
                return False
            if match[2] is not None:
                return True  # Bounded in-memory duplicate ACK, never replay IO.
            match[2] = payload['status']
            owner = getattr(self, '_native_webcam_owner', None)
            if owner is not None and owner.channel is channel and owner.ack_token is match[1] and payload['status'] == 'rejected':
                owner.retire()
            return True  # Never pass these IDs to persistent outbox ACK policy.

    def _receive_native_webcam_message(self, peer, channel, payload):
        # Reserved controls never reach ordinary identifiers, dedupe, store or
        # outbox handlers, including when the optional build omits all modules.
        received = now_ms()
        if (set(payload) != {'type', 'v', 'message_id', 'kind', 'created_ms', 'expires_ms', 'body'} or
                payload.get('type') != 'message' or type(payload.get('v')) is not int or payload['v'] != 1 or
                not valid_uuid(payload.get('message_id'), 4) or
                not valid_timestamp(payload.get('created_ms')) or not valid_timestamp(payload.get('expires_ms')) or
                not 0 < payload['expires_ms'] - payload['created_ms'] <= 60_000 or
                payload['created_ms'] > received + CLOCK_SKEW_MS or payload['expires_ms'] <= received or
                len(canonical(payload)) > 4096):
            raise ValueError('invalid ephemeral webcam control')
        owner = getattr(self, '_native_webcam_owner', None)
        status, error = 'rejected', 'not_granted'
        if (getattr(self, '_native_camera_built', False) and owner is not None and owner.belongs(peer, channel)):
            try:
                owner.submit(payload['kind'], payload['body'])
                status, error = 'accepted', 'none'
            except PermissionError:
                pass
            except ValueError:
                status, error = 'rejected', 'invalid_schema'
            except Exception:
                owner.retire()
                status, error = 'rejected', 'temporary_failure'
        # ACK only means a control was queued, not capture, output READY or SEND.
        channel.send({'type': 'ack', 'message_id': payload['message_id'], 'status': status, 'error': error})

    def _native_file_module(self, name):
        if (not self._native_photo_built or name not in ('magnolie_file_native_authority', 'magnolie_file_desktop_connection',
                'magnolie_media_support', 'magnolie_media_sync', 'magnolie_photo_preferences')):
            raise ValueError('file_feature_not_in_build')
        return importlib.import_module(name)

    def _current_native_file_binding(self, peer_id, static_public, channel, generation):
        if not self._native_photo_built: return None
        with self.lock:
            binding = self._file_channel_bindings.get(channel)
            if (binding is None or not self.enabled or self.stop_event.is_set() or self.connections.get(peer_id) is not channel
                    or generation != self._generation or binding.generation != generation or binding.store_owner is not self.store
                    or binding.peer_id != peer_id or binding.static_public != static_public):
                return None
            own=getattr(self,'_native_file_controls',{}).get(channel,{}).get('personal_sync.settings')
            if own is not None and own!={'format':1,'own_device':True}:return None
            return binding

    def current_native_file_identity(self, peer_id, static_public, channel, generation):
        binding = self._current_native_file_binding(peer_id, static_public, channel, generation)
        return binding.local_identity if binding is not None else None

    def open_native_file_authority(self, peer_id, static_public, channel, generation):
        NativeDesktopFileAuthority = self._native_file_module('magnolie_file_native_authority').NativeDesktopFileAuthority
        binding = self._current_native_file_binding(peer_id, static_public, channel, generation)
        if binding is None:
            raise ValueError('file_authority_native_channel_changed')
        # Disk/key/peer I/O deliberately happens outside the PhoneService monitor.
        return NativeDesktopFileAuthority(binding, lambda: self._current_native_file_binding(peer_id, static_public, channel, generation),
            channel=channel,video_witness=lambda: self._current_native_video_metadata(peer_id,static_public,channel,generation))

    def _current_native_video_metadata(self,peer_id,static_public,channel,generation):
        """Read-only current-channel ACK witness, not video consent or OS READ."""
        with self.lock:
            if self._current_native_file_binding(peer_id,static_public,channel,generation) is None:return False
            peers=self.store.peers
            if len(peers)!=1:return False
            peer=peers[0]
            if peer.get('device_id')!=peer_id or peer.get('static_public')!=static_public:return False
            personal=peer.get('personal_sync',{})
            status=peer.get('capabilities',{}).get('items',{}).get('device_status',{})
            controls=self._native_file_controls.get(channel,{})
            return (peer.get('state')=='paired' and personal.get('own_device') is True
                and personal.get('remote_own_device') is True and status.get('available') is True
                and 21 in status.get('versions',[]) and 22 in status.get('versions',[])
                and controls.get('capabilities.update')==peer.get('capabilities')
                and controls.get('grants.update')==peer.get('grants')
                and controls.get('personal_sync.settings')=={'format':1,'own_device':True})

    def open_native_file_connection(self, peer_id, static_public, channel, generation, *, destination_setup=False, expected_media_support=None):
        NativeDesktopFileConnection = self._native_file_module('magnolie_file_desktop_connection').NativeDesktopFileConnection
        binding = self._current_native_file_binding(peer_id, static_public, channel, generation)
        if binding is None:
            raise ValueError('file_authority_native_channel_changed')
        with self.lock:
            if channel in self._native_file_connections:
                raise ValueError('file_desktop_connection_busy')
            support=self._native_media_support.get(channel)
            if (support is not None and (not support.supports(channel)
                    or self._current_native_source_metadata(peer_id,static_public,channel,generation))):
                support=None  # Do not replace the existing legacy composition.
            if expected_media_support is not None and support is not expected_media_support:
                raise ValueError('media_settings_native_choice_changed')
        # No native peer/key/preference I/O while holding the service monitor.
        authority = self.open_native_file_authority(peer_id, static_public, channel, generation)
        try:
            def released(owner):
                with self.lock:
                    if self._native_file_connections.get(channel) is owner:
                        self._native_file_connections.pop(channel, None)
            def batch_peer_ready():
                batch=self._native_pc_image_batch_support.get(channel)
                return (support is not None and support.supports(channel)
                    and batch is not None and batch.supports(channel))
            connection = NativeDesktopFileConnection(authority, channel, released=released,
                activity_changed=lambda owner, active: self._native_photo_activity_changed(connection, owner, active),
                status_changed=lambda: self.callback('photo_sync', {}),
                native_metadata_current=lambda:(support.supports(channel) if support is not None else
                    self._current_native_source_metadata(peer_id,static_public,channel,generation)),
                native_wifi_current=lambda:((support.supports(channel) if support is not None else
                    self._current_native_source_metadata(peer_id,static_public,channel,generation))
                     and self.connection_transports.get(peer_id)=='wifi'),media_support=support,
                private_pc_video_runtime=support is not None and self._native_pc_video_checked,
                pc_batch_peer_ready=batch_peer_ready if support is not None and self._native_pc_image_batch_checked else None,
                private_pc_mixed_runtime=support is not None and self._native_pc_mixed_checked)
        except BaseException:
            authority.close()
            raise
        try:
            if destination_setup:
                # Do not publish a live native owner for a dormant, already
                # enabled policy merely because the off-state hint was shown.
                saved=connection._preferences.read()
                if saved.policy is not None and (not saved.associated or saved.policy.enabled):
                    raise ValueError('media_destination_disable_first')
            with self.lock:
                if (self._current_native_file_binding(peer_id, static_public, channel, generation) is not binding
                        or channel in self._native_file_connections or support is not None and not support.supports(channel)):
                    raise ValueError('file_desktop_native_owner_changed')
                if expected_media_support is not None and self._native_media_support.get(channel) is not expected_media_support:
                    raise ValueError('media_settings_native_choice_changed')
                self._native_file_connections[channel] = connection
                self._native_media_settings_previews.pop(channel,None)
            return connection
        except BaseException:
            connection.close()
            raise

    def _end_native_file_connection(self, channel):
        with self.lock:
            self._native_sending_setups.pop(channel,None)
            self._native_media_settings_previews.pop(channel,None)
            support=self._native_media_support.pop(channel,None)
            image_batch=self._native_pc_image_batch_support.pop(channel,None)
            if image_batch is not None:image_batch.close()
            if support is not None:support.close()
            bindings = getattr(self, '_file_channel_bindings', None)
            owners = getattr(self, '_native_file_connections', None)
            if bindings is not None:
                bindings.pop(channel, None)
            connection = owners.get(channel) if owners is not None else None
        if connection is not None:
            try:
                return connection.close()  # Native release callback removes owner only after actual I/O end.
            except Exception:
                # Revocation already happened. Keep the exact failed cleanup
                # owner for retry, without blocking ordinary transport-finally
                # cleanup or claiming resource release. No personal data logged.
                return False

    def photo_sync_state(self, peer_id):
        if not self._native_photo_built:return None
        connection_type=self._native_file_module('magnolie_file_desktop_connection').NativeDesktopFileConnection
        if not connection_type._data_handlers_ready:return None
        with self.lock:
            channel=self.connections.get(peer_id)
            binding=self._file_channel_bindings.get(channel) if channel is not None else None
            if binding is None or self._current_native_file_binding(peer_id,binding.static_public,channel,binding.generation) is not binding:
                return None
            peers=self.store.peers
            if len(peers)!=1 or peers[0].get('device_id')!=peer_id:return None
            personal=peers[0].get('personal_sync',{})
            status=peers[0].get('capabilities',{}).get('items',{}).get('device_status',{})
            if (peers[0].get('state')!='paired' or personal.get('own_device') is not True or personal.get('remote_own_device') is not True
                    or status.get('available') is not True or 21 not in status.get('versions',[])):return None
            controls=self._native_file_controls.get(channel,{})
            if (controls.get('capabilities.update')!=peers[0].get('capabilities')
                    or controls.get('grants.update')!=peers[0].get('grants')
                    or controls.get('personal_sync.settings')!={'format':1,'own_device':True}):return None
            connection=self._native_file_connections.get(channel)
            video_available=(connection_type._video_data_handlers_ready
                and self._current_native_video_metadata(peer_id,binding.static_public,channel,binding.generation))
        if connection is None:
            state=dict(available=True,state='off',enabled=False,mode='manual',albums=[])
            # A passive hint only. Opening the picker still requires the native
            # pairing, saved book and original protected preference witnesses.
            if binding.pairing_epoch is not None:state['photo_destination_setup']=True
            setup=self._native_sending_setup_hint(peer_id,binding,channel)
            if setup is not None:
                state['sending_setup']=setup
                if video_available:state['video_supported']=True
            with self.lock:
                preview=self._native_media_settings_previews.get(channel)
                if preview is not None and preview[0] is self._native_media_support.get(channel) and preview[0].supports(channel):
                    state['shared_media']=copy.deepcopy(preview[2])
                    if video_available:state['video_supported']=True
            return state
        state=connection.desktop_snapshot()
        if binding.pairing_epoch is not None:state['photo_destination_setup']=True
        if video_available:
            state['video_supported']=True
            for field,default in (('video_enabled',False),('video_destination',None),('video_albums',[]),('video_permission',None)):
                state.setdefault(field,default)
        else:
            for field in tuple(state):
                if field.startswith('video_'):state.pop(field)
        return state

    def photo_sync_destination_choice(self,peer_id,expected_fingerprint,operation,media_type,selection=None,path=None,witness=None,book_version=None,book_witness=None):
        """Original native prepare/dialog/commit owner; never public/wire paths."""
        if operation=='prepare' and self.photo_sync_state(peer_id) is None:raise ValueError('photo_sync_unavailable')
        with self.lock:
            channel=self.connections.get(peer_id);binding=self._file_channel_bindings.get(channel)
            if (binding is None or type(expected_fingerprint) is not str
                    or fingerprint(unb64(binding.static_public,32)).lower()!=expected_fingerprint.lower()):
                raise ValueError('phone_control_conflict')
            connection=self._native_file_connections.get(channel)
        if (connection is None and operation=='prepare' and media_type=='images'
                and binding.pairing_epoch is not None and selection is None and path is None and witness is None):
            # Read existing native identity only. Do not migrate a legacy peer,
            # start activation or create preferences just to show a dialog.
            connection=self.open_native_file_connection(peer_id,binding.static_public,channel,binding.generation,destination_setup=True)
        if connection is None:raise ValueError('photo_sync_not_enabled')
        return connection.native_destination_choice(operation,kind=media_type,selection=selection,path=path,witness=witness,
            book_version=book_version,book_witness=book_witness)

    def photo_sync_collection_choice(self,peer_id,expected_fingerprint,operation,media_type,selection=None,path=None,witness=None,version=None):
        """Private native GTK selection only; no public action/wire path fields."""
        if self.photo_sync_state(peer_id) is None:raise ValueError('photo_sync_unavailable')
        with self.lock:
            channel=self.connections.get(peer_id);binding=self._file_channel_bindings.get(channel)
            if (binding is None or type(expected_fingerprint) is not str
                    or fingerprint(unb64(binding.static_public,32)).lower()!=expected_fingerprint.lower()):
                raise ValueError('phone_control_conflict')
            connection=self._native_file_connections.get(channel)
        if connection is None:raise ValueError('photo_sync_not_enabled')
        return connection.native_collection_choice(operation,kind=media_type,selection=selection,path=path,witness=witness,version=version)

    def photo_sync_backup_locations(self,peer_id,expected_fingerprint,media_type,operation,version,book_version,path):
        """Private native IPC only, separate from public photo action/wire schemas."""
        if self.photo_sync_state(peer_id) is None:raise ValueError('photo_sync_unavailable')
        with self.lock:
            channel=self.connections.get(peer_id);binding=self._file_channel_bindings.get(channel)
            if (binding is None or type(expected_fingerprint) is not str
                    or fingerprint(unb64(binding.static_public,32)).lower()!=expected_fingerprint.lower()):
                raise ValueError('phone_control_conflict')
            connection=self._native_file_connections.get(channel)
        if connection is None:raise ValueError('photo_sync_not_enabled')
        return connection.native_backup_locations(media_type,operation=operation,version=version,book_version=book_version,native_path=path)

    def _native_sending_setup_hint(self,peer_id,binding,channel):
        # Display/CAS metadata only. No store read, key initialization or native
        # connection is allowed from a passive report (which may own self.lock).
        if (type(channel) is not SecureChannel or not self._current_native_source_metadata(
                peer_id,binding.static_public,channel,binding.generation)):return None
        return dict(version=hashlib.sha256(canonical(dict(domain='native-sending-setup-v1',
            channel=id(channel),generation=binding.generation,pairing=binding.pairing_epoch,
            identity=binding.local_identity.receiver_identity_sha256,peer=self.store.peers[0]))).hexdigest())

    def _native_sending_setup_preferences(self,binding,channel):
        if binding.pairing_epoch is None:
            subject=dict(local_id=binding.local_identity.receiver_id,local_identity=binding.local_identity.receiver_identity_sha256,
                peer_id=binding.peer_id,peer_identity=hashlib.sha256(unb64(binding.static_public,32)).hexdigest())
            name='photo-preferences-v1-'+hashlib.sha256(canonical(subject)).hexdigest()
            if os.path.lexists(os.path.join(binding.native_directory,name)):
                raise ValueError('media_sending_existing_pairing_review_required')
            return None
        authority=self.open_native_file_authority(binding.peer_id,binding.static_public,channel,binding.generation)
        try:
            preferences=importlib.import_module('magnolie_photo_preferences').ProtectedPhotoPreferences(authority)
            try:snapshot=preferences.read()
            finally:preferences.close()
            if snapshot.policy is not None and not snapshot.associated:
                raise ValueError('media_sending_existing_pairing_review_required')
            return snapshot
        finally:authority.close()

    def _initialize_explicit_file_pairing(self,peer_id,binding,channel,*,native_current=lambda:True,native_published=lambda binding:None):
        # Same narrow, durable native activation used for explicit RECEIVE and
        # confirmed first SEND. Pairing alone or a UI status cannot call it.
        from dataclasses import replace
        from copy import deepcopy
        protection_type=self._native_file_module('magnolie_file_native_authority').ExistingFileTransferProtection
        with self.lock:
            original=binding;expected=deepcopy(self.store.peers[0]);adopted=[None]
            def permitted():
                current=self._current_native_file_binding(peer_id,original.static_public,channel,original.generation)
                wanted=expected if adopted[0] is None else dict(expected,file_pairing_epoch=adopted[0].pairing_epoch)
                return (native_current() is True and current is (original if adopted[0] is None else adopted[0])
                    and len(self.store.peers)==1 and self.store.peers[0]==wanted
                    and self._native_file_module('magnolie_file_desktop_connection').NativeDesktopFileConnection._data_handlers_ready)
            def published(peer):
                self.store.peers[0]['file_pairing_epoch']=peer['file_pairing_epoch']
                adopted[0]=replace(original,pairing_epoch=peer['file_pairing_epoch'])
                self._file_channel_bindings[channel]=adopted[0]
                native_published(adopted[0])
            with protection_type(original.native_directory) as protection:
                saved=protection.initialize_native_file_pairing(expected,permitted,published)
            if adopted[0] is None:published(saved)
            return adopted[0]

    def _native_first_sending_consent(self,peer_id,binding,channel,operation,photos,videos,selection,version):
        from copy import deepcopy
        _hex=importlib.import_module('magnolie_file_control')._hex
        NativeMediaRetention=importlib.import_module('magnolie_media_retention').NativeMediaRetention
        if (operation not in ('prepare','commit','cancel') or
                (type(photos) is not bool or type(videos) is not bool or selection is not None or not _hex(version)
                 if operation=='prepare' else not _hex(selection) or photos is not None or videos is not None or version is not None)):
            raise ValueError('media_sending_native_choice_invalid')
        with self.lock:
            if operation=='prepare':
                hint=self._native_sending_setup_hint(peer_id,binding,channel)
                if hint is None or hint['version']!=version:raise ValueError('media_sending_native_choice_changed')
                expected_peer=deepcopy(self.store.peers[0]);choice=None
            else:
                choice=self._native_sending_setups.get(channel)
                if choice is None or choice[0]!=selection:raise ValueError('media_sending_native_choice_changed')
                self._native_sending_setups.pop(channel)
                if operation=='cancel':return dict(canceled=True)
                expected_peer=choice[3]
        original_binding=binding;live_binding=[binding];owned_connection=[None]
        def current():
            with self.lock:
                if (self._current_native_file_binding(peer_id,binding.static_public,channel,binding.generation) is not live_binding[0]
                        or self._native_file_connections.get(channel) is not owned_connection[0]
                        or len(self.store.peers)!=1 or self.store.peers[0]!=expected_peer
                        or not self._current_native_source_metadata(peer_id,binding.static_public,channel,binding.generation)
                        or choice is not None and (choice[2] is not original_binding or time.monotonic()>=choice[1])):
                    raise ValueError('media_sending_native_choice_changed')
            return True
        current()
        with NativeMediaRetention(binding.native_directory) as retention:
            with retention.permit(current) as permit:
                if permit is None:raise ValueError('media_sending_saved_book_required')
                book=retention.saved_book_version()
                expected=self._native_sending_setup_preferences(binding,channel);current()
                if operation=='prepare':
                    consent=expected.policy.sending if expected is not None and expected.policy is not None else None
                    token=secrets.token_hex(32)
                    with self.lock:
                        current();self._native_sending_setups[channel]=(token,time.monotonic()+60,binding,expected_peer,book,expected,photos,videos)
                    return dict(selection=token,version=version,photos=photos,videos=videos,
                        current_photos=bool(consent and consent.photos),current_videos=bool(consent and consent.videos),
                        display_name=expected_peer.get('display_name',''))
                if book!=choice[4] or expected!=choice[5]:raise ValueError('media_sending_native_choice_changed')
                if not choice[6] and not choice[7]:return dict(photos=False,videos=False)
                permit.require_current();current()
                def activation_current():permit.require_current();return True
                def activated(adopted):
                    live_binding[0]=adopted;expected_peer['file_pairing_epoch']=adopted.pairing_epoch
                binding=self._initialize_explicit_file_pairing(peer_id,binding,channel,
                    native_current=activation_current,native_published=activated)
                connection=self.open_native_file_connection(peer_id,binding.static_public,channel,binding.generation)
                owned_connection[0]=connection
                try:
                    with connection._operation():
                        permit.require_current();snapshot=connection._preferences.read()
                        if expected is not None and snapshot!=expected:raise ValueError('media_sending_native_choice_changed')
                        if expected is None and snapshot.policy is not None:raise ValueError('media_sending_native_choice_changed')
                        result=connection._preferences.configure_sending(connection._preferences.issue_action(),snapshot,photos=choice[6],videos=choice[7])
                        permit.require_current();connection._send_controls(now_ms)
                        connection._media_transport.send_settings()
                    return dict(version=result.version,photos=choice[6],videos=choice[7])
                except BaseException:
                    connection.close();raise

    def photo_sync_sending_consent(self,peer_id,expected_fingerprint,operation,photos,videos,selection,version):
        """Private native GTK decision path, never a public photo action/flag."""
        with self.lock:
            original_channel=self.connections.get(peer_id)
            pending=self._native_sending_setups.get(original_channel) if original_channel is not None else None
        try:
            if self.photo_sync_state(peer_id) is None:raise ValueError('photo_sync_unavailable')
            with self.lock:
                channel=self.connections.get(peer_id);binding=self._file_channel_bindings.get(channel)
                if (binding is None or type(expected_fingerprint) is not str
                        or fingerprint(unb64(binding.static_public,32)).lower()!=expected_fingerprint.lower()):
                    raise ValueError('phone_control_conflict')
                connection=self._native_file_connections.get(channel)
                setup=channel in self._native_sending_setups
            if connection is None or operation!='prepare' and setup:
                return self._native_first_sending_consent(peer_id,binding,channel,operation,photos,videos,selection,version)
            return connection.native_sending_consent(operation,photos=photos,videos=videos,selection=selection,version=version)
        except BaseException:
            # A denied commit is one-use even if a later metadata ACK repairs
            # readiness. A stale/mismatched ticket must not discard a newer one.
            if operation=='commit' and pending is not None and pending[0]==selection:
                with self.lock:
                    if self._native_sending_setups.get(original_channel) is pending:
                        self._native_sending_setups.pop(original_channel)
            raise

    def photo_sync_action(self, peer_id, expected_fingerprint, request):
        """Local native Organizer/daemon entry. Wire peers cannot call this API."""
        if type(request) is dict and request.get('action')=='shared_setting':
            if set(request)!={'action','field','value','version'}:raise ValueError('photo_sync_invalid_action')
            if self.photo_sync_state(peer_id) is None:raise ValueError('photo_sync_unavailable')
            with self.lock:
                channel=self.connections.get(peer_id);binding=self._file_channel_bindings.get(channel)
                if (binding is None or type(expected_fingerprint) is not str
                        or fingerprint(unb64(binding.static_public,32)).lower()!=expected_fingerprint.lower()):
                    raise ValueError('phone_control_conflict')
                connection=self._native_file_connections.get(channel)
                preview=self._native_media_settings_previews.get(channel) if connection is None else None
                version=request['version']
                if connection is None:
                    if preview is None or self._native_media_support.get(channel) is not preview[0] or not preview[0].supports(channel):
                        raise ValueError('photo_sync_not_enabled')
                    if preview[2]['version']!=version:raise ValueError('media_settings_native_choice_changed')
                    version=preview[1]
            if connection is None:
                connection=self.open_native_file_connection(peer_id,binding.static_public,channel,binding.generation,
                    expected_media_support=preview[0])
            return connection.native_shared_media_setting(request['field'],request['value'],version)
        if (type(request) is not dict or not {'action'}<=set(request)<= {'action','album_id','video_album_id','job_owner','historical_choice'}
                 or request['action'] not in ('enable','disable','request_read','discover','sync','stop','mode_manual','mode_automatic',
                    'inspect_recovery','recover_saved','repair_receipt','animations_separate','animations_together','captures_separate','captures_together',
                    'videos_enable','videos_disable','videos_request_read','videos_discover','videos_sync','videos_default_destination','photos_default_destination',
                    'sync_selected','sync_shared','setup_automatic_receive')
                or ('album_id' in request) != (request['action'] in ('sync','videos_sync','sync_selected'))
                or ('video_album_id' in request) != (request['action']=='sync_selected')
                or ('job_owner' in request) != (request['action'] in ('recover_saved','repair_receipt'))
                or ('historical_choice' in request) != (request['action'] in ('animations_separate','animations_together','captures_separate','captures_together'))
                or 'historical_choice' in request and (type(request['historical_choice']) is not str or request['historical_choice']!='keep_existing')
                or 'job_owner' in request and (type(request['job_owner']) is not str or re.fullmatch('[0-9a-f]{32}',request['job_owner']) is None)
                or request.get('album_id') is not None and type(request['album_id']) is not str
                or request.get('video_album_id') is not None and type(request['video_album_id']) is not str):
            raise ValueError('photo_sync_invalid_action')
        if self.photo_sync_state(peer_id) is None:raise ValueError('photo_sync_unavailable')
        with self.lock:
            channel=self.connections.get(peer_id);binding=self._file_channel_bindings.get(channel)
            if (binding is None or type(expected_fingerprint) is not str
                    or fingerprint(unb64(binding.static_public,32)).lower()!=expected_fingerprint.lower()):
                raise ValueError('phone_control_conflict')
            connection=self._native_file_connections.get(channel)
            if connection is None and request['action']!='enable':raise ValueError('photo_sync_not_enabled')
            if connection is None:
                # Explicit bootstrap uses the existing native peer-write monitor,
                # not a new lock with reversed ordering or a migrating loader.
                binding=self._initialize_explicit_file_pairing(peer_id,binding,channel)
        if connection is None:
            connection=self.open_native_file_connection(peer_id,binding.static_public,channel,binding.generation)
        options=dict(job_owner=request.get('job_owner'),historical_choice=request.get('historical_choice'))
        if request['action']=='sync_selected':options['video_album_id']=request['video_album_id']
        return connection.desktop_session().start(request['action'],request.get('album_id'),**options)

    @staticmethod
    def _equivalent_native_metadata_refresh(previous, current):
        # Compare the complete validated bodies, including flags not used by
        # this consumer. A refresh can retain authority, never add any.
        return (type(previous) is dict and type(current) is dict
                and type(previous.get('revision')) is int and type(current.get('revision')) is int
                and current['revision']>previous['revision']
                and {key:value for key,value in previous.items() if key!='revision'}==
                    {key:value for key,value in current.items() if key!='revision'})

    def _observe_native_file_control(self, peer, channel, kind, message, *, duplicate=False, acknowledged=True):
        # Positive connection metadata requires actual secure ACK completion.
        # A validated withdrawal revokes immediately, even if ACK output fails.
        # This is neither a Notes-content grant nor a file/Android READ grant. Persisted
        # capabilities alone must not start a file session during FS1 warmup.
        if kind not in ('capabilities.update','grants.update','personal_sync.settings'):return
        body=message['body']
        peer_field={'capabilities.update':'capabilities','grants.update':'grants'}.get(kind)
        if not acknowledged and not (kind=='personal_sync.settings' and body.get('own_device') is False):
            # A changed/uncertain metadata exchange cannot reuse an older
            # positive witness, even if a later persisted value looks identical.
            with self.lock:
                controls=self._native_file_controls.get(channel,{})
                previous=self._native_file_control_receipts.get(channel,{}).get(kind)
                if duplicate and previous==message and controls.get(kind)==body:
                    # The original exact ACK already completed on this channel.
                    # A repeated receipt neither grants anything nor withdraws it.
                    return
                current=controls.get(kind)
                if peer_field is not None:
                    latest=peer.get(peer_field)
                    if (duplicate and type(previous) is dict and type(current) is dict
                            and current==latest and previous.get('body')==current
                            and type(current.get('revision')) is int and type(body.get('revision')) is int
                            and body['revision']<current['revision']):
                        # The dispatcher checked the superseded receipt against
                        # durable replay history. Keep this reader's newer ACK.
                        return
                    if body==latest and self._equivalent_native_metadata_refresh(current,body):
                        return # Keep the old acknowledged body until the new ACK is written.
                controls.pop(kind,None)
                support=self._native_media_support.get(channel)
                if support is not None:support.close()
            return
        with self.lock:
            receipts=self._native_file_control_receipts.setdefault(channel,{})
            previous=receipts.get(kind)
            if peer_field is not None and body!=peer.get(peer_field):return
            if duplicate and previous is not None and previous!=message:
                if kind=='personal_sync.settings':
                    if body.get('own_device') is not False:return
                elif body.get('revision',-1)<=previous.get('body',{}).get('revision',-1):return
            controls=self._native_file_controls.setdefault(channel,{})
            support=self._native_media_support.get(channel)
            current=controls.get(kind)
            equivalent=peer_field is not None and self._equivalent_native_metadata_refresh(current,body)
            if support is not None and current!=body and not equivalent:support.close()
            controls[kind]=json.loads(json.dumps(body))
            receipts[kind]=json.loads(json.dumps(message))
        if self._native_photo_built:
            self._resume_automatic_photos(peer,channel)
            self.callback('photo_sync',{})

    def _resume_automatic_photos(self, peer, channel):
        if self.photo_sync_state(peer['device_id']) is None:return
        with self.lock:
            if channel in self._native_file_connections:return
            binding=self._file_channel_bindings.get(channel)
            if binding is None or binding.pairing_epoch is None:return
        connection=None
        try:
            # Existing-key, read-only preference inspection. No legacy bootstrap,
            # folder defaults, phone prompt or manual-mode run on reconnection.
            authority=self.open_native_file_authority(peer['device_id'],peer['static_public'],channel,binding.generation)
            try:
                from importlib import import_module
                preferences=import_module('magnolie_photo_preferences').ProtectedPhotoPreferences(authority)
                try:stored=preferences.read()
                finally:preferences.close()
                policy=stored.policy
                if policy is None or not stored.associated:return
                receiver_auto=(policy.enabled and stored.mode=='automatic' and stored.destination_available
                    and policy.mapping_store is not None and policy.job_catalog is not None)
                media=import_module('magnolie_media_sync')
                shared_saved=media.NativeMediaSettingsStore.has_stored_settings(authority)
                receiver_shared=(shared_saved and policy.enabled and stored.destination_available
                    and policy.mapping_store is not None and policy.job_catalog is not None
                    and self._current_native_source_metadata(peer['device_id'],peer['static_public'],channel,binding.generation))
                consent=policy.sending
                sender=(consent is not None and consent.pairing_epoch==binding.pairing_epoch
                    and (consent.photos or consent.videos)
                    and self._current_native_source_metadata(peer['device_id'],peer['static_public'],channel,binding.generation))
                if not (receiver_auto and not shared_saved) and not receiver_shared and not sender:return
            finally:authority.close()
            connection=self.open_native_file_connection(peer['device_id'],peer['static_public'],channel,binding.generation)
            shared_waiting=shared_saved
            if sender or receiver_shared:
                # Composition/control only. No discovery, RECEIVE, media scan,
                # default directory, or cached shared-intent adoption on reconnect.
                connection.send_controls()
                connection._media_transport.send_settings()
            # A saved shared direction must not be replaced by the older
            # receiver-only bootstrap before this channel's fresh agreement.
            if receiver_auto and not shared_waiting:connection.desktop_session().start('resume_automatic')
        except (ValueError,OSError):
            if connection is not None:connection.close()
            # Uncertain metadata is HOLD; no default record or automatic repair.

    def _current_native_source_metadata(self,peer_id,static_public,channel,generation,*,require_legacy_shared=True):
        """Lock-free deny-only witness for source/socket worker callbacks.

        File/book/mapping authority is checked independently by the live source.
        Never take the service monitor or read native files from this callback.
        """
        binding=self._file_channel_bindings.get(channel)
        peers=self.store.peers;controls=self._native_file_controls.get(channel,{})
        if (not self.enabled or self.stop_event.is_set() or binding is None or generation!=self._generation
                or binding.generation!=generation or binding.peer_id!=peer_id or binding.static_public!=static_public
                or binding.store_owner is not self.store
                or self.connections.get(peer_id) is not channel or len(peers)!=1):return False
        peer=peers[0];personal=peer.get('personal_sync',{});status=peer.get('capabilities',{}).get('items',{}).get('device_status',{})
        return bool(peer.get('device_id')==peer_id and peer.get('static_public')==static_public and peer.get('state')=='paired'
            and personal.get('own_device') is True and personal.get('remote_own_device') is True
            and status.get('available') is True and 21 in status.get('versions',[])
            and (not require_legacy_shared or 23 in status.get('versions',[]))
            and 'capabilities.update' in controls and 'grants.update' in controls
            and (controls.get('capabilities.update')==peer.get('capabilities')
                 or self._equivalent_native_metadata_refresh(controls.get('capabilities.update'),peer.get('capabilities')))
            and (controls.get('grants.update')==peer.get('grants')
                 or self._equivalent_native_metadata_refresh(controls.get('grants.update'),peer.get('grants')))
            and controls.get('personal_sync.settings')=={'format':1,'own_device':True})

    def _begin_native_media_support(self,peer,channel,*,feature=None):
        # Private session reader only. No file owner, settings, grants or
        # folders are opened here, and no packet is queued for later replay.
        if not self._native_media_support_checked or not self._native_photo_built or type(channel) is not SecureChannel:return None
        peer_id=peer.get('device_id');static_public=peer.get('static_public')
        connection_type=self._native_file_module('magnolie_file_desktop_connection').NativeDesktopFileConnection
        if not connection_type._data_handlers_ready:return None
        support = self._native_file_module('magnolie_media_support')
        if feature is None:feature=support.SHARED_SETTINGS
        with self.lock:
            binding=self._file_channel_bindings.get(channel)
            if binding is None or binding.pairing_epoch is None:return None
            settings = None
            attempts = self._native_media_support
            if feature==support.PC_IMAGE_BATCH:
                settings=self._native_media_support.get(channel)
                if not self._native_pc_image_batch_checked or settings is None or not settings.supports(channel):
                    return None
                attempts=self._native_pc_image_batch_support
            elif feature!=support.SHARED_SETTINGS:
                return None
            def current():
                return (self._native_media_support_checked and connection_type._data_handlers_ready
                    and (settings is None or self._native_pc_image_batch_checked and settings.supports(channel))
                    and self._file_channel_bindings.get(channel) is binding
                    and self.connection_transports.get(peer_id)=='wifi'
                    and self._current_native_source_metadata(peer_id,static_public,channel,binding.generation,require_legacy_shared=False))
            if not current():return None
            attempt=attempts.get(channel)
            if attempt is not None:return attempt  # Never restart a retired original attempt.
            attempt=support.NativeMediaSupportAttempt(channel,current,feature=feature)
            attempts[channel]=attempt
        attempt.send()  # No service monitor across authenticated output.
        if settings is None:self._project_native_media_support(peer,channel,attempt)
        return attempt

    def _native_media_support_ack(self,peer,channel,payload):
        with self.lock:
            settings=self._native_media_support.get(channel)
            attempt=next((owner for owner in (settings,self._native_pc_image_batch_support.get(channel))
                if owner is not None and owner.owns_ack(channel,payload)),None)
            binding=self._file_channel_bindings.get(channel)
            if (attempt is None or binding is None or binding.peer_id!=peer.get('device_id')
                    or binding.static_public!=peer.get('static_public')):
                return False
        was_ready=attempt.supports(channel)
        attempt.receive(channel,payload)
        if attempt is settings:self._project_native_media_support(peer,channel,attempt)
        elif not was_ready and attempt.supports(channel):self._project_native_image_batch(channel)
        return True # An obsolete original receipt still never reaches the personal outbox.

    def _project_native_image_batch(self,channel):
        with self.lock:
            connection=self._native_file_connections.get(channel)
        if connection is not None:
            try:connection.observe_private_batch_ready()
            except (ValueError,OSError):pass  # The next native control rechecks readiness.
        self.callback('photo_sync',{})

    def _project_native_media_support(self,peer,channel,attempt):
        # Either receipt can finish the original exchange (or post-write
        # publication of our own offer can be last). Claim the transition once.
        with self.lock:
            binding=self._file_channel_bindings.get(channel)
            if (binding is None or binding.peer_id!=peer.get('device_id') or binding.static_public!=peer.get('static_public')
                    or self._native_media_support.get(channel) is not attempt or not attempt.supports(channel)
                    or attempt in self._native_media_support_projected
                    or self._current_native_source_metadata(binding.peer_id,binding.static_public,channel,binding.generation)):
                return
            self._native_media_support_projected.add(attempt)
        self._resume_private_media_receiver(peer,channel,binding,attempt)

    def _resume_private_media_receiver(self,peer,channel,binding,attempt):
        # Fresh support permits a read-only check, not a sync. Only previously
        # enabled, protected one-way WLAN choices plus native consent can reopen
        # the receiver to exchange fresh settings and native controls.
        with self.lock:
            if channel in self._native_file_connections or not attempt.supports(channel):return
        connection=None
        from cryptography.exceptions import InvalidTag
        try:
            media = self._native_file_module('magnolie_media_sync')
            preferences = self._native_file_module('magnolie_photo_preferences')
            authority=self.open_native_file_authority(peer['device_id'],binding.static_public,channel,binding.generation)
            try:
                body=media.NativeMediaSettingsStore(authority,support=attempt).read()
                # Discovery exposes the existing settings (or explicit off defaults),
                # never creates a file owner, persists defaults, sends or grants.
                version=hashlib.sha256(canonical(body)).hexdigest()
                preview=dict(version=hashlib.sha256(canonical([str(uuid.uuid4()),version])).hexdigest(),
                    values=media.configured(body) if body is not None else dict(media.DEFAULTS),
                    configured=body is not None,agreed=False)
                with self.lock:
                    if (self._native_media_support.get(channel) is not attempt or not attempt.supports(channel)
                            or channel in self._native_file_connections):return
                    self._native_media_settings_previews[channel]=(attempt,version,preview)
                self.callback('photo_sync',{})
                if body is None or media.effective(body)['auto_mode']!='wifi' or any(media.requested_for(body,kind,to_phone=True) for kind in ('images','video')):return
                kinds=[kind for kind in ('images','video') if media.requested_for(body,kind)]
                if not kinds:return
                prefs=preferences.ProtectedPhotoPreferences(authority)
                try:saved=prefs.read()
                finally:prefs.close()
                policy=saved.policy
                if (policy is None or not saved.associated
                        or not (policy.enabled and saved.destination_available
                            or kinds==['video'] and saved.independent_video_available)
                        or policy.mapping_store is None or policy.job_catalog is None
                        or 'video' in kinds and not saved.include_videos):return
            finally:authority.close()
            if not attempt.supports(channel):return
            connection=self.open_native_file_connection(peer['device_id'],binding.static_public,channel,binding.generation,
                expected_media_support=attempt)
            if connection._media_support is not attempt or connection._preferences.read()!=saved or connection._media_transport._store.read()!=body:
                connection.close();return
            connection._media_transport.send_settings()
            connection.send_controls() # Never a source command, permission request, directory creation or file offer.
        except (ValueError,OSError,InvalidTag,sqlite3.Error):
            if connection is not None:connection.close()

    def _native_photo_activity_changed(self, connection, owner, active):
        # These are in-process native owners, never serialized client claims.
        # Revocation does not manufacture END while the old I/O is still draining.
        if type(active) is not bool or owner is None: return
        with self.lock:
            if active:
                if (self._native_file_connections.get(connection._channel) is not connection
                        or connection._album_worker is not owner and not (
                            getattr(connection,'_desktop_session',None) is owner and getattr(owner,'_sync_active',False))): return
                self._native_photo_activity[owner] = connection
            elif self._native_photo_activity.get(owner) is connection:
                self._native_photo_activity.pop(owner)
            else: return
        # No UI/IPC callback while holding the native transport monitor.
        self.callback('media_activity', {})

    def _native_media_activity(self):
        with self.lock:
            camera = getattr(self, '_native_webcam_owner', None)
            return {'synchronizing': bool(self._native_photo_activity),
                'camera': bool(camera is not None and camera.is_streaming())}

    def tray_sync_activity(self):
        # Independent of the service monitor, which a blocked legacy sender can
        # own. This passive UI projection must never wait behind its network IO.
        activity = getattr(self, '_native_sync_activity', None)
        return {'synchronizing': activity is not None and activity.active}

    def _tray_sync_work(self):
        activity = getattr(self, '_native_sync_activity', None)
        return activity.enter() if activity is not None else contextlib.nullcontext()

    def _receive_native_file_message(self, peer, channel, payload):
        with self.lock:
            connection = self._native_file_connections.get(channel)
            binding = self._file_channel_bindings.get(channel)
            if (connection is None or binding is None
                    or self._current_native_file_binding(peer.get('device_id'), peer.get('static_public'), channel, binding.generation) is not binding):
                raise ValueError('file_desktop_native_route_unavailable')
        connection.receive(payload)

    def tray_report(self):
        """Read only live phone state; never discover Bluetooth adapters/devices."""
        with self.lock:
            peers = [(peer.get("device_id", ""), peer.get("display_name", ""),
                      peer.get("last_contact_ms", 0)) for peer in self.store.peers]
            transports = dict(self.connection_transports)
            enabled = self.enabled is True
        return {"enabled": enabled, "media_activity": self._native_media_activity(),
                "peers": [{"device_id": peer_id, "display_name": name,
                           "last_contact_ms": last_contact,
                           "state": "online_" + transports[peer_id] if transports.get(peer_id) else "offline",
                           "status": without_device_identifiers(self.store.status(peer_id))}
                          for peer_id, name, last_contact in peers]}

    def report(self):
        with self.lock:
            for peer_id, value in list(self.transient_identifiers.items()):
                if value[1] <= now_ms() or value[5] <= time.monotonic():
                    self._purge_identifiers(peer_id)
            for peer_id, request in list(self.identifier_requests.items()):
                if request[3] <= time.monotonic():
                    self._purge_identifiers(peer_id)
        bluetooth_available, bluetooth_reason = self.bluetooth_backend.availability()
        bluetooth_devices = (self.bluetooth_backend.paired_devices()
                             if bluetooth_available else [])
        peers = []
        binding_conflict = self.store.binding_conflict()
        for peer in self.store.peers:
            peer_id = peer.get("device_id", "")
            transport = self.connection_transports.get(peer_id, "")
            bluetooth = peer.get("bluetooth", {"enabled": False, "address": ""})
            personal = peer.get("personal_sync", {"own_device": False,
                "remote_own_device": False, "auto_wifi": False, "last_report": {}})
            peers.append({"device_id": peer_id, "display_name": peer.get("display_name", ""),
                          "fingerprint": fingerprint(unb64(peer["static_public"], 32)),
                           "contacts_read_available": self.contacts_available(peer_id),
                           "contact_groups_write_available": self.contact_groups_available(peer_id),
                           "contact_values_write_available": self.contact_values_available(peer_id),
                           "contact_group_titles_write_available": self.contact_group_titles_available(peer_id),
                           "contacts_fingerprint": hashlib.sha256(unb64(peer["static_public"], 32)).hexdigest(),
                           "state": "online_" + transport if transport else "offline",
                           "transport": transport,
                           "connection_error": self.connection_errors.get(peer_id, ""),
                          "last_contact_ms": peer.get("last_contact_ms", 0),
                          "status": self.store.status(peer_id),
                           "capabilities": peer.get("capabilities", {}),
                            "grants": peer.get("grants", {}),
                             "local_grants": peer.get("local_grants", {}),
                             "initial_skip_deletions": self.store.initial_skip_deletions(peer_id),
                           "bluetooth_enabled": bluetooth["enabled"],
                            "bluetooth_address": bluetooth["address"],
                             "call_audio": dict(peer.get("call_audio", {}), address=self._call_audio_address(peer)),
                            "custom_sync": peer.get("custom_sync", {}),
                             "note_sync": self.note_status(peer_id),
                             "shared_sync": self.shared_settings_status(peer_id),
                             "gui_connection_start": self.gui_connection_start_ready(peer_id),
                            "time_sync": self.time_status(peer_id),
                            "own_device": personal["own_device"] and not binding_conflict,
                           "remote_own_device": personal["remote_own_device"],
                            "auto_wifi": personal["auto_wifi"],
                           "personal_sync_active_auto": bool(
                               self.store.active_auto_run(peer_id)),
                           "personal_sync_report": personal["last_report"],
                           "personal_sync_last_success": self.store.personal_success(peer["device_id"])})
        for value in peers:
            photos=self.photo_sync_state(value['device_id'])
            if photos is not None:value['photo_sync']=photos
        return {"possible": True, "enabled": self.enabled,
                "media_activity": self._native_media_activity(),
                "desktop_features": self.store.desktop_features(),
                "listening": bool(self.server), "port": PORT,
                "device_id": self.store.identity["device_id"],
                "display_name": self.store.identity["display_name"],
                "fingerprint": fingerprint(unb64(self.store.identity["static_public"], 32)),
                 "pairing": bool(self.pairing_token and time.monotonic() < self.pairing_until),
                 "binding_conflict": binding_conflict,
                  "call_audio": self.call_audio_status(),
                  "peers": peers, "bluetooth": {"available": bluetooth_available,
                    "reason": bluetooth_reason, "uuid": BLUETOOTH_UUID,
                    "devices": bluetooth_devices}}

    def _mcp_emit(self, emit, event, payload):
        capture = getattr(self._mcp_worker, "capture", None)
        if capture is not None:
            if event in ("error", "pairing_error", "pairing_failed"):
                capture["failed"] = True
            return
        emit(event, payload)

    def _mcp_require_peer(self, peer_id, expected_fingerprint, require_paired=True):
        peer = self.store.peer(peer_id)
        if not peer or require_paired and peer.get("state") != "paired" or fingerprint(unb64(peer["static_public"], 32)).lower() != str(expected_fingerprint).lower():
            raise ValueError("phone_control_conflict")
        return peer

    def mcp_media_status(self, request):
        """Read the existing media projection, never configure, scan or transfer."""
        if (set(request) != {"action", "peerId", "fingerprint", "expectedRevision"}
                or any(type(request.get(key)) is not str for key in request)
                or re.fullmatch(r"[a-f0-9]{64}", request["expectedRevision"]) is None):
            return {"ok": False, "code": "invalid_selection"}
        try:
            def current():
                if request["expectedRevision"] != self.mcp_status(include_bluetooth=False)["revision"]:
                    raise ValueError("phone_control_conflict")
                return self._mcp_require_peer(request["peerId"], request["fingerprint"])
            with self.lock:
                current()
                channel = self.connections.get(request["peerId"])
            raw = self.photo_sync_state(request["peerId"])
            with self.lock:
                peer = current()
                if self.connections.get(request["peerId"]) is not channel:
                    return {"ok": False, "code": "source_changed"}
                supported = isinstance(raw, dict) and raw.get("available") is True
                raw = raw if supported else {}
                flag = lambda value: value if type(value) is bool else None
                shared = raw.get("shared_media")
                status = dict(peer_id=request["peerId"], fingerprint=fingerprint(unb64(peer["static_public"], 32)),
                    supported=supported, activation_required=False,
                    photos_enabled=flag(raw.get("enabled")), videos_enabled=flag(raw.get("video_enabled")),
                    video_supported=raw.get("video_supported") is True if supported else None,
                    automatic_wifi=(raw["mode"] == "automatic") if raw.get("mode") in ("manual", "automatic") else None,
                    busy=flag(raw.get("busy")), shared_settings_present=isinstance(shared, dict) if supported else None,
                    shared_settings_agreed=flag(shared.get("agreed")) if isinstance(shared, dict) else None,
                    persisted=False, transfer_started=False)
            return {"ok": True, "mediaStatus": status}
        except (ValueError, KeyError, TypeError):
            return {"ok": False, "code": "conflict"}
        except (RuntimeError, OSError):
            return {"ok": False, "code": "native_operation_failed"}

    def mcp_action(self, request):
        if request.get("action") == "media_status_read":
            return self.mcp_media_status(request)
        if str(request.get("action", "")).startswith("call_actor_"):
            return self.call_actors.action(request)
        if request.get("action") == "call_context_read":
            try:
                if set(request) != {"action", "peerId", "fingerprint"}:
                    raise ValueError("invalid_call_context_request")
                return {"ok": True, "callContext": self.mcp_call_context(request.get("peerId"), request.get("fingerprint"))}
            except PermissionError:
                return {"ok": False, "code": "not_granted"}
            except (ValueError, TypeError, KeyError):
                return {"ok": False, "code": "invalid_selection"}
        if request.get("action") in ("time_control_source", "time_control_query", "time_control_cancel"):
            try:
                peer, expected = request.get("peerId") or "", request.get("fingerprint") or ""
                if request["action"] == "time_control_source":
                    action = request.get("timerAction", "read")
                    if action not in ("read", "start", "pause", "resume", "finish"): raise ValueError("invalid_timer_action")
                    with self.lock:
                        source = self._time_control_source(peer, expected, action)
                        remote = (self.store.sole_peer(peer) or {}).get("capabilities", {}).get("items", {}).get("personal_tasks_sync", {})
                        local = desktop_capabilities()["items"].get("personal_tasks_sync", {})
                        supported = local.get("available") is True and remote.get("available") is True and all(time_control_contract.VERSION in value.get("versions", []) for value in (local, remote))
                    return {"ok": source is not None, "sourceRevision": source or "", "code": "none" if source else "not_granted" if supported else "unsupported_feature"}
                if request["action"] == "time_control_cancel":
                    return {"ok": True, **self.cancel_time_control(peer, expected, request.get("requestId"))}
                body = request.get("body")
                if not isinstance(request.get("sourceRevision"), str) or re.fullmatch(r"[a-f0-9]{64}", request["sourceRevision"]) is None:
                    raise ValueError("invalid_timer_source")
                result = self.request_time_control(peer, expected, body, request["sourceRevision"])
                return {"ok": True, "timeControl": result}
            except TimeoutError: return {"ok": False, "code": "native_timeout_after_dispatch"}
            except PermissionError as error: return {"ok": False, "code": "cancelled_after_dispatch" if "cancelled" in str(error) else "source_changed"}
            except ValueError: return {"ok": False, "code": "invalid_selection"}
            except RuntimeError as error: return {"ok": False, "code": "native_busy" if str(error) == "timer_control_busy" else "native_operation_failed"}
            except OSError: return {"ok": False, "code": "native_operation_failed_after_dispatch"}
        if request.get("action") == "notes_settings_read":
            try:
                return {"ok": True, "notesSettings": self.mcp_notes_settings(request.get("peerId"), request.get("fingerprint"))}
            except (ValueError, PermissionError):
                return {"ok": False, "code": "conflict"}
        if request.get("action") in ("device_status_query", "device_status_cancel"):
            try:
                query = request.get("queryId")
                if not valid_uuid(query, 4):
                    return {"ok": False, "code": "invalid_selection"}
                peer_id, expected = request.get("peerId") or "", request.get("fingerprint") or ""
                if request["action"] == "device_status_cancel":
                    return {"ok": True, "action": "device_status_cancel", "cancelled": self.cancel_device_status(peer_id, expected, query), "persisted": False}
                if not isinstance(request.get("expectedRevision"), str) or not re.fullmatch(r"[a-f0-9]{64}", request["expectedRevision"]):
                    return {"ok": False, "code": "invalid_selection"}
                include = request.get("includeIdentifiers", False)
                if type(include) is not bool:
                    return {"ok": False, "code": "invalid_selection"}
                token = self.read_device_status(peer_id, expected, include, query, request.get("expectedRevision"))
                return {"ok": True, "action": "device_status_query", "deviceStatusToken": token, "persisted": False}
            except TimeoutError:
                return {"ok": False, "code": "native_timeout"}
            except PermissionError as error:
                return {"ok": False, "code": "cancelled" if str(error) == "device_status_cancelled" else
                    "conflict" if str(error) in ("device_status_source_changed", "device_status_request_reused") else "not_granted"}
            except ValueError:
                return {"ok": False, "code": "invalid_selection"}
            except RuntimeError as error:
                return {"ok": False, "code": "native_busy" if str(error) == "device_status_busy" else "native_operation_failed"}
        if not self._mcp_operations.acquire(blocking=False):
            return {"ok": False, "code": "native_busy"}
        capture = {"failed": False}
        previous = getattr(self._mcp_worker, "capture", None)
        self._mcp_worker.capture = capture
        try:
            action = request.get("action")
            with self.lock:
                current_revision = (self.mcp_notes_settings(request.get("peerId"), request.get("fingerprint"))["revision"]
                    if action in ("notes_settings_update", "notes_ownership", "notes_legacy_mode", "notes_note_direction", "notes_legacy_policy") else self.mcp_status(include_bluetooth=False)["revision"])
                if request.get("expectedRevision") != current_revision:
                    return {"ok": False, "code": "conflict"}
                peer_id, expected = request.get("peerId") or "", request.get("fingerprint") or ""
                if action in ("remove", "grant", "bluetooth"):
                    self._mcp_require_peer(peer_id, expected, require_paired=action != "remove")
                context = None
                if action in ("pairing_confirm", "pairing_cancel"):
                    context = self.pairings.get(request.get("attemptId"))
                    public = (context or {}).get("public") or {}
                    if not context or context.get("decision") is not None or context.get("mcp_deadline", float("inf")) <= time.monotonic() or public.get("id") != peer_id or str(public.get("fingerprint") or "").lower() != expected.lower():
                        return {"ok": False, "code": "conflict"}
            persisted = False
            if action == "notes_legacy_policy":
                if request.get("name") not in ("custom", "time") or type(request.get("enabled")) is not bool:
                    return {"ok": False, "code": "invalid_selection"}
                with self.lock:
                    state = self.mcp_notes_settings(peer_id, expected)
                    if state["revision"] != request["expectedRevision"]:
                        return {"ok": False, "code": "conflict"}
                    if state["shared"]["supported"] or state["shared"]["initialized"]:
                        return {"ok": False, "code": "unsupported_feature"}
                    peer = self._mcp_require_peer(peer_id, expected)
                    if request["name"] == "time":
                        self.set_time_sync(peer_id, request["enabled"])
                    else:
                        old = peer.get("custom_sync", {}).get("local", {})
                        self.send_custom_sync(peer_id, "personal_sync.custom_settings", self._custom_settings(request["enabled"], old.get("revision", 0) + 1))
                    stored_peer = next((item for item in self.store._load_peers() if item.get("device_id") == peer_id), {})
                    stored = stored_peer.get("time_sync" if request["name"] == "time" else "custom_sync", {}).get("local", {})
                    if capture["failed"] or stored.get("enabled") is not request["enabled"]:
                        return {"ok": False, "code": "verification_failed"}
                    return {"ok": True, "action": action, "notesSettings": self.mcp_notes_settings(peer_id, expected),
                        "localVerified": True, "persisted": True, "deliveryConfirmed": False}
            elif action == "notes_note_direction":
                mode = request.get("mode")
                if mode not in ("phone_import", "two_way"):
                    return {"ok": False, "code": "invalid_selection"}
                self.set_note_mode(peer_id, mode, expected_fingerprint=expected, expected_revision=request["expectedRevision"])
                with self.lock:
                    self._mcp_require_peer(peer_id, expected)
                    stored = next((item for item in self.store._load_peers() if item.get("device_id") == peer_id), {})
                    if capture["failed"] or stored.get("note_sync", {}).get("local", {}).get("mode") != mode:
                        return {"ok": False, "code": "verification_failed"}
                    return {"ok": True, "action": action, "notesSettings": self.mcp_notes_settings(peer_id, expected),
                        "localVerified": True, "persisted": True, "deliveryConfirmed": False}
            elif action == "notes_legacy_mode":
                if type(request.get("enabled")) is not bool or type(request.get("skipDeletions")) is not bool:
                    return {"ok": False, "code": "invalid_selection"}
                self.set_personal_sync_mode(peer_id, request["enabled"], request["skipDeletions"], expected_fingerprint=expected, expected_revision=request["expectedRevision"])
                with self.lock:
                    self._mcp_require_peer(peer_id, expected)
                    stored = next((item for item in self.store._load_peers() if item.get("device_id") == peer_id), {})
                    personal = stored.get("personal_sync", {})
                    grants = stored.get("local_grants", {}).get("grants", {})
                    if capture["failed"] or personal.get("own_device") is not True or personal.get("auto_wifi") is not request["enabled"] or any(grants.get(name) is not True for name in ("personal_notes_sync", "personal_tasks_sync")) or grants.get("personal_deletions_sync") is not (not request["skipDeletions"]):
                        return {"ok": False, "code": "verification_failed"}
                    return {"ok": True, "action": action, "notesSettings": self.mcp_notes_settings(peer_id, expected),
                        "localVerified": True, "persisted": True, "deliveryConfirmed": False}
            elif action == "notes_ownership":
                if type(request.get("enabled")) is not bool:
                    return {"ok": False, "code": "invalid_selection"}
                self.set_personal_sync(peer_id, request["enabled"], expected_fingerprint=expected, expected_revision=request["expectedRevision"])
                with self.lock:
                    peer = self._mcp_require_peer(peer_id, expected)
                    stored = next((item for item in self.store._load_peers() if item.get("device_id") == peer_id), {})
                    personal = stored.get("personal_sync", {})
                    verified = bool(stored and stored.get("static_public") == peer["static_public"] and personal.get("own_device") is request["enabled"] and
                        personal.get("auto_wifi") is peer.get("personal_sync", {}).get("auto_wifi") and (request["enabled"] or personal.get("auto_wifi") is False))
                    if capture["failed"] or not verified:
                        return {"ok": False, "code": "verification_failed"}
                    return {"ok": True, "action": action, "notesSettings": self.mcp_notes_settings(peer_id, expected),
                        "localVerified": True, "persisted": True, "deliveryConfirmed": False}
            elif action == "notes_settings_update":
                if not self.mcp_notes_settings(peer_id, expected)["shared"]["supported"]:
                    return {"ok": False, "code": "unsupported_feature"}
                field, value, initial = request.get("field"), request.get("value"), request.get("initial")
                try:
                    shared_sync_contract.setting_value(field, value)
                    if not isinstance(initial, dict) or set(initial) != set(shared_sync_contract.DEFAULTS):
                        raise ValueError("incomplete_initial")
                    shared_sync_contract.create(self.store.identity["device_id"], initial)
                except (ValueError, TypeError):
                    return {"ok": False, "code": "invalid_selection"}
                self.change_common_preference(peer_id, expected, field, value, initial, expected_revision=request["expectedRevision"])
                with self.lock:
                    peer = self._mcp_require_peer(peer_id, expected)
                    stored = next((item for item in self.store._load_peers() if item.get("device_id") == peer_id), None)
                    body = self.store.shared_settings(peer_id, peer["static_public"])
                    values = shared_sync_contract.effective(body) if body is not None else {}
                    persisted = bool(stored and stored.get("personal_sync", {}).get("own_device") is True and
                        stored.get("static_public") == peer["static_public"] and body is not None and
                        values.get(field) == value and
                        stored.get("personal_sync", {}).get("auto_wifi") is (values["auto_mode"] == "wifi") and
                        stored.get("local_grants", {}).get("grants", {}).get("personal_deletions_sync") is (not values["skip_deletions"]))
                    if capture["failed"] or not persisted:
                        return {"ok": False, "code": "verification_failed"}
                    return {"ok": True, "action": action, "notesSettings": self.mcp_notes_settings(peer_id, expected),
                        "localVerified": True, "persisted": True, "deliveryConfirmed": False}
            elif action == "settings":
                if type(request.get("enabled")) is not bool:
                    return {"ok": False, "code": "invalid_selection"}
                self.set_enabled(request["enabled"], expected_revision=request["expectedRevision"])
                persisted = self.store.settings()["enabled"] is request["enabled"]
                verified = persisted and self.enabled is request["enabled"] and bool(self.server) is request["enabled"]
                if not request["enabled"]:
                    with self.lock:
                        workers = list(self._workers) + [self.thread, self.bluetooth_thread, self.audio_thread]
                        verified = verified and not self.connections and not any(worker is not None and worker.is_alive() for worker in workers)
            elif action == "pairing_begin":
                with self.lock:
                    if request["expectedRevision"] != self.mcp_status(include_bluetooth=False)["revision"] or not self.enabled or not self.server:
                        return {"ok": False, "code": "conflict"}
                self.open_pairing(expected_revision=request["expectedRevision"])
                verified = self.mcp_status(include_bluetooth=False)["pairing_open"]
            elif action in ("pairing_confirm", "pairing_cancel"):
                accept = request.get("accept") if action == "pairing_confirm" else False
                if type(accept) is not bool:
                    return {"ok": False, "code": "invalid_selection"}
                with self.lock:
                    if request["expectedRevision"] != self.mcp_status(include_bluetooth=False)["revision"] or self.pairings.get(request.get("attemptId")) is not context:
                        return {"ok": False, "code": "conflict"}
                    if action == "pairing_cancel":
                        self.cancel_pairing()
                    else:
                        self.confirm_pairing(request["attemptId"], accept)
                    verified = context.get("decision") is accept and context["event"].is_set()
            elif action == "remove":
                self.remove(peer_id, expected_fingerprint=expected, expected_revision=request["expectedRevision"])
                persisted = not any(peer.get("device_id") == peer_id for peer in self.store._load_peers())
                verified = persisted and self.store.peer(peer_id) is None
            elif action == "grant":
                if type(request.get("enabled")) is not bool or request.get("name") not in self.mcp_editable_grants():
                    return {"ok": False, "code": "unsupported_feature"}
                self.set_grant(peer_id, request["name"], request["enabled"], expected_fingerprint=expected, expected_revision=request["expectedRevision"])
                stored = next((peer for peer in self.store._load_peers() if peer.get("device_id") == peer_id), {})
                persisted = bool(stored) and fingerprint(unb64(stored["static_public"], 32)).lower() == expected.lower() and stored.get("local_grants", {}).get("grants", {}).get(request["name"]) is request["enabled"]
                verified = persisted
            elif action == "bluetooth":
                if type(request.get("enabled")) is not bool or not isinstance(request.get("address", ""), str):
                    return {"ok": False, "code": "invalid_selection"}
                if request["enabled"] and not self.bluetooth_backend.availability()[0]:
                    return {"ok": False, "code": "unsupported_feature"}
                self.set_bluetooth(peer_id, request["enabled"], request.get("address") or "", expected_fingerprint=expected, expected_revision=request["expectedRevision"])
                stored = next((peer for peer in self.store._load_peers() if peer.get("device_id") == peer_id), {})
                bluetooth = stored.get("bluetooth", {})
                persisted = bool(stored) and fingerprint(unb64(stored["static_public"], 32)).lower() == expected.lower() and bluetooth.get("enabled") is request["enabled"] and bluetooth.get("address", "") == ((request.get("address") or "").strip().upper() if request["enabled"] else "")
                verified = persisted
            else:
                return {"ok": False, "code": "unsupported_feature"}
            if capture["failed"] or not verified:
                return {"ok": False, "code": "verification_failed"}
            return {"ok": True, "status": self.mcp_status(), "action": action, "localVerified": True, "persisted": persisted, "deliveryConfirmed": False}
        except NotImplementedError:
            return {"ok": False, "code": "unsupported_feature"}
        except ValueError as error:
            return {"ok": False, "code": "conflict" if str(error) == "phone_control_conflict" else "native_operation_failed"}
        except PermissionError as error:
            return {"ok": False, "code": "unsupported_feature" if str(error) == "shared_settings_required" else "conflict"}
        except Exception:
            return {"ok": False, "code": "native_operation_failed"}
        finally:
            self._mcp_worker.capture = previous
            self._mcp_operations.release()

    @staticmethod
    def mcp_editable_grants():
        return {"selected_notifications_readonly", "incoming_call_state", "incoming_call_number", "answer_call", "end_call",
                "personal_notes_sync", "personal_tasks_sync", "personal_deletions_sync"}

    def mcp_notes_settings(self, peer_id, expected_fingerprint):
        """Read consent/settings only, never initialize, replay or publish GUI content."""
        with self.lock:
            peer = self._mcp_require_peer(peer_id, expected_fingerprint)
            if self.store.sole_peer(peer_id) is None:
                raise ValueError("phone_control_conflict")
            personal = peer.get("personal_sync", {})
            shared = self.shared_settings_status(peer_id)
            control = {"phone_revision": self.mcp_status(include_bluetooth=False)["revision"],
                "personal": {key: personal.get(key) is True for key in ("own_device", "remote_own_device", "auto_wifi")}, "note": peer.get("note_sync", {}),
                "custom": peer.get("custom_sync", {}), "time": self.store.time_settings(peer_id, allow_failed=True),
                "shared": self.store.shared_settings(peer_id, peer["static_public"])}
            revision = hmac.new(self._mcp_revision_key, canonical(control), hashlib.sha256).hexdigest()
            return {"revision": revision, "peer_id": peer_id,
                "fingerprint": fingerprint(unb64(peer["static_public"], 32)),
                "own_device": personal.get("own_device") is True,
                "remote_own_device": personal.get("remote_own_device") is True,
                "auto_wifi": personal.get("auto_wifi") is True,
                "skip_deletions": peer.get("local_grants", {}).get("grants", {}).get("personal_deletions_sync") is not True,
                "note_direction": {"supported": self._note_supported(peer),
                    "local_mode": peer.get("note_sync", {}).get("local", {}).get("mode")},
                "policies": {"custom": {"supported": self._custom_supported(peer), "local_enabled": peer.get("custom_sync", {}).get("local", {}).get("enabled")},
                    "time": {"supported": self._time_supported(peer), "local_enabled": control["time"].get("local", {}).get("enabled")}},
                "shared": shared, "shared_runtime": self.shared_settings_runtime(peer_id)}

    def _mcp_bluetooth_status(self):
        available, reason = self.bluetooth_backend.availability()
        devices = self.bluetooth_backend.paired_devices() if available else []
        public = []
        for item in devices:
            address = str(item.get("address") or "").strip().upper()
            if BLUETOOTH_ADDRESS.fullmatch(address):
                public.append({"address": address, "name": str(item.get("name") or "")[:256]})
        return {"available": bool(available), "reason": reason if isinstance(reason, str) and re.fullmatch(r"[a-z0-9_]{1,80}", reason) else "unavailable",
                "paired_devices_supported": True, "devices": public}

    def mcp_status(self, include_bluetooth=True):
        """Public native control snapshot; never replay book content or emit GUI events."""
        bluetooth_status = self._mcp_bluetooth_status() if include_bluetooth else None
        def grants(value):
            values = value.get("grants", {}) if isinstance(value, dict) else {}
            return {key: enabled for key, enabled in values.items()
                    if isinstance(key, str) and len(key) <= 80 and type(enabled) is bool}
        def capabilities(value):
            values = value.get("items", {}) if isinstance(value, dict) else {}
            return {key: {"available": item.get("available") is True,
                          "versions": [version for version in item.get("versions", [])
                                       if type(version) is int and 0 <= version <= 1000][:32]}
                    for key, item in values.items() if isinstance(key, str) and len(key) <= 80 and isinstance(item, dict)}
        with self.lock:
            peers, controls = [], []
            for peer in sorted(self.store.peers, key=lambda item: item["device_id"]):
                peer_id = peer["device_id"]
                bluetooth = peer.get("bluetooth", {})
                local = grants(peer.get("local_grants", {}))
                public = {"id": peer_id, "name": str(peer.get("display_name") or ""),
                    "fingerprint": fingerprint(unb64(peer["static_public"], 32)), "state": str(peer.get("state") or ""),
                    "online": peer_id in self.connections, "transport": self.connection_transports.get(peer_id) or "offline",
                    "bluetooth_enabled": bluetooth.get("enabled") is True, "bluetooth_address": str(bluetooth.get("address") or ""),
                    "local_grants": local, "remote_grants": grants(peer.get("grants", {})), "remote_capabilities": capabilities(peer.get("capabilities", {}))}
                peers.append(public)
                controls.append({"id": peer_id, "key": peer["static_public"], "state": public["state"], "bluetooth": bluetooth,
                                 "local_grants": peer.get("local_grants", {}), "remote_grants": peer.get("grants", {}), "remote_capabilities": peer.get("capabilities", {})})
            pending = [dict(context["public"], decision_pending=context.get("decision") is None)
                       for _attempt, context in sorted(self.pairings.items()) if isinstance(context.get("public"), dict) and context.get("mcp_deadline", float("inf")) > time.monotonic()]
            pairing = bool(self.pairing_token and time.monotonic() < self.pairing_until)
            control = {"id": self.store.identity["device_id"], "key": self.store.identity["static_public"],
                "enabled": self.enabled, "stored_enabled": self.store.settings()["enabled"], "peers": controls,
                "pairing": pairing, "pairing_token": b64(self.pairing_token) if self.pairing_token else "", "pending": pending}
            revision = hmac.new(self._mcp_revision_key, canonical(control), hashlib.sha256).hexdigest()
            return {"revision": revision, "available": True, "enabled": self.enabled, "listening": bool(self.server),
                "id": self.store.identity["device_id"], "name": self.store.identity["display_name"],
                "fingerprint": fingerprint(unb64(self.store.identity["static_public"], 32)), "port": PORT,
                "pairing_open": pairing, "pending_pairings": pending, "binding_conflict": self.store.binding_conflict(), "error_present": bool(self.connection_errors),
                "capabilities": capabilities(desktop_capabilities()), "editable_grants": sorted(self.mcp_editable_grants()), "peers": peers,
                **({"bluetooth": bluetooth_status} if include_bluetooth else {})}

    def set_enabled(self, enabled, expected_revision=None):
        with self.lock:
            if expected_revision is not None and expected_revision != self.mcp_status(include_bluetooth=False)["revision"]:
                raise ValueError("phone_control_conflict")
            self.enabled = bool(enabled)
            self.store.save_settings(self.enabled)
        if self.enabled:
            self.start()
        else:
            self.stop()
        self.callback("status", self.report())

    @staticmethod
    def _call_audio_address(peer):
        return peer.get("call_audio", {}).get("address", peer.get("bluetooth", {}).get("address", ""))

    def _audio_data_connection_in_use(self, address):
        with self.lock:
            return any(self.connection_transports.get(peer.get("device_id")) == "bluetooth"
                and peer.get("bluetooth", {}).get("address") == address for peer in self.store.peers)

    def set_call_audio(self, peer_id, prefer_pc, address=None, echo_cancel=None):
        if not isinstance(prefer_pc, bool):
            raise ValueError("Invalid call audio preference")
        if echo_cancel is not None and not isinstance(echo_cancel, bool):
            raise ValueError("Invalid echo cancellation preference")
        with self.lock:
            peer = self.store.sole_peer(peer_id)
            if not peer or peer.get("state") != "paired":
                raise RuntimeError("Das Telefon ist nicht gekoppelt.")
            identity = peer["static_public"]
        if address is not None:
            if not isinstance(address, str):
                raise ValueError("Invalid call audio address")
            address = address.strip().upper()
            # Validate outside the service lock: audio cancellation takes the
            # audio lock before consulting the current phone context.
            self.call_audio.validate_binding(address)
        with self.lock:
            peer = self.store.sole_peer(peer_id)
            if not peer or peer.get("state") != "paired" or peer["static_public"] != identity:
                raise RuntimeError("Das Telefon ist nicht gekoppelt.")
            # A routing preference never grants call monitoring, answering or hanging up.
            previous = peer.get("call_audio")
            settings = dict(previous or {}, prefer_pc=prefer_pc)
            if address is not None:
                settings["address"] = address
            if echo_cancel is not None:
                settings["echo_cancel"] = echo_cancel
            peer["call_audio"] = settings
            try:
                self.store.save_peers()
            except Exception:
                if previous is None:
                    peer.pop("call_audio", None)
                else:
                    peer["call_audio"] = previous
                raise
            self.audio_capability_at = 0
        if not prefer_pc:
            self.call_audio.restore()

    def call_audio_status(self):
        with self.lock:
            peers = [peer for peer in self.store.peers if peer.get("state") == "paired"]
            address = (self._call_audio_address(peers[0]) if len(peers) == 1
                       and peers[0].get("personal_sync", {}).get("own_device") else "")
            capability = (self.audio_capability if address == self.audio_capability_address else
                          self.call_audio.snapshot("unavailable", "not_probed"))
            route = dict(self.call_audio.state)
            if route.get("active"):
                context = self._call_audio_context()
                if not context or context != self.call_audio.active_context:
                    route = self.call_audio.snapshot("inactive", "call_changed")
            return dict(capability, route=route, authorization=self._call_audio_context(diagnostics=True))

    def _call_audio_context(self, diagnostics=False):
        with self.lock:
            peers = [peer for peer in self.store.peers if peer.get("state") == "paired"]
            peer = peers[0] if len(peers) == 1 else {}
            peer_id = peer.get("device_id", "")
            call = self.incoming_calls.get(peer_id, {})
            observation = self.audio_observations.get(peer_id)
            local, remote = peer.get("local_grants", {}), peer.get("grants", {})
            capability = peer.get("capabilities", {}).get("items", {}).get("incoming_call_state", {})
            address = self._call_audio_address(peer)
            checks = dict(service_ready=bool(self.enabled and not self.stop_event.is_set() and self.server),
                single_phone=len(peers) == 1 and not self.store.binding_conflict(),
                own_phone=bool(peer.get("personal_sync", {}).get("own_device")),
                pc_preferred=peer.get("call_audio", {}).get("prefer_pc") is True,
                local_grant=bool(local.get("grants", {}).get("incoming_call_state")),
                remote_grant=bool(remote.get("grants", {}).get("incoming_call_state")),
                call_capability=bool(capability.get("available") and 2 in capability.get("versions", [])),
                offhook=call.get("state") == "offhook", offhook_timestamp=bool(call.get("offhook_ms")),
                fresh_observation=bool(observation),
                current_call=bool(observation and observation[:2] == (call.get("call_ref"), call.get("revision"))),
                current_session=bool(observation and observation[2] is self.connections.get(peer_id)),
                current_grants=bool(observation and observation[3:] == (local.get("revision"), remote.get("revision"))),
                bluetooth_bound=bool(BLUETOOTH_ADDRESS.fullmatch(address)))
            if diagnostics:
                return checks  # Booleans only: no numbers, keys, call references or timestamps.
            if not all(checks.values()):
                return None
            return dict(device_id=peer_id, identity=peer["static_public"], session=id(observation[2]),
                        call_ref=call["call_ref"], revision=call["revision"], address=address,
                        echo_cancel=peer.get("call_audio", {}).get("echo_cancel") is True,
                        consent=(local.get("revision"), remote.get("revision"), self._generation))

    def _call_audio_loop(self):
        try:
            while not self.stop_event.is_set():
                previous = self.call_audio_status()
                self.call_audio.update(self._call_audio_context)
                with self.lock:
                    peers = [peer for peer in self.store.peers if peer.get("state") == "paired"]
                    address = (self._call_audio_address(peers[0]) if len(peers) == 1
                               and peers[0].get("personal_sync", {}).get("own_device") else "")
                if self.call_audio.state.get("active"):
                    self.audio_capability = self.call_audio.snapshot("available", "ready")
                    self.audio_capability_address = address
                elif (not self.call_audio.modules_pending and not self.call_audio.profile_hold
                       and not getattr(self.call_audio, "connection_hold", None)
                       and not getattr(self.call_audio, "power_hold", None)
                       and not getattr(getattr(self.call_audio, "echo", None), "pending", False)
                      and (time.monotonic() >= self.audio_capability_at or address != self.audio_capability_address)):
                    self.audio_capability = self.call_audio.probe(address)
                    self.audio_capability_address = address
                    self.audio_capability_at = time.monotonic() + 10
                if previous != self.call_audio_status():
                    self.callback("call_audio", self.call_audio_status())
                self.stop_event.wait(.5)
        finally:
            self.call_audio.restore()

    def start(self):
        with self._lifecycle_lock:
            return self._start_owned()

    def _start_owned(self):
        if not self.enabled or self.server:
            return bool(self.server)
        with self.lock:
            if any(worker.is_alive() for worker in self._workers) or any(
                    worker is not None and worker.is_alive()
                    for worker in (self.thread, self.bluetooth_thread, self.audio_thread)):
                return False
            self._generation += 1
            self.stop_event = threading.Event()
        server = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            server.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        except OSError:
            pass
        try:
            server.bind(("::", PORT))
            server.listen(8)
            server.settimeout(0.5)
        except OSError:
            server.close()
            return False
        self.server = server
        self.thread = threading.Thread(target=self._accept, daemon=True)
        self.thread.start()
        self.audio_thread = threading.Thread(target=self._call_audio_loop, name="magnolie-call-audio", daemon=True)
        self.audio_thread.start()
        self._ensure_pairing_available()
        self._publish()
        if not self.bluetooth_thread or not self.bluetooth_thread.is_alive():
            self.bluetooth_thread = threading.Thread(target=self._bluetooth_loop, daemon=True)
            self.bluetooth_thread.start()
        return True

    def stop(self):
        with self._lifecycle_lock:
            return self._stop_owned()

    def _stop_owned(self):
        self._signal_native_webcam_retire()
        self._signal_native_screen_retire()
        self.stop_event.set()
        with self.lock:
            listener, self.server = self.server, None
            sockets = list(self._sockets) + [channel.sock for channel in self.connections.values()]
        for sock in sockets + ([listener] if listener is not None else []):
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()
        setup = getattr(self, "setup_pairing", None)
        if setup:
            self.end_setup_pairing(b64(setup["token"]))
            self.setup_pairing = None
        self.cancel_pairing()
        self._unpublish()
        deadline = time.monotonic() + 15
        with self.lock:
            workers = list(self._workers) + [self.thread, self.bluetooth_thread, self.audio_thread]
        for worker in workers:
            if worker is not None and worker is not threading.current_thread():
                worker.join(max(0, deadline - time.monotonic()))
        with self.lock:
            drained = not any(worker is not None and worker.is_alive() for worker in workers)
        if drained:
            drained = self.call_audio.restore()
        with self.lock:
            if drained:
                self.connections.clear()
                self.connection_transports.clear()
                self.audio_observations.clear()
            return drained

    def _start_handler(self, sock, ip, transport):
        with self.lock:
            if self.stop_event.is_set():
                sock.close()
                return False
            worker = threading.Thread(target=self._handle,
                args=(sock, ip, transport, self._generation), daemon=True)
            self._workers.add(worker)
            self._sockets.add(sock)
            worker.start()
            return True

    def resume_connection(self):
        """Reannounce an existing trusted phone without changing any pairing token or key."""
        with self._lifecycle_lock:
            with self.lock:
                if not self.enabled or len(self.store.peers) != 1 or self.connections:
                    return False
                running = bool(self.server)
            if not self._start_owned():
                return False
            if running:
                self._publish()
        self.callback("status", self.report())
        return True

    def open_pairing(self, expected_revision=None):
        if not self.enabled:
            raise RuntimeError("Die Magnolie-Telefonverbindung ist ausgeschaltet.")
        if len(self.store.peers) > 1:
            raise RuntimeError("Only one Magnolie Notes phone can be paired. Remove the existing phone before changing devices.")
        self.start()
        with self.lock:
            if expected_revision is not None and expected_revision != self.mcp_status(include_bluetooth=False)["revision"]:
                raise ValueError("phone_control_conflict")
            setup = getattr(self, "setup_pairing", None)
            if setup:
                self.end_setup_pairing(b64(setup["token"]))
            self.setup_pairing = None
            self.pairing_token = os.urandom(16)
            self.pairing_until = float("inf")
        self._publish()
        token = b64(self.pairing_token)
        self.callback("pairing_open", {"token": token, "seconds": PAIRING_SECONDS,
                      "port": PORT, "display_name": self.store.identity["display_name"]})
        return token

    def open_setup_pairing(self, target, address, transport="wifi"):
        import ipaddress
        if not valid_uuid(target) or target == self.store.identity["device_id"] or transport not in ("wifi", "bluetooth"):
            raise ValueError("invalid setup target")
        if transport == "bluetooth":
            if not BLUETOOTH_ADDRESS.fullmatch(address):
                raise ValueError("invalid setup target")
            address = "bluetooth:" + address
        elif ipaddress.ip_address(address).version != 4:
            raise ValueError("invalid setup target")
        with self.lock:
            if self.store.peers or self.pairing_attempt_active:
                raise ValueError("phone binding already exists or pairing is active")
            token = os.urandom(16)
            self.pairing_token = token
            self.pairing_until = time.monotonic() + 120
            self.setup_pairing = {"target": target, "address": address, "token": token, "socket": None}
            timer = threading.Timer(120, self.end_setup_pairing, args=(b64(token),))
            timer.daemon = True
            self.setup_pairing["timer"] = timer
            timer.start()
        if transport == "wifi":
            self._publish()
        return {"device_id": self.store.identity["device_id"], "name": self.store.identity["display_name"], "token": b64(token)}

    def end_setup_pairing(self, token):
        sock = None
        with self.lock:
            setup = getattr(self, "setup_pairing", None)
            if setup and b64(setup["token"]) == token:
                self.pairing_until = 0
                setup["timer"].cancel()
                sock = setup["socket"]
                for context in list(self.pairings.values()):
                    context["decision"] = False
                    context["event"].set()
        if sock:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        if not setup or not setup["address"].startswith("bluetooth:"):
            self._publish()

    def cancel_pairing(self):
        self.pairing_token = None
        self.pairing_until = 0
        for context in list(self.pairings.values()):
            context["decision"] = False
            context["event"].set()
        self.pairings.clear()
        if self.enabled and self.server:
            self._ensure_pairing_available()
            self._publish()

    def confirm_pairing(self, attempt_id, accepted):
        context = self.pairings.get(attempt_id)
        if context:
            context["decision"] = bool(accepted)
            context["event"].set()
            if not accepted and context.get("socket"):
                try:
                    context["socket"].shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def remove(self, peer_id, expected_fingerprint=None, expected_revision=None):
        if expected_fingerprint is not None:
            with self.lock:
                if expected_revision is not None and expected_revision != self.mcp_status(include_bluetooth=False)["revision"]:
                    raise ValueError("phone_control_conflict")
                self._mcp_require_peer(peer_id, expected_fingerprint, require_paired=False)
                return self.remove(peer_id)
        with self.lock:
            self._purge_identifiers(peer_id)
        channel = self.connections.pop(peer_id, None)
        if channel:
            self._signal_native_webcam_retire(channel)
            self._signal_native_screen_retire(channel)
            try:
                channel.send({"type": "close", "reason": "unpaired"})
            except Exception:  # noqa: S110 - Local removal must survive a failed close frame.
                pass
            try:
                channel.sock.close()
            except OSError:
                pass
        self.store.peers = [peer for peer in self.store.peers
                            if peer.get("device_id") != peer_id]
        self.store.save_peers()
        with sqlite3.connect(self.store.database_path) as db:
            db.execute("BEGIN IMMEDIATE")
            for table in ("outbox", "inbox", "dedupe", "personal_batch", "personal_domain", "time_batch",
                          "personal_attachment_chunk", "personal_attachment_transfer"):
                db.execute("DELETE FROM %s WHERE peer_id=?" % table, (peer_id,))
            db.execute("DELETE FROM command_effect WHERE peer_id=? OR peer_id=''", (peer_id,))
            db.execute("DELETE FROM meta WHERE key=?", ("device_status:" + peer_id,))
            db.execute("DELETE FROM meta WHERE key LIKE ?", ("status_request:%s:%%" % peer_id,))
            db.execute("DELETE FROM meta WHERE key LIKE ?", ("personal_run:%s:%%" % peer_id,))
            db.execute("DELETE FROM meta WHERE key LIKE ?", ("personal_applied:%s:%%" % peer_id,))
            db.execute("DELETE FROM meta WHERE key LIKE ?", ("personal_report:%s:%%" % peer_id,))
            db.execute("DELETE FROM meta WHERE key LIKE ?", ("personal_local_index:%s:%%" % peer_id,))
            db.execute("DELETE FROM meta WHERE key LIKE ?", ("personal_proposal_kind:%s:%%" % peer_id,))
            db.execute("DELETE FROM meta WHERE key LIKE ?", ("shared_settings:%s:%%" % peer_id,))
            db.execute("DELETE FROM meta WHERE key LIKE ?", ("personal_scope:%s:%%" % peer_id,))
            db.execute("DELETE FROM meta WHERE key=?", ("personal_active_auto:" + peer_id,))
        self.connection_transports.pop(peer_id, None)
        self.connection_errors.pop(peer_id, None)
        self.status_requests.pop(peer_id, None)
        self._purge_identifiers(peer_id)
        self.incoming_calls.pop(peer_id, None)
        self.incoming_call_channels.pop(peer_id, None)
        self.call_context_receipts.pop(peer_id, None)
        self.wifi_missing_since.pop(peer_id, None)
        self.bluetooth_retry_at.pop(peer_id, None)
        if not self.store.peers:
            setup = getattr(self, "setup_pairing", None)
            if setup:
                setup["timer"].cancel()
                self.setup_pairing = None
        self._ensure_pairing_available()
        self._publish()
        self.callback("status", self.report())

    def _ensure_pairing_available(self):
        if self.enabled and self.server and len(self.store.peers) <= 1 and not self.pairing_token:
            self.pairing_token = os.urandom(16)
            self.pairing_until = float("inf")

    def set_bluetooth(self, peer_id, enabled, address="", expected_fingerprint=None, expected_revision=None):
        if expected_fingerprint is not None:
            with self.lock:
                if expected_revision is not None and expected_revision != self.mcp_status(include_bluetooth=False)["revision"]:
                    raise ValueError("phone_control_conflict")
                self._mcp_require_peer(peer_id, expected_fingerprint)
                return self.set_bluetooth(peer_id, enabled, address)
        normalized = str(address or "").strip().upper()
        if enabled:
            available, reason = self.bluetooth_backend.availability()
            if not available:
                raise RuntimeError("Bluetooth-Daten sind nicht verfügbar (%s)." % reason)
            if not BLUETOOTH_ADDRESS.fullmatch(normalized):
                raise RuntimeError("Die Bluetooth-Adresse ist ungültig.")
            if not self.bluetooth_backend.paired(normalized):
                raise RuntimeError("Das Telefon muss zuerst in BlueZ systemgekoppelt sein.")
        self.store.set_bluetooth(peer_id, bool(enabled), normalized)
        if not enabled and self.connection_transports.get(peer_id) == "bluetooth":
            self._close_connection(peer_id, "normal")
        self.wifi_missing_since[peer_id] = time.monotonic()
        self.bluetooth_retry_at.pop(peer_id, None)
        self.callback("status", self.report())

    def _contact_peer(self, peer_id, channel=None):
        peer = self.store.sole_peer(peer_id)
        current_channel = self.connections.get(peer_id)
        if (not self.enabled or not self.contact_access_available() or not peer or peer.get("state") != "paired" or
                not current_channel or channel is not None and current_channel is not channel):
            return None
        personal = peer.get("personal_sync", {})
        capability = peer.get("capabilities", {}).get("items", {}).get("device_status", {})
        if (personal.get("own_device") is not True or personal.get("remote_own_device") is not True or
                capability.get("available") is not True or phone_contacts.VERSION not in capability.get("versions", []) or
                peer.get("grants", {}).get("grants", {}).get("device_status") is not True or
                peer.get("local_grants", desktop_grants()).get("grants", {}).get("device_status") is not True):
            return None
        controls = self._note_controls_for(current_channel)
        if (controls.get("capabilities.update") != peer.get("capabilities") or controls.get("grants.update") != peer.get("grants") or
                controls.get("personal_sync.settings") != {"format": 1, "own_device": True}):
            return None
        return peer

    def contacts_available(self, peer_id):
        with self.lock:
            return self._contact_peer(peer_id) is not None

    def contact_source_current(self, peer_id, fingerprint):
        with self.lock:
            current = self._contact_peer(peer_id)
            return bool(current and hashlib.sha256(unb64(current["static_public"], 32)).hexdigest() == fingerprint)

    def contact_groups_available(self, peer_id):
        with self.lock:
            peer = self._contact_peer(peer_id)
            return bool(peer and phone_contacts.GROUP_WRITE_VERSION in peer["capabilities"]["items"]["device_status"]["versions"])

    def contact_groups(self, peer_id, fingerprint, request):
        if not isinstance(request, dict) or request.get("version") not in (phone_contacts.GROUP_WRITE_VERSION, phone_contacts.GROUP_PROBE_VERSION):
            raise ValueError("invalid_contact_group_version")
        return self._contact_mutation(peer_id, fingerprint, request)

    def contact_values_available(self, peer_id):
        with self.lock:
            peer = self._contact_peer(peer_id)
            return bool(peer and phone_contacts.VALUE_WRITE_VERSION in peer["capabilities"]["items"]["device_status"]["versions"])

    def contact_values(self, peer_id, fingerprint, request):
        phone_contacts.validate_value_request_shape(request)
        return self._contact_mutation(peer_id, fingerprint, request)

    def contact_group_titles_available(self, peer_id):
        with self.lock:
            peer = self._contact_peer(peer_id)
            return bool(self.contact_group_title_writes_enabled and peer and self.connection_transports.get(peer_id) == "wifi" and
                        phone_contacts.GROUP_TITLE_VERSION in peer["capabilities"]["items"]["device_status"]["versions"])

    def contact_group_title(self, peer_id, fingerprint, request):
        phone_contacts.validate_group_title_request_shape(request)
        return self._contact_mutation(peer_id, fingerprint, request)

    def _contact_mutation(self, peer_id, fingerprint, request):
        values = isinstance(request, dict) and request.get("version") == phone_contacts.VALUE_WRITE_VERSION
        title = isinstance(request, dict) and request.get("version") == phone_contacts.GROUP_TITLE_VERSION
        probe = isinstance(request, dict) and request.get("version") == phone_contacts.GROUP_PROBE_VERSION
        (phone_contacts.validate_group_title_request_shape if title else phone_contacts.validate_value_request_shape if values else phone_contacts.validate_group_probe_request if probe else phone_contacts.validate_group_request)(request)
        request = json.loads(json.dumps(request))
        available = self.contact_group_titles_available if title else self.contact_values_available if values else self.contact_groups_available
        with self.lock:
            peer = self._contact_peer(peer_id)
            if (not peer or not available(peer_id) or
                    probe and (phone_contacts.GROUP_PROBE_VERSION not in peer["capabilities"]["items"]["device_status"]["versions"] or
                               self.connection_transports.get(peer_id) != "wifi") or
                    hashlib.sha256(unb64(peer["static_public"], 32)).hexdigest() != fingerprint):
                raise PermissionError("contact_groups_not_granted")
            channel = self.connections[peer_id]
            key = peer["static_public"]
            controls = (peer["capabilities"]["revision"], peer["grants"]["revision"])
            self.contact_group_preparations = {token: value for token, value in self.contact_group_preparations.items()
                if value["deadline"] > time.monotonic() and self.connections.get(value["peer"]) is value["channel"]}
            prepared = None
            if request["action"] == "apply":
                prepared = self.contact_group_preparations.get(request["token"])
                if (not prepared or (prepared["peer"], prepared["key"], prepared["channel"], prepared["uid"]) !=
                        (peer_id, key, channel, request["uid"]) or prepared["version"] != request["version"] or
                        prepared["controls"] != controls or values and set(prepared["fields"]) != set(request["fields"]) or
                        title and any(request[field] != prepared["report"][field] for field in ("old_title", "new_title"))):
                    raise PermissionError("contact_groups_stale")
                self.contact_group_preparations.pop(request["token"], None)
            elif request["action"] == "prepare" and not probe and len(self.contact_group_preparations) + sum(1 for pending in self.contact_requests.values()
                    if pending["request"].get("version") in (phone_contacts.GROUP_WRITE_VERSION, phone_contacts.VALUE_WRITE_VERSION, phone_contacts.GROUP_TITLE_VERSION) and pending["request"].get("action") == "prepare") >= 8:
                raise RuntimeError("contact_groups_busy")
            if len(self.contact_requests) >= 8 or request["request_id"] in self.contact_requests:
                raise RuntimeError("contact_groups_busy")
            entry = {"peer": peer_id, "key": key, "channel": channel, "request": request,
                "deadline": time.monotonic() + 8, "event": threading.Event(), "result": None,
                "message_id": str(uuid.uuid4()), "error": None, "group_prepared": prepared, "controls": controls}
            self.contact_requests[request["request_id"]] = entry
        try:
            with self.lock:
                current = self._contact_peer(peer_id, channel)
                if (not current or current["static_public"] != key or not available(peer_id) or
                        (current["capabilities"]["revision"], current["grants"]["revision"]) != controls):
                    raise PermissionError("contact_groups_not_granted")
                created = now_ms()
                channel.send({"type": "message", "v": 1, "message_id": entry["message_id"], "kind": "device_status.request",
                    "created_ms": created, "expires_ms": created + 8000, "body": request})
            if not entry["event"].wait(max(0, entry["deadline"] - time.monotonic())):
                raise TimeoutError("contact_groups_timeout")
            if entry["error"]:
                raise RuntimeError("contact_groups_" + entry["error"])
            with self.lock:
                current = self._contact_peer(peer_id, channel)
                if (not current or current["static_public"] != key or not available(peer_id) or
                        (current["capabilities"]["revision"], current["grants"]["revision"]) != controls):
                    raise PermissionError("contact_groups_not_granted")
                result = json.loads(json.dumps(entry["result"]))
                if request["action"] == "prepare":
                    self.contact_group_preparations[result["token"]] = {"peer": peer_id, "key": key, "channel": channel,
                        "uid": request["uid"], "account": result["account"], "deadline": entry["deadline"] + 17,
                         "version": request["version"], "fields": phone_contacts.value_field_names(request) if values else [], "controls": controls,
                         **({"report": json.loads(json.dumps(result))} if title else {})}
                return result
        finally:
            with self.lock:
                self.contact_requests.pop(request["request_id"], None)

    def read_own_profile(self, peer_id):
        return self.read_contacts(peer_id, own_profile=True)

    def read_contacts(self, peer_id, uids=None, own_profile=False):
        with self.lock:
            peer = self._contact_peer(peer_id)
            if not peer:
                raise PermissionError("contacts_not_granted")
            channel = self.connections[peer_id]
            public_key = peer["static_public"]
        if uids is not None:
            phone_contacts.validate_request({"version": 5, "request_id": str(uuid.uuid4()), "action": "cards", "offset": 0, "uids": uids})
        deadline = time.monotonic() + 8

        def read_page(action, offset, selected):
            request_id = str(uuid.uuid4())
            message_id = str(uuid.uuid4())
            version = (phone_contacts.PROFILE_DIAGNOSTIC_VERSION if own_profile and phone_contacts.PROFILE_DIAGNOSTIC_VERSION in
                       peer["capabilities"]["items"]["device_status"]["versions"] else phone_contacts.PROFILE_VERSION if own_profile else phone_contacts.VERSION)
            body = {"version": version, "request_id": request_id, "action": action, "offset": offset, "uids": selected}
            phone_contacts.validate_request(body)
            entry = {"peer": peer_id, "key": public_key, "channel": channel, "request": body,
                      "deadline": deadline, "event": threading.Event(), "result": None,
                      "message_id": message_id, "error": None}
            try:
                with self.lock:
                    current = self._contact_peer(peer_id, channel)
                    if (len(self.contact_requests) >= 8 or not current or current["static_public"] != public_key or
                            time.monotonic() >= deadline):
                        raise PermissionError("contacts_not_granted")
                    self.contact_requests[request_id] = entry
                    created = now_ms()
                    channel.send({"type": "message", "v": 1, "message_id": message_id, "kind": "device_status.request",
                        "created_ms": created, "expires_ms": created + 8000, "body": body})
                if not entry["event"].wait(max(0, deadline - time.monotonic())):
                    raise TimeoutError("contacts_read_timeout")
                if entry["error"]:
                    raise RuntimeError("contacts_read_" + entry["error"])
                return entry["result"]
            finally:
                with self.lock:
                    self.contact_requests.pop(request_id, None)

        contacts = []
        profile = None
        diagnostics = []
        if own_profile:
            with self.lock:
                current = self._contact_peer(peer_id, channel)
                if not current or not set(current["capabilities"]["items"]["device_status"]["versions"]) & {phone_contacts.PROFILE_VERSION, phone_contacts.PROFILE_DIAGNOSTIC_VERSION}:
                    raise PermissionError("own_profile_not_supported")
            result = read_page("profile", 0, [])
            profile = result["profile"]
            diagnostics = result.get("diagnostics", [])
        elif uids is not None:
            for uid in uids:
                contacts.extend(read_page("cards", 0, [uid])["contacts"])
        else:
            total = None
            seen = set()
            while total is None or len(contacts) < total:
                result = read_page("index", len(contacts), [])
                if total is not None and result["total"] != total:
                    raise ValueError("contact_index_changed")
                total = result["total"]
                for item in result["contacts"]:
                    if item["uid"] in seen:
                        raise ValueError("contact_index_changed")
                    seen.add(item["uid"]); contacts.append(item)
        with self.lock:
            current = self._contact_peer(peer_id, channel)
            if not current or current["static_public"] != public_key:
                raise PermissionError("contacts_not_granted")
        if own_profile:
            result = {"device_id": peer_id, "fingerprint": fingerprint(unb64(public_key, 32)), "profile": profile}
            if diagnostics:
                result["diagnostics"] = diagnostics
            return result
        return {"device_id": "notes:" + peer_id, "fingerprint": hashlib.sha256(unb64(public_key, 32)).hexdigest(),
            "contacts": [dict({k: v for k, v in item.items() if k != "timestamp"}, modified_ms=item["timestamp"]) for item in contacts]}

    def _receive_contacts(self, peer, channel, payload):
        error = "invalid_schema"
        try:
            probe = payload["body"].get("version") == phone_contacts.GROUP_PROBE_VERSION
            values = payload["body"].get("version") == phone_contacts.VALUE_WRITE_VERSION
            title = payload["body"].get("version") == phone_contacts.GROUP_TITLE_VERSION
            groups = probe or payload["body"].get("version") == phone_contacts.GROUP_WRITE_VERSION
            report = (phone_contacts.validate_group_title_report_shape(payload["body"]) if title else phone_contacts.validate_value_report_shape(payload["body"]) if values else phone_contacts.validate_group_probe_report(payload["body"]) if probe else
                      phone_contacts.validate_group_report(payload["body"]) if groups else phone_contacts.validate_report(payload["body"]))
            with self.lock:
                request = self.contact_requests.get(report["request_id"])
                current = self._contact_peer(peer["device_id"], channel)
                error = "not_granted"
                if (not current or current["static_public"] != peer["static_public"] or not request or
                        (request["peer"], request["key"], request["channel"]) != (peer["device_id"], peer["static_public"], channel)):
                    raise PermissionError
                if (values or groups or title) and request.get("controls") != (current["capabilities"]["revision"], current["grants"]["revision"]):
                    raise PermissionError
                error = "expired"
                if time.monotonic() >= request["deadline"] or now_ms() >= payload["expires_ms"]:
                    raise PermissionError
                error = "invalid_schema"
                expected = request["request"]
                if (payload["expires_ms"] - payload["created_ms"] > 60000 or report["version"] != expected["version"] or report["action"] != expected["action"]):
                    raise ValueError
                if title:
                    error = "not_granted"
                    if not self.contact_group_titles_available(peer["device_id"]):
                        raise PermissionError
                    error = "invalid_schema"
                    prepared = request["group_prepared"]
                    phone_contacts.validate_correlated_group_title_report(report, expected, prepared["report"] if prepared else None)
                elif values:
                    error = "not_granted"
                    if not self.contact_values_available(peer["device_id"]):
                        raise PermissionError
                    error = "invalid_schema"
                    prepared = request["group_prepared"]
                    phone_contacts.validate_correlated_value_report(report, expected, prepared["account"] if prepared else None)
                elif groups:
                    error = "not_granted"
                    if not self.contact_groups_available(peer["device_id"]) or report["uid"] != expected["uid"]:
                        raise PermissionError
                    error = "invalid_schema"
                    if report["action"] == "apply":
                        normalized = lambda values: {unicodedata.normalize("NFC", value.strip()).lower() for value in values}
                        if (report["token"] != expected["token"] or report["account"] != request["group_prepared"]["account"] or
                                normalized(report["groups"]) != normalized(expected["groups"])):
                            raise ValueError
                elif (report["offset"] != expected["offset"] or report["action"] == "cards" and
                        set(expected["uids"]) != {item["uid"] for item in report["contacts"]}):
                    raise ValueError
                request["result"] = json.loads(json.dumps(report))
                request["event"].set()
                channel.send({"type": "ack", "message_id": payload["message_id"], "status": "accepted", "error": "none"})
                return
        except ValueError:
            error = "invalid_schema"
        except PermissionError:
            pass
        channel.send({"type": "ack", "message_id": payload["message_id"], "status": "rejected", "error": error})

    def _developer_peer(self, peer_id, channel=None):
        peer = self.store.sole_peer(peer_id)
        current_channel = self.connections.get(peer_id)
        if (not self.enabled or self.stop_event.is_set() or not peer or peer.get('state') != 'paired' or not current_channel or
                channel is not None and current_channel is not channel or
                self.connection_transports.get(peer_id) != 'wifi'):
            return None
        personal = peer.get('personal_sync', {})
        capability = peer.get('capabilities', {}).get('items', {}).get('device_status', {})
        controls = self._note_controls_for(current_channel)
        if (personal.get('own_device') is not True or personal.get('remote_own_device') is not True or
                capability.get('available') is not True or 11 not in capability.get('versions', []) or
                peer.get('grants', {}).get('grants', {}).get('device_status') is not True or
                peer.get('local_grants', desktop_grants()).get('grants', {}).get('device_status') is not True or
                controls.get('capabilities.update') != peer.get('capabilities') or
                controls.get('grants.update') != peer.get('grants') or
                controls.get('personal_sync.settings') != {'format': 1, 'own_device': True}):
            return None
        return peer

    def read_developer_diagnostics(self, peer_id):
        """One bounded, ephemeral read over the currently pinned own-phone Wi-Fi session."""
        request_id = str(uuid.uuid4())
        with self.lock:
            peer = self._developer_peer(peer_id)
            channel = self.connections.get(peer_id)
            if not peer or len(self.developer_requests) >= 8:
                raise PermissionError('developer_diagnostics_unavailable')
            version = 13 if 13 in peer.get('capabilities', {}).get('items', {}).get('device_status', {}).get('versions', []) else 11
            message_id = str(uuid.uuid4())
            entry = {'peer': peer_id, 'key': peer['static_public'], 'channel': channel,
                'event': threading.Event(), 'result': None, 'deadline': time.monotonic() + 10,
                'message_id': message_id, 'error': None, 'version': version}
            self.developer_requests[request_id] = entry
            created = now_ms()
            try:
                channel.send({'type': 'message', 'v': 1, 'message_id': message_id,
                    'kind': 'device_status.request', 'created_ms': created, 'expires_ms': created + 10000,
                    'body': {'request_id': request_id, 'version': version}})
            except Exception:
                self.developer_requests.pop(request_id, None)
                raise
        try:
            if not entry['event'].wait(10):
                raise TimeoutError('developer_diagnostics_timeout_or_disabled')
            with self.lock:
                current = self._developer_peer(peer_id, channel)
                if (not current or current['static_public'] != entry['key'] or version not in current.get('capabilities', {}).get('items', {}).get('device_status', {}).get('versions', []) or
                        time.monotonic() >= entry['deadline']):
                    raise PermissionError('developer_diagnostics_source_changed')
                if entry['error']:
                    raise PermissionError('developer_diagnostics_' + entry['error'])
                result = copy.deepcopy(entry['result'])
                if version == 13 and result.get('crash_report', {}).get('available'):
                    from magnolie_crash import mask_sensitive
                    crash = result['crash_report']
                    masked = mask_sensitive(crash['text']).encode('utf-8')
                    crash['text'] = masked[:16384].decode('utf-8', 'replace')
                    crash['truncated'] = crash['truncated'] or len(masked) > 16384
                return result
        finally:
            with self.lock:
                self.developer_requests.pop(request_id, None)

    def _receive_developer_diagnostics(self, peer, channel, payload):
        error = 'invalid_schema'
        try:
            body = payload['body']
            version = body.get('version')
            if (type(version) is not int or version not in (11, 13) or
                    set(body) != ({'version', 'request_id', 'format', 'app_version', 'events'} | ({'crash_report'} if version == 13 else set())) or
                    not valid_uuid(body['request_id'], 4) or
                    type(body['format']) is not int or body['format'] != 1 or
                    not isinstance(body['app_version'], str) or not 1 <= len(body['app_version']) <= 80 or
                    not isinstance(body['events'], list) or len(body['events']) > 128 or
                    len(json.dumps(body).encode('utf-8')) > (131072 if version == 13 else 65536)):
                raise ValueError
            if version == 13:
                crash = body['crash_report']
                if (not isinstance(crash, dict) or set(crash) != {'available', 'text', 'truncated'} or
                        type(crash['available']) is not bool or type(crash['truncated']) is not bool or
                        not isinstance(crash['text'], str) or len(crash['text'].encode('utf-8')) > 16387 or
                        not crash['available'] and (crash['text'] or crash['truncated'])):
                    raise ValueError
            for event in body['events']:
                if (not isinstance(event, dict) or set(event) != {'time_ms', 'stage', 'transport', 'failure'} or
                        not valid_timestamp(event['time_ms']) or type(event['failure']) is not bool or
                        not isinstance(event['stage'], str) or
                        event['stage'] not in {'pair_begin', 'pair_confirmed', 'authenticating', 'secure_ready', 'online', 'closed', 'failed'} or
                        not isinstance(event['transport'], str) or event['transport'] not in {'wifi', 'bluetooth'}):
                    raise ValueError
            with self.lock:
                entry = self.developer_requests.get(body['request_id'])
                current = self._developer_peer(peer['device_id'], channel)
                error = 'not_granted'
                if (not entry or not current or entry.get('version', 11) != version or entry['result'] is not None or entry['error'] is not None or
                        (entry['peer'], entry['key'], entry['channel']) !=
                        (peer['device_id'], peer['static_public'], channel) or current['static_public'] != entry['key']):
                    raise PermissionError
                error = 'expired'
                if (time.monotonic() >= entry['deadline'] or now_ms() >= payload['expires_ms'] or
                        payload['expires_ms'] - payload['created_ms'] > 60000):
                    raise PermissionError
                entry['result'] = copy.deepcopy(body)
                entry['event'].set()
            channel.send({'type': 'ack', 'message_id': payload['message_id'], 'status': 'accepted', 'error': 'none'})
            return
        except ValueError:
            error = 'invalid_schema'
        except PermissionError:
            pass
        channel.send({'type': 'ack', 'message_id': payload['message_id'], 'status': 'rejected', 'error': error})

    def _mcp_status_peer(self, peer_id, channel=None, include_identifiers=False, time_zone=False):
        peer = self.store.sole_peer(peer_id)
        current = self.connections.get(peer_id)
        if (not self.enabled or self.stop_event.is_set() or not peer or peer.get("state") != "paired" or not current or
                channel is not None and current is not channel or
                self.connection_transports.get(peer_id) != "wifi" and not (time_zone and self.connection_transports.get(peer_id) == "bluetooth")):
            return None
        capability = peer.get("capabilities", {}).get("items", {}).get("device_status", {})
        controls = self._note_controls_for(current)
        if (capability.get("available") is not True or 1 not in capability.get("versions", []) or
                peer.get("grants", {}).get("grants", {}).get("device_status") is not True or
                controls.get("capabilities.update") != peer.get("capabilities") or controls.get("grants.update") != peer.get("grants")):
            return None
        if include_identifiers and (not self._identifiers_allowed(peer) or controls.get("personal_sync.settings") != {"format": 1, "own_device": True}):
            return None
        if time_zone:
            personal = peer.get("personal_sync", {})
            if (12 not in capability.get("versions", []) or personal.get("own_device") is not True or personal.get("remote_own_device") is not True or
                    peer.get("local_grants", desktop_grants()).get("grants", {}).get("device_status") is not True or
                    controls.get("personal_sync.settings") != {"format": 1, "own_device": True}):
                return None
        return peer

    def _purge_mcp_status(self):
        now = time.monotonic()
        self.mcp_status_retired = {key: deadline for key, deadline in self.mcp_status_retired.items() if deadline > now}
        for key, result in list(self.mcp_status_results.items()):
            if result["deadline"] <= now or result["expires_ms"] <= now_ms():
                self.mcp_status_results.pop(key, None)

    def read_device_status(self, peer_id, expected_fingerprint, include_identifiers=False, request_id=None, expected_revision=None, cancelled=None, time_zone=False):
        """Fresh source-bound read; never use the GUI cache, outbox or identifier consent default."""
        if type(include_identifiers) is not bool or type(time_zone) is not bool or time_zone and include_identifiers or request_id is not None and not valid_uuid(request_id, 4):
            raise ValueError("invalid_status_request")
        request_id = request_id or str(uuid.uuid4())
        with self.lock:
            self._purge_mcp_status()
            if expected_revision is not None and expected_revision != self.mcp_status(include_bluetooth=False)["revision"]:
                raise PermissionError("device_status_source_changed")
            peer = self._mcp_status_peer(peer_id, include_identifiers=include_identifiers, time_zone=time_zone)
            if not peer or fingerprint(unb64(peer["static_public"], 32)).lower() != str(expected_fingerprint).lower():
                raise PermissionError("device_status_not_granted")
            if len(self.mcp_status_requests) >= 8 or len(self.mcp_status_retired) + len(self.mcp_status_requests) >= 128 or len(self.mcp_status_results) >= 8:
                raise RuntimeError("device_status_busy")
            if request_id in self.mcp_status_requests or request_id in self.mcp_status_retired:
                raise PermissionError("device_status_request_reused")
            body = device_status_request_body(request_id, peer["capabilities"]["items"]["device_status"]["versions"],
                include_identifiers, identifier_mode=include_identifiers, time_zone=time_zone)
            entry = {"peer": peer_id, "key": peer["static_public"], "channel": self.connections[peer_id], "include": include_identifiers,
                "version": body.get("version", 1), "event": threading.Event(), "result": None, "error": None,
                "deadline": time.monotonic() + 10, "message_id": str(uuid.uuid4()), "cancelled": False}
            self.mcp_status_requests[request_id] = entry
        try:
            self.request_status(peer_id, include_identifiers, request_id, ephemeral=True)
            while not entry["event"].wait(0.05):
                if cancelled is not None and cancelled.is_set():
                    self.cancel_device_status(peer_id, expected_fingerprint, request_id)
                if time.monotonic() >= entry["deadline"]:
                    raise TimeoutError("device_status_timeout")
            with self.lock:
                if entry["cancelled"] or cancelled is not None and cancelled.is_set():
                    raise PermissionError("device_status_cancelled")
                current = self._mcp_status_peer(peer_id, entry["channel"], include_identifiers, time_zone)
                if not current or current["static_public"] != entry["key"] or time.monotonic() >= entry["deadline"]:
                    raise PermissionError("device_status_source_changed")
                if entry["error"]:
                    raise PermissionError("device_status_" + entry["error"])
                result = entry["result"]
                if not result:
                    raise ValueError("invalid_status_result")
                self.mcp_status_results[request_id] = {**entry, "report": result["report"], "received_ms": result["received_ms"],
                    "expires_ms": result["expires_ms"], "deadline": time.monotonic() + min(60000, max(0, result["expires_ms"] - now_ms())) / 1000}
                return request_id
        finally:
            with self.lock:
                self.mcp_status_requests.pop(request_id, None)
                # Cover request skew, normal report lifetime and report skew.
                self.mcp_status_retired[request_id] = max(time.monotonic(), entry["deadline"]) + 2 * CLOCK_SKEW_MS / 1000 + 300
                entry["result"] = None

    def cancel_device_status(self, peer_id, expected_fingerprint, request_id):
        with self.lock:
            self._purge_mcp_status()
            entry = self.mcp_status_requests.get(request_id) or self.mcp_status_results.get(request_id)
            if not entry or entry["peer"] != peer_id or fingerprint(unb64(entry["key"], 32)).lower() != str(expected_fingerprint).lower():
                return False
            entry["cancelled"] = True
            entry["error"] = "cancelled"
            entry["event"].set()
            self.mcp_status_results.pop(request_id, None)
            return True

    def current_mcp_device_status(self, request_id, consume=True):
        with self.lock:
            self._purge_mcp_status()
            entry = self.mcp_status_results.get(request_id)
            if not entry or entry["cancelled"]:
                raise PermissionError("device_status_expired")
            current = self._mcp_status_peer(entry["peer"], entry["channel"], entry["include"], entry["version"] == 12)
            if not current or current["static_public"] != entry["key"]:
                self.mcp_status_results.pop(request_id, None)
                raise PermissionError("device_status_source_changed")
            result = {"peer_id": entry["peer"], "fingerprint": fingerprint(unb64(entry["key"], 32)), "transport": self.connection_transports.get(entry["peer"]),
                "protocol_version": entry["version"], "received_ms": entry["received_ms"], "expires_ms": entry["expires_ms"],
                "include_identifiers": entry["include"], "report": copy.deepcopy(entry["report"]), "source_verified": True,
                "request_correlated": True, "persisted": False}
            if consume:
                self.mcp_status_results.pop(request_id, None)
            return result

    def read_own_time_zone(self):
        with self.lock:
            peer = self.store.sole_peer()
            if not peer or not self._mcp_status_peer(peer["device_id"], time_zone=True):
                return None
            peer_id, expected = peer["device_id"], fingerprint(unb64(peer["static_public"], 32))
        query = str(uuid.uuid4())
        try:
            self.read_device_status(peer_id, expected, False, query, time_zone=True)
            value = self.current_mcp_device_status(query)["report"]
            return {"zone": value["time_zone"], "captured_ms": value["captured_ms"]} if value["state"] == "available" else None
        finally:
            self.cancel_device_status(peer_id, expected, query)

    def mcp_device_status_result(self, request_id):
        try:
            return {"ok": True, "deviceStatus": self.current_mcp_device_status(request_id)}
        except PermissionError:
            return {"ok": False, "code": "source_changed"}

    def _receive_mcp_device_status(self, peer, channel, payload):
        request_id = payload.get("body", {}).get("request_id")
        if not isinstance(request_id, str):
            return False
        with self.lock:
            self._purge_mcp_status()
            entry = self.mcp_status_requests.get(request_id)
            if entry is None and request_id not in self.mcp_status_retired and payload.get("body", {}).get("version") != 12:
                return False
            error = "expired"
            try:
                report = validate_device_status(payload["body"])
                if entry is None and report.get("version") == 12:
                    raise PermissionError
                error = "not_granted"
                current = self._mcp_status_peer(peer["device_id"], channel, entry["include"] if entry else False, entry is not None and entry["version"] == 12)
                if (not entry or entry["cancelled"] or entry["result"] is not None or not current or
                        (entry["peer"], entry["key"], entry["channel"]) != (peer["device_id"], peer["static_public"], channel)):
                    raise PermissionError
                error = "expired"
                now = now_ms()
                if (time.monotonic() >= entry["deadline"] or payload["expires_ms"] <= now or
                        payload["expires_ms"] - payload["created_ms"] > (60000 if entry["include"] else 300000)):
                    raise PermissionError
                version = report.get("version", 3 if "app_version" in report else 2 if "sdk_int" in report else 1)
                error = "invalid_schema"
                if version != entry["version"] or not entry["include"] and "identifiers" in report:
                    raise PermissionError
                entry["result"] = {"report": copy.deepcopy(report), "received_ms": now, "expires_ms": min(payload["expires_ms"], now + 60000)}
                entry["event"].set()
                channel.send({"type": "ack", "message_id": payload["message_id"], "status": "accepted", "error": "none"})
                return True
            except ValueError:
                error = "invalid_schema"
            except PermissionError:
                pass
            if (entry and not entry["cancelled"] and entry["result"] is None and
                    (entry["peer"], entry["key"], entry["channel"]) == (peer["device_id"], peer["static_public"], channel)):
                entry["error"] = error
                entry["event"].set()
            channel.send({"type": "ack", "message_id": payload["message_id"], "status": "rejected", "error": error})
            return True

    def request_status(self, peer_id, include_identifiers=True, request_id=None, ephemeral=False):
        if type(include_identifiers) is not bool:
            raise ValueError("invalid identifier request")
        if request_id is not None and not valid_uuid(request_id, 4):
            raise ValueError("invalid identifier request")
        peer = self.store.peer(peer_id)
        if not peer or peer.get("state") != "paired":
            raise RuntimeError("Das Telefon ist nicht gekoppelt.")
        capability = (peer.get("capabilities") or {}).get("items", {}).get("device_status", {})
        versions = capability.get("versions", [])
        if (not capability.get("available") or 1 not in versions
                or not peer.get("grants", {}).get("grants", {}).get("device_status")):
            raise RuntimeError("Der Gerätestatus ist nicht freigegeben oder nicht verfügbar.")
        request_id = request_id if request_id is not None else str(uuid.uuid4())
        if ephemeral:
            with self.lock:
                entry = self.mcp_status_requests.get(request_id)
                if (not entry or entry["peer"] != peer_id or entry["key"] != peer["static_public"] or entry["cancelled"] or
                        time.monotonic() >= entry["deadline"] or not self._mcp_status_peer(peer_id, entry["channel"], include_identifiers, entry["version"] == 12)):
                    raise PermissionError("device_status_source_changed")
                body = device_status_request_body(request_id, versions, include_identifiers, identifier_mode=include_identifiers, time_zone=entry["version"] == 12)
                created = now_ms()
                ttl = max(1, min(10000, int((entry["deadline"] - time.monotonic()) * 1000)))
                entry["channel"].send({"type": "message", "v": 1, "message_id": entry["message_id"], "kind": "device_status.request",
                    "created_ms": created, "expires_ms": created + ttl, "body": body})
                return request_id
        body = {"request_id": request_id}
        with self.lock:
            channel = self.connections.get(peer_id)
            if channel and self._identifiers_allowed(peer):
                self._purge_identifiers(peer_id)
                body = device_status_request_body(request_id, versions, include_identifiers, identifier_mode=True)
                created = now_ms()
                self.identifier_requests[peer_id] = (request_id, channel, peer["static_public"], time.monotonic() + 60, include_identifiers)
                try:
                    channel.send({"type": "message", "v": 1, "message_id": str(uuid.uuid4()),
                        "kind": "device_status.request", "created_ms": created, "expires_ms": created + 60000, "body": body})
                except Exception:
                    self._purge_identifiers(peer_id)
                    raise
                return request_id
        body = device_status_request_body(request_id, versions)
        message = self.store.queue(peer_id, "device_status.request", body, 60000)
        self.store.register_status_request(peer_id, request_id, message["expires_ms"])
        self.status_requests.setdefault(peer_id, {})[request_id] = time.monotonic() + 60
        channel = self.connections.get(peer_id)
        if channel:
            self._send_message(channel, peer_id, message)
        return request_id

    def _identifiers_allowed(self, peer):
        current = self.store.sole_peer(peer["device_id"])
        personal = peer.get("personal_sync", {})
        cap = peer.get("capabilities", {}).get("items", {}).get("device_status", {})
        return (current is not None and current.get("static_public") == peer.get("static_public") and peer.get("state") == "paired"
                and personal.get("own_device") is True and personal.get("remote_own_device") is True
                and cap.get("available") is True and 4 in cap.get("versions", [])
                and peer.get("grants", {}).get("grants", {}).get("device_status") is True
                and peer.get("local_grants", desktop_grants()).get("grants", {}).get("device_status") is True)

    def _purge_identifiers(self, peer_id):
        self.identifier_requests.pop(peer_id, None)
        self.transient_identifiers.pop(peer_id, None)

    def current_identifier_event(self, payload):
        with self.lock:
            peer_id = payload.get("device_id", "")
            peer = self.store.peer(peer_id)
            current = self.transient_identifiers.get(peer_id)
            status = payload.get("status", {})
            if (not peer or not current or peer_id not in self.connections or not self._identifiers_allowed(peer)
                    or current[1] <= now_ms() or current[5] <= time.monotonic() or current[3] != peer["static_public"]
                    or current[4] is not self.connections.get(peer_id)):
                self.transient_identifiers.pop(peer_id, None)
                return dict(payload, status=without_device_identifiers(status))
            if current[1] != status.get("identifiers_expires_ms") or current[2] != status.get("request_id"):
                return dict(payload, status=without_device_identifiers(status))
            return dict(payload, status=dict(status, identifiers=current[0]))

    def _receive_identifiers(self, peer, channel, payload):
        with self.lock:
            peer_id = peer["device_id"]
            current = self.store.peer(peer_id)
            request = self.identifier_requests.get(peer_id)
            error = "not_granted"
            try:
                report = validate_device_status(payload["body"])
                if (not current or current["static_public"] != peer["static_public"] or not self._identifiers_allowed(current)
                        or not request or request[:3] != (report["request_id"], channel, peer["static_public"])
                        or self.connections.get(peer_id) is not channel):
                    raise PermissionError
                error = "expired"
                if time.monotonic() >= request[3] or now_ms() >= payload["expires_ms"]:
                    raise PermissionError
                error = "invalid_schema"
                if payload["expires_ms"] - payload["created_ms"] > 60000 or report.get("version") != 4:
                    raise PermissionError
                if not request[4] and any(field["status"] != "not_shared" for field in report["identifiers"].values()):
                    raise PermissionError
                self.identifier_requests.pop(peer_id, None)
                expiry = min(payload["expires_ms"], now_ms() + 60000)
                self.transient_identifiers[peer_id] = (report["identifiers"], expiry, report["request_id"], peer["static_public"], channel,
                    time.monotonic() + max(0, expiry - now_ms()) / 1000)
                self.store.cache_status(peer_id, report)
                self.callback("device_status", {"device_id": peer_id, "display_name": peer["display_name"],
                    "status": dict(report, identifiers_expires_ms=expiry,
                        identifiers_peer_fingerprint=fingerprint(unb64(peer["static_public"], 32)))})
                channel.send({"type": "ack", "message_id": payload["message_id"], "status": "accepted", "error": "none"})
                return
            except ValueError:
                error = "invalid_schema"
            except PermissionError:
                pass
            # An old reply must not cancel a newer pending request or accepted result.
            if (request and isinstance(payload.get("body"), dict) and
                    request[:3] == (payload["body"].get("request_id"), channel, peer["static_public"])):
                self._purge_identifiers(peer_id)
            channel.send({"type": "ack", "message_id": payload["message_id"], "status": "rejected", "error": error})

    def set_grant(self, peer_id, name, enabled, expected_fingerprint=None, expected_revision=None):
        if expected_fingerprint is not None:
            with self.lock:
                if expected_revision is not None and expected_revision != self.mcp_status(include_bluetooth=False)["revision"]:
                    raise ValueError("phone_control_conflict")
                self._mcp_require_peer(peer_id, expected_fingerprint)
                return self.set_grant(peer_id, name, enabled)
        if name not in self.mcp_editable_grants():
            raise ValueError("invalid desktop grant")
        peer = self.store.peer(peer_id)
        if not peer or peer.get("state") != "paired":
            raise RuntimeError("Das Telefon ist nicht gekoppelt.")
        grants = peer.setdefault("local_grants", desktop_grants())
        if grants["grants"][name] == bool(enabled):
            return
        with self.lock:
            self.call_action_tickets.clear()
        if name in {"personal_notes_sync", "personal_tasks_sync"} and not enabled:
            self.store.purge_personal_modules(peer_id, {
                "notes" if name == "personal_notes_sync" else "tasks"})
        if name == "personal_deletions_sync" and not enabled:
            self.store.purge_personal_deletion_wire(peer_id)
        grants["revision"] = self.store.next_revision("grants.update")
        grants["grants"][name] = bool(enabled)
        self.store.save_peers()
        if name == "personal_deletions_sync":
            self.store.remember_initial_skip_deletions(peer_id, not enabled)
        message = self.store.queue(peer_id, "grants.update", grants, DAY_MS)
        channel = self.connections.get(peer_id)
        if channel:
            self._send_message(channel, peer_id, message)
        self.callback("status", self.report())

    def _custom_supported(self, peer):
        return (4 in desktop_capabilities()["items"]["personal_tasks_sync"]["versions"]
                and peer.get("capabilities", {}).get("items", {}).get("personal_tasks_sync", {}).get("available") is True
                and 4 in peer.get("capabilities", {}).get("items", {}).get("personal_tasks_sync", {}).get("versions", []))

    def _shared_controls_ready(self, peer, channel):
        return self.personal_sync_available() and self._shared_connection_controls_ready(peer, channel)

    def _shared_connection_controls_ready(self, peer, channel):
        if (not peer or channel is None or self.connections.get(peer["device_id"]) is not channel or
                not shared_sync_contract.supported(
                    desktop_capabilities()["items"], peer.get("capabilities", {}).get("items", {}))):
            return False
        personal = peer.get("personal_sync", {})
        controls = self._note_controls_for(channel)
        return (personal.get("own_device") is True and personal.get("remote_own_device") is True and
                controls.get("capabilities.update") == peer.get("capabilities") and
                controls.get("grants.update") == peer.get("grants") and
                controls.get("personal_sync.settings") == {"format": 1, "own_device": True})

    def _shared_session(self, peer, channel):
        owner = (peer["device_id"], peer["static_public"])
        session = self.shared_sessions.setdefault(channel, {"owner": owner, "sent": None, "received": None})
        if session["owner"] != owner:
            raise PermissionError("Shared settings connection identity changed.")
        return session

    def _queue_shared_settings(self, peer_id, channel=None):
        peer = self.store.sole_peer(peer_id)
        channel = channel or self.connections.get(peer_id)
        if not self._shared_controls_ready(peer, channel):
            return
        body = self.store.shared_settings(peer_id, peer["static_public"])
        # Initialization is explicit: the eventual UI/controller supplies the current
        # whole preference state, including its separate time direction, once.
        if body is None:
            return
        self._apply_common_function_policies(peer_id, body)
        session = self._shared_session(peer, channel)
        if session["sent"] == body:
            return
        self.store.remove_kind(peer_id, shared_sync_contract.KIND)
        message = self.store.queue(peer_id, shared_sync_contract.KIND, body, DAY_MS)
        self._send_message(channel, peer_id, message)

    def resume_common_preferences(self):
        """Resume only initialized controls when the native GUI lease becomes ready."""
        with self.lock:
            peer = self.store.sole_peer()
            if peer:
                self._queue_shared_settings(peer["device_id"])

    def shared_settings_ready(self, peer_id):
        with self.lock:
            peer = self.store.sole_peer(peer_id)
            channel = self.connections.get(peer_id)
            if not self._shared_controls_ready(peer, channel):
                return False
            body = self.store.shared_settings(peer_id, peer["static_public"])
            session = self._shared_session(peer, channel)
            return body is not None and session["sent"] == body and session["received"] == body

    def _connection_automation_authority(self, peer, channel, request=None):
        peer_id, public = peer["device_id"], peer["static_public"]
        current = self.store.sole_peer(peer_id)
        transport = self.connection_transports.get(peer_id)
        sid = getattr(channel, "sid", None)
        reader_nonce = getattr(channel, "reader_nonce", None)
        if (not current or current["static_public"] != public or self.connections.get(peer_id) is not channel
                or transport not in {"wifi", "bluetooth"} or not isinstance(sid, bytes) or len(sid) != 16
                or not isinstance(reader_nonce, bytes) or len(reader_nonce) != 32
                or not personal_sync_contract.auto_connection_supported(desktop_capabilities()["items"],
                    current.get("capabilities", {}).get("items", {}))
                or not self.shared_settings_ready(peer_id)):
            raise PermissionError("Connection automation has no current negotiated reader.")
        advertised = getattr(channel, "last_capabilities", None)
        if (not advertised or advertised["revision"] != self.store.current_revision("capabilities.update")
                or not personal_sync_contract.auto_connection_supported(
                    advertised["items"], current["capabilities"]["items"])):
            raise PermissionError("Connection automation has not been advertised on this reader.")
        settings = self.store.shared_settings(peer_id, public)
        values = shared_sync_contract.effective(settings)
        local, remote = current["local_grants"], current["grants"]
        if values["auto_mode"] != "connection":
            raise PermissionError("Connection automation does not have current scope and grants.")
        if request is not None:
            needed = personal_sync_grants_needed("personal_sync.request", request)
            if ("send_item" in request or not needed or any(
                    local["grants"].get(name) is not True or remote["grants"].get(name) is not True
                    or request["format"] not in advertised["items"].get(name, {}).get("versions", [])
                    or not supports_personal_format(current, name, request["format"]) for name in needed)):
                raise PermissionError("Connection automation does not have current scope and grants.")
        return hashlib.sha256(canonical({
            "peer": peer_id, "key": public, "session": b64(sid), "reader": b64(reader_nonce), "transport": transport,
            "local_capabilities": advertised["revision"],
            "remote_capabilities": current["capabilities"]["revision"],
            "local_grants": local["revision"], "remote_grants": remote["revision"],
            "content_mode": settings["settings"]["content_mode"], "auto_mode": settings["settings"]["auto_mode"],
        })).hexdigest()

    def _connection_run_authority(self, peer, channel, run):
        if not peer or not run or run["expires_ms"] <= now_ms():
            raise PermissionError("Automatic synchronization no longer owns this run.")
        if "connection_content_start" in run:
            raise PermissionError("Full/import starts cannot authorize scoped or legacy frames.")
        authority = self._connection_automation_authority(peer, channel, run["body"])
        if run.get("connection_authority") != authority:
            raise PermissionError("Automatic synchronization reader changed.")
        return authority

    @staticmethod
    def _connection_content_initial_frame(frame, kind):
        if (set(frame) != {"type", "v", "kind", "message_id", "created_ms", "expires_ms", "body"} or
                frame["type"] != "message" or type(frame["v"]) is not int or frame["v"] != 1 or
                frame["kind"] != personal_sync_contract.CONNECTION_DATA_KIND or
                not valid_uuid(frame["message_id"], 4)):
            raise ValueError("Invalid connection content envelope.")
        wrapped = personal_sync_contract.validate_connection_data(frame["body"])
        created, expiry, now = frame["created_ms"], frame["expires_ms"], now_ms()
        if (wrapped["kind"] != kind or not valid_timestamp(created) or not valid_timestamp(expiry) or
                not created <= now < expiry or expiry - created > 3_600_000):
            raise ValueError("Invalid connection content frame or lifetime.")
        return wrapped

    def _connection_content_start_authority(self, peer, channel, frame, *, from_phone, application=None, initial_projection=None):
        """Read-only proof for a full/import start; caller holds the service lock."""
        wrapped = self._connection_content_initial_frame(frame, "personal_sync.request")
        request = wrapped["body"]
        peer_id, public = peer["device_id"], peer["static_public"]
        current = self.store.sole_peer(peer_id)
        transport = self.connection_transports.get(peer_id)
        reader_nonce = getattr(channel, "reader_nonce", None)
        if (self.stop_event.is_set() or not self._shared_controls_ready(current, channel) or
                current["static_public"] != public or transport not in {"wifi", "bluetooth"} or
                not isinstance(reader_nonce, bytes) or len(reader_nonce) != 32):
            raise PermissionError("Connection content reader is unavailable.")
        local_id = self.store.identity["device_id"]
        initiator, responder = (peer_id, local_id) if from_phone else (local_id, peer_id)
        if initiator >= responder:
            raise PermissionError("The original reader did not elect this initiator.")

        advertised = getattr(channel, "last_capabilities", None)
        remote = current["capabilities"]
        local_grants, remote_grants = current["local_grants"], current["grants"]
        if (not advertised or advertised.get("revision") != self.store.current_revision("capabilities.update") or
                getattr(channel, "last_grants", None) != local_grants):
            raise PermissionError("Current local capabilities and grants must be written on this reader.")
        modules = personal_sync_grants_needed("personal_sync.request", request)
        feature = personal_sync_contract.CONNECTION_CONTENT_VERSION
        local_items = desktop_capabilities()["items"]
        for name in modules:
            if (local_grants["grants"].get(name) is not True or remote_grants["grants"].get(name) is not True or
                    not supports_personal_format(current, name, request["format"])):
                raise PermissionError("Connection content module requires a negotiated format and bilateral grants.")
            for items in (local_items, advertised["items"], remote["items"]):
                entry = items.get(name, {})
                versions = {version for version in entry.get("versions", ()) if type(version) is int}
                required = {personal_sync_contract.AUTO_CONNECTION_VERSION, feature, request["format"]}
                if entry.get("available") is not True or not required.issubset(versions):
                    raise PermissionError("Connection content extension was not jointly advertised.")

        settings = self.store.shared_settings(peer_id, public)
        session = self.shared_sessions.get(channel)
        if not settings or not session or session["owner"] != (peer_id, public):
            raise PermissionError("No original-reader content settings.")
        values = shared_sync_contract.effective(settings)
        digest = wrapped["settings_sha256"]
        if (values["auto_mode"] != "connection" or values["content_mode"] != wrapped["content_mode"] or
                session.get("acknowledged_content_settings") != digest or
                any(not body or shared_sync_contract.connection_content_hash(body) != digest
                    for body in (settings, session["sent"], session["received"]))):
            raise PermissionError("The original reader has no matching content-register ACK and echo.")

        book = self._gui_connection_saved_book()
        if application is not None:
            if book != application.get("projection_after", application["after"]):
                raise PermissionError("The applied full/import book is no longer current.")
            book = application["before"]
        if initial_projection is not None:
            if book != initial_projection["after"]:
                raise PermissionError("The initial full/import projection book is no longer current.")
            book = initial_projection["before"]
        return hashlib.sha256(canonical({
            "peer": peer_id, "public_key": public, "reader": b64(reader_nonce), "transport": transport,
            "local_capabilities": advertised["revision"], "remote_capabilities": remote["revision"],
            "local_grants": local_grants["revision"], "remote_grants": remote_grants["revision"],
            "frame_sha256": hashlib.sha256(canonical(frame)).hexdigest(), "initiator": initiator, "saved_book": book,
        })).hexdigest()

    def _receive_connection_content_start(self, peer, channel, frame):
        with self.lock:
            authority = self._connection_content_start_authority(peer, channel, frame, from_phone=True)
            digest = hashlib.sha256(canonical(frame)).digest()
            previous = self.connection_received_starts.get(channel)
            if previous is not None and previous != digest:
                raise PermissionError("This reader already admitted a connection start.")
            if self.store.active_auto_run(peer["device_id"]) not in ("", frame["body"]["body"]["run_id"]):
                raise PermissionError("Another automatic run is active.")

            def require_current():
                self._require_current_content_start(peer, channel, frame, authority, from_phone=True)

            status = self.store.remember_connection_content_start(peer["device_id"], frame, authority, require_current)
            self.connection_received_starts[channel] = digest
            require_current()
            channel.send({"type": "ack", "message_id": frame["message_id"], "status": status, "error": "none"})
            # No data acceptance merely because a run row exists. A write
            # error leaves the exact admitted request available for an ACK retry.
            try:
                self.store.remember_connection_content_start(peer["device_id"], frame, authority, require_current, confirmed=True)
            except (PermissionError, sqlite3.Error):
                pass

    def _require_current_content_start(self, peer, channel, frame, authority, *, from_phone, application=None, initial_projection=None):
        if self._connection_content_start_authority(peer, channel, frame, from_phone=from_phone, application=application,
                                                    initial_projection=initial_projection) != authority:
            raise PermissionError("The original content start authority changed.")

    def _send_connection_content_start(self, peer, channel, frame):
        """Persist an elected start before writing it on the original reader."""
        with self.lock:
            frame = copy.deepcopy(frame)
            authority = self._connection_content_start_authority(peer, channel, frame, from_phone=False)
            pending = self.connection_content_sent_starts.get(channel)
            if (pending is not None and (pending["frame"] != frame or pending["authority"] != authority) or
                    pending is None and (channel in self.gui_connection_started or self.store.active_auto_run(peer["device_id"]))):
                raise PermissionError("This reader already owns an automatic start.")

            def require_current():
                self._require_current_content_start(peer, channel, frame, authority, from_phone=False)

            self.store.remember_connection_content_start(peer["device_id"], frame, authority, require_current, outgoing=True)
            if pending is None:
                pending = {"frame": frame, "authority": authority, "written": False, "confirmed": False}
                self.connection_content_sent_starts[channel] = pending
                self.gui_connection_started.add(channel)
            require_current()
            channel.send(frame)
            pending["written"] = True

    def _handle_connection_content_start_ack(self, peer, channel, payload):
        with self.lock:
            pending = self.connection_content_sent_starts.get(channel)
            if not pending or pending["frame"]["message_id"] != payload["message_id"]:
                return False
            if (not pending["written"] or pending["confirmed"] or payload["status"] not in {"accepted", "duplicate"}
                    or payload["error"] != "none"):
                return True
            frame, authority = pending["frame"], pending["authority"]

            def require_current():
                self._require_current_content_start(peer, channel, frame, authority, from_phone=False)

            try:
                self.store.remember_connection_content_start(peer["device_id"], frame, authority, require_current,
                                                             outgoing=True, confirmed=True)
            except (PermissionError, ValueError, sqlite3.Error):
                pass
            else:
                pending["confirmed"] = True
            return True

    def _make_gui_connection_content_start(self, peer, channel, advertised):
        peer_id = peer["device_id"]
        current = self.store.sole_peer(peer_id)
        if not self._shared_controls_ready(current, channel):
            return None
        settings = self.store.shared_settings(peer_id, peer["static_public"])
        if not settings:
            return None
        values = shared_sync_contract.effective(settings)
        mode = values["content_mode"]
        if values["auto_mode"] != "connection" or mode not in {"two_way", "phone_import"}:
            return None
        markers = {personal_sync_contract.AUTO_CONNECTION_VERSION, personal_sync_contract.CONNECTION_CONTENT_VERSION}
        sources = (desktop_capabilities()["items"], advertised["items"], current["capabilities"]["items"])
        grants = (current["local_grants"]["grants"], current["grants"]["grants"])
        modules, formats = [], {3, 14}
        for module in ("notes", "tasks"):
            capability = f"personal_{module}_sync"
            entries = [source.get(capability, {}) for source in sources]
            if not all(grant.get(capability) is True for grant in grants) or not all(
                    entry.get("available") is True for entry in entries):
                continue
            common = set.intersection(*({value for value in entry.get("versions", ()) if type(value) is int} for entry in entries))
            if markers <= common and common & {3, 14}:
                modules.append(module)
                formats &= common
        if not modules or not formats:
            return None
        now = now_ms()
        return self._connection_frame(personal_sync_contract.CONNECTION_DATA_KIND, {
            "format": 1, "content_mode": mode, "settings_sha256": shared_sync_contract.connection_content_hash(settings),
            "kind": "personal_sync.request", "body": {"format": max(formats), "run_id": str(uuid.uuid4()),
                "trigger": personal_sync_contract.AUTO_CONNECTION_TRIGGER, "modules": modules}}, now, now + 3_600_000)

    def _pump_gui_connection_content_start(self, peer, channel):
        if not self._connection_batch_receiver_ready() or self.store.identity["device_id"] >= peer["device_id"]:
            return
        with self.lock:
            pending = self.connection_content_sent_starts.get(channel)
            if pending is not None and pending["confirmed"]:
                self._offer_gui_connection_content_initial(peer, channel, pending)
                return
            if pending is None and channel in self.gui_connection_started:
                return
            now = time.monotonic()
            if now < self.connection_content_start_retries.get(channel, 0):
                return
            advertised = getattr(channel, "last_capabilities", None)
            if not advertised or not any(personal_sync_contract.CONNECTION_CONTENT_VERSION in
                    advertised.get("items", {}).get(f"personal_{module}_sync", {}).get("versions", ())
                    for module in ("notes", "tasks")):
                return  # Reserved markers are absent in the normal advertised capabilities.
            try:
                frame = pending["frame"] if pending is not None else self._make_gui_connection_content_start(peer, channel, advertised)
                if frame is not None:
                    self.connection_content_start_retries[channel] = now + 10
                    self._send_connection_content_start(peer, channel, frame)
            except (OSError, ValueError, sqlite3.Error):
                pass  # Only a committed start is retried with its exact original frame.

    def _offer_gui_connection_content_initial(self, peer, channel, pending):
        deliver = self.native_connection_content_initial_ready
        if ((deliver is None and self.native_connection_content_offer_ready is None) or
                channel in self.connection_content_gui_batches):
            return
        now = time.monotonic()
        if now < pending.get("next_offer", 0):
            return
        pending["next_offer"] = now + 10
        frame, authority = pending["frame"], pending["authority"]
        peer_id = peer["device_id"]
        request = frame["body"]["body"]
        try:
            if self.store.has_outbound_connection_batches(peer_id, authority, request["run_id"]):
                return
            claim = self._require_gui_connection_initial(peer, channel, pending)
            book = self._gui_connection_saved_book()
            offer = pending.setdefault("initial_offer", (secrets.token_hex(32), book))
            if (claim.get("initial_projection") or {"after": offer[1]})["after"] != book:
                return
        except (OSError, ValueError, sqlite3.Error):
            return
        if self.native_connection_content_offer_ready is not None:
            self.native_connection_content_offer_ready(
                "initial", peer_id, channel.reader_nonce, frame["message_id"], offer[0], frame["expires_ms"], book)
        else:
            deliver(self._gui_connection_initial_payload(peer, frame, offer[0], book))

    def _gui_connection_initial_payload(self, peer, frame, token, book):
        peer_id = peer["device_id"]
        return {"device_id": peer_id, "fingerprint": fingerprint(unb64(peer["static_public"], 32)),
                 "messageId": frame["message_id"], "token": token, "before": book["sha256"],
                 "expires_ms": frame["expires_ms"], "transport": self.connection_transports[peer_id],
                 "mode": frame["body"]["content_mode"], "request": copy.deepcopy(frame["body"]["body"])}

    def _require_gui_connection_initial(self, peer, channel, pending):
        start, authority = pending["frame"], pending["authority"]
        run = self.store._personal_run_record(peer["device_id"], start["body"]["body"]["run_id"])
        claim = (run or {}).get("connection_content_start")
        if (not claim or run["connection_authority"] != authority or not claim.get("ack_received")
                or claim["frame"] != start or "application" in claim or run.get("finished_ms")):
            raise PermissionError("The initial projection has no current Request ACK.")
        self._require_current_content_start(peer, channel, start, authority, from_phone=False,
                                            initial_projection=claim.get("initial_projection"))
        return claim

    def _connection_content_follow_on(self, peer, channel, frame, kind):
        wrapped = self._connection_content_initial_frame(frame, kind)
        run = self.store._personal_run_record(peer["device_id"], wrapped["body"]["run_id"])
        claim = (run or {}).get("connection_content_start")
        if not claim or run.get("finished_ms") and (kind != "personal_sync.report" or claim.get("report_received") != frame):
            raise PermissionError("No current full/import start for this frame.")
        started_here = "ack_received" in claim
        if not claim["ack_received" if started_here else "ack_written"]:
            raise PermissionError("The full/import start ACK is not confirmed.")
        start = claim["frame"]
        authority = run["connection_authority"]
        self._require_current_content_start(peer, channel, start, authority, from_phone=not started_here,
                                            application=claim.get("application"), initial_projection=claim.get("initial_projection"))
        if (wrapped["content_mode"] != start["body"]["content_mode"] or
                wrapped["settings_sha256"] != start["body"]["settings_sha256"]):
            raise PermissionError("The frame changed the agreed mode, format, or leg.")
        deadline = min(claim.get("batch_expires_ms", run["expires_ms"]), frame["expires_ms"])
        if deadline <= now_ms():
            raise PermissionError("The connection batch group expired.")
        return wrapped, run, started_here, authority, deadline

    def _connection_content_batch_authority(self, peer, channel, frame, *, outgoing):
        """Verify one Batch against the acknowledged start, before any storage or application."""
        wrapped, run, started_here, authority, deadline = self._connection_content_follow_on(
            peer, channel, frame, "personal_sync.batch")
        batch, request = wrapped["body"], run["body"]
        if batch["format"] != request["format"] or batch["reply"] != (outgoing != started_here):
            raise PermissionError("The batch changed the agreed mode, format, or leg.")

        modules = set(request["modules"])
        if outgoing and wrapped["content_mode"] == "phone_import":
            modules.discard("notes")
        records = batch["records"]
        if any(("tasks" if record["kind"] == "task" else "notes") not in modules for record in records):
            raise PermissionError("Record lies outside the selected modules or import direction.")
        if not records and (batch["sequence"] != 0 or not batch["last"] or batch["records_hash"] != records_hash([])):
            raise ValueError("An empty connection leg must be the final sequence-zero batch.")
        return batch, authority, deadline

    def _connection_content_outgoing_original_control(self, peer, channel, frame, kind):
        wrapped, run, started_here, authority, deadline = self._connection_content_follow_on(peer, channel, frame, kind)
        body = wrapped["body"]
        if (wrapped["content_mode"] != "two_way" or "notes" not in run["body"]["modules"]
                or body["reply"] != (not started_here)):
            raise PermissionError("Original message is outside the selected notes leg.")
        return body, authority, deadline

    def _connection_content_outgoing_original_window(self, peer, channel, frame):
        """Prepare a bounded window for a phone request without sending or acknowledging it."""
        with self.lock:
            kind = "personal_sync.attachment_request"
            body, authority, deadline = self._connection_content_outgoing_original_control(peer, channel, frame, kind)
            count = sum(end - start for want in body["wants"] for start, end in want["ranges"])
            if not 1 <= count <= 8:
                raise PermissionError("Original window must contain at most eight chunks.")
            chunks, deadline = self.store.read_outbound_connection_original_window(peer["device_id"], body, authority, deadline)
            self._connection_content_follow_on(peer, channel, frame, kind)
            if deadline <= now_ms():
                raise PermissionError("Original window expired during readback.")
            return chunks, authority, deadline

    def _receive_connection_content_original_result(self, peer, channel, frame):
        with self.lock:
            kind = "personal_sync.attachment_result"
            body, authority, deadline = self._connection_content_outgoing_original_control(peer, channel, frame, kind)
            if body["state"] != "complete" or body["error"] != "none":
                raise PermissionError("Original result did not confirm a complete file.")

            def require_current():
                if self._connection_content_outgoing_original_control(peer, channel, frame, kind)[1] != authority:
                    raise PermissionError("Original result authority changed.")

            status = self.store.finish_outbound_connection_original(peer["device_id"], frame, authority, deadline, require_current)
            require_current()
            channel.send({"type": "ack", "message_id": frame["message_id"], "status": status, "error": "none"})
            try:
                self.store.mark_outbound_connection_original_result_ack_written(peer["device_id"], frame, authority, require_current)
            except (PermissionError, ValueError, sqlite3.Error):
                pass  # The exact Result replay can recover a failed ACK witness.

    def _send_connection_content_original_window(self, peer, channel, request):
        with self.lock:
            chunks, authority, deadline = self._connection_content_outgoing_original_window(peer, channel, request)
            kind = "personal_sync.attachment_request"

            def require_current():
                if self._connection_content_follow_on(peer, channel, request, kind)[3] != authority:
                    raise PermissionError("Original window authority changed.")

            frames = [self._connection_frame(personal_sync_contract.CONNECTION_DATA_KIND,
                        dict(request["body"], kind="personal_sync.attachment_chunk", body=chunk),
                        now_ms(), deadline) for chunk in chunks]
            status, pending = self.store.stage_outbound_connection_original_window(
                peer["device_id"], request, frames, authority, deadline, require_current)
            require_current()
            channel.send({"type": "ack", "message_id": request["message_id"], "status": status,
                          "error": "temporary_failure" if status == "rejected" else "none"})
            if not pending:
                return
            sent = self.connection_content_sent_originals.setdefault(channel, {})
            for frame in pending:
                try:
                    require_current()
                except (PermissionError, ValueError):
                    break  # The request is already acknowledged. No second ACK or stale chunk.
                channel.send(frame)
                sent[frame["message_id"]] = (frame, authority)

    def _handle_connection_content_original_ack(self, peer, channel, payload, frame):
        sent = self.connection_content_sent_originals.get(channel, {})
        pending = sent.get(payload["message_id"])
        if (not pending or pending[0] != frame or payload["status"] not in {"accepted", "duplicate"}
                or payload["error"] != "none"):
            return
        _, authority = pending

        def require_current():
            kind = "personal_sync.attachment_chunk"
            if self._connection_content_follow_on(peer, channel, frame, kind)[3] != authority:
                raise PermissionError("Original chunk authority changed.")

        try:
            if self.store.acknowledge_outbound_connection_original(peer["device_id"], frame, authority, require_current):
                del sent[payload["message_id"]]
        except (PermissionError, ValueError, sqlite3.Error):
            pass

    def _receive_connection_content_batch(self, peer, channel, frame):
        with self.lock:
            batch, authority, _ = self._connection_content_batch_authority(peer, channel, frame, outgoing=False)

            def require_current():
                self._connection_content_batch_authority(peer, channel, frame, outgoing=False)

            status = self.store.stage_personal_batch(peer["device_id"], dict(frame, body=batch),
                connection_content=(frame, authority, require_current))
            if self._connection_batch_receiver_ready() and batch["last"]:
                self.connection_content_received_finals[channel] = frame
            require_current()
            channel.send({"type": "ack", "message_id": frame["message_id"], "status": status, "error": "none"})
            try:
                require_current()
                self.store.mark_connection_content_batch_ack_written(peer["device_id"], frame)
            except (PermissionError, ValueError, sqlite3.Error):
                pass  # Replay the exact batch if its ACK write could not be recorded.
            else:
                self._advance_incoming_connection_content(peer, channel)

    def _request_connection_content_originals(self, peer, channel, batch_frame):
        with self.lock:
            _, authority, deadline = self._connection_content_batch_authority(peer, channel, batch_frame, outgoing=False)

            def require_current():
                if self._connection_content_batch_authority(peer, channel, batch_frame, outgoing=False)[1] != authority:
                    raise PermissionError("Original request lost the incoming batch authority.")

            request = self.store.stage_incoming_connection_original_request(
                peer["device_id"], batch_frame, authority, deadline, require_current)
            if request is None:
                return False
            require_current()
            channel.send(request)
            self.connection_content_sent_pulls[channel] = (request, authority)
            return True

    def _handle_connection_content_original_request_ack(self, peer, channel, payload, frame):
        pending = self.connection_content_sent_pulls.get(channel)
        if (not pending or pending[0] != frame or payload["status"] not in {"accepted", "duplicate"}
                or payload["error"] != "none"):
            return
        _, authority = pending

        def require_current():
            kind = "personal_sync.attachment_request"
            if self._connection_content_follow_on(peer, channel, frame, kind)[3] != authority:
                raise PermissionError("Original request authority changed.")

        try:
            if self.store.acknowledge_incoming_connection_original_request(peer["device_id"], frame, authority, require_current):
                self.connection_content_sent_pulls.pop(channel, None)
        except (PermissionError, ValueError, sqlite3.Error):
            pass

    def _receive_connection_content_original_chunk(self, peer, channel, frame):
        with self.lock:
            kind = "personal_sync.attachment_chunk"
            wrapped, run, started_here, authority, deadline = self._connection_content_follow_on(peer, channel, frame, kind)
            if "notes" not in run["body"]["modules"] or wrapped["body"]["reply"] != started_here:
                raise PermissionError("Incoming original chunk is outside the selected Notes leg.")

            def require_current():
                if self._connection_content_follow_on(peer, channel, frame, kind)[3] != authority:
                    raise PermissionError("Incoming original chunk authority changed.")

            status = self.store.stage_incoming_connection_original_chunk(peer["device_id"], frame, authority, deadline, require_current)
            require_current()
            channel.send({"type": "ack", "message_id": frame["message_id"], "status": status, "error": "none"})
            try:
                self.store.mark_incoming_original_chunk_ack_written(peer["device_id"], frame, authority, require_current)
            except (PermissionError, ValueError, sqlite3.Error):
                pass  # The exact replay can recover the ACK proof and advance the window.
            else:
                self._advance_incoming_connection_content(peer, channel)

    def _connection_batch_receiver_ready(self):
        return self.native_connection_content_batch_ready is not None or self.native_connection_content_offer_ready is not None

    def _advance_incoming_connection_content(self, peer, channel):
        final = self.connection_content_received_finals.get(channel)
        if (not self._connection_batch_receiver_ready() or final is None
                or not final["body"]["body"]["reply"] and channel in self.connection_content_gui_batches):
            return
        try:
            if self._request_connection_content_originals(peer, channel, final):
                return
            handoff = self._connection_content_book_handoff(peer, channel, final, allow_no_write=True)
            if not handoff["batch"]["records"]:
                if not handoff["no_write_confirmed"]:
                    self._record_connection_content_book_receipt(peer, channel, final, handoff, handoff["saved_book"])
                if handoff["batch"]["reply"] or self.store.has_outbound_connection_batches(
                        peer["device_id"], handoff["authority"], handoff["batch"]["run_id"]):
                    return
        except (OSError, ValueError, sqlite3.Error):
            return  # The exact received frames can be replayed while this reader is current.
        if self.native_connection_content_offer_ready is not None:
            self.native_connection_content_offer_ready(
                "batch", peer["device_id"], channel.reader_nonce, final["message_id"], handoff["batch"]["commit_token"],
                handoff["deadline"], handoff["saved_book"])
        else:
            self.native_connection_content_batch_ready(self._connection_content_gui_payload(peer, final, handoff))

    def read_gui_connection_content_offer(self, kind, peer_id, reader_nonce, message_id, token, expected_book):
        """Read again only from the exact native offer; never send or apply a frame."""
        with self.lock:
            peer, reader = self.store.sole_peer(peer_id), self.connections.get(peer_id)
            if not peer or reader is None or reader.reader_nonce != reader_nonce:
                raise PermissionError("The original connection content offer was replaced.")
            if kind == "initial":
                pending = self.connection_content_sent_starts.get(reader)
                if not pending or not pending["confirmed"] or reader in self.connection_content_gui_batches:
                    raise PermissionError("The original initial projection offer was replaced.")
                start = pending["frame"]
                claim = self._require_gui_connection_initial(peer, reader, pending)
                offer = pending.get("initial_offer")
                if (not offer or offer[0] != token or start["message_id"] != message_id or
                        (claim.get("initial_projection") or {"after": offer[1]})["after"] != expected_book or
                        self._gui_connection_saved_book() != expected_book or
                        self.store.has_outbound_connection_batches(peer_id, pending["authority"], start["body"]["body"]["run_id"])):
                    raise PermissionError("The original initial projection offer changed.")
                return self._gui_connection_initial_payload(peer, start, token, expected_book)
            final = self.connection_content_received_finals.get(reader)
            if (not final or final["message_id"] != message_id or
                    not final["body"]["body"]["reply"] and reader in self.connection_content_gui_batches):
                raise PermissionError("The original connection content offer was replaced.")
            handoff = self._connection_content_book_handoff(peer, reader, final, allow_no_write=True)
            if (handoff["saved_book"] != expected_book or handoff["batch"]["commit_token"] != token or
                    not handoff["batch"]["records"] and not handoff["no_write_confirmed"]):
                raise PermissionError("The original connection content offer changed.")
            return self._connection_content_gui_payload(peer, final, handoff)

    def _connection_content_gui_payload(self, peer, final, handoff):
        batch = handoff["batch"]
        envelope = final["body"]
        run = self.store.personal_run(peer["device_id"], batch["run_id"])
        return {"device_id": peer["device_id"], "transport": self.connection_transports[peer["device_id"]],
             "kind": "personal_sync.batch", "pending_message_id": batch["message_id"], "commit_token": batch["commit_token"],
             "content_scope_fingerprint": fingerprint(unb64(peer["static_public"], 32)),
             "connection_content_mode": envelope["content_mode"], "connection_book_sha256": handoff["saved_book"]["sha256"],
             "connection_empty": not batch["records"],
            "expires_ms": handoff["deadline"], "body": {
                "format": envelope["body"]["format"], "run_id": batch["run_id"], "reply": batch["reply"],
                "trigger": personal_sync_contract.AUTO_CONNECTION_TRIGGER, "records": batch["records"],
                 "requested_modules": run["modules"], "attachment_data": handoff["originals"]}}

    def _connection_content_book_handoff(self, peer, channel, final_batch, *, allow_no_write=False):
        """Read the protected incoming records and originals without applying them to a book."""
        with self.lock:
            _, authority, deadline = self._connection_content_batch_authority(peer, channel, final_batch, outgoing=False)
            run = self.store._personal_run_record(peer["device_id"], final_batch["body"]["body"]["run_id"])
            receipt = run["connection_content_start"].get("application")
            if receipt and not (allow_no_write and receipt.get("no_write") and receipt["message_id"] == final_batch["message_id"]):
                raise PermissionError("The full/import batch is already saved.")
            aggregate, originals, deadline = self.store.read_connection_content_for_book(
                peer["device_id"], final_batch, authority, deadline)
            book = self._gui_connection_saved_book()
            if receipt and (aggregate["records"] or receipt["token"] != aggregate["commit_token"]
                            or receipt.get("projection_after", receipt["after"]) != book):
                raise PermissionError("The empty reply offer no longer matches its no-write receipt.")
            if self._connection_content_batch_authority(peer, channel, final_batch, outgoing=False)[1] != authority:
                raise PermissionError("The original book handoff authority changed.")
            return {"peer": peer["device_id"], "reader": channel.reader_nonce, "authority": authority,
                    "saved_book": book, "deadline": deadline, "batch": aggregate, "originals": originals,
                    "no_write_confirmed": receipt is not None}

    def _send_connection_content_original_results(self, peer, channel, final_batch):
        with self.lock:
            batch, authority, deadline = self._connection_content_batch_authority(peer, channel, final_batch, outgoing=False)
            peer_id, run_id = peer["device_id"], batch["run_id"]
            run = self.store._personal_run_record(peer_id, run_id)
            application = run["connection_content_start"].get("application")
            if not application or application["message_id"] != final_batch["message_id"]:
                raise PermissionError("Original results require the native saved book receipt.")
            aggregate, _, deadline = self.store.read_connection_content_for_book(
                peer_id, final_batch, authority, deadline, include_originals=False)
            if aggregate["commit_token"] != application["token"]:
                raise PermissionError("Original results do not match the saved batch token.")
            descriptors = {}
            _check_attachment_manifest(aggregate["records"], descriptors)
            wrapper = final_batch["body"]
            frames = [self._connection_frame(personal_sync_contract.CONNECTION_DATA_KIND,
                dict(wrapper, kind="personal_sync.attachment_result", body={
                    "format": 2, "run_id": run_id, "reply": batch["reply"], "records_hash": batch["records_hash"],
                    "sha256": sha, "state": "complete", "error": "none"}), now_ms(), deadline) for sha in sorted(descriptors)]

            def require_current():
                if self._connection_content_batch_authority(peer, channel, final_batch, outgoing=False)[1] != authority:
                    raise PermissionError("Original results lost the saved book authority.")

            self.store.stage_connection_content_original_results(peer_id, final_batch, authority, application, frames, require_current)
            self._write_next_connection_content_original_result(peer, channel, authority, run_id)

    def _require_connection_content_result(self, peer, channel, frame, authority):
        kind = "personal_sync.attachment_result"
        _, run, _, binding, _ = self._connection_content_follow_on(peer, channel, frame, kind)
        if binding != authority or "application" not in run["connection_content_start"]:
            raise PermissionError("The result lost its original saved book.")

    def _write_next_connection_content_original_result(self, peer, channel, authority, run_id):
        frame = self.store.next_connection_content_original_result(peer["device_id"], authority, run_id)
        if frame is None:
            self.connection_content_pending_results.pop(channel, None)
            return
        self._require_connection_content_result(peer, channel, frame, authority)
        channel.send(frame)
        self.connection_content_sent_results[channel] = (frame, authority)
        if channel in self.connection_content_pending_results:
            final, _ = self.connection_content_pending_results[channel]
            self.connection_content_pending_results[channel] = (final, time.monotonic() + 10)

    def _pump_connection_content_original_results(self, peer, channel):
        with self.lock:
            pending = self.connection_content_pending_results.get(channel)
            if pending is None or time.monotonic() < pending[1]:
                return
            final, _ = pending
            self.connection_content_pending_results[channel] = (final, time.monotonic() + 10)
            try:
                self._send_connection_content_original_results(peer, channel, final)
            except (PermissionError, ValueError):
                self.connection_content_pending_results.pop(channel, None)
            except (OSError, sqlite3.Error):
                pass  # Only the original reader may retry the same durable Result.

    def _handle_connection_content_original_result_ack(self, peer, channel, payload, frame):
        pending = self.connection_content_sent_results.get(channel)
        if (not pending or pending[0] != frame or payload["status"] not in {"accepted", "duplicate"}
                or payload["error"] != "none"):
            return
        _, authority = pending

        def require_current():
            self._require_connection_content_result(peer, channel, frame, authority)

        try:
            if not self.store.acknowledge_connection_content_original_result(peer["device_id"], frame, authority, require_current):
                return
        except (PermissionError, ValueError, sqlite3.Error):
            return
        self.connection_content_sent_results.pop(channel, None)
        self._write_next_connection_content_original_result(peer, channel, authority, frame["body"]["body"]["run_id"])

    def _connection_content_report_authority(self, peer, channel, frame, *, outgoing):
        wrapped, run, started_here, authority, deadline = self._connection_content_follow_on(
            peer, channel, frame, "personal_sync.report")
        report = wrapped["body"]
        state = "partial" if outgoing and report["oversized_skipped"] else "complete"
        if (outgoing == started_here or not run["connection_content_start"].get("application")
                or report["format"] != run["body"]["format"] or report["state"] != state or report["error"] != "none"
                or report["transport"] != self.connection_transports.get(peer["device_id"])
                or any(report["deletions"][key] for key in report["deletions"] if key != "trash")
                or any(report["deletions"]["trash"].values())):
            raise PermissionError("The connection report does not match the saved run or responder.")
        return authority, deadline

    def _send_connection_content_report(self, peer, channel, final_batch, report=None, *, conflicts=0, oversized=0):
        with self.lock:
            batch, authority, deadline = self._connection_content_batch_authority(peer, channel, final_batch, outgoing=False)
            if batch["reply"] or report is not None and report["run_id"] != batch["run_id"]:
                raise PermissionError("A connection report requires its incoming initial batch.")

            def wrap(body, now):
                wire = self._connection_frame(personal_sync_contract.CONNECTION_DATA_KIND,
                    dict(final_batch["body"], kind="personal_sync.report", body=body), now, deadline)
                if self._connection_content_report_authority(peer, channel, wire, outgoing=True)[0] != authority:
                    raise PermissionError("The report lost the saved book authority.")
                return wire

            def make_report(run, counts):
                now = now_ms()
                return wrap({"format": batch["format"], "run_id": batch["run_id"],
                    "state": "partial" if oversized else "complete", "trigger": personal_sync_contract.AUTO_CONNECTION_TRIGGER,
                    "transport": self.connection_transports[peer["device_id"]], **counts,
                    "conflicts": conflicts, "oversized_skipped": oversized, "started_ms": run["created_ms"],
                    "finished_ms": now, "error": "none",
                    "deletions": {**dict.fromkeys(("pending", "deleted", "restored", "conflicts", "blocked"), 0),
                                  "trash": dict.fromkeys(("notes", "tasks", "notebooks", "attachments"), 0)}}, now)

            def require_current():
                if self._connection_content_batch_authority(peer, channel, final_batch, outgoing=False)[1] != authority:
                    raise PermissionError("The connection report lost the saved book authority.")

            frame = self.store.stage_connection_content_report(peer["device_id"], batch["run_id"], authority, deadline,
                require_current, frame=wrap(report, now_ms()) if report is not None else None, make_report=make_report)
            self._connection_content_report_authority(peer, channel, frame, outgoing=True)
            channel.send(frame)
            self.connection_content_sent_reports[channel] = (frame, authority)

    def _receive_connection_content_report(self, peer, channel, frame):
        with self.lock:
            authority, deadline = self._connection_content_report_authority(peer, channel, frame, outgoing=False)
            peer_id, run_id = peer["device_id"], frame["body"]["body"]["run_id"]

            def require_current():
                if self._connection_content_report_authority(peer, channel, frame, outgoing=False)[0] != authority:
                    raise PermissionError("The received report lost the saved book authority.")

            status = self.store.receive_connection_content_report(peer_id, frame, authority, deadline, require_current)
            require_current()
            channel.send({"type": "ack", "message_id": frame["message_id"], "status": status, "error": "none"})
            try:
                self.store.receive_connection_content_report(peer_id, frame, authority, deadline, require_current, ack_written=True)
            except (PermissionError, ValueError, sqlite3.Error):
                return
            self._record_personal_success(peer_id, peer["static_public"], run_id, personal_sync_contract.AUTO_CONNECTION_TRIGGER, channel)

    def _handle_connection_content_report_ack(self, peer, channel, payload, frame):
        pending = self.connection_content_sent_reports.get(channel)
        if (not pending or pending[0] != frame or payload["status"] not in {"accepted", "duplicate"}
                or payload["error"] != "none"):
            return
        _, authority = pending

        def require_current():
            if self._connection_content_report_authority(peer, channel, frame, outgoing=True)[0] != authority:
                raise PermissionError("The report ACK lost the saved book authority.")

        try:
            if not self.store.acknowledge_outbound_connection_report(peer["device_id"], frame, authority, require_current):
                return
        except (PermissionError, ValueError, sqlite3.Error):
            return
        self.connection_content_sent_reports.pop(channel, None)
        self.connection_content_gui_batches.pop(channel, None)
        report = frame["body"]["body"]
        if report["state"] == "complete":
            self._record_personal_success(peer["device_id"], peer["static_public"], report["run_id"],
                                          personal_sync_contract.AUTO_CONNECTION_TRIGGER, channel)

    def _send_connection_content_batches(self, peer, channel, frames, *, sources=()):
        """Stage one complete outgoing leg and send only its first unacknowledged batch."""
        with self.lock:
            frames = copy.deepcopy(frames)
            first, authority, records = self._validate_connection_content_batches(peer, channel, frames)
            self._stage_connection_content_batches(peer, channel, frames, authority,
                                                   self._connection_attachment_sources(records, sources))
            self._write_next_connection_batch(peer, channel, authority, first["run_id"])

    def _validate_connection_content_batches(self, peer, channel, frames):
        if not frames or len(frames) > 4096:
            raise ValueError("Invalid outgoing connection batch count.")
        first, authority, _ = self._connection_content_batch_authority(peer, channel, frames[0], outgoing=True)
        records, identifiers = [], set()
        for sequence, frame in enumerate(frames):
            batch, binding, _ = self._connection_content_batch_authority(peer, channel, frame, outgoing=True)
            identifiers.add(batch["batch_id"])
            if (batch["run_id"] != first["run_id"] or binding != authority or batch["sequence"] != sequence
                    or batch["last"] != (sequence == len(frames) - 1) or batch["records_hash"] != first["records_hash"]):
                raise ValueError("Invalid outgoing connection batch group.")
            records.extend(batch["records"])
        if len(identifiers) != len(frames) or len(records) > 100000 or records_hash(records) != first["records_hash"]:
            raise ValueError("Invalid outgoing connection batch group hash or IDs.")
        return first, authority, records

    def _stage_connection_content_batches(self, peer, channel, frames, authority, originals):
        def require_current():
            if self._connection_content_batch_authority(peer, channel, frames[0], outgoing=True)[1] != authority:
                raise PermissionError("The outgoing connection batch authority changed.")

        self.store.stage_outbound_connection_batches(peer["device_id"], frames, authority, require_current, originals)

    def queue_gui_connection_content_reply(self, peer_id, message_id, token, saved_hash, batches, sources, *,
                                           conflicts=0, oversized=0, native_snapshot=None):
        """Bind a projection to the current native book without handing its writer to the renderer."""
        from magnolie_personal_actor_store import NativeProducerBookSnapshot

        if (not valid_uuid(peer_id, 4) or not valid_uuid(message_id, 4) or not isinstance(token, str)
                or not isinstance(batches, list) or not 1 <= len(batches) <= 4096
                or any(type(value) is not int or not 0 <= value <= personal_sync_contract.MAX_SAFE_INTEGER
                       for value in (conflicts, oversized))):
            raise ValueError("Invalid GUI connection reply.")
        with self.lock:
            peer, channel = self.store.sole_peer(peer_id), self.connections.get(peer_id)
            final = self.connection_content_received_finals.get(channel) if channel is not None else None
            if (not peer or not final or final["message_id"] != message_id
                      or channel in self.connection_content_gui_batches or
                      (native_snapshot is None and not callable(self.native_actor_producer_book))):
                raise PermissionError("There is no current native connection reply offer.")
            initial, authority, deadline = self._connection_content_batch_authority(peer, channel, final, outgoing=False)
            run = self.store._personal_run_record(peer_id, initial["run_id"])
            receipt = run["connection_content_start"].get("application")
            saved = receipt and receipt.get("projection_after", receipt["after"])
            if (initial["reply"] or not receipt or receipt["message_id"] != message_id
                    or receipt["token"] != token or saved["sha256"] != saved_hash
                    or self.store.has_outbound_connection_batches(peer_id, authority, initial["run_id"])):
                raise PermissionError("The GUI reply requires its exact native incoming book receipt.")
            snapshot = native_snapshot if native_snapshot is not None else self.native_actor_producer_book()
            if not isinstance(snapshot, NativeProducerBookSnapshot) or snapshot.saved_book != saved:
                raise PermissionError("The native reply book is no longer current.")
            frames = [self._connection_frame(personal_sync_contract.CONNECTION_DATA_KIND,
                dict(final["body"], kind="personal_sync.batch", body=copy.deepcopy(batch)),
                now_ms(), deadline) for batch in batches]
            first, binding, records = self._validate_connection_content_batches(peer, channel, frames)
            if binding != authority or first["run_id"] != initial["run_id"]:
                raise PermissionError("The GUI reply does not belong to the admitted initial batch.")
            self._verify_gui_connection_projection(snapshot.book(), records)
            originals = self._connection_attachment_sources(records, sources)
            if self._gui_connection_saved_book() != saved or deadline <= now_ms():
                raise PermissionError("The native reply book changed during projection validation.")
            self.connection_content_gui_batches[channel] = NativeConnectionOutgoingBatches(
                final, frames, authority, originals, conflicts, oversized)

    @staticmethod
    def _verify_gui_connection_projection(book, records):
        sync = book.get("personalSync", {})
        entities = sync.get("entities", {}) if isinstance(sync, dict) else {}
        for record in records:
            key = record["kind"] + "\0" + record["id"]
            meta = entities.get(key) if isinstance(entities, dict) else None
            if (not isinstance(meta, dict) or meta.get("state") != "live"
                    or any(meta.get(field) != record[field] for field in ("clock", "hash", "modified_ms"))
                    or personal_sync_contract.projection_hash(record["value"]) != record["hash"]):
                raise PermissionError("The GUI records differ from the native saved projection.")

    def queue_gui_connection_content_initial(self, peer_id, message_id, token, saved_hash, batches, sources, *,
                                             native_snapshot=None):
        from magnolie_personal_actor_store import NativeProducerBookSnapshot

        if (not valid_uuid(peer_id, 4) or not valid_uuid(message_id, 4) or not isinstance(token, str)
                or not isinstance(batches, list) or not 1 <= len(batches) <= 4096):
            raise ValueError("Invalid GUI connection initial batches.")
        with self.lock:
            peer, channel = self.store.sole_peer(peer_id), self.connections.get(peer_id)
            pending = self.connection_content_sent_starts.get(channel) if channel is not None else None
            if (not peer or not pending or not pending["confirmed"] or channel in self.connection_content_gui_batches
                    or (native_snapshot is None and not callable(self.native_actor_producer_book))):
                raise PermissionError("There is no current native connection initial offer.")
            start, authority = pending["frame"], pending["authority"]
            run_id = start["body"]["body"]["run_id"]
            offer = pending.get("initial_offer")
            if (not offer or offer[0] != token or start["message_id"] != message_id
                    or self.store.has_outbound_connection_batches(peer_id, authority, run_id)):
                raise PermissionError("The initial batches require the unused current offer.")
            claim = self._require_gui_connection_initial(peer, channel, pending)
            expected = (claim.get("initial_projection") or {"after": offer[1]})["after"]
            snapshot = native_snapshot if native_snapshot is not None else self.native_actor_producer_book()
            if (expected["sha256"] != saved_hash or not isinstance(snapshot, NativeProducerBookSnapshot)
                    or snapshot.saved_book != expected):
                raise PermissionError("The native initial book changed.")
            deadline = start["expires_ms"]
            frames = [self._connection_frame(personal_sync_contract.CONNECTION_DATA_KIND,
                dict(start["body"], kind="personal_sync.batch", body=copy.deepcopy(batch)),
                now_ms(), deadline) for batch in batches]
            first, binding, records = self._validate_connection_content_batches(peer, channel, frames)
            if binding != authority or first["run_id"] != run_id:
                raise PermissionError("The initial batches do not belong to their admitted Request.")
            self._verify_gui_connection_projection(snapshot.book(), records)
            originals = self._connection_attachment_sources(records, sources)
            self._require_current_content_start(peer, channel, start, authority, from_phone=False,
                                                initial_projection=claim.get("initial_projection"))
            self.connection_content_gui_batches[channel] = NativeConnectionOutgoingBatches(start, frames, authority, originals, 0, 0)

    def _pump_gui_connection_content_batches(self, peer, channel):
        with self.lock:
            plan = self.connection_content_gui_batches.get(channel)
            if plan is None or time.monotonic() < plan.next_attempt or channel in self.connection_content_pending_results:
                return
            plan.next_attempt = time.monotonic() + 10
            try:
                batch, authority, _ = self._connection_content_batch_authority(peer, channel, plan.frames[0], outgoing=True)
                if authority != plan.authority:
                    raise PermissionError("The original GUI reply authority changed.")
            except (PermissionError, ValueError):
                self.connection_content_gui_batches.pop(channel, None)
                return
            except sqlite3.Error:
                return
            try:
                if not plan.staged:
                    self._stage_connection_content_batches(peer, channel, plan.frames, plan.authority, plan.originals)
                    plan.staged = True
                    plan.originals.clear()
                if not self._write_next_connection_batch(peer, channel, plan.authority, batch["run_id"]):
                    if batch["reply"]:
                        self._send_connection_content_report(peer, channel, plan.final, conflicts=plan.conflicts, oversized=plan.oversized)
                    else:
                        self.connection_content_gui_batches.pop(channel, None)
            except (OSError, ValueError, sqlite3.Error):
                pass  # Durable original ACKs or an exact writer retry may still be outstanding.

    def _write_next_connection_batch(self, peer, channel, authority, run_id):
        identifier = peer["device_id"]
        frame = self.store.next_outbound_connection_batch(identifier, authority, run_id)
        if frame is None:
            self.connection_content_sent_batches.pop(channel, None)
            return False

        def require_current():
            if self._connection_content_batch_authority(peer, channel, frame, outgoing=True)[1] != authority:
                raise PermissionError("Outgoing connection batch authority changed.")

        # A successful writer call is separate from its durable attempt record.
        require_current()
        channel.send(frame)
        if self.store.mark_outbound_connection_batch(identifier, frame, authority, require_current):
            self.connection_content_sent_batches[channel] = (frame, authority)
        return True

    def _handle_connection_content_batch_ack(self, peer, channel, payload):
        with self.lock:
            queued = self.store.outbox_message(peer["device_id"], payload["message_id"])
            if not queued or queued.get("kind") != personal_sync_contract.CONNECTION_DATA_KIND:
                return False
            if queued["body"]["kind"] == "personal_sync.attachment_chunk":
                self._handle_connection_content_original_ack(peer, channel, payload, queued)
                return True
            if queued["body"]["kind"] == "personal_sync.attachment_request":
                self._handle_connection_content_original_request_ack(peer, channel, payload, queued)
                return True
            if queued["body"]["kind"] == "personal_sync.attachment_result":
                self._handle_connection_content_original_result_ack(peer, channel, payload, queued)
                return True
            if queued["body"]["kind"] == "personal_sync.report":
                self._handle_connection_content_report_ack(peer, channel, payload, queued)
                return True
            pending = self.connection_content_sent_batches.get(channel)
            if (not pending or pending[0] != queued or payload["status"] not in {"accepted", "duplicate"}
                    or payload["error"] != "none"):
                return True
            frame, authority = pending

            def require_current():
                if self._connection_content_batch_authority(peer, channel, frame, outgoing=True)[1] != authority:
                    raise PermissionError("Outgoing connection batch authority changed.")

            try:
                if not self.store.mark_outbound_connection_batch(peer["device_id"], frame, authority, require_current, acknowledged=True):
                    return True
            except (PermissionError, ValueError, sqlite3.Error):
                return True
            self.connection_content_sent_batches.pop(channel, None)
            self._write_next_connection_batch(peer, channel, authority, frame["body"]["body"]["run_id"])
            return True

    def change_shared_setting(self, peer_id, expected_public, field, value, initial=None):
        with self.lock:
            peer = self.store.sole_peer(peer_id)
            if (not peer or peer["static_public"] != expected_public or
                    not peer.get("personal_sync", {}).get("own_device") or
                    not shared_sync_contract.supported(desktop_capabilities()["items"],
                        peer.get("capabilities", {}).get("items", {}))):
                raise PermissionError("Shared preferences are unavailable for this paired device.")
            result = self.store.change_shared_setting(peer_id, expected_public, field, value, initial)
            self._queue_shared_settings(peer_id)
        self.callback("status", self.report())
        return result

    def shared_settings_status(self, peer_id):
        with self.lock:
            peer = self.store.peer(peer_id)
            if not peer or peer.get("state") != "paired":
                return {"supported": False, "auto_connection_supported": False,
                        "initialized": False, "ready": False, "values": None}
            body = self.store.shared_settings(peer_id, peer["static_public"])
            local_items = desktop_capabilities()["items"]
            remote_items = peer.get("capabilities", {}).get("items", {})
            supported = shared_sync_contract.supported(local_items, remote_items)
            return {"supported": supported, "auto_connection_supported": supported and
                        personal_sync_contract.auto_connection_supported(local_items, remote_items),
                    "initialized": body is not None, "ready": self.shared_settings_ready(peer_id),
                    "values": shared_sync_contract.effective(body) if body is not None else None}

    def shared_settings_runtime(self, peer_id):
        """Read bounded connection metadata without creating a session or queue."""
        with self.lock:
            peer = self.store.sole_peer(peer_id)
            channel = self.connections.get(peer_id) if peer else None
            session = self.shared_sessions.get(channel) if channel is not None else None
            if session and session.get("owner") != (peer_id, peer["static_public"]):
                session = None
            body = self.store.shared_settings(peer_id, peer["static_public"]) if peer else None
            controls = self._note_controls_for(channel)
            return {"connected": channel is not None,
                    "personal_available": self.personal_sync_available() is True,
                    "controls_ready": bool(peer and self._shared_controls_ready(peer, channel)),
                    "capabilities_match": bool(peer and controls.get("capabilities.update") == peer.get("capabilities")),
                    "grants_match": bool(peer and controls.get("grants.update") == peer.get("grants")),
                    "session_present": session is not None,
                    "sent_present": bool(session and session.get("sent") is not None),
                    "received_present": bool(session and session.get("received") is not None),
                    "sent_matches": bool(body is not None and session and session.get("sent") == body),
                    "received_matches": bool(body is not None and session and session.get("received") == body),
                    "last_ack": copy.deepcopy(session.get("last_ack")) if session else None,
                    "last_incoming": copy.deepcopy(session.get("last_incoming")) if session else None,
                    "wire_comparison": copy.deepcopy(session.get("wire_comparison")) if session else None}

    def _apply_common_function_policies(self, peer_id, body):
        peer = self.store.sole_peer(peer_id)
        if not peer or peer.get("personal_sync", {}).get("own_device") is not True:
            return
        values = shared_sync_contract.effective(body)
        deletions = not values["skip_deletions"]
        if peer.get("local_grants", {}).get("grants", {}).get("personal_deletions_sync", False) != deletions:
            self.set_grant(peer_id, "personal_deletions_sync", deletions)
        auto_wifi = values["auto_mode"] == "wifi"
        if peer["personal_sync"].get("auto_wifi") != auto_wifi:
            peer["personal_sync"]["auto_wifi"] = auto_wifi
            self.store.save_peers()
        policies = self.store.time_settings(peer_id)
        local = policies.get("local")
        if self._time_supported(peer) and (local or values["time_enabled"]) and (local or {}).get("enabled") != values["time_enabled"]:
            self.store.set_time_settings(peer_id, time_sync_contract.new_settings(values["time_enabled"], (local or {}).get("revision", 0) + 1))
            self.store.remove_kind(peer_id, time_sync_contract.SETTINGS)
        custom = copy.deepcopy(peer.get("custom_sync", {}))
        local = custom.get("local")
        if self._custom_supported(peer) and (local or values["custom_enabled"]) and (local or {}).get("enabled") != values["custom_enabled"]:
            custom["local"] = self._custom_settings(values["custom_enabled"], (local or {}).get("revision", 0) + 1)
            self._save_custom(peer, custom)
            self.store.remove_kind(peer_id, "personal_sync.custom_settings")
            self.store.queue(peer_id, "personal_sync.custom_settings", custom["local"], DAY_MS)

    def _common_preference_peer(self, peer_id, expected_fingerprint, initial, activate=False, requested_auto_mode=None):
        peer = self.store.sole_peer(peer_id)
        local_items = desktop_capabilities()["items"]
        remote_items = (peer or {}).get("capabilities", {}).get("items", {})
        if (not peer or fingerprint(unb64(peer["static_public"], 32)).lower() != str(expected_fingerprint).lower() or
                (not activate and peer.get("personal_sync", {}).get("own_device") is not True) or
                not shared_sync_contract.supported(local_items, remote_items)):
            raise PermissionError("Shared preferences are unavailable for this paired device.")
        if not isinstance(initial, dict) or set(initial) != set(shared_sync_contract.DEFAULTS):
            raise ValueError("A complete initial preference snapshot is required.")
        shared_sync_contract.create(self.store.identity["device_id"], initial)
        seeds_connection_mode = (initial["auto_mode"] == "connection" and
                                 self.store.shared_settings(peer_id, peer["static_public"]) is None)
        if ((requested_auto_mode == "connection" or seeds_connection_mode) and
                not personal_sync_contract.auto_connection_supported(local_items, remote_items)):
            raise PermissionError("Automatic synchronization over the current connection is unsupported for this pairing.")
        if activate and peer.get("personal_sync", {}).get("own_device") is not True:
            # An explicit local synchronization choice replaces the old UI's
            # set_personal_sync_mode call. A status/initialization never opts in.
            self.set_personal_sync_mode(peer_id, initial["auto_mode"] == "wifi", initial["skip_deletions"])
        return peer

    def initialize_common_preferences(self, peer_id, expected_fingerprint, initial):
        with self.lock:
            peer = self._common_preference_peer(peer_id, expected_fingerprint, initial)
            self.store.initialize_shared_settings(peer_id, peer["static_public"], initial)
            self._apply_common_function_policies(peer_id, self.store.shared_settings(peer_id, peer["static_public"]))
            self._queue_shared_settings(peer_id)
            result = self.shared_settings_status(peer_id)
        self.callback("status", self.report())
        return result

    def change_common_preference(self, peer_id, expected_fingerprint, field, value, initial, expected_revision=None):
        with self.lock:
            if expected_revision is not None and expected_revision != self.mcp_notes_settings(peer_id, expected_fingerprint)["revision"]:
                raise ValueError("phone_control_conflict")
            shared_sync_contract.setting_value(field, value)
            peer = self._common_preference_peer(peer_id, expected_fingerprint, initial, activate=True,
                                               requested_auto_mode=value if field == "auto_mode" else None)
            self.store.change_shared_setting(peer_id, peer["static_public"], field, value, initial)
            self._apply_common_function_policies(peer_id, self.store.shared_settings(peer_id, peer["static_public"]))
            self._queue_shared_settings(peer_id)
            result = self.shared_settings_status(peer_id)
        self.callback("status", self.report())
        return result

    def start_common_sync(self, peer_id, expected_fingerprint, initial):
        with self.lock:
            self._common_preference_peer(peer_id, expected_fingerprint, initial, activate=True)
            self.initialize_common_preferences(peer_id, expected_fingerprint, initial)
            self._common_preference_peer(peer_id, expected_fingerprint, initial)
            if self.store.has_kind(peer_id, shared_sync_contract.START_KIND):
                return
            message = self.store.queue(peer_id, shared_sync_contract.START_KIND,
                {"format": 9, "request_id": str(uuid.uuid4()), "trigger": "manual"}, 60000)
            channel = self.connections.get(peer_id)
            if channel:
                self._send_message(channel, peer_id, message)

    def _uses_scoped_content(self, peer):
        if not peer:
            return False
        body = self.store.shared_settings(peer["device_id"], peer["static_public"])
        return body is not None and shared_sync_contract.effective(body).get("content_mode") == "phone_scope"

    def _content_scope_authorized(self, peer, channel):
        if (not self._shared_controls_ready(peer, channel) or
                not content_scope_contract.supported(desktop_capabilities()["items"], peer.get("capabilities", {}).get("items", {}))):
            return False
        local = peer.get("local_grants", {}).get("grants", {})
        remote = peer.get("grants", {}).get("grants", {})
        if any(local.get(name) is not True or remote.get(name) is not True
               for name in ("personal_notes_sync", "personal_tasks_sync")):
            return False
        return self._uses_scoped_content(peer)

    def _content_scope_ready_controls(self, peer, channel):
        return self._content_scope_authorized(peer, channel) and self.shared_settings_ready(peer["device_id"])

    def _require_content_scope_controls(self, peer, channel):
        if not self._content_scope_authorized(peer, channel):
            raise PermissionError("Content scope controls are not authorized.")
        if not self.shared_settings_ready(peer["device_id"]):
            raise RuntimeError("Shared preference agreement is pending.")

    def current_content_scope(self, peer_id, expected_public, claimed):
        with self.lock:
            peer = self.store.sole_peer(peer_id)
            channel = self.connections.get(peer_id)
            if not peer or peer["static_public"] != expected_public:
                raise PermissionError("Content scope controls are not current.")
            self._require_content_scope_controls(peer, channel)
            session = self.content_scope_sessions.get(channel)
            if session is None:
                raise PermissionError("Content scope has not been received on this connection.")
            return session.current((peer_id, expected_public, id(channel)), claimed)

    def personal_actor_registry(self):
        """Native controller only; the actual configured book owner supplies authority."""
        with self.lock:
            for run, admission in list(self.personal_actor_admissions.items()):
                try:
                    admission["registry"].status(admission["handle"])
                except PermissionError:
                    self.personal_actor_admissions.pop(run, None)
            if self._personal_actor_registry is None:
                from magnolie_personal_actor_store import ActorStore
                self._personal_actor_registry = ActorStore(self.store, self.current_actor_source, source_guard=self.lock,
                    completion_source=self.current_actor_completion_authority)
            return self._personal_actor_registry

    @staticmethod
    def _actor_control_message(kind, body):
        now = now_ms()
        return {"type": "message", "v": 1, "message_id": str(uuid.uuid4()), "kind": kind,
            "created_ms": now, "expires_ms": now + 60000, "body": body}

    def _require_personal_actor_admission(self, registry, handle, *, require_start_fresh=False):
        """Caller owns service.lock; no GUI waits or transport in this helper."""
        registry.require_current(handle)
        status = registry.status(handle)
        peer = self.store.sole_peer(status["peer_id"])
        channel = self.connections.get(status["peer_id"])
        if not peer or not channel or fingerprint(unb64(peer["static_public"], 32)) != status["fingerprint"]:
            raise PermissionError("actor_source_changed")
        admission = self.personal_actor_admissions.get(handle.actor_id)
        if admission is None:
            reference = self.content_scope_sessions[channel].current_reference((peer["device_id"], peer["static_public"], id(channel)))
            message = self._actor_control_message(personal_actor_contract.START_KIND, personal_actor_contract.start(handle.actor_id))
            admission = {"registry": registry, "handle": handle, "peer": peer["device_id"], "key": peer["static_public"],
                "channel": channel, "scope": reference, "start": message, "outbound": {message["message_id"]}}
            self.personal_actor_admissions[handle.actor_id] = admission
        if (admission["handle"] != handle or admission["registry"] is not registry or admission["channel"] is not channel or
                admission["key"] != peer["static_public"] or require_start_fresh and admission["start"]["expires_ms"] <= now_ms()):
            raise PermissionError("actor_source_changed")
        registry.require_current(handle)
        return admission

    def produce_personal_actor_proposals(self, registry, handle, *, native_book_source=None, native_saved_book=None, native_producer_book=None):
        """Native owner consumes fresh saved content, never request-supplied targets.

        Local GUI adapter only for now: daemon projection needs an operation-live
        broker, not a new persistent plaintext cache or arbitrary IPC book body.
        """
        from magnolie_personal_actor_producer import prepare_deletion_proposals
        from magnolie_personal_actor_store import NativeProducerBookSnapshot
        book_provider = native_book_source if native_book_source is not None else self.native_actor_book_source
        saved_provider = native_saved_book if native_saved_book is not None else self.native_actor_saved_book
        producer_provider = native_producer_book if native_producer_book is not None else self.native_actor_producer_book
        with self.lock:
            admission = self._require_personal_actor_admission(registry, handle)
            status = registry.status(handle)
            def current():
                registry.require_current(handle)  # Owner token, process epoch, both TTLs.
                if self._require_personal_actor_admission(registry, handle) is not admission:
                    raise PermissionError('actor_source_changed')
                return registry.current_source(admission['peer'], status['fingerprint'])
            source = current()
            if (source is None or not callable(saved_provider) or not callable(producer_provider) or not callable(book_provider)):
                raise PermissionError('actor_native_saved_book_unavailable')
            snapshot = producer_provider()
            if (not isinstance(snapshot, NativeProducerBookSnapshot) or saved_provider() != snapshot.saved_book or book_provider() != snapshot.book_source):
                raise PermissionError('actor_native_saved_book_changed')
            if admission.get('producer_book') is not None and admission['producer_book'] != snapshot.saved_book:
                raise PermissionError('actor_producer_book_changed')
            manifest = self.current_content_scope(admission['peer'], admission['key'], admission['scope'])
            peer = self.store.sole_peer(admission['peer'])
            settings = self.store.shared_settings(admission['peer'], admission['key'])
            if peer is None or settings is None:
                raise PermissionError('actor_source_changed')
            allowed = (shared_sync_contract.effective(settings)['skip_deletions'] is False and
                peer.get('local_grants', {}).get('grants', {}).get('personal_deletions_sync') is True and
                peer.get('grants', {}).get('grants', {}).get('personal_deletions_sync') is True)
            if 'producer_bodies' not in admission:
                bodies = prepare_deletion_proposals(snapshot, manifest, admission['peer'], handle.actor_id,
                    current_saved_book=saved_provider, current_source=current) if allowed else []
                admission['producer_book'] = snapshot.saved_book
                admission['producer_bodies'] = bodies
            bodies = admission['producer_bodies']
            if not allowed and bodies:
                raise PermissionError('actor_deletions_not_granted')
            current()
            frames = self.store.queue_actor_deletion_proposals(admission['peer'], handle.actor_id, bodies,
                expected_source=source, saved_book=snapshot.saved_book, current_source=current,
                current_saved_book=saved_provider) if bodies else []
            admission['outbound'].update(frame['message_id'] for frame in frames)
            admission.setdefault('producer_ids', set()).update(frame['message_id'] for frame in frames)
            admission['producer_frames'] = copy.deepcopy(frames)
            current()
            if saved_provider() != snapshot.saved_book:
                raise PermissionError('actor_producer_book_changed')
            return {'producer_staged': True, 'message_count': len(frames), 'proposal_count': sum(len(body['proposals']) for body in bodies),
                'late_decision_phase': 1,
                **({'mixed_decision_phase': 1} if self._actor_mixed_ready else {}),
                'proposal_ids': [proposal['proposal_id'] for body in bodies for proposal in body['proposals']],
                'book_sha256': snapshot.saved_sha256, 'save_sequence': snapshot.sequence}

    def observe_personal_actor_incoming_targets(self, registry, handle, targets, *,
            native_book_source=None, native_saved_book=None, native_producer_book=None):
        """Operation-local native observation, NOT incoming/action/data authority.

        Native host callers must hold their book/writer guard, as for producer
        preparation. Only the operation-local native GUI IPC broker may supply
        native provider overrides; no MCP or wire admission exposes this method. Never retain an
        observer with captured book closures in a run admission: later operations
        must obtain a fresh native projection. No frames or targets are persisted.
        """
        from magnolie_personal_actor_target_evidence import NativeIncomingLiveTargetObservation
        from magnolie_personal_actor_store import NativeProducerBookSnapshot
        if not isinstance(targets, list) or not 1 <= len(targets) <= 256:
            raise ValueError('actor_target_capacity')
        targets = copy.deepcopy(targets)
        book_provider = native_book_source if native_book_source is not None else self.native_actor_book_source
        saved_provider = native_saved_book if native_saved_book is not None else self.native_actor_saved_book
        producer_provider = native_producer_book if native_producer_book is not None else self.native_actor_producer_book
        with self.lock:
            admission = self._require_personal_actor_admission(registry, handle)
            fingerprint = registry.status(handle)['fingerprint']

            def current():
                registry.require_current(handle)
                if self._require_personal_actor_admission(registry, handle) is not admission:
                    raise PermissionError('actor_source_changed')
                peer = self.store.sole_peer(admission['peer'])
                settings = self.store.shared_settings(admission['peer'], admission['key'])
                if (peer is None or settings is None or shared_sync_contract.effective(settings)['skip_deletions'] is not False or
                        peer.get('local_grants', {}).get('grants', {}).get('personal_deletions_sync') is not True or
                        peer.get('grants', {}).get('grants', {}).get('personal_deletions_sync') is not True):
                    raise PermissionError('actor_deletions_not_granted')
                return registry.current_source(admission['peer'], fingerprint)

            current()
            if not all(callable(value) for value in (producer_provider, saved_provider, book_provider)):
                raise PermissionError('actor_native_saved_book_unavailable')
            # One native capture per guarded operation, not one whole-book
            # serialization for every freshness check or target. Never cached.
            observed = producer_provider()

            def snapshot():
                if (not isinstance(observed, NativeProducerBookSnapshot) or
                        saved_provider() != observed.saved_book or
                        book_provider() != observed.book_source):
                    raise PermissionError('actor_native_saved_book_changed')
                return observed

            observation = NativeIncomingLiveTargetObservation(admission['peer'], handle.actor_id,
                current_owner=lambda: current() is not None, current_source=current,
                current_snapshot=snapshot,
                current_scope=lambda: self.current_content_scope(admission['peer'], admission['key'], admission['scope']))
            return observation.observe_many(handle.actor_id, targets)

    def _personal_actor_target_origin_current(self, registry, handle):
        """Caller holds service.lock; only native owner/source/consent observations."""
        admission = self._require_personal_actor_admission(registry, handle)
        peer = self.store.sole_peer(admission['peer'])
        settings = self.store.shared_settings(admission['peer'], admission['key'])
        if (peer is None or settings is None or shared_sync_contract.effective(settings)['skip_deletions'] is not False or
                peer.get('local_grants', {}).get('grants', {}).get('personal_deletions_sync') is not True or
                peer.get('grants', {}).get('grants', {}).get('personal_deletions_sync') is not True):
            raise PermissionError('actor_deletions_not_granted')
        source = registry.current_source(admission['peer'], registry.status(handle)['fingerprint'])
        if source is None:
            raise PermissionError('actor_source_changed')
        request = self.store._personal_run_record(personal_actor_contract.storage_peer(handle.actor_id), handle.actor_id)
        if (request is None or request['body'].get('trigger') != 'manual' or 'finished_ms' in request or
                request['expires_ms'] <= registry.clock()):
            raise PermissionError('actor_target_origin_run_retired')
        manifest = self.current_content_scope(admission['peer'], admission['key'], admission['scope'])
        return admission, source, manifest

    def _quarantine_personal_actor_incoming_targets(self, registry, handle, wire):
        """ONLY called by authenticated receive, never by raw registry storage.

        A bounded volatile origin record, NOT ordinary actor/data staging, native
        review/save permission or success ACK. No GUI/provider callback here.
        """
        clear = registry._wire_payload(handle, wire)
        kind, body = personal_actor_contract.unwrap(wire['body'])
        if kind != 'personal_sync.deletion_proposals' or any(
                item['kind'] not in ('note', 'task', 'attachment') for item in body['proposals']):
            raise PermissionError('actor_target_origin_kind')
        admission, source, manifest = self._personal_actor_target_origin_current(registry, handle)
        origin = admission.get('incoming_target_origin')
        if origin is None:
            origin = {'source': source, 'scope': copy.deepcopy(manifest),
                'wall_deadline': registry.clock() + 30000, 'monotonic_deadline': registry.monotonic_clock() + 30000,
                'frames': {}, 'bytes': 0, 'targets': 0, 'invalid': False}
            admission['incoming_target_origin'] = origin
        self._check_personal_actor_target_origin(registry, origin, source, manifest)
        identity = wire['message_id']
        previous = origin['frames'].get(identity)
        if previous is not None:
            if previous != clear:
                origin['invalid'] = True
                raise PermissionError('actor_target_origin_frame_changed')
            return  # Exact retransmission never extends either deadline.
        if (len(origin['frames']) >= 256 or origin['bytes'] + len(clear) > 1024 * 1024 or
                origin['targets'] + len(body['proposals']) > 256):
            origin['invalid'] = True
            raise PermissionError('actor_target_origin_capacity')
        origin['frames'][identity] = clear
        origin['bytes'] += len(clear); origin['targets'] += len(body['proposals'])
        _, after_source, after_scope = self._personal_actor_target_origin_current(registry, handle)
        self._check_personal_actor_target_origin(registry, origin, after_source, after_scope)

    @staticmethod
    def _check_personal_actor_target_origin(registry, origin, source, manifest):
        if (origin['invalid'] or origin['source'] != source or origin['scope'] != manifest or
                registry.clock() >= origin['wall_deadline'] or registry.monotonic_clock() >= origin['monotonic_deadline']):
            origin['invalid'] = True
            raise PermissionError('actor_target_origin_changed')

    def read_personal_actor_incoming_target_frames(self, registry, handle):
        """Private native origin handoff; no IPC/MCP/wire route or action rights.

        Frames come ONLY from this channel's authenticated receive quarantine.
        Caller-supplied frames and raw ActorStore bytes cannot establish origin.
        A later native review must still observe current actual saved targets.
        """
        with self.lock:
            admission, source, manifest = self._personal_actor_target_origin_current(registry, handle)
            origin = admission.get('incoming_target_origin')
            if origin is None:
                raise PermissionError('actor_target_origin_missing')
            self._check_personal_actor_target_origin(registry, origin, source, manifest)
            frames, sequences, batch, proposals, targets = [], {}, None, set(), set()
            for clear in origin['frames'].values():
                wire = json.loads(clear)
                registry._wire_payload(handle, wire)  # Recheck original frame TTL, never renew it.
                _, body = personal_actor_contract.unwrap(wire['body'])
                sequence = body['sequence']
                if sequence in sequences or batch is not None and batch != body['proposal_batch_id']:
                    raise PermissionError('actor_target_origin_group')
                batch = body['proposal_batch_id']; sequences[sequence] = body['last']
                for item in body['proposals']:
                    identity = (item['kind'], item['parent_id'], item['id'])
                    if item['proposal_id'] in proposals or identity in targets:
                        raise PermissionError('actor_target_origin_group')
                    proposals.add(item['proposal_id']); targets.add(identity)
                frames.append((sequence, wire))
            if (not frames or sorted(sequences) != list(range(len(sequences))) or
                    any(last != (index == len(sequences) - 1) for index, last in sequences.items())):
                raise PermissionError('actor_target_origin_incomplete')
            _, source, manifest = self._personal_actor_target_origin_current(registry, handle)
            self._check_personal_actor_target_origin(registry, origin, source, manifest)
            return [wire for _, wire in sorted(frames, key=lambda value: value[0])]

    def review_personal_actor_incoming_targets(self, registry, handle, *, expected_revision=None, choices=None,
            native_book_source=None, native_saved_book=None, native_producer_book=None):
        """Operation-local native origin + saved-target review, never a save claim.

        As for the observer, the native caller holds its book/writer guard. No
        IPC/MCP/wire route invokes this method. The protected frame source is
        fixed here, not a caller argument or a lookup of raw ActorStore bytes.
        No callback, book snapshot or review object is retained in admission.
        """
        from magnolie_personal_actor_target_review import NativeIncomingTargetChoiceReview
        if ((choices is None) != (expected_revision is None) or choices is not None and
                (not isinstance(choices, list) or not isinstance(expected_revision, str) or
                 re.fullmatch(r'[0-9a-f]{64}', expected_revision) is None)):
            raise ValueError('actor_target_review_explicit_choices_required')
        choices = copy.deepcopy(choices)
        book_provider = native_book_source if native_book_source is not None else self.native_actor_book_source
        saved_provider = native_saved_book if native_saved_book is not None else self.native_actor_saved_book
        producer_provider = native_producer_book if native_producer_book is not None else self.native_actor_producer_book
        if not all(callable(value) for value in (book_provider, saved_provider, producer_provider)):
            raise PermissionError('actor_native_saved_book_unavailable')
        with self.lock:
            admission, _, _ = self._personal_actor_target_origin_current(registry, handle)

            def current():
                observed, source, manifest = self._personal_actor_target_origin_current(registry, handle)
                if observed is not admission:
                    raise PermissionError('actor_source_changed')
                return source, manifest

            def saved():
                current()
                return self._actor_saved_book(saved_provider(), book_provider())

            review = NativeIncomingTargetChoiceReview(handle.actor_id,
                current_frames=lambda: self.read_personal_actor_incoming_target_frames(registry, handle),
                current_observations=lambda targets: self.observe_personal_actor_incoming_targets(registry, handle, targets,
                    native_book_source=book_provider, native_saved_book=saved_provider, native_producer_book=producer_provider),
                current_authority=lambda: current()[0], current_scope=lambda: current()[1], current_saved_book=saved)
            return review.review() if choices is None else review.draft_choices(expected_revision, choices)

    def review_personal_actor_historical_restore(self, registry, handle, expected_revision, choices, *,
            native_book_source=None, native_saved_book=None, native_producer_book=None):
        """Private operation-local origin/choice/local-source binding, NOT save.

        Native GUI caller retains its writer guard. No public MCP/IPC/wire route
        invokes this; a separate native save claim must still close data before
        its actual writer acknowledgement and exact terminal receipt handoff.
        """
        if (not isinstance(expected_revision, str) or re.fullmatch(r'[a-f0-9]{64}', expected_revision) is None or
                not isinstance(choices, list) or not 1 <= len(choices) <= 256):
            raise ValueError('actor_historical_explicit_restore_required')
        from magnolie_personal_actor_restore_source import NativeHistoricalRestoreSourceObservation
        book_provider = native_book_source if native_book_source is not None else self.native_actor_book_source
        saved_provider = native_saved_book if native_saved_book is not None else self.native_actor_saved_book
        producer_provider = native_producer_book if native_producer_book is not None else self.native_actor_producer_book
        with self.lock:
            view = self.review_personal_actor_incoming_targets(registry, handle,
                native_book_source=book_provider, native_saved_book=saved_provider, native_producer_book=producer_provider)
            draft = self.review_personal_actor_incoming_targets(registry, handle, expected_revision=expected_revision, choices=choices,
                native_book_source=book_provider, native_saved_book=saved_provider, native_producer_book=producer_provider)
            if any(value['decision'] != 'restore' for value in draft['decisions']):
                raise PermissionError('actor_historical_restore_target_not_ready')
            admission, source, manifest = self._personal_actor_target_origin_current(registry, handle)
            original = {wire['message_id']: personal_sync_contract.projection_hash(wire)
                for wire in self.read_personal_actor_incoming_target_frames(registry, handle)}
            request = self.store.personal_run(personal_actor_contract.storage_peer(handle.actor_id), handle.actor_id)
            captured = producer_provider()
            if captured is None:
                raise PermissionError('actor_native_saved_book_unavailable')

            def current():
                observed, actual_source, actual_scope = self._personal_actor_target_origin_current(registry, handle)
                if observed is not admission or actual_source != source or actual_scope != manifest:
                    raise PermissionError('actor_source_changed')
                return actual_source

            def snapshot():
                if saved_provider() != captured.saved_book or book_provider() != captured.book_source:
                    raise PermissionError('actor_native_saved_book_changed')
                return captured

            proof = NativeHistoricalRestoreSourceObservation(admission['peer'], handle.actor_id, request['format'],
                current_owner=lambda: current() is not None, current_source=current, current_snapshot=snapshot,
                current_scope=lambda: self.current_content_scope(admission['peer'], admission['key'], admission['scope']))
            sources = proof.observe_many(handle.actor_id, view['targets'])
            if original != {wire['message_id']: personal_sync_contract.projection_hash(wire)
                    for wire in self.read_personal_actor_incoming_target_frames(registry, handle)}:
                raise PermissionError('actor_target_origin_frame_changed')
            current(); snapshot()
            result = copy.deepcopy(draft)
            result['local_restore_sources'] = [{'target': value['target'], 'source': value['local_restore_source']} for value in sources]
            result['restore_source_revision'] = personal_sync_contract.projection_hash({
                'choice_revision': draft['choice_revision'], 'saved_book': captured.saved_book, 'sources': result['local_restore_sources']})
            return result

    def prepare_personal_actor_historical_restore_save(self, registry, handle, expected_revision, choices, candidate_text, *,
            native_book_source=None, native_saved_book=None, native_producer_book=None,
            native_book_witness=None, native_completion_saved_book=None, native_completion_authority=None):
        """Private GUI-writer preparation only; no public/native RPC route yet.

        The native exact delta validator, not a caller-selected hash, establishes
        the candidate. Data is retired before issuing the writer token. No save,
        queued decision, successful receipt or retained book/provider is created.
        A separate actual SaveACK confirmation/terminal handoff is still needed.
        """
        from magnolie_personal_actor_restore_candidate import NativeHistoricalRestoreCandidateProof
        from magnolie_personal_actor_store import NativeSavedBookContentWitness
        book_provider = native_book_source if native_book_source is not None else lambda: self.native_actor_book_source() if callable(self.native_actor_book_source) else None
        saved_provider = native_saved_book if native_saved_book is not None else self.native_actor_saved_book
        producer_provider = native_producer_book if native_producer_book is not None else self.native_actor_producer_book
        if native_book_witness is not None and not callable(native_book_witness):
            raise TypeError('Native current content witness provider required')
        if native_completion_saved_book is not None and not callable(native_completion_saved_book):
            raise TypeError('Native live terminal saved-book provider required')
        if native_completion_authority is not None and not callable(native_completion_authority):
            raise TypeError('Native live terminal authority provider required')
        def local_witness(operation, token):
            actual = self.native_actor_producer_book() if callable(self.native_actor_producer_book) else None
            saved = self.native_actor_saved_book() if callable(self.native_actor_saved_book) else None
            if actual is None or saved is None:
                return None
            return NativeSavedBookContentWitness.from_snapshot(actual) if actual.saved_book == saved else False
        witness_provider = native_book_witness if native_book_witness is not None else local_witness
        terminal_saved_provider = native_completion_saved_book if native_completion_saved_book is not None else lambda: self.native_actor_saved_book()
        with self.lock:
            choices = copy.deepcopy(choices)
            admission, source, manifest = self._personal_actor_target_origin_current(registry, handle)
            if admission.get('historical_save_claim') is not None:
                raise PermissionError('actor_historical_save_already_prepared')
            private = personal_actor_contract.storage_peer(handle.actor_id)
            if (any(owner == private and value['body']['run_id'] == handle.actor_id for owner, value in self.store.ready_personal_domains()) or
                    admission.get('producer_bodies') or admission.get('commit_plan') or
                    admission.get('completion') is not None):
                raise PermissionError('actor_historical_mixed_group_not_ready')
            registry.require_historical_data_idle(handle, manifest)
            reviewed = self.review_personal_actor_historical_restore(registry, handle, expected_revision, choices,
                native_book_source=book_provider, native_saved_book=saved_provider, native_producer_book=producer_provider)
            targets = [value['target'] for value in reviewed['local_restore_sources']]
            request = self.store.personal_run(private, handle.actor_id)
            proof = NativeHistoricalRestoreCandidateProof.prepare(admission['peer'], handle.actor_id, request['format'], targets, choices, candidate_text,
                current_owner=lambda: self._personal_actor_target_origin_current(registry, handle)[0] is admission,
                current_source=lambda: self._personal_actor_target_origin_current(registry, handle)[1],
                current_snapshot=producer_provider,
                current_scope=lambda: self.current_content_scope(admission['peer'], admission['key'], admission['scope']))
            fingerprint = registry.status(handle)['fingerprint']
            authority_provider = native_completion_authority if native_completion_authority is not None else (
                lambda: self.current_actor_completion_authority(admission['peer'], fingerprint, book_provider))
            origin = admission['incoming_target_origin']
            original = {wire['message_id']: personal_sync_contract.projection_hash(wire)
                for wire in self.read_personal_actor_incoming_target_frames(registry, handle)}
            plan = {'token': secrets.token_hex(32), 'proof': proof, 'review_revision': expected_revision,
                'choice_revision': reviewed['choice_revision'], 'restore_source_revision': reviewed['restore_source_revision'],
                'targets': copy.deepcopy(targets), 'choices': copy.deepcopy(choices), 'original_hashes': original,
                'completion_authority': authority_provider()}
            if not isinstance(plan['completion_authority'], str) or re.fullmatch(r'[a-f0-9]{64}', plan['completion_authority']) is None:
                raise PermissionError('actor_historical_completion_source_unavailable')

            def native_guard(operation, wire):
                terminal = plan.get('completion')
                if terminal is not None:
                    return False if operation == 'save' else terminal.validator(operation, wire)
                confirming = operation == 'confirm' and plan.get('confirming_saved_book') is not None and plan.get('writer_gate_checked') is True
                if operation not in ('begin', 'save') and not confirming:
                    return None  # No mutation/send/receipt authority before a genuine SaveACK handoff.
                if (self.personal_actor_admissions.get(handle.actor_id) is not admission or admission.get('historical_save_claim') is not plan or
                        self.connections.get(admission['peer']) is not admission['channel'] or
                        admission.get('incoming_target_origin') is not origin):
                    return False
                current_source = registry.current_source(admission['peer'], fingerprint)
                if current_source is None:
                    return None
                if current_source != source:
                    return False
                actual_scope = self.current_content_scope(admission['peer'], admission['key'], admission['scope'])
                if not confirming:
                    self._check_personal_actor_target_origin(registry, origin, source, actual_scope)
                if actual_scope != manifest:
                    return False
                frames = {json.loads(clear)['message_id']: personal_sync_contract.projection_hash(json.loads(clear)) for clear in origin['frames'].values()}
                if frames != original:
                    return False
                if not confirming:
                    for clear in origin['frames'].values():
                        registry._wire_payload(handle, json.loads(clear))
                actual = witness_provider(operation, plan['token'])
                if actual is None:
                    return None
                if type(actual) is not NativeSavedBookContentWitness:
                    return False
                if confirming:
                    return (actual.book_source == proof.book_source and actual.sequence == proof.before_sequence + 1 and
                        actual.saved_sha256 == proof.after_sha256 and actual.content_sha256 == proof.after_content_sha256 and
                        plan['confirming_saved_book'] == actual.saved_book and
                        authority_provider() == plan['completion_authority'])
                return (actual.book_source == proof.book_source and actual.sequence == proof.before_sequence and
                    actual.saved_sha256 == proof.before_sha256 and actual.content_sha256 == proof.before_content_sha256)

            # Only live native metadata callbacks survive Prepare. The scoped
            # producer/saved providers above must NOT escape with a plaintext
            # projection. The terminal provider must likewise observe the live
            # native broker, not an operation's frozen saved-book dictionary.
            plan['completion_saved_provider'] = terminal_saved_provider
            plan['completion_authority_provider'] = authority_provider
            admission['historical_save_claim'] = plan
            try:
                registry.begin_completion(handle, native_guard)
                registry.check_historical_save(handle)
            except BaseException:
                admission.pop('historical_save_claim', None)
                registry.cancel(handle)
                raise
            return {'claim_token': plan['token'], 'after_sha256': proof.after_sha256, 'before_sequence': proof.before_sequence,
                'book_source': proof.book_source, 'data_closed': True, 'book_persisted': False, 'phone_persisted': False}

    def check_personal_actor_historical_restore_save(self, registry, handle, claim_token, candidate_text):
        """Native writer calls this immediately before its actual write, under
        the same retained writer/source guard. No public/IPC/wire caller exists.
        """
        with self.lock:
            admission = self.personal_actor_admissions.get(handle.actor_id)
            plan = admission.get('historical_save_claim') if admission is not None else None
            if (admission is None or admission.get('registry') is not registry or admission.get('handle') != handle or plan is None or
                    not isinstance(claim_token, str) or not secrets.compare_digest(plan['token'], claim_token)):
                raise PermissionError('actor_historical_save_claim_unavailable')
            if plan.get('writer_gate_checked'):
                raise PermissionError('actor_historical_writer_claim_already_used')
            if (not isinstance(candidate_text, str) or len(candidate_text) > 256 * 1024 * 1024 or
                    hashlib.sha256(candidate_text.encode('utf-8')).hexdigest() != plan['proof'].after_sha256):
                raise PermissionError('actor_historical_writer_payload_changed')
            registry.check_historical_save(handle)
            plan['writer_gate_checked'] = True  # An invocation marker, never a successful SaveACK.

    def write_personal_actor_historical_restore_save(self, registry, handle, claim_token, candidate_text, native_writer):
        """Invoke the private native writer inside its live source/owner gate.

        GUI caller must additionally retain the document writer lock. No wire
        I/O/public callback/IPC callback is permitted. This is not a SaveACK;
        only the separate fresh native confirmation can assert persistence.
        """
        if not callable(native_writer):
            raise TypeError('actor_historical_native_writer_required')
        with self.lock:
            self.check_personal_actor_historical_restore_save(registry, handle, claim_token, candidate_text)
            try:
                native_writer(candidate_text)
            except BaseException:
                registry.cancel(handle)
                raise  # Unknown I/O outcome never permits replay or local rollback.
            return self.personal_actor_status(registry, handle)

    def confirm_personal_actor_historical_restore_save(self, registry, handle, claim_token, *, native_producer_book=None, native_saved_book=None):
        """Bind a real native SaveACK, not a caller Boolean or new content scope.

        Private native method only; actual GUI writer/IPC routing remains gated.
        Repetition is metadata-only and can never execute another document save.
        """
        from magnolie_personal_actor_completion import DecisionAckCompletion
        from magnolie_personal_actor_restore_candidate import _live
        producer_provider = native_producer_book if native_producer_book is not None else self.native_actor_producer_book
        saved_provider = native_saved_book if native_saved_book is not None else self.native_actor_saved_book
        with self.lock:
            admission = self.personal_actor_admissions.get(handle.actor_id)
            plan = admission.get('historical_save_claim') if admission is not None else None
            if (admission is None or admission.get('registry') is not registry or admission.get('handle') != handle or plan is None or
                    not isinstance(claim_token, str) or not secrets.compare_digest(plan['token'], claim_token)):
                raise PermissionError('actor_historical_save_claim_unavailable')
            if plan.get('completion') is not None:
                registry.check_completion(handle, 'read')
                return self.personal_actor_status(registry, handle)
            if plan.get('writer_gate_checked') is not True:
                raise PermissionError('actor_historical_writer_not_invoked')
            proof = plan['proof']
            actual = producer_provider() if callable(producer_provider) else None
            saved = saved_provider() if callable(saved_provider) else None
            if (actual is None or saved is None or actual.book_source != proof.book_source or actual.sequence != proof.before_sequence + 1 or
                    actual.saved_sha256 != proof.after_sha256 or actual.content_sha256 != proof.after_content_sha256 or saved != actual.saved_book):
                raise PermissionError('actor_historical_actual_save_proof_missing')
            live = _live(actual.book())
            if (tuple(live['notes']), tuple(live['tasks'])) != proof.after_live:
                raise PermissionError('actor_historical_saved_live_delta_changed')
            plan['confirming_saved_book'] = copy.deepcopy(saved)
            registry.check_completion(handle, 'confirm')
            manifest = self.current_content_scope(admission['peer'], admission['key'], admission['scope'])
            fingerprint = registry.status(handle)['fingerprint']

            def native_scope():
                session = self.content_scope_sessions.get(admission['channel'])
                if session is None:
                    raise PermissionError('actor_completion_scope_unavailable')
                reference = session.current_reference((admission['peer'], admission['key'], id(admission['channel'])))
                return self.current_content_scope(admission['peer'], admission['key'], reference)

            decisions = [{key: copy.deepcopy(choice[key]) for key in ('proposal_id', 'decision', 'expected_clock')} for choice in plan['choices']]
            personal_actor_contract.historical_completion_members(handle.actor_id, manifest, plan['targets'], decisions, plan['targets'])
            queued = []
            try:
                for offset in range(0, len(decisions), 32):
                    body = {'format': 1, 'run_id': handle.actor_id, 'decision_id': str(uuid.uuid4()), 'decisions': decisions[offset:offset + 32]}
                    queued.append(self.store.queue(admission['peer'], 'personal_sync.deletion_decision', body, DAY_MS, actor_run_id=handle.actor_id))
                terminal = DecisionAckCompletion(handle.actor_id, plan['targets'], queued,
                    current_authority=plan['completion_authority_provider'],
                    current_scope=native_scope, current_saved_book=plan['completion_saved_provider'],
                    persisted_controls=lambda: registry.read_completion_controls(handle), before_scope=manifest, native_historical_targets=plan['targets'])
                if terminal.authority != plan['completion_authority']:
                    raise PermissionError('actor_historical_completion_source_changed')
                # Old request retries remain data-closed; they are not historical
                # receipt frames and must not starve the exact terminal outbox.
                for identity in admission['outbound']:
                    old = self.store.outbox_message(admission['peer'], identity)
                    if old is not None and old.get('kind') == personal_actor_contract.DATA_KIND and old.get('body', {}).get('run_id') == handle.actor_id:
                        self.store.acknowledge(admission['peer'], identity)
                plan['completion'] = terminal
                admission['completion'] = terminal
                admission['completion_ids'] = {wire['message_id'] for wire in queued}
                admission['outbound'] = set(admission['completion_ids'])
                admission['completion_native_acks'] = {}
                admission['completion_deferred_controls'] = {}
                admission['historical_save_receipt'] = copy.deepcopy(saved)
                admission['phone_persisted'] = False
                origin = admission.pop('incoming_target_origin', None)
                if origin is not None:
                    origin['frames'].clear()
                registry.check_completion(handle, 'read')
            except BaseException:
                if plan.get('completion') is None:
                    for wire in queued:
                        self.store.acknowledge(admission['peer'], wire['message_id'])
                raise  # No rollback/repeat of an already acknowledged document save.
            return self.personal_actor_status(registry, handle)

    def start_personal_actor(self, registry, handle):
        """Claim with native authority; the potentially blocking write is outside all guards."""
        with self.lock:
            admission = self._require_personal_actor_admission(registry, handle, require_start_fresh=True)
            message = copy.deepcopy(admission['start']); channel = admission['channel']
        channel.send(message)
        with self.lock:
            if self.personal_actor_admissions.get(handle.actor_id) is admission and self.connections.get(admission['peer']) is channel:
                admission['start_dispatched'] = True
        return {"actor_id": handle.actor_id, "message_id": message["message_id"], "dispatch_started": True,
            "delivery_confirmed": False, "persisted": False}

    def dispatch_personal_actor_proposals(self, registry, handle, *, native_saved_book=None):
        saved = native_saved_book if native_saved_book is not None else self.native_actor_saved_book
        with self.lock:
            admission = self._require_personal_actor_admission(registry, handle)
            if (not admission.get('start_dispatched') or admission.get('producer_book') is None or
                    'producer_bodies' not in admission or not callable(saved) or saved() != admission['producer_book']):
                raise PermissionError('actor_producer_dispatch_not_ready')
            frames = [wire for wire in self.store.pending(admission['peer'], self.connection_transports.get(admission['peer'], 'wifi'))
                if wire['message_id'] in admission.get('producer_ids', ()) and self.store.personal_run(personal_actor_contract.storage_peer(handle.actor_id), handle.actor_id)]
        sent = 0
        for wire in frames:
            if not self._send_personal_actor_queued(admission['channel'], admission['peer'], wire, native_saved_book=saved):
                continue
            with self.lock:
                if self._require_personal_actor_admission(registry, handle) is not admission or saved() != admission['producer_book']:
                    raise PermissionError('actor_producer_dispatch_outcome_unknown')
            sent += 1
        return {'dispatch_started': bool(sent), 'message_count': sent, 'delivery_confirmed': False}

    @staticmethod
    def _actor_saved_book(state, book_source):
        if (not isinstance(state, dict) or set(state) != {"book_source", "sequence", "sha256"} or
                not isinstance(book_source, str) or re.fullmatch(r"[0-9a-f]{64}", book_source) is None or
                state["book_source"] != book_source or type(state["sequence"]) is not int or state["sequence"] <= 0 or
                not isinstance(state["sha256"], str) or re.fullmatch(r"[0-9a-f]{64}", state["sha256"]) is None):
            raise PermissionError("native_book_not_saved")
        return dict(state)

    def _actor_deletion_review(self, admission, run_id, plan):
        private = personal_actor_contract.storage_peer(run_id)
        intents = [{"kind":value["kind"], "message_id":value["pending_message_id"],
                    "commit_token":value["commit_token"], "body":value["body"]}
                   for owner, value in self.store.ready_personal_domains()
                   if owner == private and value["body"]["run_id"] == run_id]
        if intents:
            peer = self.store.sole_peer(admission["peer"])
            settings = self.store.shared_settings(admission["peer"], admission["key"])
            if (peer is None or settings is None or shared_sync_contract.effective(settings)["skip_deletions"] or
                    peer.get("local_grants", {}).get("grants", {}).get("personal_deletions_sync") is not True or
                    peer.get("grants", {}).get("grants", {}).get("personal_deletions_sync") is not True):
                raise PermissionError("actor_deletions_not_authorized")
            if plan is None:
                raise PermissionError("actor_deletion_review_required")
        review = personal_actor_contract.deletion_review(run_id, plan, intents)
        if intents:
            manifest = self.current_content_scope(admission["peer"], admission["key"], admission["scope"])
            allowed = {"note": set(manifest["members"]["notes"]), "task": set(manifest["members"]["tasks"])}
            targets, decisions = [], []
            def add_proof(body, outgoing_decision):
                proof = self.store.personal_decision_targets(private, body, outgoing_decision)
                if proof is None:
                    raise PermissionError("actor_completion_target_proof_missing")
                for target in proof:
                    if not (target["parent_id"] in allowed["note"] if target["kind"] == "attachment" else
                            target["kind"] in allowed and target["id"] in allowed[target["kind"]]):
                        raise PermissionError("actor_completion_target_outside_scope")
                targets.extend(copy.deepcopy(proof)); decisions.extend(copy.deepcopy(body["decisions"]))
            for intent in intents:
                if intent["kind"] == "personal_sync.deletion_proposals":
                    for proposal in intent["body"]["proposals"]:
                        if not (proposal["parent_id"] in allowed["note"] if proposal["kind"] == "attachment" else
                                proposal["kind"] in allowed and proposal["id"] in allowed[proposal["kind"]]):
                            raise PermissionError("actor_deletion_outside_scope")
                else:
                    add_proof(intent["body"], False)
            for start in range(0, len(review["choices"]), 32):
                add_proof({"format":1, "run_id":run_id, "decision_id":str(uuid.uuid4()),
                    "decisions":[{key:copy.deepcopy(value[key]) for key in ("proposal_id", "decision", "expected_clock")}
                        for value in review["choices"][start:start+32]]}, True)
            personal_actor_contract.completion_members(run_id, manifest, targets, decisions)
        return review

    def _actor_fixed_review(self, admission, run_id, review):
        """Original typed choices / native target proofs BEFORE ordinary save."""
        if not admission.get('producer_bodies') or not review['intents']:
            return None
        if any(value['kind'] != 'personal_sync.deletion_proposals' for value in review['intents']):
            raise PermissionError('actor_mixed_initial_decisions_not_supported')
        before = self.current_content_scope(admission['peer'], admission['key'], admission['scope'])
        choices = [{key: copy.deepcopy(value[key]) for key in ('proposal_id', 'decision', 'expected_clock')} for value in review['choices']]
        fixed_targets = []
        for start in range(0, len(choices), 32):
            body = {'format': 1, 'run_id': run_id, 'decision_id': run_id, 'decisions': choices[start:start + 32]}
            proof = self.store.personal_decision_targets(personal_actor_contract.storage_peer(run_id), body, True)
            if proof is None:
                raise PermissionError('actor_completion_target_proof_missing')
            fixed_targets.extend(proof)
        late_targets = [{key: copy.deepcopy(value[key]) for key in ('proposal_id', 'kind', 'id', 'parent_id', 'prior_hash', 'clock')}
            for body in admission['producer_bodies'] for value in body['proposals']]
        personal_actor_contract.completion_members(run_id, before, fixed_targets, choices)
        # Structural identity union only. Actual parent directions require the
        # late decisions; no hypothetical original outgoing frames are created.
        union = late_targets + fixed_targets
        dummy = [{'proposal_id': value['proposal_id'], 'decision': 'restore', 'expected_clock': value['clock']} for value in union]
        personal_actor_contract.completion_members(run_id, before, union, dummy)
        return {'before_scope': copy.deepcopy(before), 'targets': copy.deepcopy(fixed_targets), 'choices': choices}

    def prepare_personal_actor_commit(self, registry, handle, view_revision, after_hash, native_saved_book, book_source, deletion_plan=None):
        if (not isinstance(view_revision, str) or re.fullmatch(r"[0-9a-f]{64}", view_revision) is None or
                not isinstance(after_hash, str) or re.fullmatch(r"[0-9a-f]{64}", after_hash) is None):
            raise ValueError("invalid_actor_commit_plan")
        with self.lock:
            view = self.read_personal_actor_staging(registry, handle, limit=1, expected_revision=view_revision)
            if not view["batch_ready"]:
                raise PermissionError("actor_staging_incomplete")
            admission = self.personal_actor_admissions[handle.actor_id]
            private = personal_actor_contract.storage_peer(handle.actor_id)
            deletion_review = self._actor_deletion_review(admission, handle.actor_id, deletion_plan)
            if admission.get('producer_bodies') and deletion_review['intents'] and not self._actor_mixed_ready:
                raise PermissionError('actor_mixed_post_data_review_not_ready')
            fixed_review = self._actor_fixed_review(admission, handle.actor_id, deletion_review)
            batch = next(value for owner, value in self.store.ready_personal_batches() if owner == private and value["run_id"] == handle.actor_id and value["reply"] is False)
            hashes = {item["sha256"] for record in batch["records"] if record["kind"] == "note" for item in record["value"].get("attachments", [])}
            for digest in hashes:
                self.read_personal_actor_staging(registry, handle, limit=1, expected_revision=view_revision, attachment_sha256=digest)
            book = self._actor_saved_book(native_saved_book, book_source)
            plan = admission.get("commit_plan")
            if plan is None:
                plan = admission["commit_plan"] = {"token": secrets.token_hex(32), "view_revision": view_revision,
                    "after_sha256": after_hash, "book_source": book_source, "before_sequence": book["sequence"],
                    "received": {name: sum(record["kind"] == kind for record in batch["records"]) for kind, name in (("note", "notes"), ("task", "tasks"), ("notebook", "notebooks"))},
                    "received_attachments": len(hashes), "deletion_review": deletion_review, "fixed_review": fixed_review}
            elif ((plan["view_revision"], plan["after_sha256"], plan["book_source"]) != (view_revision, after_hash, book_source) or
                    plan["deletion_review"] != deletion_review or plan.get('fixed_review') != fixed_review):
                raise PermissionError("actor_commit_plan_changed")
            registry.require_current(handle)
            return {"claim_token": plan["token"], "view_revision": plan["view_revision"], "after_sha256": plan["after_sha256"], "book_persisted": False}

    def commit_personal_actor(self, registry, handle, claim_token, native_saved_book, book_source):
        with self.lock:
            registry.require_current(handle)
            admission = self.personal_actor_admissions.get(handle.actor_id)
            if (admission is None or admission["registry"] is not registry or admission["handle"] != handle or
                    not isinstance(claim_token, str) or not admission.get("commit_plan") or
                    not secrets.compare_digest(admission["commit_plan"]["token"], claim_token)):
                raise PermissionError("actor_commit_plan_unavailable")
            plan = admission["commit_plan"]
            receipt = admission.get("save_receipt")
            if receipt is None:
                book = self._actor_saved_book(native_saved_book, book_source)
                if (book_source != plan["book_source"] or book["sequence"] <= plan["before_sequence"] or book["sha256"] != plan["after_sha256"]):
                    raise PermissionError("actor_save_proof_missing")
                self.read_personal_actor_staging(registry, handle, limit=1, expected_revision=plan["view_revision"])
                review = self._actor_deletion_review(admission, handle.actor_id, plan["deletion_review"])
                if self._actor_fixed_review(admission, handle.actor_id, review) != plan.get('fixed_review'):
                    raise PermissionError('actor_fixed_review_changed')
                private = personal_actor_contract.storage_peer(handle.actor_id)
                batch = next(value for owner, value in self.store.ready_personal_batches() if owner == private and value["run_id"] == handle.actor_id and value["reply"] is False)
                owner, messages = self.store.commit_personal_batch(private, batch["message_id"], batch["commit_token"],
                    actor_intents=[(item["message_id"], item["commit_token"]) for item in review["intents"]])
                if owner != private or not messages:
                    raise PermissionError("actor_core_commit_failed")
                registry.require_current(handle)
                receipt = admission["save_receipt"] = book
            return {"book_persisted": True, "core_committed": True, "phone_persisted": False,
                "save_sequence": receipt["sequence"], "book_sha256": receipt["sha256"]}

    def queue_personal_actor_reply(self, registry, handle, claim_token, batches, sources, native_saved_book, book_source):
        with self.lock:
            registry.require_current(handle)
            admission = self.personal_actor_admissions.get(handle.actor_id)
            if (admission is None or admission["registry"] is not registry or admission["handle"] != handle or
                    not admission.get("save_receipt") or not isinstance(claim_token, str) or
                    not secrets.compare_digest(admission["commit_plan"]["token"], claim_token)):
                raise PermissionError("actor_reply_requires_commit")
            book = self._actor_saved_book(native_saved_book, book_source)
            receipt = admission["save_receipt"]
            if book_source != receipt["book_source"] or book["sequence"] < receipt["sequence"] or book["sha256"] != receipt["sha256"]:
                raise PermissionError("actor_saved_reply_changed")
            if not isinstance(batches, list) or not 1 <= len(batches) <= 4096:
                raise ValueError("invalid_actor_reply_batches")
            request = self.store.personal_run(personal_actor_contract.storage_peer(handle.actor_id), handle.actor_id)
            if not request:
                raise PermissionError("actor_request_missing")
            records = []
            for index, batch in enumerate(batches):
                validate_personal_sync_body("personal_sync.batch", batch)
                if (batch["format"] != request["format"] or batch["run_id"] != handle.actor_id or batch["reply"] is not True or
                        batch["sequence"] != index or batch["last"] is not (index == len(batches) - 1)):
                    raise ValueError("inconsistent_actor_reply")
                records.extend(batch["records"])
            aggregate_hash = records_hash(records)
            if len(records) > 100000 or any(batch["records_hash"] != aggregate_hash for batch in batches):
                raise ValueError("invalid_actor_reply_hash")
            manifest = self.current_content_scope(admission["peer"], admission["key"], admission["scope"])
            if content_scope_contract.filter_records(records, manifest) != records:
                raise PermissionError("actor_reply_outside_scope")
            descriptors = {}
            for record in records:
                if record["kind"] != "note": continue
                for item in record["value"].get("attachments", []):
                    previous = descriptors.setdefault(item["sha256"], item)
                    if (previous["size"], previous["mime"]) != (item["size"], item["mime"]):
                        raise ValueError("conflicting_actor_reply_manifest")
            if (not isinstance(sources, list) or len(sources) != len(descriptors) or
                    any(not isinstance(value, dict) or set(value) != {"sha256", "data"} for value in sources) or
                    {value["sha256"] for value in sources} != set(descriptors)):
                raise ValueError("incomplete_actor_reply_sources")
            if len(descriptors) > 256 or sum(item["size"] for item in descriptors.values()) > 50 * 1024 * 1024:
                raise RuntimeError("actor_capacity")
            decoded = []
            for value in sources:
                mime, raw = decode_attachment_data_url(value["data"])
                descriptor = descriptors[value["sha256"]]
                if mime != descriptor["mime"] or len(raw) != descriptor["size"] or hashlib.sha256(raw).hexdigest() != value["sha256"]:
                    raise ValueError("actor_reply_source_changed")
                decoded.append((descriptor, raw))
            identity = hashlib.sha256(canonical(batches)).hexdigest()
            if admission.get("reply_identity") not in (None, identity):
                raise PermissionError("actor_reply_changed")
            if not admission.get("reply_queued"):
                if len(admission["outbound"]) + len(batches) > 4096:
                    raise RuntimeError("actor_capacity")
                if admission.get("reply_identity") is not None:
                    raise RuntimeError("actor_reply_outcome_unknown")
                admission["reply_identity"] = identity
                private = personal_actor_contract.storage_peer(handle.actor_id)
                queued = self.store.queue_format2_run(admission["peer"], [("personal_sync.batch", batch, DAY_MS) for batch in batches],
                    decoded, "any", actor_run_id=handle.actor_id, storage_peer_id=private)
                staged = None
                for wire in queued:
                    kind, content = personal_actor_contract.unwrap(wire["body"])
                    staged = self.store.stage_personal_batch(private, dict(wire, kind=kind, body=content))
                if staged is None:
                    raise RuntimeError("actor_reply_staging_incomplete")
                admission["outbound"].update(wire["message_id"] for wire in queued)
                admission["reply_ids"] = [wire["message_id"] for wire in queued]
                admission["reply_count"] = len(queued); admission["reply_queued"] = True
            registry.require_current(handle)
            return {"reply_queued": True, "message_count": admission["reply_count"], "book_persisted": True,
                "phone_persisted": False, "delivery_confirmed": False}

    @staticmethod
    def _require_actor_producer_decision_set(prepared, incoming):
        expected = {proposal['proposal_id']: proposal['clock'] for body in (prepared or []) for proposal in body['proposals']}
        if not expected:
            return  # Preserve non-producer legacy review ownership.
        received = set()
        for body in incoming:
            personal_sync_contract.validate_body('personal_sync.deletion_decision', body)
            for decision in body['decisions']:
                identifier = decision['proposal_id']
                if (identifier not in expected or identifier in received or
                        decision['expected_clock'] != expected[identifier]):
                    raise PermissionError('actor_producer_decision_set_changed')
                received.add(identifier)
        if received != set(expected):
            raise PermissionError('actor_producer_decisions_incomplete')

    def begin_personal_actor_completion(self, registry, handle, claim_token, *, native_saved_book=None,
                                        native_completion_authority=None, defer_native_book=False):
        """Native controller only: queue reviewed controls after the data SaveACK.

        The live writer provider is mandatory. No caller-supplied saved Boolean,
        cached GUI name or changed book can substitute for that observation.
        """
        from magnolie_personal_actor_completion import DecisionAckCompletion
        with self.lock:
            admission = self.personal_actor_admissions.get(handle.actor_id)
            if (admission is None or admission["registry"] is not registry or admission["handle"] != handle or
                    not isinstance(claim_token, str) or not admission.get("commit_plan") or
                    not secrets.compare_digest(admission["commit_plan"]["token"], claim_token)):
                raise PermissionError("actor_completion_claim_unavailable")
            if admission.get("completion") is not None:
                registry.check_completion(handle, "read")
                return self.personal_actor_status(registry, handle)
            registry.require_current(handle)
            plan = admission["commit_plan"]
            choices = plan["deletion_review"]["choices"]
            incoming = [value for value in plan["deletion_review"]["intents"] if value["kind"] == "personal_sync.deletion_decision"]
            saved_provider = native_saved_book if native_saved_book is not None else self.native_actor_saved_book
            if (not admission.get("save_receipt") or not admission.get("phone_data_persisted") or not (choices or incoming) or
                    not callable(saved_provider)):
                raise PermissionError("actor_completion_not_ready")
            saved = self._actor_saved_book(saved_provider(), plan["book_source"])
            if saved != admission["save_receipt"]:
                raise PermissionError("actor_saved_completion_changed")
            private = personal_actor_contract.storage_peer(handle.actor_id)
            frames, queued_frames, targets, own_acks = [], [], [], []
            incoming_bodies = []
            fingerprint = registry.status(handle)["fingerprint"]
            try:
                manifest = self.current_content_scope(admission["peer"], admission["key"], admission["scope"])
                allowed = {"note":set(manifest["members"]["notes"]), "task":set(manifest["members"]["tasks"])}
                for reference in incoming:
                    original = registry.read(handle, reference["message_id"])
                    kind, body = personal_actor_contract.unwrap(original["body"])
                    if kind == content_scope_contract.DATA_KIND:
                        kind, body = content_scope_contract.unwrap(body, manifest)
                    if kind != "personal_sync.deletion_decision" or body["run_id"] != handle.actor_id:
                        raise PermissionError("actor_completion_decision_envelope_changed")
                    incoming_bodies.append(body)
                    proof = self.store.personal_decision_targets(private, body, False)
                    if proof is None:
                        raise PermissionError("actor_completion_target_proof_missing")
                    for target in proof:
                        if not (target["parent_id"] in allowed["note"] if target["kind"] == "attachment" else
                                target["kind"] in allowed and target["id"] in allowed[target["kind"]]):
                            raise PermissionError("actor_completion_target_outside_scope")
                    targets.extend(proof)
                    semantic = dict(copy.deepcopy(original), kind=kind, body=body)
                    frames.append(personal_actor_contract.wire_message(semantic, handle.actor_id))  # Reference only.
                    own_acks.append(self._actor_control_message(personal_actor_contract.ACK_KIND,
                        personal_actor_contract.ack(handle.actor_id, original["message_id"])))
                self._require_actor_producer_decision_set(admission.get('producer_bodies'), incoming_bodies)
                for start in range(0, len(choices), 32):
                    body = {"format":1, "run_id":handle.actor_id, "decision_id":str(uuid.uuid4()),
                        "decisions":[{key:copy.deepcopy(value[key]) for key in ("proposal_id", "decision", "expected_clock")}
                                     for value in choices[start:start+32]]}
                    proof = self.store.personal_decision_targets(private, body, True)
                    if proof is None:
                        raise PermissionError("actor_completion_target_proof_missing")
                    targets.extend(proof)
                    queued = self.store.queue(admission["peer"], "personal_sync.deletion_decision", body, DAY_MS, actor_run_id=handle.actor_id)
                    queued_frames.append(queued); frames.append(queued)
                def native_scope():
                    session = self.content_scope_sessions.get(admission["channel"])
                    if session is None:
                        raise PermissionError("actor_completion_scope_unavailable")
                    reference = session.current_reference((admission["peer"], admission["key"], id(admission["channel"])))
                    return self.current_content_scope(admission["peer"], admission["key"], reference)
                completion = DecisionAckCompletion(handle.actor_id, targets, frames,
                    current_authority=native_completion_authority or (lambda:self.current_actor_completion_authority(admission["peer"], fingerprint)),
                    current_scope=native_scope, current_saved_book=saved_provider,
                    persisted_controls=lambda:registry.read_completion_controls(handle), native_sent_acknowledgments=own_acks)
                registry.begin_completion(handle, completion.validator)
            except BaseException:
                for wire in queued_frames:
                    self.store.acknowledge(admission["peer"], wire["message_id"])
                raise
            admission["completion"] = completion
            admission["completion_ids"] = {wire["message_id"] for wire in queued_frames}
            admission["outbound"].update(admission["completion_ids"])
            admission["completion_native_acks"] = {wire["message_id"]:wire for wire in own_acks}
            admission["phone_data_persisted"] = True
            admission["phone_persisted"] = False
            admission["completion_deferred_controls"] = {}
            return self.personal_actor_status(registry, handle)

    def advance_personal_actor_completion(self, registry, handle):
        """Private native controller step; live GUI proof must cover this operation.

        Deferred wire ACKs are untrusted pending metadata, not persisted receipts.
        Network writes remain outside native service/SQLite guards.
        """
        from itertools import islice
        with self.lock:
            admission = self.personal_actor_admissions.get(handle.actor_id)
            if (admission is None or admission["registry"] is not registry or admission["handle"] != handle or
                    admission.get("completion") is None):
                raise PermissionError("actor_completion_not_ready")
            try:
                registry.check_completion(handle, "read")
            except PermissionError as error:
                if str(error) == "actor_completion_not_ready":
                    return self.personal_actor_status(registry, handle)
                raise
            # A filled untrusted queue is not permission for an unbounded
            # synchronous receipt-write burst. Preserve untouched originals
            # for the next explicit native operation and its fresh proof.
            pending = list(islice(admission.get("completion_deferred_controls", {}).items(), 16))
            peer = self.store.peer(admission["peer"])
            channel = admission["channel"]
        for message_id, wire in pending:
            if self._receive_personal_actor(peer, channel, wire) is True:
                with self.lock:
                    deferred = admission.get("completion_deferred_controls", {})
                    if deferred.get(message_id) == wire:
                        deferred.pop(message_id)
        with self.lock:
            if admission.get('completion_deferred_controls'):
                return self.personal_actor_status(registry, handle)  # Metadata retry only, never old decision replay.
        self._send_personal_actor_native_acknowledgments(registry, handle)
        with self.lock:
            frames = [wire for wire in self.store.pending(admission["peer"], self.connection_transports.get(admission["peer"], ""))
                if wire["message_id"] in admission.get("completion_ids", ())]
        for wire in frames:
            if wire is not None:
                self._send_personal_actor_queued(channel, admission["peer"], wire)
        return self.personal_actor_status(registry, handle)

    def _send_personal_actor_native_acknowledgments(self, registry, handle):
        """Private exact native ACK queue, never the legacy/data outbox."""
        if self.lock._is_owned():
            return
        with self.lock:
            admission = self.personal_actor_admissions.get(handle.actor_id)
            if (admission is None or admission["registry"] is not registry or admission["handle"] != handle or
                    admission.get("completion") is None or admission.get("completion_native_ack_inflight")):
                return
            acknowledgments = admission.get("completion_native_acks", {})
            if not acknowledgments:
                return
            completion = admission["completion"]
            if (admission.get('late_save_receipt', admission.get("save_receipt")) != completion.saved_book or admission.get("phone_data_persisted") is not True or
                    admission.get("phone_persisted")):
                return
            if admission.get("completion_native_ack_next", 0) > time.monotonic():
                return
            frames = list(acknowledgments.values())[:32]
            attempt = admission.get("completion_native_ack_attempts", 0)
            admission["completion_native_ack_next"] = time.monotonic() + min(30, 2 ** min(attempt, 5))
            admission["completion_native_ack_attempts"] = attempt + 1
            admission["completion_native_ack_inflight"] = True
            channel = admission["channel"]
        try:
            for wire in frames:
                with self.lock:
                    peer = self.store.sole_peer(admission["peer"])
                    if (self.personal_actor_admissions.get(handle.actor_id) is not admission or admission.get("completion") is not completion or peer is None or
                            peer["static_public"] != admission["key"] or self.connections.get(admission["peer"]) is not channel or
                            admission.get("completion_native_acks", {}).get(wire["message_id"]) != wire):
                        return
                    if wire["expires_ms"] <= now_ms():
                        self.cancel_personal_actor(registry, handle, notify=False)
                        return
                    try:
                        registry.check_completion(handle, "send", wire)
                    except PermissionError as error:
                        if str(error) != "actor_completion_not_ready":
                            self.cancel_personal_actor(registry, handle, notify=False)
                        return
                channel.send(wire)
                with self.lock:
                    peer = self.store.sole_peer(admission["peer"])
                    if (self.personal_actor_admissions.get(handle.actor_id) is not admission or admission.get("completion") is not completion or peer is None or
                            peer["static_public"] != admission["key"] or self.connections.get(admission["peer"]) is not channel):
                        return
                    try:
                        registry.check_completion(handle, "send", wire)
                    except PermissionError as error:
                        if str(error) != "actor_completion_not_ready":
                            self.cancel_personal_actor(registry, handle, notify=False)
                        return
                    completion.record_successful_acknowledgment_send(wire)
                    registry.put_completion_control(handle, wire)
                    completion.record_persisted(wire)
                    admission["completion_native_acks"].pop(wire["message_id"], None)
                    if completion.validate("finish", None) is True:
                        registry.finish_completion(handle)
                        admission["phone_persisted"] = True
                        self._record_personal_success(admission["peer"],admission["key"],handle.actor_id,"manual",channel)
        finally:
            with self.lock:
                admission["completion_native_ack_inflight"] = False

    def personal_actor_status(self, registry, handle):
        with self.lock:
            value = registry.status(handle)
            admission = self.personal_actor_admissions.get(handle.actor_id)
            if admission is not None and admission["registry"] is registry and admission["handle"] == handle:
                value.update(book_persisted=bool(admission.get("save_receipt")), reply_queued=bool(admission.get("reply_queued")),
                    deletion_book_persisted=bool(admission.get('late_save_receipt')),
                    phone_data_persisted=bool(admission.get("phone_data_persisted")),
                    phone_persisted=bool(admission.get("phone_persisted")), completion_report_queued=bool(admission.get("completion_report_id")))
                if admission.get('historical_save_claim') is not None:
                    value['historical_book_persisted'] = bool(admission.get('historical_save_receipt'))
                if admission.get("completion") is not None:
                    value.update(phone_data_persisted=bool(admission.get("phone_data_persisted")),
                        deletion_completion=admission["completion"].summary())
            return value

    def read_personal_actor_late_review(self, registry, handle, *, offset=0, limit=65536, expected_revision='', native_saved_book=None):
        """Bounded private native view; never reopens the original data namespace.

        A daemon caller must supply its operation-live native GUI writer probe.
        Complete protected decisions are required BEFORE materializing the saved
        review, so an abandoned partial read cannot stall further reception.
        """
        if (type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 65536 or
                not isinstance(expected_revision, str) or expected_revision and re.fullmatch(r'[a-f0-9]{64}', expected_revision) is None or
                offset and not expected_revision):
            raise ValueError('invalid_actor_late_review_page')
        saved_provider = native_saved_book if native_saved_book is not None else self.native_actor_saved_book
        if not callable(saved_provider):
            raise PermissionError('actor_native_saved_book_unavailable')
        with self.lock:
            admission = self.personal_actor_admissions.get(handle.actor_id)
            if (admission is None or admission['registry'] is not registry or admission['handle'] != handle or
                    admission.get('report_owner') is None or admission.get('completion') is not None):
                raise PermissionError('actor_late_review_owner_unavailable')
            waiting = admission['report_owner']
            # Replace only a native callback, never install caller book bytes or
            # retain a daemon witness after an operation-live probe expires.
            if waiting.review is not None:
                waiting.review.current_saved_book = saved_provider
            registry.check_completion(handle, 'read')
            expected = len(waiting.targets)
            if not admission.get('phone_data_persisted'):
                return {'review_ready': False, 'expected_proposals': expected}
            controls = registry.read_completion_controls(handle)
            incoming = [personal_actor_contract.unwrap(wire['body'])[1] for wire in controls if wire['kind'] == personal_actor_contract.DATA_KIND]
            try:
                self._require_actor_producer_decision_set(admission['producer_bodies'], incoming)
            except PermissionError as error:
                if str(error) == 'actor_producer_decisions_incomplete':
                    return {'review_ready': False, 'expected_proposals': expected}
                raise
            def current_scope():
                session = self.content_scope_sessions.get(admission['channel'])
                if session is None:
                    raise PermissionError('actor_completion_scope_unavailable')
                reference = session.current_reference((admission['peer'], admission['key'], id(admission['channel'])))
                return self.current_content_scope(admission['peer'], admission['key'], reference)
            review = waiting.begin_review(current_scope=current_scope, current_saved_book=saved_provider)
            view = review.review()
            projection = {'targets': waiting.targets, 'decisions': view['decisions'], 'content_scope': view['scope'],
                'decision_message_ids': sorted(view['frame_hashes']),
                'data_saved_book': waiting.data_saved_book, 'review_revision': view['revision']}
            if waiting.fixed_targets:
                projection.update(fixed_targets=view['fixed_targets'], fixed_decisions=view['fixed_decisions'],
                    fixed_decision_message_ids=sorted(view['fixed_frame_hashes']))
            raw = canonical(projection)
            if len(raw) > 4 * 1024 * 1024:
                raise RuntimeError('actor_late_review_capacity')
            revision = hashlib.sha256(raw).hexdigest()
            if expected_revision and expected_revision != revision or offset > len(raw):
                raise PermissionError('actor_late_review_revision_changed')
            registry.check_completion(handle, 'read')
            page = raw[offset:offset + limit]; next_offset = offset + len(page)
            return {'review_ready': True, 'expected_proposals': expected, 'revision': revision, 'review_revision': view['revision'],
                'total_bytes': len(raw), 'offset': offset, 'next_offset': next_offset if next_offset < len(raw) else None,
                'data_base64': base64.b64encode(page).decode('ascii'), 'deletion_book_persisted': view['book_persisted'], 'phone_persisted': False}

    def prepare_personal_actor_late_save(self, registry, handle, expected_revision, after_sha256, *, native_saved_book=None):
        with self.lock:
            page = self.read_personal_actor_late_review(registry, handle, limit=1, native_saved_book=native_saved_book)
            if not page['review_ready']:
                raise PermissionError('actor_producer_decisions_incomplete')
            admission = self.personal_actor_admissions[handle.actor_id]
            claim = admission['report_owner'].review.prepare_save(expected_revision, after_sha256)
            admission['late_claim_token'] = claim['claim_token']
            return dict(claim, deletion_book_persisted=claim['book_persisted'], phone_persisted=False)

    def confirm_personal_actor_late_save(self, registry, handle, claim_token, *, native_saved_book=None):
        """Confirm the separate actual SaveACK, then hand off metadata only.

        Retry never repeats the ordinary commit, document write or peer decision
        mutation. Incoming original frames are references, never re-enqueued.
        """
        from magnolie_personal_actor_completion import DecisionAckCompletion
        saved_provider = native_saved_book if native_saved_book is not None else self.native_actor_saved_book
        if not callable(saved_provider):
            raise PermissionError('actor_native_saved_book_unavailable')
        with self.lock:
            admission = self.personal_actor_admissions.get(handle.actor_id)
            if (admission is None or admission['registry'] is not registry or admission['handle'] != handle or
                    not isinstance(claim_token, str) or not secrets.compare_digest(admission.get('late_claim_token', ''), claim_token)):
                raise PermissionError('actor_review_save_claim_unavailable')
            waiting = admission.get('report_owner')
            if waiting is None or waiting.review is None:
                raise PermissionError('actor_late_review_owner_unavailable')
            if admission.get('completion') is not None:
                # Fresh writer proof is still mandatory on successful retries.
                admission['completion'].current_saved_book = saved_provider
                registry.check_completion(handle, 'read')
                return {'deletion_book_persisted': True, 'completion_started': True, 'phone_persisted': bool(admission.get('phone_persisted')),
                    'book_sha256': admission['late_save_receipt']['sha256'], 'save_sequence': admission['late_save_receipt']['sequence']}
            self.read_personal_actor_late_review(registry, handle, limit=1, native_saved_book=saved_provider)
            receipt = waiting.review.confirm_saved(claim_token)
            admission['late_save_receipt'] = copy.deepcopy(waiting.review.saved)
            if admission.get('late_completion') is None:
                controls = registry.read_completion_controls(handle)
                frames = [wire for wire in controls if wire['kind'] == personal_actor_contract.DATA_KIND]
                native = []
                for wire in frames:
                    kind, body = personal_actor_contract.unwrap(wire['body'])
                    if kind != 'personal_sync.deletion_decision':
                        raise PermissionError('actor_completion_decision_envelope_changed')
                    proof = self.store.personal_decision_targets(personal_actor_contract.storage_peer(handle.actor_id), body, False)
                    if proof is None:
                        raise PermissionError('actor_completion_target_proof_missing')
                    native.extend(proof)
                if sorted(native, key=lambda value: value['proposal_id']) != sorted(waiting.targets, key=lambda value: value['proposal_id']):
                    raise PermissionError('actor_completion_target_proof_changed')
                fixed_native = []
                fixed_frames = list(waiting.fixed_frames.values())
                for wire in fixed_frames:
                    kind, body = personal_actor_contract.unwrap(wire['body'])
                    if kind != 'personal_sync.deletion_decision':
                        raise PermissionError('actor_completion_decision_envelope_changed')
                    proof = self.store.personal_decision_targets(personal_actor_contract.storage_peer(handle.actor_id), body, True)
                    if proof is None:
                        raise PermissionError('actor_completion_target_proof_missing')
                    fixed_native.extend(proof)
                if sorted(fixed_native, key=lambda value: value['proposal_id']) != sorted(waiting.fixed_targets, key=lambda value: value['proposal_id']):
                    raise PermissionError('actor_completion_target_proof_changed')
                own_acks = [self._actor_control_message(personal_actor_contract.ACK_KIND,
                    personal_actor_contract.ack(handle.actor_id, wire['message_id'])) for wire in frames]
                completion = DecisionAckCompletion(handle.actor_id, native + fixed_native, frames + fixed_frames,
                    current_authority=waiting.current_authority, current_scope=waiting.review.current_scope, current_saved_book=saved_provider,
                    persisted_controls=lambda: registry.read_completion_controls(handle), native_sent_acknowledgments=own_acks, before_scope=waiting.before)
                admission['late_completion'] = completion
                admission['late_own_acks'] = own_acks
            completion = admission['late_completion']
            completion.current_saved_book = saved_provider
            # Import only the original protected peer receipts, under both the
            # still-current review owner and independently pinned final scope /
            # late SaveACK. This is not a new receive or a replay of the choice.
            # Already protected ACKs retain their original reception evidence;
            # do not reinsert them with a manufactured fresh header/TTL.
            for wire in registry.read_completion_controls(handle):
                if (wire['kind'] == personal_actor_contract.ACK_KIND and
                        wire['body']['message_id'] in waiting.fixed_frames):
                    completion.record_persisted(wire)
            registry.promote_decision_review(handle, waiting.validator, completion.validator)
            admission['completion'] = completion
            admission['completion_ids'] = set(waiting.fixed_frames)  # Incoming late decisions are references, never requeued.
            admission['completion_native_acks'] = {wire['message_id']: wire for wire in admission['late_own_acks']}
            admission['completion_deferred_controls'] = {}
            admission['phone_persisted'] = False
            return {'deletion_book_persisted': True, 'completion_started': True, 'phone_persisted': False,
                'book_sha256': receipt['book_sha256'], 'save_sequence': receipt['save_sequence']}

    def _queue_actor_completion_report(self, admission):
        if (not admission.get("reply_queued") or not admission.get("save_receipt") or admission.get("completion_report_id") or
                any(self.store.outbox_message(admission["peer"], message_id) is not None for message_id in admission["reply_ids"])):
            return
        registry, handle = admission["registry"], admission["handle"]
        registry.require_current(handle)
        private = personal_actor_contract.storage_peer(handle.actor_id)
        batch = next((value for owner, value in self.store.ready_personal_batches() if owner == private and value["run_id"] == handle.actor_id and value["reply"] is True), None)
        if batch is None: return
        aggregate = batch["messages"][-1]["body"]["records_hash"]
        files = {item["sha256"]: item for record in batch["records"] if record["kind"] == "note" for item in record["value"].get("attachments", [])}
        if any(not self.store.outgoing_attachment_complete(private, handle.actor_id, True, aggregate, digest) for digest in files): return
        fixed_review = admission['commit_plan'].get('fixed_review')
        fixed_frames = []
        if fixed_review is not None:
            fingerprint = registry.status(handle)['fingerprint']
            def source():
                registry.require_current(handle)
                return registry.current_source(admission['peer'], fingerprint)
            original_source = source()
            fixed_frames = self.store.queue_actor_fixed_decisions(admission['peer'], handle.actor_id, fixed_review['choices'],
                expected_source=original_source, saved_claim=admission['save_receipt'], current_source=source,
                current_confirmed_claim=lambda: admission['save_receipt'])
            # Retain exact identities across report/handoff SQL failure. They are
            # NOT dispatchable through this admission until its owner is bound.
            admission['fixed_frames'] = copy.deepcopy(fixed_frames)
        if len(admission["outbound"]) + len(fixed_frames) >= 4096:
            raise RuntimeError("actor_capacity")
        now = now_ms(); started = admission["start"]["created_ms"]
        report = {"format": batch["messages"][-1]["body"]["format"], "run_id": handle.actor_id, "state": "complete", "trigger": "manual", "transport": self.connection_transports[admission["peer"]],
            "sent": {name: sum(record["kind"] == kind for record in batch["records"]) for kind, name in (("note", "notes"), ("task", "tasks"), ("notebook", "notebooks"))},
            "received": admission["commit_plan"]["received"], "conflicts": 0, "attachments_omitted": 0, "oversized_skipped": 0,
            "started_ms": started, "finished_ms": max(started, now), "error": "none",
            "attachments": {"declared": len(files), "requested": len(files), "sent": len(files), "received": admission["commit_plan"]["received_attachments"],
                "reused": 0, "preserved": len(files), "failed": 0, "bytes": sum(item["size"] for item in files.values())},
            "deletions": {"pending": 0, "deleted": 0, "restored": 0, "conflicts": 0, "blocked": 0,
                "trash": {"notes": 0, "tasks": 0, "notebooks": 0, "attachments": 0}}}
        queued = self.store.queue(admission["peer"], "personal_sync.report", report, DAY_MS, actor_run_id=handle.actor_id)
        try:
            if admission.get('producer_bodies'):
                from magnolie_personal_actor_report_owner import PostDataReportOwner
                # Mixed groups need their original-choice/result-scope union;
                # do not silently reapply the already committed initial choices.
                if admission['commit_plan']['deletion_review']['intents'] and fixed_review is None:
                    raise PermissionError('actor_mixed_post_data_review_not_ready')
                if not callable(registry.completion_source):
                    raise PermissionError('actor_completion_authority_unavailable')
                fingerprint = registry.status(handle)['fingerprint']
                targets = [{key: copy.deepcopy(value[key]) for key in ('proposal_id', 'kind', 'id', 'parent_id', 'prior_hash', 'clock')}
                    for body in admission['producer_bodies'] for value in body['proposals']]
                waiting = PostDataReportOwner(handle.actor_id, targets,
                    fixed_review['before_scope'] if fixed_review is not None else self.current_content_scope(admission['peer'], admission['key'], admission['scope']), queued, admission['save_receipt'],
                    current_authority=lambda: registry.completion_source(admission['peer'], fingerprint),
                    persisted_controls=lambda: registry.read_completion_controls(handle), producer_frames=admission['producer_frames'],
                    native_fixed_targets=fixed_review['targets'] if fixed_review is not None else None, fixed_decision_frames=fixed_frames)
                registry.begin_decision_review(handle, waiting.validator)
                admission['report_owner'] = waiting
                admission['outbound'].update(wire['message_id'] for wire in fixed_frames)
            else:
                registry.require_current(handle)
        except BaseException:
            self.store.acknowledge(admission['peer'], queued['message_id'])
            raise
        admission["completion_report_id"] = queued["message_id"]; admission["outbound"].add(queued["message_id"])

    def read_personal_actor_staging(self, registry, handle, *, offset=0, limit=65536, expected_revision="", attachment_sha256=""):
        """Bounded owner-only view of existing private core staging, never GUI adoption."""
        if (type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 65536 or
                not isinstance(expected_revision, str) or expected_revision and not re.fullmatch(r"[0-9a-f]{64}", expected_revision) or
                offset and not expected_revision or not isinstance(attachment_sha256, str) or
                attachment_sha256 and (not re.fullmatch(r"[0-9a-f]{64}", attachment_sha256) or not expected_revision)):
            raise ValueError("invalid_actor_staging_read")
        with self.lock:
            registry.require_current(handle)
            admission = self.personal_actor_admissions.get(handle.actor_id)
            if admission is None or admission["registry"] is not registry or admission["handle"] != handle:
                raise PermissionError("actor_not_started")
            private = personal_actor_contract.storage_peer(handle.actor_id)
            manifest = self.current_content_scope(admission["peer"], admission["key"], admission["scope"])
            run = self.store._personal_run_record(private, handle.actor_id)
            if run is not None and run["expires_ms"] <= now_ms():
                raise PermissionError("actor_run_expired")
            batch = next((value for owner, value in self.store.ready_personal_batches()
                if owner == private and value["run_id"] == handle.actor_id and value["reply"] is False), None)
            if batch is not None and content_scope_contract.filter_records(batch["records"], manifest) != batch["records"]:
                raise PermissionError("actor_record_outside_scope")
            intents = [{key: value[key] for key in ("kind", "body", "pending_message_id", "commit_token")}
                for owner, value in self.store.ready_personal_domains()
                if owner == private and value["body"]["run_id"] == handle.actor_id]
            value = {"content_scope": manifest, "request": run["body"] if run is not None else None, "batch": None if batch is None else {
                "message_id": batch["message_id"], "commit_token": batch["commit_token"],
                "records_hash": batch["messages"][-1]["body"]["records_hash"], "records": batch["records"]},
                "intents": intents}
            raw = canonical(value)
            revision = hashlib.sha256(raw).hexdigest()
            if expected_revision and expected_revision != revision:
                raise PermissionError("actor_staging_changed")
            descriptor = None
            if attachment_sha256:
                descriptor = next((item for record in (batch["records"] if batch else []) if record["kind"] == "note"
                    for item in record["value"].get("attachments", []) if item["sha256"] == attachment_sha256), None)
                if descriptor is None:
                    raise PermissionError("actor_attachment_manifest_missing")
                import io
                with io.BytesIO() as sink:
                    if not self.store.verify_incoming_attachment(private, handle.actor_id, False,
                            batch["messages"][-1]["body"]["records_hash"], attachment_sha256, sink):
                        raise ValueError("actor_attachment_unavailable")
                    raw = sink.getvalue()
            if offset > len(raw):
                raise ValueError("invalid_actor_staging_offset")
            end = min(len(raw), offset + limit)
            registry.require_current(handle)
            result = {"revision": revision, "total_bytes": len(raw), "offset": offset, "next_offset": end if end < len(raw) else None,
                "batch_ready": batch is not None, "data_base64": base64.b64encode(raw[offset:end]).decode("ascii")}
            if descriptor is not None:
                result.update(attachment_sha256=attachment_sha256, mime=descriptor["mime"])
            return result

    def _receive_personal_actor(self, peer, channel, payload):
        with self.lock:
            body = payload.get('body')
            run = body.get('run_id') if isinstance(body, dict) else None
            admission = self.personal_actor_admissions.get(run) if isinstance(run, str) else None
            if (admission is None or admission['peer'] != peer['device_id'] or admission['key'] != peer['static_public'] or
                    admission['channel'] is not channel or self.connections.get(peer['device_id']) is not channel):
                return
        # The original handler rechecks admission under its own monitor. This
        # lease records only actual processing, never a stored live actor flag.
        with self._tray_sync_work():
            return self._receive_personal_actor_active(peer, channel, payload)

    def _receive_personal_actor_active(self, peer, channel, payload):
        reply = None
        with self.lock:
            body = payload.get("body")
            run = body.get("run_id") if isinstance(body, dict) else None
            admission = self.personal_actor_admissions.get(run) if isinstance(run, str) else None
            if (admission is None or admission["peer"] != peer["device_id"] or admission["key"] != peer["static_public"] or
                    admission["channel"] is not channel or self.connections.get(peer["device_id"]) is not channel):
                return
            registry, handle = admission["registry"], admission["handle"]
            try:
                completion = admission.get("completion")
                if completion is not None:
                    if payload.get("kind") != personal_actor_contract.ACK_KIND:
                        return  # This terminal lane cannot stage new content.
                    personal_actor_contract.validate_ack(body)
                    if completion.expects_native_acknowledgment(body["message_id"]):
                        # The peer cannot attest to this endpoint's own send.
                        # Ignore it without retiring the valid native owner.
                        return True
                    try:
                        registry.put_completion_control(handle, payload)
                        completion.record_persisted(payload)
                        if body["status"] in ("accepted", "duplicate"):
                            self.store.acknowledge(peer["device_id"], body["message_id"])
                        if completion.validate("finish", None) is True:
                            registry.finish_completion(handle)
                            admission["phone_persisted"] = True
                            self._record_personal_success(admission["peer"],admission["key"],handle.actor_id,"manual",channel)
                    except (PermissionError, sqlite3.Error) as error:
                        from magnolie_personal_actor_completion import NativeBookProofPending
                        deferred = admission.get("completion_deferred_controls")
                        if isinstance(error, sqlite3.Error):
                            # This exact expected peer ACK may already have been
                            # durably sent by Notes. Retain only untrusted bounded
                            # metadata; Advance repeats all native owner/save/
                            # scope/TTL gates before protected receipt adoption.
                            proof = completion.validate('put', payload)
                            if proof is False:
                                raise PermissionError('actor_completion_source_changed')
                            if proof is None:
                                try:
                                    completion.current_saved_book()
                                except NativeBookProofPending:
                                    pass  # Preserve only the existing operation-live GUI-proof deferral.
                                else:
                                    raise PermissionError('actor_completion_not_ready')
                            deferred = admission.setdefault('completion_deferred_controls', {})
                        else:
                            if deferred is None or str(error) != "actor_completion_not_ready":
                                raise
                            try:
                                completion.current_saved_book()
                            except NativeBookProofPending:
                                pass  # Exact ACK was checked before the pending GUI proof.
                            else:
                                raise
                        identity = payload["message_id"]
                        if identity in deferred and deferred[identity] != payload:
                            raise ValueError("actor_frame_conflict")
                        if identity not in deferred and (len(deferred) >= 256 or
                                sum(len(canonical(value)) for value in deferred.values()) + len(canonical(payload)) > 1024 * 1024):
                            return
                        deferred[identity] = copy.deepcopy(payload)
                        return
                    return True
                if admission.get('historical_save_claim') is not None:
                    # Prepared historical owner is already data-closed, but has
                    # no actual SaveACK/terminal handoff yet. Delayed start ACKs
                    # or new data must neither cancel its valid native writer
                    # claim nor enter raw/content staging or count as receipts.
                    return True
                waiting = admission.get('report_owner')
                if waiting is not None:
                    # Only metadata accepted by the exact pre-report owner;
                    # never feed the old data namespace or ordinary GUI stagers.
                    registry.put_completion_control(handle, payload)
                    if payload['kind'] == personal_actor_contract.ACK_KIND and body['status'] in ('accepted', 'duplicate'):
                        self.store.acknowledge(peer['device_id'], body['message_id'])
                        if body['message_id'] == admission.get('completion_report_id'):
                            admission['phone_data_persisted'] = True
                            admission['phone_persisted'] = False
                    return True  # Decision storage is NOT a successful decision ACK.
                try:
                    registry.require_current(handle)
                except PermissionError:
                    self.cancel_personal_actor(registry, handle, notify=False)
                    return
                if payload["kind"] == personal_actor_contract.ACK_KIND:
                    personal_actor_contract.validate_ack(body)
                    if body["message_id"] not in admission["outbound"]:
                        return
                    registry.put(handle, payload)
                    queued = self.store.outbox_message(peer["device_id"], body["message_id"])
                    if (queued is not None and queued.get("kind") == personal_actor_contract.DATA_KIND and
                            queued["body"]["run_id"] == run and body["status"] in {"accepted", "duplicate"}):
                        self.store.acknowledge(peer["device_id"], body["message_id"])
                        if body["message_id"] == admission.get("completion_report_id"):
                            admission["phone_data_persisted"] = True
                            admission["phone_persisted"] = (not bool(admission.get("commit_plan", {}).get("deletion_review", {}).get("intents")) and
                                not bool(admission.get('producer_bodies')))
                    self._queue_actor_completion_report(admission)
                    return  # No ACK of an actor ACK and no ordinary queue/GUI handling.
                if payload["kind"] != personal_actor_contract.DATA_KIND:
                    return
                kind, content = personal_actor_contract.unwrap(body)
                manifest = self.current_content_scope(peer["device_id"], peer["static_public"], admission["scope"])
                if kind == content_scope_contract.DATA_KIND:
                    kind, content = content_scope_contract.unwrap(content, manifest)
                if kind not in ("personal_sync.request", "personal_sync.batch", "personal_sync.report", "personal_sync.attachment_chunk",
                        "personal_sync.attachment_request", "personal_sync.attachment_result",
                        "personal_sync.deletion_proposals", "personal_sync.deletion_decision"):
                    return
                if kind == "personal_sync.request" and (content.get("format") not in (3, 14) or content.get("trigger") != "manual"):
                    raise ValueError("invalid_actor_request")
                if kind == "personal_sync.request" and content["format"] == 14 and any(
                        not supports_personal_format(peer, name, 14) for name in personal_sync_grants_needed(kind, content)):
                    raise ValueError("actor_format_not_negotiated")
                if kind == "personal_sync.batch" and len(content_scope_contract.filter_records(content["records"], manifest)) != len(content["records"]):
                    raise PermissionError("actor_record_outside_scope")
                storage_peer = personal_actor_contract.storage_peer(run)
                if kind in PERSONAL_DELETION_KINDS:
                    current_peer = self.store.sole_peer(peer["device_id"])
                    settings = self.store.shared_settings(peer["device_id"], peer["static_public"])
                    if (current_peer is None or settings is None or shared_sync_contract.effective(settings)["skip_deletions"] or
                            current_peer.get("local_grants", {}).get("grants", {}).get("personal_deletions_sync") is not True or
                            current_peer.get("grants", {}).get("grants", {}).get("personal_deletions_sync") is not True or
                            not self.store.personal_run(storage_peer, run)):
                        raise PermissionError("actor_deletions_not_authorized")
                    if kind == "personal_sync.deletion_proposals":
                        allowed = {"note": set(manifest["members"]["notes"]), "task": set(manifest["members"]["tasks"])}
                        for item in content["proposals"]:
                            valid = item["parent_id"] in allowed["note"] if item["kind"] == "attachment" else \
                                item["kind"] in allowed and item["id"] in allowed[item["kind"]]
                            if not valid:
                                self._quarantine_personal_actor_incoming_targets(registry, handle, payload)
                                return  # Origin only: NO raw/data staging, save or success ACK.
                    else:
                        kinds = self.store.personal_decision_kinds(storage_peer, content, False)
                        if not kinds or any(value not in {"note", "task", "attachment"} for value in kinds):
                            raise PermissionError("actor_deletion_proposal_missing")
                descriptor = None
                if kind in {"personal_sync.attachment_request", "personal_sync.attachment_result"}:
                    if content["reply"] is not True:
                        raise ValueError("actor_reply_required")
                    outgoing = next((aggregate for owner, aggregate in self.store.ready_personal_batches()
                        if owner == storage_peer and aggregate["run_id"] == run and aggregate["reply"] is True and
                        aggregate["messages"][-1]["body"].get("records_hash") == content["records_hash"]), None)
                    if outgoing is None or content_scope_contract.filter_records(outgoing["records"], manifest) != outgoing["records"]:
                        raise PermissionError("actor_attachment_manifest_missing")
                    declared = {item["sha256"]: item for record in outgoing["records"] if record["kind"] == "note"
                        for item in record["value"].get("attachments", [])}
                    wants = content["wants"] if kind == "personal_sync.attachment_request" else [{"sha256": content["sha256"]}]
                    for want in wants:
                        if want["sha256"] not in declared:
                            raise PermissionError("actor_attachment_manifest_missing")
                        total = (declared[want["sha256"]]["size"] + CHUNK_RAW - 1) // CHUNK_RAW
                        if any(end > total for start, end in want.get("ranges", [])):
                            raise ValueError("actor_attachment_range_invalid")
                if kind == "personal_sync.attachment_chunk":
                    # Reuse the native aggregate's authenticated manifest, never sender metadata.
                    for owner, aggregate in self.store.ready_personal_batches():
                        if (owner != storage_peer or aggregate["run_id"] != run or
                                aggregate["reply"] != content["reply"] or
                                aggregate["messages"][-1]["body"].get("records_hash") != content["records_hash"]):
                            continue
                        if content_scope_contract.filter_records(aggregate["records"], manifest) != aggregate["records"]:
                            raise PermissionError("actor_attachment_outside_scope")
                        descriptor = next((item for record in aggregate["records"] if record["kind"] == "note"
                            for item in record["value"].get("attachments", []) if item["sha256"] == content["sha256"]), None)
                        if descriptor is not None:
                            break
                    if descriptor is None:
                        raise ValueError("actor_attachment_manifest_missing")
                registry.put(handle, payload)
                semantic = dict(payload, kind=kind, body=content)
                if kind == "personal_sync.request":
                    self.store.remember_personal_run(storage_peer, content, claimed_expires_ms=payload["expires_ms"])
                elif kind == "personal_sync.batch":
                    aggregate = self.store.stage_personal_batch(storage_peer, semantic)
                    if aggregate is not None:
                        self._queue_actor_attachment_requests(admission, aggregate)
                elif kind == "personal_sync.report":
                    pass  # The authenticated raw report is retained; it is not a saved-book assertion.
                elif kind == "personal_sync.attachment_chunk":
                    self.store.stage_incoming_attachment(storage_peer, run, content["reply"], content["records_hash"],
                        content["sha256"], descriptor["size"], descriptor["mime"], content["index"],
                        base64.b64decode(content["data"], validate=True), "any", payload["expires_ms"], descriptor["attachment_id"])
                    self._queue_actor_attachment_result(admission, content)
                elif kind == "personal_sync.attachment_request":
                    produced = admission.setdefault("attachment_produced", set())
                    for digest, index, raw in self.store.requested_attachment_chunks(storage_peer, run, True,
                            content["records_hash"], content["wants"], self.connection_transports[peer["device_id"]]):
                        identity = (payload["message_id"], digest, index)
                        if identity in produced:
                            continue
                        if len(admission["outbound"]) >= 4096:
                            raise RuntimeError("actor_capacity")
                        chunk = dict(format=2, run_id=run, reply=True, records_hash=content["records_hash"],
                            sha256=digest, index=index, data=base64.b64encode(raw).decode("ascii"))
                        queued = self.store.queue(peer["device_id"], "personal_sync.attachment_chunk", chunk, DAY_MS, actor_run_id=run)
                        admission["outbound"].add(queued["message_id"])
                        produced.add(identity)
                elif kind == "personal_sync.attachment_result":
                    if content["state"] == "complete":
                        self.store.complete_outgoing_attachment(storage_peer, run, True, content["records_hash"], content["sha256"])
                    self._queue_actor_completion_report(admission)
                elif kind in PERSONAL_DELETION_KINDS:
                    if kind == "personal_sync.deletion_proposals":
                        self.store.remember_personal_proposal_kinds(storage_peer, content, False)
                    self.store.stage_personal_domain(storage_peer, semantic)
                    registry.require_current(handle)
                    return  # A deletion intent receives no success ACK before native book commit.
                if admission.get('report_owner') is None:
                    registry.require_current(handle)
                else:
                    registry.check_completion(handle, 'read')
                reply = self._actor_control_message(personal_actor_contract.ACK_KIND,
                    personal_actor_contract.ack(run, payload["message_id"]))
            except (PermissionError, ValueError, TypeError, KeyError, RuntimeError, OSError, sqlite3.Error):
                return
        if reply is not None:
            channel.send(reply)

    def _queue_actor_attachment_requests(self, admission, aggregate):
        handle = admission["handle"]
        registry = admission["registry"]
        registry.require_current(handle)
        body = aggregate["messages"][-1]["body"]
        identity = (body["reply"], body["records_hash"])
        requests = admission.setdefault("attachment_requests", {})
        descriptors = {}
        for record in aggregate["records"]:
            if record["kind"] != "note":
                continue
            for item in record["value"].get("attachments", []):
                previous = descriptors.setdefault(item["sha256"], item)
                if (previous["size"], previous["mime"]) != (item["size"], item["mime"]):
                    raise ValueError("conflicting_actor_attachment_manifest")
        for digest, descriptor in sorted(descriptors.items()):
            total = (descriptor["size"] + CHUNK_RAW - 1) // CHUNK_RAW
            for start in range(0, total, 8):
                end = min(start + 8, total)
                part = identity + (digest, start, end)
                if part in requests:
                    continue
                # The existing Notes producer serves at most eight chunks per request.
                # Each queued control must therefore describe a complete bounded window.
                if len(admission["outbound"]) >= 4096:
                    raise RuntimeError("actor_capacity")
                request = {"format": 2, "run_id": handle.actor_id, "reply": body["reply"],
                    "records_hash": body["records_hash"], "wants": [{"sha256": digest, "ranges": [[start, end]]}]}
                wire = self.store.queue(admission["peer"], "personal_sync.attachment_request", request, 60000, actor_run_id=handle.actor_id)
                admission["outbound"].add(wire["message_id"])
                requests[part] = wire["message_id"]
        registry.require_current(handle)

    def _queue_actor_attachment_result(self, admission, content):
        handle = admission["handle"]
        admission["registry"].require_current(handle)
        identity = (content["reply"], content["records_hash"], content["sha256"])
        completed = admission.setdefault("attachment_results", {})
        if identity in completed:
            return
        class Discard:
            def write(self, raw): return len(raw)
        if not self.store.verify_incoming_attachment(personal_actor_contract.storage_peer(handle.actor_id), handle.actor_id,
                content["reply"], content["records_hash"], content["sha256"], Discard()):
            return
        result = {"format": 2, "run_id": handle.actor_id, "reply": content["reply"], "records_hash": content["records_hash"],
            "sha256": content["sha256"], "state": "complete", "error": "none"}
        wire = self.store.queue(admission["peer"], "personal_sync.attachment_result", result, 60000, actor_run_id=handle.actor_id)
        admission["outbound"].add(wire["message_id"])
        completed[identity] = wire["message_id"]
        admission["registry"].require_current(handle)

    def _send_personal_actor_queued(self, channel, peer_id, message, *, native_saved_book=None):
        # Ordinary callers can be inside their legacy guard; the next native due
        # pass will claim this frame outside that guard instead of writing there.
        if self.lock._is_owned():
            return False
        with self.lock:
            body = message.get("body", {})
            admission = self.personal_actor_admissions.get(body.get("run_id"))
            if (admission is None or admission["peer"] != peer_id or admission["channel"] is not channel or
                    self.connections.get(peer_id) is not channel or message.get("kind") != personal_actor_contract.DATA_KIND or
                    message.get("message_id") not in admission["outbound"]):
                return False
            registry, handle = admission["registry"], admission["handle"]
            if admission.get('historical_save_claim') is not None and admission.get('completion') is None:
                return False  # A prepared writer invocation is not a SaveACK or send capability.
            if any(wire['body']['message_id'] == message['message_id'] for wire in admission.get('completion_deferred_controls', {}).values()):
                return False  # An exact peer ACK is awaiting metadata adoption, not another decision send.
            producer = message['message_id'] in admission.get('producer_ids', ())
            waiting = admission.get('report_owner')
            post_data = waiting is not None and admission.get('completion') is None
            fixed = waiting is not None and message['message_id'] in waiting.fixed_frames
            def check_post_data_send():
                if fixed:
                    registry.check_decision_control_send(handle, message)
                else:
                    registry.check_decision_report_send(handle, message)
            saved_provider = native_saved_book if native_saved_book is not None else self.native_actor_saved_book
            # Daemon has intentionally NO permanent writer callback. Generated
            # proposal frames wait for an operation-live native dispatch proof.
            try:
                if producer and (not admission.get('start_dispatched') or not callable(saved_provider) or saved_provider() != admission.get('producer_book')):
                    return False
                if producer and not self.store.personal_run(personal_actor_contract.storage_peer(handle.actor_id), handle.actor_id):
                    return False
                if admission.get("completion") is not None:
                    registry.check_completion(handle, "send", message)
                elif admission.get('report_owner') is not None:
                    check_post_data_send()
                else:
                    registry.require_current(handle)
                if message != self.store.outbox_message(peer_id, message["message_id"]) or message["expires_ms"] <= now_ms():
                    return False
                self.store.mark_attempt(peer_id, message["message_id"])
                if admission.get("completion") is not None:
                    registry.check_completion(handle, "send", message)
                elif admission.get('report_owner') is not None:
                    check_post_data_send()
                else:
                    registry.require_current(handle)
                if producer and saved_provider() != admission.get('producer_book'):
                    return False
            except PermissionError as error:
                if (admission.get("completion") is not None or admission.get('report_owner') is not None) and str(error) == "actor_completion_not_ready":
                    return False
                self.cancel_personal_actor(registry, handle, notify=False)
                return False
            except (ValueError, RuntimeError, KeyError):
                return False
        channel.send(message)
        if post_data:
            with self.lock:
                if (self.personal_actor_admissions.get(handle.actor_id) is not admission or
                        self.connections.get(peer_id) is not channel or admission.get('report_owner') is not waiting or
                        admission.get('completion') is not None):
                    raise PermissionError('actor_report_dispatch_outcome_unknown')
                check_post_data_send()
                if fixed:
                    waiting.record_successful_fixed_decision_send(message)
        return True

    def cancel_personal_actor(self, registry, handle, *, notify=True):
        with self.lock:
            result = registry.cancel(handle)
            admission = (self.personal_actor_admissions.pop(handle.actor_id, None) if notify else
                self.personal_actor_admissions.get(handle.actor_id))
            dispatch = None
            if admission is not None and admission["handle"] == handle and admission["registry"] is registry:
                for message_id in admission["outbound"]:
                    queued = self.store.outbox_message(admission["peer"], message_id)
                    if queued is not None and queued.get("kind") == personal_actor_contract.DATA_KIND and queued["body"]["run_id"] == handle.actor_id:
                        self.store.acknowledge(admission["peer"], message_id)
                peer = self.store.sole_peer(admission["peer"])
                if (notify and peer and peer["static_public"] == admission["key"] and
                        self.connections.get(admission["peer"]) is admission["channel"]):
                    dispatch = (admission["channel"], self._actor_control_message(
                        personal_actor_contract.CANCEL_KIND, personal_actor_contract.cancel(handle.actor_id)))
        if dispatch is not None:
            dispatch[0].send(dispatch[1])
        return dict(result, cancel_dispatch_started=dispatch is not None)

    def _actor_channel_source(self, channel):
        source = self.actor_source_channels.get(channel)
        if source is None:
            source = {"nonce": uuid.uuid4().hex, "own": None, "own_revision": 0}
            self.actor_source_channels[channel] = source
        return source

    def current_actor_source(self, peer_id, expected_fingerprint, native_book_source=None):
        return self._current_actor_revision(peer_id, expected_fingerprint, native_book_source)

    def current_actor_completion_authority(self, peer_id, expected_fingerprint, native_book_source=None):
        """Native receipt correlation only; never an actor data/source revision.

        Requires the same fully current control and assembled scope evidence as
        normal admission, but domain-separates the non-scope authority snapshot.
        A receipt still needs its exact saved claim and expected new scope.
        """
        return self._current_actor_revision(peer_id, expected_fingerprint, native_book_source, completion_only=True)

    def _current_actor_revision(self, peer_id, expected_fingerprint, native_book_source=None, *, completion_only=False):
        """Native adapter only. Book identity must come from the real native owner, never MCP JSON.

        The controller must acquire its book/source guard before the service/SQLite guard.
        The book callback must not synchronously call a GUI main loop from a receiver thread.
        """
        native_book_source = native_book_source if native_book_source is not None else self.native_actor_book_source
        if not callable(native_book_source):
            return None
        with self.lock:
            peer = self.store.sole_peer(peer_id)
            channel = self.connections.get(peer_id)
            local = desktop_capabilities()["items"]
            if (not self.enabled or self.stop_event.is_set() or not peer or peer.get("state") != "paired" or
                    not channel or self.connection_transports.get(peer_id) not in ("wifi", "bluetooth") or
                    not isinstance(expected_fingerprint, str) or
                    fingerprint(unb64(peer["static_public"], 32)).upper() != expected_fingerprint.upper() or
                    not personal_actor_contract.supported(local, peer.get("capabilities", {}).get("items", {})) or
                    not self._content_scope_authorized(peer, channel)):
                return None
            settings = self.store.shared_settings(peer_id, peer["static_public"])
            shared = self.shared_sessions.get(channel)
            scope = self.content_scope_sessions.get(channel)
            if (settings is None or not shared or shared.get("owner") != (peer_id, peer["static_public"]) or
                    shared.get("sent") != settings or shared.get("received") != settings or scope is None):
                return None
            try:
                reference = scope.current_reference((peer_id, peer["static_public"], id(channel)))
                book = native_book_source()
                if not isinstance(book, str) or re.fullmatch(r"[0-9a-f]{64}", book) is None:
                    return None
                channel_source = self._actor_channel_source(channel)
                if channel_source["own"] is not True:
                    return None
                snapshot = {"profile": os.path.realpath(self.store.database_path), "book": book,
                    "peer": peer_id, "key": peer["static_public"], "channel": channel_source["nonce"],
                    "own_revision": channel_source["own_revision"], "generation": self._generation,
                    "transport": self.connection_transports.get(peer_id), "settings": settings,
                    "scope": reference, "local_capabilities": local,
                    "remote_capabilities": peer.get("capabilities"), "local_grants": peer.get("local_grants"),
                    "remote_grants": peer.get("grants"), "own": {key:value for key,value in peer.get("personal_sync", {}).items()
                        if key!="last_success"}}
                if completion_only:
                    del snapshot["scope"]
                    snapshot["purpose"] = "actor_terminal_receipt_only"
                revision = hmac.new(self._mcp_revision_key, canonical(snapshot), hashlib.sha256).hexdigest()
                return revision if native_book_source() == book else None
            except (PermissionError, ValueError, TypeError):
                return None

    def read_personal_actor_scope(self, peer_id, expected_fingerprint, expected_source, offset=0, limit=128, *, native_book_source=None):
        """Native pre-admission read; no owner, cache, wire/public MCP endpoint.

        Caller holds its native book guard. Every page requires the same live
        peer/key/channel/grants/book/scope pin, not a persisted manifest claim.
        """
        with self.lock:
            if (not isinstance(expected_source, str) or re.fullmatch(r'[a-f0-9]{64}', expected_source) is None or
                    self.current_actor_source(peer_id, expected_fingerprint, native_book_source) != expected_source):
                raise PermissionError('actor_source_changed')
            peer = self.store.sole_peer(peer_id)
            channel = self.connections.get(peer_id)
            session = self.content_scope_sessions.get(channel)
            if peer is None or session is None:
                raise PermissionError('actor_source_changed')
            reference = session.current_reference((peer_id, peer['static_public'], id(channel)))
            manifest = self.current_content_scope(peer_id, peer['static_public'], reference)
            page = content_scope_contract.read_page(manifest, offset, limit)
            local = desktop_capabilities()['items']
            record_format = next((value for value in (14, 3) if all(
                supports_personal_format(peer, name, value) and value in local.get(name, {}).get('versions', [])
                for name in ('personal_notes_sync', 'personal_tasks_sync'))), None)
            if record_format is None:
                raise PermissionError('actor_record_format_unavailable')
            settings = self.store.shared_settings(peer_id, peer['static_public'])
            if settings is None:
                raise PermissionError('actor_source_changed')
            page['baseline'] = {'record_format': record_format,
                'propagate_deletions': shared_sync_contract.effective(settings)['skip_deletions'] is False and
                    peer.get('local_grants', {}).get('grants', {}).get('personal_deletions_sync') is True and
                    peer.get('grants', {}).get('grants', {}).get('personal_deletions_sync') is True}
            if (self.current_actor_source(peer_id, expected_fingerprint, native_book_source) != expected_source or
                    self.connections.get(peer_id) is not channel):
                raise PermissionError('actor_source_changed')
            page['sourceRevision'] = expected_source
            return page

    def _scoped_data_manifest(self, peer_id, kind, body, channel=None):
        if kind == "personal_sync.deletion_decision":
            return None  # Acknowledges a prior proposal; physical membership already changed.
        if not isinstance(body, dict) or not body.get("run_id"):
            return None
        peer = self.store.sole_peer(peer_id)
        if not peer:
            return None
        reference = self.store.scoped_run_reference(peer_id, peer["static_public"], body["run_id"])
        if reference is None:
            return None
        if kind not in content_scope_contract.DATA_KINDS:
            raise PermissionError("Scoped runs do not transmit deletion decisions.")
        if channel is not None and self.connections.get(peer_id) is not channel:
            raise PermissionError("Scoped data connection changed.")
        manifest = self.current_content_scope(peer_id, peer["static_public"], reference)
        if kind == "personal_sync.batch":
            allowed = {"note": set(manifest["members"]["notes"]), "task": set(manifest["members"]["tasks"])}
            if any(record.get("kind") in allowed and record.get("id") not in allowed[record["kind"]]
                   for record in body.get("records", [])):
                raise PermissionError("Record outside current phone membership.")
        if kind == "personal_sync.deletion_proposals":
            settings = self.store.shared_settings(peer_id, peer["static_public"])
            if settings is None or shared_sync_contract.effective(settings)["skip_deletions"]:
                raise PermissionError("Deletion transfer is disabled.")
            allowed = {"note": set(manifest["members"]["notes"]), "task": set(manifest["members"]["tasks"])}
            for item in body.get("proposals", []):
                valid = item.get("parent_id") in allowed["note"] if item.get("kind") == "attachment" else \
                    item.get("kind") in allowed and item.get("id") in allowed[item["kind"]]
                if not valid:
                    raise PermissionError("Deletion outside the current phone collection.")
        return manifest

    def _time_control_source(self, peer_id, expected_fingerprint, action="read"):
        peer = self.store.sole_peer(peer_id)
        channel = self.connections.get(peer_id)
        local = desktop_capabilities()["items"].get("personal_tasks_sync", {})
        remote = (peer or {}).get("capabilities", {}).get("items", {}).get("personal_tasks_sync", {})
        if (not self.enabled or self.stop_event.is_set() or not peer or peer.get("state") != "paired" or
                not isinstance(expected_fingerprint, str) or fingerprint(unb64(peer["static_public"], 32)).upper() != expected_fingerprint.upper() or
                not local.get("available") or time_control_contract.VERSION not in local.get("versions", []) or
                not remote.get("available") or time_control_contract.VERSION not in remote.get("versions", []) or
                not self._time_controls_ready(peer, channel) or not self.personal_sync_available()):
            return None
        policies = self.store.time_settings(peer_id)
        session = self._time_session(peer, channel)
        if (not policies.get("local") or not policies.get("remote") or session["sent"] != policies["local"] or session["received"] != policies["remote"] or
                policies["local"].get("enabled") is not True or policies["remote"].get("enabled") is not True):
            return None
        shared = self.store.shared_settings(peer_id, peer["static_public"])
        if action != "read" and shared is not None and shared_sync_contract.effective(shared)["time_mode"] == "phone_import":
            return None
        source = {"profile": os.path.realpath(self.store.database_path), "peer": peer_id, "key": peer["static_public"],
            "channel": self._actor_channel_source(channel)["nonce"], "generation": self._generation,
            "transport": self.connection_transports.get(peer_id), "own": peer.get("personal_sync"), "policies": policies,
            "capabilities": peer.get("capabilities"), "grants": peer.get("grants"), "local_grants": peer.get("local_grants"), "shared": shared}
        return hmac.new(self._mcp_revision_key, canonical(source), hashlib.sha256).hexdigest()

    def request_time_control(self, peer_id, expected_fingerprint, body, expected_source=None, cancelled=None):
        time_control_contract.validate_request(body)
        request_id = body["request_id"]; action = body["action"]
        with self.lock:
            now = time.monotonic()
            self.time_control_retired = {key: until for key, until in self.time_control_retired.items() if until > now}
            source = self._time_control_source(peer_id, expected_fingerprint, action)
            if source is None or expected_source is not None and source != expected_source:
                raise PermissionError("timer_source_changed")
            if len(self.time_control_requests) >= 8 or len(self.time_control_retired) + len(self.time_control_requests) >= 128:
                raise RuntimeError("timer_control_busy")
            if request_id in self.time_control_requests or request_id in self.time_control_retired:
                raise PermissionError("timer_request_reused")
            peer = self.store.sole_peer(peer_id); channel = self.connections[peer_id]
            wire = self._actor_control_message(time_control_contract.REQUEST, body)
            if len(canonical(wire)) > time_control_contract.MAX_WIRE: raise ValueError("timer_request_too_large")
            entry = {"peer": peer_id, "key": peer["static_public"], "channel": channel, "fingerprint": expected_fingerprint,
                "action": action, "operation_id": body["operation_id"], "source": source, "deadline": now + 15,
                "event": threading.Event(), "result": None, "error": None, "message_id": wire["message_id"], "cancelled": False}
            self.time_control_requests[request_id] = entry
        try:
            if cancelled is not None and cancelled.is_set(): raise PermissionError("timer_cancelled")
            channel.send(wire)
            while not entry["event"].wait(0.05):
                if cancelled is not None and cancelled.is_set(): raise PermissionError("timer_cancelled_after_dispatch")
                if time.monotonic() >= entry["deadline"]: raise TimeoutError("timer_control_timeout_after_dispatch")
            with self.lock:
                if (entry["cancelled"] or cancelled is not None and cancelled.is_set() or entry["error"] or
                        self._time_control_source(peer_id, expected_fingerprint, action) != source or self.connections.get(peer_id) is not channel):
                    raise PermissionError("timer_source_changed_after_dispatch")
                return {"report": copy.deepcopy(entry["result"]), "source_revision": source, "dispatch_started": True}
        finally:
            with self.lock:
                self.time_control_requests.pop(request_id, None)
                self.time_control_retired[request_id] = max(time.monotonic(), entry["deadline"]) + 660

    def cancel_time_control(self, peer_id, expected_fingerprint, request_id):
        with self.lock:
            entry = self.time_control_requests.get(request_id)
            owned = (entry is not None and entry["peer"] == peer_id and
                    fingerprint(unb64(entry["key"], 32)).upper() == str(expected_fingerprint).upper())
            if owned:
                entry["cancelled"] = True; entry["result"] = None; entry["event"].set()
            return {"request_id": request_id, "cancel_requested": owned, "remote_recall_confirmed": False}

    def _receive_time_control_report(self, peer, channel, payload):
        try:
            if (set(payload) != {"type", "v", "message_id", "kind", "created_ms", "expires_ms", "body"} or payload["type"] != "message" or payload["kind"] != time_control_contract.REPORT or
                    type(payload["v"]) is not int or payload["v"] != 1 or not valid_uuid(payload["message_id"], 4) or
                    not valid_timestamp(payload["created_ms"]) or not valid_timestamp(payload["expires_ms"]) or
                    not 0 < payload["expires_ms"] - payload["created_ms"] <= 60000 or payload["expires_ms"] <= now_ms() or
                    payload["created_ms"] > now_ms() + CLOCK_SKEW_MS or len(canonical(payload)) > time_control_contract.MAX_WIRE):
                return
            body = time_control_contract.validate_report(payload["body"])
            with self.lock:
                entry = self.time_control_requests.get(body["request_id"])
                if (entry is None or entry["result"] is not None or entry["cancelled"] or time.monotonic() >= entry["deadline"] or
                        (entry["peer"], entry["key"], entry["channel"], entry["operation_id"]) !=
                        (peer["device_id"], peer["static_public"], channel, body["operation_id"]) or
                        self._time_control_source(entry["peer"], entry["fingerprint"], entry["action"]) != entry["source"]):
                    return
                entry["result"] = copy.deepcopy(body); entry["event"].set()
        except (ValueError, TypeError, KeyError, PermissionError):
            return

    def _time_supported(self, peer):
        remote = peer.get("capabilities", {}).get("items", {}).get("personal_tasks_sync", {})
        return (time_sync_contract.VERSION in desktop_capabilities()["items"]["personal_tasks_sync"]["versions"]
                and remote.get("available") is True and time_sync_contract.VERSION in remote.get("versions", []))

    def _time_controls_ready(self, peer, channel):
        if peer["device_id"] in getattr(self.store, "time_policy_failed", set()):
            return False
        if channel is None or self.connections.get(peer["device_id"]) is not channel:
            return False
        controls = self._note_controls_for(channel)
        personal = peer.get("personal_sync", {})
        return (self._time_supported(peer) and personal.get("own_device") is True and personal.get("remote_own_device") is True
            and controls.get("capabilities.update") == peer.get("capabilities")
            and controls.get("grants.update") == peer.get("grants")
            and controls.get("personal_sync.settings") == {"format": 1, "own_device": True})

    def _time_session(self, peer, channel):
        owner = (peer["device_id"], peer["static_public"])
        session = self.time_sessions.setdefault(channel, {"owner": owner, "sent": None, "received": None})
        if session["owner"] != owner:
            raise PermissionError("Time session identity changed.")
        return session

    def _time_allowed(self, peer_id, body, outgoing=False, channel=None):
        peer = self.store.sole_peer(peer_id)
        channel = channel or self.connections.get(peer_id)
        if not peer or not self._time_controls_ready(peer, channel) or not self.personal_sync_available():
            return False
        try:
            policy = self.store.time_settings(peer_id)
            session = self._time_session(peer, channel)
            local, remote = policy.get("local"), policy.get("remote")
            if local is None or remote is None or session["sent"] != local or session["received"] != remote:
                return False
            if body.get("trigger") == "auto_wifi" and self.connection_transports.get(peer_id) != "wifi":
                return False
            if outgoing and body.get("entries") and not self.store.time_records_export_allowed(peer):
                return False
            return time_sync_contract.allowed(body, remote if outgoing else local, local if outgoing else remote,
                True, True, True, [7], [7])
        except (RuntimeError, PermissionError):
            return False

    def _queue_time_settings(self, peer_id, channel=None, force=False):
        peer = self.store.sole_peer(peer_id)
        channel = channel or self.connections.get(peer_id)
        if not peer or not self._time_controls_ready(peer, channel):
            return
        policy = self.store.time_settings(peer_id)
        local = policy.get("local")
        if local is None:
            local = time_sync_contract.new_settings()
            self.store.set_time_settings(peer_id, local)
        session = self._time_session(peer, channel)
        if force or session["sent"] != local:
            self.store.remove_kind(peer_id, time_sync_contract.SETTINGS)
            message = self.store.queue(peer_id, time_sync_contract.SETTINGS, local, DAY_MS)
            self._send_message(channel, peer_id, message)

    def set_time_sync(self, peer_id, enabled):
        with self.lock:
            peer = self.store.sole_peer(peer_id)
            if type(enabled) is not bool or not peer or enabled and not self._time_supported(peer):
                raise ValueError("Time synchronization is not supported.")
            if enabled and not peer.get("personal_sync", {}).get("own_device"):
                raise PermissionError("Time synchronization requires an own device.")
            local = self.store.time_settings(peer_id, allow_failed=True).get("local")
            if local and local["enabled"] == enabled and peer_id not in getattr(self.store, "time_policy_failed", set()):
                return
            self.store.set_time_settings(peer_id, time_sync_contract.new_settings(enabled, local["revision"] + 1 if local else 1))
            self._queue_time_settings(peer_id, force=True)
        self.callback("status", self.report())

    def _pause_time(self, peer_id):
        policies = self.store.time_settings(peer_id, allow_failed=True)
        local = policies.get("local")
        if local:
            self.store.set_time_settings(peer_id, time_sync_contract.new_settings(False, local["revision"] + 1))
        self.store.purge_time(peer_id)
        self.store.remove_kind(peer_id, time_sync_contract.SETTINGS)

    def time_status(self, peer_id):
        peer = self.store.sole_peer(peer_id)
        if not peer:
            return {"supported": False, "ready": False}
        try:
            policies = self.store.time_settings(peer_id, allow_failed=True)
            ready = False
            if policies.get("local") and policies.get("remote"):
                ready = self._time_allowed(peer_id, time_sync_contract.request_body(policies["local"], policies["remote"]), outgoing=True)
            return dict(policies, supported=self._time_supported(peer), ready=ready)
        except RuntimeError:
            return {"supported": self._time_supported(peer), "ready": False}

    def send_time_records(self, peer_id, entries, calendar=None, trigger="manual"):
        with self.lock:
            policies = self.store.time_settings(peer_id)
            header = time_sync_contract.request_body(policies.get("local"), policies.get("remote"), trigger)
            if not self._time_allowed(peer_id, dict(header, entries=entries), outgoing=True):
                raise PermissionError("Time synchronization is not permitted.")
            packets = time_sync_contract.batches(policies["local"], policies["remote"], entries, calendar, trigger)
            if trigger == "manual" and self.connection_transports.get(peer_id) == "bluetooth":
                self.store.supersede_wifi_time(peer_id)
            messages = [self.store.queue(peer_id, time_sync_contract.BATCH, body, DAY_MS,
                "wifi_only" if trigger == "auto_wifi" else "any") for body in packets]
            channel = self.connections.get(peer_id)
            if channel:
                for message in messages:
                    self._send_message(channel, peer_id, message)
            return [message["message_id"] for message in messages]

    def commit_time_sync(self, peer_id, message_id, token, success):
        with self.lock:
            channel = self.connections.get(peer_id)
            if success is not True or channel is None:
                return False
            with self._tray_sync_work():
                committed = self.store.commit_time_batch(peer_id, message_id, token,
                    lambda message: self._time_allowed(peer_id, message["body"], channel=channel))
                if committed:
                    channel.send({"type": "ack", "message_id": message_id, "status": "accepted", "error": "none"})
                return committed

    def _desktop_features_supported(self, peer):
        remote = peer.get("capabilities", {}).get("items", {}).get("personal_tasks_sync", {})
        return (6 in desktop_capabilities()["items"]["personal_tasks_sync"]["versions"] and
                remote.get("available") is True and 6 in remote.get("versions", []))

    def _queue_desktop_features(self, peer_id, channel=None):
        peer = self.store.sole_peer(peer_id)
        channel = channel or self.connections.get(peer_id)
        if (not peer or not channel or not self._desktop_features_supported(peer) or
                self._note_controls_for(channel).get("capabilities.update") != peer.get("capabilities")):
            return
        personal = peer.get("personal_sync", {})
        if not personal.get("own_device") or not personal.get("remote_own_device"):
            return
        body = self.store.desktop_features()
        if body:
            message = self.store.queue(peer_id, personal_sync_contract.DESKTOP_FEATURES_KIND, body, DAY_MS)
            self._send_message(channel, peer_id, message)

    def set_desktop_features(self, custom_tab, tree):
        with self.lock:
            previous = self.store.desktop_features()
            current = self.store.set_desktop_features(custom_tab, tree)
            if previous == current:
                return
            for peer in self.store.peers:
                if not custom_tab:
                    self.store.remove_kind(peer["device_id"], "personal_sync.custom_batch")
                    self.store.remove_kind(peer["device_id"], "personal_sync.custom_request")
                self._queue_desktop_features(peer["device_id"])
        self.callback("status", self.report())

    def _note_supported(self, peer):
        remote = peer.get("capabilities", {}).get("items", {}).get("personal_notes_sync", {})
        return (5 in desktop_capabilities()["items"]["personal_notes_sync"]["versions"] and
                remote.get("available") is True and 5 in remote.get("versions", []))

    def note_status(self, peer_id):
        peer = self.store.sole_peer(peer_id)
        if not peer:
            return {"supported": False, "importing": False, "ready": False}
        try:
            settings = self.store.note_settings(peer_id)
            return dict(settings, supported=self._note_supported(peer),
                importing=self._note_importing(peer_id),
                ready=self._note_ready(peer_id))
        except RuntimeError:
            return {"supported": self._note_supported(peer), "importing": True, "ready": False}

    def _note_importing(self, peer_id):
        peer = self.store.peer(peer_id)
        common = self.store.shared_settings(peer_id, peer["static_public"]) if peer and peer.get("state") == "paired" else None
        if common is not None:
            return shared_sync_contract.effective(common)["content_mode"] == "phone_import"
        settings = self.store.note_settings(peer_id)
        return personal_sync_contract.note_import_mode(settings.get("local"), settings.get("remote"))

    def _note_controls_for(self, channel):
        if channel is None:
            return {}
        try:
            return self.note_controls.get(channel, {})
        except TypeError:
            # A transport without connection-scoped evidence cannot authorize
            # notes, but must not break unrelated phone-status reporting.
            return {}

    def _note_ready(self, peer_id, channel=None):
        peer = self.store.sole_peer(peer_id)
        if not peer:
            return False
        if self.store.shared_settings(peer_id, peer["static_public"]) is not None:
            return self.shared_settings_ready(peer_id)
        channel = channel or self.connections.get(peer_id)
        controls = self._note_controls_for(channel)
        expected = {"capabilities.update": peer.get("capabilities"), "grants.update": peer.get("grants"),
                    "personal_sync.settings": {"format": 1, "own_device": peer.get("personal_sync", {}).get("remote_own_device", False)}}
        if any(controls.get(kind) != body for kind, body in expected.items()):
            return False
        try:
            settings = self.store.note_settings(peer_id)
            if not self._note_supported(peer):
                return not personal_sync_contract.note_import_mode(settings.get("local"), settings.get("remote"))
            session = self.note_sessions.get(channel)
            return session is not None and session.ready(settings.get("local"), settings.get("remote"))
        except RuntimeError:
            return False

    def _observe_note_control(self, peer, channel, kind, body):
        if kind not in {"capabilities.update", "grants.update", "personal_sync.settings"}:
            return
        if kind == "personal_sync.settings":
            validate_personal_sync_body(kind, body)
            if peer.get("state") != "paired":
                return
            body = {"format": 1, "own_device": True}
        expected = ({"format": 1, "own_device": peer.get("personal_sync", {}).get("remote_own_device", False)}
                    if kind == "personal_sync.settings" else peer.get("capabilities" if kind == "capabilities.update" else "grants"))
        if body == expected:
            try:
                with self.lock:
                    source = self._actor_channel_source(channel)
                    source.setdefault("call_peer", (peer["device_id"], peer["static_public"]))
                    if kind == "personal_sync.settings" and source["own"] is not body["own_device"]:
                        source["own"] = body["own_device"]
                        source["own_revision"] += 1
                self.note_controls.setdefault(channel, {})[kind] = json.loads(json.dumps(body))
                self._queue_time_settings(peer["device_id"], channel)
                self._queue_shared_settings(peer["device_id"], channel)
            except TypeError:
                return

    def _queue_note_settings(self, peer_id, channel=None, force=False):
        peer = self.store.sole_peer(peer_id)
        if not peer or not self._note_supported(peer):
            return
        if shared_sync_contract.supported(desktop_capabilities()["items"], peer.get("capabilities", {}).get("items", {})):
            return
        channel = channel or self.connections.get(peer_id)
        if not channel or self._note_controls_for(channel).get("capabilities.update") != peer.get("capabilities"):
            return
        settings = self.store.note_settings(peer_id)
        local = settings.get("local") or personal_sync_contract.note_settings()
        local = personal_sync_contract.note_settings_echo(local, settings.get("remote"))
        if local != settings.get("local"):
            self.store.set_note_settings(peer_id, local)
        channel = channel or self.connections.get(peer_id)
        session = self.note_sessions.get(channel) if channel else None
        if force or session is None or session.sent != local:
            message = self.store.queue(peer_id, personal_sync_contract.NOTE_MODE_KIND, local, DAY_MS)
            if channel:
                self._send_message(channel, peer_id, message)

    def set_note_mode(self, peer_id, mode, expected_fingerprint=None, expected_revision=None):
        with self.lock:
            if expected_fingerprint is not None:
                state = self.mcp_notes_settings(peer_id, expected_fingerprint)
                if expected_revision != state["revision"]:
                    raise ValueError("phone_control_conflict")
                if state["shared"]["supported"] or state["shared"]["initialized"] or not state["note_direction"]["supported"]:
                    raise PermissionError("shared_settings_required")
            peer = self.store.sole_peer(peer_id)
            if not peer or not self._note_supported(peer):
                raise RuntimeError("Note direction is not supported.")
            settings = json.loads(json.dumps(peer.get("note_sync", {})))
            current = settings.get("local")
            if current and current["mode"] == mode and peer_id not in getattr(self.store, "note_policy_failed", set()):
                return
            policy = personal_sync_contract.note_settings(mode, current["revision"] + 1 if current else 1,
                settings.get("remote", {}).get("epoch", ""))
            self.store.set_note_settings(peer_id, policy)
            self.store.purge_personal_modules(peer_id, {"notes"})
            self._queue_note_settings(peer_id, force=True)
        self.callback("status", self.report())

    def _single_item_run(self, peer_id, kind, body):
        request = body if kind == "personal_sync.request" else self.store.personal_run(peer_id, body.get("run_id", ""))
        return isinstance(request.get("send_item"), dict)

    def _note_direction_allowed(self, peer_id, kind, body, outgoing):
        if kind in ("personal_sync.deletion_proposals", "personal_sync.deletion_decision"):
            peer = self.store.sole_peer(peer_id)
            if self._uses_scoped_content(peer):
                if not self._content_scope_ready_controls(peer, self.connections.get(peer_id)):
                    return False
                if kind == "personal_sync.deletion_proposals":
                    return outgoing and self._scoped_data_manifest(peer_id, kind, body) is not None
                return not outgoing and self.store.scoped_run_reference(peer_id, peer["static_public"], body.get("run_id", "")) is not None and \
                    all(item.get("decision") == "delete" for item in body.get("decisions", []))
        if self._single_item_run(peer_id, kind, body):
            peer = self.store.sole_peer(peer_id)
            if not self._content_scope_ready_controls(peer, self.connections.get(peer_id)):
                return False
            if kind != "personal_sync.request" or outgoing:
                return True
            manifest = self._scoped_data_manifest(peer_id, kind, body)
            selected = body["send_item"]
            return body["format"] == 14 and manifest is not None and selected["id"] in manifest["members"]["notes" if selected["kind"] == "note" else "tasks"]
        if self._scoped_data_manifest(peer_id, kind, body) is not None:
            return True
        peer = self.store.sole_peer(peer_id)
        common = self.store.shared_settings(peer_id, peer["static_public"]) if peer else None
        if common is not None:
            if not self.shared_settings_ready(peer_id):
                raise RuntimeError("Shared preference agreement is pending.")
            if shared_sync_contract.effective(common)["content_mode"] == "phone_scope":
                return False
        kinds = self.store.personal_decision_kinds(peer_id, body, outgoing) if kind == "personal_sync.deletion_decision" else None
        return personal_sync_contract.note_direction_allowed("desktop", outgoing, kind, body,
            self._note_importing(peer_id), kinds)

    def _note_policy_error(self, peer_id, kind, body, outgoing, channel=None):
        try:
            if kind in PERSONAL_DATA_KINDS and body.get("run_id"):
                run = self.store._personal_run_record(peer_id, body["run_id"])
                if run and "connection_authority" in run:
                    peer = self.store.sole_peer(peer_id)
                    reader = channel if channel is not None else self.connections.get(peer_id)
                    self._connection_run_authority(peer, reader, run)
            if kind in ("personal_sync.deletion_proposals", "personal_sync.deletion_decision") and self._uses_scoped_content(self.store.sole_peer(peer_id)):
                return None if self._note_direction_allowed(peer_id, kind, body, outgoing) else "not_granted"
            if self._single_item_run(peer_id, kind, body):
                return None if self._note_direction_allowed(peer_id, kind, body, outgoing) else "not_granted"
            if self._scoped_data_manifest(peer_id, kind, body, channel) is not None:
                return None
            peer = self.store.sole_peer(peer_id)
            if self._uses_scoped_content(peer):
                return "not_granted"
            if peer and self.store.shared_settings(peer_id, peer["static_public"]) is not None and not self.shared_settings_ready(peer_id):
                return "temporary_failure"
            if peer and not self._note_supported(peer) and not self.store.note_settings(peer_id):
                return None  # Existing pre-V5 consent contract remains unchanged.
            kinds = self.store.personal_decision_kinds(peer_id, body, outgoing) if kind == "personal_sync.deletion_decision" else None
            if personal_sync_contract.note_message_uses_notes(kind, body, kinds) and not self._note_ready(peer_id, channel):
                return "temporary_failure"
            if not self._note_direction_allowed(peer_id, kind, body, outgoing):
                return "not_granted"
        except PermissionError:
            return "not_granted"
        except RuntimeError:
            return "temporary_failure"
        return None

    @staticmethod
    def _custom_settings(enabled, revision):
        value = {"format": 4, "scope": "custom", "enabled": enabled,
                 "revision": revision, "epoch": str(uuid.uuid4())}
        validate_custom_body("personal_sync.custom_settings", value)
        return value

    def _custom_allowed(self, peer_id, kind, body, outgoing=False):
        if peer_id in getattr(self, "custom_save_failed", set()):
            return False
        peer = self.store.sole_peer(peer_id)
        if not peer or not self._custom_supported(peer):
            return False
        custom = peer.get("custom_sync", {})
        if kind == "personal_sync.custom_settings":
            return not outgoing or body == custom.get("local")
        shared = self.store.shared_settings(peer_id, peer["static_public"])
        if shared is not None and shared_sync_contract.effective(shared)["custom_enabled"] is False:
            return False
        if self.store.desktop_features().get("custom_tab") is False:
            return False
        personal = peer.get("personal_sync", {})
        return custom_scope_allowed(custom.get("remote" if outgoing else "local"),
            custom.get("local" if outgoing else "remote"), [4], [4],
            personal.get("own_device"), personal.get("remote_own_device"),
            body.get("sender_epoch"), body.get("receiver_epoch"),
            body.get("sender_revision"), body.get("receiver_revision"))

    def _save_custom(self, peer, custom):
        previous = peer.get("custom_sync")
        recovering = peer["device_id"] in getattr(self, "custom_save_failed", set())
        peer["custom_sync"] = custom
        try:
            self.store.save_peers()
        except Exception:
            safe = dict(previous or {})
            for side in ("local", "remote"):
                if custom.get(side) and not custom[side]["enabled"]:
                    safe[side] = custom[side]
            peer["custom_sync"] = safe
            self.custom_save_failed = getattr(self, "custom_save_failed", set()) | {peer["device_id"]}
            raise
        if recovering and custom.get("local") and self._custom_supported(peer):
            self.store.remove_kind(peer["device_id"], "personal_sync.custom_settings")
            self.store.queue(peer["device_id"], "personal_sync.custom_settings", custom["local"], DAY_MS)
        self.custom_save_failed = getattr(self, "custom_save_failed", set()) - {peer["device_id"]}

    def _pause_custom(self, peer_id):
        with self.lock:
            peer = self.store.peer(peer_id)
            if not peer:
                return
            custom = dict(peer.get("custom_sync", {}))
            if custom.get("local"):
                custom["local"] = self._custom_settings(False, custom["local"]["revision"] + 1)
                self._save_custom(peer, custom)
                self.store.remove_kind(peer_id, "personal_sync.custom_batch")
                self.store.remove_kind(peer_id, "personal_sync.custom_settings")
                if self._custom_supported(peer):
                    self.store.queue(peer_id, "personal_sync.custom_settings", custom["local"], DAY_MS)

    def send_custom_sync(self, peer_id, kind, body):
        validate_custom_body(kind, body)
        with self.lock:
            peer = self.store.sole_peer(peer_id)
            if not peer or not self._custom_supported(peer) or kind == "personal_sync.custom_request":
                raise RuntimeError("Custom synchronization is not supported.")
            if kind == "personal_sync.custom_settings":
                custom = dict(peer.get("custom_sync", {}))
                changed = custom.get("local") != body
                custom["local"] = accept_custom_settings(custom.get("local"), body)
                self._save_custom(peer, custom)
                if changed or not body["enabled"]:
                    self.store.remove_kind(peer_id, "personal_sync.custom_batch")
                self.store.remove_kind(peer_id, kind)
            elif not self._custom_allowed(peer_id, kind, body, outgoing=True):
                raise RuntimeError("Custom synchronization is not permitted.")
            policy = "wifi_only" if body.get("trigger") == "auto_wifi" else "any"
            message = self.store.queue(peer_id, kind, body, DAY_MS, policy)
            channel = self.connections.get(peer_id)
            if channel:
                self._send_message(channel, peer_id, message)
        self.callback("status", self.report())
        return message["message_id"]

    def set_personal_sync(self, peer_id, own_device, auto_wifi=False, expected_fingerprint=None, expected_revision=None):
        with self.lock:
            if expected_fingerprint is not None:
                state = self.mcp_notes_settings(peer_id, expected_fingerprint)
                if expected_revision != state["revision"]:
                    raise ValueError("phone_control_conflict")
                values = state["shared"]["values"]
                auto_wifi = (values["auto_mode"] == "wifi") if values is not None else state["auto_wifi"]
            return self._set_personal_sync(peer_id, own_device, auto_wifi)

    def set_personal_sync_mode(self, peer_id, auto_wifi, skip_deletions, expected_fingerprint=None, expected_revision=None):
        if type(auto_wifi) is not bool or type(skip_deletions) is not bool:
            raise ValueError("invalid synchronization mode")
        with self.lock:
            if expected_fingerprint is not None:
                state = self.mcp_notes_settings(peer_id, expected_fingerprint)
                if expected_revision != state["revision"]:
                    raise ValueError("phone_control_conflict")
                if state["shared"]["supported"] or state["shared"]["initialized"]:
                    raise PermissionError("shared_settings_required")
            peer = self.store.sole_peer(peer_id)
            if not peer or peer.get("state") != "paired":
                raise RuntimeError("Das Telefon ist nicht gekoppelt.")
            previous = json.loads(json.dumps(peer))
            grants = json.loads(json.dumps(peer["local_grants"]))
            grants["revision"] = self.store.next_revision("grants.update")
            grants["grants"].update(personal_notes_sync=True, personal_tasks_sync=True,
                                   personal_deletions_sync=not skip_deletions)
            personal = dict(peer["personal_sync"], own_device=True, auto_wifi=auto_wifi)
            if not peer["personal_sync"].get("own_device"):
                grants["grants"]["selected_notifications_readonly"] = True
                peer.setdefault("call_audio", {"prefer_pc": True})
            peer["local_grants"], peer["personal_sync"] = grants, personal
            try:
                self.store.save_peers()
            except Exception:
                peer.clear(); peer.update(previous)
                raise
            if skip_deletions:
                self.store.purge_personal_deletion_wire(peer_id)
            self.store.remember_initial_skip_deletions(peer_id, skip_deletions)
            for kind, body in (("grants.update", grants),
                               ("personal_sync.settings", {"format": 1, "own_device": True})):
                self.store.remove_kind(peer_id, kind)
                message = self.store.queue(peer_id, kind, body, DAY_MS)
                channel = self.connections.get(peer_id)
                if channel:
                    self._send_message(channel, peer_id, message)
            self._queue_desktop_features(peer_id)
        self.callback("status", self.report())

    def _set_personal_sync(self, peer_id, own_device, auto_wifi=False):
        peer = self.store.peer(peer_id)
        if not peer or peer.get("state") != "paired":
            raise RuntimeError("Das Telefon ist nicht gekoppelt.")
        if self.store.sole_peer(peer_id) is None:
            raise RuntimeError("Mehrere Magnolie-Notes-Telefone sind gespeichert. Entfernen Sie alle bis auf eines.")
        if not own_device:
            raise NotImplementedError("Die Gerätebestätigung ergibt sich aus der abgeschlossenen Kopplung; ändern Sie die Synchronisierungseinstellungen oder entkoppeln Sie das Gerät.")
        previous = peer.get("personal_sync", {})
        if own_device and not previous.get("own_device"):
            # Only a new own-phone confirmation gets the new default. Existing
            # installations wait for the GUI's explicit legacy preference migration.
            peer.setdefault("call_audio", {"prefer_pc": True})
        peer["personal_sync"] = {"own_device": bool(own_device),
            "remote_own_device": True,
            "auto_wifi": bool(auto_wifi) if own_device else False,
            "last_report": previous.get("last_report", {}),
            **({"last_success":previous["last_success"]} if "last_success" in previous else {})}
        self.store.save_peers()
        self.store.remove_kind(peer_id, "personal_sync.settings")
        self.store.queue(peer_id, "personal_sync.settings",
                         {"format": 1, "own_device": bool(own_device)}, DAY_MS)
        self._queue_desktop_features(peer_id)
        self.callback("status", self.report())

    def _record_personal_success(self, peer_id, static_public, run_id, trigger, channel):
        # Called after native actor completion or exchange of a confirmed report ACK.
        # An unbound incoming report, queueing and failed attempts cannot record success.
        try:
            with self.lock:
                if self.connections.get(peer_id) is not channel:
                    return False
                changed = self.store.remember_personal_success(peer_id, static_public, run_id, trigger, now_ms())
            return changed
        except (OSError, ValueError, RuntimeError, sqlite3.Error):
            return False # A display-metadata failure cannot roll back a completed data run.

    def send_personal_sync(self, peer_id, kind, body, trigger="manual"):
        with self.lock:
            return self._send_personal_sync(peer_id, kind, body, trigger)

    def _send_personal_sync(self, peer_id, kind, body, trigger="manual"):
        if kind in time_sync_contract.KINDS:
            if not isinstance(body, dict):
                raise ValueError("invalid time bridge payload")
            if kind == time_sync_contract.SETTINGS:
                if set(body) != {"enabled"}:
                    raise ValueError("invalid time settings choice")
                self.set_time_sync(peer_id, body["enabled"])
                return None
            time_sync_contract.validate(kind, body, True)
            if not self._time_allowed(peer_id, body, outgoing=True):
                raise PermissionError("Time synchronization is not permitted.")
            trigger = body["trigger"]
            if kind == time_sync_contract.BATCH and trigger == "manual" and self.connection_transports.get(peer_id) == "bluetooth":
                self.store.supersede_wifi_time(peer_id)
            if kind == time_sync_contract.REQUEST:
                self.store.remove_kind(peer_id, time_sync_contract.REQUEST)
            message = self.store.queue(peer_id, kind, body, DAY_MS, "wifi_only" if trigger == "auto_wifi" else "any")
            channel = self.connections.get(peer_id)
            if channel:
                self._send_message(channel, peer_id, message)
            return message["message_id"]
        if kind in CUSTOM_KINDS:
            return self.send_custom_sync(peer_id, kind, body)
        if kind not in PERSONAL_DATA_KINDS:
            raise ValueError("invalid personal sync kind")
        body = dict(body)
        attachment_sources = body.pop("_attachment_sources", [])
        validate_personal_sync_body(kind, body)
        if not self._note_direction_allowed(peer_id, kind, body, True):
            raise RuntimeError("Note direction does not permit this message.")
        peer = self.store.peer(peer_id)
        needed = personal_sync_grants_needed(kind, body)
        local = (peer or {}).get("local_grants", {}).get("grants", {})
        remote = (peer or {}).get("grants", {}).get("grants", {})
        if not needed:
            needed = {name for name in ("personal_notes_sync", "personal_tasks_sync")
                      if local.get(name) and remote.get(name)}
        if (not peer or peer.get("state") != "paired"
                or self.store.sole_peer(peer_id) is None
                or not peer.get("personal_sync", {}).get("own_device")
                or not peer.get("personal_sync", {}).get("remote_own_device")
                or not needed or any(not local.get(name) or not remote.get(name) for name in needed)):
            raise RuntimeError("Persoenlicher Sync ist nicht beidseitig freigegeben.")
        format = body.get("format", 1)
        if format >= 2 and "personal_notes_sync" in needed and negotiated_personal_notes_format(peer) < 2:
            raise RuntimeError("Attachment-Format 2 wird von der Gegenstelle nicht unterstützt.")
        if format in (3, 14) and any(not supports_personal_format(peer, name, format) for name in needed):
            raise RuntimeError("Personal-Sync-Format 3 wurde nicht ausgehandelt.")
        if kind == "personal_sync.request":
            trigger = body["trigger"]
            if trigger == "auto_wifi" and self.store.active_auto_run(peer_id):
                raise RuntimeError("Ein automatischer Personal-Sync-Lauf ist bereits aktiv.")
        else:
            run = self.store.personal_run(peer_id, body["run_id"])
            if kind in {"personal_sync.batch", "personal_sync.report"} and format != run.get("format", 1):
                raise ValueError("conflicting personal sync format")
            if kind == "personal_sync.batch":
                personal_sync_contract.validate_selected_records(run, body["records"])
            if run.get("trigger") not in {"manual", "auto_wifi"}:
                raise RuntimeError("Unbekannte Personal-Sync-Transportpolicy.")
            trigger = run["trigger"]
            if kind == "personal_sync.report" and body["trigger"] != trigger:
                raise RuntimeError("Widersprüchlicher Personal-Sync-Trigger.")
        ttl = 60 * 60 * 1000 if kind == "personal_sync.request" else DAY_MS
        policy = "wifi_only" if trigger == "auto_wifi" else "any"
        descriptors = {}
        if kind == "personal_sync.batch" and format >= 2:
            _check_attachment_manifest(body["records"], descriptors)
        if attachment_sources:
            if kind != "personal_sync.batch" or format < 2:
                raise ValueError("attachment sources require format 2 batch")
            if (not isinstance(attachment_sources, list) or len(attachment_sources) > MAX_ATTACHMENTS
                    or any(not isinstance(item, dict) or set(item) != {"sha256", "data"}
                           for item in attachment_sources)):
                raise ValueError("invalid attachment sources")
            seen = set()
            for source in attachment_sources:
                descriptor = descriptors.get(source["sha256"])
                if not descriptor or source["sha256"] in seen:
                    raise ValueError("attachment source is not in batch manifest")
                mime, raw = decode_attachment_data_url(source["data"])
                if (mime != descriptor["mime"] or len(raw) != descriptor["size"]
                        or hashlib.sha256(raw).hexdigest() != descriptor["sha256"]):
                    raise ValueError("attachment source changed after snapshot")
                self.store.stage_outgoing_attachment(peer_id, body["run_id"], body["reply"],
                    body["records_hash"], descriptor["sha256"], mime, raw, policy,
                    now_ms() + DAY_MS, descriptor["attachment_id"])
                seen.add(source["sha256"])
        if kind == "personal_sync.report" and body.get("format", 1) >= 2 and self.store.has_outgoing_attachments(
                peer_id, body["run_id"]):
            self.store.hold_personal_report(peer_id, body)
            return ""
        message = (self.store.queue_deletion_decision(peer_id, body, ttl, policy)
                   if kind == "personal_sync.deletion_decision" else
                   self.store.queue(peer_id, kind, body, ttl, policy,
                                    remember_request=kind == "personal_sync.request"))
        if kind == "personal_sync.request" and trigger == "auto_wifi":
            self.store.set_active_auto_run(peer_id, body["run_id"])
        if kind == "personal_sync.report" and body["state"] in {
                "complete", "partial", "blocked", "failed"}:
            self.store.finish_auto_run(peer_id, body["run_id"])
        channel = self.connections.get(peer_id)
        current_transport = self.connection_transports.get(peer_id)
        if channel and (policy == "any" or current_transport == "wifi"):
            self._send_message(channel, peer_id, message)
        return message["message_id"]

    def send_personal_sync_run(self, peer_id, request, batches, sources, trigger="manual", report=None):
        with self.lock:
            return self._send_personal_sync_run(peer_id, request, batches, sources, trigger, report)

    def _gui_connection_scope(self, peer, channel):
        if not peer or not self._content_scope_ready_controls(peer, channel):
            raise PermissionError("Connection automation is waiting for the phone collection.")
        binding = (peer["device_id"], peer["static_public"], id(channel))
        session = self.content_scope_sessions.get(channel)
        if session is None:
            raise PermissionError("Connection automation is waiting for the phone collection.")
        return session.current_reference(binding)

    def _gui_connection_saved_book(self):
        if callable(self.native_connection_saved_book):
            saved = self.native_connection_saved_book()
            return self._actor_saved_book(saved, saved["book_source"] if saved else None)
        if not callable(self.native_actor_book_source) or not callable(self.native_actor_saved_book):
            raise PermissionError("Connection automation requires the native book owner.")
        return self._actor_saved_book(self.native_actor_saved_book(), self.native_actor_book_source())

    def _gui_connection_offer(self, peer, channel):
        capabilities = getattr(channel, "last_capabilities", None)
        if not peer or not capabilities or not personal_sync_contract.auto_connection_supported(
                capabilities["items"], peer.get("capabilities", {}).get("items", {})):
            raise PermissionError("Connection automation has not been advertised on this reader.")
        if self.stop_event.is_set() or not callable(self.native_actor_book_source) or not callable(self.native_actor_saved_book):
            raise PermissionError("Connection automation requires the native book owner.")
        # Both endpoints order the same authenticated UUIDs. The lower ID
        # starts; the other endpoint can receive immediately without a race.
        if self.store.identity["device_id"] >= peer["device_id"]:
            raise PermissionError("Connection automation is waiting for the elected initiator.")
        reference = self._gui_connection_scope(peer, channel)
        names = ("personal_notes_sync", "personal_tasks_sync")
        format = next((version for version in (14, 3) if all(
            version in capabilities["items"][name]["versions"] and supports_personal_format(peer, name, version)
            for name in names)), None)
        if format is None:
            raise PermissionError("Connection automation has no common scoped format.")
        authority = self._connection_automation_authority(peer, channel, {
            "format": format, "trigger": personal_sync_contract.AUTO_CONNECTION_TRIGGER, "modules": ["notes", "tasks"]})
        if channel in self.gui_connection_started or self.store.active_auto_run(
                peer["device_id"], connection_authority=authority):
            raise PermissionError("Connection automation already started on this reader.")
        return authority, format, reference

    def gui_connection_start_ready(self, peer_id):
        with self.lock:
            try:
                self._gui_connection_offer(self.store.sole_peer(peer_id), self.connections.get(peer_id))
                return True
            except PermissionError:
                return False

    def prepare_gui_connection_start(self, peer_id, expected_fingerprint):
        """Capture the local GUI owner's current reader, scope and saved book."""
        with self.lock:
            peer, channel = self.store.sole_peer(peer_id), self.connections.get(peer_id)
            if not peer or fingerprint(unb64(peer["static_public"], 32)) != expected_fingerprint:
                raise PermissionError("Connection automation pairing changed.")
            authority, format, reference = self._gui_connection_offer(peer, channel)
            manifest = self.current_content_scope(peer_id, peer["static_public"], reference)
            capabilities = channel.last_capabilities
            saved = self._gui_connection_saved_book()
            now = time.monotonic()
            plan = self.gui_connection_starts.get(channel)
            if (plan is None or plan.deadline <= now or plan.authority != authority or plan.reference != reference
                    or plan.capabilities != capabilities or plan.format != format
                    or plan.saved_book["book_source"] != saved["book_source"]):
                plan = NativeConnectionStart(authority, reference, saved, copy.deepcopy(capabilities),
                                             str(uuid.uuid4()), secrets.token_hex(32), format, now + 30)
                self.gui_connection_starts[channel] = plan
            return {"token": plan.token, "run_id": plan.run_id, "format": plan.format,
                    "transport": self.connection_transports[peer_id], "scope": manifest}

    def start_gui_connection_run(self, peer_id, token, saved_hash, request, batches, sources):
        """Consume one native plan only with the original reader and current saved bytes."""
        with self.lock:
            channel = self.connections.get(peer_id)
            plan = self.gui_connection_starts.get(channel) if channel is not None else None
            if plan is None or plan.token != token:
                raise PermissionError("Connection automation no longer owns this start.")
            del self.gui_connection_starts[channel]
            expected = {"format": plan.format, "run_id": plan.run_id, "trigger": personal_sync_contract.AUTO_CONNECTION_TRIGGER,
                        "modules": ["notes", "tasks"]}
            if plan.deadline <= time.monotonic() or request != expected:
                raise PermissionError("Connection automation no longer owns this start.")
            result = self._send_personal_sync_run(peer_id, request, batches, sources, gui_start=(plan, saved_hash))
            self.gui_connection_started.add(channel)
            return result

    def _check_gui_connection_start(self, peer, channel, plan, saved_hash):
        authority, format, reference = self._gui_connection_offer(peer, channel)
        saved = self._gui_connection_saved_book()
        if (plan.deadline <= time.monotonic() or plan.authority != authority or plan.format != format or
                plan.capabilities != getattr(channel, "last_capabilities", None) or
                plan.reference != reference or saved["book_source"] != plan.saved_book["book_source"] or
                saved["sequence"] < plan.saved_book["sequence"] or saved["sha256"] != saved_hash):
            raise PermissionError("Connection automation no longer owns this saved book and reader.")

    def _send_personal_sync_run(self, peer_id, request, batches, sources, trigger="manual", report=None, *, gui_start=None):
        """Validate and durably stage one complete attachment-capable direction."""
        validate_personal_sync_body("personal_sync.request", request)
        connection_start = request["trigger"] == personal_sync_contract.AUTO_CONNECTION_TRIGGER
        if connection_start and (report is not None or isinstance(batches, list) and any(
                isinstance(body, dict) and body.get("reply") is True for body in batches)):
            raise PermissionError("Connection automation requires the protected batch reply.")
        format = request["format"]
        if format not in (2, 3, 14) or not isinstance(batches, list) or not batches:
            raise ValueError("invalid format 2 run")
        for body in batches:
            validate_personal_sync_body("personal_sync.batch", body)
            if not connection_start and not self._note_direction_allowed(peer_id, "personal_sync.request" if "send_item" in request else "personal_sync.batch",
                                                request if "send_item" in request else body, True):
                raise RuntimeError("Note direction does not permit this batch.")
        if report is not None:
            validate_personal_sync_body("personal_sync.report", report)
            if report["format"] != format or report["run_id"] != request["run_id"]:
                raise ValueError("inconsistent format 2 report")
        records = [record for body in batches for record in body["records"]]
        personal_sync_contract.validate_selected_records(request, records, complete=True, reply=batches[-1]["reply"])
        if (any(body["format"] != format or body["run_id"] != request["run_id"] or
                body["reply"] != batches[-1]["reply"] for body in batches)
                or [body["sequence"] for body in batches] != list(range(len(batches)))
                or not batches[-1]["last"] or any(body["last"] for body in batches[:-1])
                or len({body["records_hash"] for body in batches}) != 1
                or records_hash(records) != batches[-1]["records_hash"]):
            raise ValueError("inconsistent format 2 run")
        peer = self.store.peer(peer_id)
        local = (peer or {}).get("local_grants", {}).get("grants", {})
        remote = (peer or {}).get("grants", {}).get("grants", {})
        needed = personal_sync_grants_needed("personal_sync.request", request)
        if (not peer or peer.get("state") != "paired" or self.store.sole_peer(peer_id) is None
                or not peer.get("personal_sync", {}).get("own_device")
                or not peer.get("personal_sync", {}).get("remote_own_device")
                or any(not local.get(name) or not remote.get(name) for name in needed)
                or ("personal_notes_sync" in needed and negotiated_personal_notes_format(peer) < 2)
                or (format in (3, 14) and any(not supports_personal_format(peer, name, format)
                                       for name in needed))):
            raise RuntimeError("Persoenlicher Sync ist nicht beidseitig freigegeben.")
        descriptors = {}
        _check_attachment_manifest(records, descriptors)
        if (not isinstance(sources, list) or len(sources) != len(descriptors)
                or any(not isinstance(item, dict) or set(item) != {"sha256", "data"} for item in sources)
                or {item["sha256"] for item in sources} != set(descriptors)):
            raise ValueError("incomplete attachment source set")
        decoded = []
        for source in sources:
            mime, raw = decode_attachment_data_url(source["data"])
            descriptor = descriptors[source["sha256"]]
            if mime != descriptor["mime"]:
                raise ValueError("attachment MIME changed after snapshot")
            decoded.append((descriptor, raw))
        trigger = request["trigger"]
        reply = batches[-1]["reply"]
        if connection_start:
            channel = self.connections.get(peer_id)
            if (format not in (3, 14) or reply or not self.personal_sync_available() or
                    not self._content_scope_ready_controls(peer, channel)):
                raise PermissionError("Connection start requires current scoped book data and an initial batch.")
            authority = self._connection_automation_authority(peer, channel, request)
            if self.store.active_auto_run(peer_id, connection_authority=authority):
                raise PermissionError("Connection automation already has a current run.")
            public = peer["static_public"]
            binding = (peer_id, public, id(channel))
            reference = self.content_scope_sessions[channel].current_reference(binding)
            manifest = self.current_content_scope(peer_id, public, reference)
            if content_scope_contract.filter_records(records, manifest) != records:
                raise PermissionError("Records are outside the current phone collection.")
            if gui_start is not None:
                self._check_gui_connection_start(peer, channel, *gui_start)
            ttl = 60 * 60 * 1000
            messages = [("personal_sync.request", request, ttl)] + [("personal_sync.batch", body, ttl) for body in batches]
            queued = self.store.queue_format2_run(peer_id, messages, decoded, "connection_only", remember_request=True,
                connection_start=(public, reference, authority))
            self._send_message(channel, peer_id, queued[0])
            return queued[-1]["message_id"]
        if trigger == "auto_wifi" and not reply and self.store.active_auto_run(peer_id):
            raise RuntimeError("Ein automatischer Personal-Sync-Lauf ist bereits aktiv.")
        if reply and self.store.personal_run(peer_id, request["run_id"]) != request:
            raise ValueError("conflicting personal sync reply")
        policy = "wifi_only" if trigger == "auto_wifi" else "any"
        messages = ([] if reply else [("personal_sync.request", request, 60 * 60 * 1000)]) + [
            ("personal_sync.batch", body, DAY_MS) for body in batches]
        queued = self.store.queue_format2_run(peer_id, messages, decoded, policy, remember_request=not reply)
        if report is not None:
            if decoded:
                self.store.hold_personal_report(peer_id, report)
            else:
                self.send_personal_sync(peer_id, "personal_sync.report", report, trigger)
        if trigger == "auto_wifi" and not reply:
            self.store.set_active_auto_run(peer_id, request["run_id"])
        channel, transport = self.connections.get(peer_id), self.connection_transports.get(peer_id)
        if channel and (policy == "any" or transport == "wifi"):
            for message in queued:
                self._send_message(channel, peer_id, message)
        return queued[-1]["message_id"]

    def _call_context_source(self, peer_id, expected_fingerprint):
        """Native source shared by readback, owner admission and dispatch checks."""
        with self.lock:
            peer = self.store.peer(peer_id)
            channel = self.connections.get(peer_id)
            if (not self.enabled or self.stop_event.is_set() or not peer or peer.get("state") != "paired" or
                    not isinstance(expected_fingerprint, str) or
                    fingerprint(unb64(peer["static_public"], 32)).upper() != expected_fingerprint.upper() or
                    channel is None or self.connection_transports.get(peer_id) not in ("wifi", "bluetooth")):
                raise PermissionError("call_source_unavailable")
            controls = self._note_controls_for(channel)
            native_channel = self._actor_channel_source(channel)
            if (native_channel.get("call_peer") != (peer_id, peer["static_public"]) or
                    controls.get("capabilities.update") != peer.get("capabilities") or controls.get("grants.update") != peer.get("grants")):
                raise PermissionError("call_controls_not_fresh")
            local = peer.get("local_grants", {}).get("grants", {})
            remote = peer.get("grants", {}).get("grants", {})
            capabilities = peer.get("capabilities", {}).get("items", {})
            def capability(name, version=1):
                value = capabilities.get(name, {})
                return value.get("available") is True and version in value.get("versions", [])
            permissions = {name: capability(name, 2 if name == "incoming_call_state" else 1) and
                local.get(name) is True and remote.get(name) is True
                for name in ("dial_request", "incoming_call_state", "answer_call", "end_call")}
            event = self.incoming_calls.get(peer_id)
            receipt = self.call_context_receipts.get(peer_id)
            current = None
            if (permissions["incoming_call_state"] and event is not None and receipt is not None and
                    self.incoming_call_channels.get(peer_id) is channel and
                    receipt[:3] == (peer["static_public"], channel, hashlib.sha256(canonical(event)).hexdigest())):
                current = {"call_ref": event["call_ref"], "revision": str(event["revision"]), "state": event["state"],
                    "direction": event["direction"], "phone_occurred_ms": event["occurred_ms"], "native_received_ms": receipt[3],
                    "observation": "authenticated_session_event", "scope": "shared_call_state", "phone_status_queried": False}
            authority = {"profile": os.path.realpath(self.store.database_path), "peer": peer_id, "key": peer["static_public"],
                "channel": native_channel["nonce"], "generation": self._generation,
                "transport": self.connection_transports[peer_id], "capabilities": peer.get("capabilities"),
                "grants": peer.get("grants"), "local_grants": peer.get("local_grants"), "call": current}
            return authority, permissions, current, channel

    def mcp_call_context(self, peer_id, expected_fingerprint):
        """Current native authority plus a session event, never a fresh OS query."""
        with self.lock:
            authority, permissions, current, _channel = self._call_context_source(peer_id, expected_fingerprint)
            return {"peer_id": peer_id, "fingerprint": fingerprint(unb64(authority["key"], 32)),
                "source_revision": self._call_source_revision(authority),
                "transport": authority["transport"], "permissions": permissions, "call": current,
                "phone_status_queried": False, "persisted": False}

    def _call_source_revision(self, authority):
        return hmac.new(self._mcp_revision_key, canonical(authority), hashlib.sha256).hexdigest()

    def _call_actor_body(self, request, observed):
        reference = request["operationId"]
        if request["command"] == "dial":
            if request["callRef"] or request["callRevision"]:
                raise ValueError("invalid_dial_call_reference")
            return validate_dial_request({"to": request["destination"], "client_ref": reference})
        if (request["destination"] or not observed or request["callRef"] != observed["call_ref"] or
                request["callRevision"] != observed["revision"]):
            raise PermissionError("call_observation_changed")
        revision = request["callRevision"]
        if not isinstance(revision, str) or not re.fullmatch(r"[1-9][0-9]{0,18}", revision) or not _validate_revision(int(revision)):
            raise ValueError("invalid_call_revision")
        if request["command"] == "answer":
            return validate_answer_command({"command_ref": reference, "call_ref": request["callRef"], "expected_state": "ringing"})
        return validate_end_command({"command_ref": reference, "call_ref": request["callRef"],
            "expected_revision": int(revision), "expected_state": observed["state"]})

    def request_dial(self, peer_id, destination, client_ref, origin="gui", _scope=None):
        if origin not in ("gui", "mcp"):
            raise ValueError("invalid_call_command_origin")
        body = validate_dial_request({"to": destination, "client_ref": client_ref})
        with self.lock:
            if _scope: _scope.before()
            peer = self.store.peer(peer_id)
            eligible = []
            for candidate in self.store.peers:
                capability = (candidate.get("capabilities") or {}).get("items", {}).get("dial_request", {})
                if (candidate.get("state") == "paired" and candidate.get("device_id") in self.connections and capability.get("available") and
                        1 in capability.get("versions", []) and candidate.get("grants", {}).get("grants", {}).get("dial_request")):
                    eligible.append(candidate.get("device_id"))
            if not peer or eligible != [peer_id]:
                raise RuntimeError("Genau ein online gekoppeltes Magnolie-Notes-Telefon muss das Wählen freigeben.")
            if self.store.command_state(client_ref):
                raise RuntimeError("Dieser Wählauftrag wurde bereits eingereiht.")
        if origin == "gui":
            # GUI dialing enables its existing call-monitoring controls. Private
            # commands do not enable GUI notifications or broaden these grants.
            self.set_grant(peer_id, "incoming_call_state", True)
            self.set_grant(peer_id, "end_call", True)
        with self.lock:
            if _scope: _scope.before()
            self.store.remember_command(peer_id, client_ref, "queued", origin=origin)
            if _scope: _scope.receipt_written()
            message = self.store.queue(peer_id, "dial_request.command", body, 60000)
            channel = self.connections[peer_id]
        self._send_message(channel, peer_id, message)
        if origin == "gui":
            self.callback("dial_status", {"device_id": peer_id, "client_ref": client_ref,
                          "state": "queued", "error": "none", "occurred_ms": now_ms()})
        return client_ref

    def request_answer(self, peer_id, call_ref, command_ref, origin="gui", _scope=None):
        if origin not in ("gui", "mcp"):
            raise ValueError("invalid_call_command_origin")
        with self.lock:
            if _scope: _scope.before()
            peer = self.store.peer(peer_id)
            capability = (peer or {}).get("capabilities", {}).get("items", {}).get("answer_call", {})
            if (not peer or peer.get("state") != "paired" or peer_id not in self.connections or not capability.get("available") or
                    1 not in capability.get("versions", []) or not peer.get("grants", {}).get("grants", {}).get("answer_call") or
                    not peer.get("local_grants", {}).get("grants", {}).get("answer_call")):
                raise RuntimeError("Das Annehmen von Anrufen ist nicht freigegeben oder nicht verfügbar.")
            current = self.incoming_calls.get(peer_id, {})
            if current.get("call_ref") != call_ref or current.get("state") != "ringing" or current.get("direction") != "incoming":
                raise RuntimeError("Der Anruf klingelt nicht mehr oder ist veraltet.")
            body = validate_answer_command({"command_ref": command_ref, "call_ref": call_ref, "expected_state": "ringing"})
            if self.store.command_state(command_ref):
                raise RuntimeError("Dieser Annehmauftrag wurde bereits eingereiht.")
            self.store.remember_command(peer_id, command_ref, "queued", origin=origin)
            if _scope: _scope.receipt_written()
            message = self.store.queue(peer_id, "answer_call.command", body, 10000)
            channel = self.connections[peer_id]
        self._send_message(channel, peer_id, message)
        return command_ref

    def request_end_call(self, peer_id, call_ref, revision, command_ref, origin="gui", _scope=None):
        if origin not in ("gui", "mcp"):
            raise ValueError("invalid_call_command_origin")
        with self.lock:
            if _scope: _scope.before()
            peer = self.store.peer(peer_id)
            capability = (peer or {}).get("capabilities", {}).get("items", {}).get("end_call", {})
            if (not peer or peer.get("state") != "paired" or peer_id not in self.connections or not capability.get("available") or
                    1 not in capability.get("versions", []) or not peer.get("grants", {}).get("grants", {}).get("end_call") or
                    not peer.get("local_grants", {}).get("grants", {}).get("end_call")):
                raise RuntimeError("Das Beenden von Anrufen ist nicht freigegeben oder nicht verfügbar.")
            current = self.incoming_calls.get(peer_id, {})
            rejecting = current.get("state") == "ringing" and current.get("direction") == "incoming"
            if (current.get("call_ref") != call_ref or (current.get("state") != "offhook" and not rejecting) or
                    rejecting and 2 not in capability.get("versions", []) or
                    rejecting and not peer.get("local_grants", {}).get("grants", {}).get("answer_call") or current.get("revision") != revision):
                raise RuntimeError("Der Anruf ist nicht mehr aktiv oder wurde aktualisiert.")
            body = validate_end_command({"command_ref": command_ref, "call_ref": call_ref, "expected_revision": revision, "expected_state": current["state"]})
            if self.store.command_state(command_ref):
                raise RuntimeError("Dieser Auflegeauftrag wurde bereits eingereiht.")
            self.store.remember_command(peer_id, command_ref, "queued", origin=origin)
            if _scope: _scope.receipt_written()
            message = self.store.queue(peer_id, "end_call.command", body, 10000)
            channel = self.connections[peer_id]
        self._send_message(channel, peer_id, message)
        return command_ref

    def _publish_call_command_result(self, peer, channel, kind, value, origin):
        if origin == "mcp":
            observer = self.private_call_result_observer
            if callable(observer):
                observer(peer["device_id"], peer["static_public"], channel, kind, copy.deepcopy(value))
            return
        callbacks = {"dial_request.result": "dial_status", "answer_call.result": "answer_status", "end_call.result": "end_status"}
        self.callback(callbacks[kind], dict(value, device_id=peer["device_id"]))

    def call_event_current(self, peer_id, call_ref, revision, state):
        with self.lock:
            current = self.incoming_calls.get(peer_id, {})
            return bool(peer_id in self.connections
                and self.incoming_call_channels.get(peer_id) is self.connections[peer_id]
                and current.get("call_ref") == call_ref and current.get("revision") == revision
                and current.get("state") == state)

    def call_is_current(self, peer_id, call_ref, revision):
        with self.lock:
            peer = self.store.peer(peer_id) or {}
            current = self.incoming_calls.get(peer_id, {})
            capability = peer.get("capabilities", {}).get("items", {}).get("incoming_call_state", {})
            return bool(peer.get("state") == "paired" and peer_id in self.connections
                and self.call_event_current(peer_id, call_ref, revision, "ringing")
                and 0 <= now_ms() - current.get("occurred_ms", 0) <= 60000
                and current.get("call_ref") == call_ref and current.get("revision") == revision
                and current.get("state") == "ringing" and current.get("direction") == "incoming"
                and peer.get("local_grants", {}).get("grants", {}).get("incoming_call_state")
                and peer.get("grants", {}).get("grants", {}).get("incoming_call_state")
                and capability.get("available") and 2 in capability.get("versions", []))

    def call_action_tokens(self, peer_id, call_ref, revision):
        """Ephemeral capabilities, never phone numbers or durable launch requests."""
        with self.lock:
            now = time.monotonic()
            self.call_action_tickets = {key: value for key, value in self.call_action_tickets.items()
                                        if value[-1] > now}
            peer = self.store.peer(peer_id) or {}
            current = self.incoming_calls.get(peer_id, {})
            local = peer.get("local_grants", {}).get("grants", {})
            remote = peer.get("grants", {}).get("grants", {})
            if (peer.get("state") != "paired" or peer_id not in self.connections
                    or not self.call_is_current(peer_id, call_ref, revision)
                    or not peer.get("static_public") or current.get("call_ref") != call_ref
                    or current.get("revision") != revision or current.get("direction") != "incoming"
                    or current.get("state") != "ringing" or not local.get("incoming_call_state")
                    or not remote.get("incoming_call_state") or not local.get("answer_call")):
                return {}
            result = {}
            for action, capability, version in (("answer", "answer_call", 1), ("reject", "end_call", 2)):
                item = peer.get("capabilities", {}).get("items", {}).get(capability, {})
                if not (local.get(capability) and remote.get(capability) and item.get("available")
                        and version in item.get("versions", [])):
                    continue
                token = os.urandom(32).hex()
                self.call_action_tickets[token] = (peer_id, peer["static_public"],
                    self.connections[peer_id], call_ref, revision, action, now + 60)
                result[action] = token
            while len(self.call_action_tickets) > 64:
                self.call_action_tickets.pop(next(iter(self.call_action_tickets)))
            return result

    def call_action(self, token):
        with self.lock:
            item = self.call_action_tickets.pop(token, None) if isinstance(token, str) else None
            if item is None:
                return False
            peer_id, identity, connection, call_ref, revision, action, expires = item
            peer = self.store.peer(peer_id) or {}
            current = self.incoming_calls.get(peer_id, {})
            if (time.monotonic() >= expires or peer.get("static_public") != identity
                    or self.connections.get(peer_id) is not connection
                    or current.get("revision") != revision
                    or not self.call_action_tokens(peer_id, call_ref, revision).get(action)):
                return False
            # Consume sibling actions too: one alert cannot both answer and reject.
            self.call_action_tickets = {key: value for key, value in self.call_action_tickets.items()
                if (value[0], value[3]) != (peer_id, call_ref)}
            command_ref = str(uuid.uuid4())
            if action == "answer":
                self.request_answer(peer_id, call_ref, command_ref)
            else:
                self.request_end_call(peer_id, call_ref, revision, command_ref)
            return True

    def _pump_pending(self, channel, peer_id, transport, *, connection_authority=None):
        def has_owner():
            return any(value.get("peer") == peer_id and value.get("channel") is channel
                       for value in self.personal_actor_admissions.values())

        with self.lock:
            old = self._outbox_actor_windows.get(channel)
            after = old[2] if old is not None and old[:2] == (peer_id, transport) else None
            if connection_authority is not None or has_owner():
                after = None  # Protected runs keep their original head selection.
        messages, advance = self.store.pump_window(peer_id, transport, after, connection_authority=connection_authority)
        for message in messages:
            if message.get("kind") == personal_actor_contract.DATA_KIND:
                # A new owner may appear after the read. Never send an actor
                # from an advanced page before its head messages.
                if after is not None:
                    continue
                if self._send_message(channel, peer_id, message):
                    advance = None
            else:
                self._send_message(channel, peer_id, message)
        with self.lock:
            if advance is None or connection_authority is not None or has_owner():
                self._outbox_actor_windows.pop(channel, None)
            else:
                self._outbox_actor_windows[channel] = (peer_id, transport, advance)

    def _send_message(self, channel, peer_id, message):
        if is_reserved_ephemeral_phone_control(message):
            return False
        if is_reserved_file_message(message):
            return False  # Dedicated native file owner only, never legacy grants/outbox.
        if message.get("kind") == personal_sync_contract.CONNECTION_DATA_KIND:
            return False  # Only the original-reader content sender can use these frames.
        if personal_actor_contract.is_reserved_kind(message.get("kind")):
            return self._send_personal_actor_queued(channel, peer_id, message)
        if message.get("kind") in {"dial_request.command", "answer_call.command", "end_call.command"}:
            with self.lock:
                body = message.get("body", {})
                origin = self.store.command_origin(peer_id, body.get("client_ref") or body.get("command_ref"))
            if origin == "mcp":
                return self.call_actors.send(channel, peer_id, message)
            if origin != "gui":
                return False
        with self.lock:
            return self._send_message_locked(channel, peer_id, message)

    def _send_message_locked(self, channel, peer_id, message):
        if is_reserved_ephemeral_phone_control(message):
            return False
        if message.get('kind') == 'capabilities.update':
            status = message.get('body', {}).get('items', {}).get('device_status', {})
            if 26 in status.get('versions', ()) and (not getattr(self, 'native_screen_included', False) or
                    self.connections.get(peer_id) is not channel or self.connection_transports.get(peer_id) != 'wifi'):
                return False
            self._signal_native_webcam_retire(channel)
            self._signal_native_screen_retire(channel)
        # Reserved actors require their own authorized route, never a legacy fallback.
        if is_reserved_file_message(message):
            return False
        if message.get("kind") == personal_sync_contract.CONNECTION_DATA_KIND:
            return False
        if personal_actor_contract.is_reserved_kind(message.get("kind")):
            return False
        policy = self.store.outbox_policy(peer_id, message.get("message_id", ""))
        if policy in {"invalid", "expired"} or policy == "wifi_only" and self.connection_transports.get(peer_id) != "wifi":
            return False
        if policy == "connection_only":
            peer = self.store.sole_peer(peer_id)
            try:
                queued = self.store.outbox_message(peer_id, message["message_id"])
                if queued != message or self.store.outbox_policy(peer_id, message["message_id"], require_released=True) != "connection_only":
                    return False
                run = self.store._personal_run_record(peer_id, message["body"]["run_id"])
                self._connection_run_authority(peer, channel, run)
                if self._note_policy_error(peer_id, message["kind"], message["body"], True, channel):
                    return False
                manifest = self._scoped_data_manifest(peer_id, message["kind"], message["body"], channel)
                if manifest is None:
                    return False
                channel.send(dict(message, kind=content_scope_contract.DATA_KIND,
                                  body=content_scope_contract.wrap(message["kind"], message["body"], manifest)))
                self.store.mark_attempt(peer_id, message["message_id"])
                return True
            except PermissionError:
                return False
        if policy is None and message["kind"] in PERSONAL_DATA_KINDS and self.store.run_policy(
                peer_id, message.get("body", {}).get("run_id", "")) == "connection_only":
            return False  # Only the original typed SQLite row may send a bound reply.
        if message.get("kind") == shared_sync_contract.START_KIND:
            peer = self.store.sole_peer(peer_id)
            if not self._shared_controls_ready(peer, channel) or not self.shared_settings_ready(peer_id):
                return False
            shared_sync_contract.validate_start(message["body"])
            channel.send(message)
            self.store.mark_attempt(peer_id, message["message_id"])
            return True
        if message.get("kind") == shared_sync_contract.KIND:
            peer = self.store.sole_peer(peer_id)
            if not self._shared_controls_ready(peer, channel):
                return False
            shared_sync_contract.validate(message["body"])
            if message["body"] != self.store.shared_settings(peer_id, peer["static_public"]):
                self.store.acknowledge(peer_id, message["message_id"])
                return False
            channel.send(message)
            session = self._shared_session(peer, channel)
            sent = copy.deepcopy(message["body"])
            content_hash = shared_sync_contract.connection_content_hash(sent)
            sent_receipt = (message["message_id"], content_hash)
            if session.get("sent_settings_receipt") != sent_receipt:
                session.pop("last_ack", None)
            session["sent"] = sent
            session["sent_settings_receipt"] = sent_receipt
            if session.get("acknowledged_content_settings") != content_hash:
                session.pop("acknowledged_content_settings", None)
            self.store.mark_attempt(peer_id, message["message_id"])
            return True
        if message.get("kind") in time_sync_contract.KINDS:
            peer = self.store.sole_peer(peer_id)
            if not peer or not self._time_controls_ready(peer, channel):
                return False
            if message["kind"] == time_sync_contract.SETTINGS:
                if message["body"] != self.store.time_settings(peer_id).get("local"):
                    self.store.acknowledge(peer_id, message["message_id"])
                    return False
            else:
                batch_id = message["message_id"] if message["kind"] == time_sync_contract.BATCH else None
                if (not self.store.time_batch_turn(peer_id, batch_id,
                        discard_entries=not self.store.time_records_export_allowed(peer))
                        or not self._time_allowed(peer_id, message["body"], outgoing=True, channel=channel)):
                    return False
            time_sync_contract.validate(message["kind"], message["body"], True)
            channel.send(message)
            if message["kind"] == time_sync_contract.SETTINGS:
                self._time_session(peer, channel)["sent"] = json.loads(json.dumps(message["body"]))
            self.store.mark_attempt(peer_id, message["message_id"])
            return True
        if message.get("kind") == personal_sync_contract.DESKTOP_FEATURES_KIND:
            peer = self.store.sole_peer(peer_id)
            if not peer or self._note_controls_for(channel).get("capabilities.update") != peer.get("capabilities"):
                return False
            if not self._desktop_features_supported(peer) or message["body"] != self.store.desktop_features():
                self.store.acknowledge(peer_id, message["message_id"])
                return False
            personal = peer.get("personal_sync", {})
            if not personal.get("own_device") or not personal.get("remote_own_device"):
                return False
            channel.send(message); self.store.mark_attempt(peer_id, message["message_id"])
            return True
        if message.get("kind") == personal_sync_contract.NOTE_MODE_KIND:
            peer = self.store.sole_peer(peer_id)
            if peer and self._note_controls_for(channel).get("capabilities.update") != peer.get("capabilities"):
                return False
            if (not peer or not self._note_supported(peer) or
                    message["body"] != self.store.note_settings(peer_id).get("local")):
                self.store.acknowledge(peer_id, message["message_id"])
                return False
            channel.send(message)
            session = self.note_sessions.setdefault(channel, personal_sync_contract.PersonalNoteSession())
            session.sent = json.loads(json.dumps(message["body"]))
            self.store.mark_attempt(peer_id, message["message_id"])
            return True
        if message.get("kind") in PERSONAL_DATA_KINDS:
            error = self._note_policy_error(peer_id, message["kind"], message["body"], True, channel)
            if error:
                if error != "temporary_failure":
                    self.store.acknowledge(peer_id, message["message_id"])
                return False
        if message.get("kind") in CUSTOM_KINDS:
            with self.lock:
                if message["kind"] == "personal_sync.custom_batch" and (
                        not self.personal_sync_available() or self.store.has_kind(peer_id, "personal_sync.custom_settings")):
                    return False
                if not self._custom_allowed(peer_id, message["kind"], message["body"], outgoing=True):
                    self.store.acknowledge(peer_id, message["message_id"])
                    return False
                channel.send(message)
                self.store.mark_attempt(peer_id, message["message_id"])
                return True
        if (message.get("kind", "").startswith("personal_sync.")
                and message.get("kind") != "personal_sync.settings"
                and not self.personal_sync_available()):
            return False
        if message.get("kind", "").startswith("personal_sync.") and message["kind"] != "personal_sync.settings":
            peer = self.store.peer(peer_id) or {}
            personal = peer.get("personal_sync", {})
            local = peer.get("local_grants", {}).get("grants", {})
            remote = peer.get("grants", {}).get("grants", {})
            body = message.get("body", {})
            needed = personal_sync_grants_needed(message["kind"], body)
            if not needed:
                needed = {name for name in ("personal_notes_sync", "personal_tasks_sync")
                          if local.get(name) and remote.get(name)}
            if (self.store.sole_peer(peer_id) is None or not personal.get("own_device")
                    or not personal.get("remote_own_device")
                    or not needed or any(not local.get(name) or not remote.get(name) for name in needed)):
                self.store.acknowledge(peer_id, message["message_id"])
                return False
        if message["kind"] in PERSONAL_DATA_KINDS:
            current = self.store.sole_peer(peer_id)
            if self._uses_scoped_content(current) and not self._single_item_run(peer_id, message["kind"], message["body"]):
                reference = self.store.scoped_run_reference(peer_id, current["static_public"], message["body"]["run_id"])
                if reference is None:
                    self.store.acknowledge(peer_id, message["message_id"])
                    return False
                if not self._content_scope_ready_controls(current, channel):
                    return False
        manifest = self._scoped_data_manifest(peer_id, message["kind"], message.get("body", {}), channel)
        if manifest is not None:
            wire = dict(message, kind=content_scope_contract.DATA_KIND,
                        body=content_scope_contract.wrap(message["kind"], message["body"], manifest))
            channel.send(wire)
        else:
            channel.send(message)
        self.store.mark_attempt(peer_id, message["message_id"])
        return True

    def commit_personal_sync(self, peer_id, message_id, token, success):
        with self.lock:
            return self._commit_personal_sync(peer_id, message_id, token, success)

    def _require_connection_batch_save(self, peer_id, message_id, token):
        for staged_peer, aggregate in self.store.ready_personal_batches():
            if staged_peer != peer_id or aggregate["message_id"] != message_id or aggregate["commit_token"] != token:
                continue
            run_id = aggregate["run_id"]
            body = {"run_id": run_id, "records": aggregate["records"]}
            if self.store.run_policy(peer_id, run_id) == "connection_only" and not self._note_policy_error(
                    peer_id, "personal_sync.batch", body, False):
                self._verified_connection_attachments(peer_id, aggregate)
                return aggregate
            break
        raise PermissionError("Automatic synchronization no longer owns this batch.")

    def _verified_connection_attachments(self, peer_id, aggregate):
        descriptors = {item["sha256"]: item for record in aggregate["records"] if record["kind"] == "note"
                       for item in record["value"]["attachments"]}
        if not descriptors:
            return [], 0
        run_id, reply = aggregate["run_id"], aggregate["reply"]
        digest = aggregate["messages"][-1]["body"]["records_hash"]
        completed = self.store.completed_incoming_for_batch(peer_id, aggregate["message_id"], aggregate["commit_token"])
        if set(completed) != {(run_id, reply, digest, sha) for sha in descriptors}:
            raise PermissionError("Connection attachment bytes have not been verified.")
        results = [{"format": 2, "run_id": run_id, "reply": reply, "records_hash": digest,
                    "sha256": sha, "state": "complete", "error": "none"} for sha in sorted(descriptors)]
        return results, sum(item["size"] for item in descriptors.values())

    @staticmethod
    def _connection_attachment_sources(records, sources):
        descriptors = {}
        _check_attachment_manifest(records, descriptors)
        if (not isinstance(sources, (list, tuple)) or len(sources) != len(descriptors) or len(sources) > 256
                or any(not isinstance(source, dict) or set(source) != {"sha256", "data"} for source in sources)
                or {item["sha256"] for item in sources} != set(descriptors)):
            raise ValueError("Connection attachment sources do not match the manifest.")
        originals = []
        for source in sources:
            mime, raw = decode_attachment_data_url(source["data"])
            item = descriptors[source["sha256"]]
            if mime != item["mime"] or len(raw) != item["size"] or hashlib.sha256(raw).hexdigest() != item["sha256"]:
                raise ValueError("Connection attachment source changed.")
            originals.append((item, raw))
        return originals

    @staticmethod
    def _connection_frame(kind, body, created_ms, expires_ms):
        return {"type": "message", "v": 1, "message_id": str(uuid.uuid4()), "kind": kind,
                "created_ms": created_ms, "expires_ms": expires_ms, "body": body}

    def prepare_connection_batch_save(self, claim, text, book_source):
        projection_flags = {"replyProjection", "initialProjection"}
        if (not isinstance(claim, dict) or set(claim) - projection_flags != {"peer", "messageId", "token", "before"}
                or len(set(claim) & projection_flags) > 1
                or any(claim.get(flag) is not True for flag in set(claim) & projection_flags)
                or not valid_uuid(claim["peer"], 4) or not valid_uuid(claim["messageId"], 4)
                or not isinstance(claim["token"], str)
                or not isinstance(claim["before"], str) or not re.fullmatch(r"[0-9a-f]{64}", claim["before"])
                or not book_source):
            raise PermissionError("Invalid automatic synchronization save request.")
        with self.lock:
            candidate_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
            if claim.get("initialProjection"):
                if not re.fullmatch(r"[0-9a-f]{64}", claim["token"]):
                    raise PermissionError("Invalid initial projection token.")
                _, _, pending, book = self._initial_projection_context(claim["peer"], claim["messageId"],
                    claim["token"], book_source, claim["before"])
                return NativeConnectionBatchSave(self, claim["peer"], claim["messageId"], claim["token"], book_source,
                    claim["before"], candidate_hash, pending["frame"], book, pending["authority"], "initial")
            if len(claim["token"]) != 44:
                raise PermissionError("Invalid incoming batch token.")
            unb64(claim["token"], 32)
            projection = claim.get("replyProjection", False)
            frame = self.store.connection_content_final_batch(claim["peer"], claim["messageId"], claim["token"])
            if frame is not None:
                peer = self.store.sole_peer(claim["peer"])
                reader = self.connections.get(claim["peer"])
                if not peer or reader is None:
                    raise PermissionError("The full/import reader was replaced.")
                handoff = self._connection_content_book_handoff(peer, reader, frame, allow_no_write=projection)
                book = handoff["saved_book"]
                if (bool(handoff["batch"]["records"]) == projection or book["book_source"] != book_source
                        or book["sha256"] != claim["before"]
                        or handoff["batch"]["commit_token"] != claim["token"]):
                    raise PermissionError("The full/import save does not match its live book and batch.")
                if projection:
                    self._require_empty_reply_projection(peer, reader, frame, handoff)
                return NativeConnectionBatchSave(self, claim["peer"], claim["messageId"], claim["token"], book_source,
                    claim["before"], candidate_hash, frame, book, handoff["authority"], "reply" if projection else "")
            if projection:
                raise PermissionError("A scoped save cannot write a full/import reply projection.")
            self._require_connection_batch_save(claim["peer"], claim["messageId"], claim["token"])
            return NativeConnectionBatchSave(self, claim["peer"], claim["messageId"], claim["token"], book_source,
                                             claim["before"], candidate_hash)

    def write_connection_batch_save(self, job, book_source, before, previous, candidate, text, writer):
        with self.lock:
            if (job.phone is not self or job.book_source != book_source or job.before != before
                    or hashlib.sha256(text.encode("utf-8")).hexdigest() != job.candidate_hash
                    or job.token in previous.get("personalSync", {}).get("applied_batches", ())
                    or (job.token in candidate.get("personalSync", {}).get("applied_batches", ())) == bool(job.projection)):
                raise PermissionError("Automatic synchronization book changed or was already saved.")
            if job.projection == "initial":
                self._write_connection_initial_projection(job, previous, candidate, text, writer)
                return
            if job.content_frame is not None:
                self._write_connection_content_book(job, previous, candidate, text, writer)
                return
            self._require_connection_batch_save(job.peer_id, job.message_id, job.token)
            writer(text)
            self.connection_batch_saves.append(job)

    def _write_connection_content_book(self, job, previous, candidate, text, writer):
        peer, reader = self.store.sole_peer(job.peer_id), self.connections.get(job.peer_id)
        if not peer or reader is None:
            raise PermissionError("The full/import reader was replaced.")
        reply_projection = job.projection == "reply"
        handoff = self._connection_content_book_handoff(peer, reader, job.content_frame, allow_no_write=reply_projection)
        if (handoff["authority"] != job.content_authority or handoff["saved_book"] != job.content_book
                or handoff["batch"]["commit_token"] != job.token or handoff["deadline"] <= now_ms()):
            raise PermissionError("The full/import batch no longer owns the book writer.")
        if reply_projection:
            claim, receipt = self._require_empty_reply_projection(peer, reader, job.content_frame, handoff)
            request = claim["frame"]["body"]
            modules = set(request["body"]["modules"])
            if request["content_mode"] == "phone_import":
                modules.discard("notes")
            self._verify_connection_projection_save(modules, previous, candidate)
            if job.candidate_hash == job.before:
                raise PermissionError("The reply projection has no changes to save.")

        def before_replace():
            _, authority, deadline = self._connection_content_batch_authority(peer, reader, job.content_frame, outgoing=False)
            if (authority != job.content_authority or min(deadline, handoff["deadline"]) <= now_ms()
                    or self._gui_connection_saved_book() != job.content_book):
                raise PermissionError("The full/import batch lost its authority before book replacement.")

        writer(text, before_replace=before_replace)
        saved = self._gui_connection_saved_book()
        expected = dict(job.content_book, sequence=job.content_book["sequence"] + 1, sha256=job.candidate_hash)
        if saved != expected:
            raise PermissionError("The native writer did not confirm the full/import candidate book.")
        if reply_projection:
            def require_projected_book():
                if handoff["deadline"] <= now_ms():
                    raise PermissionError("The empty reply projection expired.")
                self._require_current_content_start(peer, reader, claim["frame"], job.content_authority,
                    from_phone=True, application=dict(receipt, projection_after=saved))

            self.store.record_connection_reply_projection(job.peer_id, job.content_frame, job.content_authority,
                                                          receipt, saved, require_projected_book)
            return
        self._record_connection_content_book_receipt(peer, reader, job.content_frame, handoff, saved)
        if self.connection_content_received_finals.get(reader) == job.content_frame:
            self.connection_content_pending_results[reader] = (job.content_frame, 0)

    def _initial_projection_context(self, peer_id, message_id, token, book_source, sha256):
        peer, reader = self.store.sole_peer(peer_id), self.connections.get(peer_id)
        pending = self.connection_content_sent_starts.get(reader) if reader is not None else None
        if not peer or not pending or not pending["confirmed"] or reader in self.connection_content_gui_batches:
            raise PermissionError("There is no unused native initial projection offer.")
        claim = self._require_gui_connection_initial(peer, reader, pending)
        start = pending["frame"]
        run_id = start["body"]["body"]["run_id"]
        book = self._gui_connection_saved_book()
        if ("initial_projection" in claim or pending.get("initial_offer") != (token, book)
                or start["message_id"] != message_id or (book["book_source"], book["sha256"]) != (book_source, sha256)
                or self.store.has_outbound_connection_batches(peer_id, pending["authority"], run_id)):
            raise PermissionError("The initial projection has no matching native book and Request ACK.")
        return peer, reader, pending, book

    def _write_connection_initial_projection(self, job, previous, candidate, text, writer):
        peer, reader, pending, book = self._initial_projection_context(
            job.peer_id, job.message_id, job.token, job.book_source, job.before)
        start, authority = pending["frame"], pending["authority"]
        if start != job.content_frame or authority != job.content_authority or book != job.content_book or job.candidate_hash == job.before:
            raise PermissionError("The original initial projection writer changed.")
        request = start["body"]
        modules = set(request["body"]["modules"])
        if request["content_mode"] == "phone_import":
            modules.discard("notes")
        self._verify_connection_projection_save(modules, previous, candidate)

        def require_before():
            self._require_current_content_start(peer, reader, start, authority, from_phone=False)
            if self._gui_connection_saved_book() != book:
                raise PermissionError("The initial projection book changed before replacement.")

        writer(text, before_replace=require_before)
        saved = self._gui_connection_saved_book()
        if saved != dict(book, sequence=book["sequence"] + 1, sha256=job.candidate_hash):
            raise PermissionError("The native writer did not confirm the initial projection.")

        def require_after():
            self._require_current_content_start(peer, reader, start, authority, from_phone=False,
                                                initial_projection={"before": book, "after": saved})

        self.store.record_connection_initial_projection(job.peer_id, start, authority, book, saved, require_after)

    def _require_empty_reply_projection(self, peer, reader, frame, handoff):
        peer_id, batch = peer["device_id"], handoff["batch"]
        run = self.store._personal_run_record(peer_id, batch["run_id"])
        claim = run["connection_content_start"]
        receipt = claim.get("application")
        if (not handoff["no_write_confirmed"] or batch["reply"] or not receipt or "projection_after" in receipt
                or self.connection_content_received_finals.get(reader) != frame or reader in self.connection_content_gui_batches
                or self.store.has_outbound_connection_batches(peer_id, handoff["authority"], batch["run_id"])):
            raise PermissionError("The empty initial batch has no unused reply projection write.")
        return claim, receipt

    @staticmethod
    def _verify_connection_projection_save(modules, previous, candidate):
        from magnolie_native_book_json import same_book

        def equal_except(before, after, *names):
            return same_book({key: value for key, value in before.items() if key not in names},
                             {key: value for key, value in after.items() if key not in names})

        if not modules or not equal_except(previous, candidate, "personalSync", "notizen", "aufgaben"):
            raise PermissionError("A reply projection cannot change document content.")
        for field, module in (("notizen", "notes"), ("aufgaben", "tasks")):
            old_rows, new_rows = previous.get(field), candidate.get(field)
            if (field in previous) != (field in candidate):
                raise PermissionError("A reply projection cannot add or remove a document collection.")
            if equal_except({field: old_rows}, {field: new_rows}):
                continue
            if (module not in modules or not isinstance(old_rows, list) or not isinstance(new_rows, list)
                    or len(old_rows) != len(new_rows) or any(
                        not equal_except({"row": old}, {"row": new}) and (not isinstance(old, dict)
                            or not isinstance(new, dict) or not equal_except(old, new, "personalGeaendert")
                            or not valid_timestamp(new.get("personalGeaendert"))) for old, new in zip(old_rows, new_rows))):
                raise PermissionError("A reply projection cannot change document rows.")
        before, after = previous.get("personalSync"), candidate.get("personalSync")
        if (not isinstance(before, dict) or not isinstance(after, dict)
                or not equal_except(before, after, "actor_id", "counter", "entities")):
            raise PermissionError("A reply projection changed unrelated synchronization metadata.")
        old_actor, new_actor = before.get("actor_id"), after.get("actor_id")
        old_counter, new_counter = before.get("counter", 0), after.get("counter")
        if ((new_actor != old_actor if old_actor else not valid_uuid(new_actor, 4))
                or type(old_counter) is not int or type(new_counter) is not int
                or not 0 <= old_counter <= new_counter <= personal_sync_contract.MAX_SAFE_INTEGER):
            raise PermissionError("A reply projection changed the native synchronization clock.")
        old_entities, new_entities = before.get("entities", {}), after.get("entities")
        if not isinstance(old_entities, dict) or not isinstance(new_entities, dict) or not old_entities.keys() <= new_entities.keys():
            raise PermissionError("A reply projection removed a synchronization identity.")
        kinds = ({"task"} if "tasks" in modules else set()) | ({"note", "notebook", "attachment"} if "notes" in modules else set())
        for key, value in new_entities.items():
            old = old_entities.get(key)
            if equal_except({"entity": old}, {"entity": value}):
                continue
            if (key.split("\0", 1)[0] not in kinds or not isinstance(value, dict) or value.get("state") != "live"
                    or isinstance(old, dict) and old.get("state") == "deleted"):
                raise PermissionError("A reply projection changed an unrelated synchronization identity.")

    def _record_connection_content_book_receipt(self, peer, reader, final, handoff, saved):
        peer_id, batch = peer["device_id"], handoff["batch"]
        before, authority = handoff["saved_book"], handoff["authority"]
        run = self.store._personal_run_record(peer_id, batch["run_id"])
        claim = run["connection_content_start"]

        def require_current():
            if handoff["deadline"] <= now_ms():
                raise PermissionError("The incoming book receipt expired.")
            self._require_current_content_start(peer, reader, claim["frame"], authority,
                from_phone="ack_written" in claim, application={"before": before, "after": saved},
                initial_projection=claim.get("initial_projection"))

        self.store.record_connection_content_book_save(peer_id, final, batch["commit_token"], authority,
                                                       before, saved, require_current)

    def _confirmed_connection_batch_save(self, peer_id, message_id, token):
        for job in self.connection_batch_saves:
            if (job.peer_id, job.message_id, job.token) == (peer_id, message_id, token):
                saved = self.native_actor_saved_book() if callable(self.native_actor_saved_book) else None
                if saved and (saved["book_source"], saved["sha256"]) == (job.book_source, job.candidate_hash):
                    return job
                break
        return None

    def finish_connection_batch_reply(self, peer_id, message_id, token, batches, *, sources=(), conflicts=0, oversized_skipped=0):
        """Stage a reply and commit the saved incoming batch in one transaction."""
        with self.lock:
            aggregate = self._require_connection_batch_save(peer_id, message_id, token)
            job = self._confirmed_connection_batch_save(peer_id, message_id, token)
            if job is None or aggregate["reply"]:
                raise PermissionError("A saved incoming connection batch is required.")
            run_id = aggregate["run_id"]
            run = self.store._personal_run_record(peer_id, run_id)
            peer, reader = self.store.sole_peer(peer_id), self.connections.get(peer_id)
            authority = self._connection_run_authority(peer, reader, run)
            if not isinstance(batches, list) or not 1 <= len(batches) <= 4096:
                raise ValueError("Invalid connection reply batches.")
            if any(type(value) is not int or not 0 <= value <= personal_sync_contract.MAX_SAFE_INTEGER
                   for value in (conflicts, oversized_skipped)):
                raise ValueError("Invalid connection reply counters.")
            records = []
            for sequence, body in enumerate(batches):
                validate_personal_sync_body("personal_sync.batch", body)
                if (body["run_id"] != run_id or body["format"] != run["body"]["format"] or not body["reply"]
                        or body["sequence"] != sequence or body["last"] != (sequence == len(batches) - 1)
                        or body["records_hash"] != batches[0]["records_hash"]
                        or self._note_policy_error(peer_id, "personal_sync.batch", body, True, reader)
                        or self._scoped_data_manifest(peer_id, "personal_sync.batch", body, reader) is None):
                    raise PermissionError("Invalid current connection reply.")
                records.extend(body["records"])
            if records_hash(records) != batches[0]["records_hash"]:
                raise ValueError("Invalid connection reply manifest.")
            personal_sync_contract.validate_selected_records(run["body"], records, complete=True, reply=True)
            originals = self._connection_attachment_sources(records, sources)
            created = now_ms()
            if created >= run["expires_ms"]:
                raise PermissionError("Connection reply run expired.")
            results, attachment_bytes = self._verified_connection_attachments(peer_id, aggregate)
            expires = run["expires_ms"]
            outgoing = [self._connection_frame("personal_sync.attachment_result", body, created, expires) for body in results]
            batch_frames = [self._connection_frame("personal_sync.batch", body, created, expires) for body in batches]
            outgoing.extend(batch_frames)
            def counts(records):
                return {f"{kind}s": sum(record["kind"] == kind for record in records) for kind in ("note", "task", "notebook")}
            report = {"format": run["body"]["format"], "run_id": run_id, "state": "partial" if oversized_skipped else "complete",
                      "trigger": personal_sync_contract.AUTO_CONNECTION_TRIGGER, "transport": self.connection_transports[peer_id],
                      "sent": counts(records), "received": counts(aggregate["records"]), "conflicts": conflicts,
                      "attachments_omitted": 0, "oversized_skipped": oversized_skipped, "started_ms": run["created_ms"],
                      "finished_ms": created, "error": "none",
                      "deletions": dict.fromkeys(("pending", "deleted", "restored", "conflicts", "blocked"), 0),
                      "attachments": dict.fromkeys(("declared", "requested", "sent", "received", "reused", "preserved", "failed", "bytes"), 0)}
            report["deletions"]["trash"] = dict.fromkeys(("notes", "tasks", "notebooks", "attachments"), 0)
            report["attachments"].update(declared=len(originals), requested=len(results), received=len(results),
                                         sent=len(originals), bytes=attachment_bytes + sum(len(raw) for _item, raw in originals))
            validate_personal_sync_body("personal_sync.report", report)
            report_frame = self._connection_frame("personal_sync.report", report, created, expires)
            _, committed = self.store.commit_personal_batch(
                peer_id, message_id, token, connection_messages=(outgoing + [report_frame], authority),
                connection_attachments=(batches[0]["records_hash"], originals))
            if not committed:
                raise PermissionError("Connection batch expired before its reply was stored.")
            self.connection_batch_saves.remove(job)
            self.personal_dispatched.discard(token)
            event = self.personal_commit_events.get(token)
            if event:
                event.set()
            for frame in outgoing:
                self._send_message_locked(reader, peer_id, frame)
            return [frame["message_id"] for frame in batch_frames]

    def _commit_personal_sync(self, peer_id, message_id, token, success):
        with sqlite3.connect(self.store.database_path) as db:
            time_pending = db.execute("SELECT 1 FROM time_batch WHERE peer_id=? AND message_id=?",
                                      (peer_id, message_id)).fetchone()
        if time_pending:
            return self.commit_time_sync(peer_id, message_id, token, success)
        connection_save = None
        connection_results = None
        frames = []
        if success:
            for stored_peer, payload in self.store.ready_personal_domains():
                if stored_peer == peer_id and payload["pending_message_id"] == message_id and payload["commit_token"] == token:
                    if self._note_policy_error(peer_id, payload["kind"], payload["body"], False):
                        return False
            for stored_peer, aggregate in self.store.ready_personal_batches():
                if stored_peer == peer_id and aggregate["message_id"] == message_id and aggregate["commit_token"] == token:
                    if self._note_policy_error(peer_id, "personal_sync.batch", {"run_id": aggregate["run_id"], "records": aggregate["records"]}, False):
                        return False
                    if self.store.run_policy(peer_id, aggregate["run_id"]) == "connection_only":
                        if not aggregate["reply"]:
                            return False  # Initial input completes only together with its protected reply.
                        connection_save = self._confirmed_connection_batch_save(peer_id, message_id, token)
                        if connection_save is None:
                            return False
                        results, _ = self._verified_connection_attachments(peer_id, aggregate)
                        if results:
                            peer, reader = self.store.sole_peer(peer_id), self.connections.get(peer_id)
                            run = self.store._personal_run_record(peer_id, aggregate["run_id"])
                            authority = self._connection_run_authority(peer, reader, run)
                            frames = [self._connection_frame("personal_sync.attachment_result", body, now_ms(), run["expires_ms"])
                                      for body in results]
                            connection_results = (frames, authority)
        if not success:
            if (not self.store.has_personal_batch(peer_id, message_id, token)
                    and not any(item[1]["pending_message_id"] == message_id and
                                item[1]["commit_token"] == token
                                for item in self.store.ready_personal_domains())):
                return False
            with self.lock:
                event = self.personal_commit_events.get(token)
            if event:
                event.set()
            return True
        if self.store.commit_personal_domain(peer_id, message_id, token):
            with self.lock:
                event = self.personal_commit_events.get(token)
                self.personal_dispatched.discard(token)
            if event:
                event.set()
            return True
        attachment_results = self.store.completed_incoming_for_batch(peer_id, message_id, token)
        committed_peer, message_ids = self.store.commit_personal_batch(peer_id, message_id, token,
                                                                      connection_messages=connection_results)
        if committed_peer != peer_id:
            raise ValueError("invalid personal commit peer")
        with self.lock:
            event = self.personal_commit_events.get(token)
            self.personal_dispatched.discard(token)
        if event and message_ids:
            event.set()
        if message_ids:
            if connection_save is not None:
                self.connection_batch_saves.remove(connection_save)
                for frame in frames:
                    self._send_message_locked(reader, peer_id, frame)
                return True
            for run_id, reply, aggregate_hash, digest in attachment_results:
                run = self.store.personal_run(peer_id, run_id)
                self.send_personal_sync(peer_id, "personal_sync.attachment_result", {
                    "format": 2, "run_id": run_id, "reply": reply,
                    "records_hash": aggregate_hash, "sha256": digest,
                    "state": "complete", "error": "none"}, run.get("trigger", "manual"))
        return bool(message_ids)

    def replay_personal_sync(self):
        with self.lock:
            self._replay_personal_sync()

    def _replay_personal_sync(self):
        for peer_id, channel in tuple(self.connections.items()):
            if channel in self.connection_content_received_finals:
                peer = self.store.sole_peer(peer_id)
                if peer is not None:
                    self._advance_incoming_connection_content(peer, channel)
        for peer_id, payload in self.store.ready_personal_domains():
            if personal_actor_contract.is_storage_peer(peer_id):
                continue
            if self.store.sole_peer(peer_id) is None or payload["commit_token"] in self.personal_dispatched:
                continue
            if self._note_policy_error(peer_id, payload["kind"], payload["body"], False):
                continue
            self.personal_dispatched.add(payload["commit_token"])
            payload["transport"] = "wifi"
            self._emit_personal_sync(payload)
        for peer_id, aggregate in self.store.ready_personal_batches():
            if personal_actor_contract.is_storage_peer(peer_id):
                continue
            if self.store.sole_peer(peer_id) is None:
                continue
            if self._note_policy_error(peer_id, "personal_sync.batch", {"run_id": aggregate["run_id"], "records": aggregate["records"]}, False):
                continue
            token = aggregate.pop("commit_token")
            if token in self.personal_dispatched:
                continue
            message_id = aggregate.pop("message_id")
            run = self.store.personal_run(peer_id, aggregate["run_id"])
            format = aggregate["messages"][-1]["body"].get("format", 1)
            transport = (self.connection_transports.get(peer_id, "")
                         if run.get("trigger") == personal_sync_contract.AUTO_CONNECTION_TRIGGER else "wifi")
            if format >= 2 and not self._prepare_format2_aggregate(peer_id, aggregate, transport):
                continue
            self.personal_dispatched.add(token)
            aggregate.pop("messages")
            self._emit_personal_sync({"device_id": peer_id, "transport": transport,
                "kind": "personal_sync.batch", "commit_token": token,
                "pending_message_id": message_id, "body": {
                    "format": format, "run_id": aggregate["run_id"], "batch_id": str(uuid.uuid4()),
                    "sequence": 0, "last": True, "reply": aggregate["reply"],
                    "records": aggregate["records"], "requested_modules": run.get("modules", []),
                    **({"send_item": copy.deepcopy(run["send_item"])} if "send_item" in run else {}),
                    "trigger": run.get("trigger", "manual"),
                    "attachment_data": aggregate.get("attachment_data", {})}})

    def _prepare_format2_aggregate(self, peer_id, aggregate, transport):
        with self.lock:
            return self._prepare_format2_aggregate_locked(peer_id, aggregate, transport)

    def _prepare_format2_aggregate_locked(self, peer_id, aggregate, transport):
        if self._note_policy_error(peer_id, "personal_sync.batch", {"run_id": aggregate["run_id"], "records": aggregate["records"]}, False):
            return False
        messages = aggregate.get("messages", [])
        body = messages[-1]["body"] if messages else {}
        if body.get("format", 1) < 2:
            return True
        run_id = aggregate["run_id"]
        stored = self.store._personal_run_record(peer_id, run_id)
        policy = self.store.run_policy(peer_id, run_id)
        if policy not in {"wifi_only", "any", "connection_only"}:
            return False
        connection_bound = policy == "connection_only"
        expires = stored["expires_ms"] if connection_bound else now_ms() + DAY_MS
        reply, digest = aggregate["reply"], body["records_hash"]
        descriptors = {item["sha256"]: item for record in aggregate["records"]
                       if record["kind"] == "note" for item in record["value"]["attachments"]}
        if len(descriptors) > 256 or sum(item["size"] for item in descriptors.values()) > 50 * 1024 * 1024:
            raise ValueError("attachment run too large")
        for item in descriptors.values():
            self.store.register_incoming_attachment(peer_id, aggregate["run_id"], reply, digest,
                item["sha256"], item["size"], item["mime"], policy, expires,
                item["attachment_id"])
            if not connection_bound and self.store.attachment_missing_ranges(peer_id, aggregate["run_id"], reply, digest, item["sha256"]):
                self.store.reuse_staged_attachment(peer_id, aggregate["run_id"], reply, digest,
                    item, policy, now_ms() + DAY_MS)
        if not connection_bound and any(self.store.attachment_missing_ranges(peer_id, aggregate["run_id"], reply, digest, key)
               for key in descriptors) and self.store.begin_local_attachment_index(
                   peer_id, aggregate["run_id"], reply):
            self.callback("personal_sync_attachment_index", {"device_id": peer_id,
                "run_id": aggregate["run_id"], "reply": reply, "records_hash": digest})
            return False
        wants = [{"sha256": key, "ranges": ranges} for key in sorted(descriptors)
                 if (ranges := self.store.attachment_missing_ranges(peer_id, aggregate["run_id"], reply, digest, key))]
        if connection_bound:
            channel = self.connections.get(peer_id)
            authority = self._connection_run_authority(self.store.sole_peer(peer_id), channel, stored)
            if not self.store.connection_attachment_window_ready(peer_id, run_id, authority, reply, digest, wants):
                return False
        if wants:
            self.callback("personal_sync_progress", {"device_id": peer_id,
                "declared": len(descriptors), "received": len(descriptors) - len(wants),
                "bytes": sum(item["size"] for key, item in descriptors.items()
                             if key not in {want["sha256"] for want in wants})})
            request = {"format": 2, "run_id": aggregate["run_id"], "reply": reply,
                       "records_hash": digest, "wants": wants}
            channel = self.connections.get(peer_id)
            if connection_bound:
                remaining, window = 8, []
                for item in wants:
                    selected = []
                    for start, end in item["ranges"]:
                        length = min(end - start, remaining)
                        selected.append([start, start + length])
                        remaining -= length
                        if not remaining:
                            break
                    window.append({"sha256": item["sha256"], "ranges": selected})
                    if not remaining:
                        break
                request["wants"] = window
                message = self.store.queue(peer_id, "personal_sync.attachment_request", request, DAY_MS, policy,
                                           connection_authority=authority)
                self._send_message_locked(channel, peer_id, message)
                return False
            self.store.remove_kind(peer_id, "personal_sync.attachment_request")
            message = self.store.queue(peer_id, "personal_sync.attachment_request", request, DAY_MS, policy)
            if channel and (policy == "any" or transport == "wifi"):
                self._send_message(channel, peer_id, message)
            return False
        attachment_data = {}
        for key, item in descriptors.items():
            sink = io.BytesIO()
            if not self.store.verify_incoming_attachment(peer_id, aggregate["run_id"], reply, digest, key, sink):
                raise ValueError("invalid attachment content")
            attachment_data[key] = "data:%s;base64,%s" % (item["mime"], base64.b64encode(sink.getvalue()).decode("ascii"))
        aggregate["attachment_data"] = attachment_data
        return True

    def index_local_attachments(self, peer_id, run_id, reply, aggregate_hash, sources):
        with self.lock:
            return self._index_local_attachments(peer_id, run_id, reply, aggregate_hash, sources)

    def _index_local_attachments(self, peer_id, run_id, reply, aggregate_hash, sources):
        if self.store.run_policy(peer_id, run_id) == "connection_only":
            raise PermissionError("Automatic connection attachments require the original reader.")
        if self._note_policy_error(peer_id, "personal_sync.attachment_chunk", {}, False):
            raise PermissionError("note direction is not ready")
        if not isinstance(sources, list) or len(sources) > 256:
            raise ValueError("invalid local attachment index")
        run = self.store.personal_run(peer_id, run_id)
        peer = self.store.peer(peer_id)
        local = (peer or {}).get("local_grants", {}).get("grants", {})
        remote = (peer or {}).get("grants", {}).get("grants", {})
        needed = {"personal_notes_sync"}
        if (not peer or peer.get("state") != "paired" or self.store.sole_peer(peer_id) is None
                or not peer.get("personal_sync", {}).get("own_device")
                or not peer.get("personal_sync", {}).get("remote_own_device")
                or any(not local.get(name) or not remote.get(name) for name in needed)):
            raise PermissionError("personal sync revoked")
        policy = "wifi_only" if run.get("trigger") == "auto_wifi" else "any"
        with sqlite3.connect(self.store.database_path) as db:
            manifests = {row[0]: (row[1], row[2]) for row in db.execute(
                "SELECT sha256,size,mime FROM personal_attachment_transfer WHERE peer_id=? AND run_id=? "
                "AND reply=? AND records_hash=? AND direction='incoming'",
                (peer_id, run_id, int(reply), aggregate_hash))}
        seen = set()
        for source in sources:
            if (not isinstance(source, dict) or set(source) != {"sha256", "data"}
                    or source["sha256"] in seen):
                raise ValueError("invalid local attachment index")
            seen.add(source["sha256"])
            expected = manifests.get(source["sha256"])
            if not expected:
                continue
            mime, raw = decode_attachment_data_url(source["data"])
            if len(raw) != expected[0] or mime != expected[1] or hashlib.sha256(raw).hexdigest() != source["sha256"]:
                continue
            for index, offset in enumerate(range(0, len(raw), CHUNK_RAW)):
                self.store.stage_incoming_attachment(peer_id, run_id, reply, aggregate_hash,
                    source["sha256"], len(raw), mime, index, raw[offset:offset + CHUNK_RAW], policy,
                    now_ms() + DAY_MS, source["sha256"])
        self.replay_personal_sync()

    def _ensure_desktop_updates(self, peer_id, revisions=None):
        revisions = revisions or {}
        available, reason = self.bluetooth_backend.availability()
        capabilities = lambda revision: desktop_capabilities(revision, available, reason)
        peer = self.store.peer(peer_id)
        grants = lambda revision: dict(peer["local_grants"], revision=revision)
        for kind, factory in (("capabilities.update", capabilities),
                              ("grants.update", grants)):
            self.store.remove_kind(peer_id, kind)
            revision = revisions[kind] if kind in revisions else self.store.next_revision(kind)
            body = factory(revision)
            self.store.queue(peer_id, kind, body, DAY_MS)
        with self.lock:
            custom = peer.get("custom_sync", {})
            self.store.remove_kind(peer_id, "personal_sync.settings")
            self.store.queue(peer_id, "personal_sync.settings", {
                "format": 1, "own_device": bool(peer.get("personal_sync", {}).get("own_device"))}, DAY_MS)
            if self._custom_supported(peer) and custom.get("local"):
                self.store.remove_kind(peer_id, "personal_sync.custom_settings")
                self.store.queue(peer_id, "personal_sync.custom_settings", custom["local"], DAY_MS)

    def _queue_native_screen_availability(self, peer_id, channel):
        # Initial bootstrap capabilities have already been acknowledged. Use a
        # new normal capability revision only on this established GUI WLAN owner.
        if not getattr(self, 'native_screen_included', False):
            return
        with self.lock:
            if self.connections.get(peer_id) is not channel or self.connection_transports.get(peer_id) != 'wifi':
                return
            available, reason = self.bluetooth_backend.availability()
            revision = self.store.next_revision('capabilities.update')
            body = desktop_capabilities(revision, available, reason)
            body['items']['device_status']['versions'].append(26)
            self.store.queue(peer_id, 'capabilities.update', body, DAY_MS)

    def _accept(self):
        listener, stopped = self.server, self.stop_event
        while not stopped.is_set() and listener:
            try:
                client, address = listener.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            ip = address[0]
            with self.lock:
                if stopped.is_set():
                    client.close()
                    break
                if sum(self.active_by_ip.values()) >= 8 or self.active_by_ip.get(ip, 0) >= 2:
                    client.close()
                    continue
                self.active_by_ip[ip] = self.active_by_ip.get(ip, 0) + 1
                if not self._start_handler(client, ip, "wifi"):
                    count = self.active_by_ip[ip] - 1
                    if count: self.active_by_ip[ip] = count
                    else: self.active_by_ip.pop(ip, None)

    def _claim_pairing_attempt(self):
        with self.lock:
            if self.pairing_attempt_active:
                return False
            self.pairing_attempt_active = True
            return True

    def _release_pairing_attempt(self):
        with self.lock:
            self.pairing_attempt_active = False

    def _handle(self, sock, ip, transport="wifi", generation=None):
        worker = threading.current_thread()
        with self.lock:
            self._workers.add(worker)
            self._sockets.add(sock)
            current_generation = generation is None or generation == self._generation
        try:
            if self.stop_event.is_set() or not current_generation:
                return
            sock.settimeout(10)
            first = receive_frame(sock, PAIR_FRAME_MAX)
            if first.get("p") != PROTOCOL:
                raise ValueError("wrong protocol")
            if first.get("type") == "pair_init":
                if not self._claim_pairing_attempt():
                    raise ValueError("pairing attempt already active")
                try:
                    self._pair(sock, first, ip)
                finally:
                    self._release_pairing_attempt()
            elif first.get("type") == "pair_finish":
                self._finish_pending(sock, first)
            elif first.get("type") == "session_start":
                expected_peer = ip.removeprefix("bluetooth:") if transport == "bluetooth" else None
                self._session(sock, first, transport, expected_peer)
            else:
                raise ValueError("unexpected first frame")
        except Exception:  # noqa: S110 - Invalid unauthenticated connections are dropped.
            pass
        finally:
            try:
                sock.close()
            except OSError:
                pass
            if transport == "wifi" and current_generation:
                with self.lock:
                    count = self.active_by_ip.get(ip, 1) - 1
                    if count:
                        self.active_by_ip[ip] = count
                    else:
                        self.active_by_ip.pop(ip, None)
            with self.lock:
                self._sockets.discard(sock)
                self._workers.discard(worker)

    @staticmethod
    def _validate_pair_init(value):
        fields = {"p", "type", "pairing_token", "device_id", "role", "display_name",
                  "static_public", "ephemeral_public", "nonce", "versions"}
        if (set(value) != fields or value["p"] != PROTOCOL or value["type"] != "pair_init"
                or value["role"] != "phone" or not valid_uuid(value["device_id"])
                or not isinstance(value["display_name"], str)
                or not 1 <= len(value["display_name"]) <= 60
                or any(ord(char) < 32 for char in value["display_name"])
                or not isinstance(value["versions"], list) or 1 not in value["versions"]
                or len(value["versions"]) not in range(1, 17)
                or len(set(value["versions"])) != len(value["versions"])
                or any(isinstance(item, bool) or not isinstance(item, int)
                       or not 1 <= item <= 65535 for item in value["versions"])):
            raise ValueError("invalid pair_init")
        unb64(value["pairing_token"], 16)
        unb64(value["static_public"], 32)
        unb64(value["ephemeral_public"], 32)
        unb64(value["nonce"], 32)

    def _pair(self, sock, pair_init, source=None):
        from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        self._validate_pair_init(pair_init)
        setup = getattr(self, "setup_pairing", None)
        if setup:
            if not setup["address"].startswith("bluetooth:"):
                import ipaddress
                address = ipaddress.ip_address(source)
                source = str(getattr(address, "ipv4_mapped", None) or address)
            with self.lock:
                if setup["target"] != pair_init["device_id"] or setup["address"] != source:
                    raise ValueError("wrong setup target")
                setup["socket"] = sock
        if (not self.pairing_token or time.monotonic() >= self.pairing_until
                or not hmac.compare_digest(unb64(pair_init["pairing_token"], 16),
                                           self.pairing_token)):
            raise ValueError("pairing window closed")
        previous = self.store.peer(pair_init['device_id'])
        if self.store.peers and (len(self.store.peers) != 1 or previous is None or
                previous.get('static_public') != pair_init['static_public']):
            raise ValueError("phone binding already exists")
        ephemeral = X25519PrivateKey.generate()
        pair_response = {"p": PROTOCOL, "type": "pair_response",
            "device_id": self.store.identity["device_id"], "role": "desktop",
            "display_name": self.store.identity["display_name"],
            "static_public": self.store.identity["static_public"],
            "ephemeral_public": b64(ephemeral.public_key().public_bytes(
                Encoding.Raw, PublicFormat.Raw)), "nonce": b64(os.urandom(32)), "version": 1}
        send_frame(sock, pair_response)
        transcript, key, code = pairing_material(pair_init, pair_response,
                                                  ephemeral, self.store.private)
        attempt_id = str(uuid.uuid4())
        context = {"event": threading.Event(), "decision": True if setup else None, "socket": sock, "mcp_deadline": time.monotonic() + 120,
            "public": {"attempt_id": attempt_id, "code": code, "id": pair_init["device_id"], "name": pair_init["display_name"],
                       "fingerprint": fingerprint(unb64(pair_init["static_public"], 32)), "confirmation_required": setup is None}}
        if setup:
            context["event"].set()
        self.pairings[attempt_id] = context
        try:
            sock.settimeout(120)
            self.callback("pairing_code", {"attempt_id": attempt_id, "code": code,
                "device_id": pair_init["device_id"], "display_name": pair_init["display_name"],
                "fingerprint": fingerprint(unb64(pair_init["static_public"], 32)),
                "confirmation_required": setup is None})
            phone_confirm = receive_frame(sock, PAIR_FRAME_MAX)
            expected = {"p": PROTOCOL, "type": "pair_confirm", "side": "phone",
                        "transcript": b64(transcript), "proof": b64(proof(
                            key, b"magnolie-phone-pair-v1/confirm\0", "phone", transcript))}
            if phone_confirm != expected:
                raise ValueError("invalid phone confirmation")
            if not context["event"].wait(120) or context["decision"] is not True:
                send_frame(sock, {"p": PROTOCOL, "type": "pair_abort",
                                  "reason": "user_cancelled"})
                return
            sock.settimeout(10)
            expires = now_ms() + PAIR_COMMIT_MS
            peer = {}
            local_preferences = previous.get('personal_sync', {}) if previous else {}
            own = True
            auto_wifi = own and local_preferences.get('auto_wifi', True) is True
            local_grants = (json.loads(json.dumps(previous.get('local_grants', desktop_grants())))
                if previous else desktop_grants())
            if previous is None:
                for module in ('personal_notes_sync', 'personal_tasks_sync'):
                    local_grants['grants'][module] = own
            peer.update({"device_id": pair_init["device_id"],
                         "display_name": pair_init["display_name"],
                         "static_public": pair_init["static_public"],
                          "state": "pair_commit_pending", "grants": {"revision": 0, "grants": {name: False for name in GRANT_NAMES}},
                          "local_grants": local_grants,
                         "capabilities": {}, "last_contact_ms": 0,
                          "bluetooth": {"enabled": bool(setup and setup["address"].startswith("bluetooth:")),
                                        "address": setup["address"][10:] if setup and setup["address"].startswith("bluetooth:") else ""},
                          "personal_sync": {"own_device": own, "remote_own_device": False,
                                            "auto_wifi": auto_wifi,
                                           "last_report": {}},
                          "file_pairing_epoch": native_file_pairing_epoch(transcript),
                          "pending_transcript": b64(transcript),
                         "pending_phone_finish_proof": b64(proof(
                             key, b"magnolie-phone-pair-v1/finish\0", "phone", transcript)),
                         "pending_desktop_finish_proof": b64(proof(
                             key, b"magnolie-phone-pair-v1/finish\0", "desktop", transcript)),
                         "pending_expires_ms": expires})
            with self.lock:
                if setup and (self.setup_pairing is not setup or time.monotonic() >= self.pairing_until):
                    raise ValueError("setup invitation expired")
                current = self.store.peer(pair_init['device_id'])
                if current is not previous or any(item['device_id'] != pair_init['device_id'] for item in self.store.peers):
                    raise ValueError('phone binding changed during confirmation')
                self._purge_identifiers(pair_init['device_id'])
                old_channel = self.connections.pop(pair_init['device_id'], None)
                self.connection_transports.pop(pair_init['device_id'], None)
                if old_channel is not None:
                    self._signal_native_webcam_retire(old_channel)
                    self._signal_native_screen_retire(old_channel)
                    try:
                        old_channel.sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    old_channel.sock.close()
                self.store.peers = [peer]
                self.store.save_peers()
                if previous is None:
                    self.store.remember_initial_skip_deletions(peer["device_id"], False)
            send_frame(sock, {"p": PROTOCOL, "type": "pair_confirm", "side": "desktop",
                "transcript": b64(transcript), "proof": b64(proof(
                    key, b"magnolie-phone-pair-v1/confirm\0", "desktop", transcript))})
            phone_finish = receive_frame(sock, PAIR_FRAME_MAX)
            self._commit_pending(sock, peer, phone_finish)
        finally:
            self.pairings.pop(attempt_id, None)
        self.pairing_token = None
        self.pairing_until = 0
        self._ensure_pairing_available()
        self._publish()
        self.callback("paired", {"device_id": peer["device_id"],
                                  "display_name": peer["display_name"]})
        self.callback("status", self.report())

    def _finish_pending(self, sock, finish):
        candidates = [peer for peer in self.store.peers
                      if peer.get("state") == "pair_commit_pending"
                      and peer.get("pending_expires_ms", 0) > now_ms()
                      and finish.get("transcript") == peer.get("pending_transcript")]
        if len(candidates) != 1:
            raise ValueError("unknown pending finish")
        self._commit_pending(sock, candidates[0], finish)

    def _commit_pending(self, sock, peer, finish):
        expected = {"p": PROTOCOL, "type": "pair_finish", "side": "phone",
                    "transcript": peer["pending_transcript"],
                    "proof": peer["pending_phone_finish_proof"]}
        if finish != expected or peer["pending_expires_ms"] <= now_ms():
            raise ValueError("invalid phone finish")
        response = {"p": PROTOCOL, "type": "pair_finish", "side": "desktop",
                    "transcript": peer["pending_transcript"],
                    "proof": peer["pending_desktop_finish_proof"]}
        for name in ("pending_transcript", "pending_phone_finish_proof",
                     "pending_desktop_finish_proof", "pending_expires_ms"):
            peer.pop(name, None)
        peer["state"] = "paired"
        peer["last_contact_ms"] = now_ms()
        self.store.save_peers()
        send_frame(sock, response)

    def _session(self, sock, start, transport="wifi", expected_peer=None):
        from cryptography.hazmat.primitives.asymmetric.x25519 import (X25519PrivateKey,
                                                                      X25519PublicKey)
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        authenticated_store = self.store
        authenticated_identity = dict(authenticated_store.identity)
        file_generation = self._generation
        fields = {"p", "type", "sid", "from", "to", "initiator_role",
                  "ephemeral_public", "nonce", "versions", "mac"}
        if (set(start) != fields or start["p"] != PROTOCOL
                or start["type"] != "session_start" or start["initiator_role"] != "phone"
                or start["to"] != authenticated_identity["device_id"]
                or not valid_uuid(start["from"])
                or not isinstance(start["versions"], list)
                or len(start["versions"]) not in range(1, 17)
                or len(set(start["versions"])) != len(start["versions"])
                or any(isinstance(item, bool) or not isinstance(item, int)
                       or not 1 <= item <= 65535 for item in start["versions"])
                or 1 not in start["versions"]):
            raise ValueError("invalid session_start")
        sid = unb64(start["sid"], 16)
        unb64(start["nonce"], 32)
        peer_ephemeral = X25519PublicKey.from_public_bytes(
            unb64(start["ephemeral_public"], 32))
        peer = self.store.peer(start["from"])
        if not peer or peer.get("state") != "paired":
            raise ValueError("unknown phone")
        authenticated_peer = dict(peer)
        if expected_peer is not None and peer["device_id"] != expected_peer:
            raise ValueError("RFCOMM phone does not match configured peer")
        ids = sorted([peer["device_id"].encode(), authenticated_identity["device_id"].encode()])
        ids = ids[0] + b"\0" + ids[1]
        shared = authenticated_store.private.exchange(X25519PublicKey.from_public_bytes(
            unb64(peer["static_public"], 32)))
        if shared == b"\0" * 32:
            raise ValueError("invalid static key")
        static_root = hkdf(shared,
            hashlib.sha256(b"magnolie-phone-fs1/static-salt\0" + ids).digest(),
            b"magnolie-phone-fs1/static-root\0" + ids, 32)
        auth_key = hkdf(static_root, None, b"magnolie-phone-fs1/auth\0", 32)
        start_without_mac = dict(start)
        start_without_mac.pop("mac")
        expected_mac = hmac.new(auth_key, b"magnolie-phone-fs1/start\0" +
                                canonical(start_without_mac), hashlib.sha256).digest()
        if not hmac.compare_digest(unb64(start["mac"], 32), expected_mac):
            raise ValueError("invalid start MAC")
        ephemeral = X25519PrivateKey.generate()
        response_without_mac = {"p": PROTOCOL, "type": "session_response",
            "sid": start["sid"], "from": authenticated_identity["device_id"],
            "to": peer["device_id"], "ephemeral_public": b64(
                ephemeral.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)),
            "nonce": b64(os.urandom(32)), "version": 1}
        response_mac = hmac.new(auth_key, b"magnolie-phone-fs1/response\0" +
            canonical(start) + canonical(response_without_mac), hashlib.sha256).digest()
        response = dict(response_without_mac, mac=b64(response_mac))
        send_frame(sock, response)
        transcript = hashlib.sha256(canonical(start) + canonical(response)).digest()
        exchanged = ephemeral.exchange(peer_ephemeral)
        if exchanged == b"\0" * 32:
            raise ValueError("invalid ephemeral key")
        salt = hmac.new(static_root, b"magnolie-phone-fs1/session-salt\0" + transcript,
                        hashlib.sha256).digest()
        material = hkdf(exchanged, salt,
                        b"magnolie-phone-fs1/session-keys\0" + transcript, 72)
        channel = SecureChannel(sock, sid, material[36:68], material[68:72],
                                material[0:32], material[32:36])
        channel.sync_activity = self._native_sync_activity
        capability_revision = self.store.next_revision("capabilities.update")
        grant_revision = self.store.next_revision("grants.update")
        ready = channel.receive()
        if (set(ready) != {"type", "connection_id", "capabilities_revision",
                           "last_received_seq"} or ready["type"] != "session_ready"
                or not valid_uuid(ready["connection_id"], 4)
                or isinstance(ready["capabilities_revision"], bool)
                or not isinstance(ready["capabilities_revision"], int)
                or ready["capabilities_revision"] < 1
                or ready["last_received_seq"] != -1):
            raise ValueError("invalid session_ready")
        channel.send({"type": "session_ready", "connection_id": str(uuid.uuid4()),
                      "capabilities_revision": capability_revision, "last_received_seq": -1})
        peer_id = peer["device_id"]
        activated = False
        remote_unpaired = False
        try:
            self._ensure_desktop_updates(peer_id, {
                "capabilities.update": capability_revision, "grants.update": grant_revision})
            self._queue_note_settings(peer_id, channel, force=True)
            control_ids = {message["message_id"] for message in self.store.pending(peer_id, transport)
                           if message["kind"] in {"capabilities.update", "grants.update"}}
            for message in self.store.pending(peer_id, transport):
                self._send_message(channel, peer_id, message)
            sock.settimeout(10)
            deadline = time.monotonic() + 10
            while control_ids and time.monotonic() < deadline:
                payload = channel.receive()
                if payload.get("type") == "ack":
                    message_id = payload.get("message_id")
                    self._payload(peer, channel, payload)
                    if message_id in control_ids:
                        if payload.get("status") not in {"accepted", "duplicate"}:
                            self.connection_errors[peer_id] = "protocol_mismatch"
                            raise ValueError("desktop control update rejected")
                        control_ids.remove(message_id)
                else:
                    self._payload(peer, channel, payload)
            if control_ids:
                raise TimeoutError("desktop control update acknowledgement timeout")
            file_binding = (self._native_file_module('magnolie_file_native_authority').capture_authenticated_binding(
                authenticated_identity, authenticated_peer, file_generation, authenticated_store) if self._native_photo_built else None)
            self._activate_connection(peer_id, channel, transport, file_binding=file_binding)
            activated = True
            self.connection_errors.pop(peer_id, None)
            peer["last_contact_ms"] = int(time.time() * 1000)
            self.store.save_peers()
            if file_binding is not None:self._resume_automatic_photos(peer,channel)
            sock.settimeout(1)
            # Let the Notes reader initiate after its control phase. A
            # desktop-first probe can reach Notes while its reader is still
            # pre-active, where the private lane must not ACK or retain it.
            self._queue_native_screen_availability(peer_id, channel)
            self.callback("status", self.report())
            last_incoming = time.monotonic()
            while self.enabled and not self.stop_event.is_set():
                self._pump_gui_connection_content_start(peer, channel)
                self._pump_connection_content_original_results(peer, channel)
                self._pump_gui_connection_content_batches(peer, channel)
                try:
                    payload = channel.receive()
                    last_incoming = time.monotonic()
                    if payload.get("type") == "close" and set(payload) == {"type", "reason"}:
                        if payload["reason"] not in {"normal", "shutdown", "better_transport",
                                                     "unpaired", "protocol_upgrade"}:
                            raise ValueError("invalid close reason")
                        remote_unpaired = payload["reason"] == "unpaired"
                        break
                    if payload.get('type') == 'desktop_screen_draft':
                        draft = self._desktop_screen_draft_dispatch
                        if transport == 'wifi' and draft is not None:
                            draft.receive_authenticated(authenticated_store, file_generation, authenticated_peer, channel, payload)
                        continue
                    self._payload(peer, channel, payload)
                except socket.timeout:
                    now = time.monotonic()
                    if now - last_incoming >= 75:
                        raise TimeoutError("phone heartbeat timeout") from None
                    if now - channel.last_send >= 25:
                        channel.send({"type": "ping", "ping_id": str(uuid.uuid4()),
                                      "sent_ms": now_ms()})
                    with self.lock:
                        try:
                            authority = self._connection_automation_authority(peer, channel)
                        except PermissionError:
                            authority = None
                    self._pump_pending(channel, peer["device_id"], transport, connection_authority=authority)
        finally:
            self._signal_native_webcam_retire(channel)
            self._signal_native_screen_retire(channel)
            self._end_native_file_connection(channel)
            with self.lock:
                self._file_channel_bindings.pop(channel, None)
            if activated and self.connections.get(peer_id) is channel:
                self._purge_identifiers(peer_id)
                self.connections.pop(peer_id, None)
                self.connection_transports.pop(peer_id, None)
            try:
                sock.close()
            except OSError:
                pass
            if remote_unpaired:
                self.remove(peer_id)
            else:
                self.callback("status", self.report())

    def _activate_connection(self, peer_id, channel, transport, *, file_binding=None):
        with self.lock:
            if self.stop_event.is_set():
                raise OSError("phone service stopped")
            if file_binding is not None:
                AuthenticatedNativeFileBinding = self._native_file_module('magnolie_file_native_authority').AuthenticatedNativeFileBinding
                if (type(file_binding) is not AuthenticatedNativeFileBinding or file_binding.store_owner is not self.store
                        or file_binding.generation != self._generation or file_binding.peer_id != peer_id):
                    raise OSError('file_authority_native_channel_changed')
            current = self.connections.get(peer_id)
            current_transport = self.connection_transports.get(peer_id)
            if transport == "bluetooth" and current_transport == "wifi":
                channel.send({"type": "close", "reason": "better_transport"})
                raise OSError("WLAN is already active")
            self._purge_identifiers(peer_id)
            # A fresh authenticated session must observe its own current call.
            # Retained ringing state must not mint tickets for the new transport.
            pending_call = self.incoming_calls.get(peer_id) if self.incoming_call_channels.get(peer_id) is channel else None
            if pending_call is None:
                self.incoming_calls.pop(peer_id, None)
                self.incoming_call_channels.pop(peer_id, None)
                self.call_context_receipts.pop(peer_id, None)
            self.call_action_tickets = {key: value for key, value in self.call_action_tickets.items()
                if value[0] != peer_id}
            self.connections[peer_id] = channel
            if file_binding is not None:
                self._file_channel_bindings[channel] = file_binding
            self.connection_transports[peer_id] = transport
        if current and current is not channel:
            self._signal_native_webcam_retire(current)
            self._signal_native_screen_retire(current)
            self._end_native_file_connection(current)
            try:
                current.send({"type": "close", "reason": "better_transport"})
            except Exception:  # noqa: S110 - Transport replacement continues after send failure.
                pass
            try:
                current.sock.close()
            except OSError:
                pass

        # A call can arrive during the authenticated control-message handshake.
        # Re-present only that exact channel's observation once it is activated.
        if pending_call is not None:
            peer = self.store.peer(peer_id) or {}
            self.callback("incoming_call", enrich_call(dict(pending_call,
                device_id=peer_id, display_name=peer.get("display_name", ""))))

    def _close_connection(self, peer_id, reason):
        self._purge_identifiers(peer_id)
        channel = self.connections.get(peer_id)
        if not channel:
            return
        self._signal_native_webcam_retire(channel)
        self._signal_native_screen_retire(channel)
        self._end_native_file_connection(channel)
        try:
            channel.send({"type": "close", "reason": reason})
        except Exception:  # noqa: S110 - Closing a failed transport is best effort.
            pass
        try:
            channel.sock.close()
        except OSError:
            pass

    def _bluetooth_loop(self):
        while self.enabled and not self.stop_event.wait(1):
            self._bluetooth_tick()

    def _bluetooth_tick(self, now=None):
        if self.pairing_attempt_active:
            return
        now = time.monotonic() if now is None else now
        for peer in list(self.store.peers):
            peer_id = peer["device_id"]
            if peer.get("state") == "pair_commit_pending" and peer.get("pending_expires_ms", 0) <= now_ms():
                continue
            config = peer.get("bluetooth", {})
            transport = self.connection_transports.get(peer_id)
            if transport == "wifi":
                self.wifi_missing_since.pop(peer_id, None)
                continue
            if not config.get("enabled") or transport == "bluetooth":
                continue
            missing_since = self.wifi_missing_since.setdefault(peer_id, now)
            if (now - missing_since < BLUETOOTH_FALLBACK_SECONDS
                    or now < self.bluetooth_retry_at.get(peer_id, 0)):
                continue
            self.bluetooth_retry_at[peer_id] = now + BLUETOOTH_RETRY_SECONDS
            if not self.bluetooth_backend.paired(config["address"]):
                continue
            try:
                sock = self.bluetooth_backend.connect(config["address"], BLUETOOTH_UUID, self.stop_event)
                sock.settimeout(10)
                if self.stop_event.is_set() or not self.enabled:
                    sock.close()
                    continue
            except Exception:  # noqa: S112 - Bluetooth fallback retries after its backoff.
                continue
            self._start_handler(sock, "bluetooth:" + peer_id, "bluetooth")

    def _payload(self, peer, channel, payload, scoped_reference=None):
        # Drop this unregistered namespace outside the original active reader
        # (including pre-activation, replay/scopes, and without a native owner).
        if payload.get('type') == 'desktop_screen_draft':
            return
        if getattr(self,'_native_media_support_checked',False) and payload.get('kind')=='media_support.hello':
            if scoped_reference is None and self._native_photo_built:
                support = self._native_file_module('magnolie_media_support')
                body=payload.get('body')
                feature=body.get('feature') if type(body) is dict else None
                if support.valid(payload,now_ms(),feature):
                    attempt=self._begin_native_media_support(peer,channel,feature=feature)
                    if attempt is not None:
                        was_ready=attempt.supports(channel)
                        attempt.receive(channel,payload)
                        if feature==support.SHARED_SETTINGS:self._project_native_media_support(peer,channel,attempt)
                        elif not was_ready and attempt.supports(channel):self._project_native_image_batch(channel)
            return  # This private lane never persists a discovery message.
        if is_reserved_screen_control(payload):
            self._screen_dispatch.receive(peer, channel, payload)
            return
        if is_reserved_webcam_control(payload):
            self._receive_native_webcam_message(peer, channel, payload)
            return
        # Reserved frames use only the admitted native route, never ordinary replay/GUI handlers.
        if is_reserved_file_message(payload):
            self._receive_native_file_message(peer, channel, payload)
            return
        if personal_actor_contract.is_reserved_message(payload):
            self._receive_personal_actor(peer, channel, payload)
            return
        if payload.get("kind") == time_control_contract.REPORT:
            self._receive_time_control_report(peer, channel, payload)
            return
        if payload.get("kind") == time_control_contract.REQUEST:
            return  # Desktop is not the native running-timer owner.
        if payload.get("type") in ("ping", "pong") and set(payload) == {
                "type", "ping_id", "sent_ms"}:
            if (not valid_uuid(payload["ping_id"], 4)
                    or not valid_timestamp(payload["sent_ms"])):
                raise ValueError("invalid heartbeat")
            if payload["type"] == "pong":
                return
            channel.send({"type": "pong", "ping_id": payload["ping_id"],
                          "sent_ms": payload["sent_ms"]})
            return
        if payload.get("type") == "ack" and set(payload) == {
                "type", "message_id", "status", "error"}:
            phone_ack_contract.validate(payload)
            if self._handle_connection_content_start_ack(peer, channel, payload):
                return
            if self._handle_connection_content_batch_ack(peer, channel, payload):
                return
            if (scoped_reference is None and getattr(self,'_native_media_support_checked',False)
                    and self._native_media_support_ack(peer,channel,payload)):
                return
            screen = getattr(self, '_screen_dispatch', None)
            if screen is not None and screen.ack(channel, payload):
                return
            if self._consume_native_webcam_ack(channel, payload):
                return
            with self.lock:
                connection=getattr(self,'_native_file_connections',{}).get(channel)
                binding=getattr(self,'_file_channel_bindings',{}).get(channel)
                native_media_ack=(connection is not None and binding is not None and
                    self._current_native_file_binding(peer.get('device_id'),peer.get('static_public'),channel,binding.generation) is binding)
            if native_media_ack and connection.receive_media_ack(payload):return
            if personal_actor_contract.is_reserved_message(self.store.outbox_message(peer["device_id"], payload["message_id"])):
                return
            if payload["status"] == "rejected":
                with self.lock:
                    for request in list(self.contact_requests.values()) + list(self.developer_requests.values()) + list(self.mcp_status_requests.values()) + list(self.time_control_requests.values()):
                        if (request.get("message_id") == payload["message_id"] and
                                (request["peer"], request["key"], request["channel"]) ==
                                (peer["device_id"], peer["static_public"], channel) and
                                self.connections.get(peer["device_id"]) is channel and
                                (self.store.peer(peer["device_id"]) or {}).get("static_public") == request["key"] and
                                time.monotonic() < request["deadline"] and request["result"] is None):
                            request["error"] = payload["error"]
                            request["event"].set()
                            return
            ack_policy = self.store.outbox_policy(peer["device_id"], payload["message_id"],
                scope_check=lambda reference: self.current_content_scope(peer["device_id"], peer["static_public"], reference))
            if ack_policy == "expired":
                raise ValueError("acknowledgement for expired message or run")
            if (ack_policy == "invalid" or ack_policy == "wifi_only"
                    and self.connection_transports.get(peer["device_id"]) != "wifi"):
                raise ValueError("acknowledgement violates current transport or content scope policy")
            if ack_policy == "connection_only":
                peer_id = peer["device_id"]
                with self.lock:
                    message_id = payload["message_id"]
                    if self.store.outbox_policy(peer_id, message_id, require_attempt=True) != "connection_only":
                        raise ValueError("acknowledgement violates current connection policy")
                    queued = self.store.outbox_message(peer_id, message_id)
                    try:
                        run = self.store._personal_run_record(peer_id, queued["body"]["run_id"])
                        self._connection_run_authority(peer, channel, run)
                        if self._scoped_data_manifest(peer_id, queued["kind"], queued["body"], channel) is None:
                            raise PermissionError("Connection reply has no current scope.")
                    except PermissionError as error:
                        raise ValueError("acknowledgement violates current connection policy") from error
                    accepted = self.store.acknowledge_connection_reply(peer_id, message_id, payload["status"], payload["error"])
                    if accepted and queued["kind"] == "personal_sync.request":
                        for pending in self.store.pending(peer_id, self.connection_transports[peer_id],
                                connection_authority=run["connection_authority"]):
                            if pending["kind"] == "personal_sync.batch" and pending["body"].get("run_id") == run["body"]["run_id"]:
                                self._send_message_locked(channel, peer_id, pending)
                    if accepted and queued["kind"] == "personal_sync.report" and queued["body"]["state"] == "complete":
                        self._record_personal_success(peer_id, peer["static_public"], run["body"]["run_id"],
                                                      personal_sync_contract.AUTO_CONNECTION_TRIGGER, channel)
                return
            queued = self.store.outbox_message(peer["device_id"], payload["message_id"])
            if queued and queued.get("kind") == shared_sync_contract.KIND:
                with self.lock:
                    peer_id = peer["device_id"]
                    current = self.store.sole_peer(peer_id)
                    if (not current or current["static_public"] != peer["static_public"]
                            or self.connections.get(peer_id) is not channel):
                        return
                    session = self._shared_session(current, channel)
                    receipt = session.get("sent_settings_receipt")
                    if (receipt is None or receipt[0] != payload["message_id"] or queued["body"] != session["sent"]
                            or self.store.outbox_message(peer_id, payload["message_id"]) != queued):
                        return
                    session["last_ack"] = {"status": payload["status"], "error": payload["error"]}
                    if payload["status"] in {"accepted", "duplicate"} and payload["error"] == "none":
                        session["acknowledged_content_settings"] = receipt[1]
                    if session["last_ack"] != {"status": "rejected", "error": "temporary_failure"}:
                        self.store.acknowledge(peer_id, payload["message_id"])
                return
            if payload["status"] == "rejected" and payload["error"] == "temporary_failure":
                return
            success = None
            if payload["status"] in {"accepted", "duplicate"} and queued and queued.get("kind") == "personal_sync.report":
                try:
                    report = validate_personal_sync_body("personal_sync.report", queued["body"])
                    run = self.store.personal_run(peer["device_id"], report["run_id"])
                    if report["state"] == "complete" and report["error"] == "none" and run.get("trigger") == report["trigger"]:
                        success = (report["run_id"], report["trigger"])
                except (ValueError, KeyError):
                    pass
            decision_id = self.store.acknowledge(peer["device_id"], payload["message_id"],
                (lambda body: self.callback("personal_custom_ack", {"device_id": peer["device_id"], "body": body}))
                if payload["status"] in {"accepted", "duplicate"} else None)
            if decision_id and payload["status"] in {"accepted", "duplicate"}:
                self.callback("personal_decision_accepted", {"device_id": peer["device_id"],
                              "decision_id": decision_id})
            if success:
                self._record_personal_success(peer["device_id"], peer["static_public"], *success, channel)
            return
        if payload.get("type") != "message":
            raise ValueError("unsupported secure payload")
        fields = {"type", "v", "message_id", "kind", "created_ms", "expires_ms", "body"}
        received = now_ms()
        if (set(payload) != fields or payload["v"] != 1 or not valid_uuid(
                payload["message_id"], 4) or not isinstance(payload["kind"], str)
                or not valid_timestamp(payload["created_ms"])
                or not valid_timestamp(payload["expires_ms"])
                or payload["expires_ms"] <= payload["created_ms"]
                or payload["expires_ms"] - payload["created_ms"] > 30 * DAY_MS
                or payload["created_ms"] > received + CLOCK_SKEW_MS):
            raise ValueError("invalid message")
        kind = payload["kind"]
        if kind == personal_sync_contract.CONNECTION_DATA_KIND:
            error = "not_granted"
            try:
                personal_sync_contract.validate_connection_data(payload["body"])
                if payload["expires_ms"] <= received:
                    error = "expired"
                elif payload["expires_ms"] - payload["created_ms"] > (
                        3_600_000 if payload["body"]["kind"] in {"personal_sync.request", "personal_sync.batch"} else DAY_MS):
                    error = "invalid_schema"
                elif payload["body"]["kind"] == "personal_sync.request":
                    self._receive_connection_content_start(peer, channel, payload)
                    return
                elif payload["body"]["kind"] == "personal_sync.batch":
                    self._receive_connection_content_batch(peer, channel, payload)
                    return
                elif payload["body"]["kind"] == "personal_sync.attachment_request":
                    self._send_connection_content_original_window(peer, channel, payload)
                    return
                elif payload["body"]["kind"] == "personal_sync.attachment_result":
                    self._receive_connection_content_original_result(peer, channel, payload)
                    return
                elif payload["body"]["kind"] == "personal_sync.attachment_chunk":
                    self._receive_connection_content_original_chunk(peer, channel, payload)
                    return
                elif payload["body"]["kind"] == "personal_sync.report":
                    self._receive_connection_content_report(peer, channel, payload)
                    return
            except (ValueError, TypeError, KeyError):
                error = "invalid_schema"
            except PermissionError:
                error = "not_granted"
            except sqlite3.Error:
                error = "temporary_failure"
            channel.send({"type": "ack", "message_id": payload["message_id"], "status": "rejected", "error": error})
            return
        if kind == content_scope_contract.DATA_KIND:
            bound_status = None
            reply_frames = []
            try:
                wrapped = content_scope_contract.validate_data(payload["body"])
                if (payload["expires_ms"] <= received or payload["expires_ms"] - payload["created_ms"] >
                        (3600000 if wrapped["kind"] == "personal_sync.request" else DAY_MS)):
                    raise ValueError("expired or excessive scoped message lifetime")
                with self.lock:
                    current = self.store.sole_peer(peer["device_id"])
                    if not current or current["static_public"] != peer["static_public"] or self.connections.get(peer["device_id"]) is not channel:
                        raise PermissionError("Scoped data peer changed.")
                    if (wrapped["kind"] == "personal_sync.request"
                            and wrapped["body"]["trigger"] == personal_sync_contract.AUTO_CONNECTION_TRIGGER
                            and current["device_id"] >= self.store.identity["device_id"]):
                        raise PermissionError("The phone is not the elected connection initiator.")
                    manifest = self.current_content_scope(peer["device_id"], peer["static_public"], wrapped["scope"])
                    inner_kind, body = content_scope_contract.unwrap(wrapped, manifest)
                    inner_message = dict(payload, kind=inner_kind, body=body)
                    previous = self.store.dedupe_result(peer["device_id"], payload["message_id"])
                    if previous and not self.store.received_matches(peer["device_id"], inner_message):
                        raise ValueError("conflicting scoped data message identity")
                    if inner_kind == "personal_sync.request":
                        if body["trigger"] == "auto_wifi" and self.connection_transports.get(peer["device_id"]) != "wifi":
                            raise ValueError("auto sync received outside wifi")
                        authority = None
                        request_hash = None
                        if body["trigger"] == personal_sync_contract.AUTO_CONNECTION_TRIGGER:
                            authority = self._connection_automation_authority(current, channel, body)
                            request_hash = hashlib.sha256(canonical(payload)).digest()
                            previous_start = self.connection_received_starts.get(channel)
                            if previous_start is not None and previous_start != request_hash:
                                raise PermissionError("This reader already admitted an automatic request.")
                            active = self.store.active_auto_run(peer["device_id"], connection_authority=authority)
                            if active and active != body["run_id"]:
                                raise PermissionError("Another automatic run is active.")
                        self.store.remember_scoped_run(peer["device_id"], peer["static_public"], body, wrapped["scope"],
                                                       payload["expires_ms"], connection_authority=authority)
                        if request_hash is not None:
                            self.connection_received_starts[channel] = request_hash
                    elif self.store.scoped_run_reference(peer["device_id"], peer["static_public"], body["run_id"]) != wrapped["scope"]:
                        raise PermissionError("Scoped run binding missing or different.")
                    if inner_kind == "personal_sync.report" and body["trigger"] == personal_sync_contract.AUTO_CONNECTION_TRIGGER:
                        run = self.store._personal_run_record(peer["device_id"], body["run_id"])
                        authority = self._connection_run_authority(current, channel, run)
                        if body["transport"] != self.connection_transports[peer["device_id"]]:
                            raise PermissionError("Connection report transport changed.")
                        bound_status = self.store.receive_connection_report(peer["device_id"], inner_message, authority)
                    if inner_kind in {"personal_sync.attachment_request", "personal_sync.attachment_result"}:
                        run = self.store._personal_run_record(peer["device_id"], body["run_id"])
                        if run and "connection_start_id" in run:
                            authority = self._connection_run_authority(current, channel, run)
                            if self._note_policy_error(peer["device_id"], inner_kind, body, False, channel):
                                raise PermissionError("Initial attachment controls changed.")
                            if not previous:
                                reply_frames = self.store.receive_connection_start_attachment(peer["device_id"], inner_message, authority)
                            elif previous[0] != "accepted":
                                raise PermissionError("Initial attachment has no accepted receipt.")
                            bound_status = "duplicate" if previous else "accepted"
                # The ordinary data path retains its staging, receipts and commit handling.
                # Never hold the service lock while that path waits for the GUI commit.
                if bound_status is None:
                    self._payload(peer, channel, inner_message, scoped_reference=wrapped["scope"])
                    return
            except PermissionError:
                error = "not_granted"
            except (ValueError, TypeError, KeyError):
                error = "invalid_schema"
            except (OSError, RuntimeError, sqlite3.Error):
                error = "temporary_failure"
            else:
                with self.lock:
                    if self._note_policy_error(peer["device_id"], inner_kind, body, False, channel):
                        return
                    channel.send({"type": "ack", "message_id": payload["message_id"], "status": bound_status, "error": "none"})
                    for frame in reply_frames:
                        self._send_message_locked(channel, peer["device_id"], frame)
                    if inner_kind == "personal_sync.report" and self._record_personal_success(
                            peer["device_id"], peer["static_public"], body["run_id"], body["trigger"], channel):
                        self._emit_personal_sync({"device_id": peer["device_id"], "transport": body["transport"],
                            "kind": inner_kind, "body": body})
                return
            channel.send({"type": "ack", "message_id": payload["message_id"], "status": "rejected", "error": error})
            return
        if kind == content_scope_contract.KIND:
            status, error = "accepted", "none"
            manifest = None
            try:
                content_scope_contract.validate_part(payload["body"])
                if payload["expires_ms"] <= received or payload["expires_ms"] - payload["created_ms"] > 60000:
                    raise ValueError("expired content scope")
                with self.lock:
                    current = self.store.sole_peer(peer["device_id"])
                    if not current or current["static_public"] != peer["static_public"]:
                        raise PermissionError
                    self._require_content_scope_controls(current, channel)
                    if self.store.dedupe_result(peer["device_id"], payload["message_id"]) and not self.store.received_matches(peer["device_id"], payload):
                        raise ValueError("conflicting content scope message identity")
                    binding = (peer["device_id"], peer["static_public"], id(channel))
                    session = self.content_scope_sessions.setdefault(channel, content_scope_contract.ScopeSession(binding))
                    manifest = session.receive(binding, payload["body"])
                    self.store.remember_message(peer["device_id"], payload, status, error)
            except PermissionError:
                status, error = "rejected", "not_granted"
            except (ValueError, TypeError):
                status, error = "rejected", "invalid_schema"
            except (OSError, RuntimeError, sqlite3.Error):
                status, error = "rejected", "temporary_failure"
            channel.send({"type": "ack", "message_id": payload["message_id"], "status": status, "error": error})
            if status == "accepted" and manifest is not None:
                self.callback("personal_collection", {"device_id": peer["device_id"],
                    "fingerprint": fingerprint(unb64(peer["static_public"], 32)), "members": manifest["members"],
                    "connection_start": self.gui_connection_start_ready(peer["device_id"])})
            return
        if kind == shared_sync_contract.KIND:
            status, error = "accepted", "none"
            stage = "schema"
            merge_checks = None
            rejection = None
            try:
                shared_sync_contract.validate(payload["body"])
                stage = "expiry"
                if payload["expires_ms"] <= received or payload["expires_ms"] - payload["created_ms"] > DAY_MS:
                    raise ValueError("expired shared settings")
                with self.lock:
                    stage = "controls"
                    current = self.store.sole_peer(peer["device_id"])
                    if (not current or current["static_public"] != peer["static_public"] or
                            self.connections.get(peer["device_id"]) is not channel):
                        raise PermissionError
                    saved = self.store.shared_settings(peer["device_id"], peer["static_public"])
                    local_actor = self.store.identity["device_id"]
                    merge_checks = {}
                    for field, edits in payload["body"]["settings"].items():
                        own = saved["settings"].get(field, {}).get(local_actor) if saved else None
                        echo = edits.get(local_actor)
                        merge_checks[field] = {
                            "foreign_actor": bool(set(edits) - {local_actor, peer["device_id"]}),
                            "local_counter": own["counter"] if own else None,
                            "echo_counter": echo["counter"] if echo else None,
                            "echo_value_matches": bool(own and echo and own["value"] == echo["value"]),
                            "peer_counter": edits.get(peer["device_id"], {}).get("counter")}
                    # Authenticated wire metadata is observable even while the GUI
                    # is hidden. This never authorizes a merge or stores the body.
                    self._shared_session(current, channel)["wire_comparison"] = merge_checks
                    if not self._shared_controls_ready(current, channel):
                        if (not self.personal_sync_available() and
                                self._shared_connection_controls_ready(current, channel)):
                            # GUI readiness is transient, not a revoked grant.
                            # Keep the peer's existing bounded outbox retry alive.
                            raise RuntimeError("Shared settings await native GUI readiness.")
                        raise PermissionError
                    stage = "initialized"
                    if saved is None:
                        raise RuntimeError("Local shared preferences have not been initialized.")
                    stage = "identity"
                    previous = self.store.dedupe_result(peer["device_id"], payload["message_id"])
                    if previous and not self.store.received_matches(peer["device_id"], payload):
                        raise ValueError("conflicting shared settings identity")
                    stage = "merge"
                    self.store.merge_shared_settings(peer["device_id"], peer["static_public"], payload["body"])
                    self._shared_session(current, channel)["received"] = json.loads(json.dumps(payload["body"]))
                    stage = "persist"
                    self.store.remember_message(peer["device_id"], payload, status, error)
                    self._queue_shared_settings(peer["device_id"], channel)
            except PermissionError:
                status, error = "rejected", "not_granted"
            except (ValueError, TypeError) as failure:
                status, error = "rejected", "invalid_schema"
                reasons = {"shared settings belong to a different paired device": "foreign_actor",
                    "unknown local setting echo": "unknown_local_echo",
                    "conflicting local setting echo": "conflicting_local_echo",
                    "conflicting shared setting edit": "conflicting_peer_edit"}
                rejection = reasons.get(str(failure)) if stage == "merge" else None
            except (OSError, RuntimeError, sqlite3.Error):
                status, error = "rejected", "temporary_failure"
            with self.lock:
                if (self.connections.get(peer["device_id"]) is channel and
                        (self.store.peer(peer["device_id"]) or {}).get("static_public") == peer["static_public"]):
                    self._shared_session(peer, channel)["last_incoming"] = {
                        "status": status, "error": error, "stage": stage}
                    if stage == "merge" and rejection:
                        self._shared_session(peer, channel)["last_incoming"].update(
                            {"merge_rejection": rejection, "merge_checks": merge_checks})
            channel.send({"type": "ack", "message_id": payload["message_id"], "status": status, "error": error})
            self.callback("status", self.report())
            return
        if kind in time_sync_contract.KINDS:
            status, error = "accepted", "none"
            try:
                time_sync_contract.validate(kind, payload["body"], False)
                if payload["expires_ms"] <= received or payload["expires_ms"] - payload["created_ms"] > DAY_MS:
                    raise ValueError("expired time message")
                with self.lock:
                    current = self.store.sole_peer(peer["device_id"])
                    if not current or current["static_public"] != peer["static_public"] or not self._time_controls_ready(current, channel):
                        raise PermissionError
                    value = payload["body"]
                    previous = self.store.dedupe_result(peer["device_id"], payload["message_id"])
                    if previous and not self.store.received_matches(peer["device_id"], payload):
                        raise ValueError("conflicting time message identity")
                    if kind == time_sync_contract.SETTINGS:
                        self.store.set_time_settings(peer["device_id"], value, remote=True)
                        self._time_session(current, channel)["received"] = json.loads(json.dumps(value))
                        self._queue_time_settings(peer["device_id"], channel)
                    elif not self._time_allowed(peer["device_id"], value, channel=channel):
                        raise PermissionError
                    elif previous:
                        status, error = previous
                    elif kind == time_sync_contract.BATCH:
                        with self._tray_sync_work():
                            staged = self.store.stage_time_batch(peer["device_id"], payload)
                            self.callback("personal_time_batch", staged)
                        return  # Only commit_time_sync may accept this batch.
                    elif kind == time_sync_contract.REQUEST:
                        with self._tray_sync_work():
                            self.callback("personal_time_request", {"device_id": peer["device_id"], "trigger": value["trigger"]})
                    self.store.remember_message(peer["device_id"], payload, status, error)
            except PermissionError:
                status, error = "rejected", "not_granted"
            except (ValueError, TypeError):
                status, error = "rejected", "invalid_schema"
            except (OSError, RuntimeError, sqlite3.Error):
                status, error = "rejected", "temporary_failure"
            channel.send({"type": "ack", "message_id": payload["message_id"], "status": status, "error": error})
            self.callback("status", self.report())
            return
        if kind == personal_sync_contract.NOTE_MODE_KIND:
            status, error = "accepted", "none"
            try:
                personal_sync_contract.validate_note_settings(payload["body"])
                if payload["expires_ms"] <= received or payload["expires_ms"] - payload["created_ms"] > DAY_MS:
                    raise ValueError("expired note settings")
                with self.lock:
                    current = self.store.sole_peer(peer["device_id"])
                    if not current or not self._note_supported(current):
                        raise PermissionError
                    if self.store.dedupe_result(peer["device_id"], payload["message_id"]) and not self.store.received_matches(peer["device_id"], payload):
                        raise ValueError("conflicting note settings identity")
                    previous = self._note_importing(peer["device_id"])
                    self.store.set_note_settings(peer["device_id"], payload["body"], remote=True)
                    session = self.note_sessions.setdefault(channel, personal_sync_contract.PersonalNoteSession())
                    session.received = json.loads(json.dumps(payload["body"]))
                    if previous != self._note_importing(peer["device_id"]):
                        self.store.purge_personal_modules(peer["device_id"], {"notes"})
                    self._queue_note_settings(peer["device_id"], channel)
                    self.store.remember_message(peer["device_id"], payload, status, error)
            except PermissionError:
                status, error = "rejected", "not_granted"
            except ValueError:
                status, error = "rejected", "invalid_schema"
            except (OSError, RuntimeError):
                status, error = "rejected", "temporary_failure"
            channel.send({"type": "ack", "message_id": payload["message_id"], "status": status, "error": error})
            self.callback("status", self.report())
            return
        if kind in CUSTOM_KINDS:
            status, error = "accepted", "none"
            try:
                validate_custom_body(kind, payload["body"])
                if payload["expires_ms"] <= received or payload["expires_ms"] - payload["created_ms"] > DAY_MS:
                    raise ValueError("expired custom message")
                with self.lock:
                    current = self.store.sole_peer(peer["device_id"])
                    if not current or not self._custom_supported(current):
                        raise PermissionError
                    value = payload["body"]
                    if self.store.dedupe_result(peer["device_id"], payload["message_id"]) and not self.store.received_matches(peer["device_id"], payload):
                        raise ValueError("conflicting custom message identity")
                    if kind == "personal_sync.custom_settings":
                        custom = dict(current.get("custom_sync", {}))
                        changed = custom.get("remote") != value
                        custom["remote"] = accept_custom_settings(custom.get("remote"), value)
                        self._save_custom(current, custom)
                        if changed:
                            self.store.remove_kind(peer["device_id"], "personal_sync.custom_batch")
                        if not custom.get("local"):
                            self.send_custom_sync(peer["device_id"], kind, self._custom_settings(False, 1))
                    elif kind == "personal_sync.custom_request" and self._custom_allowed(peer["device_id"], kind, value):
                        if value["trigger"] == "auto_wifi" and self.connection_transports.get(peer["device_id"]) != "wifi":
                            raise PermissionError
                        with self._tray_sync_work():
                            self.callback("personal_custom_request", {"device_id": peer["device_id"], "trigger": value["trigger"]})
                    else:
                        raise PermissionError
                    self.store.remember_message(peer["device_id"], payload, status, error)
            except PermissionError:
                status, error = "rejected", "not_granted"
            except ValueError:
                status, error = "rejected", "invalid_schema"
            except OSError:
                status, error = "rejected", "temporary_failure"
            channel.send({"type": "ack", "message_id": payload["message_id"], "status": status, "error": error})
            self.callback("status", self.report())
            return
        if kind in PERSONAL_DATA_KINDS:
            value = validate_personal_sync_body(kind, payload["body"])
            with self.lock:
                scope = self.store.scoped_run_reference(peer["device_id"], peer["static_public"], value["run_id"])
                if kind == "personal_sync.deletion_decision" and self._note_direction_allowed(peer["device_id"], kind, value, False):
                    scope = scoped_reference
                if (scope != scoped_reference or scoped_reference is None and kind != "personal_sync.deletion_decision" and
                        self._uses_scoped_content(self.store.sole_peer(peer["device_id"])) and
                        not self._single_item_run(peer["device_id"], kind, value)):
                    channel.send({"type": "ack", "message_id": payload["message_id"], "status": "rejected", "error": "not_granted"})
                    return
                error = self._note_policy_error(peer["device_id"], kind, value, False, channel)
                if kind == "personal_sync.request" and value["trigger"] == personal_sync_contract.AUTO_CONNECTION_TRIGGER:
                    run = self.store._personal_run_record(peer["device_id"], value["run_id"])
                    try:
                        authority = self._connection_automation_authority(peer, channel, value)
                        if scoped_reference is None or not run or run.get("connection_authority") != authority:
                            raise PermissionError("Connection automation run was not bound on this reader.")
                    except PermissionError:
                        error = "not_granted"
            if error:
                channel.send({"type": "ack", "message_id": payload["message_id"], "status": "rejected", "error": error})
                return
            if payload["expires_ms"] <= received:
                self.store.remember_message(peer["device_id"], payload, "rejected", "expired")
                channel.send({"type": "ack", "message_id": payload["message_id"],
                              "status": "rejected", "error": "expired"})
                return
            if kind == "personal_sync.request":
                policy = {"auto_wifi": "wifi_only", personal_sync_contract.AUTO_CONNECTION_TRIGGER: "connection_only"}.get(
                    value["trigger"], "any")
                durable = self.store.run_policy(peer["device_id"], value["run_id"])
                if durable == "expired":
                    self.store.remember_message(peer["device_id"], payload, "rejected", "expired")
                    channel.send({"type": "ack", "message_id": payload["message_id"],
                                  "status": "rejected", "error": "expired"})
                    return
                if durable and durable != policy:
                    raise ValueError("conflicting durable run policy")
                policy = durable or policy
            else:
                policy = self.store.run_policy(peer["device_id"], value["run_id"])
                if policy == "connection_only" and kind not in {"personal_sync.batch", "personal_sync.attachment_chunk",
                                                                 "personal_sync.attachment_request", "personal_sync.attachment_result"}:
                    channel.send({"type": "ack", "message_id": payload["message_id"],
                                  "status": "rejected", "error": "not_granted"})
                    return
                if policy == "expired":
                    self.store.remember_message(peer["device_id"], payload, "rejected", "expired")
                    channel.send({"type": "ack", "message_id": payload["message_id"],
                                  "status": "rejected", "error": "expired"})
                    return
                if policy is None:
                    if not self.personal_sync_available():
                        self.store.remember_message(peer["device_id"], payload,
                                                    "rejected", "restore_unavailable")
                        channel.send({"type": "ack", "message_id": payload["message_id"],
                            "status": "rejected", "error": "restore_unavailable"})
                        return
                    raise ValueError("personal sync request missing")
                if kind in {"personal_sync.batch", "personal_sync.report"} and value.get("format", 1) != self.store.personal_run(
                        peer["device_id"], value["run_id"]).get("format", 1):
                    raise ValueError("conflicting personal sync format")
            if policy == "wifi_only" and self.connection_transports.get(peer["device_id"]) != "wifi":
                raise ValueError("wifi-only run received on bluetooth")
        if kind == "device_status.report" and self._receive_mcp_device_status(peer, channel, payload):
            return
        if kind == 'device_status.report' and payload['body'].get('version') in (11, 13):
            self._receive_developer_diagnostics(peer, channel, payload)
            return
        if kind == "device_status.report" and payload["body"].get("version") in (phone_contacts.VERSION, phone_contacts.PROFILE_VERSION, phone_contacts.PROFILE_DIAGNOSTIC_VERSION, phone_contacts.GROUP_WRITE_VERSION, phone_contacts.GROUP_PROBE_VERSION, phone_contacts.VALUE_WRITE_VERSION, phone_contacts.GROUP_TITLE_VERSION):
            self._receive_contacts(peer, channel, payload)
            return
        if kind == "device_status.report" and ("identifiers" in payload["body"] or "version" in payload["body"]):
            self._receive_identifiers(peer, channel, payload)
            return
        previous = self.store.dedupe_result(peer["device_id"], payload["message_id"])
        if previous:
            if previous[0] == "accepted" and self.store.received_matches(peer["device_id"], payload):
                self._observe_note_control(peer, channel, kind, payload["body"])
                if kind == "capabilities.update":
                    self._queue_note_settings(peer["device_id"], channel)
                if kind in {"capabilities.update", "personal_sync.settings"}:
                    self._queue_desktop_features(peer["device_id"], channel)
            if kind.startswith("personal_sync.") and kind != "personal_sync.settings":
                try:
                    value = validate_personal_sync_body(kind, payload["body"])
                    personal = peer.get("personal_sync", {})
                    local = peer.get("local_grants", {}).get("grants", {})
                    remote = peer.get("grants", {}).get("grants", {})
                    needed = personal_sync_grants_needed(kind, value) or {
                        name for name in ("personal_notes_sync", "personal_tasks_sync")
                        if local.get(name) and remote.get(name)}
                    if (self.store.sole_peer(peer["device_id"]) is None or not personal.get("own_device")
                            or not personal.get("remote_own_device") or not needed or any(
                            not local.get(name) or not remote.get(name) for name in needed)):
                        raise PermissionError
                    if kind == "personal_sync.attachment_result" and value["state"] == "complete":
                        pending = self.store.release_personal_report(peer["device_id"], value["run_id"])
                        if pending:
                            run = self.store.personal_run(peer["device_id"], value["run_id"])
                            self.send_personal_sync(peer["device_id"], "personal_sync.report", pending,
                                run.get("trigger", "manual"))
                except (ValueError, PermissionError):
                    channel.send({"type": "ack", "message_id": payload["message_id"],
                                  "status": "rejected", "error": "not_granted"})
                    return
            if (previous[0]=='accepted' and self.store.received_matches(peer['device_id'],payload)
                    and now_ms()<=payload['expires_ms']):
                self._observe_native_file_control(peer,channel,kind,payload,duplicate=True,acknowledged=False)
            channel.send({"type": "ack", "message_id": payload["message_id"],
                          "status": ("accepted" if payload["kind"] == "personal_sync.batch"
                                     else "duplicate") if previous[0] == "accepted" else "rejected",
                           "error": "none" if previous[0] == "accepted" else previous[1]})
            if (previous[0]=='accepted' and self.store.received_matches(peer['device_id'],payload)
                    and now_ms()<=payload['expires_ms']):
                self._observe_native_file_control(peer,channel,kind,payload,duplicate=True)
            return
        status, error = "accepted", "none"
        if payload["expires_ms"] + CLOCK_SKEW_MS < received:
            status, error = "rejected", "expired"
        elif ((kind == "device_status.report" and payload["expires_ms"] - payload["created_ms"] > 300000)
              or (kind == "dial_request.result" and payload["expires_ms"] - payload["created_ms"] > 60000)
              or (kind == "selected_notifications_readonly.event" and
                  payload["expires_ms"] - payload["created_ms"] > DAY_MS)
              or (kind == "incoming_call_state.event" and
                  payload["expires_ms"] - payload["created_ms"] > 60000)
              or (kind == "answer_call.result" and
                  payload["expires_ms"] - payload["created_ms"] > 60000)
              or (kind == "end_call.result" and
                  payload["expires_ms"] - payload["created_ms"] > 60000)
              or (kind in {"capabilities.update", "grants.update"}
                  and payload["expires_ms"] - payload["created_ms"] > DAY_MS)
              or (kind == "personal_sync.request" and
                  payload["expires_ms"] - payload["created_ms"] > 60 * 60 * 1000)
              or (kind in {"personal_sync.settings", "personal_sync.batch", "personal_sync.report"} | PERSONAL_ATTACHMENT_KINDS and
                  payload["expires_ms"] - payload["created_ms"] > DAY_MS)):
            status, error = "rejected", "invalid_schema"
        elif kind == "device_status.report":
            try:
                if not peer.get("grants", {}).get("grants", {}).get("device_status"):
                    status, error = "rejected", "not_granted"
                    raise PermissionError
                report = validate_device_status(payload["body"])
                requests = self.status_requests.setdefault(peer["device_id"], {})
                now = time.monotonic()
                requests = {key: expiry for key, expiry in requests.items() if expiry > now}
                self.status_requests[peer["device_id"]] = requests
                spontaneous = bool((peer.get("capabilities") or {}).get("items", {}).get(
                    "device_status", {}).get("available"))
                persisted_request = self.store.consume_status_request(
                    peer["device_id"], report["request_id"])
                requested = report["request_id"] in requests or persisted_request
                if not requested and not spontaneous:
                    raise ValueError("unknown device status request")
                requests.pop(report["request_id"], None)
                self.store.cache_status(peer["device_id"], report)
                peer["last_contact_ms"] = int(time.time() * 1000)
                self.store.save_peers()
                self.callback("device_status", {"device_id": peer["device_id"],
                              "display_name": peer["display_name"], "status": report})
            except PermissionError:
                pass
            except ValueError:
                status, error = "rejected", "invalid_schema"
        elif kind == "capabilities.update":
            with self.lock:
                self._purge_identifiers(peer["device_id"])
                self.call_action_tickets.clear()
            try:
                value = validate_capabilities(payload["body"])
                old = peer.get("capabilities") or {"revision": 0}
                if value["revision"] <= old["revision"]:
                    raise ValueError("stale capabilities revision")
                peer["capabilities"] = value
                self.store.save_peers()
            except ValueError:
                status, error = "rejected", "invalid_schema"
        elif kind == "grants.update":
            with self.lock:
                self._purge_identifiers(peer["device_id"])
                self.call_action_tickets.clear()
            try:
                value = validate_grants(payload["body"])
                old = peer.get("grants") or {"revision": 0}
                if value["revision"] <= old["revision"]:
                    raise ValueError("stale grants revision")
                revoked = set()
                if not value["grants"].get("personal_notes_sync"):
                    revoked.add("notes")
                if not value["grants"].get("personal_tasks_sync"):
                    revoked.add("tasks")
                self.store.purge_personal_modules(peer["device_id"], revoked)
                if not value["grants"].get("personal_deletions_sync"):
                    self.store.purge_personal_deletion_wire(peer["device_id"])
                with self.lock:
                    observation = self.audio_observations.get(peer["device_id"])
                    # Notes reannounces grants after reconnecting to deliver a
                    # queued call event. An unchanged announcement is not a
                    # revocation. Rebase only the still-current observation;
                    # never bridge a real permission or session change.
                    if (old.get("grants") == value["grants"] and observation
                            and observation[2] is channel
                            and (self.connections.get(peer["device_id"]) is None
                                 or self.connections.get(peer["device_id"]) is channel)
                            and observation[3:] == (peer["local_grants"].get("revision"), old["revision"])):
                        self.audio_observations[peer["device_id"]] = (*observation[:4], value["revision"])
                    peer["grants"] = value
                self.store.save_peers()
            except ValueError:
                status, error = "rejected", "invalid_schema"
        elif kind == "dial_request.result":
            try:
                value = validate_dial_result(payload["body"])
                if not peer.get("grants", {}).get("grants", {}).get("dial_request"):
                    status, error = "rejected", "not_granted"
                    raise PermissionError
                origin = self.store.update_command_origin(peer["device_id"], value["client_ref"], value["state"])
                if origin is None:
                    raise ValueError("unknown dial result")
                self._publish_call_command_result(peer, channel, kind, value, origin)
            except PermissionError:
                pass
            except ValueError:
                status, error = "rejected", "invalid_schema"
        elif kind == "selected_notifications_readonly.event":
            try:
                local_grants = peer.setdefault("local_grants", desktop_grants())
                if not local_grants["grants"]["selected_notifications_readonly"]:
                    status, error = "rejected", "not_granted"
                    raise PermissionError
                value = validate_selected_notification(payload["body"])
                self.callback("selected_notification", dict(value,
                              device_id=peer["device_id"], display_name=peer["display_name"]))
            except PermissionError:
                pass
            except ValueError:
                status, error = "rejected", "invalid_schema"
        elif kind == "incoming_call_state.event":
            try:
                local = peer.setdefault("local_grants", desktop_grants())["grants"]
                remote = peer.get("grants", {}).get("grants", {})
                if not local["incoming_call_state"] or not remote.get("incoming_call_state"):
                    status, error = "rejected", "not_granted"
                    raise PermissionError
                value = validate_incoming_call_state(payload["body"])
                with self.lock:
                    if self.connections.get(peer["device_id"]) not in (None, channel):
                        raise ValueError("stale call connection")
                    previous_call = self.incoming_calls.get(peer["device_id"])
                    if previous_call and (value["occurred_ms"] < previous_call["occurred_ms"] or
                            previous_call["call_ref"] == value["call_ref"] and (
                                previous_call["direction"] != value["direction"] or
                                previous_call["state"] == "idle" and value["state"] != "idle")):
                        raise ValueError("stale call lifecycle")
                    if (previous_call and previous_call["call_ref"] == value["call_ref"]
                            and value["revision"] <= previous_call["revision"]):
                        raise ValueError("stale call revision")
                    self.incoming_calls[peer["device_id"]] = value
                    self.incoming_call_channels[peer["device_id"]] = channel
                    self.call_context_receipts[peer["device_id"]] = (peer["static_public"], channel,
                        hashlib.sha256(canonical(value)).hexdigest(), now_ms())
                    if previous_call and previous_call["call_ref"] != value["call_ref"]:
                        self.audio_retired_calls.append((peer["device_id"], previous_call["call_ref"]))
                    if value["state"] == "idle":
                        self.audio_retired_calls.append((peer["device_id"], value["call_ref"]))
                    if (0 <= now_ms() - value["occurred_ms"] <= 15000
                            and (peer["device_id"], value["call_ref"]) not in self.audio_retired_calls
                            and (self.connections.get(peer["device_id"]) is None
                                 or self.connections.get(peer["device_id"]) is channel)):
                        # Authenticated call events can precede the control ACK.
                        # Keep that observation, but _call_audio_context still
                        # requires this exact channel to be activated first.
                        self.audio_observations[peer["device_id"]] = (value["call_ref"], value["revision"], channel,
                            peer["local_grants"].get("revision"), peer["grants"].get("revision"))
                    else:
                        self.audio_observations.pop(peer["device_id"], None)
                self.callback("incoming_call", enrich_call(dict(value,
                    device_id=peer["device_id"], display_name=peer["display_name"])))
            except PermissionError:
                pass
            except ValueError:
                status, error = "rejected", "invalid_schema"
        elif kind == "answer_call.result":
            try:
                value = validate_answer_result(payload["body"])
                origin = self.store.update_command_origin(peer["device_id"], value["command_ref"], value["state"])
                if origin is None:
                    raise ValueError("unknown answer result")
                self._publish_call_command_result(peer, channel, kind, value, origin)
            except ValueError:
                status, error = "rejected", "invalid_schema"
        elif kind == "end_call.result":
            try:
                value = validate_end_result(payload["body"])
                origin = self.store.update_command_origin(peer["device_id"], value["command_ref"], value["state"])
                if origin is None:
                    raise ValueError("unknown end result")
                self._publish_call_command_result(peer, channel, kind, value, origin)
            except ValueError:
                status, error = "rejected", "invalid_schema"
        elif kind in {"personal_sync.settings"} | PERSONAL_DATA_KINDS:
            sync_activity = None
            try:
                value = validate_personal_sync_body(kind, payload["body"])
                personal = peer.get("personal_sync", {})
                local = peer.get("local_grants", {}).get("grants", {})
                remote = peer.get("grants", {}).get("grants", {})
                if kind == "personal_sync.settings":
                    if self.store.binding_conflict():
                        status, error = "rejected", "not_granted"
                        raise PermissionError
                    personal["remote_own_device"] = True
                    self.store.save_peers()
                needed = personal_sync_grants_needed(kind, value)
                if kind != "personal_sync.settings" and not needed:
                    needed = {name for name in ("personal_notes_sync", "personal_tasks_sync")
                               if local.get(name) and remote.get(name)}
                format = value.get("format", 1)
                if format >= 2 and "personal_notes_sync" in needed and negotiated_personal_notes_format(peer) < 2:
                    raise ValueError("format 2 was not negotiated")
                if format in (3, 14) and any(not supports_personal_format(peer, name, format) for name in needed):
                    raise ValueError("format 3 was not negotiated")
                if (kind != "personal_sync.settings" and (self.store.sole_peer(
                        peer["device_id"]) is None or not personal.get("own_device")
                        or not personal.get("remote_own_device") or not needed or any(
                        not local.get(name) or not remote.get(name) for name in needed))):
                    status, error = "rejected", "not_granted"
                    raise PermissionError
                if kind != 'personal_sync.settings':sync_activity = self._tray_sync_work()
                if kind == "personal_sync.attachment_request":
                    run = self.store.personal_run(peer["device_id"], value["run_id"])
                    if run.get("trigger") == "auto_wifi" and self.connection_transports.get(peer["device_id"]) != "wifi":
                        raise ValueError("auto attachment request outside wifi")
                    with self.lock:
                        peer_id = peer["device_id"]
                        bound = policy == "connection_only"
                        authority = (self._connection_run_authority(peer, channel,
                            self.store._personal_run_record(peer_id, value["run_id"])) if bound else None)
                        chunks = self.store.requested_attachment_chunks(peer_id, value["run_id"],
                            value["reply"], value["records_hash"], value["wants"],
                            self.connection_transports.get(peer_id, "wifi"), connection_bound=bound)
                        if bound and not chunks:
                            status, error = "rejected", "not_granted"
                            raise PermissionError("No protected attachment matches this request.")
                        for digest, index, raw in chunks:
                            chunk = {"format": 2, "run_id": value["run_id"], "reply": value["reply"],
                                     "records_hash": value["records_hash"], "sha256": digest, "index": index,
                                     "data": base64.b64encode(raw).decode("ascii")}
                            if bound:
                                queued = self.store.queue(peer_id, "personal_sync.attachment_chunk", chunk, DAY_MS,
                                                          policy, connection_authority=authority)
                                if not self._send_message_locked(channel, peer_id, queued):
                                    status, error = "rejected", "temporary_failure"
                                    raise PermissionError("Connection attachment chunk not sent.")
                            else:
                                self.send_personal_sync(peer_id, "personal_sync.attachment_chunk", chunk)
                        self.store.remember_message(peer_id, payload, "accepted", "none")
                        channel.send({"type": "ack", "message_id": payload["message_id"],
                                      "status": "accepted", "error": "none"})
                    return
                if kind == "personal_sync.attachment_chunk":
                    run = self.store.personal_run(peer["device_id"], value["run_id"])
                    policy = self.store.run_policy(peer["device_id"], value["run_id"])
                    if policy == "wifi_only" and self.connection_transports.get(peer["device_id"]) != "wifi":
                        raise ValueError("auto attachment chunk outside wifi")
                    descriptor = None
                    for staged_peer, aggregate in self.store.ready_personal_batches():
                        if staged_peer != peer["device_id"] or aggregate["run_id"] != value["run_id"] or aggregate["reply"] != value["reply"]:
                            continue
                        last = aggregate["messages"][-1]["body"]
                        if last.get("records_hash") != value["records_hash"]:
                            continue
                        descriptor = next((item for record in aggregate["records"] if record["kind"] == "note"
                                           for item in record["value"]["attachments"]
                                           if item["sha256"] == value["sha256"]), None)
                        if descriptor:
                            break
                    if not descriptor:
                        raise ValueError("attachment is not in staged manifest")
                    raw = base64.b64decode(value["data"], validate=True)
                    with self.lock:
                        direction_error = self._note_policy_error(peer["device_id"], kind, value, False, channel)
                        if direction_error:
                            status, error = "rejected", direction_error
                            raise PermissionError
                        self.store.stage_incoming_attachment(peer["device_id"], value["run_id"], value["reply"],
                            value["records_hash"], value["sha256"], descriptor["size"], descriptor["mime"],
                            value["index"], raw, policy, payload["expires_ms"], descriptor["attachment_id"])
                        self.store.remember_message(peer["device_id"], payload, "accepted", "none")
                        channel.send({"type": "ack", "message_id": payload["message_id"],
                                      "status": "accepted", "error": "none"})
                    try:
                        self.replay_personal_sync()
                    except (ValueError, OSError):
                        if policy != "connection_only":
                            self.send_personal_sync(peer["device_id"], "personal_sync.attachment_result", {
                                "format": 2, "run_id": value["run_id"], "reply": value["reply"],
                                "records_hash": value["records_hash"], "sha256": value["sha256"],
                                "state": "failed", "error": "invalid"}, run.get("trigger", "manual"))
                        self.callback("personal_sync_error", {"error": "invalid attachment"})
                    return
                if kind == "personal_sync.attachment_result":
                    if policy == "connection_only":
                        with self.lock:
                            peer_id = peer["device_id"]
                            try:
                                authority = self._connection_run_authority(peer, channel,
                                    self.store._personal_run_record(peer_id, value["run_id"]))
                                self.store.complete_connection_attachment(peer_id, value, authority)
                            except PermissionError:
                                status, error = "rejected", "not_granted"
                            else:
                                self.store.remember_message(peer_id, payload, status, error)
                            channel.send({"type": "ack", "message_id": payload["message_id"], "status": status, "error": error})
                        return
                    if value["state"] == "complete":
                        self.store.complete_outgoing_attachment(peer["device_id"], value["run_id"],
                            value["reply"], value["records_hash"], value["sha256"])
                        pending_report = self.store.release_personal_report(peer["device_id"], value["run_id"])
                        if pending_report:
                            run = self.store.personal_run(peer["device_id"], value["run_id"])
                            self.send_personal_sync(peer["device_id"], "personal_sync.report", pending_report,
                                run.get("trigger", "manual"))
                if kind in PERSONAL_DELETION_KINDS:
                    if not self.personal_sync_available():
                        status, error = "rejected", "restore_unavailable"
                        raise PermissionError
                    with self.lock:
                        direction_error = self._note_policy_error(peer["device_id"], kind, value, False, channel)
                        if direction_error:
                            status, error = "rejected", direction_error
                            raise PermissionError
                        if kind == "personal_sync.deletion_proposals":
                            self.store.remember_personal_proposal_kinds(peer["device_id"], value, False)
                        staged = self.store.stage_personal_domain(peer["device_id"], payload)
                    token = staged["commit_token"]
                    staged["transport"] = self.connection_transports.get(peer["device_id"], "")
                    with self.lock:
                        event = self.personal_commit_events.setdefault(token, threading.Event())
                        dispatch = token not in self.personal_dispatched
                        if dispatch:
                            self.personal_dispatched.add(token)
                    if dispatch:
                        with self.lock:
                            if self._note_policy_error(peer["device_id"], kind, value, False, channel) is None:
                                self._emit_personal_sync(staged)
                            else:
                                self.personal_dispatched.discard(token)
                                self.personal_commit_events.pop(token, None)
                                return
                    event.wait(PERSONAL_COMMIT_SECONDS)
                    committed = not any(item[1]["pending_message_id"] == payload["message_id"]
                        for item in self.store.ready_personal_domains())
                    with self.lock:
                        self.personal_commit_events.pop(token, None)
                        if not committed:
                            self.personal_dispatched.discard(token)
                    if committed:
                        channel.send({"type": "ack", "message_id": payload["message_id"],
                                      "status": "accepted", "error": "none"})
                    elif kind == "personal_sync.deletion_decision":
                        channel.send({"type": "ack", "message_id": payload["message_id"],
                                      "status": "rejected", "error": "restore_unavailable"})
                    return
                if kind == "personal_sync.batch":
                    if not self.personal_sync_available():
                        status, error = "rejected", "restore_unavailable"
                        raise PermissionError
                    run = self.store.personal_run(peer["device_id"], value["run_id"])
                    if run.get("trigger") not in personal_sync_contract.SYNC_TRIGGERS or not run.get("modules"):
                        raise ValueError("personal sync request missing")
                    # A batch transport ACK means encrypted durable staging, not semantic apply.
                    ack = {"type": "ack", "message_id": payload["message_id"], "status": "accepted", "error": "none"}
                    with self.lock:
                        direction_error = self._note_policy_error(peer["device_id"], kind, value, False, channel)
                        if direction_error:
                            status, error = "rejected", direction_error
                            raise PermissionError
                        aggregate = self.store.stage_personal_batch(peer["device_id"], payload)
                        if policy == "connection_only":
                            channel.send(ack)
                    if policy != "connection_only":
                        channel.send(ack)
                    if aggregate is None:
                        return
                    if value["format"] >= 2 and not self._prepare_format2_aggregate(
                            peer["device_id"], aggregate,
                            self.connection_transports.get(peer["device_id"], "")):
                        return
                    token = aggregate.pop("commit_token")
                    pending_message_id = aggregate.pop("message_id")
                    aggregate.pop("messages")
                    with self.lock:
                        event = self.personal_commit_events.setdefault(token, threading.Event())
                        dispatch = token not in self.personal_dispatched
                        if dispatch:
                            self.personal_dispatched.add(token)
                    if dispatch:
                        self._emit_personal_sync({"device_id": peer["device_id"],
                            "transport": self.connection_transports.get(peer["device_id"], ""),
                            "kind": kind, "commit_token": token,
                            "pending_message_id": pending_message_id, "body": dict(value,
                                sequence=0, last=True, records=aggregate["records"],
                                attachment_data=aggregate.get("attachment_data", {}),
                                requested_modules=run.get("modules", []),
                                **({"send_item": copy.deepcopy(run["send_item"])} if "send_item" in run else {}),
                                trigger=run.get("trigger", "manual"))})
                    event.wait(PERSONAL_COMMIT_SECONDS)
                    committed = not self.store.has_personal_batch(
                        peer["device_id"], pending_message_id, token)
                    with self.lock:
                        self.personal_commit_events.pop(token, None)
                        if not committed:
                            self.personal_dispatched.discard(token)
                    return
                if kind == "personal_sync.request":
                    if value["trigger"] == "auto_wifi" and self.connection_transports.get(peer["device_id"]) != "wifi":
                        raise ValueError("auto sync received outside wifi")
                    if not self.personal_sync_available():
                        offer_key = (peer["device_id"], value["run_id"])
                        with self.lock:
                            if offer_key not in self.personal_offer_keys:
                                if len(self.personal_offers) == self.personal_offers.maxlen:
                                    self.personal_offer_keys.discard(self.personal_offers[0])
                                self.personal_offers.append(offer_key)
                                self.personal_offer_keys.add(offer_key)
                                offer = True
                            else:
                                offer = False
                        if offer:
                            self.callback("personal_sync_offer", {
                                "device_id": peer["device_id"],
                                "display_name": peer["display_name"],
                                "run_id": value["run_id"],
                                "requested_modules": list(value["modules"]),
                                "trigger": value["trigger"]})
                        status, error = "rejected", "restore_unavailable"
                        raise PermissionError
                    if value["trigger"] != personal_sync_contract.AUTO_CONNECTION_TRIGGER:
                        self.store.remember_personal_run(peer["device_id"], value, payload["expires_ms"])
                    if value["trigger"] == "auto_wifi":
                        self.store.set_active_auto_run(peer["device_id"], value["run_id"])
                if kind == "personal_sync.report":
                    run = self.store.personal_run(peer["device_id"], value["run_id"])
                    if run.get("trigger") != value["trigger"]:
                        raise ValueError("personal sync report trigger mismatch")
                    personal["last_report"] = value
                    self.store.save_peers()
                    if value["state"] in {"complete", "partial", "blocked", "failed"}:
                        self.store.finish_auto_run(peer["device_id"], value["run_id"])
                if kind != "personal_sync.request" and kind not in PERSONAL_ATTACHMENT_KINDS:
                    self._emit_personal_sync({"device_id": peer["device_id"],
                        "transport": self.connection_transports.get(peer["device_id"], ""),
                        "kind": kind, "body": value})
            except PermissionError:
                pass
            except ValueError:
                status, error = "rejected", "invalid_schema"
            finally:
                if sync_activity is not None:sync_activity.__exit__(None, None, None)
        else:
            status, error = "rejected", "unsupported"
        self.store.remember_message(peer["device_id"], payload, status, error)
        if status == "accepted":
            self._observe_note_control(peer, channel, kind, payload["body"])
            if kind == "capabilities.update":
                self._queue_note_settings(peer["device_id"], channel)
            if kind in {"capabilities.update", "personal_sync.settings"}:
                self._queue_desktop_features(peer["device_id"], channel)
        if status=='accepted' and now_ms()<=payload['expires_ms']:
            self._observe_native_file_control(peer,channel,kind,payload,acknowledged=False)
        channel.send({"type": "ack", "message_id": payload["message_id"],
                      "status": status, "error": error})
        if status=='accepted' and now_ms()<=payload['expires_ms']:
            self._observe_native_file_control(peer,channel,kind,payload)

    def _emit_personal_sync(self, payload):
        with self.lock:
            try:
                body = payload.get("body", {})
                if (payload["kind"] == "personal_sync.batch" and
                        body.get("trigger") == personal_sync_contract.AUTO_CONNECTION_TRIGGER and
                        self._note_policy_error(payload["device_id"], payload["kind"], body, False)):
                    raise PermissionError("Connection automation admission was retired.")
                manifest = self._scoped_data_manifest(payload["device_id"], payload["kind"], body)
                if manifest is not None:
                    if payload["kind"] == "personal_sync.batch" and content_scope_contract.filter_records(body["records"], manifest) != body["records"]:
                        raise PermissionError("Unrelated notebook in scoped aggregate.")
                    peer = self.store.sole_peer(payload["device_id"])
                    if peer is None:
                        raise PermissionError("Scoped event peer disappeared.")
                    payload = dict(payload, content_scope=manifest,
                                   content_scope_fingerprint=fingerprint(unb64(peer["static_public"], 32)))
            except (PermissionError, ValueError):
                token = payload.get("commit_token")
                self.personal_dispatched.discard(token)
                event = self.personal_commit_events.get(token)
                if event:
                    event.set()
                return False
            self.callback("personal_sync", payload)
            return True

    def _publish(self):
        self._unpublish()
        if not self.enabled or not self.server:
            return
        try:
            from zeroconf import IPVersion, ServiceInfo, Zeroconf
            pairing_active = self.pairing_token and time.monotonic() < self.pairing_until
            properties = {"v": "1", "role": "desktop",
                          "id": self.store.identity["device_id"],
                          "name": self.store.identity["display_name"],
                          "pair": "1" if pairing_active else "0"}
            if pairing_active:
                properties["token"] = b64(self.pairing_token)
            route = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                route.connect(("192.0.2.1", 9))
                local_address = route.getsockname()[0]
            finally:
                route.close()
            if local_address.startswith("127."):
                raise OSError("Keine erreichbare lokale IPv4-Adresse")
            zc = Zeroconf(ip_version=IPVersion.All)
            service_host = self.store.identity["device_id"] + ".local."
            info = ServiceInfo(MDNS_TYPE, self.store.identity["device_id"] + "." + MDNS_TYPE,
                               addresses=[socket.inet_aton(local_address)], port=PORT,
                               properties=properties, server=service_host)
            zc.register_service(info)
            self.mdns = (zc, info)
        except Exception:
            self.mdns = None

    def _unpublish(self):
        if not self.mdns:
            return
        zc, info = self.mdns
        self.mdns = None
        try:
            zc.unregister_service(info)
        except Exception:  # noqa: S110 - mDNS teardown must tolerate a vanished service.
            pass
        try:
            zc.close()
        except Exception:  # noqa: S110 - mDNS teardown must tolerate a closed daemon.
            pass


def device_status_request_body(request_id, versions, include_identifiers=False, identifier_mode=False, time_zone=False):
    if not valid_uuid(request_id, 4) or type(include_identifiers) is not bool or type(time_zone) is not bool:
        raise ValueError("invalid device status request")
    body = {"request_id": request_id}
    if time_zone:
        if include_identifiers or identifier_mode or 12 not in versions:
            raise ValueError("time_zone_unavailable")
        from magnolie_timezone import phone_request
        return phone_request(request_id)
    if identifier_mode:
        if 4 not in versions:
            raise ValueError("unsupported identifier status")
        body.update(version=4, include_identifiers=include_identifiers)
    elif 3 in versions:
        body["version"] = 3
    elif 2 in versions:
        body["version"] = 2
    return body


def validate_device_status(body):
    if isinstance(body, dict) and body.get("version") == 12:
        from magnolie_timezone import validate_phone_report
        return validate_phone_report(body)
    base_fields = {"request_id", "model", "manufacturer", "os_name", "os_version",
                   "battery_percent", "charging", "captured_ms"}
    extended_fields = {"sdk_int", "battery_temperature_deci_c", "power_source",
                       "storage_total_bytes", "storage_available_bytes",
                       "memory_total_bytes", "memory_available_bytes", "uptime_ms",
                       "network_transport", "network_validated", "network_metered"}
    version3_fields = base_fields | extended_fields | {"app_version"}
    version4_fields = version3_fields | {"version", "identifiers"}
    if (not isinstance(body, dict) or set(body) not in (base_fields, base_fields | extended_fields,
                                                        version3_fields, version4_fields)
            or not valid_uuid(body["request_id"])):
        raise ValueError("invalid device status")
    limits = {"model": (0, 80), "manufacturer": (0, 80), "os_name": (1, 20),
              "os_version": (0, 40)}
    for name, (minimum, maximum) in limits.items():
        value = body[name]
        if (not isinstance(value, str) or not minimum <= len(value) <= maximum
                or any(ord(char) < 32 for char in value)):
            raise ValueError("invalid device status")
    if set(body) in (version3_fields, version4_fields):
        value = body["app_version"]
        if (not isinstance(value, str) or not 1 <= len(value) <= 80
                or any(unicodedata.category(char) == "Cc" for char in value)):
            raise ValueError("invalid device status")
    battery = body["battery_percent"]
    captured = body["captured_ms"]
    if (isinstance(battery, bool) or not isinstance(battery, int)
            or battery != -1 and not 0 <= battery <= 100
            or body["charging"] not in {"charging", "full", "discharging",
                                        "not_charging", "unknown"}
            or isinstance(captured, bool) or not isinstance(captured, int)
            or not 0 <= captured <= 253402300799999):
        raise ValueError("invalid device status")
    if set(body) in (base_fields | extended_fields, version3_fields, version4_fields):
        integer_ranges = {
            "sdk_int": (1, 1000), "battery_temperature_deci_c": (-1, 2000),
            "storage_total_bytes": (-1, 1 << 60), "storage_available_bytes": (-1, 1 << 60),
            "memory_total_bytes": (-1, 1 << 60), "memory_available_bytes": (-1, 1 << 60),
            "uptime_ms": (-1, 253402300799999),
        }
        if any(isinstance(body[name], bool) or not isinstance(body[name], int)
               or not minimum <= body[name] <= maximum
               for name, (minimum, maximum) in integer_ranges.items()):
            raise ValueError("invalid device status")
        for available, total in (("storage_available_bytes", "storage_total_bytes"),
                                 ("memory_available_bytes", "memory_total_bytes")):
            if body[available] >= 0 and body[total] >= 0 and body[available] > body[total]:
                raise ValueError("invalid device status")
        if (body["power_source"] not in {"ac", "usb", "wireless", "dock", "none", "unknown"}
                or body["network_transport"] not in {"wifi", "cellular", "ethernet", "vpn", "bluetooth", "none"}
                or not isinstance(body["network_validated"], bool)
                or not isinstance(body["network_metered"], bool)):
            raise ValueError("invalid device status")
    if set(body) == version4_fields:
        identifiers = body["identifiers"]
        if type(body["version"]) is not int or body["version"] != 4 or not isinstance(identifiers, dict) or set(identifiers) != {"phone_number", "serial", "imei"}:
            raise ValueError("invalid device identifiers")
        for name, maximum in (("phone_number", 64), ("serial", 128), ("imei", 32)):
            field = identifiers[name]
            if not isinstance(field, dict) or set(field) != {"status", "value"}:
                raise ValueError("invalid device identifiers")
            state, value = field["status"], field["value"]
            if (state not in ("available", "not_shared", "permission_missing", "os_restricted", "no_subscription", "unavailable")
                    or not isinstance(value, str) or len(value) > maximum
                    or (state == "available") != bool(value)
                    or any(unicodedata.category(c) == "Cc" for c in value)
                    or name == "imei" and value and not re.fullmatch(r"[0-9]+", value)):
                raise ValueError("invalid device identifiers")
    return body


def without_device_identifiers(body):
    return {key: value for key, value in body.items()
            if key in {"request_id", "model", "manufacturer", "os_name", "os_version", "battery_percent",
                "charging", "captured_ms", "sdk_int", "battery_temperature_deci_c", "power_source",
                "storage_total_bytes", "storage_available_bytes", "memory_total_bytes", "memory_available_bytes",
                "uptime_ms", "network_transport", "network_validated", "network_metered", "app_version",
                "online", "last_contact_ms", "cached_ms", "kennung", "name", "letzterKontakt"}}


def validate_dial_request(body):
    if (not isinstance(body, dict) or set(body) != {"to", "client_ref"}
            or not isinstance(body["to"], str)
            or not re.fullmatch(r"\+[0-9]{3,15}", body["to"])
            or not valid_uuid(body["client_ref"], 4)):
        raise ValueError("invalid dial request")
    return body


def validate_dial_result(body):
    states = {"submitted", "failed"}
    errors = {"none", "invalid_destination", "dial_unavailable", "not_granted",
              "permission_missing", "no_telephony", "os_restricted", "unknown"}
    if (not isinstance(body, dict) or set(body) != {"client_ref", "state", "error", "occurred_ms"}
            or not valid_uuid(body["client_ref"], 4) or body["state"] not in states
            or body["error"] not in errors
            or (body["state"] == "failed") != (body["error"] != "none")
            or not valid_timestamp(body["occurred_ms"])):
        raise ValueError("invalid dial result")
    return body


def validate_selected_notification(body):
    fields = {"notification_id", "event", "package", "app_label", "title", "text",
              "posted_ms", "is_default_sms_app"}
    if (not isinstance(body, dict) or set(body) != fields
            or not valid_uuid(body["notification_id"]) or body["event"] not in {"posted", "removed"}
            or not valid_text(body["package"], 1, 255)
            or not re.fullmatch(r"[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+", body["package"])
            or not valid_text(body["app_label"], 0, 80)
            or not valid_text(body["title"], 0, 500, True)
            or not valid_text(body["text"], 0, 5000, True)
            or not isinstance(body["is_default_sms_app"], bool)
            or not valid_timestamp(body["posted_ms"])
            or body["event"] == "removed" and (body["title"] or body["text"])):
        raise ValueError("invalid selected notification")
    return body


def validate_incoming_call_state(body):
    fields = {"call_ref", "revision", "state", "direction", "number",
              "number_status", "started_ms", "offhook_ms", "ended_ms", "occurred_ms",
              "spam_status", "control_origin", "battery_percent", "battery_captured_ms"}
    if (not isinstance(body, dict) or set(body) != fields
            or not valid_uuid(body["call_ref"], 4)
            or isinstance(body["revision"], bool) or not isinstance(body["revision"], int)
            or body["revision"] < 1 or body["state"] not in {"ringing", "offhook", "idle"}
            or body["direction"] not in {"incoming", "outgoing", "unknown"}
            or body["number_status"] not in {"available", "withheld", "unavailable",
                                                     "permission_missing", "not_shared"}
            or not isinstance(body["number"], str)
            or (body["number_status"] == "available") != bool(
                re.fullmatch(r"\+[0-9]{3,15}", body["number"]))
            or body["number_status"] != "available" and body["number"]
            or body["spam_status"] not in {"suspected", "unknown"}
            or body["control_origin"] not in {"desktop", "phone", "unknown"}
            or not valid_timestamp(body["occurred_ms"])
            or not valid_timestamp(body["started_ms"]) or body["started_ms"] <= 0
            or body["started_ms"] > body["occurred_ms"]
            or not valid_timestamp(body["offhook_ms"]) or body["offhook_ms"] > body["occurred_ms"]
            or not valid_timestamp(body["ended_ms"]) or body["ended_ms"] > body["occurred_ms"]
            or (body["state"] == "idle") != (body["ended_ms"] > 0)
            or body["state"] == "offhook" and body["offhook_ms"] == 0
            or body["offhook_ms"] and body["offhook_ms"] < body["started_ms"]
            or body["ended_ms"] and body["ended_ms"] < max(body["started_ms"], body["offhook_ms"])
            or isinstance(body["battery_percent"], bool) or body["battery_percent"] not in range(-1, 101)
            or not valid_timestamp(body["battery_captured_ms"])
            or body["battery_captured_ms"] > body["occurred_ms"]
            or (body["battery_percent"] < 0) != (body["battery_captured_ms"] == 0)):
        raise ValueError("invalid incoming call state")
    return body


def validate_answer_command(body):
    if (not isinstance(body, dict) or set(body) != {"command_ref", "call_ref",
                                                    "expected_state"}
            or not valid_uuid(body["command_ref"], 4)
            or not valid_uuid(body["call_ref"], 4) or body["expected_state"] != "ringing"):
        raise ValueError("invalid answer command")
    return body


def validate_answer_result(body):
    fields = {"command_ref", "call_ref", "state", "error", "occurred_ms"}
    states = {"submitted", "already_answered", "failed"}
    errors = {"none", "expired", "not_granted", "permission_missing", "not_ringing",
              "stale_call", "os_restricted", "unknown"}
    if (not isinstance(body, dict) or set(body) != fields
            or not valid_uuid(body["command_ref"], 4) or not valid_uuid(body["call_ref"], 4)
            or body["state"] not in states or body["error"] not in errors
            or (body["state"] == "failed") != (body["error"] != "none")
            or not valid_timestamp(body["occurred_ms"])):
        raise ValueError("invalid answer result")
    return body


def validate_end_command(body):
    if (not isinstance(body, dict) or set(body) != {"command_ref", "call_ref",
            "expected_revision", "expected_state"} or not valid_uuid(body["command_ref"], 4)
            or not valid_uuid(body["call_ref"], 4) or not _validate_revision(body["expected_revision"])
            or body["expected_state"] not in {"offhook", "ringing"}):
        raise ValueError("invalid end command")
    return body


def validate_end_result(body):
    fields = {"command_ref", "call_ref", "state", "error", "occurred_ms"}
    states = {"submitted", "already_ended", "failed"}
    errors = {"none", "expired", "not_granted", "permission_missing", "unsupported_api",
              "stale_call", "not_active", "os_restricted", "unknown"}
    if (not isinstance(body, dict) or set(body) != fields or not valid_uuid(body["command_ref"], 4)
            or not valid_uuid(body["call_ref"], 4) or body["state"] not in states
            or body["error"] not in errors or (body["state"] == "failed") != (body["error"] != "none")
            or not valid_timestamp(body["occurred_ms"])):
        raise ValueError("invalid end result")
    return body


def valid_timestamp(value):
    return (not isinstance(value, bool) and isinstance(value, int)
            and 0 <= value <= 253402300799999)


def valid_text(value, minimum, maximum, allow_lines=False):
    if not isinstance(value, str) or not minimum <= len(value) <= maximum:
        return False
    return not any(ord(char) < 32 and (not allow_lines or char not in "\n\t")
                   for char in value)


def _validate_revision(value):
    return (not isinstance(value, bool) and isinstance(value, int)
            and 1 <= value <= 9223372036854775807)


def validate_capabilities(body):
    if (not isinstance(body, dict) or set(body) != {"revision", "items"}
            or not _validate_revision(body["revision"])
            or not isinstance(body["items"], dict)
            or set(body["items"]) != CAPABILITY_NAMES):
        raise ValueError("invalid capabilities")
    for name, item in body["items"].items():
        if (not valid_text(name, 1, 80) or not isinstance(item, dict)
                or set(item) != {"available", "reason", "versions"}
                or not isinstance(item["available"], bool)
                or item["reason"] not in CAPABILITY_REASONS
                or item["available"] != (item["reason"] == "available")
                or not isinstance(item["versions"], list)
                or len(item["versions"]) not in range(1, 17)
                or len(set(item["versions"])) != len(item["versions"])
                or any(isinstance(version, bool) or not isinstance(version, int)
                       or not 1 <= version <= 65535 for version in item["versions"])):
            raise ValueError("invalid capabilities")
    return body


def validate_grants(body):
    if (not isinstance(body, dict) or set(body) != {"revision", "grants"}
            or not _validate_revision(body["revision"])
            or not isinstance(body["grants"], dict)
            or set(body["grants"]) != GRANT_NAMES
            or any(not isinstance(value, bool) for value in body["grants"].values())):
        raise ValueError("invalid grants")
    return body
