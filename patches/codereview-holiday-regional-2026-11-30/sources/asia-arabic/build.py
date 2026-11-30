#!/usr/bin/env python3
"""Build the reviewed regional education shard without touching the product catalog.

Input is an exact, pinned global-catalog baseline plus our own reviewed facts.
No network requests, recurring-date extrapolation, or holiday-parent inference.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(name, value):
    (HERE / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build(base_path):
    facts = read(HERE / "reviewed_facts.json")
    baseline_bytes = Path(base_path).read_bytes()
    if hashlib.sha256(baseline_bytes).hexdigest() != facts["baseCatalogSha256"]:
        raise ValueError("Baseline catalog SHA-256 differs from the reviewed baseline; do not silently replace newer profiles")
    baseline = json.loads(baseline_bytes)
    deltas = read(HERE / "profile-notice-deltas.json")["countries"]
    sources = {s["id"]: s for s in read(HERE / "sources.json")["sources"]}
    countries = sorted({f["country"] for f in facts["facts"]})
    shard = {"schemaVersion": 2, "reviewedOn": facts["reviewedOn"], "countries": {}}
    additions = {"schemaVersion": 2, "reviewedOn": facts["reviewedOn"], "countries": {}}
    for country in countries:
        profile = copy.deepcopy(baseline["countries"][country])
        additions["countries"][country] = {"regions": [], "regionNames": {}, "entries": [], "sources": [], "publicParentRegions": {}}
        addition = additions["countries"][country]
        for scope, details in facts["scopes"].items():
            if details["country"] != country:
                continue
            if not details.get("existing"):
                if scope in profile["regions"]:
                    raise ValueError(f"Unexpected existing scope: {scope}")
                profile["regions"].append(scope)
                addition["regions"].append(scope)
                # [] means no additional employee/community parent; nationwide
                # public entries remain independently applicable.
                profile.setdefault("publicParentRegions", {})[scope] = []
                addition["publicParentRegions"][scope] = []
            elif scope not in profile["regions"]:
                raise ValueError(f"Expected existing scope missing: {scope}")
            profile["regionNames"][scope] = copy.deepcopy(details["names"])
            addition["regionNames"][scope] = copy.deepcopy(details["names"])
        used_sources = set()
        for fact in facts["facts"]:
            if fact["country"] != country:
                continue
            entry = {
                "country": country, "von": fact["von"], "bis": fact["bis"],
                "name": fact["names"]["EN"], "names": copy.deepcopy(fact["names"]),
                "art": "school-holiday", "providerType": "School", "temporalScope": "FullDay",
                "comment": fact["comments"]["EN"], "comments": copy.deepcopy(fact["comments"]),
                "nationwide": False, "regions": [fact["scope"]],
                "sourceIds": list(fact["sourceIds"]), "dateBasis": fact["dateBasis"],
                "sourceLocator": fact["sourceLocator"],
            }
            profile["entries"].append(entry)
            addition["entries"].append(copy.deepcopy(entry))
            profile["schoolYears"] = sorted(set(profile["schoolYears"]) | set(range(int(fact["von"][:4]), int(fact["bis"][:4]) + 1)))
            used_sources.update(fact["sourceIds"])
        for source_id in sorted(used_sources):
            if any(s["id"] == source_id for s in profile["sources"]):
                raise ValueError(f"Source ID collision: {source_id}")
            profile["sources"].append(copy.deepcopy(sources[source_id]))
            addition["sources"].append(copy.deepcopy(sources[source_id]))
        for field, before in deltas[country]["before"].items():
            if baseline["countries"][country].get(field) != before:
                raise ValueError(f"Notice baseline changed: {country}/{field}")
        profile.update(copy.deepcopy(deltas[country]["after"]))
        addition["schoolYears"] = profile["schoolYears"]
        addition["profileFieldUpdates"] = copy.deepcopy(deltas[country]["after"])
        # Public entries, working-day records and both coverage maps are copied
        # exactly. Partial school-year evidence never grants full-year coverage.
        shard["countries"][country] = profile
    contract = {
        "reviewedOn": facts["reviewedOn"], "baseCatalogSha256": facts["baseCatalogSha256"],
        "fullShard": "asia-arabic-country-shard.json", "additiveShard": "additions.json",
        "countries": countries, "newSchoolEntries": sum(len(p["entries"]) for p in additions["countries"].values()),
        "newRegions": sum(len(p["regions"]) for p in additions["countries"].values()),
        "scopeNames": "EN/DE and the local language are supplied for every added or updated scope",
        "mergePolicy": "Replace the selected country profiles only against the pinned baseline; otherwise apply and review additions and profile-notice-deltas individually.",
        "publicParentPolicy": "Every new school scope has an explicit empty additional-parent list. Existing nationwide Public rows still apply. Never infer an employee, community, or arbitrary country-scope parent.",
        "coveragePolicy": "Preserve publicCoverage, schoolCoverage, publicYears, allowAllRegions, workingDays and workingDaySources exactly. schoolYears records years with entries, not certified complete years.",
        "boundaryPolicy": "All imported rows are explicitly bounded full-day school breaks. School starts, examination periods, year ends and unbounded summer starts are not imported as holiday spans.",
        "sourcePolicy": "Only private captures with recorded original-response SHA-256 are admitted. Third-party full pages and PDFs are excluded from this deliverable.",
    }
    write("asia-arabic-country-shard.json", shard)
    write("additions.json", additions)
    write("integration-contract.json", contract)
    return contract


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-catalog", required=True, type=Path)
    args = parser.parse_args()
    result = build(args.base_catalog)
    print(json.dumps({k: result[k] for k in ("countries", "newSchoolEntries", "newRegions", "baseCatalogSha256")}, indent=2))
