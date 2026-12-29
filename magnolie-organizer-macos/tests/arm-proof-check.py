#!/usr/bin/env python3
"""#458: verify a fresh APP458 file and the raw, filtered macOS XCTest log."""

import json
import os
import re
import stat
import sys


def require(condition):
    if not condition:
        raise ValueError


def regular_file(path):
    require(os.path.isabs(path) and stat.S_ISREG(os.lstat(path).st_mode))
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    stream = open(path, "rb", opener=lambda name, _: os.open(name, flags))
    if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
        stream.close()
        raise ValueError
    return stream


def unique_object(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def fields(obj, *names):
    require(type(obj) is dict and obj.keys() == set(names))


def positive_int(value):
    require(type(value) is int and 0 < value <= 2**63 - 1)


def read_proof(path):
    with regular_file(path) as stream:
        size = os.fstat(stream.fileno()).st_size
        require(0 < size <= 4096)
        raw = stream.read(4097)
        require(len(raw) == size)

    proof = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    fields(proof, "comparison", "points", "saves", "strictReopen")
    positive_int(proof["points"])
    positive_int(proof["saves"])
    require(proof["points"] >= 3 and proof["strictReopen"] is True)

    comparison = proof["comparison"]
    counts = ("width", "height", "pointCount", "channelsPerComparison")
    fields(comparison, *counts, "redo", "freshRedo")
    for key in counts:
        positive_int(comparison[key])
    require(comparison["pointCount"] == proof["points"])
    require(comparison["channelsPerComparison"] ==
            comparison["width"] * comparison["height"] * 4)
    for phase in ("redo", "freshRedo"):
        checks = comparison[phase]
        fields(checks, "bitmapEqual", "modelEqual", "pngEqual", "rgbaEqual")
        require(all(value is True for value in checks.values()))
    return proof


CASE = ("Test Case '-[BetaCoreTests.NativeDomainAcceptanceTests "
        "testActualHealthCustomDrawingDurableSaveAndReopen]'")
SECONDS = r"[0-9]+(?:\.[0-9]+)?"
PASSED = re.compile(re.escape(CASE) + rf" passed \({SECONDS} seconds\)\.")
TOTAL = re.compile(
    r"Executed 1 test, with 0 failures \(0 unexpected\)"
    rf"(?: in {SECONDS} \({SECONDS}\) seconds)?"
)
BAD = re.compile(
    r"\b(?:skip(?:ped|ping|s)?|XCTSkip\w*|XCTFail\w*|fail(?:ed|ing|ures?)?|"
    r"errors?|fatal|crash(?:ed)?|abort(?:ed)?|cancel(?:led|ed)?|timed out|"
    r"segmentation fault|unexpected signal|no matching test cases|"
    r"no tests found|XCTExpectedFailure|timeout)\b|✘",
    re.IGNORECASE,
)


def check_log(path):
    started = passed = False
    totals = 0
    suites = []
    awaiting_total = False
    with regular_file(path) as stream:
        for raw in stream:
            line = raw.decode("utf-8").strip()
            if line.startswith("APP458 "):
                continue
            # Swift build warnings quote source and may contain the phrase
            # "this is an error in the Swift 6 language mode".
            if not started and not suites and re.match(
                r"(?:[0-9]* *\||.*\.swift:[0-9]+:[0-9]+: (?:warning|note): )", line
            ):
                continue
            # SwiftPM can splice XCTest output into a long diagnostic. Only
            # the XCTest record at the end can count; never parse console JSON.
            if line.startswith("Mac "):
                marker = re.search(r"Test Case |Test Suite |Executed [0-9]", line)
                if marker:
                    require(not BAD.search(line[:marker.start()]))
                    line = line[marker.start():]
            if "Test Case " in line:
                if line == CASE + " started.":
                    require(not started)
                    started = True
                else:
                    require(started and not passed and PASSED.fullmatch(line))
                    passed = True
            elif "Test Suite " in line:
                suite = re.fullmatch(r"Test Suite '([^']+)' (started|passed) at .+", line)
                require(suite and not awaiting_total and not BAD.search(line))
                name, status = suite.groups()
                if status == "started":
                    require(not started and name not in suites)
                    suites.append(name)
                else:
                    require(passed and suites and suites[-1] == name)
                    suites.pop()
                    awaiting_total = True
            elif re.search(r"\bExecuted\s+[0-9]", line):
                # XCTest repeats the same count for class, bundle and selection.
                require(passed and TOTAL.fullmatch(line))
                require(awaiting_total or (not suites and totals == 0))
                awaiting_total = False
                totals += 1
            else:
                # Only the standalone spell-service diagnostic from the running child.
                if started and not passed and re.fullmatch(
                    r"Mac domain owned-probe output: [0-9]{4}-[0-9]{2}-[0-9]{2} "
                    r"[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3} DomainsNativeProbe\[[0-9]+:[0-9]+\] "
                    r"NSSpellServer dataFromGeneratingCandidatesForSelectedRange timed out, index is 0",
                    line,
                ):
                    continue
                require(not BAD.search(line))
                if "Test run with " in line:
                    # Swift Testing may report its own empty run after XCTest.
                    require("Test run with 0 tests passed" in line)
    require(passed and totals and not suites and not awaiting_total)


def main():
    try:
        require(len(sys.argv) == 3)
        proof = read_proof(sys.argv[1])
        check_log(sys.argv[2])
    except (OSError, ValueError, RecursionError):
        return 1
    print("VERIFIEDAPP458 " + json.dumps(proof, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
