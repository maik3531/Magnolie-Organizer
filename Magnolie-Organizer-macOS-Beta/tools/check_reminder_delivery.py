#!/usr/bin/env python3
"""Refs #680: assess bounded evidence from the real macOS reminder path.

This program does not send notifications and cannot authenticate an operator's
screen/audio observation. A successful add() callback is only submission
evidence. The result always names the limited foreground scope and never grants
release acceptance. Exit 0: scoped evidence complete; 1: failure/invalid evidence;
2: incomplete evidence or an unsuitable observation environment.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import sys
from datetime import datetime, timezone

from prepare_reminder_delivery import PROBE_SOURCES


CASE_IDS = ("utc-task", "recurring-event", "confidential-control")
POSITIVE_IDS = CASE_IDS[:2]
BUNDLE_ID = "io.gitlab.maik3531.MagnolieOrganizer.macOSBeta"
EVENT_NAMES = {
    "start", "heartbeat", "settings", "consent-requested", "consent-result",
    "fixture-selected", "fixture-state", "fixture-saved", "import-committed",
    "bridge-received", "submitted", "accepted", "submission-error",
    "will-present", "delivered", "pending", "cleanup", "finished",
    "trace-error", "unexpected-request", "terminated",
    "unexpected-import", "invalid-saved-state", "unexpected-notification", "observation-timeout",
}
REQUEST_EVENTS = {"submitted", "accepted", "submission-error", "will-present", "delivered"}
HEX32 = re.compile(r"[0-9a-f]{32}\Z")
HEX40 = re.compile(r"[0-9a-f]{40}\Z")
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
UUID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\Z")


class EvidenceError(ValueError):
    """Invalid, mixed, or contradictory evidence."""


def require(condition, message):
    if not condition:
        raise EvidenceError(message)


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON object key")
        result[key] = value
    return result


def _constant(_value):
    raise EvidenceError("Non-finite JSON number")


def parse_json(data):
    try:
        return json.loads(data, object_pairs_hook=_pairs, parse_constant=_constant)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise EvidenceError("Malformed UTF-8 JSON evidence") from error


def checked_root(directory):
    root = Path(directory).absolute()
    require(root.is_dir() and not root.is_symlink(), "Run directory is missing or symlinked")
    require(root.resolve() == root, "Run directory traverses a symlink or parent component")
    return root


def read_file(path, limit):
    path = Path(path).absolute()
    require(path.is_file() and not path.is_symlink(), "Evidence file is missing or symlinked: " + path.name)
    require(path.resolve() == path, "Evidence path traverses a symlink or parent component")
    require(0 < path.stat().st_size <= limit, "Evidence file is empty or oversized: " + path.name)
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    require(0 < len(data) <= limit, "Evidence file changed size during read")
    return data


def stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def validate_manifest(raw):
    require(isinstance(raw, dict) and type(raw.get("schema")) is int and raw["schema"] == 1,
            "Unsupported manifest schema")
    run = raw.get("runID")
    require(isinstance(run, str) and HEX32.fullmatch(run), "Invalid manifest run ID")
    for key in ("fixtureSHA256", "executableSHA256"):
        require(isinstance(raw.get(key), str) and HEX64.fullmatch(raw[key]), "Invalid " + key)
    require(isinstance(raw.get("sourceCommit"), str) and HEX40.fullmatch(raw["sourceCommit"]),
            "Invalid source commit")
    require(raw.get("bundleID") == BUNDLE_ID, "Unexpected application bundle ID")
    for key in ("createdAt", "firstDueAt", "secondDueAt", "observeUntil"):
        require(number(raw.get(key)), "Invalid manifest time: " + key)
    first, second, end = (raw[key] for key in ("firstDueAt", "secondDueAt", "observeUntil"))
    require(first >= raw["createdAt"] + 30 and second == first + 60,
            "Fixture alarm interval is invalid")
    require(second + 75 <= end <= raw["createdAt"] + 1200, "Observation window is invalid")
    require(first == int(first) and second == int(second), "Fixture timestamps must be whole UTC seconds")
    cases = raw.get("cases")
    require(isinstance(cases, list) and len(cases) == 3, "Expected the three independent fixture cases")
    mapping = {}
    for case in cases:
        require(isinstance(case, dict) and case.get("id") in CASE_IDS, "Unknown fixture case")
        identifier = case["id"]
        require(identifier not in mapping, "Duplicate fixture case")
        title = "M680-" + run + "-" + identifier
        require(case.get("title") == title and case.get("uid") == title + "@magnolie.test",
                "Fixture identity is not bound to this run")
        require(type(case.get("expected")) is bool and case["expected"] == (identifier in POSITIVE_IDS),
                "Incorrect positive/control expectation")
        require(number(case.get("dueAt")) and case["dueAt"] == (second if identifier == "recurring-event" else first),
                "Case time differs from the independent expected clock")
        mapping[identifier] = case
    require(set(mapping) == set(CASE_IDS), "Fixture case is missing")
    return raw, mapping


def read_events(data, manifest):
    require(data.endswith(b"\n"), "Incomplete final JSONL record")
    lines = data.splitlines()
    require(0 < len(lines) <= 3000, "Unexpected event count")
    result, previous = [], manifest["createdAt"] - 1
    for sequence, line in enumerate(lines, 1):
        require(0 < len(line) <= 32768, "Empty or oversized event")
        event = parse_json(line)
        require(isinstance(event, dict), "Event is not an object")
        require(type(event.get("schema")) is int and event["schema"] == 1, "Unsupported event schema")
        require(event.get("runID") == manifest["runID"], "Trace contains another run")
        require(type(event.get("seq")) is int and event["seq"] == sequence,
                "Event sequence is incomplete, repeated, or reordered")
        require(number(event.get("time")), "Invalid event timestamp")
        require(previous <= event["time"] <= manifest["observeUntil"] + 15,
                "Event time regressed or exceeded the bounded run")
        require(isinstance(event.get("event"), str) and event["event"] in EVENT_NAMES, "Unknown event type")
        previous = event["time"]
        result.append(event)
    return result


def events_named(events, name):
    return [event for event in events if event["event"] == name]


def validate_saved_state(event, cases, *, require_preferences=True):
    if require_preferences:
        require(event.get("remindersEnabled") is True, "Saved fixture has reminders disabled")
        require(number(event.get("leadMinutes")) and event["leadMinutes"] == 0,
                "Saved fixture has a different reminder lead time")
        require(event.get("displayTimeZone") == "UTC", "Saved fixture is not using the selected UTC display zone")
        require(event.get("includeConfidential") is False, "Confidential reminders are not excluded in the saved book")
    records = event.get("records")
    require(isinstance(records, list) and len(records) == 3, "Saved fixture does not contain exactly three cases")
    seen = set()
    for record in records:
        require(isinstance(record, dict) and record.get("caseID") in cases, "Unknown saved fixture case")
        identifier = record["caseID"]
        require(identifier not in seen, "Duplicated saved fixture identity")
        seen.add(identifier)
        case = cases[identifier]
        require(record.get("titleMatch") is True and record.get("uid") == case["uid"],
                "Saved fixture identity or title differs")
        require(record.get("uidMatch") is True or record.get("seriesUIDMatch") is True,
                "Saved record is not bound to the fixture UID")
        require(record.get("section") == ("termine" if identifier == "recurring-event" else "aufgaben"),
                "A task was imported as an event or vice versa")
        raw = record.get("icsRoundtrip")
        require(isinstance(raw, list) and len(raw) <= 32 and all(isinstance(line, str) and len(line) <= 256 for line in raw),
                "Malformed saved ICS metadata")
        required = {"TRIGGER;VALUE=DATE-TIME:" + stamp(case["dueAt"])}
        if identifier == "recurring-event":
            required.update({"DTSTART:" + stamp(case["dueAt"]), "RRULE:FREQ=DAILY;COUNT=2"})
            # The actual ICS parser normalizes event CLASS into this product
            # field; it deliberately does not preserve CLASS:PUBLIC as raw ICS.
            require(record.get("confidential") is False, "Public event privacy was not preserved")
        else:
            required.add("CLASS:" + ("CONFIDENTIAL" if identifier == "confidential-control" else "PUBLIC"))
            required.add("DUE:" + stamp(case["dueAt"]))
            require(record.get("done") is False, "Fixture task is complete or completion is unmeasured")
            require(record.get("remind") is (identifier == "utc-task"), "Fixture task has wrong regular-alarm setting")
        require(required <= set(raw), "Required imported UTC/privacy/recurrence metadata is missing")
        require(set(raw) <= required, "Saved fixture contains contradictory or changed alarm metadata")
    require(seen == set(CASE_IDS), "Saved negative control is missing")


def validate_source_records(root, manifest):
    require(manifest.get("sourceBinding") == "supplied-build-record-and-source-inventory",
            "Source binding is missing or overstated")
    contents = {}
    for key, name in (("sourceProofSHA256", "source-proof.json"), ("appBuildRecordSHA256", "app-build.json")):
        require(isinstance(manifest.get(key), str) and HEX64.fullmatch(manifest[key]), "Invalid source record hash")
        data = read_file(root / name, 8 * 1024 * 1024)
        require(digest(data) == manifest[key], "Build/source record bytes changed")
        contents[name] = parse_json(data)
        require(isinstance(contents[name], dict), "Malformed build/source record")
    source, build = contents["source-proof.json"], contents["app-build.json"]
    require(type(source.get("format")) is int and source["format"] == 2 and
            source.get("sourcePolicy") == "current-checkout" and
            source.get("portCommit") == source.get("desktopCommit") == manifest["sourceCommit"],
            "Source inventory does not identify this commit")
    sources, inputs = source.get("sourceFiles"), build.get("sourceInputs")
    require(isinstance(sources, dict) and isinstance(inputs, dict), "Missing build/source inventory")
    for name in PROBE_SOURCES:
        record = sources.get(name)
        require(isinstance(record, dict) and isinstance(record.get("sha256"), str) and
                HEX64.fullmatch(record["sha256"]) and inputs.get(name) == record["sha256"],
                "Probe source differs between app build and source inventory")
    for name in inputs.keys() & sources.keys():
        record = sources[name]
        require(isinstance(record, dict) and inputs[name] == record.get("sha256"),
                "App build and source inventory disagree")


def validate_png(data):
    # This checks the attached file format, not whether a banner is visible.
    require(len(data) >= 45 and data[:8] == b"\x89PNG\r\n\x1a\n", "Screenshot is not a PNG image")
    require(data[8:16] == b"\x00\x00\x00\rIHDR", "Screenshot lacks a PNG image header")
    width, height = struct.unpack(">II", data[16:24])
    require(0 < width <= 32768 and 0 < height <= 32768 and width * height <= 100_000_000,
            "Screenshot has invalid dimensions")
    require(data[-12:-4] == b"\x00\x00\x00\x00IEND", "Screenshot is incomplete")


def validate_observations(path, root, manifest, native):
    observation = parse_json(read_file(path, 65536))
    require(isinstance(observation, dict) and type(observation.get("schema")) is int and observation["schema"] == 1,
            "Unsupported observation schema")
    require(observation.get("runID") == manifest["runID"] and
            observation.get("executableSHA256") == manifest["executableSHA256"],
            "Observation belongs to another run or executable")
    observer = observation.get("observer")
    require(isinstance(observer, str) and bool(observer.strip()) and len(observer) <= 200,
            "An explicit screen/audio observer is required")
    require(type(observation.get("confidentialBannerObserved")) is bool,
            "Confidential-control observation is missing")
    require(observation["confidentialBannerObserved"] is False, "Observer saw the confidential control notification")
    observations = observation.get("observations")
    require(isinstance(observations, list) and len(observations) == 2, "Both positive visual observations are required")
    seen, files, hashes = set(), set(), set()
    sound = True
    for item in observations:
        require(isinstance(item, dict) and item.get("caseID") in POSITIVE_IDS, "Unknown visual case")
        identifier = item["caseID"]
        require(identifier not in seen, "Duplicated visual observation")
        seen.add(identifier)
        record = native[identifier]
        require(item.get("requestID") == record["requestID"], "Visual evidence has the wrong native request ID")
        require(item.get("bannerVisible") is True, "Expected foreground banner was not observed")
        require(type(item.get("soundAudible")) is bool, "Sound observation is missing")
        sound = sound and item["soundAudible"]
        require(number(item.get("observedAt")) and
                record["notificationTime"] - 1 <= item["observedAt"] <= min(manifest["observeUntil"], record["notificationTime"] + 60),
                "Visual observation is outside the matching delivery window")
        screenshot = item.get("screenshot")
        require(isinstance(screenshot, dict), "Screenshot evidence is missing")
        name, expected = screenshot.get("file"), screenshot.get("sha256")
        require(isinstance(name, str) and len(name) <= 255 and name.endswith(".png"), "Invalid screenshot filename")
        relative = Path(name)
        require(not relative.is_absolute() and all(part not in ("..", ".") for part in relative.parts),
                "Screenshot path escapes the run directory")
        require(isinstance(expected, str) and HEX64.fullmatch(expected), "Invalid screenshot hash")
        require(name not in files and expected not in hashes, "One screenshot cannot establish both separate deliveries")
        files.add(name); hashes.add(expected)
        data = read_file(root / relative, 25 * 1024 * 1024)
        require(digest(data) == expected, "Screenshot bytes differ from the operator's observation")
        validate_png(data)
    require(seen == set(POSITIVE_IDS), "A positive observation is missing")
    return sound


def assess(directory, observation_path=None):
    report = {
        "schema": 1, "issue": 680, "status": "NOT_PROVEN", "exitCode": 2,
        "scope": "macOS foreground, open unlocked synthetic book, one process session",
        "releaseAcceptance": False, "nativeOSReceipt": False,
        "visualEvidence": "not-proven", "audioEvidence": "not-proven",
        "confidentialControl": "not-proven", "failures": [], "missingEvidence": [],
        "limits": ["Screen and audio contents are explicitly attested by an operator; image hashes only bind their files.",
                   "No closed-app scheduler, wake, reboot, complete time-zone matrix, or release acceptance is inferred.",
                   "JSON evidence is local diagnostic output, not a cryptographically authenticated attestation."],
    }
    try:
        root = checked_root(directory)
        manifest, cases = validate_manifest(parse_json(read_file(root / "manifest.json", 65536)))
        report.update({"runID": manifest["runID"], "sourceCommit": manifest["sourceCommit"],
                       "executableSHA256": manifest["executableSHA256"], "fixtureSHA256": manifest["fixtureSHA256"]})
        validate_source_records(root, manifest)
        report["sourceBinding"] = manifest["sourceBinding"]
        require(digest(read_file(root / "reminders.ics", 65536)) == manifest["fixtureSHA256"],
                "Fixture bytes differ from the run manifest")
        if not (root / "events.jsonl").exists():
            report["missingEvidence"].append("Native trace has not been produced")
            return report
        events = read_events(read_file(root / "events.jsonl", 2 * 1024 * 1024), manifest)
        starts = events_named(events, "start")
        require(len(starts) == 1 and events[0] is starts[0], "Trace must contain exactly one initial process start")
        start = starts[0]
        for key in ("bundleID", "executableSHA256", "sourceCommit"):
            require(start.get(key) == manifest[key], "Native application provenance mismatch: " + key)
        require(start.get("platform") == "macOS", "Trace is not a native macOS observation")
        require(type(start.get("pid")) is int and start["pid"] > 0, "Native process identity missing")
        require(start.get("architecture") in ("arm64", "x86_64"), "Native architecture missing")
        require(isinstance(start.get("osVersion"), str) and bool(start["osVersion"].strip()), "Native OS version missing")
        report["environment"] = {key: start[key] for key in ("pid", "architecture", "osVersion")}
        if any(events_named(events, name) for name in ("trace-error", "unexpected-request", "unexpected-import",
                                                      "invalid-saved-state", "unexpected-notification", "observation-timeout")):
            raise EvidenceError("Native recorder reported an error or an unrelated reminder request")
        finishes = events_named(events, "finished")
        require(len(finishes) <= 1, "Trace reuses a completed run")
        if not finishes:
            report["missingEvidence"].append("Bounded observation did not finish")
        else:
            require(events[-1] is finishes[0], "Events were appended after the run finished")
            require(finishes[0]["time"] >= manifest["observeUntil"] and finishes[0].get("finalSnapshotsComplete") is True,
                    "Finish does not include the full observation and final native snapshots")
            require(number(finishes[0].get("nativeEnd")) and
                    manifest["observeUntil"] <= finishes[0]["nativeEnd"] <= finishes[0]["time"],
                    "Native finish time is missing or inconsistent")
        if events_named(events, "terminated"):
            report["missingEvidence"].append("Application terminated during observation")

        first, end = manifest["firstDueAt"], manifest["observeUntil"]
        selected = events_named(events, "fixture-selected")
        require(len(selected) <= 1, "Fixture was selected more than once")
        if selected:
            require(selected[0].get("format") == "ics" and selected[0].get("fixtureSHA256") == manifest["fixtureSHA256"],
                    "Regular file dialog selected different fixture bytes")
        commits = events_named(events, "import-committed")
        require(len(commits) <= 1, "Fixture import was committed more than once")
        saves = [event for event in events_named(events, "fixture-saved") if event["time"] < first]
        if not selected or not commits or not saves:
            report["missingEvidence"].append("Regular ICS selection, import completion, and pre-alarm durable fixture are required")
        else:
            imported_saves = [event for event in saves if selected[0]["seq"] < event["seq"] < commits[0]["seq"]
                              and isinstance(event.get("records"), list) and len(event["records"]) == 3]
            require(bool(imported_saves), "Import completion is not bound to a saved three-case fixture")
            validate_saved_state(imported_saves[0], cases, require_preferences=False)
            validate_saved_state(saves[-1], cases)
            require(commits[0]["time"] < first, "Import completed after the first alarm became due")
            for state in events:
                if state["event"] in ("fixture-state", "fixture-saved") and state["seq"] >= imported_saves[0]["seq"]:
                    validate_saved_state(state, cases, require_preferences=state["time"] >= first)

        beats = events_named(events, "heartbeat")
        for beat in beats:
            require(all(type(beat.get(key)) is bool for key in ("unlocked", "consent", "active")),
                    "Malformed native session state")
        relevant = [beat for beat in beats if first - 15 <= beat["time"] <= end + 5]
        if (not relevant or relevant[0]["time"] > first or relevant[-1]["time"] < end or
                any(b["time"] - a["time"] > 15 for a, b in zip(relevant, relevant[1:]))):
            report["missingEvidence"].append("Continuous foreground observation of the complete alarm window is missing")
        if any(not all(beat[key] for key in ("unlocked", "consent", "active")) for beat in relevant):
            report["missingEvidence"].append("Book was locked, session consent absent, or application not in foreground")
        consent = events_named(events, "consent-result")
        for event in consent:
            require(type(event.get("granted")) is bool, "Malformed consent result")
        requests = events_named(events, "consent-requested")
        if (not requests or not consent or not consent[-1]["granted"] or
                not requests[0]["time"] <= consent[-1]["time"] < first):
            report["missingEvidence"].append("Actual application-menu consent before the alarms is missing")

        settings = events_named(events, "settings")
        for setting in settings:
            for key, values in (("authorizationStatus", range(5)), ("alertSetting", range(3)),
                                ("soundSetting", range(3)), ("notificationCenterSetting", range(3)),
                                ("alertStyle", range(3))):
                require(type(setting.get(key)) is int and setting[key] in values,
                        "Invalid current macOS notification setting: " + key)
        initial = [setting for setting in settings if setting["time"] <= first]
        final = [setting for setting in settings if setting["time"] >= end]
        if not initial or not final:
            report["missingEvidence"].append("Current macOS settings before and after the observation are missing")
        active_settings = ([initial[-1]] if initial else []) + [setting for setting in settings if setting["time"] >= first]
        if any(setting["authorizationStatus"] != 2 or setting["alertSetting"] != 2 or setting["alertStyle"] == 0
               for setting in active_settings):
            report["missingEvidence"].append("macOS did not permit foreground alerts throughout this observation")

        native, request_ids = {}, {}
        for event in events:
            kind = event["event"]
            if kind not in REQUEST_EVENTS | {"bridge-received"}:
                continue
            identifier = event.get("caseID")
            require(isinstance(identifier, str) and identifier in cases, "Notification cannot be correlated to this fixture")
            require(identifier != "confidential-control", "Confidential control reached the notification path")
            due = cases[identifier]["dueAt"]
            require(due <= event["time"] <= (end + 5 if kind == "delivered" else due + 60),
                    "Notification was early, stale, or outside its bounded delivery window")
            if kind == "bridge-received":
                require(event.get("unlocked") is True and event.get("consent") is True,
                        "Notification bridge was invoked without an unlocked, consented book")
            if kind in ("bridge-received", "submitted"):
                require(event.get("mode") in ("notification", "both"), "Unexpected nonvisual fixture notification mode")
            if kind in REQUEST_EVENTS:
                request_id = event.get("requestID")
                require(isinstance(request_id, str) and UUID.fullmatch(request_id), "Invalid native request ID")
                require(request_id not in request_ids or request_ids[request_id] == identifier,
                        "Native request ID was reused for independent cases")
                request_ids[request_id] = identifier
            if kind == "submission-error":
                raise EvidenceError("macOS rejected a fixture notification submission")
            if kind in ("will-present", "delivered"):
                require(number(event.get("notificationTime")) and due <= event["notificationTime"] <= due + 60 and
                        event["notificationTime"] <= event["time"] + 1,
                        "Native notification timestamp is stale or uncorrelated")
        for identifier in POSITIVE_IDS:
            rows = {kind: [event for event in events if event["event"] == kind and event.get("caseID") == identifier]
                    for kind in ("bridge-received", "submitted", "accepted", "will-present")}
            require(all(len(row) <= 1 for row in rows.values()), "Duplicate foreground notification: " + identifier)
            if not all(rows.values()):
                report["missingEvidence"].append("Native submission and foreground receipt incomplete: " + identifier)
                continue
            bridge, submitted, accepted, presented = (rows[kind][0] for kind in rows)
            require(bridge["seq"] < submitted["seq"] < min(accepted["seq"], presented["seq"]),
                    "Native receipt predates the real bridge submission")
            require(bridge["mode"] == submitted["mode"], "Notification mode changed between bridge and system request")
            require(submitted["requestID"] == accepted["requestID"] == presented["requestID"],
                    "Native callback refers to a different request")
            native[identifier] = {"requestID": submitted["requestID"], "notificationTime": presented["notificationTime"],
                                  "mode": submitted["mode"]}
        for event in events_named(events, "delivered"):
            require(event.get("caseID") in native and event["requestID"] == native[event["caseID"]]["requestID"],
                    "Notification Center contains an uncorrelated request")
        for event in events_named(events, "pending") + events_named(events, "cleanup"):
            identifiers = event.get("requestIDs")
            require(isinstance(identifiers, list) and all(isinstance(value, str) for value in identifiers) and
                    len(identifiers) == len(set(identifiers)) and set(identifiers) <= set(request_ids),
                    "Native snapshot/cleanup includes an unrelated request")
        cleanup = events_named(events, "cleanup")
        if not cleanup or set(cleanup[-1].get("requestIDs", [])) != set(request_ids):
            report["missingEvidence"].append("Selective cleanup of this run's request IDs is not recorded")
        elif cleanup[-1]["time"] < end:
            report["missingEvidence"].append("Selective cleanup occurred before observation ended")
        if len(native) == 2:
            report["nativeOSReceipt"] = True
            report["requests"] = native
        if not report["missingEvidence"]:
            report["confidentialControl"] = "present-in-saved-fixture-and-no-native-request-during-complete-window"
        if observation_path is None:
            default_observation = root / "observation.json"
            if default_observation.exists():
                observation_path = default_observation
        if observation_path is not None and len(native) == 2:
            sound = validate_observations(observation_path, root, manifest, native)
            report["visualEvidence"] = "operator-attested-with-bound-files"
            sound_requested = any(row["mode"] == "both" for row in native.values())
            permitted = all(setting["soundSetting"] == 2 for setting in active_settings) and bool(active_settings)
            report["audioEvidence"] = "operator-attested" if sound else "not-observed"
            if sound_requested and (not sound or not permitted):
                report["missingEvidence"].append("Requested sound was not both enabled and explicitly observed")
        else:
            report["missingEvidence"].append("Two request-bound screen/audio observations are missing")
        if not report["missingEvidence"]:
            report["status"], report["exitCode"] = "SCOPED_PASS", 0
    except (EvidenceError, OSError, OverflowError, ValueError, TypeError, RecursionError) as error:
        # Fixed technical diagnostics and filenames only; never echo file contents.
        report["failures"].append(str(error))
        report["status"], report["exitCode"] = "FAIL", 1
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_directory", type=Path)
    parser.add_argument("--observation", type=Path,
                        help="Explicit operator observations; defaults to RUN_DIRECTORY/observation.json if present")
    arguments = parser.parse_args(argv)
    report = assess(arguments.run_directory, arguments.observation)
    print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
    return report["exitCode"]


if __name__ == "__main__":
    sys.exit(main())
