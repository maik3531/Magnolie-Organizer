#!/usr/bin/env python3
"""Independent #860 generator, scope-guard and CZ source-profile acceptance.

Run: python3 -B verify-routing.py /path/to/product --source-dir /path/to/msmt
This imports the complete product generator, never an extracted product function.
It writes only the requested evidence directory and temporary mutation inputs.
It does not edit product files or weaken the previous PL-only delivery verifier.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
from contextlib import contextmanager
import copy
import datetime as dt
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
CZ_SOURCE_ID = "cz-msmt-general"
PRAGUE = {"CZ-PR-1-5": "CZ-PR", "CZ-PR-6-10": "CZ-PR"}
HISTORICAL_BLOBS = {
    "probe.py": "815cf772f0a5d714079dc88ceb042b6c27186662",
    "test_full.py": "3638ba8010770509141973ddb14922e44892391b",
}
BASELINE_SHA256 = "b0b3061a5b7b19b71a7918238ad1fadc872e4e9a43e499d5cdc396e9d25fd9a0"


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def gitblob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def load_json(path):
    return json.loads(path.read_bytes())


def literal(text, name):
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError("Missing Python literal: " + name)


def historical_cases(path):
    """Read original fixture constructors/cases, never its policy implementation."""
    tree = ast.parse(path.read_text())
    nodes = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in {"profile", "fixture"}:
            nodes.append(node)
        elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in {"a", "cases"} for t in node.targets):
            nodes.append(node)
    scope = {}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), scope)
    cases = scope["cases"]
    if len(cases) != 17:
        raise AssertionError("The original historical fixture list changed")
    return cases


def complete_fixture(fixture):
    """Complete synthetic profiles exactly as the original full-function probe did."""
    data = copy.deepcopy(fixture)
    data["schemaVersion"] = 1
    for sid, profile in data["sources"].items():
        regions, years = profile["regions"], profile["years"]
        school = profile["art"] == "school-holiday"
        profile.update(provider="official-catalog", name="Fixture " + sid,
                       url="https://example.invalid/" + sid, reviewedOn="2026-11-30",
                       regionNames={r: {"en": r} for r in regions},
                       regionParents={r: [] for r in regions})
        calendar = dict(regions=regions, schoolYears=years if school else [],
                        publicYears=[] if school else years, schoolCoverage={}, publicCoverage={},
                        sources=[dict(id="ref", url="https://example.invalid/ref", sha256="0" * 64)], entries=[])
        for year in years:
            calendar["entries"].append(dict(
                sourceRecordId=f"{sid}-{year}", country=profile["country"], art=profile["art"],
                providerType="School" if school else "Public", temporalScope="FullDay",
                von=f"{year}-01-01", bis=f"{year}-01-01", name="Fixture", comment="",
                names={"en": "Fixture"}, regions=regions, nationwide=not bool(regions), sourceIds=["ref"]))
        profile["calendar"] = calendar
        profile["revision"] = sha256(canonical(calendar))
    return data


def fact_rows(facts):
    """Independent interval/scope comparison; no ministry parsing/build code imported."""
    regions = sorted({region for year in facts["publishedSchoolYears"]
                      for group in year["springGroups"] for region in group["regions"]})
    expected = []
    for year in facts["publishedSchoolYears"]:
        school_year = year["schoolYear"]
        national = list(year["autumn"]) + [year["christmas"], [year["halfTerm"], year["halfTerm"]],
                                                  [year["easter"], year["easter"]], year["summer"]]
        expected.extend((school_year, start, end, tuple(regions), True) for start, end in national)
        expected.extend((school_year, group["from"], group["to"], tuple(sorted(group["regions"])), False)
                        for group in year["springGroups"])
    return Counter(expected)


def actual_fact_rows(profile):
    return Counter((row["schoolYear"], row["von"], row["bis"], tuple(sorted(row["regions"])), row["nationwide"])
                   for row in profile["calendar"]["entries"])


class Review:
    def __init__(self):
        self.checks = []
        self.scenarios = []

    def check(self, label, condition, section, detail=None):
        item = dict(section=section, case=label, passed=bool(condition))
        if detail is not None:
            item["detail"] = detail
        self.checks.append(item)
        return bool(condition)

    def scenario(self, generator, catalog, provider, label, candidate, expected, section, full=False):
        before = copy.deepcopy((catalog, provider, candidate))
        error = None
        try:
            if full:
                with temporary_routing(generator, candidate):
                    generator.generated_files(catalog)
                accepted = True
            else:
                accepted = generator.validated_routing(catalog, provider, candidate) is candidate
        except (AssertionError, KeyError, TypeError, ValueError) as exc:
            accepted = False
            error = type(exc).__name__ + ": " + str(exc)
        immutable = (catalog, provider, candidate) == before
        item = dict(section=section, case=label, expectedAcceptance=expected,
                    accepted=accepted, inputsUnchanged=immutable,
                    inputCanonicalSha256=sha256(canonical(candidate)),
                    completeGenerator=full, passed=accepted == expected and immutable)
        if error is not None:
            item["rejection"] = error
        self.scenarios.append(item)
        return item["passed"]


@contextmanager
def temporary_routing(generator, candidate):
    original = generator.ROUTING_SOURCE
    with tempfile.TemporaryDirectory(prefix="cz-routing-review-") as temp:
        path = Path(temp) / "routing.json"
        path.write_bytes(canonical(candidate))
        generator.ROUTING_SOURCE = path
        try:
            yield
        finally:
            generator.ROUTING_SOURCE = original


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path, nargs="?")
    parser.add_argument("--repository", dest="repository_option", type=Path)
    parser.add_argument("--source-dir", "--evidence", dest="source_dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=HERE)
    parser.add_argument("--report", type=Path, help="Exact JSON report path; companion Markdown is written alongside it")
    parser.add_argument("--baseline-routing", type=Path, default=HERE / "baseline-routing-before-cz.json")
    parser.add_argument("--historical-dir", type=Path, default=HERE / "historical-school-scope-guard")
    args = parser.parse_args()
    repository = args.repository_option or args.repository
    if repository is None:
        parser.error("Supply --repository PATH or a positional repository path")
    if args.repository_option and args.repository and args.repository_option.resolve() != args.repository.resolve():
        parser.error("The positional and named repository paths disagree")
    report_path = args.report.resolve() if args.report else args.output_dir.resolve() / "routing-verification.json"
    root, source_dir, output = repository.resolve(), args.source_dir.resolve(), report_path.parent
    if output == root or root in output.parents:
        raise SystemExit("Evidence output must be outside the product checkout")
    output.mkdir(parents=True, exist_ok=True)
    review = Review()
    started = dt.datetime.now(dt.timezone.utc).isoformat()
    input_paths = ["tools/generate_holiday_catalog.py", "contracts/holiday-official-catalog.json",
                   "contracts/holiday-provider-regions.json", "contracts/holiday-source-routing.json",
                   "contracts/holiday-festival-identities.json", "contracts/holiday-cultural-calendar.json"]
    generator_path = root / input_paths[0]
    spec = importlib.util.spec_from_file_location("complete_holiday_generator_under_review", generator_path)
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    before_inputs = {name: sha256((root / name).read_bytes()) for name in input_paths}
    catalog, legacy_count = generator.validated_catalog()
    provider, routing = load_json(generator.PROVIDER_REGIONS_SOURCE), load_json(generator.ROUTING_SOURCE)
    before_objects = copy.deepcopy((catalog, provider, routing))
    review.check("Real routing accepted by complete imported module",
                 generator.validated_routing(catalog, provider, routing) is routing, "integration")
    generated = generator.generated_files(catalog)
    review.check("Generator remains deterministic", generator.generated_files(catalog) == generated, "integration")
    review.check("Ten established output destinations", len(generated) == 10, "integration")
    before_outputs = {name: sha256((root / name).read_bytes()) for name in generated}
    for name, content in generated.items():
        review.check("Generated bytes current: " + name, (root / name).read_text() == content, "integration")
    process = subprocess.run([sys.executable, "-B", str(generator_path), "--check"], cwd=root,
                             text=True, capture_output=True, timeout=60)
    review.check("Actual full-generator --check entry point", process.returncode == 0, "integration",
                 {"returncode": process.returncode, "stdout": process.stdout.strip(), "stderr": process.stderr.strip()})
    baseline_raw = args.baseline_routing.read_bytes()
    baseline = json.loads(baseline_raw)
    review.check("Pinned previous PL routing JSON is exact", sha256(baseline_raw) == BASELINE_SHA256, "preservation")
    review.check("PL profile including its exact dates and revision unchanged",
                 routing["sources"]["pl-men-general"] == baseline["sources"]["pl-men-general"], "preservation")
    review.check("PL source policy unchanged", [p for p in routing["policies"] if p["country"] == "PL"] ==
                 [p for p in baseline["policies"] if p["country"] == "PL"], "preservation")
    review.check("Only CZ profile added to old source registry",
                 set(routing["sources"]) - set(baseline["sources"]) == {CZ_SOURCE_ID}, "preservation")

    historical_hashes = {}
    for name, expected in HISTORICAL_BLOBS.items():
        raw = (args.historical_dir / name).read_bytes()
        historical_hashes[name] = {"sha256": sha256(raw), "gitBlob": gitblob(raw)}
        review.check("Exact published guard fixture: " + name, gitblob(raw) == expected, "historical-binding")
    for name, fixture, expected in historical_cases(args.historical_dir / "probe.py"):
        review.scenario(generator, catalog, provider, name, complete_fixture(fixture), expected, "scope-guard-17")
    bad = complete_fixture(historical_cases(args.historical_dir / "probe.py")[0][1])
    bad["sources"]["a"]["revision"] = "1" * 64
    review.scenario(generator, catalog, provider, "Historical fixture wrong canonical revision", bad, False, "scope-guard-signature")

    profile, facts = routing["sources"][CZ_SOURCE_ID], load_json(source_dir / "source-facts.json")
    source_profile = load_json(source_dir / "source-profile.json")
    identities = load_json(source_dir / "region-identity-evidence.json")
    source_manifest = load_json(source_dir / "source-manifest.json")
    source_hashes = {name: sha256((source_dir / name).read_bytes()) for name in
                     ["source-profile.json", "source-facts.json", "region-identity-evidence.json", "source-manifest.json"]}
    review.check("Integrated CZ profile exactly matches independently prepared profile", profile == source_profile, "profile-facts")
    review.check("CZ canonical calendar revision", profile["revision"] == sha256(canonical(profile["calendar"])), "profile-facts")
    review.check("Actual source scope and required selection", profile["country"] == "CZ" and profile["art"] == "school-holiday"
                 and profile["scope"] == facts["scope"] and profile["requiresRegion"] is True, "profile-facts")
    codes = profile["regions"]
    identity_codes = {item["code"] for item in identities["regions"]}
    review.check("Exactly 78 distinct evidenced school selections", len(codes) == len(set(codes)) == 78
                 and set(codes) == identity_codes, "profile-facts")
    review.check("76 retained district identities plus two explicit Prague school areas",
                 len([r for r in identities["regions"] if r["kind"] == "existing-provider-district"]) == 76
                 and set(codes) - {r["code"] for r in identities["regions"] if r["kind"] == "existing-provider-district"} == set(PRAGUE), "profile-facts")
    review.check("No administrative-parent inference for any CZ school area",
                 set(profile["regionParents"]) == set(codes) and all(parents == [] for parents in profile["regionParents"].values()), "profile-facts")
    review.check("Generic Prague and old provider groups are not school selections",
                 not ({"CZ-PR", "CZ-PR15", "CZ-PR610"} & set(codes)), "profile-facts")
    review.check("Exactly the published calendar years and no school/public deletion grant",
                 profile["years"] == [2026, 2027, 2028] and profile["calendar"]["publicYears"] == []
                 and profile["calendar"]["schoolCoverage"] == profile["calendar"]["publicCoverage"] == {}, "profile-facts")
    review.check("All 23 published intervals with exact dates and exact applicable areas",
                 len(profile["calendar"]["entries"]) == 23 and actual_fact_rows(profile) == fact_rows(facts), "profile-facts")
    for year in facts["publishedSchoolYears"]:
        seen = [region for group in year["springGroups"] for region in group["regions"]]
        review.check(year["schoolYear"] + " assigns every school area exactly once for spring",
                     len(seen) == len(set(seen)) == 78 and set(seen) == set(codes), "profile-facts")
        boroughs = year["pragueMembers"]
        review.check(year["schoolYear"] + " Prague groups are disjoint and include all 57 boroughs",
                     len(boroughs["Praha 1 až 5"]) == 20 and len(boroughs["Praha 6 až 10"]) == 37
                     and len(set(boroughs["Praha 1 až 5"] + boroughs["Praha 6 až 10"])) == 57, "profile-facts")
    evidence_by_id = {item["id"]: item for item in source_manifest["sources"]}
    for item in profile["calendar"]["sources"]:
        bound = evidence_by_id.get(item["id"], {})
        review.check("Ministry source binding: " + item["id"], item["sha256"] == bound.get("sha256")
                     and item["url"] == bound.get("url"), "profile-source-binding")
    review.check("Exact two explicit public-region aliases", routing.get("publicRegionAliases", {}).get("CZ") == PRAGUE, "aliases")
    review.check("Only CZ school policy is newly added",
                 [p for p in routing["policies"] if p["country"] == "CZ"] ==
                 [{"country": "CZ", "art": "school-holiday", "sources": [CZ_SOURCE_ID]}], "aliases")

    def alias_case(name, change, expected=False):
        candidate = copy.deepcopy(routing)
        change(candidate)
        review.scenario(generator, catalog, provider, name, candidate, expected, "alias-full-generator", full=True)

    alias_case("Optional alias root absent", lambda r: r.pop("publicRegionAliases"), True)
    alias_case("Optional alias root empty", lambda r: r.update(publicRegionAliases={}), True)
    alias_case("Valid two-to-one mapping", lambda r: None, True)
    alias_case("Cross-country target", lambda r: r["publicRegionAliases"]["CZ"].update({"CZ-PR-1-5": "DE-SN"}))
    alias_case("Unknown origin school area", lambda r: r["publicRegionAliases"]["CZ"].update({"CZ-UNKNOWN": "CZ-PR"}))
    alias_case("Origin from a foreign profile", lambda r: r["publicRegionAliases"]["CZ"].update({"PL-MZ": "CZ-PR"}))
    alias_case("Alias chain", lambda r: r["publicRegionAliases"]["CZ"].update({"CZ-PR-1-5": "CZ-PR-6-10"}))
    alias_case("Alias cycle", lambda r: r["publicRegionAliases"]["CZ"].update({"CZ-PR-1-5": "CZ-PR-6-10", "CZ-PR-6-10": "CZ-PR-1-5"}))
    alias_case("Target equals origin", lambda r: r["publicRegionAliases"]["CZ"].update({"CZ-PR-1-5": "CZ-PR-1-5"}))
    alias_case("Unknown country", lambda r: r["publicRegionAliases"].update({"ZZ": {"ZZ-ONE": "ZZ-TWO"}}))
    for label, value in [("non-dictionary root", []), ("null root", None)]:
        alias_case(label, lambda r, value=value: r.update(publicRegionAliases=value))
    for label, value in [("empty country mapping", {}), ("non-dictionary country mapping", [])]:
        alias_case(label, lambda r, value=value: r["publicRegionAliases"].update(CZ=value))
    for label, value in [("empty target", ""), ("bare country target", "CZ"), ("lower-case target", "cz-pr"),
                         ("non-string target", 10), ("URL-like target", "CZ-../PR")]:
        alias_case(label, lambda r, value=value: r["publicRegionAliases"]["CZ"].update({"CZ-PR-1-5": value}))

    def unselected_origin(candidate):
        extra = copy.deepcopy(candidate["sources"][CZ_SOURCE_ID])
        extra["regions"] = ["CZ-UNSELECTED"]
        extra["regionNames"] = {"CZ-UNSELECTED": {"en": "Unselected synthetic school area"}}
        extra["regionParents"] = {"CZ-UNSELECTED": []}
        extra["calendar"]["regions"] = ["CZ-UNSELECTED"]
        for row in extra["calendar"]["entries"]:
            row["regions"] = ["CZ-UNSELECTED"]
        extra["revision"] = sha256(canonical(extra["calendar"]))
        candidate["sources"]["unselected-synthetic"] = extra
        candidate["publicRegionAliases"]["CZ"]["CZ-UNSELECTED"] = "CZ-PR"

    alias_case("Origin present only in unselected source", unselected_origin)
    bad_revision = copy.deepcopy(routing)
    bad_revision["sources"][CZ_SOURCE_ID]["revision"] = "0" * 64
    review.scenario(generator, catalog, provider, "CZ incorrect revision rejected by full generator",
                    bad_revision, False, "profile-signature", full=True)

    # Structural validation cannot prove dates. This independent fact oracle
    # must detect plausible, correctly rehashed but factually wrong calendars.
    mutations = []
    changed = copy.deepcopy(profile)
    next(row for row in changed["calendar"]["entries"] if row["von"] == "2027-10-27")["bis"] = "2027-10-29"
    mutations.append(("Autumn interval wrongly includes public October 28", changed))
    changed = copy.deepcopy(profile)
    next(row for row in changed["calendar"]["entries"] if row["von"] == "2028-07-01")["bis"] = "2028-08-31"
    mutations.append(("Summer 2028 wrongly clipped to August 31", changed))
    changed = copy.deepcopy(profile)
    next(row for row in changed["calendar"]["entries"] if row["von"] == "2026-12-23")["bis"] = "2026-12-31"
    mutations.append(("Christmas wrongly clipped at calendar boundary", changed))
    changed = copy.deepcopy(profile)
    for row in changed["calendar"]["entries"]:
        if not row["nationwide"]:
            row["regions"] = ["CZ-PR-6-10" if r == "CZ-PR-1-5" else "CZ-PR-1-5" if r == "CZ-PR-6-10" else r for r in row["regions"]]
    mutations.append(("Prague groups swapped", changed))
    for label, changed in mutations:
        changed["revision"] = sha256(canonical(changed["calendar"]))
        review.check(label + " detected independently of valid hash", actual_fact_rows(changed) != fact_rows(facts), "profile-fact-mutations")

    python_data = (root / "magnolie-organizer/bin/magnolie_holiday_catalog_data.py").read_text()
    review.check("Native Python constant carries exact raw JSON contract",
                 json.loads(literal(python_data, "ROUTING_JSON")) == routing, "projection")
    review.check("CZ remains outside whole-country official-catalog routing",
                 "CZ" not in literal(python_data, "COUNTRY_REGIONS") and "CZ" not in catalog["countries"], "projection")
    review.check("Generated native provider choices carry all CZ school identities",
                 literal(python_data, "PROVIDER_REGIONS")["CZ"] == codes, "projection")
    for relative in ["magnolie-organizer/web/anwendung.js", "magnolie-organizer-windows/app/web/anwendung.js"]:
        text = (root / relative).read_text()
        matches = re.findall(r"^  const holidaySourceRouting = Object.freeze\((.+)\);$", text, re.MULTILINE)
        review.check("One source registry: " + relative, len(matches) == 1, "projection")
        metadata = json.loads(matches[0])
        review.check("Public alias metadata exact: " + relative,
                     metadata.get("publicRegionAliases") == routing["publicRegionAliases"], "projection")
        review.check("Source policy exact and no dated source calendar in web metadata: " + relative,
                     metadata["policies"] == routing["policies"] and all("calendar" not in p for p in metadata["sources"].values()), "projection")
        rows = re.findall(r'^    \{ code: "CZ", name: msgid\([^\n]+$', text, re.MULTILINE)
        review.check("One existing CZ country row: " + relative, len(rows) == 1, "projection")
        areas, _ = json.JSONDecoder().raw_decode(rows[0].split("regionen: ", 1)[1])
        review.check("Country CZ exposes exact 78 school regions: " + relative,
                     [item[0] for item in areas] == codes, "projection")
        review.check("No country/all-regions school completeness implied: " + relative,
                     '"official":true' not in rows[0] and '"allowAllRegions":false' in rows[0]
                     and '"schoolCoverage":{}' in rows[0], "projection")

    review.check("All original parsed generator inputs remain unchanged",
                 (catalog, provider, routing) == before_objects, "input-preservation")
    after_inputs = {name: sha256((root / name).read_bytes()) for name in input_paths}
    after_outputs = {name: sha256((root / name).read_bytes()) for name in generated}
    review.check("All actual input file bytes unchanged during verification", before_inputs == after_inputs, "input-preservation")
    review.check("All actual generated output bytes unchanged during verification", before_outputs == after_outputs, "input-preservation")
    after_sources = {name: sha256((source_dir / name).read_bytes()) for name in source_hashes}
    review.check("All independently prepared evidence bytes unchanged", after_sources == source_hashes, "input-preservation")
    all_items = review.checks + review.scenarios
    sections = {}
    for item in all_items:
        section = sections.setdefault(item["section"], {"passed": 0, "total": 0})
        section["total"] += 1
        section["passed"] += int(item["passed"])
    result = dict(schemaVersion=1, ok=all(item["passed"] for item in all_items),
                  startedAt=started, finishedAt=dt.datetime.now(dt.timezone.utc).isoformat(),
                  method="Complete product generator imported and --check invoked; no extracted product validator",
                  productRoot=str(root), generatorSha256=before_inputs[input_paths[0]],
                  verifierSha256=sha256(Path(__file__).read_bytes()),
                  inputs=before_inputs, generatedProductFiles=before_outputs,
                  rawJsonEvidence=source_hashes, baselineRoutingSha256=sha256(baseline_raw),
                  historicalGuardCommit="7bab368d8e0477c112598477fb88718d19af7947",
                  historicalFixtureHashes=historical_hashes,
                  sourceRevision=profile["revision"], sourceScope=profile["scope"],
                  legacyCountryCount=len(catalog["countries"]), legacyEntryCount=legacy_count,
                  sections=sections, checks=review.checks, scenarios=review.scenarios,
                  limitations=["The normalized ministry facts are independently compared, not re-researched here.",
                               "HTML and PDF publications have the same issuing authority.",
                               "No native compilation, installed GUI, live public API or provider deployment is claimed by this script.",
                               "A syntactically valid future alias target still requires external source evidence; the current exact CZ target is bound separately.",
                               "No product files, earlier PL verifier, Git commits or remote states are changed."])
    report_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    failures = [item for item in all_items if not item["passed"]]
    lines = ["# #860 – Unabhängige Generator- und CZ-Profilprüfung", "",
             "Ergebnis: **" + ("BESTANDEN" if result["ok"] else "NICHT BESTANDEN") + "**. " +
             f"{len(all_items) - len(failures)}/{len(all_items)} abgegrenzte Prüfungen.", "",
             "Der vollständige tatsächliche Produktgenerator wurde importiert, zweimal deterministisch ausgeführt und über seinen regulären `--check`-Einstieg geprüft. "
             "Die 17 historischen Schulbereichsfälle stammen aus bytegleich gebundenen Originalfixtures; ihre Produktfunktion wurde nicht kopiert oder ersetzt.", "",
             "| Prüfbereich | Bestanden / Gesamt |", "| --- | --- |"]
    lines.extend(f"| {name} | {counts['passed']} / {counts['total']} |" for name, counts in sections.items())
    lines += ["", "## Reproduktion", "", "```sh",
              "python3 -B verify-routing.py --repository /path/to/product --evidence /path/to/msmt --report /path/to/evidence/routing-verification.json", "```", "",
              "## Bindung", "", f"- Generator SHA-256: `{result['generatorSha256']}`.",
              f"- Routing-JSON SHA-256: `{before_inputs['contracts/holiday-source-routing.json']}`.",
              f"- MŠMT-Kalenderrevision: `{profile['revision']}`.",
              f"- Vorheriger PL-Stand: `{sha256(baseline_raw)}`; Profil und Policy unverändert.",
              "- Vollständige Eingabe-/Produktdatei-Hashes, Ablehnungsgründe und Mutationskennungen stehen in `routing-verification.json`.", "",
              "## Aussagegrenzen", "",
              "Der Vergleich verwendet die getrennt geprüften normalisierten MŠMT-Fakten und prüft Datenübernahme, Gebietszuordnung und Generatorverträge. "
              "Er ersetzt keine eigene zweite amtliche Stelle, native Kompilierung, installierte Geräteabnahme oder Live-Prüfung. "
              "Aliasziele benötigen zusätzlich einen Beleg ihrer Verwaltungsidentität; diese Prüfung erlaubt keine Ableitung einer Schulgebietszuordnung. "
              "Schuljahresabdeckung und automatische Löschbefugnis bleiben leer. Keine Produktdateien oder Remotezustände wurden geändert."]
    if failures:
        lines += ["", "## Fehlgeschlagene Fälle", ""]
        lines.extend("- " + item["section"] + ": " + item["case"] for item in failures)
    markdown_path = report_path.with_suffix(".md") if args.report else output / "ROUTING-REVIEW.md"
    markdown_path.write_text("\n".join(lines) + "\n")
    print(json.dumps({"ok": result["ok"], "passed": len(all_items) - len(failures), "total": len(all_items),
                      "sections": sections, "failed": [item["case"] for item in failures]}, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
