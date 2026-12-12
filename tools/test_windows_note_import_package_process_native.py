"""Native Windows FFI/job smoke only; not Organizer or package acceptance.

Build the test-only .NET 8 probe and set MAGNOLIE_NOTE_IMPORT_PROCESS_PROBE to
its absolute EXE path.  Non-Windows skips are explicitly not native evidence.
"""

import ctypes
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
import uuid

import windows_note_import_package_process as owner


PROBE_NAME = "Magnolie.NoteImport.ProcessProbe"
SCHEMA = "magnolie.note-import-process-probe.v1"


def moment(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


@unittest.skipUnless(os.name == "nt", "Native Windows process smoke not executed; no native PASS")
class NativeProcessOwnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configured = os.environ.get("MAGNOLIE_NOTE_IMPORT_PROCESS_PROBE")
        if not configured:
            raise RuntimeError("Build the current test probe and set MAGNOLIE_NOTE_IMPORT_PROCESS_PROBE")
        cls.probe = Path(configured)
        if not cls.probe.is_absolute() or cls.probe.name != PROBE_NAME + ".exe" or not cls.probe.is_file():
            raise RuntimeError("The configured current native process probe EXE is missing or invalid")

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="Magnolie #917 Ä Łódź ")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.install = self.root / "Probe Programm Ünicode"
        self.install.mkdir()
        # Only the probe's four known build outputs are copied.  No installed
        # product, profile or unrelated build tree is read or changed.
        for suffix in (".exe", ".dll", ".deps.json", ".runtimeconfig.json"):
            shutil.copyfile(self.probe.parent / (PROBE_NAME + suffix),
                            self.install / (PROBE_NAME + suffix))
        self.executable = self.install / (PROBE_NAME + ".exe")
        self.case = self.root / "Fall mit Leerzeichen 日本語"
        self.case.mkdir()
        self.request = self.case / "request Prüfmodus.json"
        self.log = self.case / "native Prozess.log"
        self.run_id = str(uuid.uuid4())
        self.addCleanup(self.cleanup_known_probes)

    def prepare(self, mode):
        request = {"schema": SCHEMA, "runId": self.run_id, "mode": mode,
                   "payload": "synthetisch: Grüße Łódź 日本語"}
        with self.request.open("xb") as stream:
            stream.write(json.dumps(request, ensure_ascii=False).encode("utf-8"))
        return request

    def receipt(self, child=False):
        directory = self.case / "Eigenes Kind Ünicode" if child else self.case
        value = json.loads((directory / "probe-parent.json").read_bytes())
        self.assertEqual(SCHEMA, value["schema"])
        self.assertEqual(self.run_id, value["runId"])
        self.assertGreater(value["processId"], 0)
        self.assertTrue(os.path.samefile(value["executablePath"], self.executable))
        return value

    def cleanup_known_probes(self):
        # Also runs after an earlier assertion fails.  Receipt ownership and
        # native creation time are checked before the failure-only cleanup.
        for directory in (self.case, self.case / "Eigenes Kind Ünicode"):
            path = directory / "probe-parent.json"
            if path.exists():
                value = json.loads(path.read_bytes())
                if value.get("schema") == SCHEMA and value.get("runId") == self.run_id:
                    self.assert_owned_process_gone(value)

    def assert_owned_process_gone(self, receipt):
        """Use a handle plus creation identity; never terminate a reused PID."""
        api = owner._Win32()
        open_process = api.kernel.OpenProcess
        open_process.restype = owner.HANDLE
        open_process.argtypes = [owner.DWORD, owner.BOOL, owner.DWORD]
        # Query, synchronize, and (only to clean a failing smoke) terminate.
        handle = open_process(0x00100000 | 0x1000 | 0x0001, False, receipt["processId"])
        if not handle:
            self.assertEqual(87, ctypes.get_last_error(), "Cannot establish that our probe process ended")
            return
        deadline_failed = False
        cleanup_errors = []
        try:
            if moment(api.creation_utc(handle)) != moment(receipt["processStartUtc"]):
                return  # PID has a different incarnation: our process ended.
            # Job termination is asynchronous.  Wait on the same identified
            # handle before considering failure-only cleanup; a zero-time poll
            # can catch termination before the process object becomes signaled.
            if api.wait_process(handle, 5000) != owner.WAIT_OBJECT_0:
                deadline_failed = True
                # The deadline failure remains a failure even if cleanup works.
                # Only this exact synthetic process may be terminated here.
                try:
                    api.terminate_process(handle)
                except Exception as error:
                    cleanup_errors.append(str(error))
                try:
                    if api.wait_process(handle, 5000) != owner.WAIT_OBJECT_0:
                        cleanup_errors.append("The probe did not terminate during test cleanup")
                except Exception as error:
                    cleanup_errors.append(str(error))
        finally:
            try:
                api.close(handle)
            except Exception as error:
                if not deadline_failed:
                    raise
                cleanup_errors.append(str(error))
        if deadline_failed:
            suffix = "; cleanup: " + "; ".join(cleanup_errors) if cleanup_errors else ""
            self.fail("The process owner did not finish its own probe within 5000 ms" + suffix)

    def emit(self, mode, result, *receipts):
        raw_log = self.log.read_bytes()
        print("NOTE_IMPORT_PROCESS_NATIVE " + json.dumps({
            "scope": "process-owner-smoke-only", "mode": mode,
            "owner": result, "receipts": receipts, "ownProcessesEnded": True,
            "logSha256": hashlib.sha256(raw_log).hexdigest(), "logBytes": len(raw_log),
            "organizerPackageAcceptance": "not-assessed",
        }, ensure_ascii=False), flush=True)

    def test_native_exit_code_pid_creation_time_and_unicode_log(self):
        request = self.prepare("exit17")
        result = owner.run_child(self.executable, self.request, self.log, 30)
        receipt = self.receipt()
        self.assertEqual(17, result["exitCode"])
        self.assertFalse(result["timedOut"])
        self.assertEqual(receipt["processId"], result["processId"])
        self.assertEqual(moment(receipt["processStartUtc"]), moment(result["processStartUtc"]))
        self.assertEqual(request["payload"], receipt["payload"])
        self.assertTrue(os.path.samefile(receipt["requestPath"], self.request))
        log = self.log.read_text(encoding="utf-8")
        self.assertIn("NOTE_IMPORT_OWNER_PROBE ", log)
        self.assertIn(self.run_id, log)
        self.assertIn("Grüße Łódź", log)
        self.assert_owned_process_gone(receipt)
        self.emit("exit17", result, receipt)

    def test_native_timeout_ends_the_exact_owned_process(self):
        self.prepare("timeout")
        with self.assertRaises(owner.PackageProcessError) as caught:
            owner.run_child(self.executable, self.request, self.log, 8)
        self.assertTrue(caught.exception.timed_out)
        receipt = self.receipt()
        self.assertEqual(receipt["processId"], caught.exception.process_id)
        self.assertIn("NOTE_IMPORT_OWNER_PROBE ", self.log.read_text(encoding="utf-8"))
        self.assert_owned_process_gone(receipt)
        self.emit("timeout", {"timedOut": True, "processId": caught.exception.process_id,
                              "error": str(caught.exception)}, receipt)

    def test_native_job_reaps_own_descendant_after_normal_parent_exit(self):
        self.prepare("child")
        result = owner.run_child(self.executable, self.request, self.log, 30)
        self.assertEqual(0, result["exitCode"])
        self.assertEqual("windows-job-kill-on-close", result["processTreeContainment"])
        parent, child = self.receipt(), self.receipt(child=True)
        self.assertEqual(result["processId"], parent["processId"])
        self.assertNotEqual(parent["processId"], child["processId"])
        self.assertEqual("timeout", child["mode"])
        self.assertIn("NOTE_IMPORT_OWNER_CHILD_READY ", self.log.read_text(encoding="utf-8"))
        self.assert_owned_process_gone(parent)
        self.assert_owned_process_gone(child)
        self.emit("child", result, parent, child)


if __name__ == "__main__":
    unittest.main()
