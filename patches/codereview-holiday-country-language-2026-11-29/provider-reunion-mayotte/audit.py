"""Offline source audit for the FR-RU / FR-YT amendment in Magnolie #860.

This checks source dates and patch isolation. It does not emulate or replace
the OpenHolidays CLI/PostgreSQL importer or claim hosted deployment.
"""
from collections import Counter
from copy import deepcopy
import csv
from datetime import date, datetime, timedelta
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import uuid
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
BASE = "a42b397470b265d3f588fe4d8ec59db04e1e9678"
TARGETS = {"RU": "src/fr/holidays/holidays.school.ru.csv",
           "YT": "src/fr/holidays/holidays.school.yt.csv"}
CHANGED = {
    "fe0139e3-dcc2-4a80-b0aa-025acbb97122": {"EndDate"},
    "fd3e90b7-0739-488a-8d19-f5f3a1d8f48d": {"StartDate", "EndDate"},
    "87e25729-a578-4d3c-af52-a8bc76f603cd": {"StartDate"},
    "0819ffc2-a68a-42df-8248-6be150bf6c0a": {"StartDate", "EndDate"},
    "2849ed9e-7dec-4fa9-ab9c-5388c6447ceb": {"StartDate", "EndDate", "Type", "Name"},
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def parse_csv(data):
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig")), delimiter=";"))


def official_events(filename):
    text = (HERE / "fixtures" / filename).read_text(encoding="utf-8")
    text = re.sub(r"\n[ \t]", "", text)
    result = []
    for block in text.split("BEGIN:VEVENT")[1:]:
        fields = {}
        for line in block.splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                fields[key.split(";", 1)[0]] = value
        if "Enseignants" not in fields.get("DESCRIPTION", ""):
            result.append(fields)
    return result


def source_expectations():
    """Cross-check date-only official ICS against the ministry JSON snapshots."""
    expectations, checks, failures = {}, 0, []
    for code, location in [("YT", "mayotte"), ("RU", "reunion")]:
        events = official_events(location + ".ics")
        wanted = []
        for year in ["2025-2026", "2026-2027"]:
            payload = json.loads((HERE / "fixtures" / (location + "-" + year + "-official.json")).read_text())
            for row in payload["results"]:
                if row["population"] == "Enseignants":
                    continue
                # The source JSON serializes French calendar dates using Paris
                # midnight. The date-only official ICS is the independent check;
                # no UTC-date truncation is permitted.
                start = datetime.fromisoformat(row["start_date"]).astimezone(ZoneInfo("Europe/Paris")).date()
                end = datetime.fromisoformat(row["end_date"]).astimezone(ZoneInfo("Europe/Paris")).date()
                match = [e for e in events if e.get("DTSTART") == start.strftime("%Y%m%d") and
                         e.get("DTEND") == end.strftime("%Y%m%d")]
                checks += 1
                if len(match) != 1:
                    failures.append("Official ICS/JSON mismatch: " + str((code, year, start, end)))
                if start == end:
                    # Ministry feed only records end of lessons. The original
                    # Réunion decree independently gives pupils' next rentrée.
                    assert code == "RU" and start == date(2027, 7, 3)
                    decree = json.loads((HERE / "fixtures/reunion-decree-dates.json").read_text())
                    assert decree["school_year"] == "2026-2027"
                    assert decree["end_of_lessons"] == start.isoformat()
                    end = date.fromisoformat(decree["next_pupil_return"])
                wanted.append((start + timedelta(days=1), end - timedelta(days=1)))
        expectations[code] = sorted(wanted)
    return expectations, checks, failures


def validate(rows_by_region, before_by_region, expectations):
    checks, failures = 0, []

    def check(ok, message):
        nonlocal checks
        checks += 1
        if not ok:
            failures.append(message)

    all_ids = []
    for code, rows in rows_by_region.items():
        baseline = {r["Id"]: r for r in before_by_region[code]}
        current = {r["Id"]: r for r in rows}
        check(len(current) == len(rows), code + ": duplicate UUID")
        check(set(baseline).issubset(current), code + ": existing UUID removed")
        check(len(rows) == len(baseline) + (5 if code == "YT" else 0), code + ": unexpected row count")
        for row in rows:
            all_ids.append(row["Id"])
            check(row["Country"] == "FR" and row["Subdivisions"] == code and
                  row["RegionalScope"] == "Regional", code + ": incorrect territorial scope " + row["Id"])
            check(row["Type"] == "School", code + ": incorrect school type " + row["Id"])
            check(date.fromisoformat(row["StartDate"]) <= date.fromisoformat(row["EndDate"]),
                  code + ": reversed interval " + row["Id"])
            uuid.UUID(row["Id"])
            if row["Id"] in baseline:
                changed_fields = {k for k in row if row[k] != baseline[row["Id"]][k]}
                check(changed_fields.issubset(CHANGED.get(row["Id"], set())),
                      code + ": unexpected existing field change " + row["Id"])
        for start, end in expectations[code]:
            matching = [r for r in rows if r["StartDate"] == start.isoformat() and r["EndDate"] == end.isoformat()]
            check(len(matching) == 1, code + ": absent or duplicate source interval " + str((start, end)))
        day = date(2025, 9, 1)
        stop = date(2027, 8, 31)
        while day <= stop:
            actual = any(r["Type"] == "School" and r["Subdivisions"] == code and
                         r["StartDate"] <= day.isoformat() <= r["EndDate"] for r in rows)
            wanted = any(start <= day <= end for start, end in expectations[code])
            check(actual == wanted, code + ": daily mismatch " + day.isoformat())
            day += timedelta(days=1)
    check(len(all_ids) == len(set(all_ids)), "Cross-region duplicate UUID")
    return {"checks": checks, "passed": checks - len(failures), "failed": len(failures), "failures": failures}


def main():
    data = Path(sys.argv[1]).resolve()
    output = Path(sys.argv[2]) if len(sys.argv) > 2 else HERE / "results.json"
    git = lambda *a: subprocess.check_output(["git", "-C", str(data), *a])
    assert git("rev-parse", "HEAD").decode().strip() == BASE
    manifest = json.loads((HERE / "source-manifest.json").read_text())
    for name, wanted in manifest["fixtures"].items():
        assert sha((HERE / "fixtures" / name).read_bytes()) == wanted, "Changed fixture: " + name
    expectations, source_checks, source_failures = source_expectations()
    assert not source_failures, source_failures
    before = {c: parse_csv(git("show", BASE + ":" + p)) for c, p in TARGETS.items()}
    after = {c: parse_csv((data / p).read_bytes()) for c, p in TARGETS.items()}
    old_result = validate(before, before, expectations)
    new_result = validate(after, before, expectations)
    assert not new_result["failures"], new_result
    assert old_result["failed"] > 0

    mutations = {}
    def mutate(label, edit):
        rows = deepcopy(after)
        edit(rows)
        result = validate(rows, before, expectations)
        assert result["failed"] > 0, "Mutation survived: " + label
        mutations[label] = {"detected": True, "failures": result["failed"]}
    find = lambda rows, code, identifier: next(r for r in rows[code] if r["Id"] == identifier)
    mutate("reunion_october_last_day_lost", lambda r: find(r, "RU", "fe0139e3-dcc2-4a80-b0aa-025acbb97122").update(EndDate="2026-10-24"))
    mutate("reunion_winter_shifted_by_week", lambda r: find(r, "RU", "fd3e90b7-0739-488a-8d19-f5f3a1d8f48d").update(StartDate="2027-07-11"))
    mutate("mayotte_march_first_day_lost", lambda r: find(r, "YT", "87e25729-a578-4d3c-af52-a8bc76f603cd").update(StartDate="2026-03-02"))
    mutate("mayotte_wrong_spring_2026", lambda r: find(r, "YT", "0819ffc2-a68a-42df-8248-6be150bf6c0a").update(StartDate="2026-04-26", EndDate="2026-05-11"))
    mutate("teacher_return_used_for_pupils", lambda r: r["YT"][-1].update(EndDate="2027-08-19"))
    mutate("wrong_territory", lambda r: r["YT"][-1].update(Subdivisions="RU"))
    mutate("missing_2027_spring", lambda r: r["YT"].pop(-2))
    mutate("multiweek_end_of_lessons", lambda r: find(r, "YT", "2849ed9e-7dec-4fa9-ab9c-5388c6447ceb").update(Type="EndOfLessons"))
    mutate("duplicate_new_uuid", lambda r: r["YT"][-1].update(Id=r["RU"][-1]["Id"]))
    mutate("json_utc_date_truncation", lambda r: r["YT"][-3].update(StartDate="2027-02-20"))

    paths = git("diff", "--name-only").decode().splitlines()
    assert set(paths) == set(TARGETS.values()), paths
    subprocess.run(["git", "-C", str(data), "diff", "--check"], check=True)
    patch = HERE / "reunion-mayotte-school-860.patch"
    assert sha(patch.read_bytes()) == manifest["patch_sha256"]
    subprocess.run(["git", "-C", str(data), "apply", "--check", "--reverse", str(patch)], check=True)

    all_ids = Counter()
    inputs = sorted(data.glob("src/*/holidays/*.csv"))
    for p in inputs:
        for row in parse_csv(p.read_bytes()):
            all_ids[str(uuid.UUID(row["Id"]))] += 1
    assert all(count == 1 for count in all_ids.values()), "Global duplicate UUID"
    # Actual Git forward application, byte comparison, reverse application.
    with tempfile.TemporaryDirectory(prefix="openholidays-860-") as folder:
        target = Path(folder)
        with tarfile.open(fileobj=io.BytesIO(git("archive", BASE))) as archive:
            archive.extractall(target, filter="data")
        command = lambda *args: subprocess.run(["git", "apply", *args, str(patch)], cwd=target, check=True)
        command("--check")
        command()
        for path in TARGETS.values():
            assert (target / path).read_bytes() == (data / path).read_bytes()
        command("--reverse")
        for path in TARGETS.values():
            assert (target / path).read_bytes() == git("show", BASE + ":" + path)

    result = {"status": "passed", "provider_base": BASE,
              "source_cross_checks": source_checks, "before": old_result,
              "after": new_result, "daily_date_comparisons": 1460,
              "negative_mutations": mutations, "global_holiday_csv_files": len(inputs),
              "unique_source_uuids": len(all_ids), "changed_existing_uuids": len(CHANGED),
              "new_uuids": 5, "git_forward_reverse_round_trip": "passed",
              "scope": "Source data and isolated Git patch; no .NET/PostgreSQL import, hosted deployment, or native Magnolie UI acceptance."}
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k not in ["before", "negative_mutations"]}, ensure_ascii=False, indent=2))
    print("Baseline failures:", old_result["failed"], "Negative mutations detected:", len(mutations))


if __name__ == "__main__":
    main()
