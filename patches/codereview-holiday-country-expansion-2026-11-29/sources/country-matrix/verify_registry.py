#!/usr/bin/env python3
"""Verify evidence integrity and conservative claims; no network or product writes."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path(__file__).parent)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    root = args.directory.resolve()
    load = lambda name: json.loads((root / name).read_text(encoding="utf-8"))
    registry = load("calendar-country-registry.json")
    countries = {r["code"]: r for r in registry["countries"]}
    checks = []

    def check(name, condition, **details):
        checks.append({"check": name, "passed": bool(condition), **details})

    live = load("live-openholidays.json")["data"] + load("live-nager.json")["data"]
    for snapshot in live:
        data = (root / snapshot["file"]).read_bytes()
        check("Raw snapshot retains recorded digest", hashlib.sha256(data).hexdigest() == snapshot["sha256"], file=snapshot["file"])
        if snapshot["http_status"] == 200:
            rows = json.loads(data)
            check("Successful response has recorded list length", isinstance(rows, list) and len(rows) == snapshot["row_count"], id=snapshot["id"])
        elif snapshot["http_status"] == 204:
            check("No-content response remains empty", data == b"", id=snapshot["id"])
        else:
            check("Unexpected status explicitly retained", bool(snapshot.get("error")), id=snapshot["id"])

    oh_codes = {r["isoCode"] for r in load("raw/openholidays-countries.json")}
    nager_codes = {r["countryCode"] for r in load("raw/nager-v4-country-inventory.json")}
    check("Exactly 36 live OpenHolidays country identities", len(oh_codes) == 36 and oh_codes == {c for c, r in countries.items() if r["openholidays"]["listed_country"]})
    check("Exactly 204 live Nager v4 country identities", len(nager_codes) == 204 and nager_codes == {c for c, r in countries.items() if r["nager"]["api_v4_listed"]})
    check("All 249 catalog territories retained separately", len(countries) == len(registry["countries"]) == 249)
    product = load("product-selection.json")
    check("Exactly 20 real UI languages, no system pseudo-locale", len(registry["languages"]) == 20 and {r["code"] for r in registry["languages"]} == set(product["sources"][0]["ui_language_codes"]))
    check("Both current desktop country selectors agree", product["selectors_equal"])
    check("Existing 12 national selections preserved", {c for c, r in countries.items() if r["product"]["kind"] == "country"} == {c["code"] for c in product["sources"][0]["countries"]})
    for code, scope in product["french_territory_selection"].items():
        check("French territory is already a separate FR scope", countries[code]["product"].get("subdivision") == scope, code=code)
    candidates = set(registry["candidate_openholidays_countries"])
    check("23 additional countries have public rows in both years", len(candidates) == 23 and all(c not in {r["code"] for r in product["sources"][0]["countries"]} and all(countries[c]["openholidays"]["live_years"][str(y)]["public_rows"] > 0 for y in (2026, 2027)) for c in candidates))
    check("Brazil is not enabled by its directory entry", "BR" not in candidates and all(countries["BR"]["openholidays"]["live_years"][str(y)]["public_rows"] == 0 for y in (2026, 2027)))
    check("Russia is not misreported as an OpenHolidays country", "RU" not in oh_codes and not countries["RU"]["openholidays"]["listed_country"])
    check("Four official manifests remain separate candidates", set(registry["candidate_official_manifest_countries"]) == {"US", "GB", "RU", "TR"} and all(not countries[c]["product"]["available"] for c in ("US", "GB", "RU", "TR")))
    check("Proposed total is 39, not already implemented", registry["proposed_country_count_after_expansion"] == 39 and registry["counts"]["selectable_countries"] == 12)
    check("No country given an unsupported completeness claim", all(r["calendar_completeness_confirmed"] is False for r in countries.values()))
    check("Nager single-date School type is not school period support", all(r["nager"]["school_period_source_verified"] is False for r in countries.values()))
    for code in ("IN", "AE", "SA", "QA", "OM", "JO", "KW", "LB", "PS"):
        check("Missing-country negative control", not countries[code]["nager"]["api_v4_listed"] and not countries[code]["openholidays"]["listed_country"], code=code)
    for code in ("US", "GB", "RU", "TR", "CA", "AU", "NZ", "DK", "NO", "CN", "JP", "UA"):
        check("Positive API control has dated response evidence", all(countries[code]["nager"]["live_years"][str(y)]["row_count"] > 0 for y in (2026, 2027)), code=code)

    result = {"schema": 1, "observed_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "scope": "Evidence integrity and registry honesty; not official date approval or product runtime tests.",
              "registry_sha256": hashlib.sha256((root / "calendar-country-registry.json").read_bytes()).hexdigest(),
              "passed": sum(c["passed"] for c in checks), "total": len(checks), "checks": checks}
    output = args.output or root / "verification-report.json"
    output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{result['passed']}/{result['total']} evidence checks passed")
    for item in checks:
        if not item["passed"]:
            print(json.dumps(item))
    return 0 if result["passed"] == result["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
