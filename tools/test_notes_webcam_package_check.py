"""Synthetic negative tests of #994's offline checker, never native evidence."""

import copy
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from unittest.mock import patch

import notes_webcam_package_check as gate
from magnolie_file_offer import create_offer
from magnolie_file_sources import create_command, RUN_RESULT
from magnolie_file_transfer import FileManifest, ManifestFile

NOW = 1_700_000_000_000  # Archived captures must not be checked against today's TTL.
NOTES = {"apk_sha256": "a" * 64, "source_sha256": "b" * 64}
RUN = "77777777-7777-4777-8777-777777777777"
VERSION = "c" * 64


class PackageCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.document = {"schema": gate.SCHEMA, "notes_apk_sha256": NOTES["apk_sha256"],
                         "notes_source_sha256": NOTES["source_sha256"], "platforms": []}
        for index, platform in enumerate(gate.PLATFORMS, 1):
            self.document["platforms"].append(self.platform(platform, index))

    def ref(self, name, data, at=None):
        data = data if type(data) is bytes else json.dumps(data, sort_keys=True).encode("utf-8")
        path = self.base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        result = {"file": name, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
        if at is not None:
            result["captured_ms"] = at
        return result

    def wire(self, kind, body, at, number):
        return {"type": "message", "v": 1,
                "message_id": f"{number:08x}-1111-4111-8111-111111111111",
                "kind": kind, "created_ms": at, "expires_ms": at + 60_000, "body": body}

    def platform(self, platform, index):
        prefix = platform + "/"
        data = b"Synthetic original bytes, not a device capture\x00\xff" * 70
        members, manifest_members = [], []
        for member_index in (1, 2):
            payload = data + bytes([member_index])
            digest = hashlib.sha256(payload).hexdigest()
            identity = f"{index * 10 + member_index:032x}"
            manifest_members.append(ManifestFile(identity, f"Camera/{member_index}.jpg", len(payload), digest))
            members.append({"file_id": identity,
                            "original": self.ref(prefix + f"original-{member_index}.bin", payload),
                            "readback": self.ref(prefix + f"readback-{member_index}.bin", payload)})
        manifest = FileManifest(f"{index:032x}", f"{index + 100:032x}", "phone_fixture_0001", "desktop_fixture_01",
                                tuple(manifest_members), sum(item.size for item in manifest_members))
        offer = create_offer(manifest, now=NOW, message_id=f"{index:08x}-0000-4000-8000-000000000000")
        common = {"format": 1, "transfer_id": manifest.transfer_id, "manifest_sha256": manifest.fingerprint,
                  "acceptance_sha256": "d" * 64, "permission_epoch": "e" * 64, "destination_token": "f" * 64}
        accepted = self.wire("file_transfer.accept", dict(common, offer_id=offer["message_id"]), NOW + 10, 20)
        saved = self.wire("file_transfer.saved", dict(common, receipts=[
            {"file_id": member.id, "size": member.size, "sha256": member.sha256, "receipt_sha256": "9" * 64}
            for member in manifest_members]), NOW + 30, 30)
        offer_request = create_command("offer_run", expected_version=VERSION, run_id=RUN, now=NOW + 1)
        offered = self.wire(RUN_RESULT, {"format": 1, "request_id": offer_request["message_id"],
                            "operation": "offer_run", "version": VERSION, "run_id": RUN,
                            "state": "snapshot_ready", "source_io_ended": True,
                            "offer_id": offer["message_id"], "manifest_sha256": manifest.fingerprint}, NOW + 2, 40)
        end_request = create_command("end_run", expected_version=VERSION, run_id=RUN, now=NOW + 40)
        ended = self.wire(RUN_RESULT, {"format": 1, "request_id": end_request["message_id"],
                          "operation": "end_run", "version": VERSION, "run_id": RUN,
                          "state": "canceled_held", "source_io_ended": True, "run_ended": True}, NOW + 45, 50)
        return {"platform": platform,
                "organizer_package": self.ref(prefix + "organizer" + gate.SUFFIXES[platform][0],
                                              ("Synthetic package " + platform).encode()),
                "installed_identity": None,
                "transfer": {"origin": "synthetic-fixture", "direction": "notes-to-organizer", "transport": "wifi",
                             "session_sha256": hashlib.sha256(platform.encode()).hexdigest(),
                             "sender_id": manifest.sender_id, "receiver_id": manifest.receiver_id,
                             "media_type": "images", "offer": self.ref(prefix + "offer.json", offer, NOW),
                             "acceptance": self.ref(prefix + "acceptance.json", accepted, NOW + 10),
                             "saved": self.ref(prefix + "saved.json", saved, NOW + 30), "files": members,
                             "source_end": {name: self.ref(prefix + name + ".json", value, at) for name, value, at in (
                                 ("offer_request", offer_request, NOW + 1), ("offer_result", offered, NOW + 2),
                                 ("end_request", end_request, NOW + 40), ("end_result", ended, NOW + 45))}}}

    def check(self, document=None):
        reference = self.ref("evidence.json", self.document if document is None else document)
        return gate.verify_bundle(self.base / reference["file"], NOTES)

    def transfer(self):
        return self.document["platforms"][0]["transfer"]

    def change_message(self, reference, mutation):
        message = json.loads((self.base / reference["file"]).read_bytes())
        mutation(message)
        reference.update(self.ref(reference["file"], message, reference["captured_ms"]))

    def test_valid_historical_receipts_are_consistent_but_never_native_pass(self):
        result = self.check()
        self.assertEqual("consistent", result["offline_checks"])
        self.assertTrue(result["synthetic_evidence"])
        self.assertEqual("blocked", result["native_webcam_package_acceptance"])
        for value in result["platforms"].values():
            self.assertEqual(2, value["transfer"]["original_files"])
            self.assertEqual("consistent_historical_wire_metadata", value["transfer"]["source_end_wire_consistency"])
            self.assertEqual(list(gate.NATIVE_GAPS), value["missing_native_checks"])

    def test_operator_claim_and_installed_text_cannot_supply_native_authenticity(self):
        for record in self.document["platforms"]:
            record["transfer"]["origin"] = "operator-capture"
            record["installed_identity"] = self.ref(record["platform"] + "/installed.txt", b"claimed native=true")
        result = self.check()
        self.assertFalse(result["synthetic_evidence"])
        self.assertEqual("blocked", result["native_webcam_package_acceptance"])
        self.assertEqual("blocked", result["platforms"]["linux"]["native_webcam_package_acceptance"])

    def test_unknown_pass_field_is_rejected(self):
        self.document["native_passed"] = True
        with self.assertRaisesRegex(ValueError, "unexpected fields"):
            self.check()

    def test_every_platform_is_required_once(self):
        original = copy.deepcopy(self.document)
        self.document["platforms"].pop()
        with self.assertRaisesRegex(ValueError, "Separate Linux"):
            self.check()
        self.document = original
        self.document["platforms"][2]["platform"] = "windows-direct"
        with self.assertRaisesRegex(ValueError, "duplicate package platform"):
            self.check()

    def test_other_apk_or_source_cannot_reuse_receipts(self):
        for key in ("notes_apk_sha256", "notes_source_sha256"):
            with self.subTest(key=key):
                value = copy.deepcopy(self.document)
                value[key] = "1" * 64
                with self.assertRaisesRegex(ValueError, "another Notes"):
                    self.check(value)

    def test_store_requires_store_artifact(self):
        self.document["platforms"][2]["organizer_package"] = self.document["platforms"][1]["organizer_package"]
        with self.assertRaisesRegex(ValueError, "format does not match"):
            self.check()

    def test_same_bytes_renamed_for_other_platform_are_rejected(self):
        first = self.document["platforms"][0]["organizer_package"]
        self.document["platforms"][1]["organizer_package"] = self.ref("windows-direct/fake.exe", (self.base / first["file"]).read_bytes())
        with self.assertRaisesRegex(ValueError, "multiple platform"):
            self.check()

    def test_changed_package_is_rejected(self):
        reference = self.document["platforms"][0]["organizer_package"]
        (self.base / reference["file"]).write_bytes(b"new package")
        with self.assertRaisesRegex(ValueError, "recorded size/SHA-256"):
            self.check()

    def test_changed_actual_original_or_readback_is_rejected(self):
        for name in ("original", "readback"):
            with self.subTest(name=name):
                document = copy.deepcopy(self.document)
                reference = document["platforms"][0]["transfer"]["files"][0][name]
                reference.update(self.ref(f"linux/changed-{name}.bin", b"changed media"))
                with self.assertRaisesRegex(ValueError, "differ from the transfer manifest"):
                    self.check(document)

    def test_readback_cannot_point_to_original_or_hardlink(self):
        given = self.transfer()["files"][0]
        given["readback"] = dict(given["original"])
        with self.assertRaisesRegex(ValueError, "separate file"):
            self.check()
        os.link(self.base / given["original"]["file"], self.base / "linux/hardlink.bin")
        given["readback"]["file"] = "linux/hardlink.bin"
        with self.assertRaisesRegex(ValueError, "separate file"):
            self.check()

    def test_missing_and_duplicate_file_members_are_rejected(self):
        document = copy.deepcopy(self.document)
        self.transfer()["files"].pop()
        with self.assertRaisesRegex(ValueError, "All original files"):
            self.check()
        self.document = document
        self.transfer()["files"][1] = self.transfer()["files"][0]
        with self.assertRaisesRegex(ValueError, "Duplicate or invalid original"):
            self.check()

    def test_acceptance_must_be_for_original_offer(self):
        self.change_message(self.transfer()["acceptance"],
                            lambda m: m["body"].update(offer_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"))
        with self.assertRaisesRegex(ValueError, "another original offer"):
            self.check()

    def test_saved_must_bind_all_acceptance_fields(self):
        original = copy.deepcopy(self.document)
        saved_bytes = (self.base / self.transfer()["saved"]["file"]).read_bytes()
        for key in ("acceptance_sha256", "permission_epoch", "destination_token"):
            with self.subTest(key=key):
                self.document = copy.deepcopy(original)
                self.transfer()["saved"].update(self.ref("linux/saved.json", saved_bytes, NOW + 30))
                self.change_message(self.transfer()["saved"], lambda m: m["body"].update({key: "1" * 64}))
                with self.assertRaisesRegex(ValueError, "accepted destination/permission epoch"):
                    self.check()

    def test_saved_requires_every_original_receipt(self):
        self.change_message(self.transfer()["saved"], lambda m: m["body"]["receipts"].pop())
        with self.assertRaisesRegex(ValueError, "file_saved_invalid_confirmation"):
            self.check()

    def test_boolean_size_is_not_an_integer(self):
        self.transfer()["files"][0]["readback"]["bytes"] = True
        with self.assertRaisesRegex(ValueError, "Invalid file size"):
            self.check()

    def test_capture_time_must_be_inside_message_ttl(self):
        self.transfer()["saved"]["captured_ms"] = NOW + 100_000
        with self.assertRaisesRegex(ValueError, "validity interval"):
            self.check()

    def test_saved_before_acceptance_is_rejected(self):
        self.transfer()["acceptance"]["captured_ms"] = NOW + 31
        with self.assertRaisesRegex(ValueError, "sequence is invalid"):
            self.check()

    def test_source_end_requires_actual_end_state_and_matching_run(self):
        end = self.transfer()["source_end"]["end_result"]
        self.change_message(end, lambda m: m["body"].update(run_ended=False))
        with self.assertRaisesRegex(ValueError, "invalid_run_result"):
            self.check()

    def test_end_for_other_manifest_is_rejected(self):
        self.change_message(self.transfer()["source_end"]["offer_result"],
                            lambda m: m["body"].update(manifest_sha256="1" * 64))
        with self.assertRaisesRegex(ValueError, "another offer or manifest"):
            self.check()

    def test_source_response_must_arrive_before_its_request_expires(self):
        original = copy.deepcopy(self.document)
        for field in ("offer_request", "end_request"):
            with self.subTest(field=field):
                self.document = copy.deepcopy(original)
                request = self.transfer()["source_end"][field]
                old_bytes = (self.base / request["file"]).read_bytes()
                try:
                    self.change_message(request, lambda m: m.update(created_ms=NOW - 120_000, expires_ms=NOW - 60_000))
                    request["captured_ms"] = NOW - 120_000
                    with self.assertRaisesRegex(ValueError, "request expired"):
                        self.check()
                finally:
                    (self.base / request["file"]).write_bytes(old_bytes)

    def test_different_messages_cannot_reuse_one_message_id(self):
        offer = json.loads((self.base / self.transfer()["offer"]["file"]).read_bytes())
        self.change_message(self.transfer()["saved"], lambda m: m.update(message_id=offer["message_id"]))
        with self.assertRaisesRegex(ValueError, "message ids must be distinct"):
            self.check()

    def test_source_messages_cannot_reuse_transfer_message_ids(self):
        for transfer_name in ("offer", "acceptance", "saved"):
            for source_name in ("offer_request", "offer_result", "end_request", "end_result"):
                with self.subTest(transfer=transfer_name, source=source_name):
                    # Restore the complete byte-bound fixture for each independent collision.
                    self.document["platforms"][0] = self.platform("linux", 1)
                    transfer = self.transfer()
                    original = json.loads((self.base / transfer[transfer_name]["file"]).read_bytes())
                    duplicate_id = original["message_id"]
                    source = transfer["source_end"]
                    self.change_message(source[source_name], lambda m: m.update(message_id=duplicate_id))
                    # Preserve request/result correlation so only the ID collision is invalid.
                    if source_name.endswith("_request"):
                        result_name = source_name.replace("_request", "_result")
                        self.change_message(source[result_name],
                                            lambda m: m["body"].update(request_id=duplicate_id))
                    with self.assertRaisesRegex(ValueError, "message ids must be distinct"):
                        self.check()

    def test_end_for_other_run_is_rejected(self):
        self.change_message(self.transfer()["source_end"]["end_request"],
                            lambda m: m["body"].update(run_id="66666666-6666-4666-8666-666666666666"))
        with self.assertRaisesRegex(ValueError, "changed the original run"):
            self.check()

    def test_source_end_before_saved_is_rejected(self):
        end = self.transfer()["source_end"]["end_request"]
        self.change_message(end, lambda m: m.update(created_ms=NOW + 20, expires_ms=NOW + 60_020))
        end["captured_ms"] = NOW + 20
        with self.assertRaisesRegex(ValueError, "premature or out of sequence"):
            self.check()

    def test_notes_source_end_cannot_claim_pc_source_retirement(self):
        self.transfer()["direction"] = "organizer-to-notes"
        with self.assertRaisesRegex(ValueError, "not the Organizer-source"):
            self.check()

    def test_missing_native_end_stays_explicitly_missing(self):
        self.transfer()["direction"] = "organizer-to-notes"
        self.transfer()["source_end"] = None
        result = self.check()
        self.assertEqual("missing_native_capture", result["platforms"]["linux"]["transfer"]["source_end_wire_consistency"])
        self.assertEqual("blocked", result["native_webcam_package_acceptance"])

    def test_other_transport_and_reused_session_are_rejected(self):
        self.transfer()["transport"] = "bluetooth"
        with self.assertRaisesRegex(ValueError, "WLAN transfer"):
            self.check()
        self.transfer()["transport"] = "wifi"
        self.document["platforms"][1]["transfer"]["session_sha256"] = self.transfer()["session_sha256"]
        with self.assertRaisesRegex(ValueError, "own recorded session"):
            self.check()

    def test_duplicate_json_and_nonfinite_values_are_rejected(self):
        for raw in (b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":Infinity}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                gate.unique_json(raw)

    def test_path_escape_and_symlink_are_rejected(self):
        files = gate.EvidenceFiles(self.base)
        for name in ("../outside", "/etc/passwd", "linux/../evidence.json", "linux//offer.json", "linux\\offer.json"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                files.path(name)
        (self.base / "linux/link").symlink_to(self.base / "linux/offer.json")
        with self.assertRaisesRegex(ValueError, "Symlinked"):
            files.path("linux/link")

    def test_change_after_read_is_rejected(self):
        files = gate.EvidenceFiles(self.base)
        reference = self.transfer()["files"][0]["original"]
        path = files.reference(reference)
        path.write_bytes(b"replaced")
        with self.assertRaisesRegex(ValueError, "changed before"):
            files.unchanged()

    def test_zero_bytes_and_fifo_are_rejected_without_waiting(self):
        files = gate.EvidenceFiles(self.base)
        (self.base / "empty").touch()
        with self.assertRaisesRegex(ValueError, "empty"):
            files.read(self.base / "empty")
        os.mkfifo(self.base / "fifo")
        with self.assertRaisesRegex(ValueError, "regular evidence file"):
            files.read(self.base / "fifo")

    def test_template_has_no_fabricated_passing_data(self):
        template = gate.template()
        self.assertIsNone(template["notes_apk_sha256"])
        self.assertEqual(set(gate.PLATFORMS), {item["platform"] for item in template["platforms"]})
        with self.assertRaises(ValueError):
            self.check(template)

    def test_invalid_template_options_are_usage_error_without_traceback(self):
        with redirect_stderr(io.StringIO()) as output, self.assertRaises(SystemExit) as failure:
            gate.main(["--template", "--report", str(self.base / "report.json")])
        self.assertEqual(2, failure.exception.code)
        self.assertNotIn("Traceback", output.getvalue())
        self.assertFalse((self.base / "report.json").exists())

    def test_cli_never_returns_native_success_even_with_consistent_bundle(self):
        self.ref("evidence.json", self.document)
        with patch("notes_webcam_package_artifacts.verify_notes", return_value=NOTES), redirect_stdout(io.StringIO()) as output:
            result = gate.main(["--evidence", str(self.base / "evidence.json"), "--notes-directory", str(self.base),
                                "--certificate-sha256", "e" * 64])
        self.assertEqual(3, result)
        self.assertEqual("blocked", json.loads(output.getvalue())["native_webcam_package_acceptance"])

    def test_cli_cannot_overwrite_evidence_with_report(self):
        self.ref("evidence.json", self.document)
        path = self.base / "evidence.json"
        before = path.read_bytes()
        with patch("notes_webcam_package_artifacts.verify_notes", return_value=NOTES), redirect_stderr(io.StringIO()):
            result = gate.main(["--evidence", str(path), "--notes-directory", str(self.base),
                                "--certificate-sha256", "e" * 64, "--report", str(path)])
        self.assertEqual(1, result)
        self.assertEqual(before, path.read_bytes())


if __name__ == "__main__":
    unittest.main()
