"""Refs #860: real catalog entry point, every official scope, and web-test replies.

This suite uses the application function and its installed adapter modules.
Official calendars must never attempt HTTP. Regional provider tests return the
archived original HTTP bodies without making network requests. --emit-responses
supplies the full desktop script tests with the same real official replies; it
does not reproduce the adapter.
"""
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import re
import sys
import unittest
from urllib.parse import parse_qs, urlsplit

from test_holiday_fetch_coverage import CONTRACTS, product_functions


ROOT = Path(__file__).resolve().parents[2]
NEW_COUNTRIES = "AE AU BH CA CN DJ DK DZ EG IN IQ JO JP KM KW LB LY MA MR NO NZ OM PS QA SA SD SO SY TD TN UA YE".split()
LOCALES = "en de fr es it nl pt ru cs pl hsb da nb hi zh_CN ja ar uk be tr".split()
YEARS = [2026, 2027, 2028]
MESSAGES = [
    "Calendar observance; no automatic day off",
    "Partial-day holiday",
    "Only some dates are confirmed. Existing calendar entries are kept.",
    "Select the applicable calendar scope. Alternative scopes cannot be combined.",
    "Calendar information only; no automatic public-holiday deduction.",
    "Legal status must be checked again after %(date)s.",
    "Calendar scope",
    "Select a region or calendar scope to apply regional holidays.",
]


def read_catalog():
    return json.loads((CONTRACTS / "holiday-official-catalog.json").read_text())


def selections(catalog):
    """Every declared scope, plus the deliberately unqualified country view."""
    for country, profile in catalog["countries"].items():
        for region in ["", *profile["regions"]]:
            for school in (False, True):
                yield {"land": country, "region": region, "regionen": [],
                       "jahre": YEARS, "ferien": school}


def fetch(product, query):
    def forbidden(url):
        raise AssertionError("Official catalog unexpectedly requested HTTP: " + url)
    return product["feiertage_abrufen"](query["land"], query["region"], query["jahre"],
        query["ferien"], forbidden, regionen=query.get("regionen", []))


def scope_tuple(value):
    return tuple(value[key] for key in ("country", "region", "art", "von", "bis"))


def expected_scopes(profile, query):
    return {(query["land"], query["region"], kind, f"{year}-01-01", f"{year}-12-31")
            for kind, prefix in (("public-holiday", "public"), ("school-holiday", "school"))
            if kind != "school-holiday" or query["ferien"]
            for year in query["jahre"]
            if year in profile[prefix + "Coverage"].get(query["region"], [])}


def expanded(rows, provider="Public"):
    result = set()
    for row in rows:
        if row["providerType"] != provider or row["temporalScope"] != "FullDay":
            continue
        start, end = date.fromisoformat(row["von"]), date.fromisoformat(row["bis"])
        while start <= end:
            result.add(start.isoformat())
            start += timedelta(days=1)
    return result


class GlobalHolidayCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = read_catalog()
        cls.product = product_functions()
        cls.product["_REGIONAL"]["language"] = "en"
        cls.cases = [(q, fetch(cls.product, q)) for q in selections(cls.catalog)]

    def reply(self, country, region="", school=False):
        return next(r for q, r in self.cases if
                    (q["land"], q["region"], q["ferien"]) == (country, region, school))

    def test_all_32_new_countries_use_the_actual_official_adapter(self):
        self.assertEqual(self.catalog["schemaVersion"], 2)
        self.assertEqual(len(NEW_COUNTRIES), 32)
        self.assertEqual(set(self.catalog["countries"]), set(NEW_COUNTRIES) | {"US", "GB", "RU", "TR"})
        import magnolie_holiday_catalog_data
        self.assertEqual(json.loads(magnolie_holiday_catalog_data.CATALOG_JSON), self.catalog)
        for country in NEW_COUNTRIES:
            with self.subTest(country=country):
                self.assertTrue(self.reply(country)["feiertage"], "A selectable country has positive proven dates")

    def test_every_region_retains_geography_and_only_its_own_coverage(self):
        for query, response in self.cases:
            with self.subTest(country=query["land"], region=query["region"], school=query["ferien"]):
                profile = self.catalog["countries"][query["land"]]
                self.assertEqual(response["jahre"], YEARS)
                self.assertEqual({scope_tuple(s) for s in response["abrufbereiche"]},
                                 expected_scopes(profile, query))
                for row in response["feiertage"]:
                    self.assertEqual(row["country"], query["land"])
                    self.assertEqual(row["region"], query["region"])
                    self.assertEqual(row["nationwide"], not bool(row["regions"]))
                    self.assertTrue(set(row["regions"]) <= set(profile["regions"]))
                    if query["region"] and not row["nationwide"]:
                        self.assertIn(query["region"], row["regions"], "No unrelated regional holiday may leak")
                    if not query["ferien"]:
                        self.assertNotEqual(row["art"], "school-holiday")
                    originals = [e for e in profile["entries"] if all(e[k] == row[k] for k in
                        ("country", "von", "bis", "art", "providerType", "temporalScope", "nationwide"))]
                    self.assertTrue(originals, "The adapter cannot promote a regional row to nationwide")
                    self.assertTrue(set(row["regions"]) <= {r for e in originals for r in e["regions"]})

    def test_alternative_employer_school_and_local_scopes_cannot_be_combined(self):
        for country, profile in self.catalog["countries"].items():
            if profile.get("allowAllRegions") is not False or len(profile["regions"]) < 2:
                continue
            with self.subTest(country=country):
                query = {"land": country, "region": "", "regionen": [[r, r] for r in profile["regions"][:2]],
                         "jahre": YEARS, "ferien": True}
                with self.assertRaisesRegex(RuntimeError, "not available"):
                    fetch(self.product, query)

    def test_unknown_region_is_rejected_in_every_official_country(self):
        for country in self.catalog["countries"]:
            with self.subTest(country=country):
                with self.assertRaisesRegex(RuntimeError, "not available"):
                    fetch(self.product, {"land": country, "region": country + "-UNREVIEWED",
                                         "jahre": YEARS, "ferien": True})

    def test_unpublished_2029_public_calendar_has_no_entries_or_coverage(self):
        for country, profile in self.catalog["countries"].items():
            with self.subTest(country=country):
                query = {"land": country, "region": profile["regions"][0] if profile["regions"] else "",
                         "jahre": [2029], "ferien": False}
                response = fetch(self.product, query)
                self.assertEqual(response["feiertage"], [])
                self.assertEqual(response["abrufbereiche"], [])

    def test_china_rest_periods_and_extra_workdays_are_separate(self):
        rows = self.reply("CN")["feiertage"]
        days = expanded(rows)
        for day in ("2026-02-17", "2027-02-06", "2026-10-07", "2027-10-07"):
            self.assertIn(day, days)
        expected = {"2026-01-04", "2026-02-14", "2026-02-28", "2026-05-09", "2026-09-20", "2026-10-10",
                    "2027-01-31", "2027-02-14", "2027-05-08", "2027-09-26", "2027-10-09"}
        self.assertEqual(set(self.catalog["countries"]["CN"]["workingDays"]), expected)
        self.assertTrue(expected.isdisjoint(days))
        self.assertEqual(sum(day.startswith("2026") for day in days), 33)
        self.assertEqual(sum(day.startswith("2027") for day in days), 29)

    def test_japanese_substitute_citizens_holiday_and_unpublished_year(self):
        rows = self.reply("JP")["feiertage"]
        days = expanded(rows)
        self.assertTrue({"2026-05-06", "2026-09-22", "2027-03-22"} <= days)
        self.assertFalse(any(day.startswith("2028") for day in days))
        self.assertFalse(any(scope["von"].startswith("2028") for scope in self.reply("JP")["abrufbereiche"]))

    def test_chinese_school_levels_keep_their_distinct_breaks_and_workday_status(self):
        expected = {
            "CN-BJ-COMPULSORY": [("2027-01-18", "2027-02-21"), ("2027-07-06", "2027-08-31")],
            "CN-BJ-UPPER": [("2027-01-25", "2027-02-21"), ("2027-07-13", "2027-08-31")],
            "CN-SH-SCHOOLS": [("2027-01-23", "2027-02-21"), ("2027-07-01", "2027-08-31")],
        }
        for region, periods in expected.items():
            with self.subTest(region=region):
                result = self.reply("CN", region, True)
                rows = result["feiertage"]
                school = [r for r in rows if r["providerType"] == "School"]
                self.assertEqual([(r["von"], r["bis"]) for r in school], periods)
                self.assertTrue(all(r["regions"] == [region] and not r["nationwide"] for r in school))
                self.assertEqual(sum(r["providerType"] == "Public" for r in rows), 14)
                self.assertIn("2027-01-31", expanded(rows, "School"))
                self.assertNotIn("2027-01-31", expanded(rows, "Public"))
                self.assertFalse(any(s["art"] == "school-holiday" for s in result["abrufbereiche"]))

    def test_kvs_regions_do_not_inherit_central_office_holidays(self):
        expected = {
            "IN-KVS-CHENNAI": [("2026-05-03", "2026-06-20"), ("2026-10-15", "2026-10-24"),
                               ("2026-12-23", "2027-01-02")],
            "IN-KVS-ERNAKULAM": [("2026-04-09", "2026-05-28"), ("2026-10-15", "2026-10-24"),
                                 ("2026-12-23", "2027-01-01")],
        }
        for region, periods in expected.items():
            with self.subTest(region=region):
                result = self.reply("IN", region, True)
                self.assertEqual([(r["von"], r["bis"]) for r in result["feiertage"]], periods)
                self.assertTrue(all(r["providerType"] == "School" and r["regions"] == [region]
                                    for r in result["feiertage"]))
                self.assertEqual(result["abrufbereiche"], [])
                self.assertEqual(self.reply("IN", region, False)["feiertage"], [])

    def test_yokohama_published_school_rules_survive_unpublished_2028_public_calendar(self):
        region = "JP-YOKOHAMA-COMPULSORY"
        result = self.reply("JP", region, True)
        school = [r for r in result["feiertage"] if r["providerType"] == "School"]
        self.assertEqual([(r["von"], r["bis"]) for r in school], [
            ("2026-04-01", "2026-04-06"), ("2026-07-21", "2026-08-26"),
            ("2026-12-26", "2027-01-06"), ("2027-03-26", "2027-03-31"),
            ("2027-04-01", "2027-04-06"), ("2027-07-21", "2027-08-31"),
            ("2027-12-26", "2028-01-06"), ("2028-03-26", "2028-03-31")])
        self.assertTrue(all(r["regions"] == [region] and not r["nationwide"] for r in school))
        published = fetch(self.product, {"land": "JP", "region": region, "jahre": [2028], "ferien": True})
        self.assertEqual([(r["von"], r["bis"]) for r in published["feiertage"]],
                         [("2027-12-26", "2028-01-06"), ("2028-03-26", "2028-03-31")])
        self.assertTrue(all(r["providerType"] == "School" for r in published["feiertage"]))
        self.assertEqual(published["abrufbereiche"], [])

    def test_arabic_school_authorities_preserve_exact_midyear_periods(self):
        for country, region, start, end in [
            ("EG", "EG-MOE-SCHOOLS", "2027-01-23", "2027-02-04"),
            ("JO", "JO-MOE-SCHOOLS", "2027-01-05", "2027-01-23"),
            ("KW", "KW-MOE-SCHOOLS", "2027-01-24", "2027-02-04"),
            ("SY", "SY-MOE-SCHOOLS", "2027-01-13", "2027-01-21"),
            ("SD", "SD-GZ-SCHOOLS", "2027-02-07", "2027-02-13"),
        ]:
            with self.subTest(country=country, region=region):
                result = self.reply(country, region, True)
                school = [r for r in result["feiertage"] if r["providerType"] == "School"]
                self.assertEqual([(r["von"], r["bis"]) for r in school], [(start, end)])
                self.assertEqual(school[0]["regions"], [region])
                self.assertFalse(school[0]["nationwide"])
                self.assertEqual(school[0]["temporalScope"], "FullDay")
                self.assertFalse(any(s["art"] == "school-holiday" for s in result["abrufbereiche"]))

    def test_published_uae_school_periods_extend_to_2029_without_annual_replacement_authority(self):
        published = fetch(self.product, {"land": "AE", "region": "AE-MOE", "jahre": [2027, 2028, 2029], "ferien": True})
        self.assertTrue({("2027-10-11", "2027-10-17"), ("2027-12-13", "2028-01-02"),
                         ("2028-03-27", "2028-04-02"), ("2028-10-16", "2028-10-22"),
                         ("2028-12-11", "2029-01-01"), ("2029-03-29", "2029-04-01")} <=
                        {(r["von"], r["bis"]) for r in published["feiertage"] if r["providerType"] == "School"})
        self.assertFalse(any(s["art"] == "school-holiday" for s in published["abrufbereiche"]))
        result = fetch(self.product, {"land": "AE", "region": "AE-MOE", "jahre": [2029], "ferien": True})
        self.assertEqual([(r["von"], r["bis"]) for r in result["feiertage"]],
                         [("2028-12-11", "2029-01-01"), ("2029-03-29", "2029-04-01")])
        self.assertTrue(all(r["providerType"] == "School" and r["regions"] == ["AE-MOE"]
                            for r in result["feiertage"]))
        self.assertEqual(result["abrufbereiche"], [])

    def test_india_delhi_amendments_and_unconfirmed_moon_dates(self):
        result = self.reply("IN", "IN-CG-DL")
        days = expanded(result["feiertage"])
        self.assertTrue({"2026-04-14", "2026-05-28", "2026-09-11"} <= days)
        self.assertNotIn("2026-05-27", days)
        self.assertNotIn("2027-01-01", days, "Restricted leave is not a general office closure")
        observations = {r["von"] for r in result["feiertage"] if r["providerType"] == "Observance"}
        self.assertEqual(observations, {"2027-03-10", "2027-05-17", "2027-06-16", "2027-08-15"})
        self.assertNotIn("2027-03-10", days)
        self.assertIn("2027-08-15", days, "Independence Day remains Public alongside the provisional observance")
        self.assertEqual({s["von"][:4] for s in result["abrufbereiche"]}, {"2026"})
        self.assertEqual(self.reply("IN")["abrufbereiche"], [])

    def test_ukraine_information_never_grants_a_day_off_or_annual_coverage(self):
        profile = self.catalog["countries"]["UA"]
        result = self.reply("UA")
        self.assertEqual(profile["coverageStatus"], "informational")
        self.assertEqual(profile["statusValidUntil"], "2027-01-29")
        self.assertEqual(result["abrufbereiche"], [])
        self.assertEqual(expanded(result["feiertage"]), set())
        self.assertEqual({r["providerType"] for r in result["feiertage"]}, {"Observance"})
        self.assertEqual(len(result["feiertage"]), 22)
        self.assertFalse(any(r["von"][5:] in {"01-07", "05-09", "07-28", "10-14"} for r in result["feiertage"]))

    def test_quebec_easter_choices_do_not_accumulate(self):
        friday = expanded(self.reply("CA", "CA-QC-GF")["feiertage"])
        monday = expanded(self.reply("CA", "CA-QC-EM")["feiertage"])
        self.assertEqual(friday - monday, {"2026-04-03", "2027-03-26"})
        self.assertEqual(monday - friday, {"2026-04-06", "2027-03-29"})

    def test_queensland_show_day_requires_the_brisbane_scope(self):
        general = expanded(self.reply("AU", "AU-QLD")["feiertage"])
        brisbane = expanded(self.reply("AU", "AU-QLD-BRISBANE")["feiertage"])
        self.assertEqual(brisbane - general, {"2026-08-12", "2027-08-11"})
        self.assertEqual(self.reply("AU", "AU-QLD")["abrufbereiche"], [])

    def test_oslo_election_day_is_a_compulsory_school_closure_only(self):
        for region in ("NO-OSLO-GR", "NO-OSLO-VGS"):
            rows = self.reply("NO", region, True)["feiertage"]
            school = [r for r in rows if r["art"] == "school-holiday"]
            self.assertEqual("2027-09-13" in expanded(school, "School"), region == "NO-OSLO-GR")
            self.assertFalse(any(s["art"] == "school-holiday" for s in self.reply("NO", region, True)["abrufbereiche"]))

    def test_australian_partial_evenings_retain_times_without_full_day_conversion(self):
        for region, hour in (("AU-QLD", "18:00"), ("AU-NT", "19:00"), ("AU-SA", "19:00")):
            with self.subTest(region=region):
                rows = self.reply("AU", region)["feiertage"]
                for year in (2026, 2027):
                    evening = next(r for r in rows if r["von"] == f"{year}-12-24")
                    self.assertEqual(evening["temporalScope"], "PartDay")
                    self.assertIn(hour, evening["comment"])
                    self.assertIn("24:00", evening["comment"])
                    self.assertNotIn(evening["von"], expanded(rows))


class RegionalProviderFixtureTests(unittest.TestCase):
    FIXTURES = CONTRACTS / "fixtures/holiday-provider-regions-2026-11-30"
    # Independently reviewed distinctions, not dates inferred from the parser.
    CASES = [
        ("IT", "IT-TR-BZ", "2026-02-14", "2026-02-22"),
        ("IT", "IT-TR-TN", "2026-02-16", "2026-02-18"),
        ("IT", "IT-TO", "2026-04-02", "2026-04-07"),
        ("IT", "IT-TO-FI", "2026-04-02", "2026-04-07"),
        ("ES", "ES-MD", "2026-03-28", "2026-04-05"),
        ("ES", "ES-CT", "2026-03-28", "2026-04-06"),
        ("ES", "ES-AN-SE", "2026-03-30", "2026-04-05"),
        ("PT", "PT-LI-LI", "2026-03-30", "2026-04-10"),
        ("PT", "PT-PO-PO", "2026-03-30", "2026-04-10"),
        ("RO", "RO-BU", "2026-02-16", "2026-02-20"),
        ("RO", "RO-CJ", "2026-02-09", "2026-02-13"),
        ("SI", "SI-ZR", "2026-02-16", "2026-02-20"),
        ("SI", "SI-VR", "2026-02-23", "2026-02-27"),
        ("SI", "SI-VR-SA-LU", "2026-02-23", "2026-02-27"),
        ("SK", "SK-BL", "2026-02-16", "2026-02-20"),
        ("SK", "SK-KI", "2026-03-02", "2026-03-06"),
    ]

    def setUp(self):
        self.product = product_functions()
        self.product["_REGIONAL"]["language"] = "en"
        self.requests = []

    def provider_reply(self, country, region):
        def fixture(url):
            parsed = urlsplit(url)
            fields = {key: values[0] for key, values in parse_qs(parsed.query).items()}
            self.assertEqual(parsed.scheme, "https")
            self.assertEqual(parsed.netloc, "openholidaysapi.org")
            self.assertIn(parsed.path, ("/PublicHolidays", "/SchoolHolidays"))
            self.assertEqual(fields, {"countryIsoCode": country, "subdivisionCode": region,
                                     "languageIsoCode": "EN", "validFrom": "2026-01-01", "validTo": "2026-12-31"})
            self.requests.append(parsed.path)
            return (self.FIXTURES / f"{region}-{parsed.path[1:]}-2026.json").read_text()
        return self.product["feiertage_abrufen"](country, region, [2026], True, fixture)

    def test_original_regional_responses_keep_dates_types_and_geography(self):
        manifest = {source["file"]: source for source in
                    json.loads((self.FIXTURES / "source-manifest.json").read_text())["sources"]}
        def english(value):
            if isinstance(value, str):
                return value
            return next((item["text"] for item in value or [] if item.get("language") == "EN"), "")
        for country, region, start, end in self.CASES:
            with self.subTest(country=country, region=region):
                self.requests.clear()
                result = self.provider_reply(country, region)
                self.assertEqual(self.requests, ["/PublicHolidays", "/SchoolHolidays"])
                rows = result["feiertage"]
                self.assertTrue(any(r["providerType"] == "School" and (r["von"], r["bis"]) == (start, end) for r in rows))
                self.assertTrue(all(r["country"] == country and r["region"] == region for r in rows))
                for endpoint in ("PublicHolidays", "SchoolHolidays"):
                    filename = f"{region}-{endpoint}-2026.json"
                    raw = (self.FIXTURES / filename).read_bytes()
                    self.assertEqual(hashlib.sha256(raw).hexdigest(), manifest[filename]["sha256"])
                    originals = json.loads(raw)
                    self.assertEqual(len(originals), manifest[filename]["records"])
                    for original in originals:
                        matching = [r for r in rows if (r["von"], r["bis"], r["name"], r["providerType"], r["comment"]) ==
                                    (original["startDate"], original["endDate"], english(original["name"]),
                                     original["type"], english(original.get("comment")))]
                        self.assertEqual(len(matching), 1, original["id"])
                        self.assertEqual(matching[0]["nationwide"], original["nationwide"])
                        self.assertEqual(matching[0]["temporalScope"], original["temporalScope"])
                        self.assertEqual(matching[0]["regions"], sorted(s["code"] for s in original.get("subdivisions", [])))
                self.assertEqual({scope_tuple(s) for s in result["abrufbereiche"]}, {
                    (country, region, kind, "2026-01-01", "2026-12-31")
                    for kind in ("public-holiday", "school-holiday")})

    def test_foreign_and_unreviewed_provider_region_codes_fail_before_http(self):
        for country, invalid in [("IT", "IT-32"), ("ES", "ES-M"), ("PT", "PT-11"),
                                 ("RO", "RO-B"), ("SI", "SI-061"), ("SK", "SK-BL-UNREVIEWED")]:
            for code in (invalid, "DE-BY"):
                with self.subTest(country=country, region=code):
                    def forbidden(url):
                        self.requests.append(url)
                        raise AssertionError("Invalid selection reached HTTP")
                    with self.assertRaisesRegex(RuntimeError, "not available"):
                        self.product["feiertage_abrufen"](country, code, [2026], True, forbidden)
                    self.assertEqual(self.requests, [])

    def test_portuguese_school_cohorts_optional_days_and_italian_end_markers_remain_distinct(self):
        portugal = self.provider_reply("PT", "PT-LI-LI")["feiertage"]
        summer = [r for r in portugal if r["providerType"] == "School" and r["bis"] == "2026-09-10"]
        self.assertEqual([(r["von"], r["comment"]) for r in summer], [
            ("2026-06-06", "9th, 11th and 12th grades"),
            ("2026-06-13", "5th, 6th, 7th, 8th and 10th grades"),
            ("2026-07-01", "Pre-school education and 1st, 2nd, 3rd and 4th grades")])
        optional = [r for r in portugal if r["providerType"] == "Optional"]
        self.assertTrue(any(r["von"] == "2026-06-13" and "PT-LI-LI" in r["regions"] for r in optional))
        self.assertNotIn("2026-06-13", expanded(portugal, "Public"))
        for region, day in (("IT-TR-BZ", "2026-06-16"), ("IT-TR-TN", "2026-06-10")):
            rows = self.provider_reply("IT", region)["feiertage"]
            self.assertTrue(any(r["providerType"] == "EndOfLessons" and r["von"] == r["bis"] == day for r in rows))
            self.assertNotIn(day, expanded(rows, "School"))


def emit_responses(output):
    catalog = read_catalog()
    product = product_functions()
    product["_REGIONAL"]["language"] = "en"
    cases = [{"query": query, "response": fetch(product, query)} for query in selections(catalog)]
    native = json.loads((ROOT / "magnolie-organizer-windows/app/native-i18n.json").read_text())["locales"]
    translations = {locale: {message: message if locale == "en" else native[locale].get(message)
                              for message in MESSAGES} for locale in LOCALES}
    for locale, messages in translations.items():
        for message, value in messages.items():
            if not isinstance(value, str) or not value or locale != "en" and value == message:
                raise AssertionError(f"Missing real native translation: {locale}: {message}")
            if sorted(re.findall(r"%\([^)]+\)[a-z]", message)) != sorted(re.findall(r"%\([^)]+\)[a-z]", value)):
                raise AssertionError(f"Translation placeholder changed: {locale}: {message}")
    sources = [Path(__file__), Path(__file__).with_name("test_holiday_fetch_coverage.py"),
               ROOT / "contracts/holiday-official-catalog.json",
               ROOT / "magnolie-organizer-windows/app/native-i18n.json"]
    sources += [ROOT / "magnolie-organizer/bin" / name for name in
                ("magnolie-organizer", "magnolie_holiday_catalog.py", "magnolie_holiday_catalog_data.py")]
    bindings = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
    profiles = {country: {k: v for k, v in profile.items() if k not in ("entries", "sources")}
                for country, profile in catalog["countries"].items()}
    payload = {"newCountries": NEW_COUNTRIES, "locales": LOCALES, "messages": MESSAGES,
               "translations": translations, "profiles": profiles, "cases": cases, "sourceBindings": bindings}
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(output)
    return len(cases)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--emit-responses":
        print(json.dumps({"emittedCases": emit_responses(sys.argv[2]), "output": sys.argv[2]}))
    else:
        unittest.main(verbosity=2)
