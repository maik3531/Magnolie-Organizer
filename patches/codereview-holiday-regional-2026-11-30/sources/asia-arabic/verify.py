#!/usr/bin/env python3
"""Independent boundary, scope, baseline-preservation and source-binding checks."""
import argparse
import copy
import hashlib
import json
import re
import unicodedata
from collections import Counter
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE_SHA = "c34a78429f1fdd8747b5752642831d9921be05dc8f88f86ab52aef5c5e9464b2"
# Independently transcribed review matrix. Do not generate it from reviewed_facts
# or the builder: it catches a plausible-looking but wrong school/date pairing.
EXPECTED = """
CN CN-BJ-COMPULSORY 2027-01-18 2027-02-21 35
CN CN-BJ-COMPULSORY 2027-07-06 2027-08-31 57
CN CN-BJ-UPPER 2027-01-25 2027-02-21 28
CN CN-BJ-UPPER 2027-07-13 2027-08-31 50
CN CN-SH-SCHOOLS 2027-01-23 2027-02-21 30
CN CN-SH-SCHOOLS 2027-07-01 2027-08-31 62
IN IN-KVS-CHENNAI 2026-05-03 2026-06-20 49
IN IN-KVS-CHENNAI 2026-10-15 2026-10-24 10
IN IN-KVS-CHENNAI 2026-12-23 2027-01-02 11
IN IN-KVS-ERNAKULAM 2026-04-09 2026-05-28 50
IN IN-KVS-ERNAKULAM 2026-10-15 2026-10-24 10
IN IN-KVS-ERNAKULAM 2026-12-23 2027-01-01 10
JP JP-YOKOHAMA-COMPULSORY 2026-04-01 2026-04-06 6
JP JP-YOKOHAMA-COMPULSORY 2026-07-21 2026-08-26 37
JP JP-YOKOHAMA-COMPULSORY 2026-12-26 2027-01-06 12
JP JP-YOKOHAMA-COMPULSORY 2027-03-26 2027-03-31 6
JP JP-YOKOHAMA-COMPULSORY 2027-04-01 2027-04-06 6
JP JP-YOKOHAMA-COMPULSORY 2027-07-21 2027-08-31 42
JP JP-YOKOHAMA-COMPULSORY 2027-12-26 2028-01-06 12
JP JP-YOKOHAMA-COMPULSORY 2028-03-26 2028-03-31 6
AE AE-MOE 2027-10-11 2027-10-17 7
AE AE-MOE 2027-12-13 2028-01-02 21
AE AE-MOE 2028-03-27 2028-04-02 7
AE AE-MOE 2028-10-16 2028-10-22 7
AE AE-MOE 2028-12-11 2029-01-01 22
AE AE-MOE 2029-03-29 2029-04-01 4
EG EG-MOE-SCHOOLS 2027-01-23 2027-02-04 13
KW KW-MOE-SCHOOLS 2027-01-24 2027-02-04 12
SY SY-MOE-SCHOOLS 2027-01-13 2027-01-21 9
JO JO-MOE-SCHOOLS 2027-01-05 2027-01-23 19
SD SD-GZ-SCHOOLS 2027-02-07 2027-02-13 7
"""
EXPECTED_ROWS = {tuple(line.split()[:4]): int(line.split()[4]) for line in EXPECTED.splitlines() if line.strip()}
LOCAL = {"CN": "ZH", "IN": "HI", "JP": "JA", "AE": "AR", "EG": "AR", "KW": "AR", "SY": "AR", "JO": "AR", "SD": "AR"}
SOURCES_BY_SCOPE = {
    "CN-BJ-COMPULSORY": {"cn-beijing-2026-27"}, "CN-BJ-UPPER": {"cn-beijing-2026-27"},
    "CN-SH-SCHOOLS": {"cn-shanghai-2026-27"}, "IN-KVS-CHENNAI": {"in-kvs-chennai-2026-27"},
    "IN-KVS-ERNAKULAM": {"in-kvs-ernakulam-2026-27"}, "JP-YOKOHAMA-COMPULSORY": {"jp-yokohama-rule"},
    "AE-MOE": {"ae-moe-2026-29"}, "EG-MOE-SCHOOLS": {"eg-scu-calendar-correct"},
    "KW-MOE-SCHOOLS": {"kw-moe-calendar"}, "SY-MOE-SCHOOLS": {"sy-sana-midyear"},
    "JO-MOE-SCHOOLS": {"jo-petra-bands-calendar"},
    "SD-GZ-SCHOOLS": {"sd-gezira-calendar-page", "sd-gezira-calendar-image"},
}


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def check(base, shard):
    assert shard["schemaVersion"] == 2
    assert set(shard["countries"]) == set(LOCAL), "unexpected or missing country"
    seen = set()
    for country, profile in shard["countries"].items():
        old = base["countries"][country]
        for field in ("publicYears", "publicCoverage", "schoolCoverage", "allowAllRegions", "workingDays", "workingDaySources"):
            assert profile.get(field) == old.get(field), f"changed existing coverage/workday field: {country}/{field}"
        count = len(old["entries"])
        assert profile["entries"][:count] == old["entries"], f"changed existing entries: {country}"
        assert profile["sources"][:len(old["sources"])] == old["sources"], f"changed existing source metadata: {country}"
        new_regions = set(profile["regions"]) - set(old["regions"])
        expected_new_regions = {key[1] for key in EXPECTED_ROWS if key[0] == country} - set(old["regions"])
        assert new_regions == expected_new_regions and profile["regions"][:len(old["regions"])] == old["regions"], "unreviewed or removed scope"
        expected_parents = {**old.get("publicParentRegions", {}), **{scope: [] for scope in expected_new_regions}}
        assert profile.get("publicParentRegions", {}) == expected_parents, "public parent map changed outside explicit additions"
        assert len(profile["regions"]) == len(set(profile["regions"])), "duplicate region"
        for scope in new_regions:
            assert profile.get("publicParentRegions", {}).get(scope) == [], f"unauthorised parent: {scope}"
            assert {"en", "de", LOCAL[country].lower()} <= set(profile["regionNames"][scope]), f"scope translations: {scope}"
        for row in profile["entries"][count:]:
            assert row["country"] == country
            assert (row["art"], row["providerType"], row["temporalScope"], row["nationwide"]) == ("school-holiday", "School", "FullDay", False), "holiday semantics widened"
            assert len(row["regions"]) == 1 and row["regions"][0] in profile["regions"], "school scope missing or widened"
            scope = row["regions"][0]
            key = country, scope, row["von"], row["bis"]
            assert key in EXPECTED_ROWS and key not in seen, f"unreviewed/duplicate boundary or scope: {key}"
            seen.add(key)
            assert (date.fromisoformat(row["bis"]) - date.fromisoformat(row["von"])).days + 1 == EXPECTED_ROWS[key], f"wrong inclusive duration: {key}"
            assert {"EN", "DE", LOCAL[country]} <= set(row["names"]), "event-name translations missing"
            assert {"EN", "DE", LOCAL[country]} <= set(row["comments"]), "scope caveat translations missing"
            expected_sources = SOURCES_BY_SCOPE[scope].copy()
            if scope == "JP-YOKOHAMA-COMPULSORY" and row["von"] == "2027-07-21":
                expected_sources.add("jp-yokohama-amendment")
            assert set(row["sourceIds"]) == expected_sources, "wrong source/date binding"
            assert row["sourceLocator"] and row["dateBasis"]
            if scope == "JP-YOKOHAMA-COMPULSORY":
                assert "Article 3" in row["sourceLocator"] and "attached junior high schools" in row["comments"]["EN"].lower(), "Yokohama statutory school exception missing"
        expected_years = set(old["schoolYears"])
        for row in profile["entries"][count:]:
            expected_years.update(range(int(row["von"][:4]), int(row["bis"][:4]) + 1))
        assert profile["schoolYears"] == sorted(expected_years), "school-years metadata mismatch"
    assert seen == set(EXPECTED_ROWS), "reviewed row missing"


def mutate_and_reject(base, original):
    def first(shard, country, scope=None):
        new = shard["countries"][country]["entries"][len(base["countries"][country]["entries"]):]
        return next(row for row in new if scope is None or row["regions"] == [scope])
    mutations = [
        ("Beijing upper-stage winter incorrectly copied from compulsory stage", lambda s: first(s, "CN", "CN-BJ-UPPER").update(von="2027-01-18")),
        ("KVS school scope changed into Delhi office scope", lambda s: first(s, "IN").update(regions=["IN-CG-DL"])),
        ("Yokohama 2027 amendment incorrectly applied to 2026", lambda s: next(r for r in s["countries"]["JP"]["entries"] if r["von"] == "2026-07-21").update(bis="2026-08-31")),
        ("School break promoted to Public", lambda s: first(s, "KW").update(providerType="Public")),
        ("School break broadened nationwide", lambda s: first(s, "EG").update(nationwide=True, regions=[])),
        ("Employment parent incorrectly inherited", lambda s: s["countries"]["IN"]["publicParentRegions"].update({"IN-KVS-CHENNAI": ["IN-CG-DL"]})),
        ("Partial school evidence granted full-year completeness", lambda s: s["countries"]["JO"]["schoolCoverage"].update({"JO-MOE-SCHOOLS": [2027]})),
        ("Existing Public entry modified", lambda s: s["countries"]["CN"]["entries"][0].update(bis="2026-01-04")),
        ("Existing AE detailed weekday range overwritten by headline weekend range", lambda s: next(r for r in s["countries"]["AE"]["entries"] if r["von"] == "2026-10-12" and r["providerType"] == "School").update(bis="2026-10-18")),
        ("Unpublished additional country added", lambda s: s["countries"].update({"QA": copy.deepcopy(base["countries"]["QA"])})),
    ]
    rejected = []
    for title, mutate in mutations:
        bad = copy.deepcopy(original)
        mutate(bad)
        try:
            check(base, bad)
        except AssertionError:
            rejected.append(title)
        else:
            raise AssertionError("Mutation escaped detection: " + title)
    return rejected


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip = True

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = False

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def raw_checks(root, sources):
    verified = []
    texts = {}
    for source in sources:
        data = (root / source["rawFile"]).read_bytes()
        assert len(data) == source["bytes"], "original response size mismatch"
        assert hashlib.sha256(data).hexdigest() == source["sha256"], "original response digest mismatch"
        if not source["contentType"].startswith("image/"):
            parser = Text()
            parser.feed(data.decode("utf-8"))
            texts[source["id"]] = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", " ".join(parser.parts)))
        verified.append(source["id"])
    # These short factual anchors bind the independent matrix to each capture;
    # the review report separately explains all scope and boundary decisions.
    anchors = {
        "cn-beijing-2026-27": ["2027年1月18日", "2027年1月25日", "2027年7月6日", "2027年7月13日"],
        "cn-shanghai-2026-27": ["寒假从2027年1月23日开始", "暑假从2027年7月1日开始"],
        "in-kvs-chennai-2026-27": ["03.05.2026", "20.06.2026", "02.01.2027"],
        "in-kvs-ernakulam-2026-27": ["09.04.2026", "28.05.2026", "01.01.2027"],
        "jp-yokohama-rule": ["7月21日から8月26日まで", "12月26日から翌年1月6日まで"],
        "jp-yokohama-amendment": ["令和9年度", "7月21日から8月31日まで"],
        "ae-moe-2026-29": ["11 October to 17 October 2027", "13 December 2027 to 2 January 2028", "11 December 2028 to 1 January 2029"],
        "eg-scu-calendar-correct": ["٢٣ يناير ٢٠٢٧", "٤ فبراير ٢٠٢٧"],
        "kw-moe-calendar": ["24/01/2027", "04/02/2027", "إجازة منتصف العام"],
        "sy-sana-midyear": ["13-1-2027", "21-1-2027"],
        "jo-petra-bands-calendar": ["5 كانون الثاني", "23 كانون الثاني 2027"],
    }
    for source_id, phrases in anchors.items():
        # Japanese legislation interleaves tags and adds spaces around numerals.
        compact = texts[source_id].replace(" ", "")
        for phrase in phrases:
            assert phrase.replace(" ", "") in compact, f"source fact anchor missing: {source_id}/{phrase}"
    # Original image was independently read visually, not silently OCR-inferred.
    # Bind it to the issuing ministry's page and to its recorded original bytes.
    assert b"1000028505-1.jpg" in (root / "sd-gezira-calendar-page.html").read_bytes()
    return verified, sum(map(len, anchors.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-catalog", required=True, type=Path)
    parser.add_argument("--private-source-root", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    baseline_bytes = args.base_catalog.read_bytes()
    assert hashlib.sha256(baseline_bytes).hexdigest() == BASE_SHA, "baseline SHA-256 mismatch"
    base = json.loads(baseline_bytes)
    shard = read(HERE / "asia-arabic-country-shard.json")
    check(base, shard)
    rejected = mutate_and_reject(base, shard)
    facts = read(HERE / "reviewed_facts.json")
    source_list = read(HERE / "sources.json")["sources"]
    assert len(source_list) == 13
    registry = {s["id"]: s for s in source_list}
    for country, profile in shard["countries"].items():
        added_sources = profile["sources"][len(base["countries"][country]["sources"]):]
        assert all(source == registry[source["id"]] for source in added_sources), "shard source metadata differs from verified source registry"
    for source in source_list:
        assert source["rawFileIncluded"] is False
        assert re.fullmatch(r"[a-f0-9]{64}", source["sha256"])
        assert source["bytes"] > 0 and source["url"].startswith("https://")
    assert not any(p.suffix.lower() in {".html", ".pdf", ".png", ".jpg", ".zip"} for p in HERE.iterdir()), "foreign raw source or screenshot entered public bundle"
    additions = read(HERE / "additions.json")
    for country, addition in additions["countries"].items():
        assert addition["entries"] == shard["countries"][country]["entries"][len(base["countries"][country]["entries"]):]
    if args.private_source_root:
        raw_verified, anchors = raw_checks(args.private_source_root, source_list)
    else:
        raw_verified, anchors = [], 0
    report = {
        "status": "passed", "reviewedOn": "2026-11-30", "baseCatalogSha256": BASE_SHA,
        "mode": "private-original-response-verification" if args.private_source_root else "public-normalized-facts-only",
        "countries": dict(sorted(Counter(key[0] for key in EXPECTED_ROWS).items())),
        "newSchoolPeriods": len(EXPECTED_ROWS), "newRegions": 11, "scopeCount": len(SOURCES_BY_SCOPE),
        "independentBoundaryAndDurationCases": len(EXPECTED_ROWS), "mutationCasesRejected": len(rejected),
        "mutationCases": rejected, "existingEntriesAndCoverageUnchanged": True,
        "rawSourcesVerified": raw_verified, "rawSourceFactAnchorsVerified": anchors,
        "rawSourceChecksSkipped": [] if args.private_source_root else [s["id"] for s in source_list],
        "visualReviewRecordedForSources": ["sd-gezira-calendar-image"],
        "runtimeSourceHashWarning": "HTML may include dynamic tokens; a fresh response can legitimately have a different digest and requires a new review. These digests identify the reviewed response bytes.",
        "productIntegrationTestsRun": False,
    }
    if args.output:
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
