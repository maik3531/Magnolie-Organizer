#!/usr/bin/env python3
"""Offline reproduction of #864's PR-198 correction; needs git, node, Python 3.12+."""
from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
MANIFEST = json.loads((HERE / "manifest.json").read_text())
CSV_PATH = MANIFEST["csv_path"]
SUBDIVISION_PATH = MANIFEST["subdivisions_path"]


def run(args, *, cwd=None, expect=0, input=None):
    result = subprocess.run(args, cwd=cwd, input=input, capture_output=True)
    if expect is not None and result.returncode != expect:
        raise AssertionError(f"{args!r}: exit {result.returncode}; {result.stderr.decode(errors='replace')}")
    return result


def sha(data):
    return hashlib.sha256(data).hexdigest()


def records(data):
    return list(csv.reader(io.StringIO(data.decode("utf-8-sig")), delimiter=";"))[1:]


def probe(csv_path, subdivisions=None, *, legacy=False):
    script = HERE / ("historical/probe-v1.cjs" if legacy else "probe.cjs")
    result = run(["node", str(script), str(csv_path), str(subdivisions or HERE / "fixtures/subdivisions.csv")], expect=None)
    assert result.returncode in (0, 1), result.stderr.decode()
    report = json.loads(result.stdout)
    assert (result.returncode == 0) == (report["passed"] == report["total"])
    return report


def inventory(root):
    return {str(p.relative_to(root)): sha(p.read_bytes()) for p in root.rglob("*")
            if p.is_file() and ".git" not in p.relative_to(root).parts}


def global_ids(root):
    ids = []
    for path in sorted(root.glob("src/*/holidays/*.csv")):
        ids.extend(row[0] for row in records(path.read_bytes()))
    assert len(ids) == len(set(ids)), "Duplicate UUID across provider holiday files"
    return set(ids)


def snapshot(repo, ref, target):
    archive = run(["git", "archive", "--format=tar", ref], cwd=repo).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(target, filter="data")
    run(["git", "init", "-q"], cwd=target)


def assert_rejected(patch, target):
    before = inventory(target)
    result = run(["git", "apply", "--check", str(HERE / patch)], cwd=target, expect=None)
    assert result.returncode != 0, f"Unexpected applicability: {patch}"
    assert inventory(target) == before, "Failed check modified source files"


def check_application(repo, ref, fixture, patch, incompatible):
    with tempfile.TemporaryDirectory(prefix="pl-864-apply-") as temp:
        target = Path(temp)
        snapshot(repo, ref, target)
        assert (target / CSV_PATH).read_bytes() == (HERE / "fixtures" / fixture).read_bytes()
        before = inventory(target)
        old_ids = global_ids(target)
        assert_rejected(incompatible, target)
        run(["git", "apply", "--check", str(HERE / patch)], cwd=target)
        run(["git", "apply", str(HERE / patch)], cwd=target)
        after = inventory(target)
        assert set(before) == set(after)
        assert [p for p in before if before[p] != after[p]] == [CSV_PATH]
        assert (target / CSV_PATH).read_bytes() == (HERE / "fixtures/corrected.csv").read_bytes()
        checked = probe(target / CSV_PATH, target / SUBDIVISION_PATH)
        assert checked["passed"] == checked["total"]
        new_ids = global_ids(target)
        assert old_ids <= new_ids
        assert len(new_ids) - len(old_ids) == (10 if fixture == "develop.csv" else 0)
        assert_rejected(patch, target)
        assert_rejected(incompatible, target)
        run(["git", "apply", "--reverse", "--check", str(HERE / patch)], cwd=target)
        run(["git", "apply", "--reverse", str(HERE / patch)], cwd=target)
        assert inventory(target) == before, "Reverse application is not byte-identical"
        return {"basis": ref, "patch": patch, "forward": True, "reverse_byte_identical": True,
                "duplicate_application_rejected": True, "wrong_variant_rejected": True,
                "changed_files": [CSV_PATH], "source_files_compared": len(before),
                "csv_files_compared": sum(p.endswith(".csv") for p in before),
                "public_holiday_files_unchanged": sum("/holidays/" in p and ".public." in p for p in before),
                "holiday_uuids_before": len(old_ids), "holiday_uuids_after": len(new_ids),
                "checks": {"passed": checked["passed"], "total": checked["total"]}}


def swap_2028(data, a, b):
    output = []
    for line in data.decode().splitlines(keepends=True):
        fields = line.split(";")
        if len(fields) == 9 and fields[2].startswith("2028-") and fields[5] == "Regional":
            fields[7] = ",".join(b if c == a else a if c == b else c for c in fields[7].split(","))
        output.append(";".join(fields))
    return "".join(output).encode()


def mutate_row(data, uid, mutate):
    output, changed = [], 0
    for line in data.decode().splitlines(keepends=True):
        fields = line.split(";")
        if fields[0] == uid:
            fields = mutate(fields)
            changed += 1
        if fields is not None:
            output.append(";".join(fields))
    assert changed == 1
    return "".join(output).encode()


def change_field(fields, column, value):
    fields[column] = value
    return fields


def check_mutations(corrected, subdivisions):
    mutations = [(f"2028 swapped {a}/{b}", swap_2028(corrected, a, b), subdivisions)
                 for a, b in [("LB", "LU"), ("PD", "PK"), ("SK", "SL")]]
    row_2027a = "a62f0be9-d5ec-4472-b80b-36282d2156c0"
    row_2027b = "313c8bfc-d2e8-4495-8f24-881fa771c7ec"
    christmas = "d4b1c3f3-e507-42cd-9d0e-8d236015ee72"
    for name, uid, column, value in [
        ("2027 Lubelskie replaced by Lubuskie", row_2027a, 7, "MZ,PM,SL,LU"),
        ("2027 Lubuskie omitted", row_2027b, 7, "KP,MA,WN,WP,ZP"),
        ("inclusive end shortened", row_2027a, 3, "2027-02-13"),
        ("school break mislabeled Public", christmas, 4, "Public"),
        ("unknown region code", row_2027b, 7, "KP,XX,MA,WN,WP,ZP"),
    ]:
        mutations.append((name, mutate_row(corrected, uid, lambda row, c=column, v=value: change_field(row, c, v)), subdivisions))
    mutations.append(("national interval removed", mutate_row(corrected, christmas, lambda row: None), subdivisions))
    national_line = next(line for line in corrected.decode().splitlines(keepends=True) if line.startswith(christmas))
    duplicate = national_line.replace(christmas, "12b3b3de-6470-5e68-9bfb-5347abf5e5d1", 1).encode()
    mutations.append(("duplicate national interval with old proposal UUID", corrected + duplicate, subdivisions))
    mutations.append(("duplicate UUID", corrected + national_line.encode(), subdivisions))
    bad_mapping = subdivisions.replace(b"PL-06;LB;", b"PL-TEMP;LB;").replace(b"PL-08;LU;", b"PL-06;LU;").replace(b"PL-TEMP;LB;", b"PL-08;LB;")
    assert bad_mapping != subdivisions
    mutations.append(("ISO mapping swapped while short names stay unique", corrected, bad_mapping))
    reports = []
    with tempfile.TemporaryDirectory(prefix="pl-864-negative-") as temp:
        root = Path(temp)
        for name, data, subs in mutations:
            (root / "school.csv").write_bytes(data)
            (root / "subdivisions.csv").write_bytes(subs)
            report = probe(root / "school.csv", root / "subdivisions.csv")
            assert report["passed"] < report["total"], name
            if name.startswith("2028 swapped"):
                tokens = [code for row in records(data) if row[2].startswith("2028-") and row[5] == "Regional" for code in row[7].split(",")]
                assert len(tokens) == len(set(tokens)) == 16
            reports.append({"name": name, "detected": True, "failed_checks": [row["name"] for row in report["failed"]]})
    return reports


def check_live_snapshot():
    root = HERE / "evidence/live-2026-11-29"
    receipts = json.loads((root / "manifest.json").read_text())
    payloads = {}
    for receipt in receipts:
        raw = (root / (receipt["name"] + ".json")).read_bytes()
        assert sha(raw) == receipt["sha256"] and len(raw) == receipt["bytes"]
        assert receipt["http_status"] == 200
        payloads[receipt["name"]] = json.loads(raw)
    source_regions = records((HERE / "fixtures/subdivisions.csv").read_bytes())
    actual_regions = payloads["subdivisions-pl"]
    assert len(actual_regions) == 16
    assert {(row[1], row[2], row[3]) for row in source_regions} == {
        (row["code"], row["isoCode"], row["shortName"]) for row in actual_regions}
    expected = records((HERE / "fixtures/corrected.csv").read_bytes())
    actual = payloads["school-2026-2027"]
    wrong = []
    for region in actual_regions:
        target = [(row[2], row[3]) for row in expected if row[2].startswith("2027-")
                  and row[5] == "Regional" and region["shortName"] in row[7].split(",")]
        observed = [(row["startDate"], row["endDate"]) for row in actual if
                    any(scope["code"] == region["code"] for scope in row.get("subdivisions", []))]
        if target != observed:
            wrong.append(region["isoCode"])
    assert sorted(wrong) == ["PL-06", "PL-08"]
    national = [("2026-12-23", "2026-12-31"), ("2027-03-25", "2027-03-30"), ("2027-06-26", "2027-08-31")]
    assert all(not any((row["startDate"], row["endDate"]) == period for row in actual) for period in national)
    assert len(actual) == 3 and payloads["school-2027-2028"] == []
    return {"saved_response_hashes_verified": True, "region_count": 16,
            "winter_2027_correct_regions": 14, "winter_2027_wrong_regions": wrong,
            "missing_national_intervals_2026_27": national, "school_rows_2027_28": 0,
            "note": "Recheck of saved public responses; no new network request or deployment inference"}


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: python verify.py /path/to/openholidaysapi.data (bound commits must be fetched)")
    repo = Path(sys.argv[1]).resolve()
    for name, info in MANIFEST["files"].items():
        data = (HERE / name).read_bytes()
        assert len(data) == info["bytes"] and sha(data) == info["sha256"], f"Artifact hash differs: {name}"
    for ref, name in [(MANIFEST["develop_commit"], "develop.csv"), (MANIFEST["pr198_commit"], "pr198.csv")]:
        assert run(["git", "show", f"{ref}:{CSV_PATH}"], cwd=repo).stdout == (HERE / "fixtures" / name).read_bytes()
        assert run(["git", "show", f"{ref}:{SUBDIVISION_PATH}"], cwd=repo).stdout == (HERE / "fixtures/subdivisions.csv").read_bytes()
    corrected = (HERE / "fixtures/corrected.csv").read_bytes()
    current = {name: probe(HERE / "fixtures" / name) for name in ["develop.csv", "pr198.csv", "corrected.csv"]}
    assert (current["develop.csv"]["passed"], current["develop.csv"]["total"]) == (52, 182)
    assert (current["pr198.csv"]["passed"], current["pr198.csv"]["total"]) == (174, 182)
    assert {r["name"] for r in current["pr198.csv"]["failed"]} == {f"{year} winter PL-{region}" for year, regions in [(2027, ["06", "08"]), (2028, ["06", "08", "18", "20", "24", "26"])] for region in regions}
    assert (current["corrected.csv"]["passed"], current["corrected.csv"]["total"]) == (182, 182)
    legacy = {name: probe(HERE / "fixtures" / name, legacy=True) for name in current}
    assert [(legacy[name]["passed"], legacy[name]["total"]) for name in current] == [(33, 83), (81, 83), (83, 83)]
    prior_rows = records((HERE / "fixtures/pr198.csv").read_bytes())
    fixed_rows = records(corrected)
    prior_lines = (HERE / "fixtures/pr198.csv").read_bytes().splitlines(keepends=True)
    fixed_lines = corrected.splitlines(keepends=True)
    assert len(prior_lines) == len(fixed_lines)
    assert [line for line in prior_lines if b";School;National;" in line] == [
        line for line in fixed_lines if b";School;National;" in line]
    for before, after in zip(prior_lines, fixed_lines):
        if before != after:
            before_fields, after_fields = before.split(b";"), after.split(b";")
            assert len(before_fields) == len(after_fields) == 9
            assert [i for i in range(9) if before_fields[i] != after_fields[i]] == [7]
    assert len(prior_rows) == len(fixed_rows) == 58
    assert [r[0] for r in prior_rows] == [r[0] for r in fixed_rows]
    changed = []
    for before, after in zip(prior_rows, fixed_rows):
        if before != after:
            assert [i for i in range(len(before)) if before[i] != after[i]] == [7]
            changed.append(before[0])
    assert changed == [r["id"] for r in MANIFEST["changed_region_rows"]]
    applications = [
        check_application(repo, MANIFEST["pr198_commit"], "pr198.csv", "openholidays-pl-864.patch", "openholidays-pl-develop-864.patch"),
        check_application(repo, MANIFEST["develop_commit"], "develop.csv", "openholidays-pl-develop-864.patch", "openholidays-pl-864.patch"),
    ]
    with tempfile.TemporaryDirectory(prefix="pl-864-legacy-") as temp:
        target = Path(temp)
        snapshot(repo, MANIFEST["develop_commit"], target)
        old_patch = HERE / "historical/openholidays-pl-864-v1.patch"
        run(["git", "apply", str(old_patch)], cwd=target)
        assert_rejected("openholidays-pl-864.patch", target)
        assert_rejected("openholidays-pl-develop-864.patch", target)
        run(["git", "apply", "--reverse", str(old_patch)], cwd=target)
        run(["git", "apply", str(HERE / "openholidays-pl-develop-864.patch")], cwd=target)
        assert (target / CSV_PATH).read_bytes() == corrected
    results = {"schema": 1, "execution": "Actual Node checker and git apply on complete local provider snapshots; offline and independent of the hosted API", "runtime": {"node": run(["node", "--version"]).stdout.decode().strip(), "python": sys.version.split()[0], "git": run(["git", "--version"]).stdout.decode().strip()}, "source_audits": current, "historical_83_check_comparison": legacy, "preservation": {"same_58_row_ids_in_same_order": True, "changed_fields": "Only Subdivisions in five existing winter rows", "all_national_rows_byte_identical_to_pr198": True, "legacy_patch_rejected_until_reversed": True, "legacy_reverse_then_combined_converges": True}, "applications": applications, "negative_mutations": check_mutations(corrected, (HERE / "fixtures/subdivisions.csv").read_bytes()), "saved_live_observation": check_live_snapshot()}
    (HERE / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"source_audits": {name: {"passed": r["passed"], "total": r["total"]} for name, r in current.items()}, "applications": applications, "negative_mutations_detected": len(results["negative_mutations"]), "legacy_reverse_then_combined_converges": True}, indent=2))


if __name__ == "__main__":
    main()
