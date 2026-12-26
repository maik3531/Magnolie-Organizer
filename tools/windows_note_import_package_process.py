"""Own exactly the native processes launched by the #917 package check.

No process lookup, shell, elevation, desktop switch or installer execution is
used.  A suspended child enters a private kill-on-close Windows job before its
first instruction.  Only the new log and NUL handles are inherited.

API references:
https://learn.microsoft.com/windows/win32/api/processthreadsapi/nf-processthreadsapi-createprocessw
https://learn.microsoft.com/windows/win32/api/processthreadsapi/nf-processthreadsapi-updateprocthreadattribute
https://learn.microsoft.com/windows/win32/api/jobapi2/nf-jobapi2-assignprocesstojobobject
https://learn.microsoft.com/windows/win32/api/winnt/ns-winnt-jobobject_basic_limit_information
https://learn.microsoft.com/windows/win32/api/processthreadsapi/nf-processthreadsapi-getprocesstimes
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
import os
from pathlib import Path
import subprocess
import time


class PackageProcessError(RuntimeError):
    def __init__(self, message, *, timed_out=False, process_id=None):
        super().__init__(message)
        self.timed_out = timed_out
        self.process_id = process_id


DWORD = ctypes.c_uint32
BOOL = ctypes.c_int32
WORD = ctypes.c_uint16
HANDLE = ctypes.c_void_p
SIZE_T = ctypes.c_size_t
LPVOID = ctypes.c_void_p
LPWSTR = ctypes.c_wchar_p
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 258
WAIT_FAILED = 0xFFFFFFFF
CREATE_SUSPENDED = 0x00000004
EXTENDED_STARTUPINFO_PRESENT = 0x00080000
STARTF_USESTDHANDLES = 0x00000100
PROC_THREAD_ATTRIBUTE_HANDLE_LIST = 0x00020002
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
CLEANUP_EXIT_CODE = 125


class _SecurityAttributes(ctypes.Structure):
    _fields_ = [("nLength", DWORD), ("lpSecurityDescriptor", LPVOID),
                ("bInheritHandle", BOOL)]


class _StartupInfo(ctypes.Structure):
    _fields_ = [("cb", DWORD), ("lpReserved", LPWSTR), ("lpDesktop", LPWSTR),
                ("lpTitle", LPWSTR), ("dwX", DWORD), ("dwY", DWORD),
                ("dwXSize", DWORD), ("dwYSize", DWORD),
                ("dwXCountChars", DWORD), ("dwYCountChars", DWORD),
                ("dwFillAttribute", DWORD), ("dwFlags", DWORD),
                ("wShowWindow", WORD), ("cbReserved2", WORD),
                ("lpReserved2", LPVOID), ("hStdInput", HANDLE),
                ("hStdOutput", HANDLE), ("hStdError", HANDLE)]


class _StartupInfoEx(ctypes.Structure):
    _fields_ = [("StartupInfo", _StartupInfo), ("lpAttributeList", LPVOID)]


class _ProcessInfo(ctypes.Structure):
    _fields_ = [("hProcess", HANDLE), ("hThread", HANDLE),
                ("dwProcessId", DWORD), ("dwThreadId", DWORD)]


class _FileTime(ctypes.Structure):
    _fields_ = [("low", DWORD), ("high", DWORD)]


class _JobBasicLimit(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", DWORD),
                ("MinimumWorkingSetSize", SIZE_T), ("MaximumWorkingSetSize", SIZE_T),
                ("ActiveProcessLimit", DWORD), ("Affinity", SIZE_T),
                ("PriorityClass", DWORD), ("SchedulingClass", DWORD)]


class _IoCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint64) for name in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _JobExtendedLimit(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", _JobBasicLimit), ("IoInfo", _IoCounters),
                ("ProcessMemoryLimit", SIZE_T), ("JobMemoryLimit", SIZE_T),
                ("PeakProcessMemoryUsed", SIZE_T), ("PeakJobMemoryUsed", SIZE_T)]


class _JobAccounting(ctypes.Structure):
    _fields_ = [("TotalUserTime", ctypes.c_int64), ("TotalKernelTime", ctypes.c_int64),
                ("ThisPeriodTotalUserTime", ctypes.c_int64),
                ("ThisPeriodTotalKernelTime", ctypes.c_int64),
                ("TotalPageFaultCount", DWORD), ("TotalProcesses", DWORD),
                ("ActiveProcesses", DWORD), ("TotalTerminatedProcesses", DWORD)]


@dataclass(frozen=True)
class _Child:
    process: int
    thread: int
    pid: int


def _filetime_utc(ticks):
    """Keep the native 100-ns creation identity without float rounding."""
    if type(ticks) is not int or ticks <= 0:
        raise PackageProcessError("Invalid native process creation time")
    seconds, fraction = divmod(ticks, 10_000_000)
    try:
        value = datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=seconds)
    except OverflowError as error:
        raise PackageProcessError("Invalid native process creation time") from error
    return value.strftime("%Y-%m-%dT%H:%M:%S") + f".{fraction:07d}Z"


def _utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


class _Win32:
    def __init__(self):
        if os.name != "nt":
            raise PackageProcessError("The package process owner requires native Windows")
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        specifications = {
            "CreateJobObjectW": (HANDLE, [LPVOID, LPWSTR]),
            "SetInformationJobObject": (BOOL, [HANDLE, ctypes.c_int, LPVOID, DWORD]),
            "QueryInformationJobObject": (BOOL, [HANDLE, ctypes.c_int, LPVOID, DWORD, LPVOID]),
            "AssignProcessToJobObject": (BOOL, [HANDLE, HANDLE]),
            "TerminateJobObject": (BOOL, [HANDLE, DWORD]),
            "CreateFileW": (HANDLE, [LPWSTR, DWORD, DWORD, LPVOID, DWORD, DWORD, HANDLE]),
            "FlushFileBuffers": (BOOL, [HANDLE]),
            "InitializeProcThreadAttributeList": (BOOL, [LPVOID, DWORD, DWORD, ctypes.POINTER(SIZE_T)]),
            "UpdateProcThreadAttribute": (BOOL, [LPVOID, DWORD, SIZE_T, LPVOID, SIZE_T, LPVOID, LPVOID]),
            "DeleteProcThreadAttributeList": (None, [LPVOID]),
            "CreateProcessW": (BOOL, [LPWSTR, LPWSTR, LPVOID, LPVOID, BOOL, DWORD,
                                      LPVOID, LPWSTR, LPVOID, ctypes.POINTER(_ProcessInfo)]),
            "ResumeThread": (DWORD, [HANDLE]),
            "GetProcessTimes": (BOOL, [HANDLE, ctypes.POINTER(_FileTime), ctypes.POINTER(_FileTime),
                                       ctypes.POINTER(_FileTime), ctypes.POINTER(_FileTime)]),
            "WaitForSingleObject": (DWORD, [HANDLE, DWORD]),
            "GetExitCodeProcess": (BOOL, [HANDLE, ctypes.POINTER(DWORD)]),
            "TerminateProcess": (BOOL, [HANDLE, DWORD]),
            "CloseHandle": (BOOL, [HANDLE]),
        }
        for name, (result, arguments) in specifications.items():
            function = getattr(self.kernel, name)
            function.restype = result
            function.argtypes = arguments

    @staticmethod
    def _error(operation):
        return PackageProcessError(f"{operation} failed (Win32 error {ctypes.get_last_error()})")

    def _check(self, result, operation):
        if not result:
            raise self._error(operation)
        return result

    def create_job(self):
        return self._check(self.kernel.CreateJobObjectW(None, None), "CreateJobObjectW")

    def limit_job(self, job):
        limits = _JobExtendedLimit()
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        self._check(self.kernel.SetInformationJobObject(job, 9, ctypes.byref(limits),
                                                        ctypes.sizeof(limits)), "SetInformationJobObject")

    def _open_file(self, path, access, share, creation):
        security = _SecurityAttributes(ctypes.sizeof(_SecurityAttributes), None, True)
        handle = self.kernel.CreateFileW(str(path), access, share, ctypes.byref(security),
                                         creation, 0x80, None)
        if handle == INVALID_HANDLE_VALUE or not handle:
            raise self._error("CreateFileW")
        return handle

    def open_log(self, path):
        # CREATE_NEW cannot overwrite an existing report or follow a preexisting
        # final-component link.  The caller owns/validates the new run directory.
        return self._open_file(path, 0x40000000, 1, 1)

    def open_null(self):
        return self._open_file("NUL", 0x80000000, 3, 3)

    def create_suspended(self, executable, request, log_handle, null_handle):
        required = SIZE_T()
        ctypes.set_last_error(0)
        queried = self.kernel.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(required))
        if queried or ctypes.get_last_error() != 122 or not required.value:
            raise self._error("InitializeProcThreadAttributeList(size)")
        attributes = ctypes.create_string_buffer(required.value)
        self._check(self.kernel.InitializeProcThreadAttributeList(attributes, 1, 0,
                                                                  ctypes.byref(required)),
                    "InitializeProcThreadAttributeList")
        try:
            inherited = (HANDLE * 2)(log_handle, null_handle)
            self._check(self.kernel.UpdateProcThreadAttribute(attributes, 0,
                        PROC_THREAD_ATTRIBUTE_HANDLE_LIST, ctypes.byref(inherited),
                        ctypes.sizeof(inherited), None, None), "UpdateProcThreadAttribute")
            startup = _StartupInfoEx()
            startup.StartupInfo.cb = ctypes.sizeof(startup)
            startup.StartupInfo.dwFlags = STARTF_USESTDHANDLES
            startup.StartupInfo.hStdInput = null_handle
            startup.StartupInfo.hStdOutput = log_handle
            startup.StartupInfo.hStdError = log_handle
            startup.lpAttributeList = ctypes.cast(attributes, LPVOID)
            process = _ProcessInfo()
            command = subprocess.list2cmdline([str(executable), "--note-import-package-check", str(request)])
            # CreateProcessW may modify its command-line buffer.  lpApplicationName
            # is explicit, so whitespace in an EXE path cannot select another EXE.
            writable = ctypes.create_unicode_buffer(command)
            self._check(self.kernel.CreateProcessW(str(executable), writable, None, None, True,
                        CREATE_SUSPENDED | EXTENDED_STARTUPINFO_PRESENT, None, str(executable.parent),
                        ctypes.byref(startup), ctypes.byref(process)), "CreateProcessW")
            return _Child(process.hProcess, process.hThread, process.dwProcessId)
        finally:
            self.kernel.DeleteProcThreadAttributeList(attributes)

    def assign(self, job, process):
        self._check(self.kernel.AssignProcessToJobObject(job, process), "AssignProcessToJobObject")

    def creation_utc(self, process):
        creation, exit_time, kernel, user = (_FileTime() for _ in range(4))
        self._check(self.kernel.GetProcessTimes(process, ctypes.byref(creation), ctypes.byref(exit_time),
                                                ctypes.byref(kernel), ctypes.byref(user)), "GetProcessTimes")
        return _filetime_utc((creation.high << 32) | creation.low)

    def resume(self, thread):
        previous = self.kernel.ResumeThread(thread)
        if previous == 0xFFFFFFFF:
            raise self._error("ResumeThread")
        if previous != 1:
            raise PackageProcessError("The newly created primary thread was not suspended exactly once")

    def wait_process(self, process, milliseconds):
        result = self.kernel.WaitForSingleObject(process, milliseconds)
        if result == WAIT_FAILED:
            raise self._error("WaitForSingleObject")
        if result not in (WAIT_OBJECT_0, WAIT_TIMEOUT):
            raise PackageProcessError(f"Unexpected process wait result: {result}")
        return result

    def exit_code(self, process):
        code = DWORD()
        self._check(self.kernel.GetExitCodeProcess(process, ctypes.byref(code)), "GetExitCodeProcess")
        return code.value

    def active_processes(self, job):
        information = _JobAccounting()
        self._check(self.kernel.QueryInformationJobObject(job, 1, ctypes.byref(information),
                                                          ctypes.sizeof(information), None),
                    "QueryInformationJobObject")
        return information.ActiveProcesses

    def terminate_job(self, job):
        self._check(self.kernel.TerminateJobObject(job, CLEANUP_EXIT_CODE), "TerminateJobObject")

    def terminate_process(self, process):
        self._check(self.kernel.TerminateProcess(process, CLEANUP_EXIT_CODE), "TerminateProcess")

    def flush_log(self, handle):
        self._check(self.kernel.FlushFileBuffers(handle), "FlushFileBuffers")

    def close(self, handle):
        self._check(self.kernel.CloseHandle(handle), "CloseHandle")


def _run_owned(api, executable, request, log_path, timeout_seconds, *,
               monotonic=time.monotonic, sleep=time.sleep, utc_now=_utc_now):
    """Lifecycle logic is injectable only for host counterexample tests."""
    job = log_handle = null_handle = None
    child = None
    assigned = exited = False
    result = None
    failure = None
    cleanup_errors = []
    started = utc_now()
    deadline = monotonic() + timeout_seconds
    try:
        job = api.create_job()
        api.limit_job(job)
        log_handle = api.open_log(log_path)
        null_handle = api.open_null()
        child = api.create_suspended(executable, request, log_handle, null_handle)
        api.assign(job, child.process)
        assigned = True
        creation = api.creation_utc(child.process)
        api.resume(child.thread)
        while True:
            remaining = deadline - monotonic()
            wait_ms = max(0, min(250, math.ceil(remaining * 1000)))
            outcome = api.wait_process(child.process, wait_ms)
            if outcome == WAIT_OBJECT_0:
                exited = True
                break
            if remaining <= 0:
                raise PackageProcessError("Native package process exceeded its deadline",
                                          timed_out=True, process_id=child.pid)
        # The handle is signaled before GetExitCodeProcess is consulted.  A
        # missing/early report can never substitute for actual process exit.
        code = api.exit_code(child.process)
        result = {"processId": child.pid, "processStartUtc": creation,
                  "startedUtc": started, "finishedUtc": utc_now(),
                  "exitCode": code, "timedOut": False,
                  "processTreeContainment": "windows-job-kill-on-close"}
    except BaseException as error:
        failure = error
    finally:
        if child is not None:
            if assigned:
                try:
                    if api.active_processes(job):
                        api.terminate_job(job)
                    cleanup_deadline = monotonic() + 5
                    while api.active_processes(job):
                        if monotonic() >= cleanup_deadline:
                            raise PackageProcessError("The owned Windows job did not become empty")
                        sleep(0.025)
                except Exception as error:
                    cleanup_errors.append(str(error))
                    # Preserve kill-on-close as the final fallback even if the
                    # active-process query itself failed.
                    try:
                        api.terminate_job(job)
                    except Exception as termination:
                        cleanup_errors.append(str(termination))
            elif not exited:
                # Assign failed before Resume: only our own suspended process
                # exists.  No PID lookup or unrelated process is ever touched.
                try:
                    api.terminate_process(child.process)
                except Exception as error:
                    cleanup_errors.append(str(error))
            if not exited:
                try:
                    if api.wait_process(child.process, 5000) != WAIT_OBJECT_0:
                        raise PackageProcessError("The owned process did not terminate during cleanup")
                except Exception as error:
                    cleanup_errors.append(str(error))
        if log_handle is not None:
            try:
                api.flush_log(log_handle)
            except Exception as error:
                cleanup_errors.append(str(error))
        # Closing the noninherited job handle is the last containment fallback.
        # Other handles remain owned until all termination attempts are made.
        handles = [job]
        if child is not None:
            handles.extend((child.thread, child.process))
        handles.extend((null_handle, log_handle))
        for handle in handles:
            if handle is not None:
                try:
                    api.close(handle)
                except Exception as error:
                    cleanup_errors.append(str(error))
    if failure is not None:
        if not isinstance(failure, Exception):
            raise failure
        suffix = "; cleanup: " + "; ".join(cleanup_errors) if cleanup_errors else ""
        raise PackageProcessError(str(failure) + suffix,
                                  timed_out=getattr(failure, "timed_out", False),
                                  process_id=child.pid if child is not None else None) from failure
    if cleanup_errors:
        raise PackageProcessError("Owned process cleanup failed: " + "; ".join(cleanup_errors),
                                  process_id=child.pid if child is not None else None)
    if result is None:
        raise PackageProcessError("Native process result is missing")
    return result


def run_child(executable: Path, request_path: Path, log_path: Path, timeout_seconds: int) -> dict:
    """Run one installed phase, wait for exit, and contain every child process."""
    if os.name != "nt":
        raise PackageProcessError("The package process owner requires native Windows")
    if type(timeout_seconds) is not int or not 1 <= timeout_seconds <= 600:
        raise PackageProcessError("The native process timeout must be 1..600 integer seconds")
    executable, request_path, log_path = (Path(value) for value in (executable, request_path, log_path))
    if any(not value.is_absolute() or "\0" in str(value) for value in (executable, request_path, log_path)):
        raise PackageProcessError("Native process paths must be absolute")
    if not executable.is_file() or not request_path.is_file() or not log_path.parent.is_dir():
        raise PackageProcessError("Native executable, request, or log parent is missing")
    if log_path.exists():
        raise PackageProcessError("The native process log must be a new file")
    return _run_owned(_Win32(), executable, request_path, log_path, timeout_seconds)
