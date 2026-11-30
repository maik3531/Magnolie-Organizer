#!/usr/bin/env python3
"""Independent data/scope checks. This is not a product UI or native-platform test."""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import hashlib
import html
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
SUPPORTED = set("AD AE AL AT AU BE BG BH BY CA CH CN CZ DE DJ DK DZ EE EG ES FR GB HR HU IE IN IQ IT JO JP KM KW LB LI LT LU LV LY MA MC MD MR MT MX NL NO NZ OM PL PS PT QA RO RS RU SA SD SE SI SK SM SO SY TD TN TR UA US VA YE ZA".split())
CHRISTMAS_SHA = "5bbd8dbc910feaeecb8287877bbddfceade7e05299a1212c8da20010c1ee45aa"
WESTERN = {2026: "2026-04-05", 2027: "2027-03-28", 2028: "2028-04-16"}
EASTERN = {2026: "2026-04-12", 2027: "2027-05-02", 2028: "2028-04-16"}
FIRST_ADVENT = {2026: "2026-11-29", 2027: "2027-11-28", 2028: "2028-12-03"}


def load(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def western_computus(year):
    """Gregorian integer computus, independent of the published date literals."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    n = h + l - 7 * m + 114
    return dt.date(year, n // 31, n % 31 + 1)


def eastern_computus(year):
    """Traditional Julian paschalion converted to Gregorian, for 2026–2028 only."""
    if not 2026 <= year <= 2028:
        raise ValueError("The reviewed eastern conversion is limited to 2026–2028")
    a, b, c = year % 4, year % 7, year % 19
    d = (19 * c + 15) % 30
    e = (2 * a + 4 * b - d + 34) % 7
    month, day = (d + e + 114) // 31, (d + e + 114) % 31 + 1
    return dt.date(year, month, day) + dt.timedelta(days=13)


def advent_sundays(year):
    # Search four actual Sundays before Christmas rather than using a copied formula.
    dates = []
    day = dt.date(year, 12, 24)
    while len(dates) < 4:
        if day.weekday() == 6:
            dates.append(day)
        day -= dt.timedelta(days=1)
    return list(reversed(dates))


def scope_matches(rule, country, region, parents):
    if country not in rule["countries"]:
        return False
    if not rule["regions"]:
        return True
    if not region:
        return False
    # The fixture contains the reviewed provider's explicit ancestor arrays.
    ancestors = parents.get(region, []) if country == "ES" else []
    return any(code == region or code in ancestors for code in rule["regions"])


def easter_matches(data, date, country, region, parents):
    day = dt.date.fromisoformat(date)
    matches = set()
    for rule in data["easterRules"]:
        if not (rule["fromYear"] <= day.year <= rule["toYear"]):
            continue
        if not scope_matches(rule, country, region, parents):
            continue
        base = dt.date.fromisoformat(rule["dates"][str(day.year)])
        if (day - base).days in rule["dayOffsets"]:
            matches.add(rule["festivalId"])
    return sorted(matches)


def advent_count(data, date, country, region, parents):
    day = dt.date.fromisoformat(date)
    legacy = data["preserveLegacyAdvent"]
    allowed = country in legacy["countries"] and day.year >= legacy["fromYear"]
    for rule in data["adventRules"]:
        if rule["fromYear"] <= day.year <= rule["toYear"] and scope_matches(rule, country, region, parents):
            allowed = True
    sundays = advent_sundays(day.year)
    return sundays.index(day) + 1 if allowed and day in sundays else 0


def plain_text(raw):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw)))


def verify(data, parents, cases, capture_dir=None, product_root=None):
    count = 0
    def check(condition, label):
        nonlocal count
        count += 1
        if not condition:
            raise AssertionError(label)

    check(len(SUPPORTED) == 71, "reviewed supported-country inventory")
    check(data["schemaVersion"] == 1, "schema version")
    sources = {s["id"]: s for s in data["sources"]}
    check(len(sources) == len(data["sources"]), "unique source IDs")
    used = set()
    ids = []
    for kind in ("easterRules", "adventRules"):
        for rule in data[kind]:
            ids.append(rule["id"])
            check(bool(rule["countries"]) and set(rule["countries"]) <= SUPPORTED, rule["id"] + " supported country")
            check((rule["fromYear"], rule["toYear"]) == (2026, 2028), rule["id"] + " explicit review window")
            check(bool(rule["sourceIds"]) and set(rule["sourceIds"]) <= sources.keys(), rule["id"] + " actual source references")
            used.update(rule["sourceIds"])
            for region in rule["regions"]:
                check(rule["countries"] == ["ES"] and region in parents, rule["id"] + " known explicit region")
            if kind == "easterRules":
                check(rule["festivalId"] == "easter", "same identity across dates/calendars")
                check(rule["calendar"] in ("western", "orthodox"), "reviewed calendar variant")
                check(bool(rule["dayOffsets"]) and set(rule["dayOffsets"]) <= {0, 1}, rule["id"] + " explicitly reviewed day offsets")
                expected = WESTERN if rule["calendar"] == "western" else EASTERN
                compute = western_computus if rule["calendar"] == "western" else eastern_computus
                check(set(rule["dates"]) == {"2026", "2027", "2028"}, rule["id"] + " date years")
                for year in (2026, 2027, 2028):
                    actual = dt.date.fromisoformat(rule["dates"][str(year)])
                    check(actual.isoformat() == expected[year], rule["id"] + " independently recorded date")
                    check(actual == compute(year), rule["id"] + " independent computus")
                    check(actual.weekday() == 6, rule["id"] + " Sunday base")
            else:
                check(rule["festivalId"] == "advent", "Advent identity")
                check(rule["dateRule"] == "four-sundays-strictly-before-december-25", "four pre-Christmas Sundays")
                for year in (2026, 2027, 2028):
                    check(rule["firstSundays"][str(year)] == FIRST_ADVENT[year], "published first Advent date")
                    check(advent_sundays(year)[0].isoformat() == FIRST_ADVENT[year], "independent Advent date search")
    check(len(ids) == len(set(ids)), "unique rule IDs")
    check(used == sources.keys(), "active sources are referenced, no inactive capture slips in")
    check(data["preserveLegacyAdvent"]["countries"] == ["DE", "AT"], "historical Advent countries")
    check(data["preserveLegacyAdvent"]["fromYear"] == 1950, "historical Advent lower bound retained")
    check(data["preserveLegacyAdvent"]["keepExistingUpperBound"] is True, "historical Advent upper bound retained")
    check(data["unchangedChristmasRegistry"]["sha256"] == CHRISTMAS_SHA, "unchanged Christmas contract")
    for sid, source in sources.items():
        check(bool(re.fullmatch(r"[0-9a-f]{64}", source.get("sha256", ""))), sid + " genuine hash field")
        check(source["captureStatus"] == "captured" and source["bytes"] > 0, sid + " active original captured")
        check(source["rawIncluded"] is False, sid + " no full-page republication")
        if capture_dir:
            raw = (capture_dir / source["rawFile"]).read_bytes()
            check(len(raw) == source["bytes"], sid + " original byte count")
            check(hashlib.sha256(raw).hexdigest() == source["sha256"], sid + " original byte checksum")

    for case in cases["easter"]:
        actual = easter_matches(data, case["date"], case["country"], case.get("region", ""), parents)
        check(actual == case["expected"], case["id"])
    for case in cases["advent"]:
        actual = advent_count(data, case["date"], case["country"], case.get("region", ""), parents)
        check(actual == case["expectedCandles"], case["id"])

    gaps = load("coverage-gaps.json")
    check(set(gaps["countries"]) == SUPPORTED, "all 71 countries remain explicit in existing monitoring")
    check(all(c["complete"] is False for c in gaps["countries"].values()), "no unsupported completeness closure")
    check(gaps["existingMonitoringOnly"] is True, "no new monitor")
    check(len(advent_sundays(2028)) == 4 and advent_sundays(2028)[-1] == dt.date(2028, 12, 24), "24 December 2028 is fourth Advent")

    if capture_dir:
        west = plain_text((capture_dir / sources["western-calendar"]["rawFile"]).read_text())
        for year, easter_text, advent_text in ((2026, "5 April", "29 November"), (2027, "28 March", "28 November"), (2028, "16 April", "3 December")):
            match = re.search(rf"{year} Ash Wednesday.*?(?={year + 1} Ash Wednesday)", west)
            check(bool(match), f"captured western source year {year}")
            check("Easter Day " + easter_text in match.group(), f"captured western Easter {year}")
            check("First Sunday of Advent " + advent_text in match.group(), f"captured Advent {year}")
        east = plain_text((capture_dir / sources["romanian-calendar-basilica"]["rawFile"]).read_text())
        eastern_table = east.split("Paștele Ortodox:", 1)[1].split("Paștele catolic:", 1)[0]
        for year, date in ((2026, "12 aprilie"), (2027, "2 mai"), (2028, "16 aprilie")):
            check(bool(re.search(rf"{year}\s*[–-]\s*{date}", eastern_table)), f"captured Orthodox table {year}")
        check(bool(re.search(r"2027\s*[–-]\s*28 aprilie", east.split("Paștele catolic:", 1)[1])), "known primary-source western typo recorded")
        check(WESTERN[2027] != "2027-04-28" and dt.date(2027, 4, 28).weekday() != 6, "bad western 2027 value rejected")

    composites = []
    if product_root:
        original = (product_root / data["unchangedChristmasRegistry"]["path"]).read_bytes()
        check(hashlib.sha256(original).hexdigest() == CHRISTMAS_SHA, "Christmas registry bytes unchanged in product")
        christmas = json.loads(original)
        check(len(christmas["rules"]) == 98, "all 98 Christmas rules retained")
        for country in ("DE", "AT", "DK", "NO", "SE", "LU"):
            matches = [r for r in christmas["rules"] if country in r["countries"] and not r["regions"] and r["month"] == 12 and r["day"] == 24 and r["fromYear"] <= 2028 <= r["toYear"]]
            check(any(r["festivalId"] == "christmas-eve" for r in matches), country + " existing Christmas Eve identity")
            check(advent_count(data, "2028-12-24", country, "", parents) == 4, country + " simultaneous fourth Advent")
            composites.append({"country": country, "date": "2028-12-24", "expectedIndependentMatches": ["christmas-eve", "advent:4"], "renderingTestRequiredInProduct": True})
    return count, composites


def mutation_checks(data, parents, cases):
    mutations = []
    def rejected(label, edit_data=None, edit_parents=None):
        variant, hierarchy = copy.deepcopy(data), copy.deepcopy(parents)
        if edit_data:
            edit_data(variant)
        if edit_parents:
            edit_parents(hierarchy)
        try:
            verify(variant, hierarchy, cases)
        except (AssertionError, KeyError, ValueError):
            mutations.append({"case": label, "rejected": True})
            return
        raise AssertionError("Bad mutation accepted: " + label)
    def rule(data, country, offset=None):
        return next(r for r in data["easterRules"] if r["countries"] == [country] and (offset is None or r["dayOffsets"] == offset))
    rejected("Spanish regional Monday broadened to all Spain", lambda d: rule(d, "ES", [1]).update(regions=[]))
    rejected("Madrid wrongly inherits Catalonia", edit_parents=lambda p: p["ES-MD-MD"].append("ES-CT"))
    rejected("Fabricated prefix descendant admitted", edit_parents=lambda p: p.update({"ES-CT-FAKE": ["ES-CT"]}))
    rejected("Zurich city Monday generalized to country", lambda d: rule(d, "CH").update(dayOffsets=[0, 1]))
    rejected("Romanian Easter silently switched to western date", lambda d: rule(d, "RO")["dates"].update({"2026": "2026-04-05"}))
    rejected("Western source typo 28 April 2027 adopted", lambda d: rule(d, "DE")["dates"].update({"2027": "2027-04-28"}))
    rejected("Unreviewed Saturday offset activated", lambda d: rule(d, "SE").update(dayOffsets=[-1, 0, 1]))
    rejected("Shared Easter identity split by calendar", lambda d: rule(d, "UA").update(festivalId="orthodox-easter"))
    rejected("New Advent window silently widened", lambda d: d["adventRules"][0].update(toYear=2029))
    rejected("Historical DE/AT Advent truncated", lambda d: d["preserveLegacyAdvent"].update(fromYear=2026))
    rejected("Fourth Advent 2028 shifted one week", lambda d: d["adventRules"][0]["firstSundays"].update({"2028": "2028-11-26"}))
    rejected("Uncaptured original source passed as active", lambda d: d["sources"][0].update(sha256=""))
    rejected("Christmas registry identity altered", lambda d: d["unchangedChristmasRegistry"].update(sha256="0" * 64))
    return mutations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-dir", type=Path)
    parser.add_argument("--product-root", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    data = load("culture-rules.json")
    parents = load("test-region-parents.json")["regionParents"]
    cases = load("culture-cases.json")
    assertions, composites = verify(data, parents, cases, args.capture_dir, args.product_root)
    mutations = mutation_checks(data, parents, cases)
    report = {
        "status": "passed",
        "testKind": "Independent source, date and scope data verification; not native/UI integration tests",
        "assertions": assertions,
        "easterCases": len(cases["easter"]),
        "adventCases": len(cases["advent"]),
        "negativeMutationsRejected": len(mutations),
        "mutationResults": mutations,
        "activeSourceHashesChecked": len(data["sources"]) if args.capture_dir else 0,
        "sourceDateTablesChecked": bool(args.capture_dir),
        "christmasRegistryBytesChecked": bool(args.product_root),
        "compositeDataCases": composites,
        "nativeRenderingAndContextChangeVerification": "required in parent product integration; not claimed by this data verifier",
        "cultureRulesSha256": hashlib.sha256((HERE / "culture-rules.json").read_bytes()).hexdigest(),
    }
    if args.report:
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
