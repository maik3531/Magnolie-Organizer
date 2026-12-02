"""Regression checks for the Enchant and Organizer evidence gathered for #897."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import appimage_enchant_probe as enchant_probe
from appimage_enchant_check import diagnostic_launcher, isolated_environment, package_file, package_passed, worker


class DictionaryProbeTests(unittest.TestCase):
    def setUp(self):
        self.lib = Mock()
        self.lib.enchant_broker_request_dict.return_value = 17
        self.lib.enchant_dict_describe.side_effect = lambda handle, callback, data: callback(
            b"de", b"hunspell", b"Hunspell", b"/example/enchant_hunspell.so", data)

    def check_words(self):
        return enchant_probe.check_dictionary(self.lib, 9, "de_DE", "Bäume", "Bäuumee")

    def test_reads_selected_provider_and_checks_utf8_byte_lengths(self):
        self.lib.enchant_dict_check.side_effect = [0, 1]
        row = self.check_words()
        self.assertEqual(row["status"], "fallback")
        self.assertEqual(row["selected"][0]["tag"], "de")
        self.assertEqual(row["selected"][0]["module"], "/example/enchant_hunspell.so")
        self.lib.enchant_dict_check.assert_any_call(17, "Bäume".encode(), 6)
        self.lib.enchant_broker_free_dict.assert_called_once_with(9, 17)

    def test_dictionary_error_is_not_a_misspelling(self):
        self.lib.enchant_dict_check.side_effect = [0, -1]
        self.lib.enchant_dict_get_error.return_value = b"provider error"
        row = self.check_words()
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["words"][1]["actual"], "error")
        self.assertEqual(row["words"][1]["error"], "provider error")

    def test_accepted_typo_is_not_a_pass(self):
        self.lib.enchant_dict_check.side_effect = [0, 0]
        self.assertEqual(self.check_words()["status"], "failed")

    def test_unavailable_dictionary_is_explicit(self):
        self.lib.enchant_broker_request_dict.return_value = None
        self.lib.enchant_broker_get_error.return_value = b"no dictionary"
        row = self.check_words()
        self.assertEqual(row["status"], "dictionary_unavailable")
        self.assertEqual(row["error"], "no dictionary")
        self.lib.enchant_dict_check.assert_not_called()
        self.lib.enchant_broker_free_dict.assert_not_called()

    def test_missing_library_does_not_pass(self):
        with patch.object(enchant_probe, "load_enchant", side_effect=OSError("library missing")):
            self.assertEqual(enchant_probe.probe([("en_US", "book", "boook")]),
                             {"status": "unavailable", "error": "library missing"})


class OrganizerSpellProbeTest(unittest.TestCase):
    def probe(self, binding_source):
        tests = Path(__file__).resolve().parent
        entry = tests.parent / "bin/magnolie-organizer"
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "enchant.py").write_text(binding_source)
            env = isolated_environment(home)
            env["PYTHONPATH"] = os.pathsep.join((str(home), str(tests)))
            code = ("import json, sys; from appimage_enchant_probe import probe_organizer; "
                    "print(json.dumps(probe_organizer(sys.argv[1], 'de_AT', 'Milch', 'Milhc')))")
            result = subprocess.run([sys.executable, "-B", "-c", code, str(entry)], cwd=home,
                                    env=env, capture_output=True, text=True, check=True, timeout=30)
        return json.loads(result.stdout)

    def test_missing_binding_fails_even_when_organizer_sets_richtig_true(self):
        result = self.probe("raise ImportError('fixture: missing Python binding')")
        self.assertFalse(result["ok"])
        self.assertIsNone(result["provider"])
        for check in result["checks"]:
            self.assertTrue(check["richtig"])
            self.assertTrue(check["fehler"])
            self.assertFalse(check["ok"])

    def test_fallback_reports_provider_and_effective_tag_from_opened_dictionary(self):
        result = self.probe("""
from pathlib import Path
from types import SimpleNamespace
def dict_exists(tag):
    return tag == "de_DE"
class DictWithPWL:
    def __init__(self, tag, word_file):
        self.tag = tag
        self.provider = SimpleNamespace(name="hunspell", file="/fixture/hunspell.so")
        assert Path(word_file).is_file()
    def check(self, word):
        return word == "Milch"
    def suggest(self, word):
        return ["Milch"]
""")
        self.assertTrue(result["ok"])
        self.assertEqual(result["candidates"], ["de_AT", "de_DE", "de"])
        self.assertEqual(result["selected_tag"], "de_DE")
        self.assertFalse(result["exact_tag"])
        self.assertEqual(result["provider"], "hunspell")
        self.assertEqual(result["provider_file"], "/fixture/hunspell.so")
        self.assertEqual(result["checks"][1]["vorschlaege"], ["Milch"])


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.native = {"measurement": {"status": "ok"}, "provider_symbol_errors": []}
        self.product = {"measurement": {"ok": True, "provider": "hunspell",
                                        "provider_file": "/enchant_hunspell.so", "exact_tag": True},
                        "provider_symbol_errors": []}

    def test_success_requires_both_word_checks_and_provider_evidence(self):
        self.assertTrue(package_passed(self.native, [self.product]))
        self.product["measurement"]["provider_file"] = None
        self.assertFalse(package_passed(self.native, [self.product]))

    def test_usable_dictionary_does_not_hide_another_provider_symbol_error(self):
        self.native["provider_symbol_errors"] = ["enchant_aspell.so: undefined symbol: enchant_provider_new"]
        self.assertFalse(package_passed(self.native, [self.product]))

    def test_regional_fallback_is_distinct_from_requested_dictionary(self):
        self.product["measurement"]["exact_tag"] = False
        self.assertFalse(package_passed(self.native, [self.product]))

    def test_incomplete_product_worker_cannot_pass(self):
        self.assertFalse(package_passed(self.native, [{"exit_code": 124, "provider_symbol_errors": []}]))

    def test_host_enchant_overrides_are_removed(self):
        overrides = {"PYENCHANT_LIBRARY_PATH": "/host/libenchant.so",
                     "PYENCHANT_ENCHANT_PREFIX": "/host"}
        with patch.dict(os.environ, overrides):
            self.assertFalse(overrides.keys() & isolated_environment(Path("/fixture")).keys())

    def test_packaged_files_must_resolve_inside_appdir(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            outside = target / "host"
            outside.touch()
            appdir = target / "app"
            appdir.mkdir()
            (appdir / "python").symlink_to(outside)
            with self.assertRaisesRegex(ValueError, "außerhalb"):
                package_file(appdir, "python")
            (appdir / "inner").touch()
            (appdir / "program").symlink_to("inner")
            self.assertEqual(package_file(appdir, "program"), appdir / "inner")

    def test_unknown_launcher_is_left_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            appdir = Path(tmp)
            launcher = appdir / "AppRun"
            launcher.write_text("echo unknown\n")
            with self.assertRaisesRegex(ValueError, "AppRun"):
                diagnostic_launcher(appdir)
            self.assertEqual(launcher.read_text(), "echo unknown\n")
            self.assertEqual(list(appdir.iterdir()), [launcher])

    def test_worker_loads_organizer_implementation_in_both_package_layouts(self):
        source = """
from enchant_worker_fixture import Dict
def rechtschreib_sprachen(locale): return [locale]
def woerterbuch_laden(locale): return Dict(locale)
def rechtschreib_pruefen(word, sprache): return {"richtig": word == "book", "fehler": ""}
"""
        dictionary = """
from types import SimpleNamespace
class Dict:
    def __init__(self, locale):
        self.tag = locale
        self.provider = SimpleNamespace(name="fixture", file="/fixture/enchant.so")
"""
        for split_layout in (False, True):
            with self.subTest(split_layout=split_layout), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                binaries = root / "usr/bin"
                binaries.mkdir(parents=True)
                interpreter = binaries / "python3"
                interpreter.touch()
                wrapper = binaries / "magnolie-organizer"
                runtime = binaries
                if split_layout:
                    wrapper.write_text("raise AssertionError('CLI wrapper must not run')\n")
                    runtime = root / "usr/share/magnolie-organizer/python"
                    runtime.mkdir(parents=True)
                (runtime / "magnolie-organizer").write_text(source)
                (runtime / "enchant_worker_fixture.py").write_text(dictionary)
                result = root / "result.json"
                with patch.object(sys, "executable", str(interpreter)), patch.object(sys, "path", sys.path.copy()):
                    try:
                        worker("organizer", result, json.dumps([["en_US", "book", "boook"]]), root)
                    finally:
                        sys.modules.pop("enchant_worker_fixture", None)
                report = json.loads(result.read_text())
                self.assertTrue(report["ok"])
                self.assertEqual(report["provider"], "fixture")


if __name__ == "__main__":
    unittest.main()
