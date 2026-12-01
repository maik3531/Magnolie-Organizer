"""Refs #860: bounded official calendars with explicit country/region coverage."""
from datetime import date
import json
import re
from magnolie_holiday_catalog_data import COUNTRY_REGIONS, EXCLUSIVE_COUNTRIES

_COUNTRIES = frozenset(COUNTRY_REGIONS)
_TYPES = {"public-holiday": {"Public", "Bank", "Optional", "Observance"},
          "school-holiday": {"School", "BackToSchool", "EndOfLessons"}}


def official_holidays(country, targets, years, include_school, language="EN", translate=lambda text: text,
                      *, calendar=None, expected_regions=None, only_kind=None, source=None):
    """Return None only for countries served by the existing online adapter.

    A catalog country with an absent year never falls back to another provider.
    Positive school rows are independent from certified full-year coverage.
    """
    if calendar is None and country not in _COUNTRIES:
        return None
    from magnolie_holiday_catalog_data import CATALOG_JSON

    def require(condition):
        if not condition:
            raise RuntimeError(translate("The holiday service returned an unreadable response."))

    try:
        catalog = json.loads(CATALOG_JSON)
    except (TypeError, ValueError) as error:
        raise RuntimeError(translate("The holiday service returned an unreadable response.")) from error
    require(isinstance(catalog, dict) and type(catalog.get("schemaVersion")) is int
            and catalog["schemaVersion"] == 2 and isinstance(catalog.get("countries"), dict))
    data = calendar if calendar is not None else catalog["countries"].get(country)
    require(isinstance(data, dict))
    known_regions = data.get("regions")
    require(isinstance(known_regions, list) and all(isinstance(code, str)
            and re.fullmatch(re.escape(country) + r"-[A-Z0-9-]{1,60}", code) for code in known_regions))
    require(set(known_regions) == set(expected_regions if expected_regions is not None else COUNTRY_REGIONS[country]))
    if country in EXCLUSIVE_COUNTRIES and len({code for code, _ in targets}) > 1:
        raise RuntimeError(translate("School holidays are not available for this region."))
    for code, _name in targets:
        if code and code not in known_regions:
            raise RuntimeError(translate("School holidays are not available for this region."))
    coverage_years = {}
    for kind, prefix in (("public-holiday", "public"), ("school-holiday", "school")):
        available = data.get(prefix + "Years")
        require(isinstance(available, list) and all(type(year) is int and 1900 <= year <= 2200 for year in available))
        value = data.get(prefix + "Coverage")
        require(isinstance(value, dict))
        scopes = {}
        for code, certified in value.items():
            require((code == "" or code in known_regions) and isinstance(certified, list)
                    and all(type(year) is int and year in available for year in certified))
            scopes[code] = set(certified)
        coverage_years[kind] = scopes
    raw_entries = data.get("entries")
    require(isinstance(raw_entries, list))
    language = re.split(r"[-_.@]", str(language).strip())[0].upper()
    if language == "SYSTEM":
        language = "DE"

    def localized(item, singular, plural):
        value = item.get(singular)
        require(isinstance(value, str) and len(value) <= 4096)
        if plural in item:
            translations = item[plural]
            require(isinstance(translations, dict) and all(isinstance(code, str)
                    and isinstance(text, str) and len(text) <= 4096 for code, text in translations.items()))
            choices = {code.upper(): text for code, text in translations.items()}
            value = choices.get(language) or choices.get("EN") or value
        return value

    groups = {}
    for item in raw_entries:
        require(isinstance(item, dict))
        require(item.get("country") == country)
        start, end = item.get("von"), item.get("bis")
        require(isinstance(start, str) and isinstance(end, str)
                and re.fullmatch(r"\d{4}-\d{2}-\d{2}", start) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", end))
        try:
            require(date.fromisoformat(end) >= date.fromisoformat(start))
        except ValueError as error:
            raise RuntimeError(translate("The holiday service returned an unreadable response.")) from error
        kind = item.get("art")
        require(isinstance(kind, str) and kind in _TYPES
                and isinstance(item.get("providerType"), str) and item["providerType"] in _TYPES[kind]
                and isinstance(item.get("temporalScope"), str) and item["temporalScope"] in {"FullDay", "HalfDay", "PartDay"})
        nationwide, regions = item.get("nationwide"), item.get("regions")
        require(type(nationwide) is bool and isinstance(regions, list)
                and all(isinstance(code, str) and code in known_regions for code in regions)
                and ((nationwide and (not regions or source is not None and source.get("requiresRegion")
                        and set(regions) == set(known_regions))) or (not nationwide and bool(regions))))
        name, comment = localized(item, "name", "names"), localized(item, "comment", "comments")
        require(bool(name.strip()))
        if (only_kind is not None and kind != only_kind
                or kind == "school-holiday" and not include_school
                or not any(start <= f"{year}-12-31" and end >= f"{year}-01-01" for year in years)):
            continue
        selected = [(code, label) for code, label in targets if not code or nationwide or code in regions]
        if not selected:
            continue
        provenance = {}
        if source is not None:
            record_id = item.get("sourceRecordId")
            require(isinstance(record_id, str) and re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", record_id))
            provenance = {"sourceId": source["id"], "sourceRevision": source["revision"],
                          "sourceRecordId": record_id, "sourceScope": source["scope"]}
            # A school source is applicable to the selected regional school
            # scope, even when the published date is common to every region.
            if source.get("requiresRegion"):
                require(len(selected) == 1 and bool(selected[0][0]))
                nationwide, regions = False, [selected[0][0]]
        identity = (start, end, name, kind, item["providerType"], item["temporalScope"], comment, nationwide,
                    tuple(provenance.items()))
        group = groups.setdefault(identity, {"von": start, "bis": end, "name": name, "art": kind,
            "providerType": item["providerType"], "temporalScope": item["temporalScope"], "comment": comment,
            "country": country, "nationwide": nationwide, "regions": set(), "codes": set(), "labels": set(), **provenance})
        group["regions"].update(regions)
        group["codes"].update(code for code, _label in selected if code)
        group["labels"].update(label for _code, label in selected if label)
    entries = []
    for group in groups.values():
        group["regions"] = sorted(group["regions"])
        group["region"] = ",".join(sorted(group.pop("codes")))
        group["regionName"] = ", ".join(sorted(group.pop("labels")))
        entries.append(group)
    coverage = []
    for code, _label in dict.fromkeys(targets):
        # Only explicit scope/year certification permits replacement. Positive
        # partial dates, observances and available-year labels grant no authority.
        for kind, by_scope in coverage_years.items():
            if only_kind is not None and kind != only_kind or kind == "school-holiday" and not include_school:
                continue
            for year in years:
                if year in by_scope.get(code, set()):
                    scope = {"country": country, "region": code, "art": kind,
                             "von": f"{year}-01-01", "bis": f"{year}-12-31"}
                    if scope not in coverage:
                        coverage.append(scope)
    return {"feiertage": sorted(entries, key=lambda entry: (entry["von"], entry["name"])),
            "abrufbereiche": coverage, "jahre": list(years)}


def routed_holidays(country, targets, years, include_school, language="EN",
                    translate=lambda text: text, *, routing_json=None):
    """Select reviewed data per type/region/year without granting fallback trust.

    A policy manages its data type even where no candidate has been approved.
    Those gaps remain explicit; they never silently fall through to the old API.
    Existing catalog countries and unconfigured online types retain their paths.
    """
    from magnolie_holiday_catalog_data import ROUTING_JSON

    def require(condition):
        if not condition:
            raise RuntimeError(translate("The holiday service returned an unreadable response."))

    try:
        routing = json.loads(ROUTING_JSON if routing_json is None else routing_json)
    except (TypeError, ValueError) as error:
        raise RuntimeError(translate("The holiday service returned an unreadable response.")) from error
    require(isinstance(routing, dict) and type(routing.get("schemaVersion")) is int
            and routing["schemaVersion"] == 1 and isinstance(routing.get("sources"), dict)
            and isinstance(routing.get("policies"), list))
    sources = routing["sources"]
    aliases = routing.get("publicRegionAliases", {})
    require(isinstance(aliases, dict))
    for alias_country, mappings in aliases.items():
        require(isinstance(alias_country, str) and re.fullmatch(r"[A-Z]{2}", alias_country)
                and isinstance(mappings, dict))
        for selected, public_region in mappings.items():
            require(isinstance(selected, str) and isinstance(public_region, str)
                    and re.fullmatch(re.escape(alias_country) + r"-[A-Z0-9-]{1,60}", selected)
                    and re.fullmatch(re.escape(alias_country) + r"-[A-Z0-9-]{1,60}", public_region)
                    and selected != public_region and public_region not in mappings)
    managed, rows, coverage, states = set(), [], [], []
    managed_scopes, regional_kinds = set(), set()
    seen_policies = set()
    for policy in routing["policies"]:
        require(isinstance(policy, dict) and isinstance(policy.get("country"), str)
                and policy.get("art") in _TYPES and isinstance(policy.get("sources"), list)
                and all(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", value)
                        and value in sources for value in policy["sources"]))
        policy_key = (policy["country"], policy["art"])
        require(policy_key not in seen_policies)
        seen_policies.add(policy_key)
        if policy["country"] != country:
            continue
        kind = policy["art"]
        # Ownership is independent of the currently eligible source and year.
        # A partial school policy also owns (and blocks) the ambiguous national
        # request; an unselected region is not permission for a bulk fallback.
        regional = "managedRegions" in policy
        owned = policy.get("managedRegions")
        if regional:
            require(kind == "school-holiday" and isinstance(owned, list) and bool(owned)
                    and all(isinstance(value, str) and re.fullmatch(re.escape(country) + r"-[A-Z0-9-]{1,60}", value)
                            for value in owned) and len(owned) == len(set(owned)))
            for source_id in policy["sources"]:
                profile = sources[source_id]
                require(isinstance(profile, dict) and profile.get("requiresRegion") is True
                        and isinstance(profile.get("regions"), list) and bool(profile["regions"])
                        and all(isinstance(value, str) and value in owned for value in profile["regions"]))
            regional_kinds.add(kind)
            managed_scopes.update((kind, code) for code in owned)
            managed_scopes.add((kind, ""))
        else:
            managed.add(kind)
        if kind == "school-holiday" and not include_school:
            continue
        for code, label in targets:
            if regional and code and code not in owned:
                continue
            for year in years:
                chosen = None
                for source_id in policy["sources"]:
                    candidate = sources[source_id]
                    require(isinstance(candidate, dict) and candidate.get("provider") == "official-catalog"
                            and candidate.get("country") == country and candidate.get("art") == kind
                            and candidate.get("status") in {"verified", "blocked", "unverified", "retired"}
                            and isinstance(candidate.get("revision"), str)
                            and re.fullmatch(r"[0-9a-f]{64}", candidate["revision"])
                            and isinstance(candidate.get("regions"), list)
                            and all(isinstance(value, str) and re.fullmatch(re.escape(country) + r"-[A-Z0-9-]{1,60}", value)
                                    for value in candidate["regions"])
                            and isinstance(candidate.get("years"), list)
                            and all(type(value) is int and 1900 <= value <= 2200 for value in candidate["years"])
                            and type(candidate.get("requiresRegion")) is bool
                            and isinstance(candidate.get("scope"), str)
                            and re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", candidate["scope"]))
                    if (candidate["status"] != "verified" or year not in candidate["years"]
                            or code and code not in candidate["regions"]
                            or not code and candidate["requiresRegion"]):
                        continue
                    chosen = dict(candidate, id=source_id)
                    break
                state = {"country": country, "region": code, "art": kind, "year": year,
                         "sourceId": "", "sourceRevision": "", "status": "unavailable", "scope": ""}
                if chosen is not None:
                    require(isinstance(chosen.get("calendar"), dict))
                    result = official_holidays(country, [(code, label)], [year], include_school, language, translate,
                        calendar=chosen["calendar"], expected_regions=chosen["regions"], only_kind=kind, source=chosen)
                    require(isinstance(result, dict))
                    rows.extend(result["feiertage"])
                    coverage.extend(result["abrufbereiche"])
                    state.update(sourceId=chosen["id"], sourceRevision=chosen["revision"],
                                 status="verified" if result["feiertage"] else "unavailable", scope=chosen["scope"])
                states.append(state)
    return {"managedKinds": managed, "managedScopes": managed_scopes, "regionalKinds": regional_kinds,
            "feiertage": rows, "abrufbereiche": coverage, "quellen": states,
            "publicRegionAliases": dict(aliases.get(country, {}))}
