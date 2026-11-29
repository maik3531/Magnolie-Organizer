#!/usr/bin/env python3
"""Exercise the actual Linux adapter and its actual generated catalog.

MAGNOLIE_PRODUCT_ROOT=/path/to/product python3 adapter-tests/test_asia_ukraine.py
"""
from pathlib import Path
import os
import sys
import unittest

PRODUCT = Path(os.environ.get("MAGNOLIE_PRODUCT_ROOT", str(Path(__file__).resolve().parents[3] / "global-calendar-product")))
sys.path.insert(0, str(PRODUCT / "magnolie-organizer/bin"))
from magnolie_holiday_catalog import official_holidays


def fetch(country, years, region="", language="EN"):
    result = official_holidays(country, [(region, region)], years, True, language)
    if result is None:
        raise AssertionError(country + " missing from generated product catalog")
    return result


class AsiaUkraineActualAdapterTests(unittest.TestCase):
    def test_china_working_weekends_never_become_holidays(self):
        result = fetch("CN", [2026, 2027])
        self.assertEqual(len(result["feiertage"]), 14)
        for working in ["2026-01-04", "2026-02-14", "2026-02-28", "2026-05-09", "2026-09-20", "2026-10-10",
                        "2027-01-31", "2027-02-14", "2027-05-08", "2027-09-26", "2027-10-09"]:
            self.assertFalse(any(row["von"] <= working <= row["bis"] for row in result["feiertage"]), working)
        periods = {(row["von"], row["bis"]) for row in result["feiertage"]}
        self.assertIn(("2026-02-15", "2026-02-23"), periods)
        self.assertIn(("2027-02-05", "2027-02-13"), periods)
        self.assertEqual(len(result["abrufbereiche"]), 2)

    def test_japan_published_extra_days_and_no_unpublished_2028(self):
        rows = fetch("JP", [2026, 2027], language="ja-JP")["feiertage"]
        self.assertEqual(len(rows), 35)
        named = {row["von"]: row["name"] for row in rows}
        self.assertEqual(named["2026-09-22"], "国民の休日")
        self.assertEqual(named["2026-05-06"], "振替休日")
        self.assertEqual(named["2027-03-21"], "春分の日")
        self.assertEqual(named["2027-03-22"], "振替休日")
        missing = fetch("JP", [2028])
        self.assertEqual(missing["feiertage"], [])
        self.assertEqual(missing["abrufbereiche"], [])

    def test_india_scope_amendments_and_provisional_2027(self):
        current = fetch("IN", [2026], "IN-CG-DL")
        self.assertEqual(len(current["feiertage"]), 19)
        days = {row["von"] for row in current["feiertage"]}
        self.assertTrue({"2026-04-14", "2026-05-28", "2026-09-11"} <= days)
        self.assertNotIn("2026-05-27", days)
        self.assertNotIn("2026-01-01", days)
        self.assertEqual(len(current["abrufbereiche"]), 1)
        self.assertEqual(fetch("IN", [2026])["abrufbereiche"], [])
        future = fetch("IN", [2027], "IN-CG-DL")
        self.assertEqual(future["abrufbereiche"], [])
        self.assertEqual(sum(row["providerType"] == "Observance" for row in future["feiertage"]), 4)
        self.assertEqual(sum(row["providerType"] == "Public" for row in future["feiertage"]), 13)
        self.assertEqual(sum(row["von"] == "2027-08-15" for row in future["feiertage"]), 2)
        self.assertFalse(any(row["von"] == "2027-08-16" for row in future["feiertage"]))
        self.assertTrue(all(not row["nationwide"] and row["regions"] == ["IN-CG-DL"] for row in future["feiertage"]))

    def test_ukraine_only_informational_never_work_free(self):
        result = fetch("UA", [2026, 2027], language="uk-UA")
        self.assertEqual(len(result["feiertage"]), 22)
        self.assertEqual(result["abrufbereiche"], [])
        self.assertTrue(all(row["providerType"] == "Observance" for row in result["feiertage"]))
        self.assertTrue(all("29 січня 2027" in row["comment"] for row in result["feiertage"]))
        days = {row["von"] for row in result["feiertage"]}
        self.assertTrue({"2026-04-12", "2026-05-31", "2027-05-02", "2027-06-20"} <= days)
        self.assertFalse(any(day[5:] in {"01-07", "05-09", "07-28", "10-14"} for day in days))


if __name__ == "__main__":
    unittest.main(verbosity=2)
