#!/usr/bin/env python3
"""Compile PO into the normal runtime MO and JS outputs (no translation)."""
import argparse
from pathlib import Path
import re
import subprocess

from po_zu_js import main as javascript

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
    if args.check_languages:
        return
    web_catalogs = args.web_catalog_dir or (ROOT / "web/i18n")
    javascript(["po_zu_js.py", "en", str(ROOT / "po/english/protected.po"),
                str(web_catalogs / "en.js")])
    for language in translations:
        source = ROOT / "po" / (language + ".po")
        if args.web_catalog_dir is None:
            target = ROOT / "locale" / language / "LC_MESSAGES/magnolie-handbuch.mo"
            target.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["msgfmt", "--check", "--check-format", "-o", str(target), str(source)], check=True)
        javascript(["po_zu_js.py", language, str(source), str(web_catalogs / (language + ".js"))])


if __name__ == "__main__":
    main()
