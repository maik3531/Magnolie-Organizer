"""Refs #860: synthetic regional ownership, real Linux router and provider host.

No synthetic dates/profile are in the product registry. This is a staged
Linux-only candidate, not an activation of a German holiday source.
"""
import json
import unittest
from unittest.mock import patch
from test_holiday_multisource import MultiSourceTests
from test_holiday_fetch_coverage import published
import magnolie_holiday_catalog_data as data
from magnolie_holiday_catalog import routed_holidays


class RegionalOwnershipTests(unittest.TestCase):
    def setUp(self):
        self.host = MultiSourceTests()
        self.host.setUp()
        self.routing = self.host.routing
        self.policy = {"country": "DE", "art": "school-holiday", "sources": ["synthetic-de-sn"],
                       "managedRegions": ["DE-SN"]}
        self.profile = {"provider": "official-catalog", "country": "DE", "art": "school-holiday",
                        "status": "verified", "revision": "a" * 64, "scope": "synthetic-only",
                        "requiresRegion": True, "regions": ["DE-SN"], "years": [2026],
                        "calendar": {"regions": ["DE-SN"], "publicYears": [], "schoolYears": [2026],
                                     "publicCoverage": {}, "schoolCoverage": {}, "entries": [
                        {"country": "DE", "art": "school-holiday", "von": "2026-02-01",
                         "bis": "2026-02-02", "name": "Synthetic official school", "comment": "",
                         "providerType": "School", "temporalScope": "FullDay", "nationwide": False,
                         "regions": ["DE-SN"], "sourceRecordId": "synthetic-1"}]}}
        self.routing["policies"].append(self.policy)
        self.routing["sources"]["synthetic-de-sn"] = self.profile

    def fetch(self, region="DE-SN", year=2026, regions=None, reply=None, school=True):
        self.host.requests.clear()
        with patch.object(data, "ROUTING_JSON", json.dumps(self.routing)):
            return self.host.fetch(region, (year,), school, regions, reply, country="DE")

    def calls(self):
        return [(path, fields.get("subdivisionCode", "")) for path, fields in self.host.requests]

    def test_exact_owned_and_unpublished(self):
        result = self.fetch()
        self.assertEqual(self.calls(), [("/PublicHolidays", "DE-SN")])
        self.assertEqual([(x["sourceId"], x["regions"]) for x in self.host.schools(result)],
                         [("synthetic-de-sn", ["DE-SN"])])
        self.assertFalse(any(x["art"] == "school-holiday" for x in result["abrufbereiche"]))
        result = self.fetch(year=2027)
        self.assertEqual(self.calls(), [("/PublicHolidays", "DE-SN")])
        self.assertEqual(self.host.schools(result), [])
        self.assertEqual(result["quellen"][0]["status"], "unavailable")

    def test_sibling_keeps_existing_query_but_not_national_authority(self):
        result = self.fetch("DE-BY")
        self.assertEqual(self.calls(), [("/PublicHolidays", "DE-BY"), ("/SchoolHolidays", "DE-BY")])
        school = self.host.schools(result)
        self.assertEqual(len(school), 1)
        self.assertEqual(school[0]["regions"], ["DE-BY"])
        self.assertFalse(school[0]["nationwide"])
        self.assertNotIn("sourceId", school[0])
        self.assertFalse(any(x["art"] == "school-holiday" for x in result["abrufbereiche"]))
        self.assertEqual(result["quellen"], [])

    def test_mixed_selection_does_not_globally_block_or_leak(self):
        result = self.fetch("", regions=[("DE-SN", "Saxony"), ("DE-BY", "Bavaria")])
        self.assertEqual(self.calls(), [("/PublicHolidays", "DE-SN"), ("/PublicHolidays", "DE-BY"),
                                       ("/SchoolHolidays", "DE-BY")])
        school = self.host.schools(result)
        self.assertEqual(len(school), 2)
        self.assertEqual({(x.get("sourceId", ""), tuple(x["regions"]), x["nationwide"]) for x in school},
                         {("synthetic-de-sn", ("DE-SN",), False), ("", ("DE-BY",), False)})
        self.assertEqual([x["region"] for x in result["quellen"]], ["DE-SN"])

    def test_unselected_and_blocked_never_fall_back(self):
        result = self.fetch("")
        self.assertEqual(self.calls(), [("/PublicHolidays", "")])
        self.assertEqual(result["quellen"][0]["status"], "unavailable")
        self.profile["status"] = "blocked"
        result = self.fetch()
        self.assertEqual(self.calls(), [("/PublicHolidays", "DE-SN")])
        self.assertEqual(result["quellen"][0]["status"], "unavailable")
        result = self.fetch("DE-BY")
        self.assertIn(("/SchoolHolidays", "DE-BY"), self.calls())

    def test_sibling_rejects_managed_and_out_of_year_rows(self):
        def reply(path, fields):
            if path == "/PublicHolidays":
                return json.dumps(published(fields))
            base = {"startDate": "2026-03-01", "endDate": "2026-03-02", "nationwide": False}
            return json.dumps([dict(base, name="wrong area", subdivisions=[{"code": "DE-SN"}]),
                               dict(base, name="wrong year", startDate="2027-03-01", endDate="2027-03-02",
                                    subdivisions=[{"code": "DE-BY"}]),
                               dict(base, name="right area", subdivisions=[{"code": "DE-BY"}])])
        result = self.fetch("DE-BY", reply=reply)
        self.assertEqual([(x["name"], x["regions"]) for x in self.host.schools(result)],
                         [("right area", ["DE-BY"])])

    def test_invalid_ownership_rejected_before_provider(self):
        for invalid in (None, [], "DE-SN", ["DE-SN", "DE-SN"], ["FR-GP"], [""]):
            self.policy["managedRegions"] = invalid
            with self.subTest(invalid=invalid), self.assertRaisesRegex(RuntimeError, "unreadable"):
                self.fetch("DE-BY")
            self.assertEqual(self.calls(), [])
        self.policy["managedRegions"] = ["DE-SN"]
        self.profile["regions"] = ["DE-BY"]
        with self.assertRaisesRegex(RuntimeError, "unreadable"):
            self.fetch("DE-BY")

    def test_opt_out_and_original_countrywide_policies(self):
        result = self.fetch("DE-BY", school=False)
        self.assertEqual(self.calls(), [("/PublicHolidays", "DE-BY")])
        self.assertEqual(result["quellen"], [])
        for country, region in (("PL", "PL-MZ"), ("CZ", "CZ-PR-1-5")):
            result = routed_holidays(country, [(region, "")], [2029], True, routing_json=json.dumps(self.routing))
            self.assertEqual(result["managedKinds"], {"school-holiday"})
            self.assertEqual(result["feiertage"], [])
            self.assertEqual(result["quellen"][0]["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
