#!/usr/bin/env python3
"""Run #156 only inside a fresh profile and private D-Bus session.

This launcher never installs dependencies or uses an existing desktop session.
Exit 2 means prerequisites are unavailable; it is not a successful native test.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time


HERE = Path(__file__).resolve().parent
PROBE = HERE / "eds_native_provider_probe.py"
PRODUCT = HERE.parent / "bin" / "magnolie-organizer"
NATIVE_SCOPE = "native-eds-local-fixtures-v1"
# Kept independently from the probe's case loop: deleting a case there must
# fail the acceptance gate instead of silently reducing its meaning.
REQUIRED_CASES = frozenset((
    "native_source_discovery", "source_rights_are_content_rights",
    "complete_native_baselines", "native_create_and_disk_readback",
    "native_modify_and_new_client_readback", "native_delete_and_typed_absence",
    "native_refresh_contract", "regular_sync_create", "regular_sync_modify",
    "regular_sync_expired_delete", "regular_sync_anniversary",
    "readonly_native_write_rejections", "readonly_sync_create_preserves_identity",
    "readonly_sync_modify_preserves_edit", "readonly_sync_delete_preserves_tombstone",
    "inventory_native_discovery", "inventory_selected_readonly_baseline",
    "ebook_native_create_and_readback", "ebook_native_modify_and_readback",
    "ebook_native_delete_and_absence",
    "untouched_sources_and_cleanup",
))
PROFILE_DIRS = {
    "HOME": "home", "XDG_CONFIG_HOME": "config", "XDG_DATA_HOME": "data",
    "XDG_CACHE_HOME": "cache", "XDG_RUNTIME_DIR": "runtime",
    "XDG_STATE_HOME": "state",
}


def isolated_environment(root):
    """Keep system runtime files, discard desktop profiles and credentials."""
    # Do not inherit activation sockets, account configuration, Python startup
    # hooks, SSH agents, proxy credentials or plugin search paths from a desktop.
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8",
           "LC_ALL": "C.UTF-8", "TZ": "UTC", "PYTHONDONTWRITEBYTECODE": "1",
           "PYTHONNOUSERSITE": "1", "GSETTINGS_BACKEND": "memory",
           "GIO_USE_VFS": "local", "NO_AT_BRIDGE": "1"}
    for key, name in PROFILE_DIRS.items():
        directory = root / name
        directory.mkdir(mode=0o700)
        env[key] = str(directory)
    # Source-registry configuration is private. System data remains necessary
    # for installed D-Bus service files, GTK schemas and EDS builtin local-stub.
    config_dirs = root / "config-dirs"
    config_dirs.mkdir(mode=0o700)
    env["XDG_CONFIG_DIRS"] = str(config_dirs)
    env["XDG_DATA_DIRS"] = "/usr/local/share:/usr/share"
    env["MAGNOLIE_EDS_PROBE_ROOT"] = str(root)
    env["MAGNOLIE_EDS_PROBE_ISOLATED"] = "1"
    env["DBUS_SYSTEM_BUS_ADDRESS"] = "unix:path=" + str(root / "runtime/no-system-bus")
    env["SSH_AUTH_SOCK"] = str(root / "runtime/no-ssh-agent")
    env["GNOME_KEYRING_CONTROL"] = str(root / "runtime/no-keyring")
    env["KRB5CCNAME"] = "FILE:" + str(root / "runtime/no-kerberos-cache")
    return env


def _process_group_handles(group, root):
    """Open PID handles only for this launcher's own Linux session/group."""
    handles = []
    marker = b"MAGNOLIE_EDS_PROBE_ROOT=" + os.fsencode(root)
    try:
        for path in Path("/proc").iterdir():
            if not path.name.isdecimal():
                continue
            try:
                fields = (path / "stat").read_text().rsplit(")", 1)[1].split()
                if fields[0] == "Z" or int(fields[2]) != group or int(fields[3]) != group:
                    continue
                handle = os.pidfd_open(int(path.name))
            except (FileNotFoundError, ProcessLookupError):
                continue
            try:
                if path.stat().st_uid != os.getuid():
                    raise RuntimeError("Private process group has another owner")
                if marker not in (path / "environ").read_bytes().split(b"\0"):
                    raise RuntimeError("Private process group lost its fixture identity")
                handles.append(handle)
            except (FileNotFoundError, ProcessLookupError):
                os.close(handle)
            except BaseException:
                os.close(handle)
                raise
        return handles
    except BaseException:
        for handle in handles:
            os.close(handle)
        raise


def stop_private_processes(group, root):
    """Stop owned service processes by PID handles, never by daemon name."""
    handles = _process_group_handles(group, root)
    try:
        for handle in handles:
            try:
                signal.pidfd_send_signal(handle, signal.SIGTERM)
            except ProcessLookupError:
                pass
        deadline = time.monotonic() + 2
        pending = list(handles)
        while pending and time.monotonic() < deadline:
            ready, _, _ = select.select(pending, [], [], max(0, deadline - time.monotonic()))
            pending = [handle for handle in pending if handle not in ready]
        for handle in pending:
            try:
                signal.pidfd_send_signal(handle, signal.SIGKILL)
            except ProcessLookupError:
                pass
        deadline = time.monotonic() + 2
        while pending and time.monotonic() < deadline:
            ready, _, _ = select.select(pending, [], [], max(0, deadline - time.monotonic()))
            pending = [handle for handle in pending if handle not in ready]
        return not pending
    finally:
        for handle in handles:
            os.close(handle)


def owned_processes_remain(root):
    """Detect, but do not kill, a service that escaped the private group."""
    marker = b"MAGNOLIE_EDS_PROBE_ROOT=" + os.fsencode(root)
    for path in Path("/proc").iterdir():
        if not path.name.isdecimal():
            continue
        try:
            if path.stat().st_uid != os.getuid():
                continue
            fields = (path / "stat").read_text().rsplit(")", 1)[1].split()
            if fields[0] == "Z":
                continue
            if marker in (path / "environ").read_bytes().split(b"\0"):
                return True
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    return False


def native_result_passes(result):
    """A blocked/skipped/empty test set cannot satisfy the native gate."""
    if not isinstance(result, dict):
        return False
    cases = result.get("cases")
    cleanup = result.get("cleanup")
    if (result.get("scope") != NATIVE_SCOPE or result.get("status") != "passed"
            or not isinstance(cases, list) or not cases or not isinstance(cleanup, dict)
            or cleanup.get("sources_removed") is not True):
        return False
    if any(not isinstance(case, dict) or case.get("status") != "passed"
           or not isinstance(case.get("name"), str) for case in cases):
        return False
    names = {case["name"] for case in cases}
    return len(names) == len(cases) and REQUIRED_CASES <= names


def run_probe(probe=PROBE, timeout=180, interpreter=None):
    if not 0 < timeout <= 180:
        raise ValueError("timeout must be greater than zero and at most 180 seconds")
    probe = Path(probe).resolve()
    result = {"schema": "magnolie-eds-native-runner-v1", "issue": 156,
              "scope": "isolated-native-eds-fixtures", "status": "blocked",
              "cloud_provider_acceptance": False,
              "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    if not probe.is_file():
        result["reason"] = "native_probe_missing"
        return result, 2
    result["probe_sha256"] = hashlib.sha256(probe.read_bytes()).hexdigest()
    result["product_sha256"] = hashlib.sha256(PRODUCT.read_bytes()).hexdigest()
    dbus = shutil.which("dbus-run-session", path="/usr/bin:/bin")
    if not dbus or not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
        result["reason"] = "private_dbus_or_linux_process_handles_unavailable"
        return result, 2
    root = Path(tempfile.mkdtemp(prefix="magnolie-eds-156-"))
    root.chmod(0o700)
    process = None
    cleaned = False
    started = time.monotonic()
    try:
        env = isolated_environment(root)
        output = root / "native-result.json"
        with (root / "stdout.log").open("wb") as stdout, (root / "stderr.log").open("wb") as stderr:
            process = subprocess.Popen(
                [dbus, "--", interpreter or sys.executable, "-B", str(probe),
                 "--output", str(output)], cwd=root, env=env,
                stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                start_new_session=True)
            try:
                code = process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                result.update(status="failed", reason="native_probe_timeout")
                code = None
            finally:
                cleaned = stop_private_processes(process.pid, root)
                if cleaned and process.poll() is None:
                    process.wait(timeout=5)
        result["child_exit_code"] = code
        for label in ("stdout", "stderr"):
            data = (root / (label + ".log")).read_bytes()
            # Logs contain only this fresh fixture. Keep diagnostics bounded.
            result[label + "_sha256"] = hashlib.sha256(data).hexdigest()
            result[label + "_tail"] = data[-16000:].decode("utf-8", errors="replace")
        if output.is_file() and output.stat().st_size <= 1024 * 1024:
            try:
                native = json.loads(output.read_text(encoding="utf-8"))
                if not isinstance(native, dict):
                    raise ValueError("not an object")
                result["native"] = native
            except (ValueError, UnicodeError):
                result.update(status="failed", reason="invalid_native_evidence")
        else:
            if code == 127:
                result.update(status="blocked", reason="private_session_could_not_start")
            else:
                result.setdefault("reason", "native_evidence_missing_or_oversized")
                result["status"] = "failed"
        native = result.get("native", {})
        if "reason" not in result:
            if code == 0 and native_result_passes(native):
                if all(native.get(key) == result[key] for key in ("product_sha256", "probe_sha256")):
                    result["status"] = "passed"
                else:
                    result.update(status="failed", reason="native_source_binding_mismatch")
            elif code == 2 and native.get("status") == "blocked":
                result.update(status="blocked", reason="native_prerequisites_unavailable")
            else:
                result.update(status="failed", reason="native_gate_not_satisfied")
    except Exception as error:
        result.update(status="failed", reason="runner_failure", error_type=type(error).__name__)
    finally:
        if process is not None and not cleaned:
            try:
                cleaned = stop_private_processes(process.pid, root)
                if cleaned and process.poll() is None:
                    process.wait(timeout=5)
            except Exception:
                cleaned = False
        elif process is None:
            cleaned = True
        if cleaned and owned_processes_remain(root):
            # A daemon detached from the owned session. Preserve its fixture
            # for diagnosis instead of deleting a live tree or broadening kill.
            cleaned = False
        result["private_processes_stopped"] = cleaned
        if cleaned:
            try:
                shutil.rmtree(root)
                result["fixture_directory_removed"] = True
            except OSError:
                result["fixture_directory_removed"] = False
        else:
            result["fixture_directory_removed"] = False
        if not result["fixture_directory_removed"]:
            result.update(status="failed", reason="fixture_cleanup_incomplete",
                          retained_fixture_root=str(root))
        result["duration_seconds"] = round(time.monotonic() - started, 3)
    return result, {"passed": 0, "failed": 1, "blocked": 2}[result["status"]]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="Fresh JSON evidence file")
    parser.add_argument("--timeout", type=float, default=180)
    args = parser.parse_args(argv)
    if args.output.exists() or args.output.is_symlink():
        parser.error("The evidence file already exists; choose a fresh output file")
    if not 0 < args.timeout <= 180:
        parser.error("--timeout must be greater than zero and at most 180")
    result, code = run_probe(timeout=args.timeout)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as target:
        json.dump(result, target, indent=2, sort_keys=True)
        target.write("\n")
    print(json.dumps({"status": result["status"], "reason": result.get("reason"),
                      "native_cases": len(result.get("native", {}).get("cases", []))}))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
