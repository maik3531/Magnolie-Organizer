#!/usr/bin/env python3
"""Independent factual review of the Nordic shard; Python standard library only.

Does not import the Nordic generator.  Expectations come from separately
reviewed primary-source facts.  Full mode checks original byte hashes, parses
the Vejle HTML table and Oslo HTML list again, and checks source assertions.
--without-captures explicitly omits original-source verification. The default
requires actual local originals, supplied separately with --captures-root.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, timedelta
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
DEFAULT_SOURCE_ROOT = HERE
MONTHS = dict(zip(
    "januar februar marts april maj juni juli august september oktober november december".split(),
    range(1, 13),
))
MONTHS.update({"mars": 3, "mai": 5, "desember": 12})

# Dates transcribed independently from the two central-bank date tables and
# the statutory lists; Sunday holidays remain actual dates, not substitutes.
PUBLIC_EXPECTED = {
    2026: {
        "New Year’s Day": "01-01", "Maundy Thursday": "04-02",
        "Good Friday": "04-03", "Easter Sunday": "04-05",
        "Easter Monday": "04-06", "Ascension Day": "05-14",
        "Whit Sunday": "05-24", "Whit Monday": "05-25",
        "Christmas Day": "12-25", "Second day of Christmas": "12-26",
    },
    2027: {
        "New Year’s Day": "01-01", "Maundy Thursday": "03-25",
        "Good Friday": "03-26", "Easter Sunday": "03-28",
        "Easter Monday": "03-29", "Ascension Day": "05-06",
        "Whit Sunday": "05-16", "Whit Monday": "05-17",
        "Christmas Day": "12-25", "Second day of Christmas": "12-26",
    },
}
VEJLE_EXPECTED = {
    ("2026-06-27", "2026-08-10"), ("2026-10-10", "2026-10-18"),
    ("2026-12-19", "2027-01-03"), ("2027-02-13", "2027-02-21"),
    ("2027-03-20", "2027-03-29"), ("2027-05-06", "2027-05-09"),
    ("2027-05-15", "2027-05-17"), ("2027-06-26", "2027-08-09"),
    ("2027-10-16", "2027-10-24"), ("2027-12-18", "2028-01-02"),
    ("2028-02-12", "2028-02-20"), ("2028-04-08", "2028-04-17"),
    ("2028-05-25", "2028-05-28"), ("2028-06-03", "2028-06-05"),
}
OSLO_COMMON = {
    ("2026-09-28", "2026-10-02"), ("2026-12-21", "2027-01-01"),
    ("2027-02-22", "2027-02-26"), ("2027-03-22", "2027-03-30"),
    ("2027-05-06", "2027-05-07"), ("2027-05-17", "2027-05-17"),
    ("2027-06-19", "2027-08-15"), ("2027-10-04", "2027-10-08"),
    ("2027-12-20", "2028-01-03"), ("2028-02-21", "2028-02-25"),
    ("2028-04-10", "2028-04-18"), ("2028-05-01", "2028-05-01"),
    ("2028-05-17", "2028-05-17"), ("2028-05-25", "2028-05-26"),
    ("2028-06-05", "2028-06-05"), ("2028-06-23", "2028-08-20"),
}
OSLO_MARKERS = {
    ("2026-08-17", "BackToSchool"), ("2027-06-18", "EndOfLessons"),
    ("2027-08-16", "BackToSchool"), ("2028-06-22", "EndOfLessons"),
    ("2028-08-21", "BackToSchool"),
}


def normal(text):
    return re.sub(r"\s+", " ", text).strip()


class SourceHTML(HTMLParser):
    """Extract visible text, actual table cells and list items, excluding JS."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.text = []
        self.row = None
        self.cell = None
        self.rows = []
        self.list_stack = []
        self.items = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.skip += 1
        if self.skip:
            return
        if tag == "tr":
            self.row = []
        if tag in ("td", "th") and self.row is not None:
            self.cell = []
        if tag == "li":
            self.list_stack.append([])
        if tag in ("p", "br", "li", "h1", "h2", "h3", "td", "th"):
            self.text.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(normal("".join(self.cell)))
            self.cell = None
        if tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None
        if tag == "li" and self.list_stack:
            self.items.append(normal("".join(self.list_stack.pop())))
        self.text.append(" ")

    def handle_data(self, value):
        if self.skip:
            return
        self.text.append(value)
        if self.cell is not None:
            self.cell.append(value)
        for item in self.list_stack:
            item.append(value)

    @property
    def visible(self):
        return normal("".join(self.text))


def parse_html(path):
    parser = SourceHTML()
    parser.feed(path.read_text(encoding="utf-8", errors="replace"))
    return parser


def date_from_parts(day, month, year):
    return date(int(year), MONTHS[month.lower()], int(day)).isoformat()


def vejle_interval(text):
    m = re.fullmatch(
        r"(\d{1,2})\. (\w+)(?: (20\d\d))?\s*[-–]\s*"
        r"(\d{1,2})\. (\w+) (20\d\d)", text,
    )
    if not m:
        return None
    d1, m1, y1, d2, m2, y2 = m.groups()
    return date_from_parts(d1, m1, y1 or y2), date_from_parts(d2, m2, y2)


def pairs(entries):
    return {(row["von"], row["bis"]) for row in entries}


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE_ROOT)
    ap.add_argument("--catalog", type=Path)
    ap.add_argument("--captures-root", type=Path, help="Local directory containing original raw/ files; defaults to --source-root")
    ap.add_argument("--without-captures", "--without-raw", dest="without_raw", action="store_true", help="Facts only; explicitly skip original byte/content verification")
    ap.add_argument("--report", type=Path)
    args = ap.parse_args()
    root = args.source_root.resolve()
    captures_root = (args.captures_root or root).resolve()
    catalog_path = args.catalog or root / "catalog-shard.json"
    catalog_bytes = catalog_path.read_bytes()
    catalog = json.loads(catalog_bytes)
    manifest_bytes = (root / "source-manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    countries = catalog["countries"]
    result = {
        "reviewDate": "2026-11-29", "reviewer": "independent-canada-oceania-agent",
        "catalogSha256": hashlib.sha256(catalog_bytes).hexdigest(),
        "sourceManifestSha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "checkerSha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "sourceByteVerification": "not run (--without-captures)" if args.without_raw else "verified",
        "method": "Independent primary-source read; no import of Nordic build.py; negative scope and date assertions; direct HTML-table/list reparse in full mode.",
        "groups": [], "sources": [
            {k: s[k] for k in ("id", "url", "sha256", "bytes", "fetchedAt")}
            for s in manifest
        ],
        "integrationRequirements": [
            "ProviderType Bank is informational and must not deduct a full statutory holiday.",
            "BackToSchool and EndOfLessons are markers and must not become vacation days.",
            "Two Norwegian Public labels on 2027-05-17 represent one calendar date, with no substitute on May 18.",
            "School periods apply only to DK-VEJLE or the selected NO-OSLO-GR / NO-OSLO-VGS scope; schoolCoverage remains empty.",
            "Public replacement authority belongs only to the national empty scope. School-region selections cannot certify local public additions and must preserve imported regional public dates.",
            "Denmark excludes Greenland/Faroe Islands; Norway ordinary Sundays remain in the user's work schedule."
        ],
    }

    def group(name, fn, skipped=False):
        if skipped:
            result["groups"].append({"name": name, "status": "skipped"})
            print(f"SKIP {name}: source-byte verification not run (--without-captures)")
            return
        try:
            detail = fn()
            result["groups"].append({"name": name, "status": "pass", "detail": detail})
            print(f"PASS {name}: {detail}")
        except (AssertionError, OSError, KeyError, ValueError) as exc:
            result["groups"].append({"name": name, "status": "fail", "detail": str(exc)})
            print(f"FAIL {name}: {exc}")

    def originals():
        check(len(manifest) == 8, "Expected eight reviewed primary sources")
        for source in manifest:
            payload = (captures_root / source["rawFile"]).read_bytes()
            check(len(payload) == source["bytes"], f"Source size changed: {source['id']}")
            check(hashlib.sha256(payload).hexdigest() == source["sha256"], f"Source hash changed: {source['id']}")
            if source["captureFormat"] == "pdf":
                check(payload.startswith(b"%PDF"), f"Not a PDF: {source['id']}")
            else:
                visible = parse_html(captures_root / source["rawFile"]).visible
                check(len(visible) > 500, f"Source body is too short: {source['id']}")
                check(not re.match(r"^(Access denied|Just a moment|Verifying your browser|Radware)", visible, re.I), f"Blocked source: {source['id']}")
        return "All eight original byte hashes and sizes match; expected HTML/PDF bodies are present."

    def basic_scope():
        check(set(countries) == {"DK", "NO"}, "Wrong country set")
        allowed_sources = {s["id"] for s in manifest}
        total = 0
        for cc, profile in countries.items():
            check(profile["allowAllRegions"] is False, f"Ambiguous scope union enabled: {cc}")
            check(not profile["schoolCoverage"], f"False whole-year school completeness: {cc}")
            check(profile["publicYears"] == [2026, 2027], f"Unreviewed public years: {cc}")
            check(profile["schoolYears"] == [2026, 2027, 2028], f"School availability mismatch: {cc}")
            scopes = set(profile["regions"])
            check(profile["publicCoverage"] == {"": [2026, 2027]}, f"National public completeness must not grant replacement authority to school scopes: {cc}")
            check(profile.get("nationalOnly") is False, f"Broad national-only UI flag must not hide the more precise source/school-scope notices: {cc}")
            for row in profile["entries"]:
                total += 1
                check(row["country"] == cc, "Foreign-country row")
                check(date.fromisoformat(row["von"]) <= date.fromisoformat(row["bis"]), "Reversed interval")
                check(set(row["sourceIds"]) <= allowed_sources, "Unknown source reference")
                check(set(row["regions"]) <= scopes, "Foreign regional scope")
                if row["providerType"] in ("School", "BackToSchool", "EndOfLessons"):
                    check(row["nationwide"] is False and bool(row["regions"]), "Local school event promoted nationally")
                else:
                    check(row["nationwide"] is True and row["regions"] == [], "Unexpected public/bank scope")
        return f"{total} rows checked; no foreign or national school promotion; no school completeness asserted; public replacement authority is national only and absent from all three school scopes."

    def public_dates():
        for cc, profile in countries.items():
            all_public = [x for x in profile["entries"] if x["providerType"] == "Public"]
            for year, general in PUBLIC_EXPECTED.items():
                expected = {(f"{year}-{md}", name) for name, md in general.items()}
                if cc == "NO":
                    expected |= {(f"{year}-05-01", "Labour Day"), (f"{year}-05-17", "Constitution Day")}
                actual = [r for r in all_public if r["von"].startswith(str(year))]
                actual_pairs = {(r["von"], r["name"]) for r in actual}
                check(actual_pairs == expected, f"Statutory dates or labels differ: {cc} {year}; {sorted(actual_pairs ^ expected)}")
                check(len(actual) == len(expected), f"Duplicate statutory row: {cc} {year}")
                check(all(r["von"] == r["bis"] and r["temporalScope"] == "FullDay" for r in actual), "Statutory span changed")
            check(all(r["von"][:4] in ("2026", "2027") for r in all_public), "Unpublished additional public year")
        dk = countries["DK"]["entries"]
        check(not any(r["providerType"] == "Public" and r["von"] in {"2026-05-01", "2027-04-23", "2026-06-05", "2027-06-05", "2026-12-24", "2027-12-24"} for r in dk), "Abolished Prayer Day or bank day made statutory")
        return "DK: ten named statutory dates per year. NO: twelve names per year; correct actual dates and no invented substitutes."

    def bank_separation():
        for cc, expected in {
            "DK": {"2026-05-15", "2026-06-05", "2026-12-24", "2026-12-31", "2027-05-07", "2027-06-05", "2027-12-24", "2027-12-31"},
            "NO": {"2026-12-24", "2027-12-24"},
        }.items():
            banks = [r for r in countries[cc]["entries"] if r["providerType"] == "Bank"]
            check({r["von"] for r in banks} == expected and len(banks) == len(expected), f"Wrong informational bank dates: {cc}")
            check(all(r["von"] == r["bis"] and "not" in r["comment"].lower() for r in banks), f"Missing bank distinction: {cc}")
        return "Ten bank-only rows retain ProviderType Bank; they do not appear in the statutory set."

    def norway_collision():
        public = [r for r in countries["NO"]["entries"] if r["providerType"] == "Public" and r["von"].startswith("2027")]
        collision = [r for r in public if r["von"] == "2027-05-17"]
        check({r["name"] for r in collision} == {"Constitution Day", "Whit Monday"} and len(collision) == 2, "May 17 labels lost or duplicated incorrectly")
        check(len({r["von"] for r in public}) == 11 and len(public) == 12, "2027 Norwegian name/date count differs")
        check(not any(r["von"] == "2027-05-18" for r in public), "Invented substitute after coinciding holidays")
        check(date(2027, 5, 17).weekday() == 0, "Coincidence must be Monday")
        return "Two public names, one unique 2027-05-17; eleven distinct public dates in 2027; May 18 remains ordinary."

    def vejle_dates():
        rows = [r for r in countries["DK"]["entries"] if r["providerType"] == "School"]
        check(pairs(rows) == VEJLE_EXPECTED and len(rows) == len(VEJLE_EXPECTED), "Vejle inclusive vacation boundaries differ")
        check(all(r["regions"] == ["DK-VEJLE"] for r in rows), "Vejle vacations leak into another scope")
        check(not any(r["von"] == "2028-06-24" for r in rows), "Unpublished August 2028 end invented")
        check(not any(r["von"] in {"2027-06-21", "2028-06-19"} for r in rows), "Grade-nine endpoint promoted to general vacation")
        return "Fourteen inclusive Vejle intervals match; unpublished 2028 summer endpoint and grade-nine-only markers are excluded."

    def oslo_dates():
        rows = [r for r in countries["NO"]["entries"] if r["providerType"] == "School"]
        for scope in ("NO-OSLO-GR", "NO-OSLO-VGS"):
            selected = [r for r in rows if scope in r["regions"]]
            expected = OSLO_COMMON | ({("2027-09-13", "2027-09-13")} if scope.endswith("-GR") else set())
            check(pairs(selected) == expected and len(selected) == len(expected), f"Oslo school boundaries differ: {scope}")
        election = [r for r in rows if r["von"] == "2027-09-13"]
        check(len(election) == 1 and election[0]["regions"] == ["NO-OSLO-GR"], "Election day incorrectly closes VGS")
        notice = countries["NO"]["scopeNoticeMaps"]["NO-OSLO-VGS"]["en"]
        check("normal school day" in notice and "imported locally" in notice, "VGS locally chosen alternative is not disclosed")
        for r in rows:
            if "derivation" in r:
                d = r["derivation"]
                check(date.fromisoformat(r["von"]) == date.fromisoformat(d["lastSchoolDay"]) + timedelta(days=1), "Summer includes last school day")
                check(date.fromisoformat(r["bis"]) == date.fromisoformat(d["firstSchoolDay"]) - timedelta(days=1), "Summer includes first school day")
        return "GR has seventeen intervals; VGS sixteen. Election closure applies only to GR; both derived summers exclude actual school days."

    def marker_safety():
        rows = [r for r in countries["NO"]["entries"] if r["providerType"] in ("BackToSchool", "EndOfLessons")]
        check({(r["von"], r["providerType"]) for r in rows} == OSLO_MARKERS and len(rows) == 5, "Wrong Oslo school markers")
        check(all(r["von"] == r["bis"] and "not a school vacation day" in r["comment"] for r in rows), "School marker not distinguished from vacation")
        return "Five start/end markers remain separate provider types; not converted into School intervals."

    def primary_html_crosscheck():
        vejle = parse_html(captures_root / "raw/dk-vejle-school.html")
        source_intervals = {span for row in vejle.rows for cell in row if (span := vejle_interval(cell))}
        check(source_intervals == VEJLE_EXPECTED, f"Actual Vejle HTML table differs: {sorted(source_intervals ^ VEJLE_EXPECTED)}")
        check(vejle.visible.count("De nævnte dage inklusive.") >= 2, "Vejle inclusivity not present in primary source")
        oslo = parse_html(captures_root / "raw/no-oslo-school.html")
        check("Alle grunnskoler har fri. Alle videregående skoler har ordinær skoledag." in oslo.visible, "Oslo election scope exception missing in primary source")
        check("velger selv en annen fridag" in oslo.visible, "VGS alternative date must remain local")
        for anchor in (
            "mandag 13. september 2027", "fredag 18. juni 2027", "mandag 16. august 2027",
            "torsdag 22. juni 2028", "mandag 21. august 2028",
        ):
            check(anchor in oslo.visible, f"Oslo source boundary missing: {anchor}")
        no_bank = parse_html(captures_root / "raw/no-bank.html").visible
        check("17. mai: Grunnlovsdagen og 2. pinsedag" in no_bank, "Central-bank source does not confirm the Norwegian coincidence")
        no_law = parse_html(captures_root / "raw/no-law.html").visible
        for fragment in ("Følgende dager er helligdag", "nyttårsdag (1. januar)", "første juledag (25. desember)", "annen juledag (26. desember)"):
            check(fragment in no_law, f"Norwegian statutory anchor absent: {fragment}")
        may_law = parse_html(captures_root / "raw/no-may-law.html").visible
        check("1. og 17. mai er høgtidsdager" in may_law, "Norway May holidays not grounded in their separate law")
        dk_bank = parse_html(captures_root / "raw/dk-bank.html").visible
        check("In addition to weekends and public holidays" in dk_bank, "Danish bank source scope statement missing")
        for fragment in ("May 15th: Bank closed", "May 7th: Bank closed", "June 5th: Constitution day", "December 31st: Bank closed"):
            check(fragment in dk_bank, f"Danish bank-only source date absent: {fragment}")
        return "Vejle actual HTML table re-parsed exactly; Oslo scope/endpoints, Norwegian coincidence and statutory anchors, and Danish bank distinction confirmed from original HTML."

    group("original-source-bytes", originals, args.without_raw)
    group("schema-and-geographic-boundaries", basic_scope)
    group("independent-statutory-date-set", public_dates)
    group("bank-days-not-statutory", bank_separation)
    group("norway-two-labels-one-may17-date", norway_collision)
    group("vejle-inclusive-school-boundaries", vejle_dates)
    group("oslo-gr-vgs-election-and-summer", oslo_dates)
    group("school-markers-not-vacations", marker_safety)
    group("original-html-table-and-legal-anchors", primary_html_crosscheck, args.without_raw)
    result["success"] = all(g["status"] != "fail" for g in result["groups"])
    result["groupCounts"] = dict(Counter(g["status"] for g in result["groups"]))
    if args.without_raw:
        print("source-byte verification not run (--without-captures)")
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"RESULT: {'PASS' if result['success'] else 'FAIL'} {result['groupCounts']}")
    return 0 if result["success"] else 1


if __name__ == "__main__":
    sys.exit(main())
