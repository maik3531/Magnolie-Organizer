"""Refs #855/#856: actual provider functions, bounded offline HTTP, no GTK/app startup.

Run with Python's standard-library unittest. MAGNOLIE_HOLIDAY_SOURCE can name
an immutable baseline copy to reproduce the missing-coverage assertions.
"""
import ast
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sys
import unicodedata
import unittest
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = ROOT.parent / "contracts"
if not (CONTRACTS / "holiday-official-catalog.json").is_file():
    CONTRACTS = ROOT / "contracts"
BACKEND = ROOT / "bin"
if not BACKEND.is_dir():
    BACKEND = Path(__file__).resolve().with_name("holiday-backend")
sys.path.insert(0, str(BACKEND))
SOURCE = Path(os.environ.get("MAGNOLIE_HOLIDAY_SOURCE", BACKEND / "magnolie-organizer"))


def product_functions():
    source = ast.parse(SOURCE.read_text(encoding="utf-8"))
    names = {"_ist_iso", "kanonischer_text", "_feiertag_sprache", "_name_waehlen",
             "_openholidays_auswerten", "feiertage_abrufen"}
    # Older sources predate the regional and school-holiday identity helpers.
    optional_helpers = {
        "_openholidays_region_code", "_openholidays_schulgruppen",
        "schulferien_quellen_id_gueltig", "_schulferien_id_gueltig", "_schulferien_zeitraum",
    }
    nodes = [node for node in source.body if isinstance(node, ast.FunctionDef)
             and node.name in names | optional_helpers]
    assert names <= {node.name for node in nodes}
    scope = dict(json=json, re=re, datetime=datetime, unicodedata=unicodedata,
                 _ISO_DATUM=re.compile(r"^\d{4}-\d{2}-\d{2}$"),
                 _=lambda text: text, ngettext=lambda one, many, count: one if count == 1 else many,
                 _REGIONAL={"language": "en"}, FEIERTAG_DIENST="https://openholidaysapi.org",
                 FEIERTAG_ABRUF_MAX=8 * 1024 * 1024,
                 GroessenFehler=type("GroessenFehler", (RuntimeError,), {}))
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), "exec"), scope)
    return scope


def row(**more):
    return {"startDate": "2026-06-01", "endDate": "2026-06-02", "name": "Synthetic holiday",
            "nationwide": False, **more}


def published(fields):
    """A positive national record for the requested year, independent of scope tests."""
    year = fields["validFrom"][:4]
    return [row(startDate=year + "-06-01", endDate=year + "-06-02", nationwide=True)]


def expected_scope(kind="public-holiday", region="DE-SN", year=2026, country="DE"):
    return (country, region, kind, f"{year}-01-01", f"{year}-12-31")


class HolidayCoverageTests(unittest.TestCase):
    def setUp(self):
        self.product = product_functions()
        self.requests = []

    def fetch(self, response=None, **options):
        def http(url):
            uri = urlsplit(url)
            fields = {key: value[0] for key, value in parse_qs(uri.query).items()}
            self.requests.append((uri.path, fields))
            value = response(uri.path, fields) if response else published(fields)
            if isinstance(value, Exception):
                raise value
            return value if isinstance(value, str) else json.dumps(value)
        settings = dict(land="DE", region="DE-SN", jahre=[2026], ferien=True, holer=http)
        settings.update(options)
        return self.product["feiertage_abrufen"](**settings)

    def scopes(self, result):
        return {(item["country"], item["region"], item["art"], item["von"], item["bis"])
                for item in result.get("abrufbereiche", [])}

    def test_empty_pages_do_not_certify_unpublished_years(self):
        result = self.fetch(lambda *_: [])
        self.assertEqual(self.scopes(result), set())
        self.assertEqual(result["feiertage"], [])
        self.assertEqual(len(self.requests), 2)

    def test_fr_department_requests_preserve_school_zone_and_local_public_codes(self):
        departments = ["FR-GE-BR", "FR-GE-HR", "FR-GE-MO"]

        def response(path, fields):
            school = path == "/SchoolHolidays"
            codes = ["FR-GE", "FR-ZB"] if school else departments
            day = "2026-02-15" if school else "2026-12-26"
            return [row(startDate=day, endDate=day, type="School" if school else "Public",
                        temporalScope="FullDay", subdivisions=[{"code": code} for code in codes])]

        for region in departments:
            self.requests.clear()
            result = self.fetch(response, land="FR", region=region)
            self.assertEqual([(path, fields["subdivisionCode"]) for path, fields in self.requests],
                             [("/PublicHolidays", region), ("/SchoolHolidays", region)])
            self.assertEqual([(r["region"], r["regions"]) for r in result["feiertage"]],
                             [(region, ["FR-GE", "FR-ZB"]), (region, departments)])

    def test_opt_out_certifies_only_public_holidays(self):
        result = self.fetch(ferien=False)
        self.assertEqual(self.scopes(result), {expected_scope()})
        self.assertEqual(len(self.requests), 1)

    def test_polish_managed_school_source_never_falls_back_without_region(self):
        result = self.fetch(land="PL", region="", jahre=[2026, 2027, 2028])
        self.assertEqual([(path, fields["validFrom"]) for path, fields in self.requests],
                         [("/PublicHolidays", f"{year}-01-01") for year in (2026, 2027, 2028)])
        self.assertEqual(self.scopes(result),
                         {expected_scope(region="", year=year, country="PL") for year in (2026, 2027, 2028)})
        self.assertTrue(all(state["status"] == "unavailable" for state in result["quellen"]))

    def test_missing_required_region_does_not_certify_school(self):
        result = self.fetch(region="", region_erforderlich=True)
        self.assertEqual(self.scopes(result), {expected_scope(region="")})
        self.assertEqual(len(self.requests), 1)

    def test_country_query_remains_distinct_from_a_subdivision(self):
        result = self.fetch(land="FR", region="", ferien=False)
        self.assertEqual(self.scopes(result), {expected_scope(country="FR", region="")})
        self.assertNotIn("subdivisionCode", self.requests[0][1])

    def test_each_year_region_and_kind_has_its_own_success_scope(self):
        result = self.fetch(region="", jahre=[2027, 2026, 2026],
                            regionen=[("DE-SN", "Saxony"), ("DE-BY", "Bavaria")])
        self.assertEqual(self.scopes(result), {expected_scope(kind, region, year)
            for kind in ("public-holiday", "school-holiday")
            for region in ("DE-SN", "DE-BY") for year in (2026, 2027)})
        self.assertEqual(len(result["abrufbereiche"]), 8)

    def test_one_failed_school_region_does_not_certify_that_region(self):
        def reply(path, fields):
            if path == "/SchoolHolidays" and fields.get("subdivisionCode") == "DE-BY":
                return RuntimeError("Synthetic school service unavailable")
            return published(fields)
        result = self.fetch(reply, region="", regionen=[("DE-SN", "Saxony"), ("DE-BY", "Bavaria")])
        self.assertEqual(self.scopes(result), {expected_scope(region="DE-SN"),
            expected_scope(region="DE-BY"), expected_scope("school-holiday", "DE-SN")})

    def test_failed_later_school_year_preserves_successful_other_years(self):
        def reply(path, fields):
            if path == "/SchoolHolidays" and fields["validFrom"].startswith("2027"):
                return RuntimeError("Synthetic later-year failure")
            return published(fields)
        result = self.fetch(reply, jahre=[2026, 2027])
        self.assertEqual(self.scopes(result), {expected_scope(year=2026), expected_scope(year=2027),
                                             expected_scope("school-holiday", year=2026)})

    def test_unreadable_school_payload_is_not_a_successful_empty_page(self):
        result = self.fetch(lambda path, fields: "not-json" if path == "/SchoolHolidays" else published(fields))
        self.assertEqual(self.scopes(result), {expected_scope()})

    def test_wrong_json_shapes_never_authorize_cache_removal(self):
        for payload in ({}, {"data": {}}, {"data": None}, None, "42", '"wrong"'):
            with self.subTest(payload=payload):
                result = self.fetch(lambda *_: payload, ferien=False)
                self.assertEqual(self.scopes(result), set())
                self.assertEqual(result["feiertage"], [])

    def test_valid_empty_wrapper_has_no_replacement_authority(self):
        result = self.fetch(lambda *_: {"data": []}, ferien=False)
        self.assertEqual(self.scopes(result), set())

    def test_skipped_invalid_row_keeps_valid_rows_without_coverage(self):
        bad = {"startDate": "invalid", "name": "Malformed row"}
        result = self.fetch(lambda *_: [row(), bad], ferien=False)
        self.assertEqual(len(result["feiertage"]), 1)
        self.assertEqual(self.scopes(result), set())

    def test_invalid_end_correction_does_not_certify_coverage(self):
        for end in ("2026-05-31", "2026-06-99", "", None):
            with self.subTest(end=end):
                value = row(); value["endDate"] = end
                result = self.fetch(lambda *_: [value], ferien=False)
                self.assertEqual(len(result["feiertage"]), 1)
                self.assertEqual(result["feiertage"][0]["bis"], "2026-06-01")
                self.assertEqual(self.scopes(result), set())

    def test_missing_required_end_keeps_point_fallback_without_coverage(self):
        value = row(); del value["endDate"]
        result = self.fetch(lambda *_: [value], ferien=False)
        self.assertEqual(result["feiertage"][0]["bis"], "2026-06-01")
        self.assertEqual(self.scopes(result), set())

    def test_missing_required_nationwide_keeps_row_without_coverage(self):
        value = row(); del value["nationwide"]
        result = self.fetch(lambda *_: [value], ferien=False)
        self.assertEqual(len(result["feiertage"]), 1)
        self.assertEqual(self.scopes(result), set())

    def test_unscoped_regional_row_cannot_certify_countrywide_response(self):
        result = self.fetch(lambda *_: [row()], region="", ferien=False)
        self.assertEqual(len(result["feiertage"]), 1)
        self.assertEqual(self.scopes(result), set())

    def test_tolerated_bad_scope_metadata_does_not_certify_coverage(self):
        for extra in ({"subdivisions": None}, {"subdivisions": "DE-SN"},
                      {"subdivisions": [{"code": "../bad"}]},
                      {"subdivisions": [{"code": "DE-SN"}, 17]},
                      {"nationwide": "true"}, {"nationwide": None}):
            with self.subTest(extra=extra):
                result = self.fetch(lambda *_: [row(**extra)], ferien=False)
                self.assertEqual(len(result["feiertage"]), 1)
                self.assertEqual(self.scopes(result), set())

    def test_blank_or_partly_malformed_names_do_not_certify_coverage(self):
        for name in ("   ", [{"language": "EN", "text": "Synthetic"}, 17], []):
            with self.subTest(name=name):
                value = row(); value["name"] = name
                result = self.fetch(lambda *_: [value], ferien=False)
                self.assertEqual(self.scopes(result), set())

    def test_cross_year_full_dates_survive_inclusive_query(self):
        value = row(); value.update(startDate="2025-12-20", endDate="2026-01-05")
        result = self.fetch(lambda *_: [value], ferien=False)
        self.assertEqual(self.scopes(result), {expected_scope()})
        self.assertEqual((result["feiertage"][0]["von"], result["feiertage"][0]["bis"]),
                         ("2025-12-20", "2026-01-05"))

    def test_rows_outside_requested_year_do_not_certify_it(self):
        for start, end in (("2025-01-01", "2025-12-31"), ("2027-01-01", "2027-01-02")):
            with self.subTest(start=start):
                value = row(); value.update(startDate=start, endDate=end)
                result = self.fetch(lambda *_: [value], ferien=False)
                self.assertEqual(self.scopes(result), set())
                self.assertEqual(len(result["feiertage"]), 1)

    def test_wrong_country_or_unrelated_region_does_not_certify_query(self):
        for code in ("AT-9", "DE-BY"):
            with self.subTest(code=code):
                result = self.fetch(lambda *_: [row(subdivisions=[{"code": code}])], ferien=False)
                self.assertEqual(self.scopes(result), set())
                self.assertEqual(len(result["feiertage"]), 1)

    def test_parent_child_and_short_region_codes_are_related(self):
        for code in ("DE", "DE-SN", "DE-SN-TEST", "SN"):
            with self.subTest(code=code):
                result = self.fetch(lambda *_: [row(subdivisions=[{"code": code}])], ferien=False)
                self.assertEqual(self.scopes(result), {expected_scope()})

    def test_nationwide_row_can_be_returned_by_subdivision_query(self):
        result = self.fetch(lambda *_: [row(nationwide=True)], ferien=False)
        self.assertTrue(result["feiertage"][0]["nationwide"])
        self.assertEqual(self.scopes(result), {expected_scope()})

    def test_invalid_requested_subdivision_fails_before_http(self):
        with self.assertRaisesRegex(RuntimeError, "not available"):
            self.fetch(region="AT-9")
        self.assertEqual(self.requests, [])

    def test_public_failure_keeps_existing_whole_operation_error(self):
        with self.assertRaisesRegex(RuntimeError, "Synthetic public failure"):
            self.fetch(lambda *_: RuntimeError("Synthetic public failure"))

    def test_byte_limit_failure_is_not_downgraded_to_school_absence(self):
        self.product["FEIERTAG_ABRUF_MAX"] = 4
        with self.assertRaises(self.product["GroessenFehler"]):
            self.fetch(lambda path, _: [] if path == "/PublicHolidays" else [row()])

    def test_original_parser_list_call_remains_supported(self):
        result = self.product["_openholidays_auswerten"](json.dumps([row()]), "school-holiday")
        self.assertIsInstance(result, list)
        self.assertEqual((result[0]["von"], result[0]["bis"]), ("2026-06-01", "2026-06-02"))

    # Official /Subdivisions?countryIsoCode=AT response, captured 28.11.2026.
    # Keep ISO identities in stored data; API `code` differs from `isoCode`.
    AUSTRIAN_CODES = {"AT-1": "AT-BL", "AT-2": "AT-KÄ", "AT-3": "AT-NÖ",
                      "AT-4": "AT-OÖ", "AT-5": "AT-SB", "AT-6": "AT-SM",
                      "AT-7": "AT-TI", "AT-8": "AT-VA", "AT-9": "AT-WI"}

    def test_all_nine_austrian_requests_use_provider_codes_with_iso_coverage(self):
        for iso, provider in self.AUSTRIAN_CODES.items():
            with self.subTest(iso=iso):
                self.requests.clear()
                result = self.fetch(land="AT", region=iso)
                self.assertEqual([fields["subdivisionCode"] for _, fields in self.requests], [provider, provider])
                self.assertEqual(self.scopes(result), {expected_scope(country="AT", region=iso),
                    expected_scope("school-holiday", country="AT", region=iso)})

    def test_all_nine_austrian_response_aliases_return_to_iso_identity(self):
        for iso, provider in self.AUSTRIAN_CODES.items():
            with self.subTest(iso=iso):
                result = self.fetch(lambda *_: [row(subdivisions=[{"code": provider}])], land="AT", region=iso)
                self.assertEqual(self.scopes(result), {expected_scope(country="AT", region=iso),
                    expected_scope("school-holiday", country="AT", region=iso)})
                for actual in result["feiertage"]:
                    self.assertEqual(actual["region"], iso)
                    self.assertEqual(actual["regions"], [iso])
                    self.assertEqual(actual["country"], "AT")

    def test_vienna_group_preserves_lower_austria_and_burgenland_iso_scopes(self):
        value = row(subdivisions=[{"code": "AT-BL"}, {"code": "AT-NÖ"}, {"code": "AT-WI"}])
        result = self.fetch(lambda *_: [value], land="AT", region="AT-9")
        self.assertEqual(self.scopes(result), {expected_scope(country="AT", region="AT-9"),
            expected_scope("school-holiday", country="AT", region="AT-9")})
        self.assertEqual(result["feiertage"][0]["regions"], ["AT-1", "AT-3", "AT-9"])

    def test_known_austrian_iso_responses_and_unicode_normalization_remain_valid(self):
        for code in ("AT-3", "AT-NÖ", "AT-NO\u0308"):
            with self.subTest(code=code):
                result = self.fetch(lambda *_: [row(subdivisions=[{"code": code}])], land="AT", region="AT-3", ferien=False)
                self.assertEqual(self.scopes(result), {expected_scope(country="AT", region="AT-3")})
                self.assertEqual(result["feiertage"][0]["regions"], ["AT-3"])

    def test_unknown_austrian_response_codes_never_confirm_region_or_country(self):
        for region in ("AT-9", ""):
            for code in ("AT-UNKNOWN", "AT-9-UNKNOWN", "AT-Ü", "AT-99"):
                with self.subTest(region=region, code=code):
                    result = self.fetch(lambda *_: [row(subdivisions=[{"code": code}])], land="AT", region=region, ferien=False)
                    self.assertEqual(self.scopes(result), set())

    def test_mixed_known_and_unknown_austrian_response_is_not_complete(self):
        result = self.fetch(lambda *_: [row(subdivisions=[{"code": "AT-WI"}, {"code": "AT-9-UNKNOWN"}])],
                            land="AT", region="AT-9", ferien=False)
        self.assertEqual(self.scopes(result), set())
        self.assertEqual(result["feiertage"][0]["regions"], ["AT-9"])

    def test_every_austrian_response_scope_must_be_known_even_if_nationwide(self):
        for region in ("", "AT-9"):
            for nationwide in (False, True):
                for codes in (["WI"], ["9"], ["AT"], ["DE-SN"], ["AT-WI", "WI"]):
                    with self.subTest(region=region, nationwide=nationwide, codes=codes):
                        value = row(nationwide=nationwide, subdivisions=[{"code": code} for code in codes])
                        result = self.fetch(lambda *_: [value], land="AT", region=region, ferien=False)
                        self.assertEqual(self.scopes(result), set())

    def test_unknown_austrian_request_fails_before_network(self):
        for code in ("AT-99", "AT-WI", "AT-9-UNKNOWN"):
            with self.subTest(code=code):
                self.requests.clear()
                with self.assertRaisesRegex(RuntimeError, "not available"):
                    self.fetch(land="AT", region=code)
                self.assertEqual(self.requests, [])

    def test_austrian_all_regions_and_opt_out_keep_original_scope_contract(self):
        result = self.fetch(land="AT", region="", ferien=False,
                            regionen=[("AT-2", "Carinthia"), ("AT-9", "Vienna")])
        self.assertEqual([fields["subdivisionCode"] for _, fields in self.requests], ["AT-KÄ", "AT-WI"])
        self.assertEqual(self.scopes(result), {expected_scope(country="AT", region="AT-2"),
            expected_scope(country="AT", region="AT-9")})
        self.assertTrue(all(path == "/PublicHolidays" for path, _ in self.requests))


if __name__ == "__main__":
    unittest.main(verbosity=2)
