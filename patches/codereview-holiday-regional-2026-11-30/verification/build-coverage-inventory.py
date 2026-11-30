#!/usr/bin/env python3
"""Keep actual selectable scope and unresolved source coverage separate (#860)."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent


def build(product):
    read = lambda path: json.loads(path.read_text())
    official = read(product / "contracts/holiday-official-catalog.json")["countries"]
    provider = read(product / "contracts/holiday-provider-regions.json")["countries"]
    availability = read(PACKAGE / "sources/openholidays/provider-availability.json")["countries"]
    culture = read(PACKAGE / "sources/easter-regions/coverage-gaps.json")["countries"]
    script = """const fs=require('fs'),vm=require('vm'); const s=fs.readFileSync(process.argv[1],'utf8');
const a=s.indexOf('  const LAENDER = ['),b=s.indexOf('\\n  ];',a);
if(a<0||b<0)throw Error('Missing actual country registry');
console.log(JSON.stringify(vm.runInNewContext(s.slice(a,b+5)+'; LAENDER',{msgid:x=>x})));"""
    ui = json.loads(subprocess.check_output(["node", "-e", script, str(product / "magnolie-organizer/web/anwendung.js")]))
    locales = ["en"] + (product / "magnolie-organizer/po/LINGUAS").read_text().split()
    assert len(ui) == 71 and len(locales) == len(set(locales)) == 20
    assert {c["code"] for c in ui} == set(official) | set(availability) == set(culture)
    assert not set(official) & set(availability)
    with zipfile.ZipFile(PACKAGE / "sources/openholidays/provider-captures.zip") as archive:
        metadata = {c: json.loads(archive.read(f"raw/{c}-Subdivisions.json")) for c in availability}
    def codes(nodes):
        return [code for row in nodes for code in [row["code"], *codes(row.get("children", []))]]
    rows = []
    for country in sorted(ui, key=lambda value: value["code"]):
        code = country["code"]
        row = {"country": code, "selectable": True, "complete": False,
               "sourceMode": "official-finite" if code in official else "online-provider",
               "implementationStatus": "implemented-in-review-patch",
               "sourceCoverageStatus": "partial-review-not-worldwide-completeness",
               "productTakeoverStatus": "pending-no-main-merge",
               "verificationStatus": "see-revision-bound-proof-not-a-full-coverage-certificate",
               "selectableScopes": [r[0] for r in country["regionen"]],
               "schoolScopeMeaning": "Use the exact authority/cohort in labels and source comments; an individual school does not represent its whole jurisdiction.",
               "culture": culture[code], "nextSteps": []}
        if code in official:
            profile = official[code]
            row.update({"availablePublicYears": profile["publicYears"], "availableSchoolYears": profile["schoolYears"],
                        "datedRows": len(profile["entries"]), "certifiedPublicReplacement": profile["publicCoverage"],
                        "certifiedSchoolReplacement": profile["schoolCoverage"],
                        "publicParentRegions": profile.get("publicParentRegions", {}),
                        "sourceUrls": sorted({s["url"] for s in profile["sources"] if s.get("url")})})
            row["nextSteps"].append("Review missing regions, school authorities, pupil cohorts and future years against their own primary sources; do not extend exact coverage maps from positive dates.")
            if code in {"CA", "AU", "NZ", "US"}:
                row["gapLedger"] = "sources/anglophone/monitoring-gaps.json"
            elif code in {"DK", "NO", "GB"}:
                row["gapLedger"] = "sources/nordic-british/README.md"
            else:
                row["gapLedger"] = "sources/asia-arabic/research-disposition.json"
        else:
            actual = codes(metadata[code])
            row.update({"capturedAvailability": availability[code], "providerMetadataScopes": actual,
                        "metadataCodesNotDirectlySelectable": sorted(set(actual) - set(row["selectableScopes"])),
                        "newRegistryReviewed": code in provider})
            row["nextSteps"].append("Compare selected areas/school groups with current issuing-authority sources and actual provider replies; a zero response is not proof of no holidays or unpublished dates.")
            if set(actual) - set(row["selectableScopes"]):
                row["nextSteps"].append("Review unrepresented provider metadata codes and explicit school-group mappings; do not equate provider codes with alternative UI school groups without evidence.")
        if code == "PT":
            row["nextSteps"].insert(0, "OPEN COHORT SELECTION: source School/FullDay summer periods begin 2026-06-06, 2026-06-13 and 2026-07-01 for different grades. Grade scope survives only in comments; municipality selection cannot choose one cohort. Design an explicit compatible pupil-cohort selection and test all three alternatives before calling this complete.")
        if code == "PL":
            row["nextSteps"].insert(0, "PRESERVE BLOCK: 2026/2027 school retrieval stays blocked pending separate #860 provider/source repair; coordinate with current Codex owner before touching it.")
        if code == "CZ":
            row["nextSteps"].insert(0, "District-specific spring breaks still need an explicit reviewed district selection; coordinate with separate #860 CZ provider work.")
        row["nextSteps"].append("Complete the independent cultural country/region/community/date review in sources/easter-regions/coverage-gaps.json; absence of a rule does not disprove a custom.")
        rows.append(row)
    digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    return {"schemaVersion": 1, "reviewedOn": "2026-11-30", "issue": 860, "monitoringStatus": "open",
            "existingAutomationId": "Automation_cb49fa0b63a08191bc61899133905448",
            "complete": False, "noAutomaticClosureFromGreenCI": True,
            "summary": {"selectableCountries": len(rows), "selectableScopes": sum(len(r["selectableScopes"]) for r in rows),
                        "officialCountries": len(official), "officialScopes": sum(len(p["regions"]) for p in official.values()),
                        "officialDatedRows": sum(len(p["entries"]) for p in official.values()),
                        "onlineCountriesAudited": len(availability), "newOnlineScopes": sum(len(p["regions"]) for p in provider.values()),
                        "fullyCertifiedCountries": 0, "uiLanguages": locales},
            "statusVocabulary": ["implemented-in-review-patch", "partial-reviewed", "publication-status-unknown",
                                 "source-blocked", "test-open", "product-takeover-pending"],
            "completionRule": "All relevant region/authority/cohort/year and cultural assignments must be source-backed, independently counterchecked, positively and negatively tested on actual paths, and retested on the final integrated revision. Installed-device and product-takeover acceptance stay separate. Unresolved source or coverage gaps keep monitoring open.",
            "evidence": {"catalogSHA256": digest(product / "contracts/holiday-official-catalog.json"),
                         "providerRegistrySHA256": digest(product / "contracts/holiday-provider-regions.json"),
                         "cultureRegistrySHA256": digest(product / "contracts/holiday-cultural-calendar.json"),
                         "christmasRegistrySHA256": digest(product / "contracts/holiday-festival-identities.json")},
            "countries": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product-root", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    report = build(args.product_root.resolve())
    output = PACKAGE / "coverage-inventory.json"
    content = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.check:
        assert output.read_text() == content, "Coverage inventory does not bind the applied product"
    else:
        output.write_text(content)
    print(json.dumps({"ok": True, "checkOnly": args.check, **report["summary"]}))


if __name__ == "__main__":
    main()
