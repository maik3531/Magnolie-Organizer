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
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "contracts/holiday-official-catalog.json"
FESTIVAL_SOURCE = ROOT / "contracts/holiday-festival-identities.json"
PROVIDER_REGIONS_SOURCE = ROOT / "contracts/holiday-provider-regions.json"
CULTURE_SOURCE = ROOT / "contracts/holiday-cultural-calendar.json"
ROUTING_SOURCE = ROOT / "contracts/holiday-source-routing.json"


def validated_routing(catalog, provider, source=None):
    """Validate separately reviewed sources without expanding legacy coverage.

    Policies retain blocked, unverified and retired sources so a quarantine
    cannot silently restore the old provider. Runtime selection alone admits
    verified sources. Positive years and rows are not completeness grants,
    and routed school profiles cannot grant whole-year deletion authority.
    """
    if source is None:
        source = json.loads(ROUTING_SOURCE.read_text(encoding="utf-8"))
    identifier = lambda value: isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", value) is not None
    digest = lambda value: isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None
    known_regions = {code: item["regions"] for code, item in catalog["countries"].items()}
    known_regions.update({code: item["regions"] for code, item in provider["countries"].items()})
    known_countries = set(known_regions) | set(re.findall(r'code: "([A-Z]{2})", name: msgid',
        (ROOT / "magnolie-organizer/web/anwendung.js").read_text(encoding="utf-8")))
    assert type(source.get("schemaVersion")) is int and source["schemaVersion"] == 1
    assert isinstance(source.get("sources"), dict) and source["sources"]
    assert isinstance(source.get("policies"), list) and source["policies"]
    for source_id, profile in source["sources"].items():
        assert identifier(source_id), ("source identifier", source_id)
        assert isinstance(profile, dict) and profile["provider"] == "official-catalog", source_id
        country, art = profile["country"], profile["art"]
        assert country in known_countries and re.fullmatch(r"[A-Z]{2}", country), source_id
        assert art in ("public-holiday", "school-holiday"), source_id
        assert profile["status"] in ("verified", "unverified", "blocked", "retired"), source_id
        assert identifier(profile["scope"]), source_id
        assert type(profile["requiresRegion"]) is bool, source_id
        assert isinstance(profile["name"], str) and 0 < len(profile["name"].strip()) <= 256, source_id
        assert isinstance(profile["url"], str) and profile["url"].startswith("https://"), source_id
        assert dt.date.fromisoformat(profile["reviewedOn"]).isoformat() == profile["reviewedOn"], source_id
        scopes, years, calendar = profile["regions"], profile["years"], profile["calendar"]
        assert isinstance(scopes, list) and len(scopes) == len(set(scopes)), source_id
        assert all(isinstance(scope, str) and re.fullmatch(re.escape(country) + r"-[A-Z0-9-]{1,60}", scope) for scope in scopes), source_id
        if country in known_regions:
            assert set(scopes) <= set(known_regions[country]), source_id
        assert not profile["requiresRegion"] or scopes, source_id
        assert isinstance(profile["regionNames"], dict) and set(profile["regionNames"]) == set(scopes), source_id
        assert isinstance(profile["regionParents"], dict) and set(profile["regionParents"]) == set(scopes), source_id
        for scope in scopes:
            names, parents = profile["regionNames"][scope], profile["regionParents"][scope]
            assert isinstance(names, dict) and names.get("en") and all(isinstance(name, str) and 0 < len(name.strip()) <= 256 for name in names.values()), (source_id, scope)
            assert isinstance(parents, list) and len(parents) == len(set(parents)) and scope not in parents and set(parents) <= set(scopes), (source_id, scope)
        assert isinstance(years, list) and years and years == sorted(set(years)), source_id
        assert all(type(year) is int and 1900 <= year <= 2200 for year in years), source_id
        assert isinstance(calendar, dict) and calendar["regions"] == scopes, source_id
        canonical = json.dumps(calendar, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        assert digest(profile["revision"]) and hashlib.sha256(canonical.encode("utf-8")).hexdigest() == profile["revision"], source_id
        kind, opposite = ("school", "public") if art == "school-holiday" else ("public", "school")
        assert calendar[kind + "Years"] == years and calendar[opposite + "Years"] == [], source_id
        assert calendar["schoolCoverage"] == {}, (source_id, "No routed school deletion authority")
        assert calendar[opposite + "Coverage"] == {}, source_id
        assert isinstance(calendar["publicCoverage"], dict), source_id
        for scope, certified in calendar["publicCoverage"].items():
            assert scope in scopes or (scope == "" and not profile["requiresRegion"]), source_id
            assert isinstance(certified, list) and certified == sorted(set(certified)), source_id
            assert all(type(year) is int for year in certified) and set(certified) <= set(years), source_id
        assert isinstance(calendar["sources"], list) and calendar["sources"], source_id
        evidence_ids = set()
        for item in calendar["sources"]:
            assert identifier(item["id"]) and item["id"] not in evidence_ids, source_id
            assert item["url"].startswith("https://") and digest(item["sha256"]), source_id
            evidence_ids.add(item["id"])
        assert isinstance(calendar["entries"], list) and calendar["entries"], source_id
        records, represented_years = set(), set()
        for row in calendar["entries"]:
            record_id = row["sourceRecordId"]
            assert identifier(record_id) and record_id not in records, (source_id, record_id)
            records.add(record_id)
            assert row["country"] == country and row["art"] == art, (source_id, record_id)
            assert row["providerType"] in (("School",) if kind == "school" else ("Public", "Bank", "Optional", "Observance")), (source_id, record_id)
            assert row["temporalScope"] == "FullDay", (source_id, record_id)
            start, end = dt.date.fromisoformat(row["von"]), dt.date.fromisoformat(row["bis"])
            assert (start.isoformat(), end.isoformat()) == (row["von"], row["bis"]) and start <= end, (source_id, record_id)
            row_years = set(range(start.year, end.year + 1))
            assert row_years <= set(years), (source_id, record_id)
            represented_years.update(row_years)
            assert isinstance(row["name"], str) and 0 < len(row["name"].strip()) <= 256, (source_id, record_id)
            assert isinstance(row["comment"], str) and len(row["comment"]) <= 4096, (source_id, record_id)
            assert isinstance(row["names"], dict) and row["names"], (source_id, record_id)
            assert all(re.fullmatch(r"[a-z]{2,3}(?:-[A-Z]{2})?", language) and isinstance(name, str) and 0 < len(name.strip()) <= 256
                       for language, name in row["names"].items()), (source_id, record_id)
            row_scopes = row["regions"]
            assert isinstance(row_scopes, list) and len(row_scopes) == len(set(row_scopes)), (source_id, record_id)
            assert set(row_scopes) <= set(scopes) and type(row["nationwide"]) is bool, (source_id, record_id)
            if profile["requiresRegion"]:
                assert row_scopes and (not row["nationwide"] or set(row_scopes) == set(scopes)), (source_id, record_id)
            else:
                assert row["nationwide"] == (not row_scopes), (source_id, record_id)
            assert isinstance(row["sourceIds"], list) and row["sourceIds"] and len(row["sourceIds"]) == len(set(row["sourceIds"])), (source_id, record_id)
            assert set(row["sourceIds"]) <= evidence_ids, (source_id, record_id)
        assert represented_years == set(years), (source_id, "Each advertised year needs dated facts")
        for scope, certified in calendar["publicCoverage"].items():
            for year in certified:
                assert any(row["providerType"] == "Public" and (row["nationwide"] or scope in row["regions"])
                           and row["von"] <= f"{year}-12-31" and row["bis"] >= f"{year}-01-01"
                           for row in calendar["entries"]), (source_id, scope, year)
    policy_keys = set()
    for policy in source["policies"]:
        country, art, source_ids = policy["country"], policy["art"], policy["sources"]
        assert (country, art) not in policy_keys, (country, art)
        policy_keys.add((country, art))
        assert isinstance(source_ids, list) and source_ids and len(source_ids) == len(set(source_ids)), (country, art)
        for source_id in source_ids:
            assert identifier(source_id) and source_id in source["sources"], (country, art, source_id)
            profile = source["sources"][source_id]
            assert (profile["country"], profile["art"]) == (country, art), source_id
        # Until requests carry a school-scope selector, ordered alternatives
        # must be equivalent in scope wherever they can answer the same request.
        # Disjoint regions/years and disabled candidates remain admissible.
        if art == "school-holiday":
            active = [(sid, source["sources"][sid]) for sid in source_ids
                      if source["sources"][sid]["status"] == "verified"]
            for index, (left_id, left) in enumerate(active):
                for right_id, right in active[index + 1:]:
                    if left["scope"] == right["scope"]:
                        continue
                    years = set(left["years"]) & set(right["years"])
                    regions = set(left["regions"]) & set(right["regions"])
                    national_request = not left["requiresRegion"] and not right["requiresRegion"]
                    assert not years or not (regions or national_request), (
                        country, art, left_id, right_id,
                        "Overlapping exclusive school scopes require an explicit selector")
    # A school calendar may use named school districts that are not public
    # provider subdivisions. Only this explicit, reviewed one-hop mapping may
    # change an online public-holiday query. It never changes school identity.
    aliases = source.get("publicRegionAliases", {})
    assert isinstance(aliases, dict), "publicRegionAliases"
    selected = {sid for policy in source["policies"] for sid in policy["sources"]}
    for country, mappings in aliases.items():
        assert country in known_countries and isinstance(mappings, dict) and mappings, country
        regions = {region for sid in selected if source["sources"][sid]["country"] == country
                   for region in source["sources"][sid]["regions"]}
        for region, target in mappings.items():
            assert region in regions and isinstance(target, str), (country, region)
            assert re.fullmatch(re.escape(country) + r"-[A-Z0-9-]{1,60}", target), (country, region, target)
            assert target != region and target not in mappings, (country, region, "No alias chains")
    return source


def validated_catalog():
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    assert source["schemaVersion"] == 2 and isinstance(source["countries"], dict)
    count = 0
    for country, calendar in source["countries"].items():
        assert re.fullmatch(r"[A-Z]{2}", country), country
        regions = calendar["regions"]
        assert isinstance(regions, list) and len(regions) == len(set(regions))
        assert all(re.fullmatch(re.escape(country) + r"-[A-Z0-9-]{1,60}", code) for code in regions)
        assert type(calendar.get("allowAllRegions", True)) is bool
        for kind in ("public", "school"):
            years = calendar[kind + "Years"]
            assert isinstance(years, list) and years == sorted(set(years)), (country, kind)
            assert all(type(year) is int and 1900 <= year <= 2200 for year in years)
            # Available positive dates are independent from permission to replace
            # an existing complete calendar. No implicit country/region fallback.
            coverage = calendar[kind + "Coverage"]
            assert isinstance(coverage, dict)
            for scope, certified in coverage.items():
                assert scope == "" or scope in regions, (country, scope)
                assert isinstance(certified, list) and certified == sorted(set(certified))
                assert set(certified) <= set(years)
                for year in certified:
                    assert any(row["art"] == kind + "-holiday" and
                        row["providerType"] == ("Public" if kind == "public" else "School") and
                        row["temporalScope"] == "FullDay" and
                        (row["nationwide"] or scope in row["regions"]) and
                        row["von"] <= f"{year}-12-31" and row["bis"] >= f"{year}-01-01"
                        for row in calendar["entries"]), (country, scope, year)
        assert calendar["sources"] and all(item["url"].startswith(("https://", "http://publication.pravo.gov.ru/"))
                                           and len(item["sha256"]) == 64 for item in calendar["sources"])
        seen = set()
        for row in calendar["entries"]:
            start, end = dt.date.fromisoformat(row["von"]), dt.date.fromisoformat(row["bis"])
            assert row["country"] == country and start <= end
            available = calendar["schoolYears" if row["art"] == "school-holiday" else "publicYears"]
            assert any(start <= dt.date(y, 12, 31) and end >= dt.date(y, 1, 1) for y in available)
            assert row["name"].strip() and row["art"] in ("public-holiday", "school-holiday")
            assert row["providerType"] in (("Public", "Bank", "Optional", "Observance") if row["art"] == "public-holiday"
                                           else ("School", "BackToSchool", "EndOfLessons"))
            assert row["temporalScope"] in ("FullDay", "HalfDay", "PartDay")
            if row["temporalScope"] == "PartDay":
                assert row["comment"].strip() and row["von"] == row["bis"]
                # A school may publish "three hours early" or "morning only"
                # without a common clock time. Keep that partial-day information
                # without inventing times or promoting it to a full closure.
                relative_school_day = (row["art"] == "school-holiday" and row["providerType"] == "School"
                                       and "startTime" not in row and "endTime" not in row)
                if not relative_school_day:
                    assert row.get("startTime") and row.get("endTime")
                    assert re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", row["startTime"])
                    assert re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]|24:00", row["endTime"])
                    assert row["startTime"] < row["endTime"]
            assert isinstance(row["nationwide"], bool) and isinstance(row["comment"], str) and len(row["comment"]) <= 4096
            assert isinstance(row["regions"], list) and set(row["regions"]) <= set(calendar["regions"])
            assert row["nationwide"] == (not row["regions"])
            identity = json.dumps(row, ensure_ascii=False, sort_keys=True)
            assert identity not in seen, (country, row["von"], row["name"])
            seen.add(identity)
            count += 1
        assert all(any(row["art"] == "public-holiday" and row["von"] <= f"{year}-12-31" and row["bis"] >= f"{year}-01-01"
                       for row in calendar["entries"]) for year in calendar["publicYears"])
        for value in calendar.get("workingDays", []):
            assert dt.date.fromisoformat(value).isoformat() == value
            assert not any(row["art"] == "public-holiday" and row["providerType"] == "Public" and
                           row["nationwide"] and row["von"] <= value <= row["bis"] for row in calendar["entries"])
    return source, count


def replace_provider_region_row(text, code, replacement, allowed_regions, *, preserve_existing=False):
    """Replace the whole country row, including existing multiline region lists.

    A limited source is not an authoritative inventory of selectable regions.
    When routing is introduced, retain every existing selection; the independent
    provider registry can describe more regions than the routed source covers.
    """
    pattern = r'^    \{ code: "' + re.escape(code) + r'", name: msgid\([^\n]*(?:\n      [^\n]*)*'
    matches = list(re.finditer(pattern, text, flags=re.MULTILINE))
    assert len(matches) == 1, (code, "Country row count", len(matches))
    match = matches[0]
    original = match.group()
    assert original.rstrip().endswith("},"), (code, "Incomplete country row")
    if preserve_existing:
        # Country rows contain only literal region/name pairs; translated names
        # can use msgid("..."). Fail closed if that grammar changes.
        quoted = r'"(?:[^"\\]|\\.)*"'
        pair = r'\[\s*' + quoted + r'\s*,\s*(?:' + quoted + r'|msgid\(\s*' + quoted + r'\s*\))\s*\]'
        field = re.search(r'\bregionen:\s*\[\s*(' + pair + r'(?:\s*,\s*' + pair +
                          r')*\s*,?)?\s*\]\s*(?=,|\})', original)
        assert field is not None, (code, "Unreadable existing region list")
        existing = {json.loads(value) for value in re.findall(
            r'\[\s*(' + quoted + r')\s*,', field.group(1) or "")}
        missing = existing - set(allowed_regions)
        assert not missing, (code, "Routed source would remove existing regions; provide an independent region registry",
                             sorted(missing))
    return text[:match.start()] + replacement + text[match.end():]


def generated_files(catalog):
    # Keep provenance in every edition; package-time projection has no network dependency.
    data = json.dumps(catalog, ensure_ascii=False, separators=(",", ":"))
    digest = hashlib.sha256(data.encode("utf-8")).hexdigest()
    notice = f"Generated from contracts/holiday-official-catalog.json; SHA-256 {digest}. Do not edit."
    regions = {code: profile["regions"] for code, profile in catalog["countries"].items()}
    exclusive = [code for code, profile in catalog["countries"].items() if profile.get("allowAllRegions") is False]
    quoted = lambda values: ", ".join(json.dumps(value, ensure_ascii=False) for value in values)
    cs_regions = "\n".join('        [' + json.dumps(code) + '] = [' + quoted(scopes) + '],'
                           for code, scopes in regions.items())
    swift_regions = ",\n".join('        ' + json.dumps(code) + ': [' + quoted(scopes) + ']'
                              for code, scopes in regions.items())
    kotlin_regions = ",\n".join('        ' + json.dumps(code) + ' to setOf(' + quoted(scopes) + ')'
                               for code, scopes in regions.items())
    provider = json.loads(PROVIDER_REGIONS_SOURCE.read_text(encoding="utf-8"))
    assert provider["schemaVersion"] == 1
    notice += "; provider regions: contracts/holiday-provider-regions.json; SHA-256 " + hashlib.sha256(PROVIDER_REGIONS_SOURCE.read_bytes()).hexdigest()
    routing = validated_routing(catalog, provider)
    provider_countries = dict(provider["countries"])
    # A routed country may still use the online provider for another kind.
    # Its concrete selections must also survive native setup normalization.
    # This does not add it to the exclusive/official-country registry.
    selected_sources = {source_id for policy in routing["policies"] for source_id in policy["sources"]}
    for source_id, profile in routing["sources"].items():
        code = profile["country"]
        if source_id not in selected_sources or not profile["requiresRegion"] or code in regions:
            continue
        if code not in provider_countries:
            provider_countries[code] = {
                "displayName": profile["calendar"]["displayName"],
                "regions": profile["regions"], "regionNames": profile["regionNames"],
                "regionParents": profile["regionParents"],
            }
        else:
            existing = provider_countries[code]
            assert set(profile["regions"]) <= set(existing["regions"]), (source_id, "Provide one independent region registry for disjoint profiles")
            for scope in profile["regions"]:
                assert profile["regionNames"][scope] == existing["regionNames"][scope], (source_id, scope)
                assert profile["regionParents"][scope] == existing["regionParents"][scope], (source_id, scope)
    assert not (set(provider_countries) & set(regions))
    provider_regions, provider_names = {}, {}
    for code, profile in provider_countries.items():
        codes = profile["regions"]
        assert codes and len(codes) == len(set(codes))
        assert all(re.fullmatch(re.escape(code) + r"-[A-Z0-9-]{1,60}", scope) for scope in codes)
        assert set(profile["regionNames"]) == set(codes) == set(profile["regionParents"])
        for scope, parents in profile["regionParents"].items():
            assert scope not in parents and len(parents) == len(set(parents)) and set(parents) <= set(codes)
            assert all(scope not in profile["regionParents"][parent] for parent in parents)
        provider_regions[code] = codes
        provider_names[code] = [(scope, profile["regionNames"][scope]["en"]) for scope in codes]
    routing_data = json.dumps(routing, ensure_ascii=False, separators=(",", ":"))
    notice += "; source routing: contracts/holiday-source-routing.json; SHA-256 " + hashlib.sha256(ROUTING_SOURCE.read_bytes()).hexdigest()
    cs_provider_regions = "\n".join('        [' + json.dumps(code) + '] = [' + quoted(scopes) + '],'
                                   for code, scopes in provider_regions.items())
    cs_provider_names = "\n".join('        [' + json.dumps(code) + '] = [' + ', '.join(
        '(' + json.dumps(scope) + ', ' + json.dumps(name, ensure_ascii=False) + ')'
        for scope, name in names) + '],' for code, names in provider_names.items())
    swift_provider_regions = ",\n".join('        ' + json.dumps(code) + ': [' + quoted(scopes) + ']'
                                       for code, scopes in provider_regions.items())
    kotlin_provider_regions = ",\n".join('        ' + json.dumps(code) + ' to setOf(' + quoted(scopes) + ')'
                                        for code, scopes in provider_regions.items())
    assert all('"""' not in value and '#"' not in value for value in (data, routing_data))
    kotlin_parts = []
    # JVM modified-UTF-8 constants have a 65535-byte limit. Small chunks also
    # make Cyrillic/non-BMP source additions safe without raising that limit.
    for offset in range(0, len(data), 6000):
        part = json.dumps(data[offset:offset + 6000], ensure_ascii=False).replace("$", "\\$")
        kotlin_parts.append('        append(' + part + ')')
    kotlin_routing_parts = []
    for offset in range(0, len(routing_data), 6000):
        part = json.dumps(routing_data[offset:offset + 6000], ensure_ascii=False).replace("$", "\\$")
        kotlin_routing_parts.append('        append(' + part + ')')
    files = {
        "magnolie-organizer/bin/magnolie_holiday_catalog_data.py":
            "# " + notice + "\nCOUNTRY_REGIONS = " + repr(regions) + "\nEXCLUSIVE_COUNTRIES = frozenset("
            + repr(exclusive) + ")\nPROVIDER_REGIONS = " + repr(provider_regions)
            + "\nPROVIDER_REGION_NAMES = " + repr(provider_names)
            + "\nCATALOG_JSON = " + repr(data) + "\nROUTING_JSON = " + repr(routing_data) + "\n",
        "magnolie-organizer-windows/OfficialHolidayCatalogData.Generated.cs":
            "// " + notice + "\nnamespace MagnolieOrganizer.Windows;\ninternal static class OfficialHolidayCatalogData\n{\n"
            + "    internal static readonly System.Collections.Generic.Dictionary<string, string[]> Regions = new()\n    {\n"
            + cs_regions + "\n    };\n    internal static readonly System.Collections.Generic.HashSet<string> ExclusiveCountries = ["
            + quoted(exclusive) + "];\n"
            + "    internal static readonly System.Collections.Generic.Dictionary<string, string[]> ProviderRegions = new()\n    {\n"
            + cs_provider_regions + "\n    };\n"
            + "    internal static readonly System.Collections.Generic.Dictionary<string, (string Code, string Name)[]> ProviderRegionNames = new()\n    {\n"
            + cs_provider_names + "\n    };\n"
            + '    internal const string Json = """\n' + data + '\n""";\n'
            + '    internal const string RoutingJson = """\n' + routing_data + '\n""";\n}\n',
        "Magnolie-Organizer-macOS-Beta/Sources/BetaCore/OfficialHolidayCatalogData.generated.swift":
            "// " + notice + "\nenum OfficialHolidayCatalogData {\n    static let regions: [String: Set<String>] = [\n"
            + swift_regions + "\n    ]\n    static let exclusiveCountries: Set<String> = [" + quoted(exclusive)
            + "]\n    static let providerRegions: [String: Set<String>] = [\n" + swift_provider_regions
            + "]\n    static let json = #\"\"\"\n"
            + data + '\n"""#\n'
            + '    static let routingJson = #"""\n' + routing_data + '\n"""#\n}\n',
        "Magnolie-Organizer-Android-Tablet-Beta/app/src/main/java/io/gitlab/maik3531/magnolietabletbeta/OfficialHolidayCatalogData.kt":
            "// " + notice + "\npackage io.gitlab.maik3531.magnolietabletbeta\n\ninternal object OfficialHolidayCatalogData {\n"
            + "    val regions: Map<String, Set<String>> = mapOf(\n" + kotlin_regions + "\n    )\n"
            + "    val exclusiveCountries: Set<String> = setOf(" + quoted(exclusive) + ")\n"
            + "    val providerRegions: Map<String, Set<String>> = mapOf(\n" + kotlin_provider_regions + "\n    )\n"
            + "    val json: String = buildString {\n" + "\n".join(kotlin_parts) + "\n    }\n"
            + "    val routingJson: String = buildString {\n" + "\n".join(kotlin_routing_parts) + "\n    }\n}\n",
    }
    # Embed the small, presentation-only registry in each existing application
    # script. Mac/Tablet project those scripts through their normal build path.
    # The full dated catalog stays native; no extra browser fetch is introduced.
    web_rows, python_rows, cs_rows = [], [], []
    for code, profile in catalog["countries"].items():
        name = profile["displayName"]
        assert isinstance(name, str) and 0 < len(name) <= 128
        metadata = {
            "quelle": profile["sourceLabel"],
            "jahre": sorted(set(profile["publicYears"]) | set(profile["schoolYears"])),
            "ferienArt": "published" if profile["schoolYears"] else "local",
            "national": profile.get("nationalOnly", False),
            "allowAllRegions": profile.get("allowAllRegions", True),
            "official": True,
            "regionNames": profile.get("regionNames", {}),
            "arbeitstage": profile.get("workingDays", []),
            "coverageStatus": profile.get("coverageStatus", "partial"),
            "publicCoverage": profile["publicCoverage"],
            "schoolCoverage": profile["schoolCoverage"],
        }
        for key in ("sourceNoticeMaps", "scopeNoticeMaps", "noticeMaps", "statusNoticeMaps", "scopeNameMaps", "statusValidUntil"):
            if key in profile:
                metadata[key] = profile[key]
        region_list = ", ".join("[" + json.dumps(scope) + ", msgid(" +
            json.dumps(profile.get("regionNames", {}).get(scope, {}).get("en", scope), ensure_ascii=False) + ")]"
            for scope in profile["regions"])
        fields = json.dumps(metadata, ensure_ascii=False, separators=(",", ":"))[1:-1]
        web_rows.append('    { code: ' + json.dumps(code) + ', name: msgid(' + json.dumps(name, ensure_ascii=False)
                        + '), regionen: [' + region_list + '], ' + fields + ' },')
        python_rows.append('    (' + json.dumps(code) + ', ' + json.dumps(name, ensure_ascii=False) + '),')
        cs_rows.append('        new(' + json.dumps(code) + ', ' + json.dumps(name, ensure_ascii=False) + '),')
    for relative, prefix, rows in [
        ("magnolie-organizer/web/anwendung.js", "    //", web_rows),
        ("magnolie-organizer-windows/app/web/anwendung.js", "    //", web_rows),
        ("magnolie-organizer/bin/magnolie_setup_ui.py", "    #", python_rows),
        ("magnolie-organizer-windows/FirstRunSetupForm.cs", "        //", cs_rows),
    ]:
        text = (ROOT / relative).read_text(encoding="utf-8")
        start = prefix + " BEGIN GENERATED OFFICIAL CALENDAR COUNTRIES"
        end = prefix + " END GENERATED OFFICIAL CALENDAR COUNTRIES"
        assert text.count(start) == text.count(end) == 1, relative
        before, rest = text.split(start)
        _, after = rest.split(end)
        files[relative] = before + start + "\n" + "\n".join(rows) + "\n" + end + after
    routed_region_countries = {profile["country"] for source_id, profile in routing["sources"].items()
                               if source_id in selected_sources and profile["requiresRegion"]}
    for relative in ("magnolie-organizer/web/anwendung.js", "magnolie-organizer-windows/app/web/anwendung.js"):
        for code, profile in provider_countries.items():
            fields = {"providerRegions": True, "allowAllRegions": False,
                      "regionNames": profile["regionNames"], "regionParents": profile["regionParents"]}
            for routed in routing["sources"].values():
                if routed["country"] == code and routed.get("sourceNoticeMaps"):
                    fields["sourceNoticeMaps"] = routed["sourceNoticeMaps"]
                    fields["quelle"] = "OpenHolidays (public holidays) / " + routed["name"] + " (general school calendar)"
                    fields["schoolCoverage"] = {}
                    if routed.get("scopeNoticeMaps"):
                        fields["scopeNoticeMaps"] = routed["scopeNoticeMaps"]
            row = '    { code: ' + json.dumps(code) + ', name: msgid(' + json.dumps(profile["displayName"]) + "), regionen: "
            row += json.dumps(provider_names[code], ensure_ascii=False, separators=(",", ":")) + ', '
            row += json.dumps(fields, ensure_ascii=False, separators=(",", ":"))[1:-1] + ' },'
            files[relative] = replace_provider_region_row(
                files[relative], code, row, provider_regions[code],
                preserve_existing=code in routed_region_countries)
        # The browser receives source selection metadata, never the dated
        # calendar or a second country registry. Runtime imports stay native.
        source_metadata = {source_id: {key: profile[key] for key in (
            "name", "url", "provider", "country", "art", "status", "revision", "reviewedOn",
            "requiresRegion", "regions", "years", "scope")}
            for source_id, profile in routing["sources"].items()}
        metadata = {"schemaVersion": routing["schemaVersion"], "sources": source_metadata, "policies": routing["policies"],
                    "publicRegionAliases": routing.get("publicRegionAliases", {})}
        start = "  // BEGIN GENERATED HOLIDAY SOURCE ROUTING"
        end = "  // END GENERATED HOLIDAY SOURCE ROUTING"
        block = start + "\n  const holidaySourceRouting = Object.freeze(" + json.dumps(
            metadata, ensure_ascii=False, separators=(",", ":")) + ");\n" + end
        text = files[relative]
        if start in text or end in text:
            assert text.count(start) == text.count(end) == 1, relative
            before, rest = text.split(start)
            _, after = rest.split(end)
            files[relative] = before + block + after
        else:
            marker = "  const LAENDER = ["
            assert text.count(marker) == 1, relative
            files[relative] = text.replace(marker, block + "\n\n" + marker, 1)
    # Decorative feast identities are deliberately separate from employment
    # calendars. Names, provider types and substitute days cannot select a motif.
    festivals = json.loads(FESTIVAL_SOURCE.read_text(encoding="utf-8"))
    assert festivals["schemaVersion"] == 1
    identities = festivals["identities"]
    assert set(identities) == {"christmas", "christmas-eve"}
    assert all(value["motif"] == "santa" for value in identities.values())
    evidence = {row["id"] for row in festivals["sources"]}
    assert len(evidence) == len(festivals["sources"])
    assert all(row["url"].startswith("https://") for row in festivals["sources"])
    known_countries = set(re.findall(r'code: "([A-Z]{2})", name: msgid',
                                    files["magnolie-organizer/web/anwendung.js"]))
    seen = set()
    rules = []
    for rule in festivals["rules"]:
        assert rule["festivalId"] in identities
        assert rule["countries"] and len(rule["countries"]) == len(set(rule["countries"]))
        assert set(rule["countries"]) <= known_countries
        assert rule["sourceIds"] and set(rule["sourceIds"]) <= evidence
        assert type(rule["fromYear"]) is int and type(rule["toYear"]) is int
        assert 1900 <= rule["fromYear"] <= rule["toYear"] <= 2099
        assert type(rule["month"]) is int and type(rule["day"]) is int
        dt.date(2001, rule["month"], rule["day"])
        scopes = rule.get("regions", [])
        assert isinstance(scopes, list) and len(scopes) == len(set(scopes))
        if scopes:
            assert len(rule["countries"]) == 1
            assert set(scopes) <= set(regions[rule["countries"][0]])
        for country in rule["countries"]:
            for scope in scopes or [""]:
                for year in range(rule["fromYear"], rule["toYear"] + 1):
                    key = (country, scope, year, rule["month"], rule["day"])
                    assert key not in seen, key
                    seen.add(key)
        rules.append({key: rule[key] for key in
                      ("countries", "festivalId", "month", "day", "fromYear", "toYear")}
                     | {"regions": scopes})
    festival_digest = hashlib.sha256(FESTIVAL_SOURCE.read_bytes()).hexdigest()
    festival_lines = ["  // Source: contracts/holiday-festival-identities.json; SHA-256 " + festival_digest,
                      "  const sharedFestivalMotifs = Object.freeze(" + json.dumps(
                          {key: value["motif"] for key, value in identities.items()}, separators=(",", ":")) + ");",
                      "  const sharedFestivalRules = Object.freeze(["]
    festival_lines += ["    Object.freeze(" + json.dumps(row, separators=(",", ":")) + ")," for row in rules]
    festival_lines.append("  ]);")
    # Independent cultural evidence: no public-holiday response is an input to
    # these motifs. Explicit dates preserve the two Easter calendar traditions.
    culture = json.loads(CULTURE_SOURCE.read_text(encoding="utf-8"))
    assert culture["schemaVersion"] == 1
    assert culture["festivalIdentity"]["id"] == "easter" and culture["festivalIdentity"]["motif"] == "eggs"
    assert culture["unchangedChristmasRegistry"]["sha256"] == festival_digest
    culture_evidence = {row["id"] for row in culture["sources"]}
    assert len(culture_evidence) == len(culture["sources"])
    assert all(row["url"].startswith("https://") and re.fullmatch(r"[0-9a-f]{64}", row["sha256"])
               for row in culture["sources"])
    culture_rows = {}
    culture_parents = {}
    for kind in ("easter", "advent"):
        result = []
        for rule in culture[kind + "Rules"]:
            assert rule["festivalId"] == kind
            assert rule["countries"] and len(rule["countries"]) == len(set(rule["countries"]))
            assert set(rule["countries"]) <= known_countries
            assert type(rule["fromYear"]) is int and type(rule["toYear"]) is int
            assert 1900 <= rule["fromYear"] <= rule["toYear"] <= 2099
            assert rule["sourceIds"] and set(rule["sourceIds"]) <= culture_evidence
            scopes = rule["regions"]
            assert isinstance(scopes, list) and len(scopes) == len(set(scopes))
            if scopes:
                assert len(rule["countries"]) == 1
                country = rule["countries"][0]
                known_scopes = set(regions.get(country, [])) | set(provider_regions.get(country, []))
                assert set(scopes) <= known_scopes
                if country in provider_countries:
                    culture_parents[country] = provider_countries[country]["regionParents"]
            output = {key: rule[key] for key in ("countries", "regions", "festivalId", "fromYear", "toYear")}
            years = set(map(str, range(rule["fromYear"], rule["toYear"] + 1)))
            if kind == "easter":
                assert rule["calendar"] in ("western", "orthodox")
                assert set(rule["dates"]) == years
                assert rule["dayOffsets"] and all(type(x) is int and x in (0, 1) for x in rule["dayOffsets"])
                for year, value in rule["dates"].items():
                    day = dt.date.fromisoformat(value)
                    assert str(day.year) == year and day.weekday() == 6
                output.update({key: rule[key] for key in ("calendar", "dates", "dayOffsets")})
            else:
                assert rule["dateRule"] == "four-sundays-strictly-before-december-25"
                assert set(rule["firstSundays"]) == years
                for year, value in rule["firstSundays"].items():
                    day = dt.date.fromisoformat(value)
                    assert str(day.year) == year and day.weekday() == 6
                    assert dt.date(day.year, 11, 27) <= day <= dt.date(day.year, 12, 3)
            result.append(output)
        culture_rows[kind] = result
    assert culture["preserveLegacyAdvent"]["countries"] == ["DE", "AT"]
    assert culture["preserveLegacyAdvent"]["fromYear"] == 1950
    festival_lines += ["  // Independent source: contracts/holiday-cultural-calendar.json; SHA-256 "
                      + hashlib.sha256(CULTURE_SOURCE.read_bytes()).hexdigest()]
    for name, value in (("culturalEasterRules", culture_rows["easter"]),
                        ("culturalAdventRules", culture_rows["advent"]),
                        ("culturalRegionParents", culture_parents)):
        festival_lines.append("  const " + name + " = Object.freeze(" +
                              json.dumps(value, ensure_ascii=False, separators=(",", ":")) + ");")
    for relative in ("magnolie-organizer/web/appearance.js", "magnolie-organizer-windows/app/web/appearance.js"):
        text = (ROOT / relative).read_text(encoding="utf-8")
        start, end = "  // BEGIN GENERATED FESTIVAL IDENTITIES", "  // END GENERATED FESTIVAL IDENTITIES"
        assert text.count(start) == text.count(end) == 1, relative
        before, rest = text.split(start)
        _, after = rest.split(end)
        files[relative] = before + start + "\n" + "\n".join(festival_lines) + "\n" + end + after
    return files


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
                      "generatedFiles": 10, "checkOnly": args.check}))


if __name__ == "__main__":
    main()
