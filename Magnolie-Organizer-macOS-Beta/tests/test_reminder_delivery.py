"""Synthetic evidence-classification tests; these never prove macOS delivery."""
import copy
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import check_reminder_delivery as check
import prepare_reminder_delivery as prepare


def encoded(value):
    return (json.dumps(value, sort_keys=True) + "\n").encode()


def png(color):
    def chunk(name, body):
        return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00" + bytes(color))) + chunk(b"IEND", b""))


class EvidenceFixture:
    """Explicitly artificial data used to reject false classifications."""
    def __init__(self, root):
        self.root = root
        self.first = 1_800_000_000
        run = "ab" * 16
        fixture, cases = prepare.make_fixture(run, self.first)
        self.ids = {"utc-task": "00000000-0000-0000-0000-000000000001",
                    "recurring-event": "00000000-0000-0000-0000-000000000002"}
        source_hash = "ef" * 32
        source = {"format": 2, "sourcePolicy": "current-checkout", "portCommit": "cd" * 20,
                  "desktopCommit": "cd" * 20,
                  "sourceFiles": {name: {"sha256": source_hash} for name in prepare.PROBE_SOURCES}}
        build = {"sourceInputs": {name: source_hash for name in prepare.PROBE_SOURCES}}
        self.manifest = {
            "schema": 1, "runID": run, "bundleID": check.BUNDLE_ID,
            "fixtureSHA256": check.digest(fixture), "executableSHA256": "34" * 32,
            "sourceCommit": "cd" * 20, "createdAt": self.first - 240,
            "firstDueAt": self.first, "secondDueAt": self.first + 60,
            "observeUntil": self.first + 150, "cases": cases,
            "sourceProofSHA256": check.digest(encoded(source)),
            "appBuildRecordSHA256": check.digest(encoded(build)),
            "sourceBinding": "supplied-build-record-and-source-inventory",
        }
        (root / "reminders.ics").write_bytes(fixture)
        (root / "source-proof.json").write_bytes(encoded(source))
        (root / "app-build.json").write_bytes(encoded(build))
        self.events = []
        self.add("start", -230, pid=12345, bundleID=check.BUNDLE_ID, sourceCommit=self.manifest["sourceCommit"],
                 executableSHA256=self.manifest["executableSHA256"], platform="macOS", architecture="arm64",
                 osVersion="Synthetic test fixture, not a macOS run")
        self.add("settings", -225, **self.settings())
        self.add("consent-requested", -215)
        self.add("consent-result", -214, granted=True)
        self.add("settings", -213, **self.settings())
        self.add("fixture-selected", -200, format="ics", fixtureSHA256=self.manifest["fixtureSHA256"])
        self.saved = self.state()
        self.add("fixture-saved", -190, **self.saved)
        self.add("fixture-state", -189, **self.saved)
        self.add("import-committed", -188)
        for offset in range(-15, 151, 5):
            self.add("heartbeat", offset, unlocked=True, consent=True, active=True)
        for index, identifier in enumerate(check.POSITIVE_IDS):
            offset = index * 60
            native = {"caseID": identifier, "requestID": self.ids[identifier]}
            self.add("bridge-received", offset + .1, caseID=identifier, mode="both", unlocked=True, consent=True)
            self.add("submitted", offset + .2, **native, mode="both")
            self.add("accepted", offset + .3, **native)
            self.add("will-present", offset + .4, **native, notificationTime=self.first + offset + .35)
        self.add("settings", 150.1, **self.settings())
        self.add("pending", 150.2, requestIDs=[])
        self.add("cleanup", 150.3, requestIDs=list(self.ids.values()))
        self.add("finished", 150.4, finalSnapshotsComplete=True, nativeEnd=self.first + 150.4)
        self.observation = {"schema": 1, "runID": run,
                            "executableSHA256": self.manifest["executableSHA256"],
                            "observer": "SYNTHETIC UNIT TEST; no real visual observation",
                            "confidentialBannerObserved": False, "observations": []}
        for index, identifier in enumerate(check.POSITIVE_IDS):
            data = png((index, 0, 255))
            filename = identifier + ".png"
            (root / filename).write_bytes(data)
            self.observation["observations"].append({
                "caseID": identifier, "requestID": self.ids[identifier], "bannerVisible": True,
                "soundAudible": True, "observedAt": self.first + index * 60 + 1,
                "screenshot": {"file": filename, "sha256": check.digest(data)},
            })

    def add(self, event, offset, **fields):
        self.events.append({"schema": 1, "runID": self.manifest["runID"], "event": event,
                            "time": self.first + offset, **fields})

    def settings(self):
        return {"reason": "synthetic", "authorizationStatus": 2, "alertSetting": 2,
                "soundSetting": 2, "notificationCenterSetting": 2, "alertStyle": 1}

    def state(self):
        records = []
        for case in self.manifest["cases"]:
            identifier = case["id"]
            task = identifier != "recurring-event"
            raw = ["TRIGGER;VALUE=DATE-TIME:" + check.stamp(case["dueAt"])]
            raw.append(("DUE:" if task else "DTSTART:") + check.stamp(case["dueAt"]))
            if task:
                raw.append("CLASS:" + ("CONFIDENTIAL" if identifier == "confidential-control" else "PUBLIC"))
            else:
                raw.append("RRULE:FREQ=DAILY;COUNT=2")
            record = {"caseID": identifier, "section": "aufgaben" if task else "termine",
                      "uid": case["uid"], "uidMatch": True, "seriesUIDMatch": not task,
                      "titleMatch": True, "icsRoundtrip": raw,
                      "confidential": identifier == "confidential-control"}
            if task:
                record.update({"done": False, "remind": identifier == "utc-task"})
            records.append(record)
        return {"records": records, "remindersEnabled": True, "includeConfidential": False,
                "leadMinutes": 0, "displayTimeZone": "UTC"}

    def write(self, *, observed=True):
        self.events.sort(key=lambda event: event["time"])
        for seq, event in enumerate(self.events, 1):
            event["seq"] = seq
        (self.root / "manifest.json").write_bytes(encoded(self.manifest))
        (self.root / "events.jsonl").write_bytes(b"".join(encoded(event) for event in self.events))
        observation = self.root / "observation.json"
        if observed:
            observation.write_bytes(encoded(self.observation))
        elif observation.exists():
            observation.unlink()

    def result(self, **kwargs):
        self.write(**kwargs)
        return check.assess(self.root)


class ReminderDeliveryEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.fixture = EvidenceFixture(self.root)

    def assertStatus(self, expected, **kwargs):
        result = self.fixture.result(**kwargs)
        self.assertEqual(result["status"], expected, result)
        self.assertFalse(result["releaseAcceptance"])
        return result

    def test_complete_scoped_evidence_is_explicit_about_operator_and_native_limits(self):
        result = self.assertStatus("SCOPED_PASS")
        self.assertEqual(result["exitCode"], 0)
        self.assertTrue(result["nativeOSReceipt"])
        self.assertEqual(result["visualEvidence"], "operator-attested-with-bound-files")
        self.assertEqual(result["audioEvidence"], "operator-attested")
        self.assertIn("not a cryptographically authenticated", " ".join(result["limits"]))

    def test_add_only_is_never_native_delivery(self):
        self.fixture.events = [event for event in self.fixture.events if event["event"] != "will-present"]
        result = self.assertStatus("NOT_PROVEN")
        self.assertFalse(result["nativeOSReceipt"])

    def test_native_receipt_without_visual_observation_remains_incomplete(self):
        result = self.assertStatus("NOT_PROVEN", observed=False)
        self.assertTrue(result["nativeOSReceipt"])
        self.assertEqual(result["visualEvidence"], "not-proven")

    def test_no_notification_center_entry_is_required_for_foreground_banner(self):
        self.assertFalse(any(event["event"] == "delivered" for event in self.fixture.events))
        self.assertStatus("SCOPED_PASS")

    def test_delayed_notification_center_snapshot_can_confirm_original_delivery(self):
        self.fixture.add("delivered", 140, caseID="utc-task", requestID=self.fixture.ids["utc-task"],
                         notificationTime=self.fixture.first + .35)
        self.assertStatus("SCOPED_PASS")

    def test_will_present_may_precede_add_completion(self):
        for event in self.fixture.events:
            if event["event"] == "accepted":
                event["time"] += .5
        self.assertStatus("SCOPED_PASS")

    def test_changed_callback_identity_fails(self):
        next(event for event in self.fixture.events if event["event"] == "will-present")["requestID"] = "00000000-0000-0000-0000-000000000099"
        self.assertStatus("FAIL")

    def test_duplicate_positive_notification_fails(self):
        event = copy.deepcopy(next(event for event in self.fixture.events if event["event"] == "bridge-received"))
        event["time"] += 1
        self.fixture.events.append(event)
        self.assertStatus("FAIL")

    def test_confidential_bridge_invocation_fails_even_without_os_submission(self):
        self.fixture.add("bridge-received", .2, caseID="confidential-control", mode="both", unlocked=True, consent=True)
        self.assertStatus("FAIL")

    def test_removed_confidential_fixture_after_first_alarm_cannot_pass(self):
        state = copy.deepcopy(self.fixture.saved)
        state["records"].pop()
        self.fixture.add("fixture-saved", 10, **state)
        self.assertStatus("FAIL")

    def test_enabling_confidential_disclosure_during_window_fails(self):
        state = copy.deepcopy(self.fixture.saved)
        state["includeConfidential"] = True
        self.fixture.add("fixture-state", 10, **state)
        self.assertStatus("FAIL")

    def test_missing_confidential_fixture_before_due_is_invalid(self):
        for event in self.fixture.events:
            if event["event"] in ("fixture-state", "fixture-saved"):
                event["records"] = event["records"][:2]
        self.assertStatus("FAIL")

    def test_settings_may_be_saved_after_the_regular_import_before_the_alarm(self):
        for event in self.fixture.events:
            if event["event"] in ("fixture-state", "fixture-saved"):
                event["remindersEnabled"] = False
                event["leadMinutes"] = 15
        self.fixture.add("fixture-saved", -90, **self.fixture.state())
        self.assertStatus("SCOPED_PASS")

    def test_late_import_does_not_prove_non_early_delivery(self):
        next(event for event in self.fixture.events if event["event"] == "import-committed")["time"] = self.fixture.first + 1
        self.assertStatus("FAIL")

    def test_os_permission_denied_is_an_unsuitable_environment(self):
        for event in self.fixture.events:
            if event["event"] == "settings":
                event["authorizationStatus"] = 1
                event["alertSetting"] = 1
        self.assertStatus("NOT_PROVEN")

    def test_live_os_permission_revocation_is_not_a_pass(self):
        settings = self.fixture.settings()
        settings["authorizationStatus"] = 1
        self.fixture.add("settings", 20, **settings)
        self.assertStatus("NOT_PROVEN")

    def test_os_sound_setting_and_observation_are_independently_required(self):
        for event in self.fixture.events:
            if event["event"] == "settings":
                event["soundSetting"] = 1
        result = self.assertStatus("NOT_PROVEN")
        self.assertEqual(result["visualEvidence"], "operator-attested-with-bound-files")

    def test_missing_sound_does_not_gain_pass_from_visible_banner(self):
        self.fixture.observation["observations"][0]["soundAudible"] = False
        result = self.assertStatus("NOT_PROVEN")
        self.assertEqual(result["audioEvidence"], "not-observed")

    def test_observer_saw_confidential_banner_fails(self):
        self.fixture.observation["confidentialBannerObserved"] = True
        self.assertStatus("FAIL")

    def test_heartbeat_gap_blocks_negative_control_claim(self):
        self.fixture.events = [event for event in self.fixture.events
                               if not (event["event"] == "heartbeat" and self.fixture.first + 15 < event["time"] < self.fixture.first + 40)]
        result = self.assertStatus("NOT_PROVEN")
        self.assertEqual(result["confidentialControl"], "not-proven")

    def test_background_or_locked_book_is_outside_foreground_scope(self):
        for field in ("active", "unlocked", "consent"):
            with self.subTest(field=field):
                event = next(event for event in self.fixture.events if event["event"] == "heartbeat" and event["time"] > self.fixture.first)
                event[field] = False
                self.assertStatus("NOT_PROVEN")
                event[field] = True

    def test_missing_finished_event_cannot_pass(self):
        self.fixture.events = [event for event in self.fixture.events if event["event"] != "finished"]
        self.assertStatus("NOT_PROVEN")

    def test_final_sync_failure_after_finished_cannot_pass(self):
        self.fixture.add("trace-error", 150.5, reason="final-sync")
        self.assertStatus("FAIL")

    def test_known_native_diagnostic_failures_all_block_pass(self):
        for name in ("unexpected-import", "invalid-saved-state", "unexpected-notification", "observation-timeout"):
            with self.subTest(name=name):
                self.fixture.add(name, 100)
                self.assertStatus("FAIL")
                self.fixture.events = [event for event in self.fixture.events if event["event"] != name]

    def test_stale_source_or_executable_is_rejected(self):
        event = next(event for event in self.fixture.events if event["event"] == "start")
        for key in ("sourceCommit", "executableSHA256", "bundleID"):
            with self.subTest(key=key):
                previous = event[key]
                event[key] = "0" * len(previous)
                self.assertStatus("FAIL")
                event[key] = previous

    def test_build_record_changed_after_preparation_fails(self):
        (self.root / "app-build.json").write_bytes(b"{}\n")
        self.assertStatus("FAIL")

    def test_build_record_with_matching_hash_but_different_source_fails(self):
        build = json.loads((self.root / "app-build.json").read_bytes())
        build["sourceInputs"][prepare.PROBE_SOURCES[0]] = "67" * 32
        data = encoded(build)
        (self.root / "app-build.json").write_bytes(data)
        self.fixture.manifest["appBuildRecordSHA256"] = check.digest(data)
        self.assertStatus("FAIL")

    def test_other_run_and_reused_start_are_rejected(self):
        event = self.fixture.events[0]
        event["runID"] = "99" * 16
        self.assertStatus("FAIL")
        event["runID"] = self.fixture.manifest["runID"]
        self.fixture.events.append(copy.deepcopy(event))
        self.assertStatus("FAIL")

    def test_early_native_delivery_fails(self):
        next(event for event in self.fixture.events if event["event"] == "will-present")["notificationTime"] = self.fixture.first - .1
        self.assertStatus("FAIL")

    def test_unrelated_cleanup_request_fails(self):
        next(event for event in self.fixture.events if event["event"] == "cleanup")["requestIDs"].append("00000000-0000-0000-0000-000000000099")
        self.assertStatus("FAIL")

    def test_missing_cleanup_is_incomplete(self):
        self.fixture.events = [event for event in self.fixture.events if event["event"] != "cleanup"]
        self.assertStatus("NOT_PROVEN")

    def test_screenshot_bytes_and_request_ids_are_bound(self):
        item = self.fixture.observation["observations"][0]
        item["screenshot"]["sha256"] = "00" * 32
        self.assertStatus("FAIL")
        item["screenshot"]["sha256"] = check.digest((self.root / item["screenshot"]["file"]).read_bytes())
        item["requestID"] = self.fixture.ids["recurring-event"]
        self.assertStatus("FAIL")

    def test_one_screenshot_cannot_establish_both_separate_deliveries(self):
        observations = self.fixture.observation["observations"]
        observations[1]["screenshot"] = copy.deepcopy(observations[0]["screenshot"])
        self.assertStatus("FAIL")

    def test_non_png_is_not_accepted_as_screen_evidence(self):
        item = self.fixture.observation["observations"][0]["screenshot"]
        data = b"synthetic metadata, not an image"
        (self.root / item["file"]).write_bytes(data)
        item["sha256"] = check.digest(data)
        self.assertStatus("FAIL")

    def test_symlinked_screen_evidence_and_parent_escape_are_refused(self):
        screenshot = self.fixture.observation["observations"][0]["screenshot"]
        screenshot["file"] = "../outside.png"
        self.assertStatus("FAIL")
        screenshot["file"] = "linked.png"
        (self.root / "linked.png").symlink_to(self.root / "utc-task.png")
        self.assertStatus("FAIL")

    def test_json_duplicate_keys_nonfinite_and_boolean_numbers_are_rejected(self):
        self.fixture.write()
        manifest_path = self.root / "manifest.json"
        original = manifest_path.read_bytes()
        for raw in (original.replace(b'"schema": 1', b'"schema": 1, "schema": 1'),
                    original.replace(b'"schema": 1', b'"schema": true'),
                    original.replace(b'"createdAt": 1799999760', b'"createdAt": NaN')):
            with self.subTest(raw=raw[:50]):
                manifest_path.write_bytes(raw)
                self.assertEqual(check.assess(self.root)["status"], "FAIL")

    def test_truncated_and_reordered_trace_cannot_pass(self):
        self.fixture.write()
        trace = self.root / "events.jsonl"
        original = trace.read_bytes()
        trace.write_bytes(original[:-1])
        self.assertEqual(check.assess(self.root)["status"], "FAIL")
        lines = original.splitlines(keepends=True)
        lines[10], lines[11] = lines[11], lines[10]
        trace.write_bytes(b"".join(lines))
        self.assertEqual(check.assess(self.root)["status"], "FAIL")


if __name__ == "__main__":
    unittest.main()
