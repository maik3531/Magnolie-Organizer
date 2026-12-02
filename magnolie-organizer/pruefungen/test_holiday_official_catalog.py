"""Refs #860: actual Python holiday entry point and official catalog, without HTTP."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_holiday_fetch_coverage import BACKEND, product_functions, expected_scope


class OfficialHolidayCatalogTests(unittest.TestCase):
    def setUp(self):
        self.product = product_functions()
        import magnolie_holiday_catalog_data
        self.data_module = magnolie_holiday_catalog_data
        self.catalog = json.loads(magnolie_holiday_catalog_data.CATALOG_JSON)
        self.requests = []

    def fetch(self, country="US", region="US-FED", years=None, school=True, regions=None, language="en"):
        self.product["_REGIONAL"]["language"] = language
        def forbidden(url):
            self.requests.append(url)
            raise AssertionError("A catalog country must not request HTTP: " + url)
        result = self.product["feiertage_abrufen"](country, region, years or [2026], school,
            forbidden, regionen=regions)
        self.assertEqual(self.requests, [])
        return result

    @staticmethod
    def scopes(result):
        return {(e["country"], e["region"], e["art"], e["von"], e["bis"]) for e in result["abrufbereiche"]}

    def test_generated_python_catalog_matches_canonical_json(self):
        root = Path(__file__).resolve().parents[1]
        canonical = root.parent / "contracts/holiday-official-catalog.json"
        if not canonical.is_file():
            canonical = root / "contracts/holiday-official-catalog.json"
        self.assertEqual(self.catalog, json.loads(canonical.read_text()))

    def test_us_federal_observed_counts_and_exact_region(self):
        for year, count in ((2026, 11), (2027, 12), (2028, 10)):
            with self.subTest(year=year):
                result = self.fetch(years=[year])
                self.assertEqual(len(result["feiertage"]), count)
                self.assertEqual(self.scopes(result), {expected_scope(country="US", region="US-FED", year=year)})
                for row in result["feiertage"]:
                    self.assertFalse(row["nationwide"])
                    self.assertEqual(row["regions"], ["US-FED"])
                    self.assertEqual(row["region"], "US-FED")
                    self.assertEqual(row["providerType"], "Public")
                    self.assertTrue(row["comment"])

    def test_us_observed_independence_day_2026(self):
        result = self.fetch()
        dates = {r["von"] for r in result["feiertage"]}
        self.assertIn("2026-07-03", dates)
        self.assertNotIn("2026-07-04", dates)

    def test_us_juneteenth_christmas_and_new_year_cross_year(self):
        rows = self.fetch(years=[2027])["feiertage"]
        dates = {row["von"] for row in rows}
        self.assertTrue({"2027-06-18", "2027-07-05", "2027-12-24", "2027-12-31"} <= dates)
        self.assertTrue({"2027-06-19", "2027-07-04", "2027-12-25"}.isdisjoint(dates))
        self.assertNotIn("2028-01-01", {row["von"] for row in self.fetch(years=[2028])["feiertage"]})

    def test_us_country_only_has_information_without_country_authority(self):
        result = self.fetch(region="", years=[2027], school=False)
        self.assertEqual(len(result["feiertage"]), 12)
        self.assertEqual(self.scopes(result), set())
        self.assertTrue(all(not row["nationwide"] and row["regions"] == ["US-FED"] and row["region"] == ""
                            for row in result["feiertage"]))

    def test_gb_four_regions_match_published_year_counts(self):
        for year in (2026, 2027, 2028):
            for code, count in (("GB-ENG", 8), ("GB-WLS", 8), ("GB-SCT", 10 if year == 2026 else 9), ("GB-NIR", 10)):
                with self.subTest(year=year, region=code):
                    result = self.fetch("GB", code, [year])
                    self.assertEqual(len(result["feiertage"]), count)
                    self.assertEqual(self.scopes(result), {expected_scope(country="GB", region=code, year=year)})
                    self.assertTrue(all(not row["nationwide"] and code in row["regions"] for row in result["feiertage"]))

    def test_gb_country_only_retains_regional_facts_without_coverage(self):
        result = self.fetch("GB", "")
        self.assertGreater(len(result["feiertage"]), 8)
        self.assertEqual(self.scopes(result), set())
        self.assertTrue(all(not row["nationwide"] and row["regions"] for row in result["feiertage"]))

    def test_gb_england_and_wales_share_the_official_calendar(self):
        left = self.fetch("GB", "GB-ENG")["feiertage"]
        right = self.fetch("GB", "GB-WLS")["feiertage"]
        self.assertEqual([(r["von"], r["name"], r["comment"]) for r in left],
                         [(r["von"], r["name"], r["comment"]) for r in right])

    def test_gb_special_scottish_day_does_not_leak(self):
        for code in ("GB-ENG", "GB-WLS", "GB-SCT", "GB-NIR"):
            dates = {r["von"] for r in self.fetch("GB", code)["feiertage"]}
            self.assertEqual("2026-06-15" in dates, code == "GB-SCT")
            self.assertEqual("2026-04-06" in dates, code != "GB-SCT")

    def test_gb_substitute_notes_survive(self):
        for code in ("GB-ENG", "GB-WLS", "GB-SCT", "GB-NIR"):
            rows = self.fetch("GB", code, [2027])["feiertage"]
            for day in ("2027-12-27", "2027-12-28"):
                row = next(row for row in rows if row["von"] == day)
                self.assertIn("Substitute", row["comment"])
            self.assertTrue({"2027-12-25", "2027-12-26"}.isdisjoint(row["von"] for row in rows))

    def test_gb_school_alternatives_require_one_scope_and_keep_original_names(self):
        with self.assertRaisesRegex(RuntimeError, "not available"):
            self.fetch("GB", "", regions=[("GB-ENG", "England"), ("GB-WLS", "Wales")])
        official_names = {r["name"] for r in self.catalog["countries"]["GB"]["entries"]}
        for code in ("GB-ENG", "GB-WLS"):
            result = self.fetch("GB", code)
            self.assertEqual(len(result["feiertage"]), 8)
            self.assertEqual(self.scopes(result), {expected_scope(country="GB", region=code)})
            self.assertTrue(all(code in row["regions"] for row in result["feiertage"]))
            self.assertTrue(all(row["name"] in official_names for row in result["feiertage"]))

    def test_all_four_unpublished_years_have_no_http_entries_or_replacement(self):
        for country, region in (("US", "US-FED"), ("GB", "GB-ENG"), ("RU", ""), ("TR", "")):
            with self.subTest(country=country):
                result = self.fetch(country, region, [2029])
                self.assertEqual(result["feiertage"], [])
                self.assertEqual(result["abrufbereiche"], [])
                self.assertEqual(result["jahre"], [2029])

    def test_mixed_years_keep_requested_years_without_unpublished_scope(self):
        result = self.fetch(years=[2029, 2027, 2027])
        self.assertEqual(result["jahre"], [2027, 2029])
        self.assertEqual(len(result["feiertage"]), 12)
        self.assertEqual(self.scopes(result), {expected_scope(country="US", region="US-FED", year=2027)})

    def test_wrong_regions_are_rejected_before_http(self):
        for country, code in (("US", "US-CA"), ("US", "GB-ENG"), ("GB", "GB-UK"),
                              ("GB", "GB-SCT-UNKNOWN"), ("RU", "RU-MOW"), ("TR", "TR-34")):
            with self.subTest(country=country, region=code):
                with self.assertRaisesRegex(RuntimeError, "not available"):
                    self.fetch(country, code)
                self.assertEqual(self.requests, [])

    def test_mixed_valid_invalid_region_list_fails_as_a_whole(self):
        with self.assertRaisesRegex(RuntimeError, "not available"):
            self.fetch("GB", "", regions=[("GB-ENG", "England"), ("US-FED", "Federal")])
        self.assertEqual(self.requests, [])

    def test_ru_and_tr_keep_national_public_coverage(self):
        for country in ("RU", "TR"):
            result = self.fetch(country, "", [2026, 2027])
            self.assertTrue(result["feiertage"])
            self.assertTrue(all(row["nationwide"] and not row["regions"] for row in result["feiertage"]))
            self.assertEqual(self.scopes(result), {expected_scope(country=country, region="", year=year) for year in (2026, 2027)})

    def test_turkish_half_days_remain_half_days_with_comments(self):
        rows = self.fetch("TR", "", [2026, 2027])["feiertage"]
        half_days = [row for row in rows if row["temporalScope"] == "HalfDay"]
        self.assertTrue(half_days)
        self.assertTrue(all(row["providerType"] == "Public" and row["comment"] for row in half_days))
        self.assertTrue(any(row["von"] == "2026-10-28" for row in half_days))

    def test_positive_turkish_school_periods_do_not_claim_full_school_year(self):
        result = self.fetch("TR", "", [2026, 2027])
        schools = [row for row in result["feiertage"] if row["art"] == "school-holiday"]
        self.assertTrue(schools)
        self.assertTrue(any(row["providerType"] == "School" for row in schools))
        self.assertTrue(all(row["providerType"] in {"School", "BackToSchool", "EndOfLessons"} for row in schools))
        self.assertTrue(any(row["providerType"] == "EndOfLessons" and row["von"] == "2027-06-25" for row in schools))
        self.assertTrue(all(scope[2] == "public-holiday" for scope in self.scopes(result)))
        without = self.fetch("TR", "", [2026, 2027], school=False)
        self.assertFalse(any(row["art"] == "school-holiday" for row in without["feiertage"]))
        self.assertEqual(self.scopes(result), self.scopes(without))

    def test_foreign_catalog_country_is_rejected_in_each_country(self):
        for country, region, foreign in (("US", "US-FED", "GB"), ("GB", "GB-ENG", "US"),
                                         ("RU", "", "TR"), ("TR", "", "RU")):
            with self.subTest(country=country, foreign=foreign):
                broken = deepcopy(self.catalog)
                broken["countries"][country]["entries"][0]["country"] = foreign
                with patch.object(self.data_module, "CATALOG_JSON", json.dumps(broken)):
                    with self.assertRaisesRegex(RuntimeError, "unreadable response"):
                        self.fetch(country=country, region=region)
                self.assertEqual(self.requests, [])

    def test_invalid_explicit_catalog_metadata_fails_closed(self):
        for fields in ({"nationwide": "false"}, {"regions": [17]}, {"regions": ["US-CA"]},
                       {"providerType": "Unsupported"}, {"providerType": {}}, {"temporalScope": "Night"},
                       {"von": "2026-02-30"}, {"bis": "1900-01-01"}, {"comment": None}, {"names": []}):
            with self.subTest(fields=fields):
                broken = deepcopy(self.catalog)
                broken["countries"]["US"]["entries"][0].update(fields)
                with patch.object(self.data_module, "CATALOG_JSON", json.dumps(broken)):
                    with self.assertRaises(RuntimeError):
                        self.fetch()
                self.assertEqual(self.requests, [])

    def test_name_and_comment_language_maps_keep_canonical_fallback(self):
        data = deepcopy(self.catalog)
        row = data["countries"]["US"]["entries"][0]
        row.update(names={"DE": "Neujahr für Bundesbedienstete", "EN": row["name"]},
                   comments={"DE": "Gilt für Bundesbedienstete.", "EN": row["comment"]})
        with patch.object(self.data_module, "CATALOG_JSON", json.dumps(data)):
            german = self.fetch(language="de-DE")["feiertage"][0]
            fallback = self.fetch(language="ja")["feiertage"][0]
        self.assertEqual(german["name"], "Neujahr für Bundesbedienstete")
        self.assertEqual(german["comment"], "Gilt für Bundesbedienstete.")
        self.assertEqual(fallback["name"], row["name"])
        self.assertEqual(fallback["comment"], row["comment"])

    def test_installed_catalog_modules_and_full_entry_point_use_only_declared_payload(self):
        root = Path(__file__).resolve().parents[1]
        sys.path.insert(0, str(root / "werkzeuge"))
        from phone_features import stage
        from runtime_pruefen import package_modules
        script = '''
import ast, pathlib, sys
runtime = pathlib.Path(sys.argv[1])
sys.path.insert(0, str(runtime))
import magnolie_holiday_catalog, magnolie_holiday_catalog_data
assert pathlib.Path(magnolie_holiday_catalog.__file__) == runtime / 'magnolie_holiday_catalog.py'
assert pathlib.Path(magnolie_holiday_catalog_data.__file__) == runtime / 'magnolie_holiday_catalog_data.py'
source = runtime / 'magnolie-organizer'
tree = ast.parse(source.read_text())
nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'feiertage_abrufen']
assert len(nodes) == 1
scope = {'_REGIONAL': {'language': 'en'}, '_': lambda text: text}
exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), 'exec'), scope)
def forbidden(url): raise AssertionError('Installed official calendar requested HTTP: ' + url)
result = scope['feiertage_abrufen']('US', 'US-FED', [2027], True, forbidden)
assert len(result['feiertage']) == 12
assert any(row['von'] == '2027-12-31' for row in result['feiertage'])
assert result['abrufbereiche'] == [{'country':'US','region':'US-FED','art':'public-holiday','von':'2027-01-01','bis':'2027-12-31'}]
print('Installed holiday entry point passed with exact installed module origins')
'''
        for kind, modules in package_modules(root).items():
            with self.subTest(package=kind), tempfile.TemporaryDirectory(prefix="magnolie-holiday-payload-") as temp:
                self.assertTrue({"magnolie_holiday_catalog.py", "magnolie_holiday_catalog_data.py"} <= modules)
                base = Path(temp)
                bindir, data = base / "bin", base / "share/magnolie-organizer"
                bindir.mkdir(); data.mkdir(parents=True)
                for name in modules | {"magnolie-organizer"}:
                    shutil.copyfile(root / "bin" / name, bindir / name)
                stage(bindir, data)
                result = subprocess.run([sys.executable, "-I", "-B", "-c", script, str(data / "python")],
                    cwd=base, text=True, capture_output=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


def emit_responses(output):
    """Real provider responses for the complete desktop UI/cache regression host."""
    product = product_functions()
    product["_REGIONAL"]["language"] = "en"
    def forbidden(url):
        raise AssertionError("Official catalog unexpectedly requested HTTP: " + url)
    selections = [("US", "", []), ("US", "US-FED", []), ("GB", "", [])]
    selections += [("GB", code, []) for code in ("GB-ENG", "GB-WLS", "GB-SCT", "GB-NIR")]
    selections += [("GB", "GB-WLS-CARDIFF", []),
                   ("RU", "", []), ("TR", "", [])]
    cases = []
    for country, region, regions in selections:
        for school in (True, False):
            query = {"land": country, "region": region, "regionen": regions,
                     "jahre": [2026, 2027, 2028], "ferien": school}
            response = product["feiertage_abrufen"](country, region, query["jahre"], school,
                forbidden, regionen=regions)
            cases.append({"query": query, "response": response})
    root = Path(__file__).resolve().parents[1]
    sources = {f"bin/{name}": BACKEND / name for name in
               ("magnolie-organizer", "magnolie_holiday_catalog.py", "magnolie_holiday_catalog_data.py")}
    sources.update((path.relative_to(root).as_posix(), path) for path in
                   [Path(__file__), Path(__file__).with_name("test_holiday_fetch_coverage.py")])
    bindings = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in sources.items()}
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_text(json.dumps({"sourceBindings": bindings, "cases": cases}, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8")
    temporary.replace(output)
    return len(cases)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--emit-responses":
        print(json.dumps({"emittedCases": emit_responses(sys.argv[2]), "output": sys.argv[2]}))
    else:
        unittest.main(verbosity=2)
