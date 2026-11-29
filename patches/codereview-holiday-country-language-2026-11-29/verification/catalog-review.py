#!/usr/bin/env python3
"""Check the five added holiday UI keys in an explicit product checkout.

Requires Python 3 and GNU gettext's ``msgfmt`` on PATH. The repository provides
the catalogue and placeholder parsers used by its locale completeness tests.
The command writes a JSON report and exits nonzero if a check fails.
"""

import argparse
import datetime
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile


KEYS = [
    "Public holiday coverage could not be confirmed for %(years)s.",
    "Bank holiday",
    "Optional holiday",
    "Half-day holiday",
    "School calendar information",
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repository", required=True, type=Path,
        help="Product repository root containing both desktop applications.",
    )
    parser.add_argument(
        "--output", required=True, type=Path,
        help="Path for the machine-readable JSON result.",
    )
    args = parser.parse_args()
    root = args.repository.resolve()
    locale_parser = root / "magnolie-organizer/pruefungen/test_locale_completeness.py"
    if not locale_parser.is_file():
        parser.error("--repository does not contain the locale completeness parser")
    if shutil.which("msgfmt") is None:
        parser.error("GNU gettext msgfmt is required on PATH")

    parse = runpy.run_path(str(locale_parser))
    checks = []
    hashes = {}

    def read(path):
        data = (root / path).read_bytes()
        hashes[path] = hashlib.sha256(data).hexdigest()
        return data.decode("utf-8")

    def check(condition, name, **details):
        checks.append({"check": name, "passed": bool(condition), **details})

    for code in [
        "magnolie-organizer/web/anwendung.js",
        "magnolie-organizer-windows/app/web/anwendung.js",
    ]:
        source = read(code)
        for key in KEYS:
            check(
                ('_("' + key + '")') in source
                or ('uebersetzt("' + key + '",') in source,
                "Source references new label", path=code, key=key,
            )

    for pot in [
        "magnolie-organizer/po/magnolie-organizer.pot",
        "magnolie-organizer-windows/app/po/magnolie-organizer.pot",
    ]:
        read(pot)
        catalog = parse["_catalog"](root / pot)
        for key in KEYS:
            check(
                (None, key) in catalog,
                "POT contains active key", path=pot, key=key,
            )

    with tempfile.TemporaryDirectory() as temp:
        languages = (root / "magnolie-organizer/po/LINGUAS").read_text(
            encoding="utf-8"
        ).split()
        for lang in languages:
            catalogs = []
            for po in [
                f"magnolie-organizer/po/{lang}.po",
                f"magnolie-organizer-windows/app/po/{lang}.po",
            ]:
                read(po)
                catalogs.append(parse["_catalog"](root / po))
                proc = subprocess.run(
                    [
                        "msgfmt", "--check", "--check-format", "-o",
                        str(Path(temp) / (lang + ".mo")), str(root / po),
                    ],
                    text=True, capture_output=True,
                )
                check(
                    proc.returncode == 0,
                    "msgfmt --check --check-format", path=po, stderr=proc.stderr,
                )

            js = f"magnolie-organizer-windows/app/web/i18n/{lang}.js"
            source = read(js)
            runtime = json.loads(
                source[source.index(", ") + 2:source.rindex(");")]
            )["messages"]
            for key in KEYS:
                linux = catalogs[0].get((None, key))
                windows = catalogs[1].get((None, key))
                value = linux["values"][0] if linux and linux["values"] else ""
                check(
                    linux is not None and linux == windows and bool(value)
                    and "fuzzy" not in linux["flags"],
                    "PO pair present, nonempty, nonfuzzy and equal",
                    locale=lang, key=key,
                )
                check(
                    runtime.get(key) == value,
                    "Runtime equals current PO", locale=lang, key=key,
                )
                check(
                    parse["_tokens"](key) == parse["_tokens"](value),
                    "Placeholders preserved", locale=lang, key=key,
                )

    passed = sum(item["passed"] for item in checks)
    result = {
        "issue": 860,
        "observed_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "product_workspace": root.name,
        "product_head": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True,
        ).strip(),
        "new_keys": KEYS,
        "file_sha256": hashes,
        "checks": checks,
        "passed": passed,
        "total": len(checks),
        "scope_note": (
            "Checks cover the 5 newly added holiday keys. They do not certify "
            "every unrelated runtime key or native dialog; provider name "
            "translations remain per-row availability, independent from UI "
            "translation completeness."
        ),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8",
    )
    print(f"{passed}/{len(checks)} catalogue checks passed; report: {args.output}")
    for item in checks:
        if not item["passed"]:
            print(json.dumps(item, ensure_ascii=False))
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
