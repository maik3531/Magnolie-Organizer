#!/usr/bin/env python3
"""Build reproducible US/GB source manifests from the saved official responses.

This verifies source data, not application integration. No network or repo writes.
"""
from __future__ import annotations

from collections import Counter
from datetime import date
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
YEARS = (2026, 2027, 2028)
DIVISIONS = {
    "england-and-wales": ["GB-ENG", "GB-WLS"],
    "scotland": ["GB-SCT"],
    "northern-ireland": ["GB-NIR"],
}
EXPECTED_GB = {
    2026: {"england-and-wales": 8, "scotland": 10, "northern-ireland": 10},
    2027: {"england-and-wales": 8, "scotland": 9, "northern-ireland": 10},
    2028: {"england-and-wales": 8, "scotland": 9, "northern-ireland": 10},
}
checks = []


def check(condition, name):
    checks.append({"name": name, "passed": bool(condition)})
    if not condition:
        raise AssertionError(name)


def read_json(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def write_json(path, data):
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def source(filename):
    rows = []
    for manifest in ("request-manifest.json", "official-request-manifest.json"):
        rows.extend(read_json(manifest))
    row = next(row for row in rows if row["file"] == filename and row.get("status") == 200)
    digest = hashlib.sha256((ROOT / filename).read_bytes()).hexdigest()
    check(digest == row["sha256"], f"raw response SHA256: {filename}")
    return {"url": row["url"], "sha256": digest, "fetchedAt": row["retrieved_at"], "rawFile": filename}


def unescape_ics(text):
    return re.sub(r"\\([nN,;\\])", lambda m: "\n" if m[1].lower() == "n" else m[1], text)


def parse_ics():
    text = (ROOT / "opm-holidays.ics").read_text(encoding="utf-8")
    text = re.sub(r"\n[ \t]", "", text)
    events = []
    for block in text.split("BEGIN:VEVENT\n")[1:]:
        fields = {}
        for line in block.split("END:VEVENT", 1)[0].splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                fields[key] = unescape_ics(value)
        raw_day = fields.get("DTSTART;VALUE=DATE", "")
        check(bool(re.fullmatch(r"\d{8}", raw_day)), "OPM date-only DTSTART: " + raw_day)
        day = date(int(raw_day[:4]), int(raw_day[4:6]), int(raw_day[6:])).isoformat()
        year_match = re.search(r"/tabs/(\d{4})/", fields.get("DESCRIPTION", ""))
        check(year_match is not None, "OPM schedule year: " + day)
        events.append({"date": day, "name": fields["SUMMARY"], "scheduleYear": int(year_match[1]),
                       "uid": fields["UID"], "description": fields.get("DESCRIPTION", "")})
    return events


def us_original_day(event):
    name = event["name"].replace("’", "'")
    fixed = {"New Year's Day": "01-01", "Juneteenth National Independence Day": "06-19",
             "Independence Day": "07-04", "Veterans Day": "11-11", "Christmas Day": "12-25"}
    return f"{event['scheduleYear']}-{fixed[name]}" if name in fixed else event["date"]


def build():
    gov_source = source("govuk-bank-holidays.json")
    opm_source = source("opm-holidays.ics")
    gov = read_json("govuk-bank-holidays.json")
    opm = parse_ics()
    check(set(gov) == set(DIVISIONS), "GOV.UK exactly three source divisions")
    files = []
    comparison = {"gb": {}, "us": {}}
    for year in YEARS:
        entries = []
        counts = {}
        gb_comparison = {}
        nager_gb = read_json(f"nager-v4-GB-{year}.json")
        for division, regions in DIVISIONS.items():
            events = [e for e in gov[division]["events"] if e["date"].startswith(str(year) + "-")]
            counts[division] = len(events)
            check(len(events) == EXPECTED_GB[year][division], f"GB {year} {division} official count")
            for e in events:
                date.fromisoformat(e["date"])
                check(set(e) == {"title", "date", "notes", "bunting"}, f"GOV.UK source shape {division} {e['date']}")
                entries.append({"von": e["date"], "bis": e["date"], "name": e["title"],
                                "art": "public-holiday", "providerType": "Public", "temporalScope": "FullDay",
                                "comment": e["notes"], "nationwide": False, "regions": regions,
                                "sourceDivision": division})
            official_dates = {e["date"] for e in events}
            nager_dates = {e["date"] for e in nager_gb if e["nationalHoliday"] or regions[0] in (e["subdivisionCodes"] or [])}
            gb_comparison[division] = {"officialCount": len(events), "nagerOriginalDatesCount": len(nager_dates),
                                       "officialDatesMissingFromV4": sorted(official_dates - nager_dates),
                                       "v4OriginalDatesNotInOfficialObservedCalendar": sorted(nager_dates - official_dates)}
        check(all(not e["nationwide"] and e["regions"] for e in entries), f"GB {year} no division promoted to national")
        if year == 2026:
            special = [e for e in entries if e["von"] == "2026-06-15"]
            check(len(special) == 1 and special[0]["regions"] == ["GB-SCT"], "Scotland-only World Cup bank holiday 2026")
            check(any(e["von"] == "2026-07-13" and e["comment"] == "Substitute day" for e in entries), "NI Boyne substitute 2026-07-13")
        if year == 2027:
            check(any(e["von"] == "2027-01-04" and e["regions"] == ["GB-SCT"] for e in entries), "Scotland 2 January substitute 2027-01-04")
            for day in ("2027-12-27", "2027-12-28"):
                check(sum(e["von"] == day and e["comment"] == "Substitute day" for e in entries) == 3,
                      f"All GB divisions retain substitute {day}")
        gb = {"schemaVersion": 1, "country": "GB", "year": year, "calendar": "UK bank holidays by constituent country",
              "verifiedScope": {"kind": "public-holidays-by-division", "regions": sum(DIVISIONS.values(), []),
                                "sourceDivisions": DIVISIONS, "completeWithinPublishedSource": True,
                                "schoolHolidays": "not-covered", "localPublicHolidays": "not-covered",
                                "employmentEntitlement": "No universal employer-closure or paid-leave claim."},
              "sources": [gov_source], "countsByDivision": counts, "entries": sorted(entries, key=lambda e: (e["von"], e["sourceDivision"]))}
        path = ROOT / "canonical" / f"GB-{year}.json"
        write_json(path, gb)
        files.append({"file": str(path.relative_to(ROOT)), "country": "GB", "year": year, "entryCount": len(entries),
                      "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
        comparison["gb"][str(year)] = gb_comparison

        events = [e for e in opm if e["date"].startswith(str(year) + "-")]
        check(len(events) == {2026: 11, 2027: 12, 2028: 10}[year], f"US {year} observed calendar-year count")
        entries = []
        for e in events:
            check(e["name"] != "Inauguration Day", f"US {year} no DC-only inauguration promoted to national")
            original = us_original_day(e)
            comment = "US federal holiday (OPM; federal employees, Monday–Friday schedule)."
            if original != e["date"]:
                comment += f" Observed substitute for {original}."
            entries.append({"von": e["date"], "bis": e["date"], "name": e["name"],
                            "art": "public-holiday", "providerType": "Public", "temporalScope": "FullDay",
                            "comment": comment, "nationwide": True, "regions": [],
                            "calendarScope": "US-FEDERAL-OPM", "originalDate": original,
                            "sourceScheduleYear": e["scheduleYear"]})
        for expected_day, expected_name in ({2026: {"2026-07-03": "Independence Day"},
                2027: {"2027-06-18": "Juneteenth National Independence Day", "2027-07-05": "Independence Day",
                       "2027-12-24": "Christmas Day", "2027-12-31": "New Year’s Day"},
                2028: {"2028-11-10": "Veterans Day"}}[year]).items():
            check(any(e["von"] == expected_day and e["name"] == expected_name for e in entries), f"US exact observed date {expected_day}")
        if year == 2027:
            e = next(e for e in entries if e["von"] == "2027-12-31")
            check(e["sourceScheduleYear"] == 2028 and e["originalDate"] == "2028-01-01", "Cross-year New Year 2028 imported into calendar 2027")
        us = {"schemaVersion": 1, "country": "US", "year": year, "calendar": "US federal holidays (OPM; Monday–Friday federal employees)",
              "verifiedScope": {"kind": "federal-employees", "id": "US-FEDERAL-OPM", "workSchedule": "Monday-Friday",
                                "completeWithinPublishedSource": True, "dateBasis": "actual-observed-calendar-year",
                                "stateHolidays": "not-covered", "localHolidays": "not-covered", "schoolHolidays": "not-covered",
                                "employmentEntitlement": "Nationwide federal scope only; does not imply leave for state or private employees.",
                                "integrationRequirement": "Keep this calendar scope visible and selected explicitly when used for time projections."},
              "sources": [opm_source], "entries": sorted(entries, key=lambda e: (e["von"], e["name"]))}
        path = ROOT / "canonical" / f"US-{year}.json"
        write_json(path, us)
        files.append({"file": str(path.relative_to(ROOT)), "country": "US", "year": year, "entryCount": len(entries),
                      "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
        nager = read_json(f"nager-v4-US-{year}.json")
        national_public = [e for e in nager if e["nationalHoliday"] and "Public" in e["holidayTypes"]]
        check(len(nager) == 17 and len(national_public) == 10, f"Nager US {year} 17 total, 10 national Public")
        check(all("observedDate" not in e for e in nager), f"Nager Community US {year} no observedDate")
        patriots = f"{year}-04-" + {2026: "20", 2027: "19", 2028: "17"}[year]
        check(not any(e["date"] == patriots for e in nager), f"Nager US {year} lacks MA Patriots' Day")
        comparison["us"][str(year)] = {"opmObservedCalendarYearCount": len(events), "nagerTotalCount": len(nager),
            "nagerNationalPublicCount": len(national_public), "massachusettsPatriotsDayMissing": patriots,
            "opmDatesMissingFromV4NationalPublic": sorted({e["von"] for e in entries} - {e["date"] for e in national_public})}
    schema = read_json("nager-openapi-v4.json")["components"]["schemas"]["PublicHolidayV4Dto"]["properties"]
    check(set(schema) == {"date", "name", "countryCode", "nationalHoliday", "subdivisionCodes", "holidayTypes"}, "Nager Community v4 exact documented fields")
    write_json(ROOT / "comparison.json", comparison)
    write_json(ROOT / "canonical" / "manifest.json", {"schemaVersion": 1, "sourceAuditDate": "2026-11-29", "files": files,
        "scopeNotice": "Source-data verification only. Application adapter, cache, GUI, print and time-projection tests remain separate."})
    write_json(ROOT / "verification-results.json", {"passed": sum(c["passed"] for c in checks), "failed": sum(not c["passed"] for c in checks),
        "checks": checks, "officialSourceYears": {"GOV.UK": [min(e["date"][:4] for d in gov.values() for e in d["events"]),
                                                    max(e["date"][:4] for d in gov.values() for e in d["events"])],
                                                 "OPM": [min(e["date"] for e in opm), max(e["date"] for e in opm)]}})
    print(json.dumps({"passed": len(checks), "failed": 0, "files": files}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    build()
