#!/usr/bin/env python3
"""Issue #258: reject empty, partial, skipped or failed native XCTest evidence."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import platform
import re
import subprocess


EXPECTED = {
    "RegionalSettingsResponseTests": {
        "testRegionalRequestRequiresItsOwnNonemptyBoundedStringIdentifier",
        "testPositiveReplyFollowsActualCommitAndReopensWithoutChangingAnchors",
        "testValidationFailureReturnsOnlyTheMatchingNegativeReplyAndRetainsFile",
        "testStorageConflictDoesNotProduceSuccessOrReplaceExternallyChangedBytes",
        "testRejectedRequestStillGetsItsValidIdentifierWithoutEchoingInputFields",
        "testUnrelatedValidatedCommandCannotCommitRegionalSettings",
        "testEncryptedCommitUsesTheExistingSessionAndReturnsTheCorrelatedReply",
    },
    "RegionalSettingsWebKitTests": {
        "testRealRegionalRepliesAreCorrelatedWhileMissingAndOldRepliesKeepTheFence",
        "testNativeStorageConflictReturnsCorrelatedFailureWithoutReplacingBook",
    },
}


def inspect_log(text):
    expected = {(suite, case) for suite, cases in EXPECTED.items() for case in cases}
    observed = []
    errors = []
    for name, status in re.findall(r"^Test Case '([^']+)' (passed|failed|skipped)\b", text, re.MULTILINE):
        if name.startswith("-[") and name.endswith("]"):
            parts = name[2:-1].split()
            key = (parts[0].rsplit(".", 1)[-1], parts[1]) if len(parts) == 2 else None
        else:
            parts = name.split(".")
            key = tuple(parts[-2:]) if len(parts) >= 2 else None
        if key not in expected:
            errors.append("Unexpected XCTest case: " + name)
            continue
        observed.append({"suite": key[0], "case": key[1], "status": status})
    counts = Counter((item["suite"], item["case"]) for item in observed)
    for suite, case in sorted(expected):
        if counts[suite, case] != 1:
            errors.append(f"Expected exactly one completed case: {suite}.{case}; observed {counts[suite, case]}")
    if any(item["status"] != "passed" for item in observed):
        errors.append("A regional XCTest failed or was skipped.")
    for suite in EXPECTED:
        if not re.search(r"^Test Suite '(?:BetaCoreTests\.)?" + re.escape(suite) + r"' passed\b", text, re.MULTILINE):
            errors.append("Missing successful suite completion: " + suite)
    if not re.search(r"^\s*Executed 9 tests, with 0 failures \(0 unexpected\)", text, re.MULTILINE):
        errors.append("Missing XCTest summary for exactly 9 tests with 0 failures and no skips.")
    return {"passed": not errors, "expectedTests": len(expected), "observedTests": observed, "errors": errors}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--exit-status", type=Path, required=True)
    parser.add_argument("--expected-commit", required=True)
    parser.add_argument("--expected-arch", choices=["arm64", "x86_64"], required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    raw = args.log.read_bytes()
    result = inspect_log(raw.decode("utf-8", errors="replace"))
    repo = Path(__file__).resolve().parents[2]
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
    status = args.exit_status.read_text().strip()
    for valid, message in [
        (status == "0", "The native Swift test process did not exit successfully."),
        (platform.system() == "Darwin", "Native evidence requires an actual Darwin host."),
        (platform.machine() == args.expected_arch, "Native architecture differs from selected runner."),
        (commit == args.expected_commit, "The tested checkout differs from the selected commit."),
    ]:
        if not valid:
            result["errors"].append(message)
    result.update(passed=not result["errors"], commit=commit, system=platform.system(),
                  architecture=platform.machine(), swiftTestExitStatus=status,
                  logSHA256=hashlib.sha256(raw).hexdigest(), packageAcceptance=False,
                  productionRelease=False)
    with args.output.open("x", encoding="utf-8") as destination:
        destination.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    if not result["passed"]:
        raise SystemExit("Native regional response gate failed: " + "; ".join(result["errors"]))
    print("Issue #258: all 9 named native regional tests passed without skips or failures.")


if __name__ == "__main__":
    main()
