"""#923: python3 -IB public-verify2156.py lists.json output.pdf de"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET


def check(ok, label):
    if not ok:
        raise SystemExit("PRINT923 FAIL " + label)


def poppler(*args):
    return subprocess.check_output(args, stderr=subprocess.DEVNULL, timeout=120)


def read_markers(pdf, count):
    tree = ET.fromstring(poppler("pdftotext", "-bbox-layout", "-enc", "UTF-8", pdf, "-"))
    sheets = tree.findall(".//{*}page")
    check(len(sheets) == count, "sheet-count")
    markers = []
    for number, sheet in enumerate(sheets, 1):
        width = float(sheet.attrib["width"])
        height = float(sheet.attrib["height"])
        check(abs(width - 842) < 2 and abs(height - 595) < 2, f"geometry sheet={number}")
        halves = [[], []]
        for word in sheet.iterfind(".//{*}word"):
            text = word.text or ""
            if not text.strip():
                continue
            x = (float(word.attrib["xMin"]) + float(word.attrib["xMax"])) / 2
            y = float(word.attrib["yMin"])
            halves[int(x >= width / 2)].append((y, x, text))
        for side, words in enumerate(halves):
            check(words or (number == count and side == 1), f"blank sheet={number} side={side}")
            # Poppler may interleave both halves. Preserve WeasyPrint's trailing
            # space: an ordinary ordinal in running text is not a list marker.
            for _, _, text in sorted(words):
                match = re.fullmatch(r"([0-9]+)\. ", text)
                if match:
                    markers.append(int(match[1]))
    return markers


def main():
    check(len(sys.argv) == 4 and __debug__, "arguments")
    manifest, filename, language = sys.argv[1:]
    pdf = Path(filename).resolve(strict=True)
    root = Path.cwd() / "magnolie-handbuch"
    languages = ["en", *(root / "po/LINGUAS").read_text(encoding="utf-8").split()]
    data = json.loads(Path(manifest).read_bytes())
    check(len(languages) == len(set(languages)) == 20 and languages == data["languages"]
          and language in languages, "locale")
    expected = [n for chapter in data["chapters"] for group in chapter for n in group]
    check(expected and all(type(n) is int and n > 0 for n in expected), "manifest")

    os.environ["LC_ALL"] = "C.UTF-8"
    spec = importlib.util.spec_from_file_location(
        "locale_pdf_test", root / "pruefungen/locale_pdf_test.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    result = module.inspect_pdf(pdf, language)
    check(result["letterTitleExtractable"], "letter-title")
    check(result["notesTitleExtractable"], "notes-title")
    pages = result["pages"]
    actual = read_markers(pdf, pages)
    check(len(actual) == len(expected), f"markers={len(actual)} expected={len(expected)}")
    for index, (seen, wanted) in enumerate(zip(actual, expected), 1):
        check(seen == wanted, f"marker={index} seen={seen} expected={wanted}")
    urls = sum(bool(re.match(rb"^\s*\d+\s+\S+\s+\S+", line))
               for line in poppler("pdfinfo", "-url", pdf).splitlines())
    digest = hashlib.sha256()
    with pdf.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    print(f"PRINT923 PASS {language} markers={len(actual)} sheets={pages} "
          f"sha256={digest.hexdigest()} urls={urls}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Public inspection assertions may include PDF metadata or text.
        sys.exit("PRINT923 FAIL " + type(error).__name__)
