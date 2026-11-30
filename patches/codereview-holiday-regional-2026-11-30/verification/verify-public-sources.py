#!/usr/bin/env python3
"""Verify the regional supplement against the archived, exact #860 baseline.

This runs offline public fact/reproduction checks. Private government and church
captures are not rechecked. All licensed OpenHolidays original JSON files are checked in full.
The earlier CI evidence is preserved and bound, not presented as a new test run.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile


PACKAGE = Path(__file__).resolve().parents[1]
REVIEW_REPO = Path(__file__).resolve().parents[3]
SOURCES = PACKAGE / "sources"
CATALOG = "contracts/holiday-official-catalog.json"
CHRISTMAS = "contracts/holiday-festival-identities.json"
BASE_SHA = "c34a78429f1fdd8747b5752642831d9921be05dc8f88f86ab52aef5c5e9464b2"
CHRISTMAS_SHA = "5bbd8dbc910feaeecb8287877bbddfceade7e05299a1212c8da20010c1ee45aa"
OLD_PACKAGE = "patches/codereview-holiday-global-2026-11-29"
OLD_PATCH = OLD_PACKAGE + "/product-global-expansion-860.patch"
OLD_PATCH_SHA = "bba85c596c8b63c8a6fba372cdea2efe4a16de212919fa404f57bd2874e2b815"
OLD_COMMIT = "757dcd449c510b401487cbfe37ae84b3cca330ae"
OLD_CI = OLD_PACKAGE + "/proof/ci/46312169927"
ARCHIVED_HASHES = {
    OLD_PACKAGE + "/product-source-manifest.json": "79ae3f0ed873f119bdbbaea2c0201b169c8aa5ca587cf7239b8e52ee07fbdfe6",
    OLD_CI + "/ci-summary-46312169927.json": "3dfc74b542b518b7e0099cf17fe77ac10979af06d25c59c035268074affa1d91",
    OLD_CI + "/desktop-applied-sources.json": "0dad20e8872daf8933abb89a1d8282a465b204256895b62e79720a3693132ab8",
    OLD_CI + "/tablet-applied-sources.json": "0dad20e8872daf8933abb89a1d8282a465b204256895b62e79720a3693132ab8",
    OLD_CI + "/macos-applied-sources.json": "0dad20e8872daf8933abb89a1d8282a465b204256895b62e79720a3693132ab8",
    OLD_CI + "/windows-applied-sources.json": "6de268c58b1546b482e1669938dcb5c2996049c99e3a45d52062deca9d4ca63f",
}
SHARDS = {
    "nordic-british": "catalog-shard.json",
    "asia-arabic": "asia-arabic-country-shard.json",
    "anglophone": "holiday-official-catalog.anglophone-regional.json",
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def git_bytes(path):
    return subprocess.check_output(["git", "-C", str(REVIEW_REPO), "show", "HEAD:" + path], timeout=30)


def archived_bytes(path, expected):
    committed = git_bytes(path)
    require(sha(committed) == expected, "Archived Git bytes changed: " + path)
    require((REVIEW_REPO / path).read_bytes() == committed, "Archived working-tree bytes changed: " + path)
    return committed


def reconstruct_baseline(temporary):
    archive = {name: json.loads(archived_bytes(name, digest)) for name, digest in ARCHIVED_HASHES.items()}
    manifest = archive[OLD_PACKAGE + "/product-source-manifest.json"]
    expected_files = {entry["path"]: entry["sha256"] for entry in manifest["files"]}
    require(len(expected_files) == len(manifest["files"]) == 127, "Old 127-file manifest changed")
    require(manifest["patchSHA256"] == OLD_PATCH_SHA, "Old patch manifest binding changed")
    require(expected_files[CATALOG] == BASE_SHA and expected_files[CHRISTMAS] == CHRISTMAS_SHA,
            "Old catalog/Christmas source binding changed")
    summary = archive[OLD_CI + "/ci-summary-46312169927.json"]
    require(summary["reviewCommit"] == OLD_COMMIT and summary["patchSHA256"] == OLD_PATCH_SHA,
            "Old successful CI identity changed")
    require(summary["run"]["id"] == 46312169927 and summary["run"]["conclusion"] == "success",
            "Old CI result is not the archived successful run")
    require({job["name"] for job in summary["jobs"]} == {
        "desktop-provider", "tablet-jvm-service", "macos-swift-service", "windows-setup"}, "Old CI jobs changed")
    require(all(job["conclusion"] == "success" and job["all127AppliedSourceHashesMatch"] is True
                and job["patchSHA256"] == OLD_PATCH_SHA for job in summary["jobs"]), "Old job binding changed")
    for name in ("desktop", "tablet", "macos", "windows"):
        binding = archive[f"{OLD_CI}/{name}-applied-sources.json"]
        require(binding["reviewCommit"] == OLD_COMMIT and binding["patchSHA256"] == OLD_PATCH_SHA
                and binding["appliedSourceSHA256"] == expected_files, "Old applied-source manifest mismatch: " + name)
    patch_bytes = archived_bytes(OLD_PATCH, OLD_PATCH_SHA)
    patch = temporary / "previous-global.patch"
    patch.write_bytes(patch_bytes)
    baseline_path = temporary / CATALOG
    baseline_path.parent.mkdir(parents=True)
    original = git_bytes(CATALOG)  # The CI working tree has already received the new patch; HEAD has not.
    baseline_path.write_bytes(original)
    command = ["git", "apply", "--include=" + CATALOG]
    subprocess.run(command + ["--check", "--", str(patch)], cwd=temporary, check=True,
                   text=True, capture_output=True, timeout=30)
    subprocess.run(command + ["--", str(patch)], cwd=temporary, check=True,
                   text=True, capture_output=True, timeout=30)
    baseline_bytes = baseline_path.read_bytes()
    require(sha(baseline_bytes) == BASE_SHA, "Reconstructed old catalog has the wrong bytes")
    return baseline_path, {
        "catalogSHA256": BASE_SHA, "catalogBytes": len(baseline_bytes),
        "method": "git show HEAD:contracts/holiday-official-catalog.json; git apply --include for the archived global patch in a temporary directory",
        "headCatalogSHA256": sha(original), "oldPatch": OLD_PATCH, "oldPatchSHA256": OLD_PATCH_SHA,
        "archivedCI": {"run": summary["run"], "reviewCommit": OLD_COMMIT, "jobs": 4,
                       "appliedSourceBindingsPerJob": 127, "executedAgain": False},
        "archivedInputSHA256": ARCHIVED_HASHES,
    }


def materialize_public_parents(baseline, catalog):
    changed_entries = attachments = 0
    for country, profile in catalog["countries"].items():
        parents = profile.get("publicParentRegions", {})
        original_scopes = set(baseline["countries"][country]["regions"]) | {""}
        require(set(parents) <= set(profile["regions"]), country + ": unknown child scope")
        for child, codes in parents.items():
            require(isinstance(codes, list) and set(codes) <= original_scopes,
                    child + ": unreviewed or recursively inferred public parent")
        for row in profile["entries"]:
            if row["art"] != "public-holiday" or row["nationwide"]:
                continue
            original = set(row["regions"])
            additions = [child for child, codes in parents.items()
                         if original.intersection(codes) and child not in original]
            if additions:
                row["regions"].extend(additions)
                changed_entries += 1
                attachments += len(additions)
    return {"changedEntries": changed_entries, "addedRegionMemberships": attachments}


def assemble_catalog(baseline):
    expected = copy.deepcopy(baseline)
    affected = set()
    integration = {}
    for group, filename in SHARDS.items():
        path = SOURCES / group / filename
        shard = read_json(path)
        require(shard["schemaVersion"] == 2 and shard["reviewedOn"] == "2026-11-30", group + ": wrong shard version/date")
        countries = set(shard["countries"])
        require(countries <= set(baseline["countries"]) and not countries.intersection(affected),
                group + ": overlapping shard or new country identity")
        affected.update(countries)
        expected["countries"].update(copy.deepcopy(shard["countries"]))
        integration[group] = {"sha256": sha(path.read_bytes()), "countries": sorted(countries),
                              "entries": sum(len(p["entries"]) for p in shard["countries"].values())}
    require(len(affected) == 16, "Reviewed supplement must contain exactly 16 distinct country profiles")
    nordic_base = read_json(SOURCES / "nordic-british/baseline-countries.json")["countries"]
    require(nordic_base == {c: baseline["countries"][c] for c in integration["nordic-british"]["countries"]},
            "Nordic baseline is not the archived catalog")
    expected["reviewedOn"] = "2026-11-30"
    school_before = {c: [copy.deepcopy(row) for row in p["entries"] if row["art"] == "school-holiday"]
                     for c, p in expected["countries"].items()}
    coverage_before = {c: (copy.deepcopy(p["publicCoverage"]), copy.deepcopy(p["schoolCoverage"]))
                       for c, p in expected["countries"].items()}
    materialization = materialize_public_parents(baseline, expected)
    for country, profile in expected["countries"].items():
        require(school_before[country] == [r for r in profile["entries"] if r["art"] == "school-holiday"],
                "Parent materialization changed school entries: " + country)
        require(coverage_before[country] == (profile["publicCoverage"], profile["schoolCoverage"]),
                "Parent materialization changed replacement authority: " + country)
    repeated = copy.deepcopy(expected)
    require(materialize_public_parents(baseline, repeated)["addedRegionMemberships"] == 0 and repeated == expected,
            "Explicit public parent materialization must be idempotent")
    return expected, affected, integration, materialization


def first_difference(expected, actual, path="catalog"):
    if type(expected) is not type(actual):
        return path + ": type"
    if isinstance(expected, dict):
        if expected.keys() != actual.keys():
            return path + ": keys"
        for key in expected:
            if expected[key] != actual[key]:
                return first_difference(expected[key], actual[key], path + "." + key)
    elif isinstance(expected, list):
        if len(expected) != len(actual):
            return path + ": length"
        for index, (left, right) in enumerate(zip(expected, actual)):
            if left != right:
                return first_difference(left, right, f"{path}[{index}]")
    return path + ": value"


def verify_integration(baseline, expected, actual, affected):
    require(actual == expected, "Complete catalog differs from reviewed reconstruction: " + first_difference(expected, actual))
    untouched = set(baseline["countries"]) - affected
    require(len(untouched) == 20, "Expected exactly 20 untouched profiles")
    new_empty_keys = 0
    for country, old in baseline["countries"].items():
        current = actual["countries"][country]
        if country in untouched:
            require(current == old, "Untouched country profile changed: " + country)
        for key in ("publicCoverage", "schoolCoverage"):
            previous, present = old[key], current[key]
            require(previous.keys() <= present.keys(), country + ": old coverage key removed")
            require(all(present[scope] == value for scope, value in previous.items()), country + ": old coverage changed")
            additions = present.keys() - previous.keys()
            require(all(present[scope] == [] for scope in additions), country + ": new annual replacement authority")
            new_empty_keys += len(additions)
    return {"completeCatalogEqual": True, "affectedCountries": sorted(affected),
            "untouchedCountries": sorted(untouched), "oldCoverageKeysPreserved": True,
            "newCoverageKeys": new_empty_keys, "newCoverageKeysAreEmpty": True,
            "countries": len(actual["countries"]), "entries": sum(len(p["entries"]) for p in actual["countries"].values()),
            "explicitScopes": sum(len(p["regions"]) for p in actual["countries"].values())}


def verify_provider_originals():
    folder = SOURCES / "openholidays"
    manifest = read_json(folder / "source-manifest.json")
    records = {record["rawFile"]: record for record in manifest["records"]}
    require(len(records) == len(manifest["records"]) == 142, "Provider original-response inventory changed")
    paths = list((folder / "raw").iterdir())
    require(all(path.is_file() and not path.is_symlink() for path in paths), "Provider originals must be regular files")
    names = [path.relative_to(folder).as_posix() for path in paths]
    require(len(names) == len(set(names)) == 142 and set(names) == set(records), "Provider original-file inventory differs")
    for name in names:
        require(name.startswith("raw/") and Path(name).name == name.removeprefix("raw/") and name.endswith(".json"),
                "Unsafe provider original-file path")
        body, record = (folder / name).read_bytes(), records[name]
        require(sha(body) == record["sha256"] and len(body) == record["bytes"] and record["status"] == 200,
                "Provider original-response binding mismatch: " + name)
        require(len(json.loads(body)) == record["records"], "Provider original-response record count mismatch: " + name)
    return {"originalResponsesRehashed": 142, "originalResponseLayout": "individual-json-files",
            "manifestSHA256": sha((folder / "source-manifest.json").read_bytes())}


def source_hashes():
    return {str(p.relative_to(PACKAGE)): sha(p.read_bytes()) for p in sorted(SOURCES.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts}


def run_checks(product_root, baseline_path, proof, report):
    commands = [
        ("nordic-british", "build.py", "--check"),
        ("nordic-british", "verify.py", "--report", str(proof / "nordic-public.json")),
        ("asia-arabic", "verify.py", "--base-catalog", str(baseline_path), "--output", str(proof / "asia-arabic-public.json")),
        ("anglophone", "verify_catalog.py", "--base-catalog", str(baseline_path), "--report", str(proof / "anglophone-public.json")),
        ("easter-regions", "verify.py", "--product-root", str(product_root), "--report", str(proof / "culture-public.json")),
        ("openholidays", "verify.py", "--product-root", str(product_root), "--report", str(proof / "provider-public.json")),
    ]
    for index, (group, *command) in enumerate(commands, 1):
        try:
            result = subprocess.run([sys.executable, "-B", *command], cwd=SOURCES / group,
                                    text=True, capture_output=True, timeout=60)
            output, code = result.stdout + result.stderr, result.returncode
        except subprocess.TimeoutExpired as error:
            output = "Public source check exceeded 60 seconds.\n" + str(error.stdout or "") + str(error.stderr or "")
            code = 124
        name = f"public-source-{index}-{group}.log"
        (proof / name).write_text(output, encoding="utf-8")
        report["checks"].append({"group": group, "command": command, "exitCode": code,
                                  "log": name, "outputSHA256": sha(output.encode())})
        print(f"{group}: {'PASS' if code == 0 else 'FAIL'} ({command[0]})", flush=True)
        if code:
            print(output, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", "--product-root", dest="product_root", type=Path, default=REVIEW_REPO)
    parser.add_argument("--proof", "--proof-dir", dest="proof", type=Path, required=True)
    args = parser.parse_args()
    product_root, proof = args.product_root.resolve(), args.proof.resolve()
    proof.mkdir(parents=True, exist_ok=True)
    report = {"schemaVersion": 1, "issue": 860, "ok": False, "checks": [],
              "privateOriginalSourceBytesRechecked": False,
              "privateOriginalSourceStatus": "NOT RUN: private government and church captures are absent from this public package",
              "legacySourceVerifierExecutedAgainstExpandedCatalog": False,
              "scope": "Offline normalized-fact, source-reproduction and exact product-data integration checks; no new live HTTP, native GUI or device acceptance"}
    try:
        report["reviewHead"] = subprocess.check_output(["git", "-C", str(REVIEW_REPO), "rev-parse", "HEAD"], text=True).strip()
        before = source_hashes()
        report["sourceInputSHA256"] = before
        report["verifierSHA256"] = sha(Path(__file__).read_bytes())
        catalog_bytes = (product_root / CATALOG).read_bytes()
        report["catalogSHA256"] = sha(catalog_bytes)
        with tempfile.TemporaryDirectory(prefix="holiday-regional-baseline-") as directory:
            baseline_path, report["baseline"] = reconstruct_baseline(Path(directory))
            baseline = read_json(baseline_path)
            expected, affected, report["shards"], report["publicParentMaterialization"] = assemble_catalog(baseline)
            report["integration"] = verify_integration(baseline, expected, json.loads(catalog_bytes), affected)
            christmas = (product_root / CHRISTMAS).read_bytes()
            require(sha(christmas) == CHRISTMAS_SHA, "Christmas registry bytes changed")
            report["unchangedChristmasRegistry"] = {"path": CHRISTMAS, "sha256": CHRISTMAS_SHA, "bytes": len(christmas)}
            require(read_json(product_root / "contracts/holiday-cultural-calendar.json") == read_json(SOURCES / "easter-regions/culture-rules.json"),
                    "Product culture contract differs from the reviewed source rules")
            report["licensedProviderOriginals"] = verify_provider_originals()
            run_checks(product_root, baseline_path, proof, report)
        require(before == source_hashes(), "Public source inputs changed during verification")
        require(catalog_bytes == (product_root / CATALOG).read_bytes(), "Product catalog changed during verification")
        require(christmas == (product_root / CHRISTMAS).read_bytes(), "Christmas bytes changed during verification")
        require(len(report["checks"]) == 6 and all(c["exitCode"] == 0 for c in report["checks"]), "Public source verifier failed")
        report["inputsUnchanged"] = True
        report["ok"] = True
    except (AssertionError, OSError, ValueError, subprocess.SubprocessError, KeyError) as error:
        report["error"] = f"{type(error).__name__}: {error}"
        if isinstance(error, subprocess.CalledProcessError):
            report["commandError"] = (error.stderr or b"").decode(errors="replace") if isinstance(error.stderr, bytes) else error.stderr
        print(report["error"], file=sys.stderr)
    (proof / "public-source-integration.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Private government/church source bytes: NOT RECHECKED in public mode.")
    print("Regional public source verification: " + ("PASS" if report["ok"] else "FAIL"))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
