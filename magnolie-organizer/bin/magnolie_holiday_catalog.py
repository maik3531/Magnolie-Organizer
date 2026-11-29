"""Refs #860: bounded official calendars with explicit country/region coverage."""
from datetime import date
import json
import re

_COUNTRIES = frozenset({"US", "GB", "RU", "TR"})
_TYPES = {"public-holiday": {"Public", "Bank", "Optional"},
          "school-holiday": {"School", "BackToSchool", "EndOfLessons"}}


def official_holidays(country, targets, years, include_school, language="EN", translate=lambda text: text):
    """Return None only for countries served by the existing online adapter.

    A catalog country with an absent year never falls back to another provider.
    Positive school rows are independent from certified full-year coverage.
    """
    if country not in _COUNTRIES:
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
            and catalog["schemaVersion"] == 1 and isinstance(catalog.get("countries"), dict))
    data = catalog["countries"].get(country)
    require(isinstance(data, dict))
    known_regions = data.get("regions")
    require(isinstance(known_regions, list) and all(isinstance(code, str)
            and re.fullmatch(re.escape(country) + r"-[A-Z0-9-]{1,60}", code) for code in known_regions))
    for code, _name in targets:
        if code and code not in known_regions:
            raise RuntimeError(translate("School holidays are not available for this region."))
    coverage_years = {}
    for kind, key in (("public-holiday", "publicYears"), ("school-holiday", "schoolYears")):
        value = data.get(key)
        require(isinstance(value, list) and all(type(year) is int and 1900 <= year <= 2200 for year in value))
        coverage_years[kind] = set(value)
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
                and isinstance(item.get("temporalScope"), str) and item["temporalScope"] in {"FullDay", "HalfDay"})
        nationwide, regions = item.get("nationwide"), item.get("regions")
        require(type(nationwide) is bool and isinstance(regions, list)
                and all(isinstance(code, str) and code in known_regions for code in regions)
                and ((nationwide and not regions) or (not nationwide and bool(regions))))
        name, comment = localized(item, "name", "names"), localized(item, "comment", "comments")
        require(bool(name.strip()))
        if (kind == "school-holiday" and not include_school
                or not any(start <= f"{year}-12-31" and end >= f"{year}-01-01" for year in years)):
            continue
        selected = [(code, label) for code, label in targets if not code or nationwide or code in regions]
        if not selected:
            continue
        identity = (start, end, name, kind, item["providerType"], item["temporalScope"], comment, nationwide)
        group = groups.setdefault(identity, {"von": start, "bis": end, "name": name, "art": kind,
            "providerType": item["providerType"], "temporalScope": item["temporalScope"], "comment": comment,
            "country": country, "nationwide": nationwide, "regions": set(), "codes": set(), "labels": set()})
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
        # US/GB are regional catalogs. Country-only positive facts are useful,
        # but cannot certify replacement or whole-day authority for the country.
        if not code and known_regions:
            continue
        for kind, published_years in coverage_years.items():
            if kind == "school-holiday" and not include_school:
                continue
            for year in years:
                if year in published_years:
                    scope = {"country": country, "region": code, "art": kind,
                             "von": f"{year}-01-01", "bis": f"{year}-12-31"}
                    if scope not in coverage:
                        coverage.append(scope)
    return {"feiertage": sorted(entries, key=lambda entry: (entry["von"], entry["name"])),
            "abrufbereiche": coverage, "jahre": list(years)}
