#!/usr/bin/env python3
"""Refs #680: prepare a fresh, synthetic run for the real macOS application.

This command does not start the app, import a book, grant permission or send a
notification. The normal application UI performs those operations afterwards.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import plistlib
import re
import secrets
import shlex
import stat
import subprocess
import sys
import time


BUNDLE_ID = "io.gitlab.maik3531.MagnolieOrganizer.macOSBeta"
CASE_IDS = ("utc-task", "recurring-event", "confidential-control")
PROBE_SOURCES = tuple("Magnolie-Organizer-macOS-Beta/Sources/MacBeta/" + name for name in (
    "ReminderDeliveryProbe.swift", "main.swift", "FileImportHost.swift"))


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field: " + key)
        result[key] = value
    return result


def read_json(path, limit=8 * 1024 * 1024):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("Expected a bounded, regular JSON file.")
    raw = path.read_bytes()
    return json.loads(raw, object_pairs_hook=unique_object,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Non-finite JSON number"))), raw


def utc_stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def make_fixture(run_id, first_due):
    """Two independent alarms, a coincident duplicate, and one silent control."""
    if not re.fullmatch(r"[0-9a-f]{32}", run_id) or type(first_due) is not int or first_due % 60:
        raise ValueError("Fixture needs a fresh hex run ID and a whole UTC minute.")
    cases = [{"id": case, "title": f"M680-{run_id}-{case}",
              "uid": f"M680-{run_id}-{case}@magnolie.test",
              "dueAt": first_due + (60 if case == "recurring-event" else 0),
              "expected": case != "confidential-control"} for case in CASE_IDS]
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Magnolie//Issue 680 probe//EN", "CALSCALE:GREGORIAN"]
    for case in cases:
        event = case["id"] == "recurring-event"
        kind = "VEVENT" if event else "VTODO"
        stamp = utc_stamp(case["dueAt"])
        lines += ["BEGIN:" + kind, "UID:" + case["uid"], "DTSTAMP:" + utc_stamp(first_due - 300),
                  "SUMMARY:" + case["title"], "CLASS:" + ("PUBLIC" if case["expected"] else "CONFIDENTIAL")]
        if event:
            lines += ["DTSTART:" + stamp, "DTEND:" + utc_stamp(case["dueAt"] + 300),
                      "RRULE:FREQ=DAILY;COUNT=2", "X-MAGNOLIE-STANDARDERINNERUNG:1"]
        else:
            lines += ["DUE:" + stamp, "STATUS:NEEDS-ACTION",
                      "X-MAGNOLIE-ERINNERUNG-AM-TAG:" + ("1" if case["expected"] else "0")]
        # A regular reminder and two equal absolute alarms must still yield
        # exactly one native notification. The private control has no ordinary
        # task reminder, so its suppression tests CLASS:CONFIDENTIAL itself.
        for _ in range(2 if case["expected"] else 1):
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER;VALUE=DATE-TIME:" + stamp,
                      "DESCRIPTION:" + case["title"], "END:VALARM"]
        lines.append("END:" + kind)
    lines.append("END:VCALENDAR")
    # RFC5545 folding is byte based; the synthetic values are ASCII only.
    folded = []
    for line in lines:
        folded.append(line[:75])
        line = line[75:]
        while line:
            folded.append(" " + line[:74])
            line = line[74:]
    return ("\r\n".join(folded) + "\r\n").encode("ascii"), cases


def app_identity(app, source_proof, expected_commit):
    """Bind actual app bytes to the supplied existing build/source records.

    These records describe provenance; they are not an independent proof that
    arbitrary machine code was compiled from a particular Git commit.
    """
    if not re.fullmatch(r"[0-9a-f]{40}", expected_commit):
        raise ValueError("Expected a complete source commit SHA.")
    if app.is_symlink() or not app.is_dir() or app.suffix != ".app":
        raise ValueError("Choose a real, already built .app bundle.")
    app = app.resolve(strict=True)
    info_path = app / "Contents/Info.plist"
    if info_path.is_symlink():
        raise ValueError("Symlinked app identity refused.")
    info_raw = info_path.read_bytes()
    info = plistlib.loads(info_raw)
    executable_name = info.get("CFBundleExecutable")
    if (info.get("CFBundleIdentifier") != BUNDLE_ID or not isinstance(executable_name, str)
            or not executable_name or Path(executable_name).name != executable_name):
        raise ValueError("Unexpected application identity.")
    executable = app / "Contents/MacOS" / executable_name
    if executable.is_symlink() or not executable.is_file() or not os.access(executable, os.X_OK):
        raise ValueError("Expected the actual executable inside the app.")
    source, source_raw = read_json(source_proof)
    build_path = app / "Contents/Resources/Magnolie Organizer macOS Beta-build.json"
    build, build_raw = read_json(build_path)
    if (source.get("format") != 2 or source.get("sourcePolicy") != "current-checkout"
            or source.get("portCommit") != expected_commit or source.get("desktopCommit") != expected_commit):
        raise ValueError("Source proof does not identify the selected commit.")
    sources, inputs = source.get("sourceFiles", {}), build.get("sourceInputs", {})
    if not isinstance(sources, dict) or not isinstance(inputs, dict):
        raise ValueError("Missing source inventory in the build records.")
    for name in PROBE_SOURCES:
        expected = sources.get(name, {}).get("sha256")
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected) or inputs.get(name) != expected:
            raise ValueError("App build lacks the selected reminder probe source: " + name)
    for name in inputs.keys() & sources.keys():
        if inputs[name] != sources[name].get("sha256"):
            raise ValueError("App build and source inventory disagree: " + name)
    identity = {"bundleID": BUNDLE_ID, "executableSHA256": sha256(executable.read_bytes()),
                "sourceCommit": expected_commit, "sourceProofSHA256": sha256(source_raw),
                "appBuildRecordSHA256": sha256(build_raw), "infoPlistSHA256": sha256(info_raw),
                "sourceBinding": "supplied-build-record-and-source-inventory",
                "configuration": build.get("configuration"), "architecture": build.get("architecture"),
                "version": info.get("CFBundleShortVersionString"), "releaseAcceptance": False}
    return identity, executable, source_raw, build_raw


def write_exclusive(path, data):
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(data)


def prepare_directory(output, identity, source_raw, build_raw, *, now=None, delay_seconds=240):
    if type(delay_seconds) is not int or not 120 <= delay_seconds <= 600:
        raise ValueError("Choose 120 to 600 seconds for the UI import and consent.")
    now = time.time() if now is None else now
    if not isinstance(now, (float, int)) or isinstance(now, bool) or not math.isfinite(now) or now <= 0:
        raise ValueError("Invalid run time.")
    # Canonicalize only the existing parent, not the new run directory. This
    # permits macOS /var -> /private/var without accepting a reused run link.
    if output.is_symlink() or output.exists():
        raise ValueError("Run directory already exists; every run needs a fresh directory.")
    output = output.parent.resolve(strict=True) / output.name
    output.mkdir(mode=0o700)
    first_due = math.ceil((now + delay_seconds) / 60) * 60
    run_id = secrets.token_hex(16)
    fixture, cases = make_fixture(run_id, first_due)
    manifest = {"schema": 1, **identity, "runID": run_id, "createdAt": now,
                "firstDueAt": first_due, "secondDueAt": first_due + 60,
                "observeUntil": first_due + 150, "fixtureSHA256": sha256(fixture), "cases": cases,
                "scope": "foreground-open-unlocked-with-session-consent"}
    write_exclusive(output / "reminders.ics", fixture)
    write_exclusive(output / "source-proof.json", source_raw)
    write_exclusive(output / "app-build.json", build_raw)
    write_exclusive(output / "manifest.json", (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode())
    return output, manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", required=True, type=Path)
    parser.add_argument("--source-proof", required=True, type=Path)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--delay-seconds", type=int, default=240)
    args = parser.parse_args()
    if platform.system() != "Darwin":
        raise ValueError("Prepare the native run on macOS; Linux fixture tests cannot prove native delivery.")
    identity, executable, source_raw, build_raw = app_identity(args.app, args.source_proof, args.source_commit)
    subprocess.run(["codesign", "--verify", "--strict", "--deep", str(args.app.resolve())], check=True, timeout=45)
    output, manifest = prepare_directory(args.output, identity, source_raw, build_raw, delay_seconds=args.delay_seconds)
    print("Fresh synthetic run prepared: " + str(output))
    print("Launch the SAME app in a dedicated macOS test user/session, then use its normal ICS import and consent menu:")
    print("MAGNOLIE_REMINDER_PROBE_DIR=" + shlex.quote(str(output)) + " " + shlex.quote(str(executable)))
    print("First alarm UTC: " + datetime.fromtimestamp(manifest["firstDueAt"], timezone.utc).isoformat())
    print("Observation ends UTC: " + datetime.fromtimestamp(manifest["observeUntil"], timezone.utc).isoformat())
    print("No notification was sent and no native acceptance has been established.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print("Reminder probe preparation stopped: " + str(error), file=sys.stderr)
        sys.exit(1)
