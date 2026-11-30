#!/usr/bin/env python3
"""Build the finite DK/NO/GB regional school supplement (standard library only)."""
import argparse
import copy
import datetime as dt
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def load(name):
    return json.loads((HERE / name).read_text())


def make_catalog():
    base = load("baseline-countries.json")
    facts = load("school-facts.json")
    manifest = load("source-manifest.json")
    sources = {s["id"]: s for s in manifest["sources"]}
    result = {"schemaVersion": 2, "reviewedOn": facts["reviewedOn"],
              "countries": copy.deepcopy(base["countries"])}
    for country, addition in facts["countries"].items():
        profile = result["countries"][country]
        profile["allowAllRegions"] = False
        profile["nationalOnly"] = False
        profile["publicParentRegions"] = {}
        profile["scopeNoticeMaps"] = profile.get("scopeNoticeMaps", {})
        profile["sourceNoticeMaps"] = addition["sourceNoticeMaps"]
        profile["sourceLabel"] += " / " + addition["sourceLabel"]
        profile["limitations"] += addition["limitations"]
        new_source_ids = set()
        for scope, item in addition["scopes"].items():
            if scope in profile["regions"]:
                raise ValueError("New region would overwrite an existing region: " + scope)
            profile["regions"].append(scope)
            profile["regionNames"][scope] = item["names"]
            profile["scopeNoticeMaps"][scope] = item["noticeMaps"]
            profile["publicParentRegions"][scope] = item["publicParentRegions"]
            new_source_ids.update(item["sourceIds"])
        for row in profile["entries"]:
            # Existing national rows already match child scopes. For GB, carry
            # only the corresponding division's public rows to its school child.
            if row["art"] != "public-holiday" or row.get("nationwide"):
                continue
            previous_regions = set(row.get("regions", []))
            for child, item in addition["scopes"].items():
                if previous_regions.intersection(item["publicParentRegions"]):
                    row["regions"].append(child)
        for fact in addition["facts"]:
            a, b = dt.date.fromisoformat(fact["from"]), dt.date.fromisoformat(fact["to"])
            if a > b:
                raise ValueError("Reversed dates: " + fact["id"])
            scope = fact["scope"]
            if scope not in addition["scopes"]:
                raise ValueError("Unknown scope: " + scope)
            if fact["dateBasis"] == "between-published-boundaries":
                before, after = map(dt.date.fromisoformat, fact["publishedBoundaries"])
                if a != before + dt.timedelta(days=1) or b != after - dt.timedelta(days=1):
                    raise ValueError("Incorrect exclusive boundary conversion: " + fact["id"])
            if fact["providerType"] != "School" and a != b:
                raise ValueError("Multi-day school marker: " + fact["id"])
            new_source_ids.update(fact["sourceIds"])
            profile["entries"].append({
                "country": country, "von": fact["from"], "bis": fact["to"],
                "name": fact["names"]["EN"], "art": "school-holiday",
                "providerType": fact["providerType"], "temporalScope": "FullDay",
                "nationwide": False, "regions": [scope],
                "comment": fact["comment"], "names": fact["names"],
                "sourceIds": fact["sourceIds"], "sourceFactId": fact["id"],
                "dateBasis": fact["dateBasis"]})
        for sid in sorted(new_source_ids):
            if sid not in sources:
                raise ValueError("No source metadata: " + sid)
            profile["sources"].append(copy.deepcopy(sources[sid]))
        profile["schoolYears"] = sorted(set(profile.get("schoolYears", [])) | {
            year for f in addition["facts"]
            for year in range(int(f["from"][:4]), int(f["to"][:4]) + 1)})
        # No coverage certificate is created, even for a published school year.
        assert profile["schoolCoverage"] == base["countries"][country]["schoolCoverage"] == {}
        assert profile["publicCoverage"] == base["countries"][country]["publicCoverage"]
    return result


def check_captures(directory):
    checked, unavailable = [], []
    for source in load("source-manifest.json")["sources"]:
        if source.get("captureStatus") != "captured":
            unavailable.append({"id": source["id"], "status": source["captureStatus"]})
            continue
        path = directory / source["rawFile"]
        data = path.read_bytes()
        if len(data) != source["bytes"] or hashlib.sha256(data).hexdigest() != source["sha256"]:
            raise ValueError("Capture hash mismatch: " + source["id"])
        checked.append(source["id"])
    return {"matchedCaptures": len(checked), "unavailableCaptures": unavailable}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--capture-dir", type=Path)
    parser.add_argument("--output", type=Path, default=HERE / "catalog-shard.json")
    args = parser.parse_args()
    catalog = make_catalog()
    data = encoded(catalog)
    if args.check:
        if not args.output.exists() or args.output.read_bytes() != data:
            raise SystemExit("catalog-shard.json is not the deterministic build")
    else:
        args.output.write_bytes(data)
    report = {"deterministic": True, "mode": "facts-only", "countries": {
        c: {"regions": len(p["regions"]), "entries": len(p["entries"])}
        for c, p in catalog["countries"].items()}}
    if args.capture_dir:
        report["mode"] = "facts-and-available-captures"
        report.update(check_captures(args.capture_dir))
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
