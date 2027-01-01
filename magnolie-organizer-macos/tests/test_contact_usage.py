"""Refs #786. Exercise the macOS purpose strings without opening a contact store."""
import json
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

BETA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BETA / "tools"))
import build_dev

KEY = "NSContactsUsageDescription"
# Independent checks for local copies, explicit consent and changes to existing contacts.
TERMS = {
    "en": ("local copies", "only if you enable field sync", "update existing contacts"),
    "ar": ("نسخ محلية", "إلا إذا فعّلت مزامنة الحقول", "تعديل جهات الاتصال الموجودة"),
    "be": ("лакальныя копіі", "толькі тады", "Змяняць існуючыя кантакты"),
    "cs": ("místní kopie", "jen když", "Stávající kontakty", "upravovat"),
    "da": ("lokale kopier", "Kun hvis", "ændre eksisterende kontakter"),
    "de": ("lokale Kopien", "Nur wenn Sie die Feldsynchronisation", "bestehende Kontakte ändern"),
    "es": ("copias locales", "Solo si activas", "modificar los contactos existentes"),
    "fr": ("copies locales", "que si vous activez", "modifier les contacts existants"),
    "hi": ("स्थानीय प्रतियाँ", "तभी", "मौजूदा संपर्कों", "बदल"),
    "hsb": ("lokalne kopije", "Jenož hdyž", "eksistowace kontakty", "změnić"),
    "it": ("copie locali", "Solo se attivi", "modificare i contatti esistenti"),
    "ja": ("ローカルにコピー", "同期を有効にした場合に限り", "既存の連絡先", "変更"),
    "nb": ("lokale kopier", "Bare hvis", "endre eksisterende kontakter"),
    "nl": ("lokale kopieën", "Alleen als", "bestaande contacten", "wijzigen"),
    "pl": ("lokalne kopie", "Tylko po włączeniu", "zmieniać istniejące"),
    "pt": ("cópias locais", "Só se ativar", "alterar os contactos existentes"),
    "ru": ("локальные копии", "только в том случае", "Изменять существующие контакты"),
    "tr": ("yerel kopyalar", "yalnızca", "mevcut kişilerin", "değiştirebilir"),
    "uk": ("локальні копії", "лише тоді", "Змінювати наявні контакти"),
    "zh_CN": ("本地副本", "只有在您", "才能修改", "现有联系人"),
}


class ContactUsage(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app = self.root / "Test.app"
        self.contents = self.app / "Contents"
        self.contents.mkdir(parents=True)
        shutil.copyfile(BETA / "Resources/Info.plist", self.contents / "Info.plist")
        self.info = plistlib.loads((self.contents / "Info.plist").read_bytes())
        self.translations = json.loads((BETA / "Resources/ContactUsage.json").read_bytes())

    def test_purpose_and_language_coverage(self):
        languages = (BETA.parent / "magnolie-organizer/po/LINGUAS").read_text().split()
        self.assertCountEqual(["en", *languages], TERMS)
        self.assertCountEqual(self.translations, languages)
        self.assertEqual(self.info["CFBundleDevelopmentRegion"], "en")
        self.assertNotIn("original contacts are not changed", self.info[KEY].lower())
        for language, terms in TERMS.items():
            text = self.info[KEY] if language == "en" else self.translations[language]
            with self.subTest(language=language):
                for term in terms:
                    self.assertIn(term, text)

    def test_bundle_layout_and_exact_values(self):
        build_dev.install_contact_usage(self.contents, self.info)
        resources = self.contents / "Resources"
        self.assertEqual(len(list(resources.glob("*.lproj/InfoPlist.strings"))), 20)
        for language in TERMS:
            locale = "zh-Hans" if language == "zh_CN" else language
            path = resources / (locale + ".lproj") / "InfoPlist.strings"
            expected = self.info[KEY] if language == "en" else self.translations[language]
            self.assertEqual(path.read_text(encoding="utf-8"),
                             f'"{KEY}" = {json.dumps(expected, ensure_ascii=False)};\n')

    def test_reject_incomplete_or_invalid_catalog_before_signing(self):
        directory = self.root / "Resources"
        directory.mkdir()
        catalog = directory / "ContactUsage.json"
        texts = self.translations
        invalid = [dict(texts, de=" "), dict(texts, de="line\nbreak"), dict(texts, de=texts["fr"]),
                   dict(texts, de=self.info[KEY]), dict(texts, xx="Unsupported"),
                   {k: v for k, v in texts.items() if k != "hsb"}]
        cases = [json.dumps(value) for value in invalid]
        cases.append('{"de":"duplicate",' + json.dumps(texts)[1:])
        for index, value in enumerate(cases):
            catalog.write_text(value, encoding="utf-8")
            with self.subTest(index=index), patch.object(build_dev, "BETA", self.root):
                with self.assertRaises(ValueError):
                    build_dev.install_contact_usage(self.contents, self.info)
                self.assertFalse((self.contents / "Resources").exists())

    @unittest.skipUnless(sys.platform == "darwin", "Requires macOS Foundation and codesign")
    def test_signed_bundle_resolves_all_languages_and_fallback(self):
        build_dev.install_contact_usage(self.contents, self.info)
        binary = self.contents / "MacOS" / self.info["CFBundleExecutable"]
        binary.parent.mkdir()
        source = self.root / "main.swift"
        source.write_text('''import Foundation
let key = "NSContactsUsageDescription"
let bundle = Bundle.main
let data = try JSONSerialization.data(withJSONObject: [
    "resolved": bundle.object(forInfoDictionaryKey: key) as? String ?? "",
    "localized": bundle.localizedInfoDictionary?[key] as? String ?? ""
])
FileHandle.standardOutput.write(data)
''', encoding="utf-8")
        subprocess.run(["xcrun", "swiftc", str(source), "-o", str(binary)], check=True)
        subprocess.run(["codesign", "--force", "--sign", "-", str(self.app)], check=True)
        copied = self.root / "Copied.app"
        subprocess.run(["ditto", str(self.app), str(copied)], check=True)
        subprocess.run(["codesign", "--verify", "--strict", str(copied)], check=True)
        probe = copied / binary.relative_to(self.app)
        for language in [*TERMS, "sv"]:
            with self.subTest(language=language):
                preferred = "zh-Hans-CN" if language == "zh_CN" else language
                raw = subprocess.check_output([str(probe), "-AppleLanguages", f'("{preferred}")'], timeout=15)
                observed = json.loads(raw)
                expected = self.translations.get(language, self.info[KEY])
                self.assertEqual(observed["resolved"], expected)
                if language != "sv":
                    self.assertEqual(observed["localized"], expected)
                locale = {"zh_CN": "zh-Hans", "sv": "en (fallback)"}.get(language, language)
                print(f"PASS {preferred} -> {locale}")


if __name__ == "__main__":
    unittest.main()
