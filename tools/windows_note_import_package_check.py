#!/usr/bin/env python3
"""Run the installed Windows Lotus-note acceptance for issue #917.

This is a package test, not a source-method test.  The native application owns
the real picker, parser, save receipt and normal close.  This owner binds the
candidate, waits for eight separate processes and independently reads their
synthetic books.  Host unit tests of this module are not native acceptance.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import sys
import uuid

from windows_note_import_package_identity import (
    PackageIdentityBlocked,
    PackageIdentityError,
    verify_package,
)
from windows_note_import_package_process import PackageProcessError, run_child


CASE_IDS = ("empty-forward", "empty-reverse", "existing-left", "existing-right")
LEFT = ("A|B", "C")
RIGHT = ("A", "B|C")
HASH_PATTERN = re.compile(r"[0-9a-f]{64}\Z")
REQUEST_SCHEMA = "magnolie.note-import-package-check.request.v1"
PHASE_SCHEMA = "magnolie.note-import-package-check.phase.v1"
CAPABILITY = "magnolie.note-import-package-check.capability.v1"
RUN_SCHEMA = "magnolie.note-import-package-check.run.v1"
REPORT_SCHEMA = "magnolie.note-import-package-check.result.v1"
MAX_REPORT_BYTES = 2 * 1024 * 1024
MAX_BOOK_BYTES = 8 * 1024 * 1024


class GateError(Exception):
    """The package acceptance has not been demonstrated."""


class GateBlocked(GateError):
    """A required native test environment is unavailable."""


def native_windows() -> bool:
    return os.name == "nt"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise GateError(message)


def baseline_id(run_id: str, case_id: str) -> str:
    return f"note-import-917-{run_id}-{case_id}"


def fixture_rows(case_id: str) -> list[dict]:
    require(case_id in CASE_IDS, "Unknown note-import case.")
    pairs = (LEFT, RIGHT, LEFT) if case_id in ("empty-forward", "existing-right") else (RIGHT, LEFT, RIGHT)
    return [{"titel": title, "text": text} for title, text in pairs]


def fixture_bytes(case_id: str) -> bytes:
    rows = fixture_rows(case_id)
    return ("Titel;Text\r\n" + "".join(f"{row['titel']};{row['text']}\r\n" for row in rows)).encode("utf-8")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def valid_hash(value: object) -> bool:
    return isinstance(value, str) and HASH_PATTERN.fullmatch(value) is not None


def parse_time(value: object) -> datetime:
    require(isinstance(value, str) and bool(value), "Missing process timestamp.")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise GateError("Invalid process timestamp.") from error
    require(result.tzinfo is not None, "Process timestamp has no timezone.")
    return result.astimezone(timezone.utc)


def note_map(notes: object) -> dict[tuple[str, str], str]:
    require(isinstance(notes, list), "Note list is missing.")
    result: dict[tuple[str, str], str] = {}
    seen_ids: set[str] = set()
    for note in notes:
        require(isinstance(note, dict), "Invalid note record.")
        identifier, title, text = note.get("id"), note.get("titel"), note.get("text")
        require(isinstance(identifier, str) and bool(identifier.strip()), "Note ID is missing.")
        require(isinstance(title, str) and isinstance(text, str), "Note field boundary is invalid.")
        pair = (title, text)
        require(pair not in result, "A true duplicate survived the import.")
        require(identifier not in seen_ids, "Different notes share the same ID.")
        result[pair] = identifier
        seen_ids.add(identifier)
    return result


def validate_phase(report: dict, request: dict, *, process_id: int, exit_code: int,
                   previous_notes: list | None = None) -> list[dict]:
    """Validate one collected phase; callers must bind real processes and files.

    Deliberately pure so corrupt/stale synthetic receipts can be tested on a
    host.  A call to this function alone is never a package acceptance.
    """
    require(isinstance(request, dict) and request.get("schema") == REQUEST_SCHEMA, "Wrong request schema.")
    run_id, case_id, phase = request.get("runId"), request.get("caseId"), request.get("phase")
    try:
        require(isinstance(run_id, str) and str(uuid.UUID(run_id)) == run_id, "Invalid run ID.")
    except (ValueError, AttributeError) as error:
        raise GateError("Invalid run ID.") from error
    require(case_id in CASE_IDS and phase in ("import", "reopen"), "Unknown case or phase.")
    require(isinstance(request.get("runRoot"), str) and Path(request["runRoot"]).is_absolute(), "Run root must be absolute.")
    require(type(request.get("timeoutSeconds")) is int and 30 <= request["timeoutSeconds"] <= 180,
            "Native phase timeout must be between 30 and 180 seconds.")
    require(isinstance(report, dict) and report.get("schema") == PHASE_SCHEMA, "Missing native phase report.")
    require(report.get("capability") == CAPABILITY, "The installed program did not confirm the isolated check mode.")
    require(report.get("status") == "PASS", "Native phase did not pass.")
    require(type(exit_code) is int and exit_code == 0, "Native process failed or was not observed exiting.")
    require(type(process_id) is int and process_id > 0 and type(report.get("processId")) is int
            and report["processId"] == process_id, "Native report belongs to another process.")
    for field in ("runId", "caseId", "phase"):
        require(report.get(field) == request[field], f"Stale or mismatched {field}.")
    for report_field, request_field in (("executableSha256", "expectedExeSha256"),
                                         ("assemblySha256", "expectedAssemblySha256"),
                                         ("webSha256", "expectedWebSha256")):
        require(valid_hash(request.get(request_field)) and report.get(report_field) == request[request_field],
                f"Installed package mismatch: {report_field}.")
    require(isinstance(report.get("executablePath"), str) and Path(report["executablePath"]).is_absolute(),
            "Missing installed executable path.")
    expected_profile = Path(request["runRoot"]) / "cases" / case_id / "profile"
    require(isinstance(report.get("profileRoot"), str)
            and os.path.normcase(os.path.abspath(report["profileRoot"])) == os.path.normcase(str(expected_profile)),
            "Phase used a different test book.")
    process_start = parse_time(report.get("processStartUtc"))
    started, finished = parse_time(report.get("startedUtc")), parse_time(report.get("finishedUtc"))
    require(process_start <= started <= finished, "Phase timestamps are out of order.")
    for field in ("normalCloseRequested", "normalCloseCompleted", "beendenBereitObserved"):
        require(report.get(field) is True, f"Regular native shutdown was not observed: {field}.")
    require(valid_hash(report.get("dataSha256")), "Final book hash is missing.")
    require(report.get("fixtureSha256") == sha256(fixture_bytes(case_id)), "CSV fixture identity differs.")
    notes = report.get("notes")
    actual = note_map(notes)
    require(set(actual) == {LEFT, RIGHT}, "Both exact title/text pairs must survive once each.")
    before = note_map(report.get("beforeNotes"))
    importing = phase == "import"
    for field in ("nativePickerSeen", "nativeImportObserved"):
        require(report.get(field) is importing, f"Unexpected or missing native import observation: {field}.")
    for field in ("nativePickerCount", "nativeImportCommandCount"):
        require(type(report.get(field)) is int and report[field] == (1 if importing else 0),
                f"Wrong native import count: {field}.")
    require(report.get("importedRows") == (fixture_rows(case_id) if importing else []),
            "Native parser did not return the exact three CSV rows.")
    if importing:
        expected_before = {} if case_id.startswith("empty-") else {
            LEFT if case_id == "existing-left" else RIGHT: baseline_id(run_id, case_id)
        }
        require(before == expected_before, "Wrong book baseline before import.")
        for pair, identifier in expected_before.items():
            require(actual.get(pair) == identifier, "Import changed an existing note ID.")
        save = report.get("save")
        require(isinstance(save, dict), "Missing natural import SaveACK.")
        require(type(save.get("id")) is int and save["id"] >= 1, "Invalid native save request ID.")
        for field in ("ok", "committed", "observedAfterImport"):
            require(save.get(field) is True, f"Import save was not committed: {field}.")
        require(save.get("repairPending") is False, "Import save still requires repair.")
        require(valid_hash(save.get("standSha256")), "Missing SaveACK content hash.")
        require(save.get("standSha256") == save.get("dataSha256") == save.get("requestSha256"),
                "Save request, committed ACK and disk bytes disagree.")
    else:
        require(previous_notes is not None, "Reopen has no preceding import receipt.")
        require(actual == note_map(previous_notes) == before, "Reopen changed a title/text pair or its ID.")
        require("save" in report and report["save"] is None, "Reopen must not manufacture an import SaveACK.")
    return notes


def reject_links(path: Path) -> None:
    """Do not let our synthetic output book resolve into an existing profile."""
    for part in (path, *path.parents):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        require(not part.is_symlink() and not (getattr(info, "st_file_attributes", 0) & 0x400),
                f"Link/reparse path is not a test directory: {part.name}")


def read_bytes(path: Path, maximum: int) -> bytes:
    reject_links(path)
    with path.open("rb") as stream:
        data = stream.read(maximum + 1)
    require(len(data) <= maximum, f"Evidence file exceeds its limit: {path.name}")
    return data


def strict_json(data: bytes) -> dict:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, f"Duplicate JSON field: {key}")
            result[key] = value
        return result

    def nonfinite(value):
        raise GateError(f"Invalid JSON number: {value}")

    try:
        parsed = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique, parse_constant=nonfinite)
    except (UnicodeDecodeError, ValueError) as error:
        raise GateError("Evidence is not valid UTF-8 JSON.") from error
    require(isinstance(parsed, dict), "Evidence must be a JSON object.")
    return parsed


def write_new(path: Path, data: bytes) -> None:
    reject_links(path)
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def write_json(path: Path, value: dict) -> None:
    write_new(path, (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8"))


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def check_book(path: Path, expected_hash: str, expected_notes: list) -> bytes:
    raw = read_bytes(path, MAX_BOOK_BYTES)
    require(sha256(raw) == expected_hash, f"Book bytes differ from receipt: {path.name}")
    require(note_map(strict_json(raw).get("notizen")) == note_map(expected_notes),
            f"Independent disk read differs from live notes: {path.name}")
    return raw


def assert_payload_unchanged(identity: dict, executable: Path) -> None:
    # The initial comparison establishes membership in the exact candidate ZIP.
    # Recheck those bytes around every child, not merely the version string.
    for relative, expected in identity["payloadFiles"].items():
        path = executable.parent / relative
        reject_links(path)
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        require(digest.hexdigest() == expected, f"Installed payload changed: {relative}")


def bind_process(report: dict, process: dict, executable: Path) -> None:
    require(not process.get("timedOut", True), "Native phase exceeded its deadline.")
    require(process.get("processTreeContainment") == "windows-job-kill-on-close", "Child containment was not established.")
    require(os.path.samefile(report["executablePath"], executable), "Receipt names a different installed executable.")
    native_start = parse_time(report["processStartUtc"])
    observed_start = parse_time(process.get("processStartUtc"))
    require(abs((native_start - observed_start).total_seconds()) < 0.01, "Native process creation identity differs.")
    require(parse_time(report["finishedUtc"]) <= parse_time(process.get("finishedUtc")),
            "Receipt was written after the observed process ended.")


def run_package(candidate: Path, expected_candidate: str, executable: Path,
                output: Path, timeout: int) -> tuple[dict, int]:
    output = Path(os.path.abspath(output))
    require(type(timeout) is int and 30 <= timeout <= 180, "Timeout must be between 30 and 180 seconds.")
    reject_links(output)
    require(not output.exists(), "Output already exists; choose a fresh test directory.")
    executable = executable.absolute()
    require(output != executable.parent and executable.parent not in output.parents,
            "Evidence cannot be created inside the installed payload.")
    output.mkdir()  # Parent must already exist; never overwrite another run.
    run_id = str(uuid.uuid4())
    write_json(output / "run.json", {"schema": RUN_SCHEMA, "runId": run_id})
    result = {
        "schema": REPORT_SCHEMA,
        "issue": 917,
        "runId": run_id,
        "status": "FAIL",
        "startedUtc": utc_now(),
        "finishedUtc": None,
        "nativeAcceptance": "not-run",
        "releaseApproval": "not-assessed",
        "environment": {"system": platform.system(), "release": platform.release(),
                        "machine": platform.machine(), "python": platform.python_version()},
        "package": None,
        "phases": [],
        "error": None,
    }
    exit_code = 1
    try:
        if not native_windows():
            raise GateBlocked("The installed package check needs an interactive Windows cloud VM.")
        identity = verify_package(candidate.absolute(), expected_candidate, executable)
        result["package"] = identity
        (output / "cases").mkdir()
        process_identities: set[tuple[int, datetime]] = set()
        for case_id in CASE_IDS:
            case_dir = output / "cases" / case_id
            case_dir.mkdir()
            write_new(case_dir / "input.csv", fixture_bytes(case_id))
            previous_notes = None
            for phase in ("import", "reopen"):
                request = {
                    "schema": REQUEST_SCHEMA, "runId": run_id, "caseId": case_id,
                    "phase": phase, "runRoot": str(output), "timeoutSeconds": timeout,
                    "expectedExeSha256": identity["executableSha256"],
                    "expectedAssemblySha256": identity["assemblySha256"],
                    "expectedWebSha256": identity["webSha256"],
                }
                request_path = case_dir / f"{phase}-request.json"
                report_path = case_dir / f"{phase}.json"
                write_json(request_path, request)
                require(not report_path.exists(), "A stale native phase report already exists.")
                assert_payload_unchanged(identity, executable)
                result["nativeAcceptance"] = "not-passed"
                process = run_child(executable, request_path, case_dir / f"{phase}-process.log", timeout + 20)
                write_json(case_dir / f"{phase}-process.json", process)
                phase_result = {"caseId": case_id, "phase": phase, "process": process, "validated": False}
                result["phases"].append(phase_result)
                require(report_path.is_file(), "The installed executable did not produce its native phase report.")
                report_bytes = read_bytes(report_path, MAX_REPORT_BYTES)
                phase_result["reportSha256"] = sha256(report_bytes)
                report = strict_json(report_bytes)
                if report.get("status") == "BLOCKED" and process.get("exitCode") == 2:
                    raise GateBlocked(str(report.get("error") or "Native Windows GUI preflight is blocked."))
                notes = validate_phase(report, request, process_id=process["processId"],
                                       exit_code=process["exitCode"], previous_notes=previous_notes)
                bind_process(report, process, executable)
                process_identity = (process["processId"], parse_time(process["processStartUtc"]))
                require(process_identity not in process_identities, "A process was reused for another phase.")
                process_identities.add(process_identity)
                assert_payload_unchanged(identity, executable)
                require(read_bytes(case_dir / "input.csv", 4096) == fixture_bytes(case_id), "CSV changed during execution.")
                final_book = check_book(case_dir / "profile" / "daten.json", report["dataSha256"], notes)
                write_new(case_dir / f"{phase}-book.json", final_book)
                if phase == "import":
                    check_book(case_dir / "import-ack-book.json", report["save"]["standSha256"], notes)
                previous_notes = notes
                phase_result["validated"] = True
        # A final candidate and registry read binds the same installer/payload
        # after all phases.  A host fixture can never take this Windows-only path.
        final_identity = verify_package(candidate.absolute(), expected_candidate, executable)
        require(final_identity == identity, "Candidate or installation identity changed during the test.")
        require(len(result["phases"]) == 8 and all(p["validated"] for p in result["phases"]), "Incomplete native case matrix.")
        result["status"], result["nativeAcceptance"], exit_code = "PASS", "passed", 0
    except (GateBlocked, PackageIdentityBlocked) as error:
        result["status"], result["error"], exit_code = "BLOCKED", str(error), 2
    except PackageProcessError as error:
        result["error"] = f"{type(error).__name__}: {error}"
        result["processFailure"] = {"processId": error.process_id, "timedOut": error.timed_out}
    except (GateError, PackageIdentityError, OSError, ValueError, KeyError) as error:
        result["error"] = f"{type(error).__name__}: {error}"
    finally:
        result["finishedUtc"] = utc_now()
        write_json(output / "result.json", result)
    return result, exit_code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True, type=Path, help="Existing magnolie-windows-candidate-v1 provenance JSON")
    parser.add_argument("--candidate-sha256", required=True, help="Independently recorded expected candidate SHA-256")
    parser.add_argument("--installed-exe", required=True, type=Path, help="Installed Magnolie Organizer.exe")
    parser.add_argument("--output", required=True, type=Path, help="New private result directory; parent must exist")
    parser.add_argument("--timeout-seconds", type=int, default=90, help="Native phase limit, 30..180 seconds")
    args = parser.parse_args(argv)
    try:
        require(valid_hash(args.candidate_sha256), "Expected candidate SHA-256 must be 64 lowercase hexadecimal characters.")
        report, code = run_package(args.candidate, args.candidate_sha256, args.installed_exe, args.output, args.timeout_seconds)
        print(json.dumps({"status": report["status"], "nativeAcceptance": report["nativeAcceptance"],
                          "report": str(args.output.absolute() / "result.json"), "error": report["error"]}, ensure_ascii=False))
        return code
    except (GateError, OSError, ValueError) as error:
        print(f"Package check FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
