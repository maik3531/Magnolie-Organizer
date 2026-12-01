"""Refs #860: actual mixed-source entry point, exact source scope and failure isolation."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from test_holiday_fetch_coverage import product_functions, published
import magnolie_holiday_catalog_data as data
from magnolie_holiday_catalog import routed_holidays


class MultiSourceTests(unittest.TestCase):
    def setUp(self):
        self.product = product_functions()
        self.requests = []
        self.routing = json.loads(data.ROUTING_JSON)

    def fetch(self, region="PL-MZ", years=(2026,), school=True, regions=None, reply=None, country="PL"):
        def http(url):
            uri = urlsplit(url)
            fields = {key: value[0] for key, value in parse_qs(uri.query).items()}
            self.requests.append((uri.path, fields))
            if reply is not None:
                return reply(uri.path, fields)
            return json.dumps(published(fields))
        return self.product["feiertage_abrufen"](country, region, list(years), school, http, regionen=regions)

    def test_czech_prague_groups_and_district_keep_official_spring_dates(self):
        expected = {
            "CZ-PR-1-5": {2027: ("2027-02-22", "2027-02-28"), 2028: ("2028-03-06", "2028-03-12")},
            "CZ-PR-6-10": {2027: ("2027-03-01", "2027-03-07"), 2028: ("2028-03-13", "2028-03-19")},
            "CZ-ST-BN": {2027: ("2027-02-15", "2027-02-21"), 2028: ("2028-02-28", "2028-03-05")},
        }
        for region, years in expected.items():
            for year, interval in years.items():
                with self.subTest(region=region, year=year):
                    self.requests.clear()
                    result = self.fetch(region, (year,), country="CZ")
                    self.assertEqual([(path, fields.get("subdivisionCode")) for path, fields in self.requests],
                                     [("/PublicHolidays", "CZ-PR" if region.startswith("CZ-PR-") else region)])
                    school = self.schools(result)
                    self.assertEqual(len(school), 8 if year == 2027 else 5)
                    spring = [row for row in school if row["sourceRecordId"].startswith("spring-")]
                    self.assertEqual([(row["von"], row["bis"]) for row in spring], [interval])
                    self.assertTrue(all(row["sourceId"] == "cz-msmt-general" and row["sourceScope"] == "general-school-calendar"
                                        and row["region"] == region and row["regions"] == [region] and not row["nationwide"]
                                        for row in school))
                    self.assertTrue(all(scope["art"] == "public-holiday" and scope["region"] == region
                                        for scope in result["abrufbereiche"]))
                    self.assertFalse(any(row["von"] <= "2027-10-28" <= row["bis"] for row in school))

    def test_czech_missing_and_unpublished_scopes_never_fall_back(self):
        for region, year in (("", 2027), ("CZ-PR-1-5", 2025), ("CZ-PR-6-10", 2029)):
            with self.subTest(region=region, year=year):
                self.requests.clear()
                result = self.fetch(region, (year,), country="CZ")
                self.assertEqual(self.schools(result), [])
                self.assertEqual([path for path, _ in self.requests], ["/PublicHolidays"])
                self.assertTrue(all(state["status"] == "unavailable" for state in result["quellen"]))
        result = self.fetch("CZ-ST-BN", (2026,), country="CZ")
        self.assertEqual(len(self.schools(result)), 2)
        self.assertTrue(all(row["von"] >= "2026-09-01" for row in self.schools(result)))

    def test_czech_public_alias_works_without_school_and_keeps_administrative_scope(self):
        def public(_path, fields):
            rows = published(fields)
            rows[0].update(nationwide=False, subdivisions=[{"code": "CZ-PR"}])
            return json.dumps(rows)
        result = self.fetch("CZ-PR-6-10", (2027,), school=False, reply=public, country="CZ")
        self.assertEqual(self.requests[0][1]["subdivisionCode"], "CZ-PR")
        self.assertEqual(len(result["feiertage"]), 1)
        self.assertEqual(result["feiertage"][0]["region"], "CZ-PR-6-10")
        self.assertEqual(result["feiertage"][0]["regions"], ["CZ-PR"])
        self.assertEqual(result["abrufbereiche"][0]["region"], "CZ-PR-6-10")
        self.assertEqual(result["quellen"], [])

    def test_czech_unknown_regions_are_rejected_before_http(self):
        for region in ("CZ-PR", "CZ-PR-UNKNOWN", "CZ-ST", "DE-SN"):
            with self.subTest(region=region), self.assertRaisesRegex(RuntimeError, "not available"):
                self.fetch(region, (2027,), country="CZ")
        self.assertEqual(self.requests, [])

    def test_czech_public_failure_retains_reviewed_school_and_selected_receipt(self):
        def fail(*_):
            raise RuntimeError("HTTP 503")
        result = self.fetch("CZ-PR-1-5", (2027,), reply=fail, country="CZ")
        self.assertEqual(len(self.schools(result)), 8)
        self.assertEqual(result["abrufbereiche"], [])
        self.assertEqual({state["status"] for state in result["quellen"]}, {"verified", "failed"})
        self.assertTrue(all(state["region"] == "CZ-PR-1-5" for state in result["quellen"]))

    def test_malformed_public_alias_metadata_fails_before_http(self):
        for aliases in (None, [], {"CZ": []}, {"CZ": {"CZ-PR-1-5": 7}},
                        {"CZ": {"CZ-PR-1-5": "DE-SN"}}, {"CZ": {"CZ-PR-1-5": "CZ-PR-1-5"}},
                        {"CZ": {"CZ-PR-1-5": "CZ-PR-6-10", "CZ-PR-6-10": "CZ-PR"}}):
            routing = deepcopy(self.routing)
            routing["publicRegionAliases"] = aliases
            with self.subTest(aliases=aliases), patch.object(data, "ROUTING_JSON", json.dumps(routing)), \
                    self.assertRaisesRegex(RuntimeError, "unreadable"):
                self.fetch("CZ-PR-1-5", (2027,), country="CZ")
        self.assertEqual(self.requests, [])

    @staticmethod
    def schools(result):
        return [row for row in result["feiertage"] if row["art"] == "school-holiday"]

    def route(self, routing, region="PL-MZ", years=(2026,)):
        return routed_holidays("PL", [(region, "")], list(years), True, routing_json=json.dumps(routing))

    def test_real_entry_point_combines_public_api_and_ministry_school_facts(self):
        result = self.fetch()
        self.assertEqual([path for path, _ in self.requests], ["/PublicHolidays"])
        school = self.schools(result)
        self.assertEqual({(row["von"], row["bis"]) for row in school}, {
            ("2026-01-19", "2026-02-01"), ("2026-04-02", "2026-04-07"),
            ("2026-06-27", "2026-08-31"), ("2026-12-23", "2026-12-31")})
        self.assertTrue(all(row["sourceId"] == "pl-men-general" and row["sourceRecordId"]
                            and row["sourceRevision"] == self.routing["sources"]["pl-men-general"]["revision"]
                            and row["sourceScope"] == "general-public-school" for row in school))
        self.assertTrue(all(not row["nationwide"] and row["region"] == "PL-MZ"
                            and row["regions"] == ["PL-MZ"] for row in school))
        self.assertTrue(all(scope["art"] == "public-holiday" for scope in result["abrufbereiche"]))
        public = [row for row in result["feiertage"] if row["art"] == "public-holiday"]
        self.assertEqual(len(public), 1)
        self.assertNotIn("sourceId", public[0])  # A working legacy API is not a reviewed source.
        self.assertEqual(result["quellen"][0]["status"], "verified")

    def test_provider_codes_bind_real_voivodeships_without_letter_guessing(self):
        for code, expected in {"PL-LB": "2027-02-01", "PL-LU": "2027-02-15",
                               "PL-PD": "2027-01-18", "PL-PK": "2027-01-18",
                               "PL-SK": "2027-01-18", "PL-SL": "2027-02-01"}.items():
            with self.subTest(code=code):
                rows = self.schools(self.fetch(code, (2027,)))
                winter = next(row for row in rows if row["sourceRecordId"].startswith("winter-"))
                self.assertEqual(winter["von"], expected)
                self.assertEqual(winter["regions"], [code])

    def test_2028_has_only_published_winter_not_invented_whole_year(self):
        result = self.fetch(years=(2028,))
        self.assertEqual([(row["von"], row["bis"]) for row in self.schools(result)],
                         [("2028-01-31", "2028-02-13")])
        self.assertFalse(any(scope["art"] == "school-holiday" for scope in result["abrufbereiche"]))
        self.assertTrue(all(path != "/SchoolHolidays" for path, _ in self.requests))

    def test_2025_christmas_ends_december31_and_does_not_invent_new_year(self):
        result = self.fetch(years=(2025, 2026))
        row = next(row for row in self.schools(result) if row["sourceRecordId"] == "christmas-2025-2026")
        self.assertEqual((row["von"], row["bis"]), ("2025-12-22", "2025-12-31"))

    def test_missing_region_foreign_region_and_unpublished_year_stay_unavailable(self):
        for region, years in (("", (2026,)), ("DE-SN", (2026,)), ("PL-MZ-UNKNOWN", (2026,)), ("PL-MZ", (2029,))):
            with self.subTest(region=region, years=years):
                result = self.route(self.routing, region, years)
                self.assertEqual(result["feiertage"], [])
                self.assertEqual(result["abrufbereiche"], [])
                self.assertEqual(result["managedKinds"], {"school-holiday"})
                self.assertTrue(all(state["status"] == "unavailable" for state in result["quellen"]))

    def test_school_opt_out_leaves_public_fetch_unchanged(self):
        result = self.fetch(school=False)
        self.assertEqual(self.schools(result), [])
        self.assertEqual(result["quellen"], [])
        self.assertEqual([path for path, _ in self.requests], ["/PublicHolidays"])

    def test_multiple_regions_keep_independent_record_and_receipt_identity(self):
        result = self.fetch(region="", regions=[("PL-MZ", "Mazowieckie"), ("PL-DS", "Dolnośląskie")])
        schools = self.schools(result)
        self.assertEqual(len(schools), 8)
        self.assertTrue(all(len(row["regions"]) == 1 and row["regions"] == [row["region"]] for row in schools))
        self.assertEqual({state["region"] for state in result["quellen"]}, {"PL-MZ", "PL-DS"})
        self.assertEqual(len({(row["sourceRecordId"], row["region"]) for row in schools}), 8)

    def test_school_facts_survive_independent_public_service_failure(self):
        def unavailable(*_):
            raise RuntimeError("HTTP 503")
        result = self.fetch(reply=unavailable)
        self.assertEqual(len(self.schools(result)), 4)
        self.assertEqual(result["abrufbereiche"], [])
        self.assertEqual({state["status"] for state in result["quellen"]}, {"verified", "failed"})
        self.assertTrue(all(state["sourceRevision"] == "" for state in result["quellen"] if state["status"] == "failed"))

    def test_failure_without_any_verified_data_remains_operation_error(self):
        def unavailable(*_):
            raise RuntimeError("HTTP 503")
        with self.assertRaisesRegex(RuntimeError, "503"):
            self.fetch(years=(2029,), reply=unavailable)

    def test_malformed_public_date_types_do_not_discard_verified_school_source(self):
        for key in ("startDate", "endDate"):
            with self.subTest(key=key):
                def malformed(_path, fields):
                    row = published(fields)[0]
                    row[key] = 123
                    return json.dumps([row])
                result = self.fetch(reply=malformed)
                self.assertEqual(len(self.schools(result)), 4)
                self.assertEqual(result["abrufbereiche"], [])
                self.assertTrue(any(state["status"] == "failed" for state in result["quellen"]))

    def test_resource_limits_and_wrapped_timeouts_are_not_successful_partial_imports(self):
        for error in (self.product["GroessenFehler"]("limit"), TimeoutError("timeout")):
            with self.subTest(error=type(error).__name__):
                def fail(*_):
                    raise error
                with self.assertRaises(type(error)):
                    self.fetch(reply=fail)
        def wrapped(*_):
            try:
                raise TimeoutError("timeout")
            except TimeoutError as error:
                raise RuntimeError("translated timeout") from error
        with self.assertRaisesRegex(RuntimeError, "translated timeout"):
            self.fetch(reply=wrapped)

    def test_blocked_unverified_retired_sources_do_not_use_old_school_endpoint(self):
        for status in ("blocked", "unverified", "retired"):
            routing = deepcopy(self.routing)
            routing["sources"]["pl-men-general"]["status"] = status
            with self.subTest(status=status), patch.object(data, "ROUTING_JSON", json.dumps(routing)):
                result = self.fetch()
                self.assertEqual(self.schools(result), [])
                self.assertEqual(result["quellen"][0]["status"], "unavailable")
        self.assertTrue(all(path == "/PublicHolidays" for path, _ in self.requests))

    def test_only_explicitly_eligible_secondary_source_may_be_selected(self):
        routing = deepcopy(self.routing)
        second = deepcopy(routing["sources"]["pl-men-general"])
        routing["sources"]["pl-men-general"]["status"] = "blocked"
        routing["sources"]["secondary-ministry"] = second
        routing["policies"][0]["sources"].append("secondary-ministry")
        result = self.route(routing)
        self.assertTrue(result["feiertage"])
        self.assertTrue(all(row["sourceId"] == "secondary-ministry" for row in result["feiertage"]))
        second["years"] = [2028]
        self.assertEqual(self.route(routing)["feiertage"], [])

    def test_invalid_metadata_and_absent_calendar_fail_closed(self):
        for key, value in (("revision", "not-a-digest"), ("scope", "school/unknown"), ("regions", ["DE-SN"]),
                           ("years", [True]), ("requiresRegion", "true"), ("calendar", None)):
            routing = deepcopy(self.routing)
            routing["sources"]["pl-men-general"][key] = value
            with self.subTest(key=key), self.assertRaisesRegex(RuntimeError, "unreadable"):
                self.route(routing)
        routing = deepcopy(self.routing)
        del routing["sources"]["pl-men-general"]["calendar"]
        with self.assertRaisesRegex(RuntimeError, "unreadable"):
            self.route(routing)

    def test_bad_record_identity_fails_closed(self):
        routing = deepcopy(self.routing)
        routing["sources"]["pl-men-general"]["calendar"]["entries"][1]["sourceRecordId"] = "winter/unsafe"
        with self.assertRaisesRegex(RuntimeError, "unreadable"):
            self.route(routing)

    def test_legacy_polish_hold_remains_when_policy_is_deliberately_absent(self):
        with patch.object(data, "ROUTING_JSON", '{"schemaVersion":1,"sources":{},"policies":[]}'):
            self.fetch(years=(2026, 2027, 2028))
        self.assertEqual([(path, fields["validFrom"]) for path, fields in self.requests if path == "/SchoolHolidays"],
                         [("/SchoolHolidays", "2028-01-01")])


if __name__ == "__main__":
    unittest.main()
