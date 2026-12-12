#!/usr/bin/env python3
"""Exercise the two archive helper routes with existing valid repository fixtures.

This is a host stdio check, not a packaged macOS runtime or restore acceptance.
It requires the normal, explicitly prepared phonenumbers cache and GNU msgfmt.
"""

import argparse
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    root = args.repo_root.resolve(strict=True)
    beta = root / "Magnolie-Organizer-macOS-Beta"
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(beta / "tools"))
    import project_import_helper as projector

    exact_test = runpy.run_path(str(beta / "tests/test_archive_exact_book.py"))
    cases = [
        ("archive_payload", "linux-ordinal.magnolie",
         (root / "magnolie-organizer-windows/tests/fixtures/linux-ordinal.magnolie").read_bytes()),
        ("archive_payload", "windows-ordinal.magnolie",
         (root / "magnolie-organizer/pruefungen/fixtures/windows-ordinal.magnolie").read_bytes()),
        ("archive_exact_book", "exact-book.magnolie", exact_test["archive"]()),
    ]
    results = []
    with tempfile.TemporaryDirectory(prefix="magnolie-785-stdio-") as temporary:
        directory = projector.canonical_temporary_root(temporary)
        bundle = directory / "ImportHelper"
        snapshot = projector.input_snapshot(root)
        manifest = projector.project_snapshot(snapshot, bundle)
        projector.project_snapshot(snapshot, bundle, verify=True)
        manifest_sha = sha256((bundle / "manifest.json").read_bytes())
        for kind, name, raw in cases:
            header = {
                "schema": 1, "format": kind, "name": name, "language": "de",
                "timeZone": "Europe/Berlin", "homeCountry": "DE",
                "byteLength": len(raw), "sha256": sha256(raw),
            }
            process = subprocess.run(
                [sys.executable, "-I", "-S", "-B", str(bundle / "helper.py")],
                input=json.dumps(header).encode("utf-8") + b"\n" + raw,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                cwd=directory, timeout=60, check=True,
            )
            if process.stderr or not process.stdout.endswith(b"\n"):
                raise AssertionError(f"Unexpected helper stream for {name}")
            archive = json.loads(raw)
            expected = {
                "schema": 1, "ok": True, "format": kind, "name": name,
                "sourceSHA256": header["sha256"],
                "parserManifestSHA256": manifest_sha,
                "archive": {"fassung": archive["fassung"],
                            "datenschema": archive["datenschema"],
                            "sha256": archive["sha256"].lower()},
            }
            if json.loads(process.stdout) != expected:
                raise AssertionError(f"Archive receipt differs for {name}")
            results.append({"format": kind, "fixture": name, "bytes": len(raw),
                            "source_sha256": header["sha256"], "status": "passed"})
    proof = {"scope": "host stdio only; no native restore or packaged runtime",
             "python": sys.version, "cases": results,
             "manifest_sha256": manifest_sha, "projection_verified": True,
             "projection_files": len(manifest["generated"])}
    encoded = json.dumps(proof, indent=2) + "\n"
    if args.output is not None:
        args.output.write_text(encoded, encoding="utf-8")
    print(encoded, end="")


if __name__ == "__main__":
    main()
