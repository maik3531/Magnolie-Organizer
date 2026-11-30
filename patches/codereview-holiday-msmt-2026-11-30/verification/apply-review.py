#!/usr/bin/env python3
"""Replay and bind the regional, multiple-source and MŠMT review patches (#860)."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def paths(patch):
    raw = subprocess.check_output(["git", "apply", "--numstat", "-z", "--", str(patch)])
    return [part.split(b"\t", 2)[2].decode() for part in raw.split(b"\0") if part]


def apply(root, manifest, patch, zero=False):
    assert digest(patch) == manifest["patchSHA256"], "Patch bytes changed: " + str(patch)
    assert set(paths(patch)) == {row["path"] for row in manifest["files"]}, "Unexpected patch file set"
    for row in manifest["files"]:
        if "beforeSHA256" in row:
            assert digest(root / row["path"]) == row["beforeSHA256"], "Source base differs: " + row["path"]
    flags = ["--unidiff-zero"] if zero else []
    subprocess.run(["git", "apply", *flags, "--check", "--", str(patch)], check=True)
    subprocess.run(["git", "apply", *flags, "--", str(patch)], check=True)
    actual = {row["path"]: digest(root / row["path"]) for row in manifest["files"]}
    assert actual == {row["path"]: row["sha256"] for row in manifest["files"]}, "Applied files differ"
    return actual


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
        assert os.environ["GITHUB_REF"] == "refs/heads/review/holiday-msmt-860-20261130", "Unexpected review branch"
    previous = root / manifest["basePackage"]
    previous_manifest = previous / "product-source-manifest.json"
    assert digest(previous_manifest) == manifest["baseManifestSHA256"], "Multiple-source manifest changed"
    multi = json.loads(previous_manifest.read_text())
    regional_package = root / multi["basePackage"]
    regional_manifest = regional_package / "product-source-manifest.json"
    assert digest(regional_manifest) == multi["baseManifestSHA256"], "Regional manifest changed"
    regional = json.loads(regional_manifest.read_text())
    regional_patch = regional_package / "product-regional-expansion-860.patch"
    subprocess.run([sys.executable, str(regional_package / "verification/materialize-patch.py"),
                    "--manifest", str(regional_manifest), "--output", str(regional_patch)], check=True)
    assert regional["patchSHA256"] == multi["basePatchSHA256"], "Regional dependency changed"
    apply(root, regional, regional_patch)
    args.proof.mkdir(parents=True, exist_ok=True)
    legacy = args.proof / "legacy-catalog-data.py"
    legacy.write_bytes((root / "magnolie-organizer/bin/magnolie_holiday_catalog_data.py").read_bytes())
    assert multi["patchSHA256"] == manifest["basePatchSHA256"], "Multiple-source dependency changed"
    apply(root, multi, previous / multi["patch"], zero=True)
    # Keep the earlier delivery's exact assumptions and evidence intact. Run its
    # source binding and generator checks on that exact stage, before extension.
    subprocess.run([sys.executable, "-B", str(previous / "verification/verify-source-binding.py")], check=True)
    subprocess.run([sys.executable, "-B", str(previous / "sources/men/verify_generator.py"), str(root),
                    "--baseline-source", str(legacy)], check=True)
    shutil.copyfile(previous / "sources/men/generator-verification.json", args.proof / "baseline-generator-verification.json")
    (args.proof / "routing-before-cz.json").write_bytes((root / "contracts/holiday-source-routing.json").read_bytes())
    (args.proof / "catalog-before-cz.py").write_bytes((root / "magnolie-organizer/bin/magnolie_holiday_catalog_data.py").read_bytes())
    actual = apply(root, manifest, package / manifest["patch"], zero=True)
    subprocess.run(["git", "diff", "--check"], check=True)
    result = dict(reviewCommit=head, reviewRef=os.environ.get("GITHUB_REF"), productMain=manifest["productMain"],
                  regionalPatchSHA256=regional["patchSHA256"], multipleSourcePatchSHA256=multi["patchSHA256"],
                  patchSHA256=manifest["patchSHA256"], appliedSourceSHA256=actual,
                  scope="Exact regional base, verified multiple-source stage, additional MŠMT patch; disposable checkout")
    (args.proof / "applied-sources.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
