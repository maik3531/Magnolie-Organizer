#!/usr/bin/env python3
"""One-shot Linux child supervisor. Process completion is not product acceptance."""
import argparse
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

LOCK_PATH = Path(__file__).resolve().with_name("active-run.lock")
TERMINAL = {"exited", "failed", "timed_out", "interrupted", "start_failed"}
BASE_ENV = {"PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE",
            "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR",
            "DBUS_SESSION_BUS_ADDRESS", "TMPDIR"}


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def host_identity():
    machine = Path("/etc/machine-id").read_bytes().strip()
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    if not machine or not boot:
        raise RuntimeError("Reliable Linux host/boot identity is unavailable")
    return {"hostname": socket.gethostname(), "machine_id_sha256": hashlib.sha256(machine).hexdigest(),
            "boot_id": boot}


def proc_info(pid):
    try:
        fields = Path(f"/proc/{int(pid)}/stat").read_text().rsplit(")", 1)[1].split()
        return {"pid": int(pid), "start_ticks": int(fields[19]), "state": fields[0],
                "pgrp": int(fields[2]), "session": int(fields[3])}
    except (OSError, ValueError, IndexError, TypeError):
        return None


def identity(pid):
    value = proc_info(pid)
    if value is None:
        raise RuntimeError(f"Cannot read process identity for PID {pid}")
    return {"pid": value["pid"], "start_ticks": value["start_ticks"]}


def alive(expected):
    if not isinstance(expected, dict):
        return False
    value = proc_info(expected.get("pid"))
    return bool(value and value["start_ticks"] == expected.get("start_ticks")
                and value["state"] not in {"Z", "X"})


def atomic_json(path, data):
    fd, temporary = tempfile.mkstemp(prefix=".state-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def inspect(output_dir):
    try:
        state = json.loads((Path(output_dir) / "state.json").read_text())
        current = host_identity()
        result = {"status": "unknown", "recorded_status": state.get("status"),
                  "product_acceptance": "not_assessed", "process_completion_only": True,
                  "state": state}
        recorded_host = state.get("host")
        if not isinstance(recorded_host, dict) or any(not recorded_host.get(k) for k in current):
            result["reason"] = "missing_host_identity"
        elif any(recorded_host[k] != current[k] for k in ("hostname", "machine_id_sha256")):
            result["reason"] = "different_host"
        elif recorded_host["boot_id"] != current["boot_id"]:
            result.update(status="interrupted", reason="different_boot")
        elif state.get("status") in TERMINAL:
            if state.get("ended_utc") and isinstance(state.get("elapsed_seconds"), (int, float)):
                result.update(status=state["status"], reason="recorded_process_end_only")
            else:
                result["reason"] = "incomplete_end_record"
        else:
            supervisor_alive = alive(state.get("supervisor"))
            child_alive = alive(state.get("child"))
            result.update(supervisor_alive=supervisor_alive, child_alive=child_alive)
            age = (time.monotonic_ns() - state["updated_monotonic_ns"]) / 1e9
            if not supervisor_alive:
                result.update(status="interrupted", reason="supervisor_missing_or_pid_reused")
            elif age < 0 or age > max(5.0, 3 * state["heartbeat_seconds"]):
                result["reason"] = "stale_or_invalid_heartbeat"
            elif state.get("status") == "starting" and not state.get("child"):
                result.update(status="starting", reason="verified_supervisor_starting")
            elif not child_alive:
                result.update(status="interrupted", reason="child_missing_or_pid_reused")
            elif state.get("status") == "running":
                result.update(status="running", reason="host_boot_and_both_process_identities_verified")
                result["observed_elapsed_seconds"] = (time.monotonic_ns() - state["started_monotonic_ns"]) / 1e9
            else:
                result["reason"] = "unrecognized_state"
        return result
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        return {"status": "unknown", "reason": f"unreadable_or_invalid_state: {type(error).__name__}",
                "product_acceptance": "not_assessed", "process_completion_only": True}


def load_config(path):
    config = json.loads(Path(path).read_text())
    required = {"argv", "cwd", "env_delta", "output_dir", "source_sha", "patch_sha", "timeout_seconds"}
    allowed = required | {"heartbeat_seconds", "grace_seconds"}
    if not isinstance(config, dict) or not required <= config.keys() or config.keys() - allowed:
        raise ValueError("Missing required or unknown configuration keys")
    if not isinstance(config["argv"], list) or not config["argv"] or any(
            not isinstance(a, str) or "\0" in a for a in config["argv"]):
        raise ValueError("argv must be a nonempty array of strings")
    if not Path(config["argv"][0]).is_absolute():
        raise ValueError("argv[0] must be an explicit absolute executable path")
    for key in ("source_sha", "patch_sha"):
        if not isinstance(config[key], str) or not re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", config[key]):
            raise ValueError(f"{key} must be an explicit 40- or 64-digit hexadecimal digest")
    if not isinstance(config["env_delta"], dict):
        raise ValueError("env_delta must be an object")
    for key, value in config["env_delta"].items():
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key) or (value is not None and not isinstance(value, str)):
            raise ValueError("Invalid environment delta")
        if re.search(r"TOKEN|PASSWORD|PASSWD|SECRET|COOKIE|CREDENTIAL|PRIVATE_KEY|API_KEY", key, re.I):
            raise ValueError("Credential environment variables are not accepted")
        if value is not None and "\0" in value:
            raise ValueError("Environment values cannot contain NUL")
    for key, default in (("heartbeat_seconds", 10.0), ("grace_seconds", 5.0)):
        config.setdefault(key, default)
    for key in ("timeout_seconds", "heartbeat_seconds", "grace_seconds"):
        value = config[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"{key} must be positive and finite")
    if config["grace_seconds"] > 60:
        raise ValueError("grace_seconds must not exceed 60 seconds")
    for key in ("cwd", "output_dir"):
        if not isinstance(config[key], str) or not Path(config[key]).is_absolute():
            raise ValueError(f"{key} must be an absolute path")
        config[key] = str(Path(config[key]).resolve())
    if not Path(config["cwd"]).is_dir() or not Path(config["output_dir"]).parent.is_dir():
        raise ValueError("cwd and output_dir parent must already exist")
    return config


def own_group_members(child):
    """The new session/PGID stays reserved while any of its members remain."""
    leader = proc_info(child["pid"])
    if leader and leader["start_ticks"] != child["start_ticks"]:
        return []
    members = []
    for entry in Path("/proc").iterdir():
        if entry.name.isdecimal():
            process = proc_info(entry.name)
            if (process and process["pgrp"] == child["pid"] and process["session"] == child["pid"]
                    and process["start_ticks"] >= child["start_ticks"] and process["state"] not in {"Z", "X"}):
                members.append(process)
    return members


def cleanup_group(process, child, grace):
    if not child or not own_group_members(child):
        return
    try:
        os.killpg(child["pid"], signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline:
        process.poll()
        if not own_group_members(child):
            return
        time.sleep(0.05)
    if own_group_members(child):
        try:
            os.killpg(child["pid"], signal.SIGKILL)
        except ProcessLookupError:
            pass


def run(config):
    output = Path(config["output_dir"])
    if output.exists():
        raise FileExistsError("Existing output directory is never reused")
    host = host_identity()
    lock_fd = os.open(LOCK_PATH, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    process = child = None
    state = None
    old_handlers = {}
    received = []
    try:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Another supervisor run is active") from None
        previous = os.read(lock_fd, 65536)
        if previous:
            record = json.loads(previous)
            old_state = inspect(record["output_dir"])
            old_host = old_state.get("state", {}).get("host")
            old_child = old_state.get("state", {}).get("child")
            if old_host == host and alive(old_child):
                raise RuntimeError("A previous child is still active; no duplicate launch")
            if old_state["status"] == "unknown":
                raise RuntimeError("Previous run cannot be verified; inspect it before another launch")
            if old_state.get("recorded_status") not in TERMINAL:
                raise RuntimeError("Previous run has no recorded end; no automatic restart or new launch")
        output.mkdir(mode=0o700)
        state = {"schema": 1, "status": "starting", "host": host,
                 "supervisor": identity(os.getpid()), "child": None,
                 "started_utc": utc_now(), "started_monotonic_ns": time.monotonic_ns(),
                 "source_sha": config["source_sha"], "patch_sha": config["patch_sha"],
                 "argv": config["argv"], "cwd": config["cwd"], "output_dir": str(output),
                 "timeout_seconds": config["timeout_seconds"], "heartbeat_seconds": config["heartbeat_seconds"],
                 "product_acceptance": "not_assessed", "launch_count": 0}

        def save():
            state["updated_utc"] = utc_now()
            state["updated_monotonic_ns"] = time.monotonic_ns()
            state["elapsed_seconds"] = (state["updated_monotonic_ns"] - state["started_monotonic_ns"]) / 1e9
            atomic_json(output / "state.json", state)

        save()
        os.lseek(lock_fd, 0, os.SEEK_SET)
        os.ftruncate(lock_fd, 0)
        os.write(lock_fd, json.dumps({"output_dir": str(output)}).encode())
        os.fsync(lock_fd)
        for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            old_handlers[signum] = signal.signal(signum, lambda value, frame: received.append(value) if not received else None)
        environment = {key: value for key, value in os.environ.items() if key in BASE_ENV}
        for key, value in config["env_delta"].items():
            if value is None:
                environment.pop(key, None)
            else:
                environment[key] = value
        try:
            with (output / "stdout.log").open("xb") as stdout, (output / "stderr.log").open("xb") as stderr:
                process = subprocess.Popen(config["argv"], cwd=config["cwd"], env=environment,
                                           stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                                           start_new_session=True, close_fds=True, shell=False)
                child = identity(process.pid)
                state.update(child=child, status="running", launch_count=1)
                save()
                last_saved = time.monotonic()
                outcome = None
                while process.poll() is None:
                    if received:
                        outcome = "interrupted"
                        state["supervisor_signal"] = received[0]
                        break
                    if (time.monotonic_ns() - state["started_monotonic_ns"]) / 1e9 >= config["timeout_seconds"]:
                        outcome = "timed_out"
                        break
                    if time.monotonic() - last_saved >= config["heartbeat_seconds"]:
                        save()
                        last_saved = time.monotonic()
                    time.sleep(min(0.1, config["heartbeat_seconds"]))
                if received and outcome is None:
                    outcome = "interrupted"
                    state["supervisor_signal"] = received[0]
                cleanup_group(process, child, config["grace_seconds"])
                returncode = process.wait(timeout=config["grace_seconds"] + 1)
                state.update(status=outcome or ("exited" if returncode == 0 else "interrupted" if returncode < 0 else "failed"),
                             returncode=returncode, ended_utc=utc_now(), ended_monotonic_ns=time.monotonic_ns())
                save()
                return 124 if outcome == "timed_out" else 128 + received[0] if received else 0 if returncode == 0 else 1
        except BaseException as error:
            if process is not None:
                cleanup_group(process, child, config["grace_seconds"])
                process.wait(timeout=config["grace_seconds"] + 1)
            state.update(status="start_failed" if process is None else "interrupted",
                         failure_type=type(error).__name__, returncode=process.returncode if process else None,
                         ended_utc=utc_now(), ended_monotonic_ns=time.monotonic_ns())
            save()
            raise
    finally:
        for signum, handler in old_handlers.items():
            signal.signal(signum, handler)
        os.close(lock_fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "inspect"))
    parser.add_argument("path", help="JSON config for run; output directory for inspect")
    args = parser.parse_args()
    if args.action == "inspect":
        print(json.dumps(inspect(args.path), ensure_ascii=False, indent=2))
        return 0
    try:
        return run(load_config(args.path))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Supervisor refused/failed: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
