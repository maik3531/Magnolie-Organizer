"""Host tests of process ownership; the fake API is never a native PASS."""

import ctypes
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import windows_note_import_package_process as owner
import test_windows_note_import_package_process_native as native_smoke


class NativeAssertionRegressionTests(unittest.TestCase):
    """Exercise the native smoke assertion with fake handles, never native PASS."""

    def setUp(self):
        self.api = Mock()
        self.api.kernel.OpenProcess.return_value = 104
        self.api.creation_utc.return_value = "2026-12-12T20:01:00.1234567Z"
        self.receipt = {"processId": 7001,
                        "processStartUtc": self.api.creation_utc.return_value}
        self.smoke = native_smoke.NativeProcessOwnerTests()

    def check_end(self):
        # Call only the assertion: no native test setup or process is launched.
        with patch.object(owner, "_Win32", return_value=self.api):
            self.smoke.assert_owned_process_gone(self.receipt)

    def test_delayed_signal_passes_without_cleanup_termination(self):
        self.api.wait_process.side_effect = lambda handle, ms: (
            owner.WAIT_TIMEOUT if ms == 0 else owner.WAIT_OBJECT_0)
        self.check_end()
        self.api.wait_process.assert_called_once_with(104, 5000)
        self.api.terminate_process.assert_not_called()
        self.api.close.assert_called_once_with(104)

    def test_deadline_failure_stays_failed_after_successful_cleanup(self):
        self.api.wait_process.side_effect = [owner.WAIT_TIMEOUT, owner.WAIT_OBJECT_0]
        with self.assertRaisesRegex(AssertionError, "within 5000 ms"):
            self.check_end()
        self.api.terminate_process.assert_called_once_with(104)
        self.assertEqual([(104, 5000), (104, 5000)],
                         [call.args for call in self.api.wait_process.call_args_list])
        self.api.close.assert_called_once_with(104)

    def test_cleanup_error_does_not_mask_the_deadline_failure(self):
        self.api.wait_process.side_effect = [owner.WAIT_TIMEOUT, owner.WAIT_OBJECT_0]
        self.api.terminate_process.side_effect = owner.PackageProcessError(
            "TerminateProcess failed (Win32 error 5)")
        with self.assertRaises(AssertionError) as caught:
            self.check_end()
        self.assertIn("within 5000 ms", str(caught.exception))
        self.assertIn("cleanup: TerminateProcess failed (Win32 error 5)", str(caught.exception))
        self.assertEqual(2, self.api.wait_process.call_count)
        self.api.close.assert_called_once_with(104)


class FakeApi:
    def __init__(self, *, failure=None, timeout=False, descendants=False, exit_code=0):
        self.failure = failure
        self.timeout = timeout
        self.descendants = descendants
        self.code = exit_code
        self.events = []
        self.active = 0
        self.terminated = False
        self.wait_failed_once = False

    def event(self, name, *values):
        self.events.append((name, *values))
        if self.failure == name:
            self.failure = None
            raise owner.PackageProcessError("Synthetic " + name + " failure")
        if self.failure == "interrupt" and name == "wait":
            self.failure = None
            raise KeyboardInterrupt()

    def create_job(self):
        self.event("create-job")
        return 101

    def limit_job(self, job):
        self.event("limit-job", job)

    def open_log(self, path):
        self.event("open-log", str(path))
        return 102

    def open_null(self):
        self.event("open-null")
        return 103

    def create_suspended(self, executable, request, log_handle, null_handle):
        self.event("create-suspended", str(executable), str(request), log_handle, null_handle)
        self.active = 1
        return owner._Child(104, 105, 7001)

    def assign(self, job, process):
        self.event("assign", job, process)

    def creation_utc(self, process):
        self.event("creation-time", process)
        return "2026-12-12T20:01:00.1234567Z"

    def resume(self, thread):
        self.event("resume", thread)

    def wait_process(self, process, milliseconds):
        self.event("wait", process, milliseconds)
        if self.timeout and not self.terminated:
            return owner.WAIT_TIMEOUT
        self.active = 2 if self.descendants and not self.terminated else 0
        return owner.WAIT_OBJECT_0

    def exit_code(self, process):
        self.event("exit-code", process)
        return self.code

    def active_processes(self, job):
        self.event("active", job)
        return self.active

    def terminate_job(self, job):
        self.event("terminate-job", job)
        self.terminated = True
        self.active = 0

    def terminate_process(self, process):
        self.event("terminate-process", process)
        self.terminated = True
        self.active = 0

    def flush_log(self, log_handle):
        self.event("flush", log_handle)

    def close(self, handle):
        self.event("close", handle)


class FakeClock:
    def __init__(self):
        self.now = 0

    def monotonic(self):
        self.now += 0.3
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class ProcessOwnershipTests(unittest.TestCase):
    def run_owned(self, api):
        clock = FakeClock()
        return owner._run_owned(api, Path("/installed/Magnolie Organizer.exe"),
                                Path("/test run/import-request.json"), Path("/test run/child.log"),
                                1, monotonic=clock.monotonic, sleep=clock.sleep,
                                utc_now=lambda: "2026-12-12T20:01:01.000000Z")

    def names(self, api):
        return [event[0] for event in api.events]

    def test_suspended_child_enters_limited_job_before_resume(self):
        api = FakeApi()
        result = self.run_owned(api)
        names = self.names(api)
        self.assertLess(names.index("limit-job"), names.index("create-suspended"))
        self.assertLess(names.index("create-suspended"), names.index("assign"))
        self.assertLess(names.index("assign"), names.index("resume"))
        self.assertLess(names.index("resume"), names.index("wait"))
        self.assertLess(names.index("wait"), names.index("exit-code"))
        self.assertEqual("2026-12-12T20:01:00.1234567Z", result["processStartUtc"])
        self.assertEqual(7001, result["processId"])
        self.assertEqual(0, result["exitCode"])
        self.assertIs(False, result["timedOut"])
        self.assertEqual("windows-job-kill-on-close", result["processTreeContainment"])
        self.assertEqual({101, 102, 103, 104, 105},
                         {event[1] for event in api.events if event[0] == "close"})

    def test_unrelated_nonzero_child_exit_is_preserved(self):
        result = self.run_owned(FakeApi(exit_code=2))
        self.assertEqual(2, result["exitCode"])

    def test_existing_webview_descendants_are_reaped_before_log_flush(self):
        api = FakeApi(descendants=True)
        self.run_owned(api)
        names = self.names(api)
        self.assertEqual(0, api.active)
        self.assertLess(names.index("terminate-job"), names.index("flush"))
        self.assertNotIn("terminate-process", names)

    def test_timeout_never_yields_result_and_terminates_only_owned_job(self):
        api = FakeApi(timeout=True)
        with self.assertRaises(owner.PackageProcessError) as caught:
            self.run_owned(api)
        self.assertTrue(caught.exception.timed_out)
        self.assertEqual(7001, caught.exception.process_id)
        self.assertIn(("terminate-job", 101), api.events)
        self.assertNotIn("exit-code", self.names(api))
        self.assertNotIn("terminate-process", self.names(api))
        self.assertEqual(0, api.active)
        self.assertTrue(all(event[2] <= 250 for event in api.events
                            if event[0] == "wait" and event[2] != 5000))

    def test_assignment_failure_kills_only_own_suspended_process_without_resuming(self):
        api = FakeApi(failure="assign")
        with self.assertRaises(owner.PackageProcessError):
            self.run_owned(api)
        self.assertIn(("terminate-process", 104), api.events)
        self.assertNotIn("resume", self.names(api))
        self.assertNotIn("terminate-job", self.names(api))
        self.assertEqual(0, api.active)

    def test_prelaunch_failures_cannot_start_a_child(self):
        for failure in ("create-job", "limit-job", "open-log", "open-null"):
            with self.subTest(failure=failure):
                api = FakeApi(failure=failure)
                with self.assertRaises(owner.PackageProcessError):
                    self.run_owned(api)
                self.assertNotIn("create-suspended", self.names(api))

    def test_created_process_errors_do_not_abandon_the_job(self):
        for failure in ("creation-time", "resume", "wait", "exit-code"):
            with self.subTest(failure=failure):
                api = FakeApi(failure=failure)
                with self.assertRaises(owner.PackageProcessError):
                    self.run_owned(api)
                self.assertEqual(0, api.active)
                self.assertIn(("close", 101), api.events)
                self.assertIn(("close", 104), api.events)
                self.assertIn(("close", 105), api.events)

    def test_failed_descendant_query_does_not_skip_termination(self):
        api = FakeApi(failure="active", descendants=True)
        with self.assertRaises(owner.PackageProcessError):
            self.run_owned(api)
        self.assertIn(("terminate-job", 101), api.events)
        self.assertEqual(0, api.active)

    def test_cleanup_or_log_failure_cannot_turn_into_success(self):
        for failure in ("flush", "close"):
            with self.subTest(failure=failure):
                with self.assertRaises(owner.PackageProcessError):
                    self.run_owned(FakeApi(failure=failure))

    def test_keyboard_interrupt_still_reaps_own_children(self):
        api = FakeApi(failure="interrupt")
        with self.assertRaises(KeyboardInterrupt):
            self.run_owned(api)
        self.assertIn(("terminate-job", 101), api.events)
        self.assertEqual(0, api.active)

    def test_non_windows_never_launches_an_alternative(self):
        with patch.object(owner.os, "name", "posix"):
            with self.assertRaisesRegex(owner.PackageProcessError, "native Windows"):
                owner.run_child("/a.exe", "/r.json", "/l.log", 90)

    def test_filetime_keeps_all_seven_fraction_digits(self):
        self.assertEqual("1970-01-01T00:00:00.1234567Z",
                         owner._filetime_utc(116444736001234567))

    def test_invalid_native_creation_time_is_rejected(self):
        for invalid in (0, -1, True, "123", 1 << 64):
            with self.subTest(invalid=invalid):
                with self.assertRaises(owner.PackageProcessError):
                    owner._filetime_utc(invalid)

    @unittest.skipUnless(ctypes.sizeof(ctypes.c_void_p) == 8, "64-bit ABI layout")
    def test_fixed_width_structures_have_windows_x64_layout_on_the_host(self):
        expected = {owner._StartupInfo: 104, owner._StartupInfoEx: 112,
                    owner._ProcessInfo: 24, owner._JobBasicLimit: 64,
                    owner._JobExtendedLimit: 144, owner._JobAccounting: 48}
        for structure, size in expected.items():
            with self.subTest(structure=structure.__name__):
                self.assertEqual(size, ctypes.sizeof(structure))


class FakeKernel:
    def __init__(self, create_ok=True):
        self.create_ok = create_ok
        self.deleted = False
        self.inherited = None
        self.creation = None

    def InitializeProcThreadAttributeList(self, buffer, count, flags, size):
        self.count = count
        ctypes.cast(size, ctypes.POINTER(owner.SIZE_T)).contents.value = 64
        return bool(buffer)

    def UpdateProcThreadAttribute(self, buffer, flags, attribute, handles, size, previous, returned):
        self.attribute = attribute
        self.inherited = tuple(ctypes.cast(handles, ctypes.POINTER(owner.HANDLE * 2)).contents)
        self.handle_size = size
        return True

    def CreateProcessW(self, application, command, process_security, thread_security,
                       inherit, flags, environment, cwd, startup, process):
        info = ctypes.cast(startup, ctypes.POINTER(owner._StartupInfoEx)).contents.StartupInfo
        self.creation = {"application": application, "command": command.value,
                         "inherit": inherit, "flags": flags, "environment": environment,
                         "cwd": cwd, "startupSize": info.cb, "startupFlags": info.dwFlags,
                         "stdin": info.hStdInput, "stdout": info.hStdOutput, "stderr": info.hStdError}
        if self.create_ok:
            result = ctypes.cast(process, ctypes.POINTER(owner._ProcessInfo)).contents
            result.hProcess, result.hThread, result.dwProcessId = 104, 105, 7001
        return self.create_ok

    def DeleteProcThreadAttributeList(self, buffer):
        self.deleted = True


class NativeCallContractTests(unittest.TestCase):
    def create(self, kernel):
        api = object.__new__(owner._Win32)
        api.kernel = kernel
        with patch.object(owner.ctypes, "set_last_error", create=True), \
             patch.object(owner.ctypes, "get_last_error", return_value=122, create=True):
            return api.create_suspended(Path("/installed files/Magnolie Organizer.exe"),
                                         Path("/run data/import request.json"), 102, 103)

    def test_handle_allowlist_and_suspended_flags_are_passed_to_native_create(self):
        kernel = FakeKernel()
        child = self.create(kernel)
        self.assertEqual((102, 103), kernel.inherited)
        self.assertEqual(owner.PROC_THREAD_ATTRIBUTE_HANDLE_LIST, kernel.attribute)
        self.assertEqual(2 * ctypes.sizeof(owner.HANDLE), kernel.handle_size)
        self.assertEqual(owner.CREATE_SUSPENDED | owner.EXTENDED_STARTUPINFO_PRESENT,
                         kernel.creation["flags"])
        self.assertEqual(owner.STARTF_USESTDHANDLES, kernel.creation["startupFlags"])
        self.assertEqual(ctypes.sizeof(owner._StartupInfoEx), kernel.creation["startupSize"])
        self.assertIs(True, kernel.creation["inherit"])
        self.assertEqual((103, 102, 102), tuple(kernel.creation[key] for key in ("stdin", "stdout", "stderr")))
        self.assertEqual('/installed files/Magnolie Organizer.exe', kernel.creation["application"])
        self.assertEqual('"/installed files/Magnolie Organizer.exe" --note-import-package-check '
                         '"/run data/import request.json"', kernel.creation["command"])
        self.assertTrue(kernel.deleted)
        self.assertEqual(7001, child.pid)

    def test_attribute_memory_is_released_when_create_fails(self):
        kernel = FakeKernel(create_ok=False)
        with self.assertRaises(owner.PackageProcessError):
            self.create(kernel)
        self.assertTrue(kernel.deleted)


if __name__ == "__main__":
    unittest.main()
