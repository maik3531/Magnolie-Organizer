#!/usr/bin/env python3
"""Recheck public reviewed facts and their exact integration; no source downloads.

Original government response bytes are deliberately absent from this package.
The retained local full reports document that separate check. This runner must
never label the public semantic/fact check as a new original-source validation.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--proof", type=Path, required=True)
    args = parser.parse_args()
    package = Path(__file__).resolve().parents[1]
    sources = package / "sources"
    args.proof.mkdir(parents=True, exist_ok=True)
    catalog_path = args.repo / "contracts/holiday-official-catalog.json"
    catalog = json.loads(catalog_path.read_text())
    shards = {
        "canada-oceania": "holiday-official-catalog.canada-oceania.json",
        "asia-ukraine": "catalog-shard.json",
        "nordic": "catalog-shard.json",
        "arabic": "arabic-country-shard.json",
    }
    report = {
        "originalSourceBytesRechecked": False,
        "originalSourceStatus": "NOT RUN: no original capture archive in public package",
        "canonicalSHA256": hashlib.sha256(catalog_path.read_bytes()).hexdigest(),
        "integration": {}, "checks": [],
    }
    for group, filename in shards.items():
        path = sources / group / filename
        shard = json.loads(path.read_text())
        for code, profile in shard["countries"].items():
            expected = copy.deepcopy(profile)
            for source in expected["sources"]:
                source["rawFileIncluded"] = False
            actual = catalog["countries"][code]
            assert actual["sourceGroup"] == group, (code, "sourceGroup")
            for key, value in expected.items():
                assert actual[key] == value, (code, key, "source shard / product mismatch")
        report["integration"][group] = {
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "countries": list(shard["countries"]),
            "entries": sum(len(p["entries"]) for p in shard["countries"].values()),
        }
    festival_source = args.repo / "contracts/holiday-festival-identities.json"
    assert festival_source.read_bytes() == (sources / "cultural-festivals/festival-identities.reviewed.json").read_bytes()
    report["festivalIdentitySHA256"] = hashlib.sha256(festival_source.read_bytes()).hexdigest()
    report["culturalSourceStatus"] = "35 licensed original OpenHolidays JSON responses rechecked; other cultural original captures NOT rechecked here"
    commands = [
        ("canada-oceania", "verify_catalog.py", "--without-raw", "--report", str(args.proof / "canada-oceania-public.json")),
        ("asia-ukraine", "verify.py", "--without-captures"),
        ("arabic", "build.py", "--check"),
        ("arabic", "verify.py", "--report", str(args.proof / "arabic-public.json")),
        ("nordic", "build.py", "--without-captures", "--check"),
        ("nordic", "verify_nordic_independent.py", "--without-captures", "--report", str(args.proof / "nordic-public.json")),
        ("nordic", "check_negative_controls.py", "--report", str(args.proof / "nordic-negative-controls.json")),
        ("nordic", "verify_public_package.py"),
        ("cultural-festivals", "build_reviewed_registry.py"),
    ]
    for index, (group, *command) in enumerate(commands):
        result = subprocess.run([sys.executable, "-B", *command], cwd=sources / group,
                                text=True, capture_output=True, timeout=90)
        output = result.stdout + result.stderr
        name = f"public-source-{index + 1}-{group}.log"
        (args.proof / name).write_text(output)
        report["checks"].append({"group": group, "command": command,
                                  "exitCode": result.returncode, "log": name,
                                  "outputSHA256": hashlib.sha256(output.encode()).hexdigest()})
        print(f"{group}: {'PASS' if result.returncode == 0 else 'FAIL'} ({command[0]})", flush=True)
        if result.returncode:
            print(output)
    report["ok"] = all(row["exitCode"] == 0 for row in report["checks"])
    (args.proof / "public-source-integration.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Original source-byte validation: NOT RUN in public mode.")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
