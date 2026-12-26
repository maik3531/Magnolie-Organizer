"""Refs #923: inspect real compiler output at the Linux package boundary.

No PDF runtime or reader is mocked. Catalog-only fixtures are sufficient for
the shared check; the DEB entry-point probe must fail before unrelated gates.
Run with pytest or python3 -m unittest discover -s pruefungen
-p test_package_catalogs.py -v. Only the DEB-specific cases need dpkg-deb.
"""
import hashlib
import json
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "werkzeuge/paket_kataloge.js"
GENERATOR = ROOT / "werkzeuge/po_zu_js.py"
NODE = shutil.which("node") or shutil.which("nodejs") or shutil.which("bun")
DPKG_DEB = shutil.which("dpkg-deb")
BOOT_FILES = ("index.html", "i18n.js", "i18n-start.js")


def run(*arguments, **kwargs):
    return subprocess.run([str(value) for value in arguments], capture_output=True,
                          text=True, timeout=60, **kwargs)


def compile_mo(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    result = run("msgfmt", "--check", "--check-format", "-o", destination, source)
    if result.returncode:
        raise AssertionError(result.stdout + result.stderr)


def write_po(path, language):
    path.parent.mkdir(parents=True, exist_ok=True)
    headers = (
        "Project-Id-Version: Synthetic handbook 2.0.34\n",
        "POT-Creation-Date: 2026-01-01 00:00+0000\n",
        "PO-Revision-Date: 2026-01-01 00:00+0000\n",
        "Last-Translator: Synthetic Test <test@example.invalid>\n",
        "Language-Team: Synthetic Test\n",
        "Language: " + language + "\n",
        "MIME-Version: 1.0\n",
        "Content-Type: text/plain; charset=UTF-8\n",
        "Content-Transfer-Encoding: 8bit\n",
    )
    text = 'msgid ""\nmsgstr ""\n' + "\n".join(json.dumps(line) for line in headers)
    for key in ("An ordinary chapter", "Another chapter"):
        text += "\n\nmsgid " + json.dumps(key) + "\nmsgstr " + json.dumps(
            language + ": current translation – " + key + " 2.0.34", ensure_ascii=False)
    path.write_text(text + "\n", encoding="utf-8")


def fingerprint(directory):
    return {str(path.relative_to(directory)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in directory.rglob("*") if path.is_file()}


class PackageCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not NODE or not shutil.which("msgfmt"):
            raise RuntimeError("Package catalog tests require a JavaScript runner and GNU msgfmt")
        cls.fixture = tempfile.TemporaryDirectory(prefix="magnolie-catalog-fixtures-")
        cls.addClassCleanup(cls.fixture.cleanup)
        cls.base = Path(cls.fixture.name)
        cls.source_base = cls.base / "source tree"
        cls.prefix_base = cls.base / "installed prefix"
        cls.languages = (ROOT / "po/LINGUAS").read_text(encoding="utf-8").split()
        cls.js_languages = ["en", *cls.languages]
        (cls.source_base / "po").mkdir(parents=True)
        (cls.source_base / "po/LINGUAS").write_text("\n".join(cls.languages) + "\n")
        (cls.source_base / "werkzeuge").mkdir()
        shutil.copyfile(GENERATOR, cls.source_base / "werkzeuge/po_zu_js.py")
        web = cls.prefix_base / "share/magnolie-handbuch/web"
        web.mkdir(parents=True)
        (cls.source_base / "web").mkdir()
        for name in BOOT_FILES:
            shutil.copyfile(ROOT / "web" / name, cls.source_base / "web" / name)
            shutil.copyfile(ROOT / "web" / name, web / name)
        (web / "version.json").write_text('{"version":"2.0.34"}\n')
        for language in cls.js_languages:
            relative = "english/protected.po" if language == "en" else language + ".po"
            po = cls.source_base / "po" / relative
            write_po(po, language)
            result = run(sys.executable, "-B", GENERATOR, language, po,
                         web / "i18n" / (language + ".js"))
            if result.returncode:
                raise AssertionError(result.stdout + result.stderr)
            if language != "en":
                compile_mo(po, cls.prefix_base / "share/locale" / language /
                           "LC_MESSAGES/magnolie-handbuch.mo")

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="magnolie-package-catalogs-")
        self.addCleanup(temporary.cleanup)
        self.case = Path(temporary.name)
        self.source = self.case / "source tree"
        self.prefix = self.case / "installed prefix"
        shutil.copytree(self.source_base, self.source)
        shutil.copytree(self.prefix_base, self.prefix)
        self.compiler_tmp = self.case / "compiler temporaries"
        self.compiler_tmp.mkdir()
        self.environment = dict(os.environ, TMPDIR=str(self.compiler_tmp))

    def js(self, language):
        return self.prefix / "share/magnolie-handbuch/web/i18n" / (language + ".js")

    def mo(self, language):
        return self.prefix / "share/locale" / language / "LC_MESSAGES/magnolie-handbuch.mo"

    def check(self, prefix=None):
        result = run(NODE, CHECKER, self.source, prefix or self.prefix, env=self.environment)
        self.assertEqual(list(self.compiler_tmp.iterdir()), [], "compiler scratch was not removed")
        return result

    def assert_rejected(self, description):
        result = self.check()
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(description, result.stdout + result.stderr)
        self.assertNotIn("PACKAGE CATALOGS PASSED", result.stdout)

    def test_complete_catalogs_with_spaces_in_prefix(self):
        before = (fingerprint(self.source), fingerprint(self.prefix))
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"{len(self.languages)} MO catalogs; {len(self.js_languages)} JS catalogs", result.stdout)
        self.assertEqual(before, (fingerprint(self.source), fingerprint(self.prefix)))
        self.assertFalse((self.source / "po/en.po").exists())
        self.assertFalse(self.mo("en").exists())

    def test_extra_javascript_catalog_is_rejected(self):
        shutil.copyfile(self.js("de"), self.js("extra-fixture"))
        self.assert_rejected("unexpected web/i18n entries: extra-fixture.js")

    def test_extra_hidden_directory_is_rejected(self):
        (self.js("en").parent / ".backup").mkdir()
        self.assert_rejected("unexpected web/i18n entries: .backup")

    def test_symlink_to_identical_javascript_catalog_is_rejected(self):
        catalog = self.js("hsb")
        original = catalog.rename(self.case / "original.js")
        catalog.symlink_to(original)
        self.assert_rejected("web/i18n/hsb.js must be a regular file")

    def test_symlinked_catalog_directory_is_rejected(self):
        directory = self.js("en").parent
        original = directory.rename(self.case / "original catalogs")
        directory.symlink_to(original, target_is_directory=True)
        self.assert_rejected("web/i18n must be a real directory")

    def test_matching_shortened_inventory_is_rejected(self):
        languages = [language for language in self.languages if language != "hsb"]
        (self.source / "po/LINGUAS").write_text("\n".join(languages) + "\n")
        self.js("hsb").unlink()
        self.assert_rejected("expected exactly 20 JS catalogs including English")

    def test_unrelated_native_catalog_is_allowed(self):
        shutil.copyfile(self.mo("de"), self.mo("de").with_name("other-application.mo"))
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_every_missing_javascript_catalog_is_rejected(self):
        for language in self.js_languages:
            with self.subTest(language=language):
                target = self.js(language)
                original = target.read_bytes()
                try:
                    target.unlink()
                    self.assert_rejected(f"does not contain {language} JS catalog")
                finally:
                    target.write_bytes(original)

    def test_every_stale_javascript_catalog_is_rejected_at_same_version(self):
        for language in self.js_languages:
            with self.subTest(language=language):
                target = self.js(language)
                original = target.read_text(encoding="utf-8")
                try:
                    target.write_text(original.replace("current translation", "outdated translation"), encoding="utf-8")
                    self.assert_rejected(f"stale {language} JS catalog")
                finally:
                    target.write_text(original, encoding="utf-8")

    def test_every_missing_native_catalog_is_rejected(self):
        for language in self.languages:
            with self.subTest(language=language):
                target = self.mo(language)
                original = target.read_bytes()
                try:
                    target.unlink()
                    self.assert_rejected(f"does not contain {language} MO catalog")
                finally:
                    target.write_bytes(original)

    def test_every_changed_native_catalog_is_rejected(self):
        for language in self.languages:
            with self.subTest(language=language):
                target = self.mo(language)
                original = target.read_bytes()
                try:
                    target.write_bytes(original.replace(b"current translation", b"obsolete translation"))
                    self.assert_rejected(f"stale {language} MO catalog")
                finally:
                    target.write_bytes(original)

    def test_missing_translation_in_valid_javascript_is_rejected(self):
        target = self.js("de")
        catalog = json.loads(target.read_text(encoding="utf-8").split(",", 1)[1].rsplit(");", 1)[0])
        del catalog["messages"]["Another chapter"]
        target.write_text('window.MagnolieI18n.registerCatalog("de", ' + json.dumps(catalog) + ");\n")
        self.assert_rejected("stale de JS catalog")

    def test_wrong_javascript_language_registration_is_rejected(self):
        target = self.js("de")
        target.write_text(target.read_text(encoding="utf-8").replace('("de",', '("fr",', 1), encoding="utf-8")
        self.assert_rejected("stale de JS catalog")

    def test_chinese_catalog_uses_the_canonical_package_filename(self):
        self.js("zh_CN").rename(self.js("zh-CN"))
        self.assert_rejected("does not contain zh_CN JS catalog")

    def test_current_mo_does_not_hide_old_web_translation(self):
        source_po = self.source / "po/de.po"
        source_po.write_text(source_po.read_text(encoding="utf-8").replace(
            "current translation", "updated translation"), encoding="utf-8")
        compile_mo(source_po, self.mo("de"))
        self.assert_rejected("stale de JS catalog")

    def test_generated_source_catalogs_are_not_the_oracle(self):
        for language in self.js_languages:
            target = self.source / "web/i18n" / (language + ".js")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("deliberately stale generated source file\n")
        before = fingerprint(self.source)
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(before, fingerprint(self.source))

    def test_missing_and_changed_catalog_boot_files_are_rejected(self):
        for name in BOOT_FILES:
            target = self.prefix / "share/magnolie-handbuch/web" / name
            original = target.read_bytes()
            with self.subTest(file=name, condition="missing"):
                try:
                    target.unlink()
                    self.assert_rejected(f"does not contain web/{name}")
                finally:
                    target.write_bytes(original)
            with self.subTest(file=name, condition="stale"):
                try:
                    target.write_bytes(original + b"\nchanged catalog loader\n")
                    self.assert_rejected(f"stale web/{name}")
                finally:
                    target.write_bytes(original)

    def test_invalid_po_fails_instead_of_skipping_a_language(self):
        (self.source / "po/de.po").write_text('msgid "unterminated\n')
        self.assert_rejected("de.po")

    def test_missing_po_fails_instead_of_skipping_a_language(self):
        (self.source / "po/de.po").unlink()
        self.assert_rejected("de.po")

    def build_deb(self):
        staging = self.case / "deb staging"
        shutil.copytree(self.prefix, staging / "usr")
        (staging / "DEBIAN").mkdir()
        (staging / "DEBIAN/control").write_text(
            "Package: magnolie-handbuch\nVersion: 2.0.34-1\nArchitecture: all\n"
            "Maintainer: Synthetic Test <test@example.invalid>\n"
            "Description: Synthetic catalog-only regression fixture\n")
        archive = self.case / "catalog fixture.deb"
        result = run(DPKG_DEB, "--build", "--root-owner-group", staging, archive)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return archive

    @unittest.skipUnless(DPKG_DEB, "DEB archive boundary requires dpkg-deb; prefix checks also run for RPM")
    def test_catalogs_from_actual_deb_archive(self):
        archive = self.build_deb()
        extracted = self.case / "unpacked archive"
        result = run(DPKG_DEB, "-x", archive, extracted)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = self.check(extracted / "usr")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    @unittest.skipUnless(DPKG_DEB, "DEB entry-point test requires dpkg-deb")
    def test_full_package_entrypoint_checks_javascript_before_unrelated_gates(self):
        # Match the real source's native catalogs so the first genuine package
        # failure is the missing English JS catalog, not a synthetic MO mismatch.
        for language in self.languages:
            compile_mo(ROOT / "po" / (language + ".po"), self.mo(language))
        self.js("en").unlink()
        archive = self.build_deb()
        result = run(NODE, ROOT / "pruefungen/paket_inhalt_test.js", archive,
                     self.case / "unused-source.tar.xz", env=self.environment)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("does not contain en JS catalog", result.stdout + result.stderr)
        self.assertNotIn("built package does not contain web/inhalt.js", result.stdout + result.stderr)
        self.assertEqual(list(self.compiler_tmp.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
