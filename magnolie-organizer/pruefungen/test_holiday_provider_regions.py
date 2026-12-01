"""#860: actual provider adapter against 32 captured subdivision responses.

The public ODbL fixtures are exact HTTP responses, not filtered country data.
--emit-responses supplies the complete desktop tests with actual adapter output.
"""
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import sys
import unittest
from urllib.parse import parse_qs, urlsplit

from test_holiday_fetch_coverage import product_functions

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "contracts/fixtures/holiday-provider-regions-2026-11-30"
REGISTRY = json.loads((ROOT / "contracts/holiday-provider-regions.json").read_text())
MANIFEST = json.loads((FIXTURES / "source-manifest.json").read_text())
COUNTS = {"IT": 126, "ES": 76, "PT": 328, "RO": 42, "SI": 214, "SK": 8}


def actual_responses():
    product = product_functions()
    product["_REGIONAL"]["language"] = "en"
    captures = {}
    for source in MANIFEST["sources"]:
        raw = (FIXTURES / source["file"]).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == source["sha256"]
        assert len(json.loads(raw)) == source["records"]
        fields = {k: v[0] for k, v in parse_qs(urlsplit(source["url"]).query).items()}
        key = (source["country"], source["region"], urlsplit(source["url"]).path)
        captures[key] = (raw.decode(), fields)
    cases = []
    for country, region in sorted({key[:2] for key in captures}):
        requests = []

        def http(url):
            parsed = urlsplit(url)
            fields = {k: v[0] for k, v in parse_qs(parsed.query).items()}
            requests.append({"path": parsed.path, "fields": fields})
            raw, original = captures[(country, region, parsed.path)]
            assert fields == original, (fields, original)
            return raw

        query = {"land": country, "region": region, "jahre": [2026], "ferien": True}
        response = product["feiertage_abrufen"](**query, holer=http)
        assert len(requests) == 2
        cases.append({"query": query, "response": response, "requests": requests})
    return {"profiles": REGISTRY["countries"], "cases": cases,
            "locales": "en de fr es it nl pt ru cs pl hsb da nb hi zh_CN ja ar uk be tr".split()}


def days(rows, provider):
    result = set()
    for row in rows:
        if row["providerType"] != provider or row["temporalScope"] != "FullDay":
            continue
        start, end = date.fromisoformat(row["von"]), date.fromisoformat(row["bis"])
        while start <= end:
            result.add(start.isoformat())
            start += timedelta(days=1)
    return result


class ProviderRegionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.actual = actual_responses()

    def rows(self, region):
        return next(case["response"]["feiertage"] for case in self.actual["cases"]
                    if case["query"]["region"] == region)

    def test_real_capture_integrity_and_exact_provider_route(self):
        self.assertEqual(len(MANIFEST["sources"]), 32)
        self.assertEqual(len(self.actual["cases"]), 16)
        self.assertEqual(sum(s["records"] for s in MANIFEST["sources"]), 301)
        self.assertTrue(all(s["status"] == 200 and s["fetchedAt"] and s["url"].startswith(
            "https://openholidaysapi.org/") for s in MANIFEST["sources"]))

    def test_native_setup_uses_exact_same_country_bound_regions(self):
        from magnolie_holiday_catalog_data import PROVIDER_REGIONS, PROVIDER_REGION_NAMES
        from magnolie_setup_ui import REGIONS_BY_COUNTRY, school_holiday_region
        for country, count in COUNTS.items():
            with self.subTest(country=country):
                profile = REGISTRY["countries"][country]
                self.assertEqual(len(profile["regions"]), count)
                self.assertEqual(PROVIDER_REGIONS[country], profile["regions"])
                self.assertEqual(list(REGIONS_BY_COUNTRY[country]), PROVIDER_REGION_NAMES[country])
                for code in profile["regions"]:
                    self.assertEqual(school_holiday_region(country, code)[0], code)
                    self.assertEqual(school_holiday_region("DE", code), ("", ""))
                self.assertEqual(school_holiday_region(country, "DE-SN"), ("", ""))
                self.assertEqual(school_holiday_region(country, country + "-UNREVIEWED"), ("", ""))

    def test_unknown_foreign_and_previous_country_regions_fail_before_http(self):
        product = product_functions()
        for country in COUNTS:
            for region in ("DE-SN", country + "-UNREVIEWED"):
                with self.subTest(country=country, region=region):
                    def forbidden(url):
                        self.fail("Invalid scope reached HTTP: " + url)
                    with self.assertRaisesRegex(RuntimeError, "not available"):
                        product["feiertage_abrufen"](country, region, [2026], True, forbidden)

    def test_unpublished_empty_year_cannot_erase_existing_calendar(self):
        product = product_functions()
        for country, region in (("ES", "ES-CT"), ("IT", "IT-TR-BZ"), ("RO", "RO-CJ")):
            with self.subTest(country=country):
                response = product["feiertage_abrufen"](country, region, [2028], True, lambda _: "[]")
                self.assertEqual(response["feiertage"], [])
                self.assertEqual(response["abrufbereiche"], [])

    def test_independently_recorded_local_dates_and_school_boundaries(self):
        # Fixed assertions independently transcribed from the captured pages.
        for yes, no, day, provider in [
            ("IT-TR-BZ", "IT-TR-TN", "2026-05-25", "Public"),
            ("IT-TR-BZ", "IT-TR-TN", "2026-02-14", "School"),
            ("ES-CT", "ES-MD", "2026-04-06", "Public"),
            ("PT-LI-LI", "PT-PO-PO", "2026-06-13", "Optional"),
            ("PT-PO-PO", "PT-LI-LI", "2026-06-24", "Optional"),
            ("RO-BU", "RO-CJ", "2026-02-16", "School"),
            ("RO-CJ", "RO-BU", "2026-02-09", "School"),
            ("SI-VR", "SI-ZR", "2026-02-23", "School"),
            ("SI-ZR", "SI-VR", "2026-02-16", "School"),
            ("SK-BL", "SK-KI", "2026-02-16", "School"),
            ("SK-KI", "SK-BL", "2026-03-02", "School"),
        ]:
            with self.subTest(yes=yes, no=no, day=day, provider=provider):
                self.assertIn(day, days(self.rows(yes), provider))
                self.assertNotIn(day, days(self.rows(no), provider))
        self.assertIn("2026-02-27", days(self.rows("SI-VR-SA-LU"), "School"))
        self.assertNotIn("2026-02-28", days(self.rows("SI-VR-SA-LU"), "School"))
        self.assertIn("2026-04-06", days(self.rows("ES-MD"), "School"))
        self.assertNotIn("2026-06-13", days(self.rows("PT-LI-LI"), "Public"))
        self.assertNotIn("2026-06-24", days(self.rows("PT-PO-PO"), "Public"))
        self.assertNotIn("2026-06-19", days(self.rows("ES-MD"), "School"),
                         "EndOfLessons is an informational marker, not a vacation interval")

    def test_parent_tree_uses_actual_metadata_instead_of_prefix_guessing(self):
        self.assertEqual(REGISTRY["countries"]["SI"]["regionParents"]["SI-VR-SA-LU"], ["SI-VR"])
        self.assertEqual(REGISTRY["countries"]["IT"]["regionParents"]["IT-TO-FI"], ["IT-TO"])
        self.assertEqual(REGISTRY["countries"]["IT"]["regionParents"]["IT-TO"], [])
        local = next(r for r in self.rows("IT-TO") if r["von"] == "2026-06-24")
        self.assertFalse(local["nationwide"])
        self.assertIn("IT-TO-FI", local["regions"])
        self.assertNotIn("IT-TO", local["regions"], "Country/parent lookup never promotes a local holiday")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--emit-responses":
        Path(sys.argv[2]).write_text(json.dumps(actual_responses(), ensure_ascii=False) + "\n")
    else:
        unittest.main()
