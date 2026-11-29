#!/usr/bin/env python3
"""Generate the four bounded native calendar constants from one reviewed source.

Refs #860. This tool never downloads data or extrapolates an unpublished year.
Update the source-backed JSON after reviewing the issuing authority, then run
this tool and the source/adapter tests. --check rejects stale native copies.
"""

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "contracts/holiday-official-catalog.json"
EXPECTED_REGIONS = {"US": ["US-FED"], "GB": ["GB-ENG", "GB-WLS", "GB-SCT", "GB-NIR"], "RU": [], "TR": []}


def validated_catalog():
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    assert source["schemaVersion"] == 1 and set(source["countries"]) == set(EXPECTED_REGIONS)
    count = 0
    for country, calendar in source["countries"].items():
        assert calendar["regions"] == EXPECTED_REGIONS[country], country
        assert calendar["publicYears"] and calendar["schoolYears"] == [], country
        assert calendar["publicYears"] == sorted(set(calendar["publicYears"])), country
        assert all(type(year) is int and 1900 <= year <= 2200 for year in calendar["publicYears"])
        assert calendar["sources"] and all(item["url"].startswith(("https://", "http://publication.pravo.gov.ru/"))
                                           and len(item["sha256"]) == 64 for item in calendar["sources"])
        seen = set()
        for row in calendar["entries"]:
            start, end = dt.date.fromisoformat(row["von"]), dt.date.fromisoformat(row["bis"])
            assert row["country"] == country and start <= end
            assert any(start <= dt.date(y, 12, 31) and end >= dt.date(y, 1, 1) for y in calendar["publicYears"])
            assert row["name"].strip() and row["art"] in ("public-holiday", "school-holiday")
            assert row["providerType"] in (("Public",) if row["art"] == "public-holiday"
                                           else ("School", "BackToSchool", "EndOfLessons"))
            assert row["temporalScope"] in ("FullDay", "HalfDay")
            assert isinstance(row["nationwide"], bool) and isinstance(row["comment"], str) and len(row["comment"]) <= 4096
            assert isinstance(row["regions"], list) and set(row["regions"]) <= set(calendar["regions"])
            if country in ("US", "GB"):
                assert not row["nationwide"] and row["regions"]
            else:
                assert row["nationwide"] and not row["regions"]
            identity = json.dumps(row, ensure_ascii=False, sort_keys=True)
            assert identity not in seen, (country, row["von"], row["name"])
            seen.add(identity)
            count += 1
        assert all(any(row["art"] == "public-holiday" and row["von"].startswith(str(year))
                       for row in calendar["entries"]) for year in calendar["publicYears"])
    return source, count


def generated_files(catalog):
    # Keep provenance in every edition; package-time projection has no network dependency.
    data = json.dumps(catalog, ensure_ascii=False, separators=(",", ":"))
    digest = hashlib.sha256(data.encode("utf-8")).hexdigest()
    notice = f"Generated from contracts/holiday-official-catalog.json; SHA-256 {digest}. Do not edit."
    assert '"""' not in data and '#"' not in data
    kotlin_parts = []
    # JVM modified-UTF-8 constants have a 65535-byte limit. Small chunks also
    # make Cyrillic/non-BMP source additions safe without raising that limit.
    for offset in range(0, len(data), 6000):
        part = json.dumps(data[offset:offset + 6000], ensure_ascii=False).replace("$", "\\$")
        kotlin_parts.append('        append(' + part + ')')
    return {
        "magnolie-organizer/bin/magnolie_holiday_catalog_data.py":
            "# " + notice + "\nCATALOG_JSON = " + repr(data) + "\n",
        "magnolie-organizer-windows/OfficialHolidayCatalogData.Generated.cs":
            "// " + notice + "\nnamespace MagnolieOrganizer.Windows;\ninternal static class OfficialHolidayCatalogData\n{\n"
            + '    internal const string Json = """\n' + data + '\n""";\n}\n',
        "Magnolie-Organizer-macOS-Beta/Sources/BetaCore/OfficialHolidayCatalogData.generated.swift":
            "// " + notice + "\nenum OfficialHolidayCatalogData {\n    static let json = #\"\"\"\n"
            + data + '\n"""#\n}\n',
        "Magnolie-Organizer-Android-Tablet-Beta/app/src/main/java/io/gitlab/maik3531/magnolietabletbeta/OfficialHolidayCatalogData.kt":
            "// " + notice + "\npackage io.gitlab.maik3531.magnolietabletbeta\n\ninternal object OfficialHolidayCatalogData {\n"
            + "    val json: String = buildString {\n" + "\n".join(kotlin_parts) + "\n    }\n}\n",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    catalog, rows = validated_catalog()
    stale = []
    for relative, content in generated_files(catalog).items():
        path = ROOT / relative
        if args.check:
            if not path.is_file() or path.read_text(encoding="utf-8") != content:
                stale.append(relative)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
    if stale:
        raise SystemExit("Stale calendar constants: " + ", ".join(stale))
    print(json.dumps({"ok": True, "countries": len(catalog["countries"]), "entries": rows,
                      "generatedFiles": 4, "checkOnly": args.check}))


if __name__ == "__main__":
    main()
