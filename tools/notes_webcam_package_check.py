#!/usr/bin/env python3
"""Read-only package/evidence checks for #994; never native acceptance.

No device connection, build, installation, signing, permission or publication.
Wire messages and operator exports are untrusted historical metadata. Even a
fully consistent bundle cannot establish the missing native Webcam/ACK/intent
observations. The CLI therefore returns 3 (native acceptance blocked), not 0.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "magnolie-organizer/bin"))
from magnolie_file_accept_message import parse_acceptance
from magnolie_file_offer import validate_offer
from magnolie_file_saved_message import parse_saved
from magnolie_file_sources import parse_command, parse_run_result

SCHEMA = "magnolie-notes-webcam-package-994-v1"
PLATFORMS = ("linux", "windows-direct", "windows-store")
SUFFIXES = {
    "linux": (".deb", ".rpm", ".AppImage", ".flatpak"),
    "windows-direct": (".exe", ".zip"),
    "windows-store": (".msix", ".msixbundle", ".appx", ".appxbundle"),
}
NATIVE_GAPS = (
    "installed_package_and_actual_media_capabilities",
    "authenticated_original_wifi_reader",
    "same_media_intent_before_and_after_start_ack",
    "same_media_intent_before_and_after_stop_ack",
    "start_and_stop_during_actual_original_transfer",
    "duplicate_has_no_second_job_offer_or_payload",
    "native_saved_and_owned_provider_readback",
    "native_source_end_and_worker_retirement",
    "real_media_revocation_before_ack_stops_further_payload",
    "separate_webcam_action_and_android_consent",
)
MAX_JSON = 4 * 1024 * 1024
MAX_FILE = 64 * 1024 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(value, expected, label):
    require(type(value) is dict and set(value) == set(expected),
            f"{label}: missing or unexpected fields")


def digest_text(value):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def integer(value, minimum=0, maximum=253_402_300_799_999):
    return type(value) is int and minimum <= value <= maximum


def stamp(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def regular(path):
    path = Path(path).absolute()
    require(not any(item.is_symlink() for item in (path, *path.parents)),
            "Symlinked evidence is not accepted")
    require(path.is_file() and stat.S_ISREG(path.stat().st_mode),
            "A regular evidence file is missing")
    return path


def unique_json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "Duplicate JSON field")
            result[key] = value
        return result

    def invalid_constant(value):
        raise ValueError(f"Non-finite JSON value: {value}")

    return json.loads(raw.decode("utf-8"), object_pairs_hook=pairs,
                      parse_constant=invalid_constant)


class EvidenceFiles:
    """Hash actual bytes, retain read identities and refuse in-run replacement."""

    def __init__(self, base):
        self.base = Path(base).absolute()
        self.identities = {}

    def path(self, name):
        require(type(name) is str and name and len(name) <= 4096
                and not any(ord(c) < 32 or ord(c) == 127 for c in name)
                and "\\" not in name, "Invalid evidence filename")
        relative = PurePosixPath(name)
        require(not relative.is_absolute() and relative.as_posix() == name
                and all(part not in {".", "..", ""} for part in name.split("/")),
                "Evidence paths must stay inside their bundle")
        return regular(self.base / name)

    def read(self, path, *, keep=False, limit=MAX_FILE):
        path = regular(path)
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                             | getattr(os, "O_NONBLOCK", 0))
        hasher = hashlib.sha256()
        pieces = []
        total = 0
        with os.fdopen(descriptor, "rb") as stream:
            before = os.fstat(stream.fileno())
            require(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= limit,
                    "Evidence file is empty, non-regular or too large")
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                total += len(block)
                require(total <= limit, "Evidence grew beyond the read bound")
                hasher.update(block)
                if keep:
                    pieces.append(block)
            after = os.fstat(stream.fileno())
        identity = stamp(before)
        require(identity == stamp(after) == stamp(regular(path).stat())
                and total == before.st_size, "Evidence changed while reading")
        require(path not in self.identities or self.identities[path] == identity,
                "Evidence was replaced during verification")
        self.identities[path] = identity
        return hasher.hexdigest(), total, b"".join(pieces) if keep else None

    def reference(self, value, *, as_json=False):
        fields(value, ("file", "sha256", "bytes"), "file reference")
        require(digest_text(value["sha256"]) and integer(value["bytes"], 1, MAX_FILE),
                "Invalid file size or SHA-256")
        path = self.path(value["file"])
        actual, size, data = self.read(path, keep=as_json,
                                       limit=MAX_JSON if as_json else MAX_FILE)
        require((actual, size) == (value["sha256"], value["bytes"]),
                "Evidence bytes differ from their recorded size/SHA-256")
        return unique_json(data) if as_json else path

    def message(self, value):
        fields(value, ("file", "sha256", "bytes", "captured_ms"), "wire message reference")
        at = value["captured_ms"]
        require(integer(at), "Invalid message capture time")
        message = self.reference({key: value[key] for key in ("file", "sha256", "bytes")}, as_json=True)
        require(type(message) is dict and integer(message.get("created_ms"))
                and integer(message.get("expires_ms"))
                and message["created_ms"] <= at < message["expires_ms"],
                "Message was not recorded within its own validity interval")
        return message, at

    def unchanged(self):
        for path, identity in self.identities.items():
            require(stamp(regular(path).stat()) == identity,
                    "Evidence changed before verification completed")


def verify_source_end(value, files, manifest, offer, saved_at, media_type, transfer_message_ids):
    """Validate the existing Notes-source wire contract, not native retirement."""
    fields(value, ("offer_request", "offer_result", "end_request", "end_result"), "source END")
    messages = {name: files.message(reference) for name, reference in value.items()}
    request, request_at = messages["offer_request"]
    offered, offered_at = messages["offer_result"]
    end_request, end_at = messages["end_request"]
    ended, ended_at = messages["end_result"]
    require(offered_at < request["expires_ms"] and ended_at < end_request["expires_ms"],
            "Source result arrived after its request expired")
    message_ids = [*transfer_message_ids, *(message["message_id"] for message, _ in messages.values())]
    require(len(set(message_ids)) == len(message_ids),
            "Transfer/source message ids must be distinct")
    command = parse_command(request, now=request_at)
    require(command.operation in ("offer_run", "offer_resume")
            and command.media_type == media_type, "END has no matching source offer request")
    offered_result = parse_run_result(
        offered, expected_request_id=command.request_id,
        expected_operation=command.operation, expected_version=command.expected_version,
        expected_run_id=command.run_id, expected_media_type=media_type, now=offered_at)
    require(offered_result.offer_id == offer["message_id"]
            and offered_result.manifest_sha256 == manifest.fingerprint,
            "Source run refers to another offer or manifest")
    end_command = parse_command(end_request, now=end_at)
    allowed_end = ("end_resume",) if command.operation == "offer_resume" else ("end_run", "end_album")
    require(end_command.operation in allowed_end and end_command.run_id == command.run_id
            and end_command.expected_version == command.expected_version
            and end_command.media_type == media_type, "END request changed the original run")
    result = parse_run_result(
        ended, expected_request_id=end_command.request_id,
        expected_operation=end_command.operation, expected_version=command.expected_version,
        expected_run_id=command.run_id, expected_media_type=media_type, now=ended_at)
    require(request_at <= offered_at <= saved_at <= end_at <= ended_at
            and result.run_ended and result.source_io_ended,
            "Source END is missing, premature or out of sequence")
    return "consistent_historical_wire_metadata"


def verify_transfer(value, files):
    fields(value, ("origin", "direction", "transport", "session_sha256", "sender_id", "receiver_id",
                   "media_type", "offer", "acceptance", "saved", "files", "source_end"), "transfer")
    require(value["origin"] in ("operator-capture", "synthetic-fixture"), "Unknown evidence origin")
    require(value["direction"] in ("notes-to-organizer", "organizer-to-notes")
            and value["transport"] == "wifi" and digest_text(value["session_sha256"]),
            "A named WLAN transfer is required; this claim does not authenticate its session")
    require(value["media_type"] in ("images", "video"), "Unknown media type")
    offer, offer_at = files.message(value["offer"])
    acceptance, accept_at = files.message(value["acceptance"])
    saved, saved_at = files.message(value["saved"])
    require(offer_at <= accept_at <= saved_at and accept_at < offer["expires_ms"],
            "Offer/acceptance/SAVED sequence is invalid")
    transfer_message_ids = tuple(message["message_id"] for message in (offer, acceptance, saved))
    require(len(set(transfer_message_ids)) == len(transfer_message_ids),
            "Offer/acceptance/SAVED message ids must be distinct")
    manifest = validate_offer(offer, value["sender_id"], value["receiver_id"], now=offer_at)
    accepted = parse_acceptance(acceptance, now=accept_at)
    require((accepted.offer_id, accepted.transfer_id, accepted.manifest_sha256)
            == (offer["message_id"], manifest.transfer_id, manifest.fingerprint),
            "Acceptance belongs to another original offer")
    confirmed = parse_saved(saved, manifest, now=saved_at)
    require((confirmed.acceptance_sha256, confirmed.permission_epoch, confirmed.destination_token)
            == (accepted.acceptance_sha256, accepted.permission_epoch, accepted.destination_token),
            "SAVED does not match the accepted destination/permission epoch")
    supplied = value["files"]
    require(type(supplied) is list and len(supplied) == len(manifest.files),
            "All original files and their readbacks are required")
    indexed = {}
    for member in supplied:
        fields(member, ("file_id", "original", "readback"), "original/readback member")
        require(type(member["file_id"]) is str and member["file_id"] not in indexed,
                "Duplicate or invalid original file id")
        indexed[member["file_id"]] = member
    require(set(indexed) == {member.id for member in manifest.files}, "Readback file set differs from original manifest")
    for member in manifest.files:
        given = indexed[member.id]
        original = files.reference(given["original"])
        readback = files.reference(given["readback"])
        require(not os.path.samefile(original, readback), "Readback must be a separate file, not the original or its hardlink")
        for key in ("original", "readback"):
            require((given[key]["sha256"], given[key]["bytes"]) == (member.sha256, member.size),
                    "Actual original/readback bytes differ from the transfer manifest")
    source_end = "missing_native_capture"
    if value["source_end"] is not None:
        require(value["direction"] == "notes-to-organizer",
                "Notes-source END is not the Organizer-source retirement protocol")
        source_end = verify_source_end(value["source_end"], files, manifest, offer, saved_at,
                                       value["media_type"], transfer_message_ids)
    return {
        "origin": value["origin"], "direction": value["direction"], "media_type": value["media_type"],
        "original_files": len(manifest.files), "original_bytes": manifest.total_bytes,
        "byte_equality": "passed", "saved_wire_consistency": "passed", "source_end_wire_consistency": source_end,
    }


def verify_bundle(evidence_path, notes_identity):
    evidence_path = regular(evidence_path)
    files = EvidenceFiles(evidence_path.parent)
    evidence_hash, _, raw = files.read(evidence_path, keep=True, limit=MAX_JSON)
    value = unique_json(raw)
    fields(value, ("schema", "notes_apk_sha256", "notes_source_sha256", "platforms"), "package evidence")
    require(value["schema"] == SCHEMA, "Unsupported package evidence schema")
    require(digest_text(value["notes_apk_sha256"]) and digest_text(value["notes_source_sha256"])
            and value["notes_apk_sha256"] == notes_identity["apk_sha256"]
            and value["notes_source_sha256"] == notes_identity["source_sha256"],
            "Evidence belongs to another Notes APK/source combination")
    records = value["platforms"]
    require(type(records) is list and len(records) == len(PLATFORMS),
            "Separate Linux, Windows Direct and Windows Store records are required")
    results = {}
    package_hashes = set()
    sessions = set()
    for record in records:
        fields(record, ("platform", "organizer_package", "installed_identity", "transfer"), "platform record")
        platform = record["platform"]
        require(type(platform) is str and platform in PLATFORMS and platform not in results,
                "Unknown or duplicate package platform")
        package = files.reference(record["organizer_package"])
        require(package.name.endswith(SUFFIXES[platform]), "Package format does not match the selected platform")
        package_hash = record["organizer_package"]["sha256"]
        require(package_hash not in package_hashes, "One artifact cannot stand in for multiple platform packages")
        package_hashes.add(package_hash)
        installed = "missing"
        if record["installed_identity"] is not None:
            files.reference(record["installed_identity"])
            installed = "file_integrity_only_not_native_identity_verified"
        transfer = verify_transfer(record["transfer"], files)
        session = record["transfer"]["session_sha256"]
        require(session not in sessions, "Each platform needs its own recorded session")
        sessions.add(session)
        results[platform] = {
            "organizer_package_sha256": package_hash, "organizer_package_bytes": record["organizer_package"]["bytes"],
            "artifact_integrity": "passed", "installed_identity": installed, "transfer": transfer,
            "native_webcam_package_acceptance": "blocked", "missing_native_checks": list(NATIVE_GAPS),
        }
    files.unchanged()
    return {
        "schema": "magnolie-notes-webcam-package-report-994-v1", "issue": 994,
        "evidence_sha256": evidence_hash, "notes": notes_identity,
        "offline_checks": "consistent", "platforms": results,
        "synthetic_evidence": any(item["transfer"]["origin"] == "synthetic-fixture" for item in results.values()),
        "native_webcam_package_acceptance": "blocked",
        "reason": "No native collector binds Webcam/ACK/intent/revocation observations to the installed package run. "
                  "File and wire consistency cannot supply that proof or publication approval.",
    }


def template():
    def reference(name, *, message=False):
        result = {"file": name, "sha256": None, "bytes": None}
        if message:
            result["captured_ms"] = None
        return result

    platforms = []
    for platform in PLATFORMS:
        folder = platform + "/"
        platforms.append({
            "platform": platform,
            "organizer_package": reference(folder + "organizer" + SUFFIXES[platform][0]),
            "installed_identity": None,
            "transfer": {
                "origin": "operator-capture", "direction": "organizer-to-notes", "transport": "wifi",
                "session_sha256": None, "sender_id": None, "receiver_id": None, "media_type": "images",
                **{name: reference(folder + name + ".json", message=True) for name in ("offer", "acceptance", "saved")},
                "files": [{"file_id": None, "original": reference(folder + "original.bin"),
                           "readback": reference(folder + "readback.bin")}],
                "source_end": None,
            },
        })
    return {"schema": SCHEMA, "notes_apk_sha256": None, "notes_source_sha256": None, "platforms": platforms}


def write_report(path, report):
    """Never overwrite a captured input or a previous report."""
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--template", action="store_true", help="Print an incomplete private evidence skeleton; no checks")
    selection.add_argument("--evidence", type=Path)
    parser.add_argument("--notes-directory", type=Path, help="Existing canonical APK/provenance/source-archive directory")
    parser.add_argument("--certificate-sha256", help="Externally known production certificate SHA-256")
    parser.add_argument("--aapt")
    parser.add_argument("--apksigner")
    parser.add_argument("--report", type=Path, help="Create a NEW private report, never overwrite a file")
    args = parser.parse_args(argv)
    if args.template:
        if any((args.notes_directory, args.certificate_sha256, args.aapt, args.apksigner, args.report)):
            parser.error("--template accepts no package/check/report options")
        print(json.dumps(template(), ensure_ascii=False, indent=2))
        return 0
    if args.notes_directory is None or args.certificate_sha256 is None:
        parser.error("--notes-directory and external --certificate-sha256 are required")
    try:
        from notes_webcam_package_artifacts import verify_notes
        notes = verify_notes(ROOT, args.notes_directory, args.certificate_sha256, args.aapt, args.apksigner)
        report = verify_bundle(args.evidence, notes)
        result = 3
    except (ValueError, OSError, KeyError, TypeError, RuntimeError) as error:
        report = {"schema": "magnolie-notes-webcam-package-report-994-v1", "issue": 994,
                  "offline_checks": "failed", "native_webcam_package_acceptance": "blocked", "error": str(error)}
        result = 1
    if args.report:
        try:
            write_report(args.report, report)
        except OSError as error:
            print(f"Cannot create a new report: {error}", file=sys.stderr)
            return 1
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    return result


if __name__ == "__main__":
    raise SystemExit(main())
