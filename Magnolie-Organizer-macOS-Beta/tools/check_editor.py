#!/usr/bin/env python3
"""Test live projected editor records; optionally feed the same records to actual Swift core tests."""
import argparse
import json
import os
import re
import signal
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from project_ui import BETA, inputs, inventory, project
from project_import_helper import canonical_temporary_root


JS_TIMEOUT = 120
BUILD_TIMEOUT = 300
TEST_TIMEOUT = 270
# The host also projects the UI, verifies its inputs and reaps timed-out children.
HOST_TIMEOUT = JS_TIMEOUT + BUILD_TIMEOUT + TEST_TIMEOUT + 60


def technical_swift_tail(output):
    lines = []
    for line in output.splitlines():
        match = re.search(r"Test (?:Case|Suite) '[A-Za-z0-9_. +\[\]-]+' (?:started|passed|failed)(?: \([0-9.]+ seconds\))?", line)
        if match:
            lines.append(match.group())
        progress = re.search(r'^\s*(\[\d+/\d+\]) (Compiling|Emitting module|Linking|Writing|Write)\b', line)
        if progress:
            lines.append(progress.group().strip())
        phase = re.search(r'Native print phase: (?:starting|fixture|loading|layout|appkit-print|appkit-returned|unknown)\b', line)
        if phase:
            lines.append(phase.group())
    return '\n'.join(lines[-24:])[-4096:]


def run_swift(command, env, *, timeout=TEST_TIMEOUT, check=True):
    phase = command[1]
    started = time.monotonic()
    zone = env.get('TZ', 'system')
    print(f'Swift {phase} started (TZ={zone}, limit={timeout}s)', flush=True)
    with tempfile.TemporaryFile(mode='w+b') as output:
        child = subprocess.Popen(command, cwd=BETA, env=env, stdout=output,
                                 stderr=subprocess.STDOUT, text=True, start_new_session=True)
        try:
            code = child.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(child.pid, sig)  # Session/group created above; never a name lookup.
                except ProcessLookupError:
                    pass
                try:
                    child.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    pass
                # Still signal the created group after its leader exits: an
                # owned WebKit/test grandchild must not survive an early TERM.
            output.flush(); output.seek(0, os.SEEK_END)
            output.seek(max(0,output.tell()-65536))
            tail = technical_swift_tail(output.read(65536).decode('utf-8', errors='replace'))
            print(f'SWIFT_{phase.upper()}_TIMEOUT_TECHNICAL TZ={zone} elapsed={time.monotonic() - started:.1f}s\n{tail}', flush=True)
            raise
        output.seek(0)
        print(output.read().decode('utf-8',errors='replace'), end='', flush=True)
        print(f'Swift {phase} finished (TZ={zone}, elapsed={time.monotonic() - started:.1f}s, exit={code})', flush=True)
        result = subprocess.CompletedProcess(command, code)
        if check:
            result.check_returncode()
        return result


def run_swift_suite(swift, scratch, env, *, test_timeout=TEST_TIMEOUT, check_test=True):
    options = ["--scratch-path", str(scratch), "--jobs", "2"]
    run_swift([swift, "build", "--build-tests", *options], env, timeout=BUILD_TIMEOUT)
    return run_swift([swift, "test", "--skip-build", *options], env, timeout=test_timeout, check=check_test)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--js-runtime", required=True)
    parser.add_argument("--swift")
    parser.add_argument("--swift-scratch-path", type=Path, help="Share compiled tests within one host run")
    parser.add_argument("--probe", action="store_true", help="Report original behavior without reminder assertions")
    args = parser.parse_args()
    snapshot = inputs()
    with tempfile.TemporaryDirectory(prefix="macOS-Beta-editor-") as temp:
        root = canonical_temporary_root(temp)
        project(snapshot, root / "UI")
        command = [args.js_runtime]
        if Path(args.js_runtime).name == "deno":
            command += ["run", "--unstable-detect-cjs", "--cached-only", "--allow-read", "--allow-env", "--allow-sys"]
        command += ["tests/editor_regressions.mjs", str(root / "UI")]
        if args.probe:
            command += ["--probe"]
        result = subprocess.run(command, cwd=BETA, capture_output=True, text=True, timeout=JS_TIMEOUT)
        if result.stderr:
            print(result.stderr, file=sys.stderr)
        if result.returncode:
            raise SystemExit(result.returncode)
        records = json.loads(result.stdout)
        fixture = root / "editor-records.json"
        fixture.write_text(json.dumps(records) + "\n")
        summary = {"appointments": len(records["cases"]), "tasks": len(records["tasks"])}
        summary.update({"earlyOnlyCallbacks": records["earlyOnlyCallbacks"]} if args.probe else {"checks": records["checks"]})
        print("Actual current editor: " + json.dumps(summary), flush=True)
        if args.swift:
            env = dict(os.environ, MACOS_BETA_EDITOR_FIXTURES=str(fixture), MACOS_BETA_UI_PATH=str(root / "UI"))
            run_swift_suite(args.swift, args.swift_scratch_path or root / "swift-build", env)
        if inventory(inputs()) != inventory(snapshot):
            raise RuntimeError("Desktop sources changed during the editor tests; rerun against current sources.")


if __name__ == "__main__":
    main()
