#!/usr/bin/env python3
"""Compile PO into the normal runtime MO and JS outputs (no translation)."""
import argparse
from pathlib import Path
import re
import subprocess

from po_zu_js import read_catalog, write_catalog

ROOT = Path(__file__).resolve().parents[1]


def reviewed_languages():
    translations = (ROOT / "po/LINGUAS").read_text(encoding="utf-8").split()
    languages = ["en", *translations]
    if (len(languages) != 20 or len(set(languages)) != 20
            or any(not re.fullmatch(r"[A-Za-z_]+", language) for language in languages)):
        raise SystemExit("The handbook requires exactly 20 distinct catalogs including protected English.")
    entry = (ROOT / "web/index.html").read_text(encoding="utf-8")
    scripts = re.findall(r'<script src="(i18n/[^"]*)"></script>', entry)
    if sorted(scripts) != sorted(f"i18n/{language}.js" for language in languages):
        raise SystemExit("Handbook relative catalog scripts must match po/LINGUAS and protected English exactly once.")
    return translations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--web-catalog-dir", type=Path,
                      help="Generate only JS catalogs in a build directory.")
    mode.add_argument("--check-languages", action="store_true",
                      help="Check all required handbook languages without writing catalogs.")
    args = parser.parse_args()
    translations = reviewed_languages()
    sources = {"en": ROOT / "po/english/protected.po"}
    sources.update((language, ROOT / "po" / f"{language}.po") for language in translations)
    catalogs = {}
    for language, source in sources.items():
        try:
            catalog = read_catalog(source)
        except subprocess.CalledProcessError:
            raise SystemExit(f"Cannot compile handbook PO catalog: {source.relative_to(ROOT)}") from None
        if not catalog["messages"]:
            raise SystemExit(f"Handbook PO catalog has no translated messages: {source.relative_to(ROOT)}")
        catalogs[language] = catalog
    if args.check_languages:
        return
    web_catalogs = args.web_catalog_dir or (ROOT / "web/i18n")
    for language, catalog in catalogs.items():
        if args.web_catalog_dir is None and language != "en":
            target = ROOT / "locale" / language / "LC_MESSAGES/magnolie-handbuch.mo"
            target.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["msgfmt", "--check", "--check-format", "-o", str(target), str(sources[language])], check=True)
        write_catalog(language, catalog, web_catalogs / f"{language}.js")


if __name__ == "__main__":
    main()
