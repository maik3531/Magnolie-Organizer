#!/usr/bin/env python3
"""Audit reviewed facts, scopes, critical date regressions and optional raw bytes.

The checker does not download anything. In a public review package the raw/
directory is deliberately absent. Such an audit can verify the checked-in data
and reproducible build, but reports source bytes as NOT independently rechecked.
Use --require-raw locally to enforce the full capture checksum audit.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
from pathlib import Path

from build import ROOT, build, verify_raw

EXPECTED_COUNTRIES = set("AE BH DJ DZ EG IQ JO KM KW LB LY MA MR OM PS QA SA SD SO SY TN YE TD".split())


def audit(shard: dict) -> dict:
    countries = shard["countries"]
    assert set(countries) == EXPECTED_COUNTRIES, "country inventory changed"
    checks = 0
    rows_count = 0
    types = {"Public": 0, "Observance": 0, "School": 0}
    country_counts = {}
    for code, profile in countries.items():
        rows = profile["entries"]
        assert rows, f"{code}: empty data must not look verified"
        assert profile["publicCoverage"] == {}, f"{code}: no complete-year certification was reviewed"
        assert profile["schoolCoverage"] == {}, f"{code}: no complete school-year certification was reviewed"
        assert profile["allowAllRegions"] is False, f"{code}: alternative scopes must not be unioned"
        assert all(profile["noticeMaps"].get(lang) for lang in ("en", "ar"))
        regions = set(profile["regions"])
        assert regions == set(profile["regionNames"])
        sources = {source["id"]: source for source in profile["sources"]}
        assert len(sources) == len(profile["sources"])
        for source in sources.values():
            assert source["country"] == code
            assert source["url"].startswith("https://")
            assert re.fullmatch(r"[0-9a-f]{64}", source["sha256"])
            assert source["byteLength"] > 0
            assert dt.datetime.fromisoformat(source["fetchedAt"]).tzinfo
            assert source["captureMethod"] in {"http-response-bytes", "search-service-retrieval-text"}
            assert Path(source["rawFile"]).name == source["rawFile"]
            assert source.get("license"), "unclear copyright must be documented"
        seen = set()
        for row in rows:
            start, end = dt.date.fromisoformat(row["von"]), dt.date.fromisoformat(row["bis"])
            assert start <= end
            assert start.year in {2026, 2027} and end.year in {2026, 2027}
            assert (end - start).days <= 25, f"{code}: unexpected long closure"
            assert row["country"] == code
            assert set(row["regions"]) <= regions
            assert row["nationwide"] is (not row["regions"])
            assert row["providerType"] in types
            assert row["temporalScope"] == "FullDay"
            assert row["art"] == ("school-holiday" if row["providerType"] == "School" else "public-holiday")
            assert row["name"] == row["names"]["EN"]
            assert row["comment"] == row["comments"]["EN"]
            assert re.search(r"[\u0600-\u06ff]", row["names"]["AR"])
            assert re.search(r"[\u0600-\u06ff]", row["comments"]["AR"])
            assert row["sourceIds"] and set(row["sourceIds"]) <= set(sources)
            assert row["dateBasis"]
            key = (row["von"], row["bis"], row["name"], row["providerType"], tuple(row["regions"]))
            assert key not in seen, f"duplicate row {code} {key}"
            seen.add(key)
            types[row["providerType"]] += 1
            checks += 1
        for field, kind in (("publicYears", "public-holiday"), ("schoolYears", "school-holiday")):
            expected = sorted({year for row in rows if row["art"] == kind
                               for year in range(int(row["von"][:4]), int(row["bis"][:4]) + 1)})
            assert profile[field] == expected
        expected_status = "partial" if any(r["providerType"] == "Public" for r in rows) else "informational"
        assert profile["coverageStatus"] == expected_status
        country_counts[code] = {kind: sum(r["providerType"] == kind for r in rows) for kind in types}
        rows_count += len(rows)

    def has(code, start, end=None, scope=None, kind="Public"):
        nonlocal checks
        checks += 1
        return any(r["von"] == start and r["bis"] == (end or start)
                   and r["providerType"] == kind
                   and (scope in r["regions"] if scope else r["nationwide"])
                   for r in countries[code]["entries"])

    # Independent date/scope regressions for the cases most likely to be wrong.
    assert has("AE", "2026-05-25", "2026-05-29", "AE-FED")
    assert has("AE", "2026-05-26", "2026-05-29", "AE-PRIVATE")
    assert not has("AE", "2026-05-25", "2026-05-29", "AE-PRIVATE")
    assert has("AE", "2026-12-04", scope="AE-FED")
    assert not has("AE", "2026-12-04", scope="AE-PRIVATE")
    assert not has("AE", "2026-12-04")
    assert has("AE", "2026-12-14", "2027-01-01", "AE-MOE", "School")
    assert has("AE", "2026-03-19", "2026-03-22", "AE-PRIVATE")
    assert has("BH", "2026-03-20", "2026-03-24", "BH-GOV")
    assert has("BH", "2026-05-31", scope="BH-GOV")
    assert not has("BH", "2026-05-30", scope="BH-GOV")
    assert has("QA", "2026-03-17", "2026-03-23", "QA-GOV")
    assert has("QA", "2026-05-26", "2026-05-30", "QA-GOV")
    assert has("KW", "2026-03-19", "2026-03-23", "KW-GOV")
    assert has("KW", "2026-05-26", "2026-05-31", "KW-GOV")
    assert has("SA", "2026-03-14", "2026-03-24", "SA-GOV")
    assert has("SA", "2026-05-22", "2026-06-01", "SA-GOV")
    assert has("OM", "2026-03-19", "2026-03-23")
    assert has("OM", "2026-05-26", "2026-05-29")
    assert has("OM", "2026-06-18") and not has("OM", "2026-06-16")
    assert has("OM", "2026-11-25", "2026-11-26")
    assert not has("OM", "2026-11-20", "2026-11-21")
    assert has("EG", "2026-10-08", scope="EG-GOV")
    assert not has("EG", "2026-10-06", scope="EG-GOV")
    assert has("IQ", "2026-03-16", scope="IQ-FED")
    assert not has("IQ", "2026-03-16", scope="IQ-KRG")
    assert has("IQ", "2026-03-21", "2026-03-23", "IQ-KRG")
    assert has("IQ", "2026-07-14", scope="IQ-KRG")
    assert not has("IQ", "2026-07-14", scope="IQ-FED")
    assert has("IQ", "2026-12-26", scope="IQ-KRG-CHRISTIAN")
    assert not has("IQ", "2026-12-26", scope="IQ-KRG")
    assert has("IQ", "2026-10-06", "2026-10-12", "IQ-KRG-YAZIDI")
    assert not has("IQ", "2026-10-06", "2026-10-12", "IQ-KRG")
    assert not any(r["nationwide"] for r in countries["IQ"]["entries"])
    assert not any(r["von"].startswith("2027") and "IQ-KRG" in r["regions"] for r in countries["IQ"]["entries"])
    assert has("LY", "2026-09-16", scope="LY-GNU")
    assert not has("LY", "2026-09-17", scope="LY-GNU")
    assert has("LY", "2026-09-17", scope="LY-GNU", kind="Observance")
    assert has("LB", "2026-04-03") and has("LB", "2026-04-10")
    assert has("LB", "2027-03-26") and has("LB", "2027-04-30")
    assert not has("LB", "2026-08-04")
    assert has("SY", "2026-03-21")
    assert has("SY", "2026-12-08", scope="SY-GOV")
    assert not has("SY", "2026-12-08")
    assert has("TN", "2026-12-17", scope="TN-GOV")
    assert not has("TN", "2026-01-14", scope="TN-GOV")
    assert has("TN", "2026-10-26", "2026-11-01", "TN-MOE", "School")
    assert has("TN", "2027-03-15", "2027-03-28", "TN-MOE", "School")
    assert has("SD", "2026-03-19", "2026-03-24", "SD-GOV")
    assert has("SD", "2026-05-26", "2026-05-30", "SD-GOV")
    assert has("MA", "2026-01-14", scope="MA-GOV")
    assert has("DZ", "2026-01-12")
    assert has("KM", "2026-02-17") and has("KM", "2026-07-07")
    assert not has("KM", "2026-03-18") and not has("KM", "2026-12-25")
    assert all(r["providerType"] == "Observance" for r in countries["TD"]["entries"])
    assert all("2027" not in r["von"] for r in countries["PS"]["entries"])
    return {"countryCount": len(countries), "rowCount": rows_count,
            "providerTypes": types, "countryRows": country_counts,
            "rowAndCriticalDateChecks": checks,
            "allAnnualCoverageMapsEmpty": True,
            "scopeUnionDisabled": True}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=ROOT / "raw")
    parser.add_argument("--require-raw", action="store_true")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    path = ROOT / "arabic-country-shard.json"
    text = path.read_text()
    shard = json.loads(text)
    assert text == json.dumps(build(), ensure_ascii=False, indent=2) + "\n", "offline rebuild is not byte-identical"
    result = audit(shard)
    raw = verify_raw(shard, args.raw_dir)
    if args.require_raw and raw["unavailable"]:
        raise SystemExit("required raw evidence is unavailable")
    result.update({"schemaVersion": 1, "reviewedOn": shard["reviewedOn"],
                   "shardSha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                   "reproducibleBuild": "byte-identical", "rawEvidence": raw})
    if args.report:
        args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(f"PASS: {result['countryCount']} countries, {result['rowCount']} rows; byte-identical offline rebuild; scope/date regressions passed")
    print(f"Raw evidence: {raw['matched']} hashes matched; {raw['unavailable']} source captures NOT independently rechecked because raw bytes are unavailable")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
