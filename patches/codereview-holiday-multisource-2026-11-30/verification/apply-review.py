#!/usr/bin/env python3
"""Bind the cumulative regional base and incremental source-routing patch (Refs #860)."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def paths(patch):
    raw = subprocess.check_output(["git", "apply", "--numstat", "-z", "--", str(patch)])
    return [part.split(b"\t", 2)[2].decode() for part in raw.split(b"\0") if part]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proof", type=Path, required=True)
    args = parser.parse_args()
    root = Path.cwd()
    package = Path(__file__).resolve().parents[1]
    manifest = json.loads((package / "product-source-manifest.json").read_text())
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if os.environ.get("GITHUB_SHA"):
        assert head == os.environ["GITHUB_SHA"], "Unexpected checkout commit"
        assert os.environ["GITHUB_REF"] == "refs/heads/review/holiday-multisource-860-20261130", "Unexpected review branch"
    base_package = root / manifest["basePackage"]
    base_manifest = base_package / "product-source-manifest.json"
    assert digest(base_manifest) == manifest["baseManifestSHA256"], "Regional baseline manifest changed"
    baseline = json.loads(base_manifest.read_text())
    base_patch = base_package / "product-regional-expansion-860.patch"
    subprocess.run([sys.executable, str(base_package / "verification/materialize-patch.py"),
                    "--manifest", str(base_manifest), "--output", str(base_patch)], check=True)
    assert digest(base_patch) == manifest["basePatchSHA256"] == baseline["patchSHA256"], "Base patch mismatch"
    subprocess.run(["git", "apply", "--check", "--", str(base_patch)], check=True)
    subprocess.run(["git", "apply", "--", str(base_patch)], check=True)
    assert {name: digest(root / name) for name in paths(base_patch)} == {
        row["path"]: row["sha256"] for row in baseline["files"]}, "Applied regional base differs"
    args.proof.mkdir(parents=True, exist_ok=True)
    (args.proof / "legacy-catalog-data.py").write_bytes((root / "magnolie-organizer/bin/magnolie_holiday_catalog_data.py").read_bytes())
    patch = package / manifest["patch"]
    assert digest(patch) == manifest["patchSHA256"], "Incremental patch mismatch"
    assert set(paths(patch)) == {row["path"] for row in manifest["files"]}, "Patch file set changed"
    assert all(digest(root / row["path"]) == row["beforeSHA256"] for row in manifest["files"]), "Incremental source base differs"
    # Three generated data files contain multi-megabyte single-line legacy
    # constants. Their unchanged context is omitted; exact before/after hashes
    # above and below bind these edits to the complete source bytes.
    subprocess.run(["git", "apply", "--unidiff-zero", "--check", "--", str(patch)], check=True)
    subprocess.run(["git", "apply", "--unidiff-zero", "--", str(patch)], check=True)
    subprocess.run(["git", "diff", "--check"], check=True)
    actual = {row["path"]: digest(root / row["path"]) for row in manifest["files"]}
    assert actual == {row["path"]: row["sha256"] for row in manifest["files"]}, "Applied multi-source code differs"
    result = dict(reviewCommit=head, reviewRef=os.environ.get("GITHUB_REF"), basePatchSHA256=manifest["basePatchSHA256"],
                  patchSHA256=manifest["patchSHA256"], appliedSourceSHA256=actual,
                  scope="Exact regional base plus incremental review patch, disposable runner checkout only")
    args.proof.mkdir(parents=True, exist_ok=True)
    (args.proof / "applied-sources.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
