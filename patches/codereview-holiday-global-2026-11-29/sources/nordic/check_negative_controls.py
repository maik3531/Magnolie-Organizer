#!/usr/bin/env python3
"""Confirm the independent checker rejects seven real integration/date errors."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=HERE)
    parser.add_argument("--report", type=Path, default=HERE / "negative-control-results.json")
    args = parser.parse_args()
    source = args.source_root.resolve()
    original_bytes = (source / "catalog-shard.json").read_bytes()
    original = json.loads(original_bytes)
    variants = []

    data = deepcopy(original)
    next(r for r in data["countries"]["DK"]["entries"] if r["providerType"] == "Bank")["providerType"] = "Public"
    variants.append(("Danish bank closure promoted to statutory", data))

    data = deepcopy(original)
    next(r for r in data["countries"]["NO"]["entries"] if r["providerType"] == "School" and r["von"] == "2027-09-13")["regions"].append("NO-OSLO-VGS")
    variants.append(("Oslo election closure leaks to upper-secondary schools", data))

    data = deepcopy(original)
    next(r for r in data["countries"]["DK"]["entries"] if r["providerType"] == "School" and r["von"] == "2026-06-27")["bis"] = "2026-08-11"
    variants.append(("Vejle inclusive summer extended by one day", data))

    data = deepcopy(original)
    row = next(r for r in data["countries"]["NO"]["entries"] if r["providerType"] == "Public" and r["von"] == "2027-05-17" and r["name"] == "Whit Monday")
    row["von"] = row["bis"] = "2027-05-18"
    variants.append(("Coinciding Whit Monday incorrectly shifted to Tuesday", data))

    for cc, scope in (("DK", "DK-VEJLE"), ("NO", "NO-OSLO-GR"), ("NO", "NO-OSLO-VGS")):
        data = deepcopy(original)
        data["countries"][cc]["publicCoverage"][scope] = [2026, 2027]
        variants.append((f"National public list incorrectly authorizes replacing local additions in {scope}", data))

    results = []
    with tempfile.TemporaryDirectory(dir=HERE) as temp:
        for name, catalog in variants:
            path = Path(temp) / "mutated.json"
            path.write_text(json.dumps(catalog, ensure_ascii=False), encoding="utf-8")
            run = subprocess.run([
                sys.executable, "-B", str(HERE / "verify_nordic_independent.py"),
                "--source-root", str(source), "--catalog", str(path), "--without-captures",
            ], capture_output=True, text=True)
            failures = [line for line in run.stdout.splitlines() if line.startswith("FAIL ")]
            detected = run.returncode != 0 and bool(failures)
            results.append({"mutation": name, "detected": detected, "failingChecks": failures})
            print(("PASS " if detected else "FAIL ") + name)
    check_bytes = (source / "catalog-shard.json").read_bytes()
    if check_bytes != original_bytes:
        raise AssertionError("Source catalog changed during negative-control run")
    report = {
        "catalogSha256": hashlib.sha256(original_bytes).hexdigest(),
        "checkerSha256": hashlib.sha256((HERE / "verify_nordic_independent.py").read_bytes()).hexdigest(),
        "sourceCatalogUnmodified": True,
        "success": all(row["detected"] for row in results),
        "results": results,
    }
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if report["success"] else 1


if __name__ == "__main__":
    sys.exit(main())
