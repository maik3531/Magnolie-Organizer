"""Recognize the bundled-handbook XCTest result in native runner output."""
import re


_PASS = re.compile(
    rb"Test Case '-\[BetaCoreTests\.ManualWebKitTests "
    rb"testBundledCanonicalManualLoadsSearchesAndHasNoNativeBridge\]' "
    rb"passed \([0-9]+(?:\.[0-9]+)? seconds\)\."
)


def handbook_test_passed(log):
    return sum(_PASS.fullmatch(line) is not None for line in log.splitlines()) == 1
