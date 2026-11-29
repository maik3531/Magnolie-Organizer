#!/usr/bin/env python3
"""Verify an explicit public Nordic allowlist and hash-bound review evidence."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MANIFEST = "publication-manifest.json"
FILES = {
    ".gitignore", "README.md", "SOURCE_NOTICES.md", "NORDIC_INDEPENDENT_REVIEW.md",
    "source-rights.json", "source-manifest.json", "catalog-shard.json", "build.py",
    "verify_nordic_independent.py", "check_negative_controls.py", "verify_public_package.py",
    "builder.full.log", "builder.facts.log", "nordic-independent.full.json",
    "nordic-independent.full.log", "nordic-independent.facts.json", "nordic-independent.facts.log",
    "negative-control-results.json", "negative-control-results.log", "capture-mode-guard.json",
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(value, message):
    if not value:
        raise AssertionError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-manifest", action="store_true", help="After intentional review, bind the current allowlisted bytes")
    args = parser.parse_args()
    actual = {str(p.relative_to(ROOT)) for p in ROOT.rglob("*") if p.is_file() and p.name != MANIFEST}
    require(actual == FILES, f"Public file allowlist mismatch: {sorted(actual ^ FILES)}")
    require(not (ROOT / "raw").exists() and not (ROOT / "review-text").exists(), "Original-source directories cannot be published")
    require(not any(p.suffix.lower() in {".html", ".htm", ".pdf", ".txt"} for p in ROOT.rglob("*") if p.is_file()), "Foreign source body format in public package")
    current = {name: {"sha256": sha(ROOT / name), "bytes": (ROOT / name).stat().st_size} for name in sorted(FILES)}
    if args.write_manifest:
        payload = {
            "reviewedOn": "2026-11-29", "issue": 860,
            "containsOriginalSourceBodies": False,
            "manifestSelfExcluded": True,
            "files": current,
        }
        (ROOT / MANIFEST).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    published = json.loads((ROOT / MANIFEST).read_text())
    require(published["files"] == current, "Public package hash/size mismatch")
    require(published["containsOriginalSourceBodies"] is False, "Invalid publication-boundary declaration")

    for kind in ("full", "facts"):
        report = json.loads((ROOT / f"nordic-independent.{kind}.json").read_text())
        require(report["catalogSha256"] == current["catalog-shard.json"]["sha256"], f"Stale catalog binding: {kind}")
        require(report["sourceManifestSha256"] == current["source-manifest.json"]["sha256"], f"Stale source metadata binding: {kind}")
        require(report["checkerSha256"] == current["verify_nordic_independent.py"]["sha256"], f"Stale checker binding: {kind}")
        require(report["success"] is True, f"Failed {kind} report")
        if kind == "full":
            require(report["sourceByteVerification"] == "verified" and report["groupCounts"] == {"pass": 9}, "Full report does not prove all nine groups")
        else:
            require(report["sourceByteVerification"] == "not run (--without-captures)" and report["groupCounts"] == {"skipped": 2, "pass": 7}, "Facts report falsely claims original-source verification")
    negative = json.loads((ROOT / "negative-control-results.json").read_text())
    require(negative["catalogSha256"] == current["catalog-shard.json"]["sha256"], "Stale negative-control catalog")
    require(negative["checkerSha256"] == current["verify_nordic_independent.py"]["sha256"], "Stale negative-control checker")
    require(negative["success"] and negative["sourceCatalogUnmodified"] and len(negative["results"]) == 7 and all(r["detected"] for r in negative["results"]), "Negative controls did not detect seven errors")
    guards = json.loads((ROOT / "capture-mode-guard.json").read_text())
    require(guards["catalogSha256"] == current["catalog-shard.json"]["sha256"], "Stale capture-mode catalog binding")
    require(guards["rawDirectoryAbsent"] and guards["success"] and len(guards["checks"]) == 2 and all(r["failedAsExpected"] for r in guards["checks"]), "Full mode silently fell back without original bytes")
    require(all(r["scriptSha256"] == current[r["script"]]["sha256"] for r in guards["checks"]), "Stale capture-mode script binding")
    rights = json.loads((ROOT / "source-rights.json").read_text())
    require(len(rights["sources"]) == 8 and all(s["rawIncluded"] is False for s in rights["sources"]), "Source rights boundary incomplete")
    print(f"PASS public package: {len(FILES)} allowlisted files, all hashes/sizes bound; full/facts evidence distinct; no original source bodies")


if __name__ == "__main__":
    main()
