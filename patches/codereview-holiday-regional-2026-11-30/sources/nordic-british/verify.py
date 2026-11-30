#!/usr/bin/env python3
"""Independent scope, boundary, legacy-preservation and source checks.

Does not import build.py. Source comparisons use raw official snapshots when
--capture-dir is supplied. Without it the report explicitly says facts-only.
"""
import argparse
import copy
import datetime as dt
import hashlib
import html
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
WELSH = ["ANGLESEY", "BLAENAU-GWENT", "BRIDGEND", "CAERPHILLY", "CARDIFF",
         "CARMARTHENSHIRE", "CEREDIGION", "CONWY", "DENBIGHSHIRE", "FLINTSHIRE",
         "GWYNEDD", "MERTHYR-TYDFIL", "MONMOUTHSHIRE", "NEATH-PORT-TALBOT",
         "NEWPORT", "PEMBROKESHIRE", "POWYS", "RHONDDA-CYNON-TAF", "SWANSEA",
         "TORFAEN", "VALE-OF-GLAMORGAN", "WREXHAM"]
EXPECTED = {
    "DK": {"DK-AARHUS", "DK-AALBORG", "DK-ODENSE", "DK-ROSKILDE", "DK-KALUNDBORG"},
    "NO": {"NO-TRONDHEIM-GR", "NO-ROGALAND-VGS", "NO-AKERSHUS-VGS"},
    "GB": {"GB-WLS-" + s for s in WELSH} | {
        "GB-NIR-COMMON", "GB-ENG-LEEDS-LA", "GB-SCT-EDINBURGH"}}
COUNTS = {"DK": 89, "NO": 59, "GB": 298}


def load(name):
    return json.loads((HERE / name).read_text())


def need(condition, message):
    if not condition:
        raise AssertionError(message)


def selected(catalog, scope, kind="School"):
    return [r for r in catalog["countries"][scope[:2]]["entries"]
            if r["art"] == "school-holiday" and scope in r.get("regions", [])
            and (kind is None or r["providerType"] == kind)]


def exact(catalog, scope, start, end=None, kind="School"):
    return any(r["von"] == start and r["bis"] == (end or start)
               for r in selected(catalog, scope, kind))


def closed(catalog, scope, day):
    return any(r["von"] <= day <= r["bis"] for r in selected(catalog, scope))


def validate(catalog):
    old = load("baseline-countries.json")["countries"]
    manifest = {s["id"]: s for s in load("source-manifest.json")["sources"]}
    checks = 0
    def check(value, message):
        nonlocal checks
        need(value, message)
        checks += 1
    for country, expected in EXPECTED.items():
        profile, baseline = catalog["countries"][country], old[country]
        check(set(profile["regions"]) - set(baseline["regions"]) == expected,
              country + " exact new authority/school-level set")
        check(len(profile["regions"]) == len(set(profile["regions"])), "duplicate region")
        check(profile["allowAllRegions"] is False, "exclusive school scopes cannot be unioned")
        check(profile["publicCoverage"] == baseline["publicCoverage"], "public replacement authority changed")
        check(profile["publicYears"] == baseline["publicYears"], "public years changed")
        check(profile["schoolCoverage"] == baseline["schoolCoverage"] == {}, "school replacement authority widened")
        check(set(profile["publicParentRegions"]) == expected, "missing explicit parent map")
        for scope in expected:
            parent = "" if country in ("DK", "NO") else "-".join(scope.split("-")[:2])
            check(profile["publicParentRegions"][scope] == [parent], "wrong public parent: " + scope)
            check(all(profile["regionNames"][scope].get(x) for x in ("en", "de")), "missing scope label")
            native = "da" if country == "DK" else "nn" if scope == "NO-ROGALAND-VGS" else "nb" if country == "NO" else "en"
            check(bool(profile["regionNames"][scope].get(native)), "missing original-language label")
            check(all(profile["scopeNoticeMaps"][scope].get(x) for x in ("en", "de", native)), "missing scope limits")
        legacy_count = len(baseline["entries"])
        check(len(profile["entries"]) == legacy_count + COUNTS[country], "unexpected supplement count")
        for before, after in zip(baseline["entries"], profile["entries"][:legacy_count]):
            expected_row = copy.deepcopy(before)
            if before["art"] == "public-holiday" and not before.get("nationwide"):
                for scope in profile["publicParentRegions"]:
                    if set(before.get("regions", [])).intersection(profile["publicParentRegions"][scope]):
                        expected_row["regions"].append(scope)
            check(after == expected_row, "legacy row modified or wrong public inheritance")
        ids = set()
        for row in profile["entries"][legacy_count:]:
            check(row["art"] == "school-holiday" and row["providerType"] in
                  {"School", "BackToSchool", "EndOfLessons"}, "new row has wrong legal/type semantics")
            check(row["nationwide"] is False and len(row["regions"]) == 1 and row["regions"][0] in expected,
                  "local school row widened to national/alternative schools")
            a, b = dt.date.fromisoformat(row["von"]), dt.date.fromisoformat(row["bis"])
            check(a <= b and 2026 <= a.year <= b.year <= 2028, "invalid published interval")
            check(row["temporalScope"] == "FullDay", "unexpected school temporal scope")
            check(row["providerType"] == "School" or a == b, "school marker became a period")
            check(row["name"] == row["names"]["EN"] and bool(row["names"]["DE"]), "event name missing")
            check(bool(row["sourceIds"]) and all(s in manifest for s in row["sourceIds"]), "missing primary source")
            check(row["sourceFactId"] not in ids, "duplicate fact identifier")
            ids.add(row["sourceFactId"])
    # Independently selected controls capture the material differences between calendars.
    examples = [
        ("DK-AARHUS", "2027-02-13", "2027-02-21", "School"),
        ("DK-AARHUS", "2027-06-26", "2027-08-08", "School"),
        ("DK-AALBORG", "2027-02-20", "2027-02-28", "School"),
        ("DK-AALBORG", "2027-06-25", None, "EndOfLessons"),
        ("DK-AALBORG", "2027-06-26", "2027-08-10", "School"),
        ("DK-ODENSE", "2026-12-21", "2027-01-04", "School"),
        ("DK-ROSKILDE", "2028-06-24", "2028-08-08", "School"),
        ("DK-KALUNDBORG", "2028-06-24", "2028-08-14", "School"),
        ("NO-TRONDHEIM-GR", "2028-02-21", "2028-02-27", "School"),
        ("NO-TRONDHEIM-GR", "2027-06-19", "2027-08-22", "School"),
        ("NO-AKERSHUS-VGS", "2028-06-24", "2028-08-20", "School"),
        ("NO-ROGALAND-VGS", "2028-02-28", "2028-03-03", "School"),
        ("GB-WLS-POWYS", "2026-12-23", "2027-01-03", "School"),
        ("GB-WLS-CARDIFF", "2026-12-19", "2027-01-03", "School"),
        ("GB-WLS-POWYS", "2027-07-17", "2027-08-31", "School"),
        ("GB-WLS-CARDIFF", "2027-07-21", "2027-08-31", "School"),
        ("GB-WLS-WREXHAM", "2027-12-23", "2028-01-05", "School"),
        ("GB-WLS-ANGLESEY", "2027-09-01", None, "School"),
        ("GB-WLS-BLAENAU-GWENT", "2027-07-21", "2027-09-01", "School"),
        ("GB-NIR-COMMON", "2026-07-01", "2026-08-31", "School"),
        ("GB-NIR-COMMON", "2027-03-25", "2027-04-02", "School"),
        ("GB-ENG-LEEDS-LA", "2027-04-05", "2027-04-16", "School"),
        ("GB-ENG-LEEDS-LA", "2028-02-21", "2028-02-25", "School"),
        ("GB-SCT-EDINBURGH", "2027-04-05", "2027-04-19", "School"),
        ("GB-SCT-EDINBURGH", "2027-06-30", "2027-08-17", "School"),
        ("GB-SCT-EDINBURGH", "2028-06-30", None, "EndOfLessons"),
    ]
    for scope, a, b, provider in examples:
        check(exact(catalog, scope, a, b, provider), "missing independently checked boundary: " + scope + a)
    exclusions = [
        ("DK-AALBORG", "2027-06-25"), ("DK-AALBORG", "2027-08-11"),
        ("DK-AARHUS", "2028-06-24"), ("DK-ODENSE", "2028-06-24"),
        ("NO-TRONDHEIM-GR", "2027-06-18"), ("NO-TRONDHEIM-GR", "2027-08-23"),
        ("NO-ROGALAND-VGS", "2026-12-24"), ("NO-ROGALAND-VGS", "2027-07-05"),
        ("NO-AKERSHUS-VGS", "2026-11-11"), ("NO-AKERSHUS-VGS", "2027-11-10"),
        ("GB-NIR-COMMON", "2026-09-25"), ("GB-NIR-COMMON", "2027-01-25"),
        ("GB-NIR-COMMON", "2027-05-04"), ("GB-NIR-COMMON", "2027-07-01"),
        ("GB-WLS-WREXHAM", "2027-12-20"), ("GB-WLS-WREXHAM", "2027-12-22"),
        ("GB-WLS-CARDIFF", "2027-09-01"), ("GB-WLS-POWYS", "2027-07-16"),
        ("GB-WLS-CARDIFF", "2027-07-20"), ("GB-SCT-EDINBURGH", "2027-03-30"),
        ("GB-SCT-EDINBURGH", "2027-04-20"), ("GB-ENG-LEEDS-LA", "2027-03-30"),
    ]
    for scope, day in exclusions:
        check(not closed(catalog, scope, day), "unsupported closure: " + scope + day)
    return checks


MONTHS = {name: index for index, name in enumerate(
    "January February March April May June July August September October November December".split(), 1)}
DATE = r"(\d{1,2}) (" + "|".join(MONTHS) + r") (20\d{2})"


def en_date(parts):
    day, month, year = parts
    return dt.date(int(year), MONTHS[month], int(day))


def plain(s):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", s)).split())


def sections(raw):
    result = {}
    for part in re.split(r"<h2\b[^>]*>", raw, flags=re.I)[1:]:
        name, body = part.split("</h2>", 1)
        result[plain(name).casefold()] = body
    return result


def read_ics(path):
    content = re.sub(r"\r?\n[ \t]", "", path.read_text())
    records = []
    for block in content.split("BEGIN:VEVENT")[1:]:
        start = re.search(r"DTSTART;VALUE=DATE:(\d{8})", block)
        end = re.search(r"DTEND;VALUE=DATE:(\d{8})", block)
        summary = re.search(r"SUMMARY:([^\r\n]*)", block)
        if start and end and summary:
            records.append((dt.datetime.strptime(start[1], "%Y%m%d").date(),
                            dt.datetime.strptime(end[1], "%Y%m%d").date() - dt.timedelta(days=1),
                            summary[1]))
    return records


def source_checks(catalog, directory):
    report = {"matchedCaptureHashes": 0, "unavailableCaptures": [], "welshSourceIntervals": 0}
    for source in load("source-manifest.json")["sources"]:
        if source["captureStatus"] != "captured":
            report["unavailableCaptures"].append(source["id"])
            continue
        data = (directory / source["rawFile"]).read_bytes()
        need(len(data) == source["bytes"] and hashlib.sha256(data).hexdigest() == source["sha256"],
             "primary capture differs: " + source["id"])
        report["matchedCaptureHashes"] += 1
    # Compare all 22 authorities directly with the official HTML, independently
    # of the canonical fact JSON and of build.py.
    next_year = sections((directory / "gb-wales-2027.html").read_text())
    current = sections((directory / "gb-wales-approved-2026.html").read_text())
    for name in WELSH:
        code = "GB-WLS-" + name
        title = name.replace("-", " ").casefold()
        content = next_year[title]
        for paragraph in re.findall(r"<p\b[^>]*>(.*?)</p>", content, flags=re.S | re.I):
            text = plain(paragraph)
            if not text.startswith(("Half term holiday:", "Christmas holiday:", "Easter holiday:")):
                continue
            if name == "WREXHAM" and text.startswith("Christmas"):
                continue  # documented contradiction resolved against council PDF
            dates = [en_date(parts).isoformat() for parts in re.findall(DATE, text)]
            need(len(dates) == 2 and exact(catalog, code, *dates), "Welsh 2027/28 source mismatch: " + title)
            report["welshSourceIntervals"] += 1
        table = {}
        for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", current[title], flags=re.S | re.I):
            cells = [plain(c) for c in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", row, flags=re.S | re.I)]
            if len(cells) != 3 or not re.search(r"20\d{2}", cells[0]):
                continue
            year = re.search(r"20\d{2}", cells[0])[0]
            bounds = [en_date(re.search(DATE, v + " " + year).groups()) for v in cells[1:]]
            table[cells[0]] = bounds
        need(len(table) == 6, "not all six 2026/27 source rows parsed: " + title)
        for label in ("Autumn Half Term 2026", "Spring Half Term 2027", "Summer Half Term 2027"):
            need(exact(catalog, code, *[d.isoformat() for d in table[label]]), "2026/27 half-term mismatch")
            report["welshSourceIntervals"] += 1
        for first, second in (("Autumn Term 2026", "Spring Term 2027"), ("Spring Term 2027", "Summer Term 2027")):
            lo = table[first][1] + dt.timedelta(days=1)
            hi = table[second][0] - dt.timedelta(days=1)
            need(exact(catalog, code, lo.isoformat(), hi.isoformat()), "term-boundary inclusion error")
            report["welshSourceIntervals"] += 1
        term_start = en_date(re.search(r"Term starts:.*?" + DATE, plain(content)).groups())
        lo, hi = table["Summer Term 2027"][1] + dt.timedelta(days=1), term_start - dt.timedelta(days=1)
        need(exact(catalog, code, lo.isoformat(), hi.isoformat()), "summer-boundary conversion error")
        report["welshSourceIntervals"] += 1
    aarhus = read_ics(directory / "dk-aarhus-ics.ics")
    matches = 0
    for row in selected(catalog, "DK-AARHUS"):
        if row["von"] == "2028-05-01":
            continue  # on official HTML; absent from the subscribed feed
        a, b = dt.date.fromisoformat(row["von"]), dt.date.fromisoformat(row["bis"])
        need(any(start <= a <= b <= end for start, end, _ in aarhus), "Aarhus inclusive/exclusive ICS boundary")
        matches += 1
    report["aarhusIntervalsCorroboratedByIcs"] = matches
    need(any(a.isoformat() == "2028-06-24" and b == a and "begynder" in s for a, b, s in aarhus), "summer-start feed marker changed")
    trondheim = read_ics(directory / "no-trondheim-ics.ics")
    need(any(a.isoformat() == "2028-02-21" and b.isoformat() == "2028-02-25" and "Vinterferie" in s for a, b, s in trondheim), "known ICS weekday-only winter interval changed")
    report["documentedSourceDifferences"] = [
        "Wrexham 2027 Christmas: GOV.WALES holiday-start paragraph contradicts term end; council PDF establishes 23 December through 5 January.",
        "Trondheim winter 2028: HTML includes 21–27 February; ICS uses 21–25 February (exclusive DTEND 26 February). HTML interval retained explicitly.",
        "Aarhus 1 May 2028 is present on municipal HTML and absent from ICS; HTML fact retained.",
        "ICS summer-start, school-start/end, nursery/SFO closures and discretionary Sami leave must not be treated as generic school vacation periods."]
    return report


def negative_controls(catalog):
    def mutate_row(doc, scope, date, **values):
        row = next(r for r in doc["countries"][scope[:2]]["entries"]
                   if scope in r.get("regions", []) and r["art"] == "school-holiday" and r["von"] == date)
        row.update(values)
    mutations = {
        "nationalised-local-school": lambda d: mutate_row(d, "DK-AARHUS", "2027-02-13", nationwide=True),
        "school-replacement-certificate": lambda d: d["countries"]["GB"]["schoolCoverage"].update({"GB-WLS-CARDIFF": [2027]}),
        "public-replacement-certificate": lambda d: d["countries"]["GB"]["publicCoverage"].update({"GB-WLS-CARDIFF": [2027]}),
        "all-school-alternatives-unioned": lambda d: d["countries"]["GB"].update(allowAllRegions=True),
        "wrong-public-parent": lambda d: d["countries"]["GB"]["publicParentRegions"].update({"GB-WLS-CARDIFF": ["GB-SCT"]}),
        "missing-old-regional-row": lambda d: d["countries"]["GB"]["entries"].pop(1),
        "last-lesson-day-as-holiday": lambda d: mutate_row(d, "DK-AALBORG", "2027-06-25", providerType="School"),
        "summer-return-day-included": lambda d: mutate_row(d, "DK-AALBORG", "2027-06-26", bis="2027-08-11"),
        "wrexham-wrong-source-paragraph": lambda d: mutate_row(d, "GB-WLS-WREXHAM", "2027-12-23", von="2027-12-20"),
        "powys-overwritten-by-cardiff": lambda d: mutate_row(d, "GB-WLS-POWYS", "2026-12-23", von="2026-12-19"),
        "ni-optional-closure-promoted": lambda d: mutate_row(d, "GB-NIR-COMMON", "2027-05-03", bis="2027-05-04"),
        "rogoland-alternative-applied-to-akershus": lambda d: mutate_row(d, "NO-ROGALAND-VGS", "2027-11-10", regions=["NO-ROGALAND-VGS", "NO-AKERSHUS-VGS"]),
        "ics-exclusive-end-not-converted": lambda d: mutate_row(d, "DK-AARHUS", "2027-06-26", bis="2027-08-09"),
    }
    results = []
    for name, mutation in mutations.items():
        changed = copy.deepcopy(catalog)
        mutation(changed)
        try:
            validate(changed)
        except (AssertionError, ValueError, KeyError):
            results.append({"case": name, "rejected": True})
        else:
            raise AssertionError("negative control escaped: " + name)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-dir", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    catalog = load("catalog-shard.json")
    report = {"status": "passed", "mode": "facts-only", "assertions": validate(catalog)}
    report["negativeControls"] = negative_controls(catalog)
    if args.capture_dir:
        report["sourceChecks"] = source_checks(catalog, args.capture_dir)
        report["mode"] = "facts-and-available-captures"
    if args.report:
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
