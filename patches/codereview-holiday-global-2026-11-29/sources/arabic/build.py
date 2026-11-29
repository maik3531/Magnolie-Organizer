#!/usr/bin/env python3
"""Build the reviewed Arabic-country calendar shard offline, using stdlib only.

Input contains human-reviewed facts from primary sources, not scraped forecasts.
Annual rules are limited to explicit fixed Gregorian dates or documented computus.
No lunar calendar conversion is performed. Positive entries never imply coverage.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def build() -> dict:
    facts = json.loads((ROOT / "reviewed_facts.json").read_text())
    sources = {s["id"]: s for s in json.loads((ROOT / "sources.json").read_text())}
    countries = {}
    for country, fact in sorted(facts["countries"].items()):
        rows = []
        ids = set(fact.get("supportingSources", []))
        expanded = list(fact.get("dated", []))
        for monthday, en, ar, source in fact.get("fixed", []):
            for year in fact.get("fixedYears", facts["years"]):
                expanded.append({"from": f"{year}-{monthday}", "en": en, "ar": ar,
                                 "source": source, "type": fact.get("fixedType", "Public"),
                                 "basis": "Annual fixed Gregorian date in the cited primary source; not a complete annual holiday list"})
        for item in expanded:
            source_ids = [item["source"], *item.get("supportingSources", [])]
            for source_id in source_ids:
                if source_id not in sources:
                    raise ValueError(f"unknown source: {source_id}")
            ids.update(source_ids)
            provider_type = item.get("type", "Public")
            scope = item.get("regions", fact.get("defaultRegions", []))
            comment_en = fact["noticeMaps"]["en"]
            comment_ar = fact["noticeMaps"]["ar"]
            if "note" in item:
                comment_en += " " + item["note"]["en"]
                comment_ar += " " + item["note"]["ar"]
            row = {
                "country": country, "von": item["from"], "bis": item.get("to", item["from"]),
                "name": item["en"], "names": {"EN": item["en"], "AR": item["ar"]},
                "art": "school-holiday" if provider_type == "School" else "public-holiday",
                "providerType": provider_type, "temporalScope": "FullDay",
                "comment": comment_en, "comments": {"EN": comment_en, "AR": comment_ar},
                "nationwide": not scope, "regions": scope,
                "sourceIds": source_ids,
                "dateBasis": item.get("basis", "Dates explicitly published in the cited official source"),
            }
            if "locator" in item:
                row["sourceLocator"] = item["locator"]
            if "originalDate" in item:
                row["originalDate"] = item["originalDate"]
            rows.append(row)
        rows.sort(key=lambda r: (r["von"], r["bis"], r["providerType"], r["name"], r["regions"]))
        def years_for(kind: str) -> list[int]:
            return sorted({year for row in rows if row["art"] == kind
                           for year in range(int(row["von"][:4]), int(row["bis"][:4]) + 1)})
        public_rows = [r for r in rows if r["providerType"] == "Public"]
        countries[country] = {
            "regions": list(fact.get("regions", {})),
            "regionNames": fact.get("regions", {}),
            "allowAllRegions": False,
            "publicYears": years_for("public-holiday"),
            "schoolYears": years_for("school-holiday"),
            "publicCoverage": {}, "schoolCoverage": {},
            "coverageStatus": "partial" if public_rows else "informational",
            "noticeMaps": fact["noticeMaps"],
            "sources": [sources[source_id] for source_id in sorted(ids)],
            "entries": rows,
        }
    return {"schemaVersion": 2, "reviewedOn": facts["reviewedOn"], "countries": countries}


def verify_raw(shard: dict, raw_dir: Path | None = None) -> dict:
    """Check original local captures, or explicitly report unavailable evidence.

    A public review package intentionally excludes copyrighted source files. A
    reproducible facts build is possible there, but is NOT a source-byte audit.
    Existing captures with an incorrect checksum always cause an error.
    """
    raw_dir = raw_dir if raw_dir is not None else ROOT / "raw"
    sources = {s["id"]: s for p in shard["countries"].values() for s in p["sources"]}
    results = []
    for sid, source in sorted(sources.items()):
        raw = raw_dir / source["rawFile"]
        if not raw.exists():
            status = "not-rechecked-raw-bytes-unavailable"
        elif hashlib.sha256(raw.read_bytes()).hexdigest() == source["sha256"]:
            status = "sha256-matched"
        else:
            raise ValueError(f"source checksum mismatch: {sid}")
        results.append({"sourceId": sid, "sha256": source["sha256"],
                        "captureMethod": source["captureMethod"], "status": status})
    return {"sources": results,
            "matched": sum(r["status"] == "sha256-matched" for r in results),
            "unavailable": sum(r["status"] != "sha256-matched" for r in results),
            "meaning": "A matching SHA256 verifies the stored capture only; source interpretation is separately documented in SOURCE_REPORT.md. Missing raw evidence is not independently rechecked."}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "arabic-country-shard.json")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--raw-dir", type=Path, default=ROOT / "raw")
    parser.add_argument("--require-raw", action="store_true")
    args = parser.parse_args()
    shard = build()
    raw_report = verify_raw(shard, args.raw_dir)
    if args.require_raw and raw_report["unavailable"]:
        raise SystemExit("required raw evidence is unavailable")
    output = json.dumps(shard, ensure_ascii=False, indent=2) + "\n"
    if args.check:
        if args.output.read_text() != output:
            raise SystemExit("generated shard differs; run build.py")
    else:
        args.output.write_text(output)
    result = json.loads(output)
    print(f"{len(result['countries'])} countries, {sum(len(p['entries']) for p in result['countries'].values())} entries; all annual coverage maps empty")
    print(f"Source bytes: {raw_report['matched']} SHA256 matches; {raw_report['unavailable']} unavailable, NOT independently rechecked")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
