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
import tempfile


COUNTRIES = "DE AT CH LI LU BE NL FR IT PL CZ ES AD AL BG BY EE HR HU IE LT LV MC MD MT MX PT RO RS SE SI SK SM VA ZA US GB RU TR".split()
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
REGION_NAMES = ("England", "Wales", "Scotland", "Northern Ireland")
TOKENS = re.compile(r"%\([^)]+\)s")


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
    source(ui_file)
    spec = importlib.util.spec_from_file_location("setup_country_contract", ui_file)
    ui = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ui)
    choices = list(ui.COUNTRY_CHOICES)
    check([code for code, _ in choices] == COUNTRIES and len(dict(choices)) == 39,
          "Linux setup offers exactly the reviewed 39 countries, without Brazil")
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
    check(set(ui.REGIONS_BY_COUNTRY) == {"DE", "AT", "CH"} and
          set(ui.SCHOOL_HOLIDAY_AREAS) == {"BE", "NL", "FR"},
          "Native automatic subdivisions and explicit school areas retain their existing scope")
    region_block = re.search(r"RegionChoice\[\] Regions\s*=\s*\[(.*?)\];", form, re.S)
    native_regions = re.findall(r'new\("([A-Z]{2})", "([^"]+)", "([^"]+)"\)', region_block[1]) if region_block else []
    expected_regions = [(country, code, name) for country, rows in ui.REGIONS_BY_COUNTRY.items() for code, name in rows]
    check(native_regions == expected_regions and len(native_regions) == 51,
          "Native address regions are the same 51 DACH subdivisions, never US-FED or UK calendar regions")
    for country in COUNTRIES[12:]:
        attempted = ("", country, "US-FED", "US-CA", "GB-ENG", "GB-SCT", "England", "Moscow", "DE-SN")
        check(all(ui.school_holiday_region(country, state) == ("", "") for state in attempted),
              country + " does not acquire automatic school-holiday consent from an address region")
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
