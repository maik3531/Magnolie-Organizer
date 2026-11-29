#!/usr/bin/env python3
"""Neutraler V1/V2-Kern fuer persoenlichen Sync ueber magnolie-phone/1."""

import base64
import hashlib
import json
import re
import uuid
import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

FORMATS = [1, 2, 3, 14]
PROVENANCE_FORMAT = 14
FORMAT = 1
MAX_RECORDS = 32
MAX_PACKET = 256 * 1024
MAX_BATCH_BODY = 192 * 1024  # Canonical UTF-8 body; matches Windows/Notes and senders.
MAX_ID = 160
MAX_TEXT = 128 * 1024
MAX_TIMESTAMP = 253402300799999
MAX_SAFE_INTEGER = 9007199254740991
UUID4 = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
HASH = re.compile(r"^[0-9a-f]{64}$")
KINDS = {"note", "task", "notebook"}
DELETION_KINDS = KINDS | {"attachment"}
CHUNK_RAW = 180000
MAX_ATTACHMENT = 8 * 1024 * 1024
MAX_ATTACHMENTS = 64
MIMES = {"image/jpeg": "image", "image/png": "image", "image/webp": "image",
         "image/gif": "image", "application/pdf": "pdf"}


def canonical(value):
    def numbers(item):
        if isinstance(item, dict):
            for child in item.values():
                numbers(child)
        elif isinstance(item, list):
            for child in item:
                numbers(child)
        elif isinstance(item, float) or type(item) is int and not -(2**63) <= item < 2**63:
            raise ValueError("invalid canonical integer")
    numbers(value)
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def projection_hash(value):
    return hashlib.sha256(canonical(value)).hexdigest()


NOTE_MODE_VERSION = 5
NOTE_MODE_KIND = "personal_sync.note_settings"
DESKTOP_FEATURES_VERSION = 6
DESKTOP_FEATURES_KIND = "personal_sync.desktop_features"

# Marker8 extends automatic transport eligibility, not the record format.
# Capability advertising and fresh-session authorization are separate gates.
AUTO_CONNECTION_VERSION = 8
AUTO_CONNECTION_TRIGGER = "auto_connection"
CONNECTION_DATA_KIND = "personal_sync.connection_data"
# Reserved for the full/import extension; no default capability list uses it.
CONNECTION_CONTENT_VERSION = 15
CONNECTION_ATTACHMENT_KINDS = frozenset({"personal_sync.attachment_request", "personal_sync.attachment_chunk",
                                        "personal_sync.attachment_result"})
SYNC_TRIGGERS = frozenset({"manual", "auto_wifi", AUTO_CONNECTION_TRIGGER})
AUTOMATIC_TRIGGERS = frozenset({"auto_wifi", AUTO_CONNECTION_TRIGGER})


def auto_connection_supported(local_items, remote_items):
    def marked(items):
        if not isinstance(items, dict):
            return False
        for name in ("personal_notes_sync", "personal_tasks_sync"):
            item = items.get(name)
            if (not isinstance(item, dict) or item.get("available") is not True
                    or not isinstance(item.get("versions"), list)
                    or not any(type(value) is int and value == AUTO_CONNECTION_VERSION for value in item["versions"])):
                return False
        return True
    return marked(local_items) and marked(remote_items)


def automatic_trigger(transport, negotiated):
    if transport not in {"wifi", "bluetooth"}:
        return None
    if negotiated:
        return AUTO_CONNECTION_TRIGGER
    return "auto_wifi" if transport == "wifi" else None


def sync_trigger_allowed(trigger, negotiated):
    return trigger in SYNC_TRIGGERS and (trigger != AUTO_CONNECTION_TRIGGER or negotiated)


def validate_desktop_features(body):
    if (not isinstance(body, dict) or set(body) != {"format", "revision", "custom_tab", "tree"}
            or type(body.get("format")) is not int or body["format"] != DESKTOP_FEATURES_VERSION
            or type(body.get("revision")) is not int or not 1 <= body["revision"] <= MAX_SAFE_INTEGER
            or type(body.get("custom_tab")) is not bool or type(body.get("tree")) is not bool):
        raise ValueError("invalid desktop features")
    return body


def accept_desktop_features(current, incoming):
    validate_desktop_features(incoming)
    if current is not None:
        validate_desktop_features(current)
        if incoming["revision"] < current["revision"] or incoming["revision"] == current["revision"] and incoming != current:
            raise ValueError("stale desktop features")
    return dict(incoming)


def validate_note_settings(body):
    if (not isinstance(body, dict) or set(body) != {"format", "mode", "revision", "epoch", "peer_epoch"}
            or type(body.get("format")) is not int or body["format"] != NOTE_MODE_VERSION
            or body.get("mode") not in ("two_way", "phone_import")
            or type(body.get("revision")) is not int or not 1 <= body["revision"] <= MAX_SAFE_INTEGER
            or not isinstance(body.get("epoch"), str) or not UUID4.fullmatch(body["epoch"])
            or not isinstance(body.get("peer_epoch"), str)
            or body["peer_epoch"] and not UUID4.fullmatch(body["peer_epoch"])):
        raise ValueError("invalid note direction")
    return body


def note_settings(mode="phone_import", revision=1, peer_epoch=""):
    return validate_note_settings({"format": NOTE_MODE_VERSION, "mode": mode, "revision": revision,
                                   "epoch": str(uuid.uuid4()), "peer_epoch": peer_epoch})


def accept_note_settings(current, incoming):
    validate_note_settings(incoming)
    if current is not None:
        validate_note_settings(current)
        revision, previous = incoming["revision"], current["revision"]
        if (revision < previous or revision == previous and
                {k: v for k, v in incoming.items() if k != "peer_epoch"} !=
                {k: v for k, v in current.items() if k != "peer_epoch"} or
                revision > previous and incoming["epoch"] == current["epoch"]):
            raise ValueError("stale note direction")
    return dict(incoming)


def note_settings_echo(local, remote):
    validate_note_settings(local)
    if remote is not None:
        validate_note_settings(remote)
    return dict(local, peer_epoch=remote["epoch"] if remote else "")


def note_import_mode(local, remote):
    values = [validate_note_settings(value) for value in (local, remote) if value is not None]
    return any(value["mode"] == "phone_import" for value in values)


def note_settings_ready(local, remote, received_on_connection, sent_on_connection):
    if not received_on_connection or not sent_on_connection or local is None or remote is None:
        return False
    try:
        validate_note_settings(local)
        validate_note_settings(remote)
    except ValueError:
        return False
    return local["peer_epoch"] == remote["epoch"] and remote["peer_epoch"] == local["epoch"]


def same_note_policy(left, right):
    return (isinstance(left, dict) and isinstance(right, dict) and
            {key: value for key, value in left.items() if key != "peer_epoch"} ==
            {key: value for key, value in right.items() if key != "peer_epoch"})


class PersonalNoteSession:
    """Connection-local evidence, never reconstructed from persisted consent."""

    def __init__(self):
        self.sent = None
        self.received = None

    def ready(self, local, remote):
        return (same_note_policy(local, self.sent) and
                same_note_policy(remote, self.received) and
                note_settings_ready(self.sent, self.received, True, True))


def note_message_uses_notes(kind, body, decision_kinds=None):
    if kind == "personal_sync.batch":
        return any(record.get("kind") in ("note", "notebook") for record in body.get("records", []))
    if kind == "personal_sync.request":
        return "notes" in body.get("modules", [])
    if kind in ("personal_sync.attachment_request", "personal_sync.attachment_chunk", "personal_sync.attachment_result"):
        return True
    if kind == "personal_sync.deletion_proposals":
        return any(proposal.get("kind") != "task" for proposal in body.get("proposals", []))
    if kind == "personal_sync.deletion_decision":
        return decision_kinds is None or any(value != "task" for value in decision_kinds)
    if kind == "personal_sync.report":
        return any(body.get(direction, {}).get(module, 0) > 0
                   for direction in ("sent", "received") for module in ("notes", "notebooks"))
    return False


def note_direction_allowed(role, outgoing, kind, body, importing, decision_kinds=None):
    if role not in ("phone", "desktop"):
        raise ValueError("invalid endpoint role")
    if not importing or kind in (NOTE_MODE_KIND, "personal_sync.settings"):
        return True
    phone_to_desktop = role == "phone" if outgoing else role == "desktop"
    if kind == "personal_sync.batch":
        records = body.get("records")
        return isinstance(records, list) and (phone_to_desktop or
            all(isinstance(record, dict) and record.get("kind") == "task" for record in records))
    if kind == "personal_sync.attachment_chunk":
        return phone_to_desktop
    if kind == "personal_sync.attachment_request":
        return not phone_to_desktop
    if kind == "personal_sync.deletion_proposals":
        proposals = body.get("proposals")
        return isinstance(proposals, list) and all(isinstance(value, dict) and value.get("kind") == "task" for value in proposals)
    if kind == "personal_sync.deletion_decision":
        decisions = body.get("decisions")
        return (isinstance(decisions, list) and isinstance(decision_kinds, list) and
                len(decisions) == len(decision_kinds) and all(value == "task" for value in decision_kinds))
    return True


def custom_source_id(source_id, item_id):
    """Custom identity is independent of module placement and display labels."""
    if (not isinstance(source_id, str) or not UUID4.fullmatch(source_id)
            or not isinstance(item_id, str) or not item_id
            or any(ord(char) < 32 or ord(char) == 127 for char in item_id)):
        raise ValueError("invalid custom source identity")
    try:
        if len(item_id.encode("utf-8")) > 640:
            raise ValueError("invalid custom source identity")
        material = canonical(["personal-custom-v1", source_id, item_id])
    except UnicodeError as error:
        raise ValueError("invalid custom source identity") from error
    return "custom:" + hashlib.sha256(material).hexdigest()


def validate_custom_settings(body):
    """Separate V4 scope contract; never extend the V1 settings key set."""
    if (not isinstance(body, dict) or set(body) != {
            "format", "scope", "enabled", "revision", "epoch"}
            or type(body.get("format")) is not int or body["format"] != 4
            or body.get("scope") != "custom" or type(body.get("enabled")) is not bool
            or type(body.get("revision")) is not int
            or not 1 <= body["revision"] <= MAX_SAFE_INTEGER
            or not isinstance(body.get("epoch"), str) or not UUID4.fullmatch(body["epoch"])):
        raise ValueError("invalid custom sync settings")
    return body


def custom_scope_allowed(local, remote, local_versions, remote_versions,
                         own_device, remote_own_device, sender_epoch, receiver_epoch,
                         sender_revision, receiver_revision):
    """Check a captured run fence against *current* persisted bilateral consent.

    Call under the storage transaction lock, not just when staging a packet.
    Missing upgrade state is deliberately denied, regardless of ordinary grants.
    """
    try:
        validate_custom_settings(local)
        validate_custom_settings(remote)
    except ValueError:
        return False
    return (own_device is True and remote_own_device is True
            and isinstance(local_versions, list) and isinstance(remote_versions, list)
            and any(type(version) is int and version == 4 for version in local_versions)
            and any(type(version) is int and version == 4 for version in remote_versions)
            and local["enabled"] and remote["enabled"]
            and sender_epoch == remote["epoch"] and receiver_epoch == local["epoch"]
            and type(sender_revision) is int and sender_revision == remote["revision"]
            and type(receiver_revision) is int and receiver_revision == local["revision"])


def accept_custom_settings(current, incoming):
    """Reject rollback and same-revision equivocation, including after restart.

    The caller must persist the returned value before acknowledging it. Identical
    retransmissions are safe; every actual change requires a fresh epoch.
    """
    validate_custom_settings(incoming)
    if current is not None:
        validate_custom_settings(current)
        if incoming["revision"] == current["revision"] and incoming == current:
            return dict(current)
        if incoming["revision"] <= current["revision"] or incoming["epoch"] == current["epoch"]:
            raise ValueError("stale custom sync settings")
    return dict(incoming)


CUSTOM_KINDS = {"personal_sync.custom_settings", "personal_sync.custom_request", "personal_sync.custom_batch"}
CUSTOM_TIMEZONES = frozenset(available_timezones())


def validate_custom_body(kind, body):
    """Separate V4 mirror contract. Absence in a batch never means deletion."""
    def exact(value, fields):
        if not isinstance(value, dict) or set(value) != set(fields.split()):
            raise ValueError("invalid custom fields")
    def number(value, minimum, maximum):
        if type(value) is not int or not minimum <= value <= maximum:
            raise ValueError("invalid custom number")
    def text(value, maximum):
        if not isinstance(value, str):
            raise ValueError("invalid custom text")
        try:
            if len(value.encode("utf-8")) > maximum or any(ord(c) < 32 or ord(c) == 127 for c in value if c not in "\n\r\t"):
                raise ValueError("invalid custom text")
        except UnicodeError as error:
            raise ValueError("invalid custom text") from error
    def date(value):
        if value == "":
            return
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError("invalid custom date")
        datetime.date.fromisoformat(value)
    if kind == "personal_sync.custom_settings":
        return validate_custom_settings(body)
    fields = "format sender_epoch receiver_epoch sender_revision receiver_revision trigger"
    if kind == "personal_sync.custom_batch":
        fields += " source_id revision upserts deletions"
    elif kind != "personal_sync.custom_request":
        raise ValueError("unknown custom message")
    exact(body, fields)
    number(body["format"], 4, 4)
    for field in ("sender_revision", "receiver_revision"):
        number(body[field], 1, MAX_SAFE_INTEGER)
    for field in ("sender_epoch", "receiver_epoch"):
        if not isinstance(body[field], str) or not UUID4.fullmatch(body[field]):
            raise ValueError("invalid custom epoch")
    if body["trigger"] not in ("manual", "auto_wifi"):
        raise ValueError("invalid custom trigger")
    if kind == "personal_sync.custom_request":
        return body
    if not isinstance(body["source_id"], str) or not UUID4.fullmatch(body["source_id"]):
        raise ValueError("invalid custom source")
    number(body["revision"], 1, MAX_SAFE_INTEGER)
    if (not isinstance(body["upserts"], list) or not isinstance(body["deletions"], list)
            or not 1 <= len(body["upserts"]) + len(body["deletions"]) <= 32):
        raise ValueError("invalid custom batch size")
    ids = []
    for record in body["upserts"] + body["deletions"]:
        deleting = record in body["deletions"]
        exact(record, "id item_id prior_hash" if deleting else "id item_id kind hash value")
        if record["id"] != custom_source_id(body["source_id"], record["item_id"]):
            raise ValueError("invalid custom identity")
        digest = record["prior_hash" if deleting else "hash"]
        if not isinstance(digest, str) or not HASH.fullmatch(digest):
            raise ValueError("invalid custom hash")
        ids.append(record["id"])
        if deleting:
            continue
        if record["kind"] not in ("task", "appointment"):
            raise ValueError("invalid custom item kind")
        value = record["value"]
        exact(value, "module_id module_title title note date time timezone completed module_reminders item_reminder lead_minutes default_minute recurrence")
        custom_source_id(body["source_id"], value["module_id"])
        for key, maximum in (("module_title", 480), ("title", 1200), ("note", 20000), ("timezone", 160)):
            text(value[key], maximum)
        date(value["date"])
        if not isinstance(value["time"], str) or value["time"] and not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value["time"]):
            raise ValueError("invalid custom time")
        try:
            if (not re.fullmatch(r"[A-Za-z][A-Za-z0-9_+.-]*(?:/[A-Za-z0-9_+.-]+)*", value["timezone"])
                    or value["timezone"] in {"localtime", "posixrules"}
                    or value["timezone"].startswith(("posix/", "right/", "SystemV/"))
                    or value["timezone"] not in CUSTOM_TIMEZONES):
                raise ValueError("not an IANA timezone")
            ZoneInfo(value["timezone"])
        except (ValueError, ZoneInfoNotFoundError) as error:
            raise ValueError("invalid custom timezone") from error
        for key in ("completed", "module_reminders", "item_reminder"):
            if type(value[key]) is not bool:
                raise ValueError("invalid custom boolean")
        number(value["lead_minutes"], 0, 525600)
        number(value["default_minute"], 0, 1439)
        recurrence = value["recurrence"]
        exact(recurrence, "frequency interval until dates ordinal weekday")
        frequency = recurrence["frequency"]
        if frequency not in ("none", "daily", "weekly", "monthly", "yearly", "custom"):
            raise ValueError("invalid custom recurrence")
        number(recurrence["interval"], 1, 3660)
        number(recurrence["ordinal"], -1, 4)
        number(recurrence["weekday"], 0, 7)
        date(recurrence["until"])
        dates = recurrence["dates"]
        if not isinstance(dates, list) or len(dates) > 1000:
            raise ValueError("invalid custom recurrence dates")
        for day in dates:
            date(day)
            if not day:
                raise ValueError("empty recurrence date")
        if dates != sorted(set(dates)):
            raise ValueError("invalid custom recurrence ordering")
        if ((frequency != "custom" and dates) or (frequency == "custom" and recurrence["until"])
                or (bool(recurrence["ordinal"]) != bool(recurrence["weekday"]))
                or (frequency != "monthly" and recurrence["ordinal"])
                or (record["kind"] == "task" and frequency != "none")
                or (record["kind"] == "appointment" and value["completed"])):
            raise ValueError("inconsistent custom recurrence")
        if projection_hash(value) != digest:
            raise ValueError("invalid custom projection hash")
    if len(ids) != len(set(ids)) or len(canonical(body)) > 192 * 1024:
        raise ValueError("duplicate or oversized custom records")
    return body


def records_hash(records):
    """Hash of one complete, deterministically ordered V2 direction."""
    keys = [(item.get("kind"), item.get("id")) for item in records]
    if keys != sorted(set(keys), key=lambda item: (item[0].encode(), item[1].encode())):
        raise ValueError("invalid personal sync record ordering")
    return hashlib.sha256(canonical(records)).hexdigest()


def mime_from_magic(raw):
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    if raw.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if raw.startswith(b"%PDF-"):
        return "application/pdf"
    return None


def decode_attachment_data_url(value):
    """Strict sender preflight. The returned bytes are suitable for snapshot staging."""
    if not isinstance(value, str) or len(value) > 12_000_000 or not value.startswith("data:"):
        raise ValueError("invalid attachment data URL")
    marker = ";base64,"
    split = value.find(marker)
    if split <= 5 or value.find(marker, split + 1) >= 0:
        raise ValueError("invalid attachment data URL")
    mime, encoded = value[5:split], value[split + len(marker):]
    if mime not in MIMES or not encoded or not re.fullmatch(r"[A-Za-z0-9+/]*={0,2}", encoded):
        raise ValueError("invalid attachment data URL")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except ValueError as error:
        raise ValueError("invalid attachment base64") from error
    if not 1 <= len(raw) <= MAX_ATTACHMENT or base64.b64encode(raw).decode("ascii") != encoded:
        raise ValueError("invalid attachment size or base64")
    if mime_from_magic(raw) != mime:
        raise ValueError("attachment MIME mismatch")
    return mime, raw


def attachment_descriptor(attachment):
    """Build a V2 descriptor only after validating the actual data URL."""
    if not isinstance(attachment, dict):
        raise ValueError("invalid attachment")
    attachment_id, name = attachment.get("id"), attachment.get("name")
    mime, raw = decode_attachment_data_url(attachment.get("data", attachment.get("daten")))
    descriptor = {"attachment_id": attachment_id, "name": name,
                  "kind": MIMES[mime], "mime": mime, "size": len(raw),
                  "sha256": hashlib.sha256(raw).hexdigest()}
    validate_attachment_descriptor(descriptor)
    return descriptor, raw


def validate_attachment_descriptor(value):
    fields = {"attachment_id", "name", "kind", "mime", "size", "sha256"}
    if (not isinstance(value, dict) or set(value) != fields
            or not _identifier(value.get("attachment_id"))
            or "\0" in value["attachment_id"] or not _text(value.get("name"), 720)
            or not value["name"] or any(ord(char) < 32 or ord(char) == 127 or char in "/\\" for char in value["name"])
            or value.get("mime") not in MIMES or value.get("kind") != MIMES.get(value.get("mime"))
            or isinstance(value.get("size"), bool) or not isinstance(value.get("size"), int)
            or not 1 <= value["size"] <= MAX_ATTACHMENT or not HASH.fullmatch(value.get("sha256", ""))):
        raise ValueError("invalid attachment descriptor")
    return value


def normalize_clock(clock):
    if not isinstance(clock, list) or not 1 <= len(clock) <= 16:
        raise ValueError("invalid personal sync clock")
    result = []
    previous = ""
    for item in clock:
        if (not isinstance(item, dict) or set(item) != {"actor_id", "counter"}
                or not UUID4.fullmatch(item.get("actor_id", ""))
                or isinstance(item.get("counter"), bool)
                or not isinstance(item.get("counter"), int)
                or not 1 <= item["counter"] <= MAX_SAFE_INTEGER
                or item["actor_id"].encode("utf-8") <= previous.encode("utf-8")):
            raise ValueError("invalid personal sync clock")
        previous = item["actor_id"]
        result.append({"actor_id": previous, "counter": item["counter"]})
    return result


def compare_clock(left, right):
    a = {item["actor_id"]: item["counter"] for item in normalize_clock(left)}
    b = {item["actor_id"]: item["counter"] for item in normalize_clock(right)}
    greater = any(a.get(key, 0) > b.get(key, 0) for key in a.keys() | b.keys())
    smaller = any(a.get(key, 0) < b.get(key, 0) for key in a.keys() | b.keys())
    if greater and smaller:
        return "concurrent"
    if greater:
        return "dominates"
    if smaller:
        return "dominated"
    return "equal"


def merge_clocks(left, right):
    values = {}
    for item in normalize_clock(left) + normalize_clock(right):
        values[item["actor_id"]] = max(values.get(item["actor_id"], 0), item["counter"])
    if len(values) > 16:
        raise ValueError("personal sync clock overflow")
    return [{"actor_id": key, "counter": values[key]}
            for key in sorted(values, key=lambda item: item.encode("utf-8"))]


def conflict_id(kind, original_id, loser_hash):
    raw = hashlib.sha256((kind + "\0" + original_id + "\0" + loser_hash).encode("utf-8")).digest()
    shaped = bytearray(raw[:16])
    shaped[6] = (shaped[6] & 0x0f) | 0x40
    shaped[8] = (shaped[8] & 0x3f) | 0x80
    return str(uuid.UUID(bytes=bytes(shaped)))


def deletion_proposal_id(peer_device_id, kind, entity_id, parent_id, clock, prior_hash):
    """Stable per-peer id; old peer tombstones cannot target a replacement peer."""
    normalize_clock(clock)
    if (not UUID4.fullmatch(peer_device_id) or kind not in DELETION_KINDS
            or not _identifier(entity_id) or not _identifier(parent_id, allow_empty=True)):
        raise ValueError("invalid deletion proposal identity")
    material = canonical([peer_device_id, kind, entity_id, parent_id, clock, prior_hash])
    raw = hashlib.sha256(b"personal-deletion-v1\0" + material).digest()
    shaped = bytearray(raw[:16])
    shaped[6] = (shaped[6] & 0x0f) | 0x40
    shaped[8] = (shaped[8] & 0x3f) | 0x80
    return str(uuid.UUID(bytes=bytes(shaped)))


def _text(value, maximum=MAX_TEXT):
    return isinstance(value, str) and len(value.encode("utf-8")) <= maximum


def _identifier(value, allow_empty=False):
    return (_text(value, MAX_ID) and "\0" not in value and value == value.strip()
            and (allow_empty or bool(value)))


def validate_selected_records(request, records, *, complete=False, reply=False):
    selected = request.get("send_item")
    if not selected:
        return
    target = [record for record in records if (record["kind"], record["id"]) == (selected["kind"], selected["id"])]
    if any((selected["kind"] != "note" if record["kind"] == "notebook" else
            (record["kind"], record["id"]) != (selected["kind"], selected["id"])) for record in records):
        raise ValueError("record outside selected personal entry")
    if complete and (records or not reply):
        if len(target) != 1 or any(record["kind"] == "notebook" and
                record["id"] != target[0]["value"].get("notebook_id") for record in records):
            raise ValueError("single-item send contains unrelated or missing content")


def validate_connection_data(value):
    """Decode the full/import envelope, without granting a reader or a run."""
    fields = {"format", "content_mode", "settings_sha256", "kind", "body"}
    if (not isinstance(value, dict) or set(value) != fields or
            type(value["format"]) is not int or value["format"] != 1 or
            value["content_mode"] not in ("two_way", "phone_import") or
            not isinstance(value["settings_sha256"], str) or not HASH.fullmatch(value["settings_sha256"]) or
            not isinstance(value["kind"], str) or not isinstance(value["body"], dict)):
        raise ValueError("invalid connection content envelope")
    kind, body = value["kind"], value["body"]
    if kind in CONNECTION_ATTACHMENT_KINDS:
        formats = (2,)
    elif kind in ("personal_sync.request", "personal_sync.batch", "personal_sync.report"):
        formats = (3, 14)
    else:
        raise ValueError("invalid connection content kind")
    if type(body.get("format")) is not int or body["format"] not in formats:
        raise ValueError("invalid connection content format")
    if kind in ("personal_sync.request", "personal_sync.report") and body.get("trigger") != AUTO_CONNECTION_TRIGGER:
        raise ValueError("invalid connection content trigger")
    validate_body(kind, body)
    if len(canonical(value)) > MAX_PACKET:
        raise ValueError("connection content envelope too large")
    return value


def validate_value(kind, value, format=1):
    if not isinstance(value, dict):
        raise ValueError("invalid personal sync value")
    fields = {
        "note": {"title", "text", "html", "notebook_id", "symbol", "created_ms", "modified_ms"} |
                ({"attachments"} if format >= 2 else set()) |
                ({"origin_app"} if format == PROVENANCE_FORMAT else set()),
        "task": {"title", "note", "due", "priority", "completed", "remind", "lead_days",
                  "reminder_minute", "created_ms", "modified_ms"} |
                ({"uid", "parent_uid", "order"} if format in {3, PROVENANCE_FORMAT} else set()) |
                ({"origin_app"} if format == PROVENANCE_FORMAT else set()),
        "notebook": {"name", "modified_ms"},
    }[kind]
    if set(value) != fields:
        raise ValueError("invalid personal sync value fields")
    for name, item in value.items():
        if name == "origin_app":
            if item not in ("", "notes", "organizer"):
                raise ValueError("invalid original application")
            continue
        if name == "attachments":
            if not isinstance(item, list) or len(item) > MAX_ATTACHMENTS:
                raise ValueError("invalid attachments")
            ids = []
            for descriptor in item:
                validate_attachment_descriptor(descriptor)
                ids.append(descriptor["attachment_id"])
            if len(ids) != len(set(ids)):
                raise ValueError("duplicate attachment id")
            continue
        if name in {"created_ms", "modified_ms", "priority", "lead_days", "reminder_minute", "order"}:
            if (isinstance(item, bool) or not isinstance(item, int) or item < 0
                    or item > (MAX_TIMESTAMP if name.endswith("_ms") else MAX_SAFE_INTEGER)):
                raise ValueError("invalid personal sync number")
        elif name in {"completed", "remind"}:
            if not isinstance(item, bool):
                raise ValueError("invalid personal sync boolean")
        elif not _text(item, 160 if name in {"notebook_id", "symbol", "due", "uid", "parent_uid"} else MAX_TEXT):
            raise ValueError("invalid personal sync text")
        elif name in {"notebook_id", "uid", "parent_uid"} and item != item.strip():
            raise ValueError("invalid notebook id")
    if kind == "task" and (value["priority"] not in {1, 2, 3}
                            or value["lead_days"] > 365 or value["reminder_minute"] > 1439
                            or value["due"] and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value["due"])):
        raise ValueError("invalid personal sync task")
    return value


def validate_record(record, format=1):
    fields = {"kind", "id", "state", "clock", "hash", "modified_ms", "value"}
    if (not isinstance(record, dict) or set(record) != fields or record.get("kind") not in KINDS
            or record.get("state") != "live" or not _identifier(record.get("id"))
            or not HASH.fullmatch(record.get("hash", ""))
            or isinstance(record.get("modified_ms"), bool) or not isinstance(record.get("modified_ms"), int)
            or not 0 <= record["modified_ms"] <= MAX_TIMESTAMP):
        raise ValueError("invalid personal sync record")
    normalize_clock(record["clock"])
    validate_value(record["kind"], record["value"], format)
    if projection_hash(record["value"]) != record["hash"] or record["modified_ms"] != record["value"]["modified_ms"]:
        raise ValueError("invalid personal sync record hash")
    return record


def validate_body(kind, body):
    if kind == DESKTOP_FEATURES_KIND:
        return validate_desktop_features(body)
    if not isinstance(body, dict) or type(body.get("format")) is not int:
        raise ValueError("invalid personal sync body")
    if kind == NOTE_MODE_KIND:
        validate_note_settings(body)
    elif kind == "personal_sync.settings":
        if set(body) != {"format", "own_device"} or body.get("format") != FORMAT or not isinstance(body.get("own_device"), bool):
            raise ValueError("invalid personal sync settings")
    elif kind == "personal_sync.request":
        if (set(body) != {"format", "run_id", "trigger", "modules"} | ({"send_item"} if "send_item" in body else set()) or body.get("format") not in FORMATS
                or not UUID4.fullmatch(body.get("run_id", "")) or body.get("trigger") not in SYNC_TRIGGERS
                or body.get("modules") not in (["notes"], ["tasks"], ["notes", "tasks"])):
            raise ValueError("invalid personal sync request")
        if "send_item" in body:
            item = body["send_item"]
            if (body["format"] not in {3, PROVENANCE_FORMAT} or body["trigger"] != "manual" or not isinstance(item, dict)
                    or set(item) != {"kind", "id"} or item["kind"] not in {"note", "task"}
                    or not _identifier(item["id"]) or body["modules"] != ["notes" if item["kind"] == "note" else "tasks"]):
                raise ValueError("invalid single-item send")
    elif kind == "personal_sync.batch":
        format = body.get("format")
        fields = {"format", "run_id", "batch_id", "sequence", "last", "reply", "records"} | ({"records_hash"} if format >= 2 else set())
        if (set(body) != fields or format not in FORMATS
                or not UUID4.fullmatch(body.get("run_id", ""))
                or not UUID4.fullmatch(body.get("batch_id", ""))
                or isinstance(body.get("sequence"), bool) or not isinstance(body.get("sequence"), int)
                or not 0 <= body["sequence"] <= 100000 or not isinstance(body.get("last"), bool)
                or not isinstance(body.get("reply"), bool) or not isinstance(body.get("records"), list)
                or len(body["records"]) > MAX_RECORDS):
            raise ValueError("invalid personal sync batch")
        keys = []
        for record in body["records"]:
            validate_record(record, format)
            keys.append((record["kind"], record["id"]))
        ordered = sorted(set(keys), key=lambda item: (item[0].encode("utf-8"), item[1].encode("utf-8")))
        if keys != ordered or len(canonical(body)) > MAX_BATCH_BODY or (format >= 2 and not HASH.fullmatch(body.get("records_hash", ""))):
            raise ValueError("invalid personal sync batch ordering")
    elif kind == "personal_sync.report":
        format = body.get("format")
        fields = {"format", "run_id", "state", "trigger", "transport", "sent", "received",
                   "conflicts", "attachments_omitted", "oversized_skipped", "started_ms", "finished_ms", "error",
                   "deletions"}
        if format >= 2:
            fields.add("attachments")
        if set(body) != fields or format not in FORMATS or not UUID4.fullmatch(body.get("run_id", "")):
            raise ValueError("invalid personal sync report")
        if (body.get("state") not in {"complete", "partial", "blocked", "failed"}
                or body.get("trigger") not in SYNC_TRIGGERS or body.get("transport") not in {"wifi", "bluetooth"}
                or body["trigger"] == AUTO_CONNECTION_TRIGGER and format not in (3, 14)):
            raise ValueError("invalid personal sync report state")
        counts = {"notes", "tasks", "notebooks"}
        if any(not isinstance(body.get(name), int) or isinstance(body.get(name), bool) or body[name] < 0
               or body[name] > (MAX_TIMESTAMP if name.endswith("_ms") else MAX_SAFE_INTEGER)
               for name in {"conflicts", "attachments_omitted", "oversized_skipped", "started_ms", "finished_ms"}):
            raise ValueError("invalid personal sync report count")
        if (any(not isinstance(body.get(name), dict) or set(body[name]) != counts or any(
                 not isinstance(number, int) or isinstance(number, bool) or
                 not 0 <= number <= MAX_SAFE_INTEGER for number in body[name].values())
               for name in {"sent", "received"}) or body.get("error") not in {
                   "none", "offline", "not_granted", "too_large", "save_failed", "protocol", "unknown"}
                 or body["finished_ms"] < body["started_ms"]):
            raise ValueError("invalid personal sync report counters")
        if format >= 2:
            attachments = body["attachments"]
            names = {"declared", "requested", "sent", "received", "reused", "preserved", "failed", "bytes"}
            if (not isinstance(attachments, dict) or set(attachments) != names or any(
                    isinstance(number, bool) or not isinstance(number, int) or not 0 <= number <= MAX_SAFE_INTEGER
                    for number in attachments.values())):
                raise ValueError("invalid attachment report")
        deletions = body["deletions"]
        if (not isinstance(deletions, dict) or set(deletions) != {
                "pending", "deleted", "restored", "conflicts", "blocked", "trash"}):
            raise ValueError("invalid deletion report")
        trash = deletions.get("trash")
        if (not isinstance(trash, dict) or set(trash) != {"notes", "tasks", "notebooks", "attachments"}
                or any(isinstance(number, bool) or not isinstance(number, int) or not 0 <= number <= MAX_SAFE_INTEGER
                       for number in trash.values())
                or any(isinstance(deletions[name], bool) or not isinstance(deletions[name], int)
                       or not 0 <= deletions[name] <= MAX_SAFE_INTEGER
                       for name in {"pending", "deleted", "restored", "conflicts", "blocked"})):
            raise ValueError("invalid deletion report counters")
    elif kind == "personal_sync.attachment_request":
        fields = {"format", "run_id", "reply", "records_hash", "wants"}
        if (set(body) != fields or body.get("format") != 2 or not UUID4.fullmatch(body.get("run_id", ""))
                or not isinstance(body.get("reply"), bool) or not HASH.fullmatch(body.get("records_hash", ""))
                or not isinstance(body.get("wants"), list) or not 1 <= len(body["wants"]) <= 64):
            raise ValueError("invalid attachment request")
        hashes = []
        for want in body["wants"]:
            if (not isinstance(want, dict) or set(want) != {"sha256", "ranges"}
                    or not HASH.fullmatch(want.get("sha256", "")) or not isinstance(want.get("ranges"), list)
                    or not 1 <= len(want["ranges"]) <= 128):
                raise ValueError("invalid attachment want")
            previous = -1
            for pair in want["ranges"]:
                if (not isinstance(pair, list) or len(pair) != 2 or any(isinstance(n, bool) or not isinstance(n, int) for n in pair)
                        or not 0 <= pair[0] < pair[1] <= 47 or pair[0] < previous):
                    raise ValueError("invalid attachment ranges")
                previous = pair[1]
            hashes.append(want["sha256"])
        if hashes != sorted(set(hashes), key=lambda item: item.encode()):
            raise ValueError("invalid attachment want ordering")
    elif kind == "personal_sync.attachment_chunk":
        fields = {"format", "run_id", "reply", "records_hash", "sha256", "index", "data"}
        if (set(body) != fields or body.get("format") != 2 or not UUID4.fullmatch(body.get("run_id", ""))
                or not isinstance(body.get("reply"), bool) or not HASH.fullmatch(body.get("records_hash", ""))
                or not HASH.fullmatch(body.get("sha256", "")) or isinstance(body.get("index"), bool)
                or not isinstance(body.get("index"), int) or not 0 <= body["index"] < 47
                or not isinstance(body.get("data"), str)):
            raise ValueError("invalid attachment chunk")
        try:
            raw = base64.b64decode(body["data"], validate=True)
        except ValueError as error:
            raise ValueError("invalid attachment chunk base64") from error
        if not raw or len(raw) > CHUNK_RAW or base64.b64encode(raw).decode("ascii") != body["data"] or len(canonical(body)) > MAX_PACKET:
            raise ValueError("invalid attachment chunk size")
    elif kind == "personal_sync.attachment_result":
        fields = {"format", "run_id", "reply", "records_hash", "sha256", "state", "error"}
        if (set(body) != fields or body.get("format") != 2 or not UUID4.fullmatch(body.get("run_id", ""))
                or not isinstance(body.get("reply"), bool) or not HASH.fullmatch(body.get("records_hash", ""))
                or not HASH.fullmatch(body.get("sha256", "")) or body.get("state") not in {"complete", "failed"}
                or body.get("error") not in {"none", "not_found", "invalid", "too_large", "save_failed"}
                or (body["state"] == "complete") != (body["error"] == "none")):
            raise ValueError("invalid attachment result")
    elif kind == "personal_sync.deletion_proposals":
        fields = {"format", "run_id", "proposal_batch_id", "sequence", "last", "proposals"}
        if (set(body) != fields or body.get("format") != 1
                or not UUID4.fullmatch(body.get("run_id", ""))
                or not UUID4.fullmatch(body.get("proposal_batch_id", ""))
                or isinstance(body.get("sequence"), bool) or not isinstance(body.get("sequence"), int)
                or not 0 <= body["sequence"] <= 100000 or not isinstance(body.get("last"), bool)
                or not isinstance(body.get("proposals"), list) or len(body["proposals"]) > MAX_RECORDS):
            raise ValueError("invalid deletion proposals")
        ids = []
        for proposal in body["proposals"]:
            exact = {"proposal_id", "kind", "id", "parent_id", "clock", "prior_hash", "deleted_ms", "label"}
            if (not isinstance(proposal, dict) or set(proposal) != exact
                    or not UUID4.fullmatch(proposal.get("proposal_id", ""))
                    or proposal.get("kind") not in DELETION_KINDS
                    or not _identifier(proposal.get("id"))
                    or not _identifier(proposal.get("parent_id"), allow_empty=True)
                    or (proposal["kind"] == "attachment") != bool(proposal["parent_id"])
                    or not HASH.fullmatch(proposal.get("prior_hash", ""))
                    or isinstance(proposal.get("deleted_ms"), bool) or not isinstance(proposal.get("deleted_ms"), int)
                    or not 0 <= proposal["deleted_ms"] <= MAX_TIMESTAMP
                    or not _text(proposal.get("label"), 240)
                    or any(ord(char) < 32 or ord(char) == 127 for char in proposal["label"])):
                raise ValueError("invalid deletion proposal")
            normalize_clock(proposal["clock"]); ids.append(proposal["proposal_id"])
        if ids != sorted(set(ids), key=lambda item: item.encode("utf-8")) or len(canonical(body)) > MAX_PACKET:
            raise ValueError("invalid deletion proposal ordering")
    elif kind == "personal_sync.deletion_decision":
        fields = {"format", "run_id", "decision_id", "decisions"}
        if (set(body) != fields or body.get("format") != 1
                or not UUID4.fullmatch(body.get("run_id", ""))
                or not UUID4.fullmatch(body.get("decision_id", ""))
                or not isinstance(body.get("decisions"), list)
                or not 1 <= len(body["decisions"]) <= MAX_RECORDS):
            raise ValueError("invalid deletion decision")
        ids = []
        for decision in body["decisions"]:
            if (not isinstance(decision, dict) or set(decision) != {"proposal_id", "decision", "expected_clock"}
                    or not UUID4.fullmatch(decision.get("proposal_id", ""))
                    or decision.get("decision") not in {"delete", "restore"}):
                raise ValueError("invalid deletion decision")
            normalize_clock(decision["expected_clock"]); ids.append(decision["proposal_id"])
        if ids != sorted(set(ids), key=lambda item: item.encode("utf-8")) or len(canonical(body)) > MAX_PACKET:
            raise ValueError("invalid deletion decision ordering")
    else:
        raise ValueError("unknown personal sync kind")
    return body
