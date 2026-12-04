"""Verify that a private Intel return covers the unchanged host-test inputs."""
import hashlib
import json
from pathlib import Path
import re
import sys
import tarfile


PACKAGE_FILES = {
    "Magnolie-Organizer-macOS-Beta/tools/build_dev.py",
    "Magnolie-Organizer-macOS-Beta/tests/test_build_dev.py",
}
HOST_ENVIRONMENT = ("system", "architecture", "kernelRelease", "pageBytes", "apple")
PROOF_FIELDS = ("format", "gitObjectFormat", "referenceDesktopCommit", "referenceDesktopTag", "sourcePolicy")
MAX_BYTES = 32 * 1024 * 1024
LIVE_TEST = "BetaCoreTests.HolidayServiceTests/testLivePublicHolidayServiceWhenRequested"
XCTEST = "Test Case '-[BetaCoreTests.HolidayServiceTests testLivePublicHolidayServiceWhenRequested]'"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(archive, reference, source_proof, current_environment, *, release=False):
    match = re.fullmatch(r"([0-9]+):([a-f0-9]{64})", reference)
    require(match is not None, "A prior run ID and exact digest are required.")
    run, digest = match.groups()
    require(archive.stat().st_size <= MAX_BYTES, "The private return exceeds the download limit.")
    with archive.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == digest, "Prior host return checksum differs.")

    with tarfile.open(archive, "r:") as returned:
        members = returned.getmembers()
        names = {member.name for member in members}
        require(len(names) == len(members) and all(member.name == "proof" or (
            member.name.startswith("proof/") and ".." not in Path(member.name).parts
        ) for member in members), "Prior host return has unexpected paths.")

        def proof(name):
            member = returned.getmember(f"proof/{name}")
            require(member.isfile() and 0 < member.size <= MAX_BYTES, f"Invalid prior proof: {name}")
            return returned.extractfile(member).read()

        prior = json.loads(proof("source-preflight.json"))
        environment = json.loads(proof("environment.json"))
        log = proof("build.log").decode(errors="replace")

    for field in PROOF_FIELDS:
        require(prior[field] == source_proof[field], f"Host input policy differs: {field}")
    before, after = prior["sourceFiles"], source_proof["sourceFiles"]
    require(bool(before) and before.keys() == after.keys(), "Host source inventory paths differ.")
    changed = {path for path in before if before[path] != after[path]}
    require(changed <= PACKAGE_FILES, "Host suite inputs differ: " + ", ".join(sorted(changed - PACKAGE_FILES)))
    require(environment["system"] == "Darwin" and environment["architecture"] == "x86_64", "Prior return is not macOS Intel.")
    for field in HOST_ENVIRONMENT:
        require(environment[field] == current_environment[field], f"Native host environment differs: {field}")
    require(current_environment["apple"]["nativeBuildPrerequisitesObserved"] is True, "Native prerequisites are missing.")

    if release:
        failures = re.findall(r"^Test Case .* failed \([0-9.]+ seconds\)\.$", log, re.M)
        require(len(failures) == 1 and failures[0].startswith(XCTEST + " failed ("),
                "The live holiday case must be the only failed XCTest.")
        require(re.search(r'^.*HolidayService\.swift:\d+: error: -\[BetaCoreTests\.HolidayServiceTests '
                          r'testLivePublicHolidayServiceWhenRequested\] : failed: caught error: "timeout"$', log, re.M),
                "The live case did not report the confirmed network timeout.")
        require(re.search(r"^Build complete! \([0-9.]+s\)$", log, re.M) and
                re.search(r"^Test Suite 'All tests' failed at [^\n]+\n[ \t]+Executed 560 tests, with 6 tests skipped and "
                          r"1 failure \(1 unexpected\)", log, re.M) and
                re.search(r"^macOS Beta build blocked: Command '\['swift', 'test', '-c', 'release', "
                          r".*'--skip-build'\]' returned non-zero exit status 1\.$", log, re.M),
                "The complete optimized suite did not return its expected final summary.")
        require(not re.search(r"^.*: error: (?!-\[BetaCoreTests\.HolidayServiceTests "
                              r"testLivePublicHolidayServiceWhenRequested\])", log, re.M),
                "The optimized suite reported another error.")
        return {
            "schema": 1, "scope": "macos-intel-release-suite-live-timeout", "priorRun": int(run),
            "priorAttempt": 1, "priorEvidenceSha256": digest, "priorCommit": prior["portCommit"],
            "portCommit": source_proof["portCommit"], "changedPackagePaths": sorted(changed),
            "failedTest": LIVE_TEST, "tests": 560, "skipped": 6, "passed": 553,
        }

    summary = re.findall(r"^Ran ([0-9]+) tests in ([0-9.]+)s\n\nOK \(skipped=([0-9]+)\)\n", log, re.M)
    require(len(summary) == 1 and summary[0][0] == "39" and summary[0][2] == "1",
            "The prior Intel host suite has no complete passing summary.")
    require("macOS Beta host UI: 831 assertions passed." in log and
            "Executed 560 tests, with 5 tests skipped and 0 failures" in log,
            "The prior Intel host suite is missing native Swift or Web assertions.")
    return {
        "schema": 1, "scope": "macos-intel-host-suite-only", "priorRun": int(run), "priorAttempt": 1,
        "priorEvidenceSha256": digest, "priorCommit": prior["portCommit"], "portCommit": source_proof["portCommit"],
        "changedPackagePaths": sorted(changed), "hostTests": 39, "hostSkipped": 1, "priorHostSeconds": float(summary[0][1]),
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("reference")
    parser.add_argument("source", type=Path)
    parser.add_argument("environment", type=Path)
    parser.add_argument("--release", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.archive, args.reference, json.loads(args.source.read_text()),
                                json.loads(args.environment.read_text()), release=args.release), indent=2))
    except (OSError, ValueError, KeyError, tarfile.TarError) as error:
        raise SystemExit(f"Cannot resume the Intel release phase: {error}") from error
