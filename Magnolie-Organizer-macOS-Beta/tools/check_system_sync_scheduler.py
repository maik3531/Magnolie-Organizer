#!/usr/bin/env python3
"""Compile and execute the unchanged portable system-sync scheduler/admission XCTest sources.

This checks the two Foundation state machines only. It does not compile or run
AppKit, WKWebView, the transaction ledger, EventKit or Contacts, and uses no Apple
API stubs. A successful JSON receipt is written only after both Swift phases and
the source-integrity checks pass.
"""
import argparse
from contextlib import redirect_stdout
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

from check_editor import run_swift
from project_ui import BETA
from project_import_helper import canonical_temporary_root


BUILD_TIMEOUT = 300
TEST_TIMEOUT = 120
SOURCE_PATHS = (
    "Sources/BetaCore/SystemAccountSyncScheduler.swift",
    "Sources/BetaCore/SystemAccountSyncAdmission.swift",
    "Tests/BetaCoreTests/SystemAccountSyncSchedulerTests.swift",
    "Tests/BetaCoreTests/SystemAccountSyncAdmissionTests.swift",
)
MANIFEST = """// swift-tools-version: 5.9
import PackageDescription
let package = Package(name: "SystemSyncSchedulerPortableCheck", targets: [
    .target(name: "BetaCore"),
    .testTarget(name: "BetaCoreTests", dependencies: ["BetaCore"])
])
"""


class RecordedOutput:
    """Keep the original Swift output visible while validating actual XCTest cases."""
    def __init__(self, stream):
        self.stream = stream
        self.buffer = io.StringIO()

    def write(self, text):
        self.buffer.write(text)
        return self.stream.write(text)

    def flush(self):
        self.stream.flush()


def hashes(values):
    return {path: hashlib.sha256(data).hexdigest() for path, data in values.items()}


def source_bytes(root):
    return {relative: (root / relative).read_bytes() for relative in SOURCE_PATHS}


def verify_xctest(source, output):
    expected = {}
    for path, data in source.items():
        if not path.startswith("Tests/"):
            continue
        suite = Path(path).stem
        names = re.findall(r"^\s*func\s+(test[A-Za-z0-9_]+)\s*\(", data.decode("utf-8"), re.M)
        if not names or len(names) != len(set(names)):
            raise RuntimeError("Missing or ambiguous XCTest methods in " + path)
        expected[suite] = set(names)

    observed = {suite: set() for suite in expected}
    for identity, outcome in re.findall(r"Test Case '([^']+)' (passed|failed|skipped)\b", output):
        # Linux: Class.testName; macOS: -[BetaCoreTests.Class testName].
        match = re.search(r"(SystemAccountSync(?:Scheduler|Admission)Tests)[. ](test[A-Za-z0-9_]+)\]?$", identity)
        if match is None:
            continue
        suite, method = match.groups()
        if outcome != "passed" or method in observed[suite]:
            raise RuntimeError("XCTest did not pass exactly once: " + identity)
        observed[suite].add(method)
    if observed != expected:
        raise RuntimeError("Swift did not execute every original scheduler/admission XCTest method.")
    return [{"name": suite, "passed": len(names), "cases": sorted(names)}
            for suite, names in sorted(observed.items())]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--swift", help="Swift executable; defaults to swift on PATH")
    parser.add_argument("--output", type=Path, help="Write the successful portable-check JSON receipt here")
    args = parser.parse_args()
    swift = shutil.which(args.swift or "swift")
    if swift is None:
        parser.error("Swift was not found; supply --swift with an installed Swift executable.")
    if args.output and args.output.resolve() in {(BETA / path).resolve() for path in SOURCE_PATHS}:
        parser.error("The receipt must not replace a source or XCTest file.")

    source = source_bytes(BETA)
    before = hashes(source)
    env = dict(os.environ)
    version = subprocess.run([swift, "--version"], capture_output=True, text=True,
                             env=env, check=True, timeout=15).stdout.strip()
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="magnolie-system-sync-scheduler-") as temporary:
        package = canonical_temporary_root(temporary)
        for relative, data in source.items():
            destination = package / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
        (package / "Package.swift").write_text(MANIFEST, encoding="utf-8")
        copied_before = hashes(source_bytes(package))
        if copied_before != before:
            raise RuntimeError("The portable Swift package differs from the original sources.")

        options = ["--package-path", str(package), "--jobs", "2"]
        run_swift([swift, "build", "--build-tests", *options], env, timeout=BUILD_TIMEOUT)
        recorded = RecordedOutput(sys.stdout)
        with redirect_stdout(recorded):
            run_swift([swift, "test", "--skip-build", *options], env, timeout=TEST_TIMEOUT)
        test_output = recorded.buffer.getvalue()
        suites = verify_xctest(source, test_output)
        copied_after = hashes(source_bytes(package))

    after = hashes(source_bytes(BETA))
    if before != after or before != copied_after:
        raise RuntimeError("Scheduler/admission sources changed during validation; rerun against the current source.")
    receipt = {
        "check": "macos-system-sync-portable-scheduler-admission",
        "passed": True,
        "finishedUTC": datetime.now(timezone.utc).isoformat(),
        "scope": "Unchanged portable Foundation scheduler/admission production sources and their XCTest cases",
        "nativeMacExecution": False,
        "appleAPIStubs": False,
        "swiftVersion": version,
        "buildTimeoutSeconds": BUILD_TIMEOUT,
        "testTimeoutSeconds": TEST_TIMEOUT,
        "elapsedSeconds": round(time.monotonic() - started, 3),
        "suites": suites,
        "passedTests": sum(suite["passed"] for suite in suites),
        "sourceSHA256Before": before,
        "sourceSHA256After": after,
        "copiedSourceSHA256Before": copied_before,
        "copiedSourceSHA256After": copied_after,
        "testOutputSHA256": hashlib.sha256(test_output.encode("utf-8")).hexdigest(),
        "runnerSHA256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "processRunnerSHA256": hashlib.sha256((BETA / "tools/check_editor.py").read_bytes()).hexdigest(),
    }
    encoded = json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=args.output.parent,
                                         prefix=args.output.name + ".", suffix=".tmp", delete=False) as pending:
            pending.write(encoded)
            pending_path = Path(pending.name)
        try:
            pending_path.replace(args.output)
        finally:
            pending_path.unlink(missing_ok=True)
    print("Portable scheduler/admission check passed: " + str(receipt["passedTests"]) + " XCTest cases; no native Mac acceptance.", flush=True)
    if not args.output:
        print(encoded, end="")


if __name__ == "__main__":
    main()
