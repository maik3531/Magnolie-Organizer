#!/usr/bin/env python3
"""Refs #64: inspect the ORIGINAL provider XPI as data; never execute or install it."""
import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import zipfile

ADDON_ID = "{a62ef8ec-5fdc-40c2-873c-223b8a6925cc}"
VERSION = "128.5.13"
HOST = (158, 0, 1)
UPSTREAM_BLOB = "a47cdf5e556cf3a3a4a7b6a27b893b923e332ed9"
MAX_ARCHIVE = 4 * 1024 * 1024
MAX_EXPANDED = 64 * 1024 * 1024

def unique_json(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate manifest key")
        result[key] = value
    return result

def version_tuple(value, maximum=False):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){0,2}(?:\.\*)?", value):
        raise ValueError("unsupported compatibility version")
    parts = value.split(".")
    if len(parts) > 3 or ("*" in parts and not maximum):
        raise ValueError("unsupported compatibility version")
    return tuple(int(part) if part != "*" else 999999 for part in parts) + (0,) * (3 - len(parts))

def git_blob(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()

def inspect(data):
    if not 0 < len(data) <= MAX_ARCHIVE:
        raise ValueError("archive size")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        names = [entry.filename for entry in entries]
        if len(entries) > 5000 or len(set(names)) != len(names):
            raise ValueError("duplicate or excessive ZIP entries")
        for entry in entries:
            path = PurePosixPath(entry.filename)
            if path.is_absolute() or ".." in path.parts or "\\" in entry.filename or entry.flag_bits & 1:
                raise ValueError("unsafe archive entry")
        if sum(entry.file_size for entry in entries) > MAX_EXPANDED:
            raise ValueError("expanded archive size")
        if archive.testzip() is not None:
            raise ValueError("CRC mismatch")
        if "manifest.json" not in names or archive.getinfo("manifest.json").file_size > 256 * 1024:
            raise ValueError("manifest missing or oversized")
        manifest = json.loads(archive.read("manifest.json"), object_pairs_hook=unique_json)
        gecko = manifest.get("browser_specific_settings", manifest.get("applications", {})).get("gecko", {})
        if gecko.get("id") != ADDON_ID or manifest.get("version") != VERSION:
            raise ValueError("unexpected provider identity or version")
        lower = gecko.get("strict_min_version")
        upper = gecko.get("strict_max_version")
        if not version_tuple(lower) <= HOST <= version_tuple(upper, True):
            raise ValueError("host outside declared compatibility range")
        calendar = [name for name in names if name.endswith("/gdataCalendar.sys.mjs") or name == "gdataCalendar.sys.mjs"]
        if len(calendar) != 1:
            raise ValueError("provider calendar module missing or ambiguous")
        provider = archive.read(calendar[0])
        return {
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "version": VERSION,
            "addon_id": ADDON_ID,
            "strict_min_version": lower,
            "strict_max_version": upper,
            "host": "158.0.1",
            "host_in_declared_range": True,
            "permissions": manifest.get("permissions", []),
            "experiment_apis": sorted(manifest.get("experiment_apis", {})),
            "provider_module": calendar[0],
            "provider_blob": git_blob(provider),
            "matches_reviewed_upstream_blob": git_blob(provider) == UPSTREAM_BLOB,
            "archive_entries": len(entries),
            "signature_verified": False,
            "native_host_tested": False,
        }

def self_test():
    base = {"version": VERSION, "browser_specific_settings": {"gecko": {
        "id": ADDON_ID, "strict_min_version": "128.0", "strict_max_version": "161.*"}}}
    def fixture(change=None, extra=(), provider=True):
        m = json.loads(json.dumps(base))
        if change:
            change(m)
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as archive:
            archive.writestr("manifest.json", json.dumps(m))
            if provider:
                archive.writestr("legacy/modules/gdataCalendar.sys.mjs", "synthetic")
            for name in extra:
                archive.writestr(name, "synthetic")
        return out.getvalue()
    def reject(data, fragment):
        try:
            inspect(data)
        except ValueError as exc:
            assert fragment in str(exc), str(exc)
        else:
            raise AssertionError("invalid fixture was accepted")
    valid = inspect(fixture())
    assert valid["host_in_declared_range"] and not valid["matches_reviewed_upstream_blob"]
    assert not valid["native_host_tested"] and not valid["signature_verified"]
    assert version_tuple("158.*", True) > HOST
    reject(fixture(lambda m: m.update(version="128.5.12")), "identity")
    reject(fixture(lambda m: m["browser_specific_settings"]["gecko"].update(id="synthetic")), "identity")
    reject(fixture(lambda m: m["browser_specific_settings"]["gecko"].update(strict_max_version="157.*")), "compatibility")
    reject(fixture(lambda m: m["browser_specific_settings"]["gecko"].update(strict_min_version="159.0")), "compatibility")
    reject(fixture(lambda m: m["browser_specific_settings"]["gecko"].pop("strict_max_version")), "compatibility version")
    reject(fixture(extra=("../escape",)), "unsafe")
    reject(fixture(provider=False), "missing")
    reject(fixture(extra=("other/gdataCalendar.sys.mjs",)), "ambiguous")
    print("9 synthetic XPI fixture groups passed (one positive, eight negative).")


# Review pins from the independent 21.12 archive download and upstream source reads.
ARCHIVE_SHA256 = "bb47c959a480fc7d7775681de962d9c8db38a5b6dd9185b13a2ea24b183165d7"
SESSION_BLOB = "a757b612d52f3a7b83b1e257a6044fcbd24e3805"
SESSION_PATH = "legacy/modules/gdataSession.sys.mjs"
CALENDAR_PATH = "legacy/modules/gdataCalendar.sys.mjs"


# Exact upstream method, MPL-2.0 (kewisch/gdata-provider, 871b3a37e2a8).
# Compare only these bytes; never dump session contents (may contain build data).
UPSTREAM_PAGINATION = b"  asyncPaginatedRequest: async function(aRequest, onFirst, onEach, onLast) {\n    let data = await this.asyncItemRequest(aRequest);\n\n    if (onFirst) {\n      await onFirst(data);\n    }\n\n    if (onEach) {\n      await onEach(data);\n    }\n\n    if (data.nextPageToken) {\n      aRequest.addQueryParameter(\"pageToken\", data.nextPageToken);\n      return await this.asyncPaginatedRequest(aRequest, null, onEach, onLast);\n    } else if (onLast) {\n      return await onLast(data);\n    }\n\n    return null;\n  },"

def pagination_diagnostic(source):
    start_marker = b"  asyncPaginatedRequest: async function("
    end_marker = b"\n  },"
    if source.count(start_marker) != 1:
        return {"method_present": False, "method_matches": False}
    start = source.index(start_marker)
    end = source.find(end_marker, start)
    if end < 0:
        return {"method_present": False, "method_matches": False}
    method = source[start:end+len(end_marker)]
    return {"method_present": True, "method_matches": method == UPSTREAM_PAGINATION,
            "method_sha256": hashlib.sha256(method).hexdigest(),
            "upstream_method_sha256": hashlib.sha256(UPSTREAM_PAGINATION).hexdigest()}

def inspect_pinned(data, archive_sha=ARCHIVE_SHA256,
                   calendar_blob=UPSTREAM_BLOB, session_blob=SESSION_BLOB):
    # Check raw bytes first, before parsing or trusting any ZIP metadata.
    if not 0 < len(data) <= MAX_ARCHIVE:
        raise ValueError("archive size")
    if hashlib.sha256(data).hexdigest() != archive_sha:
        raise ValueError("archive SHA-256 mismatch")
    result = inspect(data)
    if result["provider_module"] != CALENDAR_PATH or result["provider_blob"] != calendar_blob:
        raise ValueError("calendar module path or blob mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        sessions = [n for n in archive.namelist()
                    if n == "gdataSession.sys.mjs" or n.endswith("/gdataSession.sys.mjs")]
        if sessions != [SESSION_PATH]:
            raise ValueError("session module missing, misplaced or ambiguous")
        session = archive.read(SESSION_PATH)
        actual = git_blob(session)
        if actual != session_blob:
            diagnostic = pagination_diagnostic(session)
            raise ValueError("session module blob mismatch: " + json.dumps({
                "archive_sha256": result["sha256"], "calendar_blob": result["provider_blob"],
                "actual_session_blob": actual, "expected_session_blob": session_blob,
                "session_bytes": len(session), **diagnostic}, sort_keys=True))
    result.update(archive_pin_verified=True, calendar_pin_verified=True,
                  session_module=SESSION_PATH, session_blob=actual,
                  session_pin_verified=True)
    return result


# Observed in the 23.12 CI download of the previously SHA-256-pinned XPI.
# This is NOT a source equivalence claim or a provider authentication pin.
OBSERVED_XPI_SESSION_BLOB = "9ccee77edf150a522227af5addcc08c604b0f0f4"

def verify_method_evidence(data, archive_sha=ARCHIVE_SHA256, calendar_blob=UPSTREAM_BLOB,
                           observed_session_blob=OBSERVED_XPI_SESSION_BLOB):
    result = inspect_pinned(data, archive_sha, calendar_blob, observed_session_blob)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        diagnostic = pagination_diagnostic(archive.read(SESSION_PATH))
    if not diagnostic["method_matches"]:
        raise ValueError("pagination method mismatch")
    result["observed_session_pin_verified"] = result.pop("session_pin_verified")
    result["full_session_upstream_match"] = result["session_blob"] == SESSION_BLOB
    result.update(diagnostic)
    return result

def pinned_self_test():
    manifest = {"version": VERSION, "browser_specific_settings": {"gecko": {
        "id": ADDON_ID, "strict_min_version": "128.0", "strict_max_version": "161.*"}}}
    cal, session = b"synthetic calendar", b"synthetic session"
    def archive(entries):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("manifest.json", json.dumps(manifest))
            for name, value in entries:
                z.writestr(name, value)
        return out.getvalue()
    def check(data, digest=None):
        return inspect_pinned(data, digest or hashlib.sha256(data).hexdigest(),
                              git_blob(cal), git_blob(session))
    def reject(data, message, digest=None):
        try:
            check(data, digest)
        except ValueError as exc:
            assert message in str(exc), str(exc)
        else:
            raise AssertionError("invalid pinned fixture accepted")
    valid = archive([(CALENDAR_PATH, cal), (SESSION_PATH, session)])
    out = check(valid)
    assert out["archive_pin_verified"] and out["calendar_pin_verified"] and out["session_pin_verified"]
    assert out["session_blob"] == git_blob(session)
    assert not out["signature_verified"] and not out["native_host_tested"]
    reject(valid, "archive SHA-256 mismatch", "0" * 64)
    reject(archive([(CALENDAR_PATH, cal+b"x"), (SESSION_PATH, session)]), "calendar module")
    reject(archive([(CALENDAR_PATH, cal), (SESSION_PATH, session+b"x")]), "session module blob mismatch")
    reject(archive([(CALENDAR_PATH, cal)]), "session module missing")
    reject(archive([(CALENDAR_PATH, cal), ("other/gdataSession.sys.mjs", session)]), "misplaced")
    reject(archive([(CALENDAR_PATH, cal), (SESSION_PATH, session),
                    ("other/gdataSession.sys.mjs", session)]), "ambiguous")
    reject(archive([("other/gdataCalendar.sys.mjs", cal), (SESSION_PATH, session)]), "calendar module")
    assert pagination_diagnostic(UPSTREAM_PAGINATION)["method_matches"]
    assert not pagination_diagnostic(UPSTREAM_PAGINATION.replace(b"return null", b"return false"))["method_matches"]
    assert not pagination_diagnostic(b"missing")["method_present"]
    assert not pagination_diagnostic(UPSTREAM_PAGINATION*2)["method_present"]
    method_fixture = archive([(CALENDAR_PATH, cal), (SESSION_PATH, UPSTREAM_PAGINATION)])
    method_result = verify_method_evidence(method_fixture, hashlib.sha256(method_fixture).hexdigest(),
                                           git_blob(cal), git_blob(UPSTREAM_PAGINATION))
    assert method_result["method_matches"] and method_result["observed_session_pin_verified"]
    assert not method_result["full_session_upstream_match"]
    assert not method_result["signature_verified"] and not method_result["native_host_tested"]
    try:
        verify_method_evidence(valid, hashlib.sha256(valid).hexdigest(), git_blob(cal), git_blob(session))
    except ValueError as exc:
        assert "pagination method mismatch" in str(exc)
    else:
        raise AssertionError("method evidence accepted nonmatching method")
    print("8 pinned XPI fixture groups, 4 method diagnostic assertions and 2 method-evidence fixture groups passed.")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xpi", type=Path, nargs="?")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--method-evidence", action="store_true", help="separate diagnostic, not full source equivalence")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        pinned_self_test()
    if args.xpi:
        with args.xpi.open("rb") as stream:
            data = stream.read(MAX_ARCHIVE + 1)
        result = verify_method_evidence(data) if args.method_evidence else inspect_pinned(data)
        print(json.dumps(result, indent=2, sort_keys=True))
    elif not args.self_test:
        parser.error("provide an XPI or --self-test")

if __name__ == "__main__":
    main()
