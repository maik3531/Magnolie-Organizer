#!/usr/bin/env python3
"""#380: python3 tools/waste_exception_catalogs_test.py (GNU gettext, Node).

Rebuild in an isolated tree. Compare every generated message with the compiled
input, then exercise the product labels with the registered runtime catalogs.
"""
import gettext
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
LINUX = Path("magnolie-organizer")
WINDOWS = Path("magnolie-organizer-windows/app")
MESSAGES = Path("tools/waste_exception_date_locales.json")
GENERATOR = Path("tools/appointment_occurrence_locales.py")
KEYS = ["Original date", "Replacement date"]


def unpack(messages):
    """Expand JS plural arrays back into gettext (msgid, form) keys."""
    result = {}
    for key, value in messages.items():
        if isinstance(value, list):
            for index, form in enumerate(value):
                result[key, index] = form
        else:
            result[key] = value
    return result


class WasteCatalogs(unittest.TestCase):
    def test_desktop_catalogs(self):
        labels = json.loads((ROOT / MESSAGES).read_text(encoding="utf-8"))
        self.assertEqual(len(labels), 20)
        self.assertEqual(labels["en"], KEYS)
        self.assertEqual(labels["de"], ["Ursprüngliches Datum", "Ersatzdatum"])
        languages = set(labels) - {"en"}
        for lang, pair in labels.items():
            self.assertEqual(len(pair), 2, lang)
            self.assertEqual(len({text.strip() for text in pair if text.strip()}), 2, lang)

        with tempfile.TemporaryDirectory(prefix="waste-380-") as directory:
            tmp = Path(directory)
            for path in (GENERATOR, MESSAGES, LINUX / "werkzeuge/desktop_pot_merge.py",
                         WINDOWS.parent / "werkzeuge/po_zu_native.py",
                         LINUX / "werkzeuge/po_zu_js.py", WINDOWS.parent / "werkzeuge/po_zu_js.py"):
                (tmp / path).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / path, tmp / path)
            for base in (LINUX, WINDOWS):
                po = base / "po"
                self.assertCountEqual((ROOT / po / "LINGUAS").read_text().split(), languages)
                self.assertEqual({p.stem for p in (ROOT / po).glob("*.po")}, languages)
                (tmp / po).mkdir(parents=True)
                for name in ["magnolie-organizer.pot", *(lang + ".po" for lang in languages)]:
                    shutil.copyfile(ROOT / po / name, tmp / po / name)

            subprocess.run([sys.executable, "-X", "utf8", GENERATOR, "--apply", "--messages",
                            MESSAGES, "--comment", "Waste collection exception date labels (Refs #380)."],
                           cwd=tmp, check=True)
            verified = 0
            native_expected = {}
            for base in (LINUX, WINDOWS):
                web = base / "web/i18n"
                self.assertEqual({p.stem for p in (tmp / web).glob("*.js")}, languages)
                for lang, pair in labels.items():
                    with self.subTest(platform=str(base), locale=lang):
                        name = "magnolie-organizer.pot" if lang == "en" else lang + ".po"
                        po = base / "po" / name
                        self.assertTrue((ROOT / po).read_bytes() == (tmp / po).read_bytes(),
                                        f"Generator changed {po} (missing labels?)")
                        if lang == "en":
                            verified += 1
                            continue
                        js = web / (lang + ".js")
                        data = (tmp / js).read_bytes()
                        if base == WINDOWS:
                            self.assertTrue(data == (ROOT / js).read_bytes(), f"Stale {js}")
                        text = data.decode("utf-8")
                        prefix = f'window.MagnolieI18n.registerCatalog("{lang}", '
                        self.assertTrue(text.startswith(prefix) and text.endswith(");\n"), js)
                        catalog = json.loads(text[len(prefix):-3])
                        self.assertEqual([catalog["messages"][key] for key in KEYS], pair)
                        mo = tmp / "source.mo"
                        subprocess.run(["msgfmt", "--check", "--check-format", "-o", mo, ROOT / po],
                                       check=True)
                        with mo.open("rb") as stream:
                            source = gettext.GNUTranslations(stream)
                        self.assertEqual(catalog["pluralForms"], source.info().get("plural-forms", ""))
                        self.assertEqual(unpack(catalog["messages"]),
                                         {k: v for k, v in source._catalog.items() if k != ""})
                        if base == WINDOWS:
                            native_expected[lang] = {k: v for k, v in source._catalog.items()
                                                     if isinstance(k, str) and k}
                        verified += 1
            if verified != 2 * len(labels):
                return  # Failed subtests already identify the affected files.
            result = subprocess.run(["node", "tools/waste_exception_date_labels_test.cjs",
                                     "--catalog-root", tmp], cwd=ROOT, stdout=subprocess.PIPE)
            reports = json.loads(result.stdout)
            self.assertCountEqual([row["path"] for row in reports],
                                  [str(base / "web/anwendung.js") for base in (LINUX, WINDOWS)])
            for report in reports:
                for case in report["cases"]:
                    self.assertTrue(case["pass"], f"Label mismatch in {report['path']}: {case}")
                self.assertCountEqual([(c["locale"], c["mode"]) for c in report["cases"]],
                                      [(lang, mode) for lang in labels for mode in ("direct", "target")])
            self.assertEqual(result.returncode, 0)
            print("PASS #380: 40 PO/POT unchanged, 38 web catalogs, 19 Windows byte matches, 80 label cases")
            stored = (ROOT / WINDOWS / "native-i18n.json").read_bytes()
            self.assertTrue((tmp / WINDOWS / "native-i18n.json").read_bytes() == stored,
                            "Stale Windows app/native-i18n.json (generated bytes differ)")
            native = json.loads(stored)["locales"]
            self.assertEqual(set(native), languages)
            for lang in sorted(languages):
                self.assertTrue(native[lang] == native_expected[lang], f"Stale native catalog: {lang}")
            print("PASS #380: native-i18n.json byte match, 19 Windows gettext singular catalogs verified")


if __name__ == "__main__":
    unittest.main()
