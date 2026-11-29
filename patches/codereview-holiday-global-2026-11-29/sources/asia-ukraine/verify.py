#!/usr/bin/env python3
"""Independent offline factual/semantic regression checks, Python stdlib only."""
from collections import Counter
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def covered_dates(rows):
    dates = set()
    for row in rows:
        first, last = date.fromisoformat(row["von"]), date.fromisoformat(row["bis"])
        require(first <= last, "Inverted date span")
        dates.update((first + timedelta(days=n)).isoformat() for n in range((last - first).days + 1))
    return dates


def main():
    without_captures = "--without-captures" in sys.argv
    sources = json.loads((ROOT / "sources.json").read_text())
    if not without_captures:
        for source in sources:
            raw = (ROOT / source["rawFile"]).read_bytes()
            require(hashlib.sha256(raw).hexdigest() == source["sha256"], source["id"] + " raw SHA mismatch")
    doc = json.loads((ROOT / "catalog-shard.json").read_text())
    countries = doc["countries"]
    require(set(countries) == {"CN", "IN", "JP", "UA"}, "Unexpected country scope")
    source_ids = {s["id"] for s in sources}
    for country, data in countries.items():
        require(data["publicYears"] == [2026, 2027], country + " available years")
        require(data["schoolYears"] == [] and data["schoolCoverage"] == {}, country + " false school completeness")
        require(data["allowAllRegions"] is False, country + " aggregate applicability")
        identities = set()
        for row in data["entries"]:
            require(row["country"] == country and row["art"] == "public-holiday", country + " row scope")
            require(row["sourceIds"] and set(row["sourceIds"]) <= source_ids, "Missing source references")
            require(row["von"][:4] in {"2026", "2027"} and row["bis"][:4] in {"2026", "2027"}, "Unpublished year leaked")
            require(row["temporalScope"] == "FullDay", "Unexpected daily span")
            require(bool(row["name"].strip()) and row["comments"]["EN"] == row["comment"], "Names or explanation missing")
            identity = tuple(row[k] for k in ("von", "bis", "name", "providerType"))
            require(identity not in identities, "Duplicate row")
            identities.add(identity)

    cn = countries["CN"]
    require(cn["publicCoverage"] == {"": [2026, 2027]}, "China coverage")
    expected_work = {"2026-01-04", "2026-02-14", "2026-02-28", "2026-05-09", "2026-09-20", "2026-10-10",
                     "2027-01-31", "2027-02-14", "2027-05-08", "2027-09-26", "2027-10-09"}
    require(set(cn["workingDays"]) == expected_work, "China official additional workdays")
    require(not expected_work & covered_dates(cn["entries"]), "A Chinese additional workday became a holiday")
    require(all(date.fromisoformat(day).weekday() >= 5 for day in expected_work), "Working override must be an announced weekend")
    require(Counter(row["von"][:4] for row in cn["entries"]) == {"2026": 7, "2027": 7}, "China holiday periods")
    require(Counter(day[:4] for day in covered_dates(cn["entries"])) == {"2026": 33, "2027": 29}, "China inclusive period boundaries")
    springs = {row["von"][:4]: row for row in cn["entries"] if "festivalDate" in row}
    require(springs["2026"]["festivalDate"] == "2026-02-17" and springs["2027"]["festivalDate"] == "2027-02-06", "Lunar New Year mistaken for 1 January or holiday-period start")
    require(springs["2026"]["von"] == "2026-02-15" and springs["2027"]["von"] == "2027-02-05", "Spring Festival rest-period start")

    jp = countries["JP"]
    require(jp["publicCoverage"] == {"": [2026, 2027]}, "Japan coverage")
    require(Counter(row["von"][:4] for row in jp["entries"]) == {"2026": 18, "2027": 17}, "Japan published totals")
    indexed = {row["von"]: row for row in jp["entries"]}
    for day, role in {"2026-05-06": "substitute", "2026-09-22": "citizens-holiday", "2027-03-22": "substitute"}.items():
        require(indexed[day]["holidayRole"] == role, "Japan statutory extra-day semantics")
    require(indexed["2026-03-20"]["names"]["JA"] == "春分の日" and indexed["2027-03-21"]["names"]["JA"] == "春分の日", "Japan official equinox dates")
    require("2027-03-20" not in indexed and "2028" not in {d[:4] for d in indexed}, "Japan extrapolated equinox/year")

    india = countries["IN"]
    require(india["regions"] == ["IN-CG-DL"] and india["publicCoverage"] == {"IN-CG-DL": [2026]}, "India employment scope/coverage")
    require(all(not row["nationwide"] and row["regions"] == ["IN-CG-DL"] for row in india["entries"]), "India statewide/private entitlement overclaim")
    require(Counter((row["von"][:4], row["providerType"]) for row in india["entries"]) == {("2026", "Public"): 19, ("2027", "Public"): 13, ("2027", "Observance"): 4}, "India moon-dependent classification")
    dates2026 = {row["von"] for row in india["entries"] if row["von"].startswith("2026")}
    require({"2026-04-14", "2026-05-28", "2026-09-11"} <= dates2026 and "2026-05-27" not in dates2026, "India amended dates missing/stale")
    require("2026-01-01" not in dates2026, "Restricted New Year's Day treated as a common closure")
    require(sum(row["von"] == "2027-08-15" for row in india["entries"]) == 2, "Coinciding Independence Day and provisional Milad incorrectly deduplicated")
    require(not any(row["von"] == "2027-08-16" for row in india["entries"]), "India invented substitute Monday")
    require(all(row["providerType"] == "Observance" for row in india["entries"] if row.get("dateStatus") == "provisional"), "Provisional moon date changes work projections")

    ua = countries["UA"]
    require(ua["publicCoverage"] == {} and ua["coverageStatus"] == "informational", "Ukraine false public coverage")
    require(ua["statusValidUntil"] == "2027-01-29" and ua["statusValidUntilLocalTime"] == "05:30", "Ukraine time-bounded status")
    require(len(ua["entries"]) == 22 and all(row["providerType"] == "Observance" for row in ua["entries"]), "Ukraine working days silently removed")
    ua_dates = {row["von"] for row in ua["entries"]}
    require({"2026-04-12", "2026-05-31", "2027-05-02", "2027-06-20"} <= ua_dates, "Ukraine movable observances")
    require(not any(day[5:] in {"01-07", "05-09", "07-28", "10-14"} for day in ua_dates), "Ukraine obsolete dates")
    require("2026-04-13" not in ua_dates and "2027-05-03" not in ua_dates, "Ukraine invented substitute day")

    if not without_captures:
        subprocess.run([sys.executable, str(ROOT / "build.py"), "--check"], check=True)
    else:
        print("NOTICE: --without-captures checks dataset semantics only. NO raw-byte SHA verification and NO source rebuild were performed.")
    totals = {country: dict(Counter(row["providerType"] for row in data["entries"])) for country, data in countries.items()}
    print(json.dumps({"result": "PASS", "sourceManifestRecords": len(sources),
                      "rawByteHashVerification": "NOT RUN" if without_captures else "PASS",
                      "sourceRebuild": "NOT RUN" if without_captures else "PASS", "totals": totals,
                      "semanticChecks": "scope coverage, corrected dates, provisional dates, lunar/equinox dates, working-day separation, martial-law expiry"}, indent=2))


if __name__ == "__main__":
    main()
