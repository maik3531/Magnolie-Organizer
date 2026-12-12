"""Synthetic owner regressions. No installed/native application is executed."""

import copy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import windows_note_import_package_check as gate


class OwnerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="note-import-917-owner-host-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.output = self.root / "fresh-results"
        self.exe = self.root / "installed" / "Magnolie Organizer.exe"
        self.exe.parent.mkdir()
        (self.exe.parent / "web").mkdir()
        payload = {"Magnolie Organizer.exe": b"synthetic launcher",
                   "Magnolie Organizer.dll": b"synthetic assembly",
                   "web/anwendung.js": b"synthetic web"}
        for name, data in payload.items():
            (self.exe.parent / name).write_bytes(data)
        self.identity = {
            "executablePath": str(self.exe),
            "payloadFiles": {name: gate.sha256(data) for name, data in payload.items()},
            "executableSha256": gate.sha256(payload["Magnolie Organizer.exe"]),
            "assemblySha256": gate.sha256(payload["Magnolie Organizer.dll"]),
            "webSha256": gate.sha256(payload["web/anwendung.js"]),
            "nativeCheckCapability": gate.CAPABILITY,
        }
        self.calls = []
        self.mutate = lambda report, request: None

    def child(self, executable, request_path, log_path, timeout_seconds):
        self.assertEqual(self.exe, executable)
        self.assertEqual(110, timeout_seconds)
        request = json.loads(request_path.read_text())
        case_id, phase, run_id = request["caseId"], request["phase"], request["runId"]
        self.calls.append((case_id, phase))
        case_root = request_path.parent
        profile = case_root / "profile"
        importing = phase == "import"
        before = []
        if importing:
            profile.mkdir()
            notes = [{"id": "new-left", "titel": "A|B", "text": "C"},
                     {"id": "new-right", "titel": "A", "text": "B|C"}]
            if case_id.startswith("existing-"):
                index = 0 if case_id == "existing-left" else 1
                notes[index]["id"] = f"note-import-917-{run_id}-{case_id}"
                before = [copy.deepcopy(notes[index])]
            data = (json.dumps({"notizen": notes}) + "\n").encode()
            (profile / "daten.json").write_bytes(data)
            (case_root / "import-ack-book.json").write_bytes(data)
        else:
            data = (profile / "daten.json").read_bytes()
            notes = json.loads(data)["notizen"]
            before = copy.deepcopy(notes)
        digest = gate.sha256(data)
        start = datetime(2026, 12, 12, 20, 0, tzinfo=timezone.utc) + timedelta(seconds=10 * len(self.calls))
        pid = 3100 + len(self.calls)
        report = {
            "schema": gate.PHASE_SCHEMA, "capability": gate.CAPABILITY,
            "runId": run_id, "caseId": case_id, "phase": phase, "status": "PASS",
            "processId": pid, "processStartUtc": start.isoformat(),
            "startedUtc": (start + timedelta(milliseconds=10)).isoformat(),
            "finishedUtc": (start + timedelta(seconds=1)).isoformat(),
            "executablePath": str(self.exe),
            "executableSha256": self.identity["executableSha256"],
            "assemblySha256": self.identity["assemblySha256"],
            "webSha256": self.identity["webSha256"], "profileRoot": str(profile),
            "beforeNotes": before, "notes": notes,
            "importedRows": gate.fixture_rows(case_id) if importing else [],
            "nativePickerSeen": importing, "nativePickerCount": 1 if importing else 0,
            "nativeImportObserved": importing, "nativeImportCommandCount": 1 if importing else 0,
            "fixtureSha256": gate.sha256(gate.fixture_bytes(case_id)),
            "beendenBereitObserved": True, "normalCloseRequested": True, "normalCloseCompleted": True,
            "dataSha256": digest,
            "save": {"id": 17, "ok": True, "committed": True, "repairPending": False,
                     "standSha256": digest, "requestSha256": digest, "dataSha256": digest,
                     "observedAfterImport": True} if importing else None,
        }
        self.mutate(report, request)
        (case_root / f"{phase}.json").write_text(json.dumps(report), encoding="utf-8")
        return {"processId": pid, "processStartUtc": start.isoformat(), "startedUtc": start.isoformat(),
                "finishedUtc": (start + timedelta(seconds=2)).isoformat(), "exitCode": 0,
                "timedOut": False, "processTreeContainment": "windows-job-kill-on-close"}

    def run_owner(self, *, child=None, identity_error=None, windows=True):
        with patch.object(gate, "native_windows", return_value=windows), \
             patch.object(gate, "verify_package", return_value=self.identity, side_effect=identity_error) as identity, \
             patch.object(gate, "run_child", side_effect=child or self.child) as launch:
            result, code = gate.run_package(self.root / "candidate.json", "a" * 64, self.exe, self.output, 90)
        saved = json.loads((self.output / "result.json").read_text())
        self.assertEqual(result, saved)
        return result, code, identity, launch

    def test_owner_requires_all_eight_valid_collected_phases(self):
        result, code, identity, launch = self.run_owner()
        self.assertEqual(0, code)
        self.assertEqual("PASS", result["status"])
        self.assertEqual([(case, phase) for case in gate.CASE_IDS for phase in ("import", "reopen")], self.calls)
        self.assertEqual(8, launch.call_count)
        self.assertEqual(2, identity.call_count)

    def test_non_windows_is_blocked_without_package_read_or_process_start(self):
        result, code, identity, launch = self.run_owner(windows=False)
        self.assertEqual(2, code)
        self.assertEqual("BLOCKED", result["status"])
        self.assertEqual("not-run", result["nativeAcceptance"])
        identity.assert_not_called()
        launch.assert_not_called()

    def test_old_or_unbound_package_cannot_launch(self):
        result, code, _, launch = self.run_owner(identity_error=gate.PackageIdentityError("capability missing"))
        self.assertEqual(1, code)
        self.assertEqual("FAIL", result["status"])
        launch.assert_not_called()

    def test_exit_zero_without_native_report_is_failure(self):
        result, code, _, _ = self.run_owner(child=lambda *args: {"exitCode": 0})
        self.assertEqual(1, code)
        self.assertIn("did not produce", result["error"])

    def test_valid_json_cannot_replace_actual_creation_identity(self):
        self.mutate = lambda report, request: report.update(processStartUtc="2026-12-12T19:00:00Z")
        result, code, _, launch = self.run_owner()
        self.assertEqual(1, code)
        self.assertIn("creation identity", result["error"])
        self.assertEqual(1, launch.call_count)

    def test_ack_snapshot_must_match_the_actual_reported_bytes(self):
        def corrupt(report, request):
            target = Path(request["runRoot"]) / "cases" / request["caseId"] / "import-ack-book.json"
            target.write_bytes(b'{"notizen":[]}')
        self.mutate = corrupt
        result, code, _, _ = self.run_owner()
        self.assertEqual(1, code)
        self.assertIn("Book bytes differ", result["error"])

    def test_installed_payload_change_during_child_is_failure(self):
        self.mutate = lambda report, request: self.exe.write_bytes(b"changed payload")
        result, code, _, _ = self.run_owner()
        self.assertEqual(1, code)
        self.assertIn("Installed payload changed", result["error"])

    def test_process_timeout_keeps_pid_and_never_uses_an_old_report(self):
        def timeout(*args):
            raise gate.PackageProcessError("deadline", timed_out=True, process_id=4411)
        result, code, _, _ = self.run_owner(child=timeout)
        self.assertEqual(1, code)
        self.assertEqual({"processId": 4411, "timedOut": True}, result["processFailure"])
        self.assertEqual("FAIL", result["status"])

    def test_existing_output_is_not_overwritten(self):
        self.output.mkdir()
        sentinel = self.output / "run.json"
        sentinel.write_bytes(b"existing run")
        with self.assertRaises(gate.GateError):
            gate.run_package(self.root / "candidate.json", "a" * 64, self.exe, self.output, 90)
        self.assertEqual(b"existing run", sentinel.read_bytes())

    def test_evidence_inside_installed_payload_is_refused(self):
        with self.assertRaises(gate.GateError):
            gate.run_package(self.root / "candidate.json", "a" * 64, self.exe, self.exe.parent / "results", 90)
        self.assertFalse((self.exe.parent / "results").exists())


if __name__ == "__main__":
    unittest.main()
