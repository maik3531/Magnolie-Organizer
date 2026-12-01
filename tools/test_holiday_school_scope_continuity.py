"""Refs #860: school scope must not change silently with the selected year."""
import hashlib
import json
import unittest

from generate_holiday_catalog import validated_routing


CATALOG = {"countries": {}}
PROVIDER = {"countries": {"DE": {"regions": ["DE-SN", "DE-BY"]}}}


def profile(scope, year, region="DE-SN", status="verified", art="school-holiday"):
    regions = [region] if region else []
    kind = "school" if art == "school-holiday" else "public"
    calendar = {
        "regions": regions, "schoolYears": [year] if kind == "school" else [],
        "publicYears": [year] if kind == "public" else [],
        "schoolCoverage": {}, "publicCoverage": {},
        "sources": [{"id": "synthetic", "url": "https://example.invalid/fixture", "sha256": "a" * 64}],
        "entries": [{"sourceRecordId": "synthetic-row", "sourceIds": ["synthetic"],
                     "country": "DE", "art": art, "providerType": "School" if kind == "school" else "Public",
                     "temporalScope": "FullDay", "von": f"{year}-02-01", "bis": f"{year}-02-02",
                     "name": "Synthetic", "names": {"en": "Synthetic"}, "comment": "",
                     "regions": regions, "nationwide": not regions}],
    }
    revision = hashlib.sha256(json.dumps(calendar, ensure_ascii=False, sort_keys=True,
                                        separators=(",", ":")).encode("utf-8")).hexdigest()
    return {"country": "DE", "art": art, "provider": "official-catalog", "status": status,
            "scope": scope, "requiresRegion": bool(region), "name": "Synthetic",
            "url": "https://example.invalid/fixture", "reviewedOn": "2026-12-01",
            "regions": regions, "regionNames": {r: {"en": r} for r in regions},
            "regionParents": {r: [] for r in regions}, "years": [year],
            "calendar": calendar, "revision": revision}


def check(left, right):
    data = {"schemaVersion": 1, "sources": {"left": left, "right": right},
            "policies": [{"country": "DE", "art": left["art"], "sources": ["left", "right"]}]}
    return validated_routing(CATALOG, PROVIDER, data)


class SchoolScopeContinuityTests(unittest.TestCase):
    def test_same_region_disjoint_years_requires_selector(self):
        with self.assertRaisesRegex(AssertionError, "exclusive school scopes"):
            check(profile("general", 2026), profile("vocational", 2027))

    def test_same_national_selection_disjoint_years_requires_selector(self):
        with self.assertRaisesRegex(AssertionError, "exclusive school scopes"):
            check(profile("general", 2026, ""), profile("vocational", 2027, ""))

    def test_same_region_same_year_still_rejected(self):
        with self.assertRaisesRegex(AssertionError, "exclusive school scopes"):
            check(profile("general", 2026), profile("vocational", 2026))

    def test_same_scope_new_source_year_allowed(self):
        self.assertIsNotNone(check(profile("general", 2026), profile("general", 2027)))

    def test_disjoint_regions_allow_different_scope(self):
        self.assertIsNotNone(check(profile("general", 2026), profile("vocational", 2026, "DE-BY")))

    def test_nonverified_alternatives_not_activated(self):
        for status in ("unverified", "blocked", "retired"):
            with self.subTest(status=status):
                self.assertIsNotNone(check(profile("general", 2026), profile("vocational", 2027, status=status)))

    def test_public_kind_not_affected(self):
        self.assertIsNotNone(check(profile("statutory", 2026, art="public-holiday"),
                                   profile("bank", 2027, art="public-holiday")))


if __name__ == "__main__":
    unittest.main()
