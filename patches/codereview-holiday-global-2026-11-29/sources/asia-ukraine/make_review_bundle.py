#!/usr/bin/env python3
"""Export only own data/code plus source URL/hash evidence, never raw captures."""
from pathlib import Path
import hashlib
import json
import zipfile

ROOT = Path(__file__).resolve().parent
FILES = [
    "build.py", "verify.py", "fetch_sources.py", "make_review_bundle.py",
    "catalog-shard.json", "sources.json", "reviewed-pdfs.json", "SOURCE_REPORT.md", "ATTRIBUTION.md", "ui-translations.json",
    "adapter-tests/test_asia_ukraine.py", "adapter-tests/AsiaUkraineProbe.cs",
    "adapter-tests/AsiaUkraineProbe.swift", "adapter-tests/AsiaUkraineProbe.kt",
]


def main():
    manifest = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in FILES}
    manifest["_note"] = "No raw/ source bodies, PDFs, screenshots or extracted texts. Semantic-only verification available with --without-captures."
    with zipfile.ZipFile(ROOT / "asia-ukraine-review.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for name in FILES:
            archive.writestr(name, (ROOT / name).read_bytes())
        archive.writestr("REVIEW_FILE_HASHES.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    print("Wrote asia-ukraine-review.zip: own code/data and URL/hash evidence only; no raw source material")


if __name__ == "__main__":
    main()
