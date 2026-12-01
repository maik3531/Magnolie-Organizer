"""Refs #860: real Saxony/Lower Saxony responses and actual Python entry point."""
import hashlib
import json
from pathlib import Path
import sys
import unittest
from urllib.parse import parse_qs, urlsplit

from test_holiday_fetch_coverage import product_functions

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "contracts/fixtures/holiday-regions-2026-11-29"


def fetch(region):
    product = product_functions()
    product["_REGIONAL"]["language"] = "de"
    requests = []
    def captured(url):
        parsed = urlsplit(url)
        fields = {key: value[0] for key, value in parse_qs(parsed.query).items()}
        assert fields["countryIsoCode"] == "DE" and fields["subdivisionCode"] == region
        assert fields["validFrom"] == "2026-01-01" and fields["validTo"] == "2026-12-31"
        requests.append(parsed.path)
        return (FIXTURES / (region + "-" + parsed.path.strip("/") + "-2026.json")).read_text()
    result = product["feiertage_abrufen"]("DE", region, [2026], True, captured)
    assert requests == ["/PublicHolidays", "/SchoolHolidays"]
    return result


class RegionalHolidaySeparationTests(unittest.TestCase):
    def test_captured_provider_bytes_match_reviewed_hashes(self):
        for source in json.loads((FIXTURES / "source-manifest.json").read_text()):
            self.assertEqual(hashlib.sha256((FIXTURES / source["rawFile"]).read_bytes()).hexdigest(), source["sha256"])

    def test_repentance_day_is_saxon_not_lower_saxon_or_national(self):
        saxon = [row for row in fetch("DE-SN")["feiertage"] if row["von"] == "2026-11-18"]
        self.assertEqual(len(saxon), 1)
        self.assertEqual(saxon[0]["name"], "Buß- und Bettag")
        self.assertEqual(saxon[0]["regions"], ["DE-SN"])
        self.assertFalse(saxon[0]["nationwide"])
        self.assertFalse(any(row["von"] <= "2026-11-18" <= row["bis"] for row in fetch("DE-NI")["feiertage"]))

    def test_school_boundaries_are_inclusive_and_region_specific(self):
        expected = json.loads((FIXTURES / "expected.json").read_text())
        for region in ("DE-SN", "DE-NI"):
            rows = fetch(region)["feiertage"]
            for label, key in [("Sommerferien", "summer"), ("Weihnachtsferien", "christmas")]:
                wanted = expected[region][key]
                matches = [row for row in rows if row["name"] == label and row["von"].startswith("2026")]
                self.assertEqual([(row["von"], row["bis"]) for row in matches], [tuple(wanted)])
                self.assertEqual(matches[0]["regions"], [region])
                self.assertFalse(matches[0]["nationwide"])

    def test_coverage_is_bound_to_the_requested_state(self):
        for region in ("DE-SN", "DE-NI"):
            result = fetch(region)
            self.assertEqual({(row["country"], row["region"], row["art"]) for row in result["abrufbereiche"]},
                             {("DE", region, "public-holiday"), ("DE", region, "school-holiday")})
            self.assertTrue(all(row["nationwide"] or region in row["regions"] for row in result["feiertage"]))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--emit-responses":
        Path(sys.argv[2]).write_text(json.dumps({region: fetch(region) for region in ("DE-SN", "DE-NI")}, ensure_ascii=False) + "\n")
    else:
        unittest.main()
