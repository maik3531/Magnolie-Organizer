#!/usr/bin/env python3
"""Read-only provider inventory and 2026/2027 availability collection.

These snapshots establish returned data, not legal or school-calendar completeness.
"""
import argparse
import concurrent.futures
from collections import Counter
import datetime
import hashlib
import html
import json
from pathlib import Path
import re
import urllib.error
import urllib.parse
import urllib.request


ARABIC_COUNTRIES = "AE BH DZ DJ EG IQ JO KM KW LB LY MA MR OM PS QA SA SD SO SY TN YE".split()
FOCUS_COUNTRIES = sorted(set(
    "US GB RU TR CA AU NZ IE PT BR DK NO UA BY IN CN JP HK MO TW SG CY FO GL SJ".split()
    + ARABIC_COUNTRIES
))
YEARS = (2026, 2027)


def summarize(rows, provider, year):
    lower, upper = f"{year}-01-01", f"{year}-12-31"
    if provider == "nager":
        selected = [r for r in rows if lower <= r.get("date", "") <= upper]
        return {
            "rows": len(selected),
            "unique_dates": len({r["date"] for r in selected}),
            "public_rows": sum("Public" in r.get("holidayTypes", []) for r in selected),
            "school_tagged_single_dates": sum("School" in r.get("holidayTypes", []) for r in selected),
            "national_rows": sum(r.get("nationalHoliday") is True for r in selected),
            "type_counts": dict(Counter(t for r in selected for t in r.get("holidayTypes", []))),
            "subdivision_codes": sorted({c for r in selected for c in r.get("subdivisionCodes") or []}),
            "first_date": min((r["date"] for r in selected), default=None),
            "last_date": max((r["date"] for r in selected), default=None),
            "response_fields": sorted({key for r in selected for key in r}),
            "school_period_coverage_confirmed": False,
            "calendar_completeness_confirmed": False,
        }
    selected = [r for r in rows if r.get("startDate", "") <= upper and r.get("endDate", "") >= lower]
    school = [r for r in selected if r.get("type") == "School"]
    full_school = [r for r in school if r.get("temporalScope") == "FullDay"]
    return {
        "rows": len(selected),
        "public_rows": sum(r.get("type") == "Public" for r in selected),
        "school_rows": len(school),
        "full_day_school_rows": len(full_school),
        "type_counts": dict(Counter(r.get("type", "missing") for r in selected)),
        "national_rows": sum(r.get("nationwide") is True for r in selected),
        "subdivision_codes": sorted({s["code"] for r in selected for s in r.get("subdivisions", [])}),
        "group_codes": sorted({s["code"] for r in selected for s in r.get("groups", [])}),
        "first_start": min((r["startDate"] for r in selected), default=None),
        "last_end": max((r["endDate"] for r in selected), default=None),
        "last_school_end": max((r["endDate"] for r in school), default=None),
        "school_days_at_year_edges": {
            d: any(r["startDate"] <= d <= r["endDate"] for r in full_school)
            for d in (lower, upper)
        },
        "calendar_completeness_confirmed": False,
    }


def fetch(spec, output):
    entry = dict(spec)
    entry["observed_at_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    req = urllib.request.Request(spec["url"], headers={
        "User-Agent": "Magnolie-Organizer-source-audit/1.0", "Accept": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            data = response.read()
            entry.update(http_status=response.status, final_url=response.url,
                         content_type=response.headers.get("Content-Type"))
    except urllib.error.HTTPError as error:
        data = error.read()
        entry.update(http_status=error.code, error=str(error))
    except Exception as error:
        entry["error"] = str(error)
        return entry
    filename = f"raw/{spec['id']}.json"
    (output / filename).write_bytes(data)
    entry.update(file=filename, sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))
    if entry.get("http_status") == 200:
        try:
            rows = json.loads(data)
            entry["response_is_list"] = isinstance(rows, list)
            if isinstance(rows, list):
                entry["row_count"] = len(rows)
                entry["years"] = {str(year): summarize(rows, spec["provider"], year) for year in YEARS}
            else:
                entry["error"] = "HTTP 200 response is not a list"
        except Exception as error:
            entry["error"] = f"Invalid response: {error}"
    return entry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(__file__).parent)
    parser.add_argument("--provider", choices=["openholidays", "nager", "both"], default="both")
    args = parser.parse_args()
    output = args.output.resolve()
    (output / "raw").mkdir(parents=True, exist_ok=True)
    countries = json.loads((output / "raw/openholidays-countries.json").read_text())
    country_codes = sorted(c["isoCode"] for c in countries)
    specs = []
    if args.provider in ("both", "openholidays"):
        for code in country_codes:
            for kind in ("PublicHolidays", "SchoolHolidays"):
                query = urllib.parse.urlencode({
                    "countryIsoCode": code, "validFrom": "2026-01-01", "validTo": "2027-12-31",
                })
                specs.append({"id": f"openholidays-{code}-{kind}-2026-2027", "provider": "openholidays",
                              "country": code, "kind": kind, "url": "https://openholidaysapi.org/" + kind + "?" + query})
    if args.provider in ("both", "nager"):
        for code in FOCUS_COUNTRIES:
            for year in YEARS:
                specs.append({"id": f"nager-v4-{code}-{year}", "provider": "nager", "country": code,
                              "kind": "Holidays", "requested_year": year,
                              "url": f"https://nagerholidays.com/api/v4/Holidays/{code}/{year}"})
    report = {
        "schema": 1, "years": list(YEARS), "provider_country_codes": country_codes,
        "focus_country_codes": FOCUS_COUNTRIES,
        "scope": "Read-only live availability; positive rows and listed countries never certify completeness.",
        "data": [],
    }
    path = output / ("live-" + args.provider + ".json")
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(fetch, spec, output) for spec in specs]
        for future in concurrent.futures.as_completed(futures):
            report["data"].append(future.result())
            report["data"].sort(key=lambda item: item["id"])
            path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
            if len(report["data"]) % 10 == 0 or len(report["data"]) == len(specs):
                print(f"{len(report['data'])}/{len(specs)} snapshots saved", flush=True)
    print(json.dumps({"requests": len(specs), "http_statuses": dict(Counter(str(r.get('http_status')) for r in report['data'])),
                      "errors": [{k: r.get(k) for k in ('id', 'http_status', 'error')} for r in report['data'] if r.get('error')]}))


if __name__ == "__main__":
    main()
