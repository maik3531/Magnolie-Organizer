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

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xpi", type=Path, nargs="?")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
    if args.xpi:
        with args.xpi.open("rb") as stream:
            data = stream.read(MAX_ARCHIVE + 1)
        print(json.dumps(inspect(data), indent=2, sort_keys=True))
    elif not args.self_test:
        parser.error("provide an XPI or --self-test")

if __name__ == "__main__":
    main()
