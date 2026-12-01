#!/usr/bin/env python3
"""Refs #860: actual generator, temporary synthetic sources, existing region choices."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import generate_holiday_catalog as generator


DESKTOPS = ("magnolie-organizer/web/anwendung.js",
            "magnolie-organizer-windows/app/web/anwendung.js")


def country_rows(text):
    start = text.index("  const LAENDER = [")
    end = text.index("\n  ];", start) + len("\n  ];")
    script = "const msgid = x => x;\n" + text[start:end] + "\nconsole.log(JSON.stringify(LAENDER));"
    output = subprocess.run(["node", "-"], input=script, text=True, encoding="utf-8",
                            capture_output=True, check=True).stdout
    return {row["code"]: row for row in json.loads(output)}


def profile(country, region, row):
    name = dict(row["regionen"])[region]
    calendar = {
        "displayName": row["name"], "regions": [region], "publicYears": [],
        "schoolYears": [2026], "publicCoverage": {}, "schoolCoverage": {},
        "sources": [{"id": "test-evidence", "url": "https://example.invalid/synthetic",
                     "sha256": "0" * 64}],
        "entries": [{"country": country, "von": "2026-04-02", "bis": "2026-04-03",
                     "name": "Synthetic", "names": {"en": "Synthetic"},
                     "art": "school-holiday", "providerType": "School", "temporalScope": "FullDay",
                     "nationwide": False, "regions": [region], "comment": "TEST ONLY",
                     "sourceRecordId": "synthetic", "sourceIds": ["test-evidence"]}],
    }
    revision = hashlib.sha256(json.dumps(calendar, ensure_ascii=False, sort_keys=True,
                                         separators=(",", ":")).encode("utf-8")).hexdigest()
    return {"provider": "official-catalog", "country": country, "art": "school-holiday",
            "status": "verified", "revision": revision, "reviewedOn": "2026-12-01",
            "requiresRegion": True, "regions": [region], "years": [2026],
            "scope": "test-school", "calendar": calendar, "name": "Synthetic test source",
            "url": "https://example.invalid/synthetic", "regionNames": {region: {"en": name}},
            "regionParents": {region: []}}


class ProviderProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog, _ = generator.validated_catalog()
        cls.originals = {path: (generator.ROOT / path).read_text(encoding="utf-8") for path in DESKTOPS}
        cls.rows = {path: country_rows(text) for path, text in cls.originals.items()}
        cls.routing = json.loads(generator.ROUTING_SOURCE.read_text(encoding="utf-8"))
        cls.provider = json.loads(generator.PROVIDER_REGIONS_SOURCE.read_text(encoding="utf-8"))

    def candidate(self, requested, canonical=None):
        routing, provider = deepcopy(self.routing), deepcopy(self.provider)
        for country, regions in requested.items():
            row = self.rows[DESKTOPS[0]][country]
            ids = []
            for region in regions:
                identifier = "test-" + region.lower()
                routing["sources"][identifier] = profile(country, region, row)
                ids.append(identifier)
            routing["policies"].append({"country": country, "art": "school-holiday", "sources": ids})
        if canonical:
            provider["countries"].update(canonical)
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "provider.json"
            r = Path(directory) / "routing.json"
            p.write_text(json.dumps(provider, ensure_ascii=False), encoding="utf-8")
            r.write_text(json.dumps(routing, ensure_ascii=False), encoding="utf-8")
            with patch.object(generator, "PROVIDER_REGIONS_SOURCE", p), patch.object(generator, "ROUTING_SOURCE", r):
                return generator.generated_files(self.catalog)

    def registry(self, country, selected=None):
        row = self.rows[DESKTOPS[0]][country]
        names = {code: {"en": name} for code, name in row["regionen"] if selected is None or code in selected}
        return {"displayName": row["name"], "regions": list(names),
                "regionNames": names, "regionParents": {code: [] for code in names}}

    def test_existing_generated_files_unchanged(self):
        for path, content in generator.generated_files(self.catalog).items():
            with self.subTest(path=path):
                self.assertEqual((generator.ROOT / path).read_text(encoding="utf-8"), content)

    def test_partial_inferred_country_registry_rejected(self):
        for country, region in (("FR", "FR-GP"), ("DE", "DE-SN")):
            with self.subTest(country=country):
                with self.assertRaisesRegex(AssertionError, "would remove existing regions"):
                    self.candidate({country: [region]})

    def test_partial_explicit_country_registry_rejected(self):
        for country, region in (("FR", "FR-GP"), ("DE", "DE-SN")):
            with self.subTest(country=country):
                with self.assertRaisesRegex(AssertionError, "would remove existing regions"):
                    self.candidate({country: [region]}, {country: self.registry(country, [region])})

    def test_disjoint_profiles_need_independent_registry(self):
        with self.assertRaisesRegex(AssertionError, "independent region registry"):
            self.candidate({"FR": ["FR-GP", "FR-MQ"]})

    def test_full_registry_preserves_all_existing_choices_in_both_desktops(self):
        requested = {"FR": ["FR-GP", "FR-MQ"], "DE": ["DE-SN"]}
        canonical = {country: self.registry(country) for country in requested}
        files = self.candidate(requested, canonical)
        for path in DESKTOPS:
            with self.subTest(path=path):
                rows = country_rows(files[path])  # actual generated JS must parse
                self.assertEqual(set(rows), set(self.rows[path]))
                for country in requested:
                    self.assertEqual(rows[country]["regionen"], self.rows[path][country]["regionen"])
                for country in set(rows) - set(requested):
                    self.assertEqual(rows[country], self.rows[path][country])
                with tempfile.TemporaryDirectory() as directory:
                    js = Path(directory) / "anwendung.js"
                    js.write_text(files[path], encoding="utf-8")
                    subprocess.run(["node", "--check", str(js)], check=True, capture_output=True)
        native = {}
        exec(files["magnolie-organizer/bin/magnolie_holiday_catalog_data.py"], native)
        routing = json.loads(native["ROUTING_JSON"])
        for country, regions in requested.items():
            self.assertEqual(native["PROVIDER_REGIONS"][country], canonical[country]["regions"])
            for region in regions:
                source = routing["sources"]["test-" + region.lower()]
                self.assertEqual(source["regions"], [region])
                self.assertEqual(source["calendar"]["schoolCoverage"], {})
        self.assertEqual(routing["sources"]["pl-men-general"], self.routing["sources"]["pl-men-general"])
        self.assertEqual(routing["sources"]["cz-msmt-general"], self.routing["sources"]["cz-msmt-general"])
        for path in ("magnolie-organizer-windows/OfficialHolidayCatalogData.Generated.cs",
                     "Magnolie-Organizer-macOS-Beta/Sources/BetaCore/OfficialHolidayCatalogData.generated.swift",
                     "Magnolie-Organizer-Android-Tablet-Beta/app/src/main/java/io/gitlab/maik3531/magnolietabletbeta/OfficialHolidayCatalogData.kt"):
            for country in requested:
                for code in canonical[country]["regions"]:
                    self.assertIn('"' + code + '"', files[path], (path, code))

    def test_row_boundary_and_malformed_grammar_fail_closed(self):
        original = '    { code: "FR", name: msgid("France"), regionen: [\n      ["FR-GP", "Guadeloupe"]] },\n    { code: "DE", name: msgid("Germany"), regionen: [] },'
        replacement = '    { code: "FR", name: msgid("France"), regionen: [["FR-GP","Guadeloupe"]] },'
        self.assertEqual(generator.replace_provider_region_row(
            original, "FR", replacement, ["FR-GP"], preserve_existing=True),
            replacement + '\n    { code: "DE", name: msgid("Germany"), regionen: [] },')
        for bad in (original.replace('["FR-GP", "Guadeloupe"]', 'computedRegion()'),
                    original.replace(']] },', ']]'), original + "\n" + original):
            with self.subTest(bad=bad), self.assertRaises(AssertionError):
                generator.replace_provider_region_row(bad, "FR", replacement, ["FR-GP"], preserve_existing=True)


if __name__ == "__main__":
    unittest.main()
