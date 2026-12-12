"""Synthetic counterexamples for #917's package gate; never native evidence.

These tests exercise the evidence validator.  No Windows program is launched,
no CSV is imported by the application, and no package acceptance is inferred.
"""

import copy
import hashlib
from pathlib import Path
import tempfile
import unittest

import windows_note_import_package_check as gate


RUN_ID = "62724e24-7fbe-4c36-ab65-df7d8fba292b"
CASES = ("empty-forward", "empty-reverse", "existing-left", "existing-right")
LEFT = {"titel": "A|B", "text": "C"}
RIGHT = {"titel": "A", "text": "B|C"}
ROWS = {
    "empty-forward": [LEFT, RIGHT, LEFT],
    "empty-reverse": [RIGHT, LEFT, RIGHT],
    "existing-left": [RIGHT, LEFT, RIGHT],
    "existing-right": [LEFT, RIGHT, LEFT],
}
EXE_HASH = "1" * 64
ASSEMBLY_HASH = "2" * 64
WEB_HASH = "3" * 64
SAVED_HASH = "4" * 64
FINAL_HASH = "5" * 64


def expected_fixture(case_id):
    """Independent literal wire oracle, including line endings and encoding."""
    rows = {
        "empty-forward": b"Titel;Text\r\nA|B;C\r\nA;B|C\r\nA|B;C\r\n",
        "empty-reverse": b"Titel;Text\r\nA;B|C\r\nA|B;C\r\nA;B|C\r\n",
        "existing-left": b"Titel;Text\r\nA;B|C\r\nA|B;C\r\nA;B|C\r\n",
        "existing-right": b"Titel;Text\r\nA|B;C\r\nA;B|C\r\nA|B;C\r\n",
    }
    return rows[case_id]


def indexed_notes(notes):
    return {(note["titel"], note["text"]): note["id"] for note in notes}


class PhaseCheckTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="note-import-917-host-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "run"

    def request(self, case_id="empty-forward", phase="import"):
        return {
            "schema": "magnolie.note-import-package-check.request.v1",
            "runId": RUN_ID,
            "caseId": case_id,
            "phase": phase,
            "runRoot": str(self.root),
            "expectedExeSha256": EXE_HASH,
            "expectedAssemblySha256": ASSEMBLY_HASH,
            "expectedWebSha256": WEB_HASH,
            "timeoutSeconds": 90,
        }

    def phase(self, case_id="empty-forward", phase="import", previous_notes=None):
        """A coherent synthetic report, deliberately not an app execution."""
        baseline = f"note-import-917-{RUN_ID}-{case_id}"
        before = []
        notes = [dict(LEFT, id="fixture-left-id"), dict(RIGHT, id="fixture-right-id")]
        if case_id == "existing-left":
            notes[0]["id"] = baseline
            before = [copy.deepcopy(notes[0])]
        if case_id == "existing-right":
            notes[1]["id"] = baseline
            before = [copy.deepcopy(notes[1])]
        importing = phase == "import"
        if not importing:
            notes = copy.deepcopy(previous_notes if previous_notes is not None else notes)
            before = copy.deepcopy(notes)
        return {
            "schema": "magnolie.note-import-package-check.phase.v1",
            "capability": "magnolie.note-import-package-check.capability.v1",
            "runId": RUN_ID,
            "caseId": case_id,
            "phase": phase,
            "status": "PASS",
            "processId": 4101 if importing else 4102,
            "processStartUtc": "2026-12-12T20:01:00Z" if importing else "2026-12-12T20:02:00Z",
            "executablePath": str(self.root.parent / "installed" / "Magnolie Organizer.exe"),
            "executableSha256": EXE_HASH,
            "assemblySha256": ASSEMBLY_HASH,
            "webSha256": WEB_HASH,
            "profileRoot": str(self.root / "cases" / case_id / "profile"),
            "startedUtc": "2026-12-12T20:01:01Z" if importing else "2026-12-12T20:02:01Z",
            "finishedUtc": "2026-12-12T20:01:30Z" if importing else "2026-12-12T20:02:30Z",
            "beforeNotes": before,
            "notes": notes,
            "importedRows": copy.deepcopy(ROWS[case_id]) if importing else [],
            "nativePickerSeen": importing,
            "nativeImportObserved": importing,
            "nativePickerCount": 1 if importing else 0,
            "nativeImportCommandCount": 1 if importing else 0,
            "fixtureSha256": hashlib.sha256(expected_fixture(case_id)).hexdigest(),
            "beendenBereitObserved": True,
            "save": {
                "id": 17,
                "ok": True,
                "committed": True,
                "repairPending": False,
                "standSha256": SAVED_HASH,
                "dataSha256": SAVED_HASH,
                "requestSha256": SAVED_HASH,
                "observedAfterImport": True,
            } if importing else None,
            "normalCloseRequested": True,
            "normalCloseCompleted": True,
            # A normal closing save may have different bytes.  The import ACK
            # must match its own request and disk snapshot, not an unrelated
            # later final-book hash.
            "dataSha256": FINAL_HASH,
        }

    def validate(self, report=None, request=None, *, process_id=None,
                 exit_code=0, previous_notes=None):
        report = self.phase() if report is None else report
        request = self.request() if request is None else request
        if process_id is None:
            process_id = 4101 if request["phase"] == "import" else 4102
        return gate.validate_phase(report, request, process_id=process_id,
                                   exit_code=exit_code, previous_notes=previous_notes)

    def test_four_case_names_are_fixed(self):
        self.assertEqual(CASES, tuple(gate.CASE_IDS))

    def test_fixtures_preserve_both_field_boundaries_and_true_duplicate(self):
        for case_id in CASES:
            with self.subTest(case_id=case_id):
                self.assertEqual(expected_fixture(case_id), gate.fixture_bytes(case_id))

    def test_existing_note_id_is_bound_to_run_and_case(self):
        for case_id in ("existing-left", "existing-right"):
            with self.subTest(case_id=case_id):
                self.assertEqual(f"note-import-917-{RUN_ID}-{case_id}",
                                 gate.baseline_id(RUN_ID, case_id))

    def test_all_four_import_reports_pass_the_evidence_contract(self):
        for case_id in CASES:
            with self.subTest(case_id=case_id):
                report = self.phase(case_id)
                actual = self.validate(report, self.request(case_id))
                self.assertEqual(indexed_notes(report["notes"]), indexed_notes(actual))

    def test_all_four_reopen_reports_preserve_the_recorded_ids(self):
        for case_id in CASES:
            with self.subTest(case_id=case_id):
                previous = self.phase(case_id)["notes"]
                report = self.phase(case_id, "reopen", previous)
                actual = self.validate(report, self.request(case_id, "reopen"),
                                       previous_notes=previous)
                self.assertEqual(indexed_notes(previous), indexed_notes(actual))

    def test_boundary_collision_that_leaves_only_one_note_is_rejected(self):
        for case_id in CASES:
            with self.subTest(case_id=case_id):
                report = self.phase(case_id)
                report["notes"] = [report["notes"][0]]
                with self.assertRaises(gate.GateError):
                    self.validate(report, self.request(case_id))

    def test_accepting_the_true_duplicate_as_a_third_note_is_rejected(self):
        report = self.phase()
        report["notes"].append(dict(LEFT, id="unexpected-third-id"))
        with self.assertRaises(gate.GateError):
            self.validate(report)

    def test_count_two_does_not_hide_two_copies_of_the_same_pair(self):
        report = self.phase()
        report["notes"][1] = dict(LEFT, id="second-copy-id")
        with self.assertRaises(gate.GateError):
            self.validate(report)

    def test_joined_field_equality_does_not_replace_exact_title_and_text(self):
        report = self.phase()
        report["notes"][0]["titel"] = "A"
        report["notes"][0]["text"] = "B|C"
        with self.assertRaises(gate.GateError):
            self.validate(report)

    def test_note_identity_is_required_and_must_be_unique(self):
        for bad_id in (None, "", "  ", 1, True, "fixture-right-id"):
            with self.subTest(bad_id=bad_id):
                report = self.phase()
                report["notes"][0]["id"] = bad_id
                with self.assertRaises(gate.GateError):
                    self.validate(report)

    def test_existing_note_id_cannot_be_replaced_during_import(self):
        for case_id, index in (("existing-left", 0), ("existing-right", 1)):
            with self.subTest(case_id=case_id):
                report = self.phase(case_id)
                report["notes"][index]["id"] = "replacement-is-not-the-original-id"
                with self.assertRaises(gate.GateError):
                    self.validate(report, self.request(case_id))

    def test_existing_case_requires_the_expected_baseline_before_import(self):
        for case_id in ("existing-left", "existing-right"):
            for mutation in ("empty", "wrong-id", "wrong-pair", "extra-note"):
                with self.subTest(case_id=case_id, mutation=mutation):
                    report = self.phase(case_id)
                    if mutation == "empty":
                        report["beforeNotes"] = []
                    elif mutation == "wrong-id":
                        report["beforeNotes"][0]["id"] = "unrelated-old-id"
                    elif mutation == "wrong-pair":
                        report["beforeNotes"][0].update(RIGHT if case_id == "existing-left" else LEFT)
                    else:
                        report["beforeNotes"].append(dict(LEFT, id="unrelated-note"))
                    with self.assertRaises(gate.GateError):
                        self.validate(report, self.request(case_id))

    def test_empty_cases_reject_prepopulated_books(self):
        for case_id in ("empty-forward", "empty-reverse"):
            with self.subTest(case_id=case_id):
                report = self.phase(case_id)
                report["beforeNotes"] = [dict(LEFT, id="unexpected-existing-note")]
                with self.assertRaises(gate.GateError):
                    self.validate(report, self.request(case_id))

    def test_import_response_must_match_all_three_actual_fixture_rows(self):
        for mutation in ("missing", "reversed", "wrong-field", "extra"):
            with self.subTest(mutation=mutation):
                report = self.phase()
                if mutation == "missing":
                    report["importedRows"].pop()
                elif mutation == "reversed":
                    report["importedRows"] = copy.deepcopy(ROWS["empty-reverse"])
                elif mutation == "wrong-field":
                    report["importedRows"][0]["text"] = "C "
                else:
                    report["importedRows"].append(copy.deepcopy(RIGHT))
                with self.assertRaises(gate.GateError):
                    self.validate(report)

    def test_fixture_identity_cannot_be_reused_for_another_csv(self):
        report = self.phase()
        report["fixtureSha256"] = hashlib.sha256(expected_fixture("empty-reverse")).hexdigest()
        with self.assertRaises(gate.GateError):
            self.validate(report)

    def test_native_picker_and_parser_are_both_required(self):
        for field in ("nativePickerSeen", "nativeImportObserved"):
            for bad_value in (False, None, 1, "true"):
                with self.subTest(field=field, bad_value=bad_value):
                    report = self.phase()
                    report[field] = bad_value
                    with self.assertRaises(gate.GateError):
                        self.validate(report)

    def test_exactly_one_native_picker_and_import_command_are_required(self):
        for field in ("nativePickerCount", "nativeImportCommandCount"):
            for bad_value in (0, 2, -1, True, "1", None):
                with self.subTest(field=field, bad_value=bad_value):
                    report = self.phase()
                    report[field] = bad_value
                    with self.assertRaises(gate.GateError):
                        self.validate(report)

    def test_import_requires_an_observed_native_save_receipt(self):
        for save in (None, {}, [], "PASS"):
            with self.subTest(save=save):
                report = self.phase()
                report["save"] = save
                with self.assertRaises(gate.GateError):
                    self.validate(report)

    def test_save_is_successful_committed_after_import_and_without_pending_repair(self):
        for field, good in (("ok", True), ("committed", True),
                            ("repairPending", False), ("observedAfterImport", True)):
            for bad_value in (not good, None, int(good), str(good).lower()):
                with self.subTest(field=field, bad_value=bad_value):
                    report = self.phase()
                    report["save"][field] = bad_value
                    with self.assertRaises(gate.GateError):
                        self.validate(report)

    def test_save_requires_a_positive_integer_request_id(self):
        for bad_id in (0, -1, True, "17", None, 17.0):
            with self.subTest(bad_id=bad_id):
                report = self.phase()
                report["save"]["id"] = bad_id
                with self.assertRaises(gate.GateError):
                    self.validate(report)

    def test_ack_request_and_saved_bytes_must_have_the_same_hash(self):
        for field in ("standSha256", "requestSha256", "dataSha256"):
            with self.subTest(field=field):
                report = self.phase()
                report["save"][field] = "a" * 64
                with self.assertRaises(gate.GateError):
                    self.validate(report)

    def test_malformed_hashes_do_not_satisfy_an_equal_receipt(self):
        for bad_hash in ("", "same", "A" * 64, "a" * 63, "a" * 65, None):
            with self.subTest(bad_hash=bad_hash):
                report = self.phase()
                for field in ("standSha256", "requestSha256", "dataSha256"):
                    report["save"][field] = bad_hash
                with self.assertRaises(gate.GateError):
                    self.validate(report)

    def test_regular_close_and_native_ready_signal_cannot_be_omitted(self):
        for field in ("normalCloseRequested", "normalCloseCompleted", "beendenBereitObserved"):
            for bad_value in (False, None, 1, "true"):
                with self.subTest(field=field, bad_value=bad_value):
                    report = self.phase()
                    report[field] = bad_value
                    with self.assertRaises(gate.GateError):
                        self.validate(report)

    def test_pass_report_requires_zero_actual_process_exit(self):
        for exit_code in (1, 2, -1, 124):
            with self.subTest(exit_code=exit_code):
                with self.assertRaises(gate.GateError):
                    self.validate(exit_code=exit_code)

    def test_report_from_a_different_process_is_rejected(self):
        with self.assertRaises(gate.GateError):
            self.validate(process_id=4109)

    def test_report_process_id_has_strict_integer_type(self):
        for bad_pid in (True, "4101", 4101.0, 0, -1, None):
            with self.subTest(bad_pid=bad_pid):
                report = self.phase()
                report["processId"] = bad_pid
                with self.assertRaises(gate.GateError):
                    self.validate(report)

    def test_report_identity_cannot_cross_run_case_phase_or_schema(self):
        mutations = {
            "schema": "magnolie.note-import-package-check.phase.v0",
            "capability": "magnolie.note-import-package-check.capability.v0",
            "runId": "dd9cf91a-a8fa-4287-8fd1-1b0828ec5a7b",
            "caseId": "empty-reverse",
            "phase": "reopen",
        }
        for field, value in mutations.items():
            with self.subTest(field=field):
                report = self.phase()
                report[field] = value
                with self.assertRaises(gate.GateError):
                    self.validate(report)

    def test_package_binary_and_web_hashes_are_independently_bound(self):
        for field in ("executableSha256", "assemblySha256", "webSha256"):
            with self.subTest(field=field):
                report = self.phase()
                report[field] = "b" * 64
                with self.assertRaises(gate.GateError):
                    self.validate(report)

    def test_other_case_profile_does_not_satisfy_this_case(self):
        report = self.phase()
        report["profileRoot"] = str(self.root / "cases" / "empty-reverse" / "profile")
        with self.assertRaises(gate.GateError):
            self.validate(report)

    def test_blocked_failed_or_truthy_status_is_never_pass(self):
        for status in ("BLOCKED", "FAIL", "READY", "pass", True, None):
            with self.subTest(status=status):
                report = self.phase()
                report["status"] = status
                with self.assertRaises(gate.GateError):
                    self.validate(report)

    def test_empty_and_malformed_reports_are_rejected(self):
        for report in ({}, [], "PASS", 1):
            with self.subTest(report=report):
                with self.assertRaises(gate.GateError):
                    self.validate(report)

    def test_missing_essential_evidence_is_rejected(self):
        for field in self.phase():
            with self.subTest(field=field):
                report = self.phase()
                del report[field]
                with self.assertRaises(gate.GateError):
                    self.validate(report)

    def test_missing_save_evidence_is_rejected(self):
        for field in self.phase()["save"]:
            with self.subTest(field=field):
                report = self.phase()
                del report["save"][field]
                with self.assertRaises(gate.GateError):
                    self.validate(report)

    def test_reopen_requires_a_previous_import_snapshot(self):
        report = self.phase(phase="reopen")
        with self.assertRaises(gate.GateError):
            self.validate(report, self.request(phase="reopen"))

    def test_reopen_cannot_replace_ids_while_preserving_the_same_text(self):
        previous = self.phase()["notes"]
        report = self.phase(phase="reopen", previous_notes=previous)
        report["notes"][0]["id"] = "new-process-created-new-id"
        report["beforeNotes"] = copy.deepcopy(report["notes"])
        with self.assertRaises(gate.GateError):
            self.validate(report, self.request(phase="reopen"), previous_notes=previous)

    def test_reopen_cannot_populate_missing_notes_after_the_native_initial_load(self):
        previous = self.phase()["notes"]
        report = self.phase(phase="reopen", previous_notes=previous)
        report["beforeNotes"] = []
        with self.assertRaises(gate.GateError):
            self.validate(report, self.request(phase="reopen"), previous_notes=previous)

    def test_reopen_cannot_import_again_to_repair_the_result(self):
        previous = self.phase()["notes"]
        for field, value in (("nativePickerSeen", True), ("nativeImportObserved", True),
                             ("nativePickerCount", 1), ("nativeImportCommandCount", 1),
                             ("importedRows", copy.deepcopy(ROWS["empty-forward"]))):
            with self.subTest(field=field):
                report = self.phase(phase="reopen", previous_notes=previous)
                report[field] = value
                with self.assertRaises(gate.GateError):
                    self.validate(report, self.request(phase="reopen"), previous_notes=previous)


if __name__ == "__main__":
    unittest.main()
