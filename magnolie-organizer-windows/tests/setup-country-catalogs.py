#!/usr/bin/env python3
"""Offline contract for the expanded native country choices and their catalogs.

Requires msgfmt on PATH (or MAGNOLIE_MSGFMT). No GTK display, network, pytest,
installed application, or Windows host is required. Native WinForms execution
remains a separate test; this verifies the actual Linux gettext boundary and
the shared choices/catalogs consumed by both native setup implementations.
"""
import argparse
import gettext
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


COUNTRIES = "DE AT CH LI LU BE NL FR IT PL CZ ES AD AL BG BY EE HR HU IE LT LV MC MD MT MX PT RO RS SE SI SK SM VA ZA US GB RU TR CN IN JP UA CA AU NZ DK NO AE BH DJ DZ EG IQ JO KM KW LB LY MA MR OM PS QA SA SD SO SY TD TN YE".split()
LOCALES = "de en fr es it nl pt ru cs pl hsb da nb hi zh_CN ja ar uk be tr".split()
SOURCE_MESSAGES = (
    "Official calendar snapshot: %(years)s.",
    "School holidays depend on the local authority or school. Import its calendar.",
    "National calendar; regional additions are not included.",
    "Calendar data is kept in the organizer. Available sources and years depend on the country.",
    "Federal employees (Monday–Friday)",
    "Published school periods may not cover the whole selected year.",
    "Show imported school holidays",
    "Additional working days: %(dates)s. Adjust working time separately.",
)
SOURCE_MESSAGES += ('Calendar observance; no automatic day off', 'Partial-day holiday', 'Only some dates are confirmed. Existing calendar entries are kept.', 'Select the applicable calendar scope. Alternative scopes cannot be combined.', 'Calendar information only; no automatic public-holiday deduction.', 'Legal status must be checked again after %(date)s.', 'Calendar scope', 'Select a region or calendar scope to apply regional holidays.')
REGION_NAMES = ("England", "Wales", "Scotland", "Northern Ireland")
TOKENS = re.compile(r"%\([^)]+\)s")
# Fixed pre-expansion address choices: generated additions must not change them.
DACH_REGIONS = {
    "DE": (
        ("DE-BW", "Baden-Württemberg"), ("DE-BY", "Bavaria"),
        ("DE-BE", "Berlin"), ("DE-BB", "Brandenburg"), ("DE-HB", "Bremen"),
        ("DE-HH", "Hamburg"), ("DE-HE", "Hesse"),
        ("DE-MV", "Mecklenburg-Western Pomerania"), ("DE-NI", "Lower Saxony"),
        ("DE-NW", "North Rhine-Westphalia"), ("DE-RP", "Rhineland-Palatinate"),
        ("DE-SL", "Saarland"), ("DE-SN", "Saxony"),
        ("DE-ST", "Saxony-Anhalt"), ("DE-SH", "Schleswig-Holstein"),
        ("DE-TH", "Thuringia"),
    ),
    "AT": (
        ("AT-1", "Burgenland"), ("AT-2", "Carinthia"), ("AT-3", "Lower Austria"),
        ("AT-4", "Upper Austria"), ("AT-5", "Salzburg"), ("AT-6", "Styria"),
        ("AT-7", "Tyrol"), ("AT-8", "Vorarlberg"), ("AT-9", "Vienna"),
    ),
    "CH": (
        ("CH-AG", "Aargau"), ("CH-AI", "Appenzell Innerrhoden"),
        ("CH-AR", "Appenzell Ausserrhoden"), ("CH-BE", "Bern"),
        ("CH-BL", "Basel-Landschaft"), ("CH-BS", "Basel-Stadt"),
        ("CH-FR", "Fribourg"), ("CH-GE", "Geneva"), ("CH-GL", "Glarus"),
        ("CH-GR", "Grisons"), ("CH-JU", "Jura"), ("CH-LU", "Lucerne"),
        ("CH-NE", "Neuchâtel"), ("CH-NW", "Nidwalden"), ("CH-OW", "Obwalden"),
        ("CH-SG", "St. Gallen"), ("CH-SH", "Schaffhausen"),
        ("CH-SO", "Solothurn"), ("CH-SZ", "Schwyz"), ("CH-TG", "Thurgau"),
        ("CH-TI", "Ticino"), ("CH-UR", "Uri"), ("CH-VD", "Vaud"),
        ("CH-VS", "Valais"), ("CH-ZG", "Zug"), ("CH-ZH", "Zurich"),
    ),
}
PROVIDER_REGION_COUNTS = {"ES": 76, "IT": 126, "PT": 328, "RO": 42, "SI": 214, "SK": 8}
ROUTED_REGION_COUNTS = {"PL": 16, "CZ": 78}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--report", type=Path, default=os.environ.get("MAGNOLIE_SETUP_COUNTRY_REPORT"))
    args = parser.parse_args()
    root = args.repository.resolve()
    linux = root / "magnolie-organizer"
    windows = root / "magnolie-organizer-windows"
    report = {"checks": [], "sourceSha256": {}, "limitations": ["WinForms/GTK visual interaction is tested separately; this script does not claim a GUI run."]}

    def source(path):
        data = path.read_bytes()
        report["sourceSha256"][str(path.relative_to(root))] = hashlib.sha256(data).hexdigest()
        return data.decode("utf-8")

    def check(condition, label):
        report["checks"].append({"name": label, "passed": bool(condition)})

    ui_file = linux / "bin/magnolie_setup_ui.py"
    ui_source = source(ui_file)
    sys.path.insert(0, str(linux / "bin"))
    spec = importlib.util.spec_from_file_location("setup_country_contract", ui_file)
    ui = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ui)
    choices = list(ui.COUNTRY_CHOICES)
    check([code for code, _ in choices] == COUNTRIES and len(dict(choices)) == 71,
          "Linux setup offers exactly the reviewed 71 countries, without Brazil")
    check([locale for locale, _ in ui.LANGUAGES if locale != "system"] == LOCALES,
          "20 explicit interface languages remain independent of country choices")
    form = source(windows / "FirstRunSetupForm.cs")
    country_block = re.search(r"CountryChoice\[\] Countries\s*=\s*\[(.*?)\];", form, re.S)
    windows_choices = re.findall(r'new\("([A-Z]{2})", "([^"]+)"\)', country_block[1]) if country_block else []
    check(windows_choices == choices, "Windows and Linux setup use identical country codes and source names")
    check(dict(choices).get("US") == "United States" and dict(choices).get("GB") == "United Kingdom" and
          dict(choices).get("RU") == "Russia" and dict(choices).get("TR") == "Türkiye",
          "Requested US, UK, Russian and Turkish calendars retain their exact source labels")
    for relative in ("magnolie-organizer/web/anwendung.js", "magnolie-organizer-windows/app/web/anwendung.js"):
        text = source(root / relative)
        block = re.search(r"const LAENDER = \[(.*?)\n  \];", text, re.S)
        js_choices = re.findall(r'\{ code: "([A-Z]{2})", name: msgid\("([^"]+)"\)', block[1]) if block else []
        check(js_choices == choices, relative + " country choices match both native setups")
    provider = json.loads(source(root / "contracts/holiday-provider-regions.json"))["countries"]
    provider_names = {country: [(code, profile["regionNames"][code]["en"]) for code in profile["regions"]]
                      for country, profile in provider.items()}
    check({country: len(rows) for country, rows in provider_names.items()} == PROVIDER_REGION_COUNTS and
          all(len(dict(rows)) == len(rows) and all(code.startswith(country + "-") for code, _ in rows)
              for country, rows in provider_names.items()),
          "Reviewed provider registry supplies 794 distinct subdivisions in exactly six matching countries")
    routing = json.loads(source(root / "contracts/holiday-source-routing.json"))
    routed_profiles = {country: routing["sources"][source_id] for country, source_id in
                       (("PL", "pl-men-general"), ("CZ", "cz-msmt-general"))}
    routed_names = {country: [(code, profile["regionNames"][code]["en"]) for code in profile["regions"]]
                    for country, profile in routed_profiles.items()}
    check(routing["schemaVersion"] == 1 and
          {country: len(rows) for country, rows in routed_names.items()} == ROUTED_REGION_COUNTS,
          "Independent MEN and MŠMT routing supplies 16 Polish provinces and 78 Czech school districts")
    for country, profile in routed_profiles.items():
        source_id = "pl-men-general" if country == "PL" else "cz-msmt-general"
        check(profile["country"] == country and profile["requiresRegion"] is True and
              len(dict(routed_names[country])) == ROUTED_REGION_COUNTS[country] and
              all(code.startswith(country + "-") for code, _ in routed_names[country]) and
              any(policy["country"] == country and policy["art"] == "school-holiday" and
                  source_id in policy["sources"] for policy in routing["policies"]),
              country + " has only its own concrete regions in an independent school policy")
    check(set(routing["publicRegionAliases"]["CZ"]) == {"CZ-PR-1-5", "CZ-PR-6-10"} and
          set(routing["publicRegionAliases"]["CZ"].values()) == {"CZ-PR"} and
          "CZ-PR" not in dict(routed_names["CZ"]) and
          all(not value for value in routed_profiles["CZ"]["regionParents"].values()),
          "Two separate Prague school groups share only a public-query alias; no ambiguous school parent")
    runtime_provider_names = provider_names | routed_names
    check(set(ui.REGIONS_BY_COUNTRY) == set(DACH_REGIONS) | set(PROVIDER_REGION_COUNTS) | set(ROUTED_REGION_COUNTS) and
          set(ui.SCHOOL_HOLIDAY_AREAS) == {"BE", "NL", "FR"},
          "Native address regions retain six provider countries and add Poland/Czechia; explicit BE/NL/FR school areas remain separate")
    region_block = re.search(r"RegionChoice\[\] Regions\s*=\s*\[(.*?)\];", form, re.S)
    literal_regions = re.findall(r'new\("([A-Z]{2})", "([^"]+)", "([^"]+)"\)', region_block[1]) if region_block else []
    legacy_regions = [(country, code, name) for country, rows in DACH_REGIONS.items() for code, name in rows]
    check(literal_regions == legacy_regions and len(literal_regions) == 51 and
          all(tuple(ui.REGIONS_BY_COUNTRY.get(country, ())) == rows for country, rows in DACH_REGIONS.items()),
          "Both native setups preserve all original 51 DACH codes, source names and ordering exactly")
    source(linux / "bin/magnolie_holiday_catalog_data.py")
    generated = source(windows / "OfficialHolidayCatalogData.Generated.cs")
    names_block = re.search(r"\bProviderRegionNames\s*=\s*new\(\)\s*\{(.*?)\n\s*\};", generated, re.S)
    country_rows = re.findall(r'\["([A-Z]{2})"\]\s*=\s*\[(.*?)\],', names_block[1], re.S) if names_block else []
    string = r'"(?:\\.|[^"\\])*"'
    windows_provider_names = {country: [(json.loads(code), json.loads(name))
                                       for code, name in re.findall(r'\((' + string + r'),\s*(' + string + r')\)', rows)]
                              for country, rows in country_rows}
    check(len(country_rows) == len(PROVIDER_REGION_COUNTS) + len(ROUTED_REGION_COUNTS) and
          windows_provider_names == runtime_provider_names == ui.PROVIDER_REGION_NAMES and
          sum(len(rows) for rows in runtime_provider_names.values()) == 888 and
          all(list(ui.REGIONS_BY_COUNTRY.get(country, ())) == rows for country, rows in runtime_provider_names.items()),
          "All 888 generated Windows/Python pairs match six provider countries, 16 MEN provinces and 78 MŠMT districts")
    check(region_block is not None and bool(re.search(
        r"\.\.\s*OfficialHolidayCatalogData\.ProviderRegionNames\.SelectMany\(country\s*=>\s*"
        r"country\.Value\.Select\(region\s*=>\s*new RegionChoice\(country\.Key,\s*region\.Code,\s*region\.Name\)\)\)",
        region_block[1])), "WinForms appends its actual generated provider choices to the original DACH choices")
    expected_regions = legacy_regions + [(country, code, name) for country, rows in runtime_provider_names.items() for code, name in rows]
    actual_regions = [(country, code, name) for country, rows in ui.REGIONS_BY_COUNTRY.items() for code, name in rows]
    check(actual_regions == expected_regions and len(actual_regions) == 939 and
          all(country not in {"US", "GB"} and code != "US-FED" for country, code, _ in actual_regions),
          "Native address choices total 939 geographic subdivisions without US employee or British calendar scopes")
    check("REGIONS_BY_COUNTRY.get(country.get_active_id(), ())" in ui_source and
          "Regions.Where(item => item.Country == country)" in form and
          "if (!Regions.Any(item => item.Country == country && item.Code == region)) region = \"\";" in form,
          "Both native region pickers filter by the selected country; WinForms clears a foreign previous region")
    for country, rows in runtime_provider_names.items():
        check(all(ui.school_holiday_region(country, code)[0] == code and
                  ui.school_holiday_region(country, name)[0] == code for code, name in rows),
              country + " resolves every configured provider code and source name in its own country")
        check(all(ui.school_holiday_region(other, rows[0][0]) == ("", "")
                  for other in COUNTRIES if other != country),
              country + " provider region is rejected under every other selectable country")
    defaults = ui._default_selections()
    state_source = source(windows / "FirstRunSetupState.cs")
    check(defaults["schoolHolidays"] is False and defaults["schoolHolidayRegion"] == "" and
          defaults["schoolHolidayAreaExplicit"] is False and
          '"schoolHolidays": school_holidays.get_active() and bool(holiday_region[0])' in ui_source and
          bool(re.search(r"var holidayConsent = selections\.SchoolHolidays && holidayRegion\.Length > 0 &&\s*"
                         r"holidayRegion == selections\.SchoolHolidayRegion;", state_source)),
          "Resolving an address region never grants school-holiday consent; both setups retain explicit opt-in")
    for country in COUNTRIES:
        if country in DACH_REGIONS:
            continue
        attempted = ("", country, "US-FED", "US-CA", "GB-ENG", "GB-SCT", "England", "Moscow", "DE-SN")
        check(all(ui.school_holiday_region(country, state) == ("", "") for state in attempted),
              country + " does not resolve an employer scope, foreign region or unknown address as a school region")
    for country, code in (("DE", "DE-SN"), ("AT", "AT-9"), ("CH", "CH-ZH")):
        check(ui.school_holiday_region(country, code)[0] == code,
              country + " keeps existing explicit subdivision resolution")
    check(ui._system_country({"LANG": "en_US.UTF-8", "LANGUAGE": "de"}) == "US" and
          ui._system_country({"LANG": "de_DE.UTF-8", "LC_ADDRESS": "en_GB.UTF-8", "LANGUAGE": "ru"}) == "GB" and
          ui._system_country({"LC_ALL": "tr_TR.UTF-8", "LANGUAGE": "en"}) == "TR",
          "Address country comes from the regional setting independently of interface language")
    native = json.loads(source(windows / "app/native-i18n.json"))["locales"]
    check(set(native) == set(LOCALES) - {"en"}, "Windows native catalog contains all 19 translated locales")
    keys = [name for _, name in choices] + list(REGION_NAMES) + list(SOURCE_MESSAGES)
    original_locale_dir = os.environ.get("MAGNOLIE_LOCALE_DIR")
    try:
        with tempfile.TemporaryDirectory(prefix="magnolie-setup-country-") as directory:
            locale_dir = Path(directory)
            os.environ["MAGNOLIE_LOCALE_DIR"] = str(locale_dir)
            for locale in LOCALES:
                if locale == "en":
                    tr = ui._translation(locale, str(linux / "bin"))
                    check(all(tr(key) == key for key in keys), "English setup uses the source country/source labels")
                    continue
                catalogs = []
                for label, app in (("Linux", linux), ("Windows", windows / "app")):
                    po = app / "po" / (locale + ".po")
                    source(po)
                    mo = locale_dir / locale / "LC_MESSAGES/magnolie-organizer.mo" if label == "Linux" else locale_dir / (locale + "-windows.mo")
                    mo.parent.mkdir(parents=True, exist_ok=True)
                    subprocess.run([os.environ.get("MAGNOLIE_MSGFMT", "msgfmt"), "--check", "--check-format", "-o", str(mo), str(po)], check=True, capture_output=True, text=True)
                    with mo.open("rb") as stream:
                        catalog = gettext.GNUTranslations(stream)._catalog
                    catalogs.append(catalog)
                    check(all(isinstance(catalog.get(key), str) and catalog[key].strip() and
                              TOKENS.findall(catalog[key]) == TOKENS.findall(key) for key in keys) and
                          all(catalog[key] != key for key in SOURCE_MESSAGES),
                          label + " " + locale + " compiled country/source strings preserve values and placeholders")
                tr = ui._translation(locale, str(linux / "bin"))
                check(all(tr(key) == catalogs[0][key] == catalogs[1][key] == native[locale].get(key) for key in keys),
                      locale + " actual Linux language selection, both PO sources and Windows native values agree")
                text = source(windows / "app/web/i18n" / (locale + ".js"))
                web = json.loads(text[text.index(", ") + 2:text.rindex(");")])["messages"]
                check(all(web.get(key) == catalogs[1][key] for key in keys),
                      locale + " Windows web country/source labels agree with native values")
                for country, rows in ui.REGIONS_BY_COUNTRY.items():
                    check(all(ui.school_holiday_region(country, code, tr)[0] == code and
                              ui.school_holiday_region(country, tr(name), tr)[0] == code for code, name in rows),
                          locale + " " + country + " translated subdivision names retain their exact codes")
            for locale, country, label in (("de", "US", "Vereinigte Staaten"), ("fr", "RU", "Russie"),
                                           ("tr", "GB", "Birleşik Krallık"), ("ja", "PT", "ポルトガル")):
                tr = ui._translation(locale, str(linux / "bin"))
                check(tr(dict(choices)[country]) == label,
                      locale + " translates " + country + " in the chosen interface language")
    finally:
        if original_locale_dir is None:
            os.environ.pop("MAGNOLIE_LOCALE_DIR", None)
        else:
            os.environ["MAGNOLIE_LOCALE_DIR"] = original_locale_dir
    report["total"] = len(report["checks"])
    report["passed"] = sum(item["passed"] for item in report["checks"])
    report["failed"] = report["total"] - report["passed"]
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    for item in report["checks"]:
        if not item["passed"]:
            print("FAIL: " + item["name"])
    print(f"Native country/catalog contract: {report['passed']}/{report['total']} passed.")
    return 1 if report["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
