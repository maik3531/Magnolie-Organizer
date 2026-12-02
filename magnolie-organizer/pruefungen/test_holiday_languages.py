"""Refs #860: UI-language selection and unpublished-year cache authority.

Executes the actual Python provider functions with controlled HTTP; no GTK.
MAGNOLIE_HOLIDAY_SOURCE can point to the unchanged source for regression replay.
"""
import unittest

import test_holiday_fetch_coverage as coverage
row = coverage.row


class HolidayLanguageTests(unittest.TestCase):
    setUp = coverage.HolidayCoverageTests.setUp
    fetch = coverage.HolidayCoverageTests.fetch
    scopes = coverage.HolidayCoverageTests.scopes
    UI_LANGUAGES = {
        "en": "EN", "de": "DE", "fr": "FR", "es": "ES", "it": "IT",
        "nl": "NL", "pt": "PT", "ru": "RU", "cs": "CS", "pl": "PL",
        "hsb": "EN", "da": "EN", "nb": "EN", "hi": "EN", "zh_CN": "EN",
        "ja": "EN", "ar": "EN", "uk": "EN", "be": "BE", "tr": "EN",
    }

    def test_all_twenty_ui_languages_preserve_country_dates_and_types(self):
        names = [{"language": code, "text": "Name " + code}
                 for code in dict.fromkeys(self.UI_LANGUAGES.values())]
        for language, expected in self.UI_LANGUAGES.items():
            with self.subTest(language=language):
                self.requests.clear()
                self.product["_REGIONAL"]["language"] = language
                result = self.fetch(lambda *_: [row(name=names, nationwide=True)],
                                    land="FR", region="")
                self.assertEqual({q["languageIsoCode"] for _, q in self.requests}, {expected})
                self.assertEqual({q["countryIsoCode"] for _, q in self.requests}, {"FR"})
                self.assertEqual({x["name"] for x in result["feiertage"]}, {"Name " + expected})
                self.assertEqual({(x["von"], x["bis"]) for x in result["feiertage"]},
                                 {("2026-06-01", "2026-06-02")})
                self.assertEqual({x["art"] for x in result["feiertage"]},
                                 {"public-holiday", "school-holiday"})

    def test_locale_variants_and_unknown_languages_have_explicit_fallback(self):
        for language, expected in {"fr-CA": "FR", "it_CH.UTF-8": "IT",
                                   "cs_CZ@latin": "CS", " BE-by ": "BE",
                                   "zh-Hans-CN": "EN", "nb-NO": "EN",
                                   "hsb_DE": "EN", "xx-FR": "EN", "system": "DE"}.items():
            with self.subTest(language=language):
                self.product["_REGIONAL"]["language"] = language
                self.assertEqual(self.product["_feiertag_sprache"](), expected)

    def test_preferred_name_then_english_then_first_nonblank(self):
        self.product["_REGIONAL"]["language"] = "fr"
        choose = self.product["_name_waehlen"]
        names = [{"language": "DE", "text": "Deutsch"},
                 {"language": "EN", "text": "English"},
                 {"language": "fr", "text": " Français "}]
        self.assertEqual(choose(names), "Français")
        self.assertEqual(choose(names[:2]), "English")
        self.assertEqual(choose([{"language": "FR", "text": " "}, *names[:2]]), "English")
        self.assertEqual(choose([{"language": "FR", "text": " "}, names[0]]), "Deutsch")
        self.assertEqual(choose([{"language": "FR", "text": " "}]), "")
        self.assertEqual(choose(" Literal "), "Literal")

    def test_empty_country_years_never_authorize_public_or_school_deletion(self):
        for country in ("DE", "AT", "CH", "LI", "LU", "BE", "NL", "FR", "IT", "PL", "CZ", "ES"):
            with self.subTest(country=country):
                result = self.fetch(lambda *_: [], land=country, region="", jahre=[2027])
                self.assertEqual(result["feiertage"], [])
                self.assertEqual(self.scopes(result), set())

    def test_positive_public_and_missing_school_remain_independent(self):
        result = self.fetch(lambda path, _: [row(nationwide=True)] if path == "/PublicHolidays" else [],
                            land="IT", region="")
        self.assertEqual(len(result["feiertage"]), 1)
        self.assertEqual({scope[2] for scope in self.scopes(result)}, {"public-holiday"})

    def test_provider_types_half_days_and_comments_never_merge_into_full_days(self):
        self.product["_REGIONAL"]["language"] = "fr"
        rows = [row(name="Same name", nationwide=True, type=kind, temporalScope=extent,
                    comment=[{"language": "DE", "text": "ab 12:00 Uhr"},
                             {"language": "FR", "text": "à partir de 12:00"}])
                for kind, extent in (("Public", "FullDay"), ("Optional", "FullDay"),
                                     ("Public", "HalfDay"), ("Bank", "FullDay"))]
        result = self.fetch(lambda *_: rows, land="CH", region="", ferien=False)
        self.assertEqual(len(result["feiertage"]), 4)
        self.assertEqual({(x["providerType"], x["temporalScope"]) for x in result["feiertage"]},
                         {("Public", "FullDay"), ("Optional", "FullDay"), ("Public", "HalfDay"), ("Bank", "FullDay")})
        self.assertEqual({x["comment"] for x in result["feiertage"]}, {"à partir de 12:00"})

    def test_school_information_retains_its_type(self):
        rows = [row(name="Same name", nationwide=True, type=kind)
                for kind in ("School", "BackToSchool", "EndOfLessons")]
        result = self.fetch(lambda path, _: rows if path == "/SchoolHolidays" else [], land="FR", region="")
        self.assertEqual(len(result["feiertage"]), 3)
        self.assertEqual({x["providerType"] for x in result["feiertage"]}, {"School", "BackToSchool", "EndOfLessons"})

    def test_invalid_explicit_semantics_never_gain_cache_authority(self):
        for fields in ({"type": "School"}, {"type": "Unknown"}, {"type": None},
                       {"temporalScope": "Morning"}, {"temporalScope": None},
                       {"comment": None}, {"comment": [{"text": 5}]}, {"comment": "x" * 4097}):
            with self.subTest(fields=fields):
                result = self.fetch(lambda *_: [row(nationwide=True, **fields)], land="LU", region="", ferien=False)
                self.assertEqual(result["feiertage"], [])
                self.assertEqual(self.scopes(result), set())


if __name__ == "__main__":
    unittest.main()
