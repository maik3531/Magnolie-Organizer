"""Refs #860: gated Varde catalog candidate. Run only on a temporary checkout."""
import datetime as dt
import hashlib
import json
import re
import subprocess
import tempfile
import unicodedata
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen
from copy import deepcopy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCE = ROOT / "contracts/holiday-official-catalog.json"
FACTS = json.loads((HERE / "facts.json").read_text(encoding="utf-8"))
SCOPE = "DK-VARDE"
BASE = "8cc2b34395bd5b57cbb66de9bf695a01008a7007"
LABELS = {
    "summer": ("Summer break", "Sommerferien", "Sommerferie"),
    "autumn": ("Autumn break", "Herbstferien", "Efterårsferie"),
    "christmas": ("Christmas break", "Weihnachtsferien", "Juleferie"),
    "winter": ("Winter break", "Winterferien", "Vinterferie"),
    "easter": ("Easter break", "Osterferien", "Påskeferie"),
    "ascension": ("Ascension break", "Ferien zu Christi Himmelfahrt", "Kristi Himmelfartsferie"),
    "pentecost": ("Pentecost break", "Pfingstferien", "Pinseferie"),
    "constitution": ("Constitution Day — school closure", "Verfassungstag – schulfrei", "Grundlovsdag"),
}
def norm(s):
    # The 2027/28 PDF's text layer may expose legacy Scandinavian glyphs.
    # Limit normalization to known glyphs and zero-padded day numbers; exact
    # row boundaries must still match the visually reviewed document.
    s = s.translate(str.maketrans({"Â": "å", "¯": "ø", "Ê": "æ"}))
    s = unicodedata.normalize("NFC", s).replace("\u00ad", "")
    return re.sub(r"\b0([1-9])\.", r"\1.", " ".join(s.split()).casefold())

def retrieve(which):
    url = FACTS[which]
    with urlopen(Request(url, headers={"User-Agent": "Magnolie calendar source verification/1.0"}), timeout=40) as r:
        raw = r.read(8_000_001)
        assert r.status == 200 and 0 < len(raw) <= 8_000_000
        final_url, content_type = r.geturl(), r.headers.get_content_type()
    assert final_url.startswith("https://vardekommune.dk/") and raw.startswith(b"%PDF-")
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "source.pdf"
        path.write_bytes(raw)
        plain = norm(subprocess.check_output(["pdftotext", "-layout", str(path), "-"], text=True))
    assert norm("Ferieplan for skoleåret " + which + "/" + str(int(which)+1)) in plain
    assert norm("Godkendt af Byrådet d. " + ("01.09.2026" if which == "2027" else "06.06.2023")) in plain
    assert norm("Alle de nævnte dage er inkl.") in plain
    source = {
        "id": "dk-varde-" + which + "-20261204", "url": url,
        "finalUrl": final_url, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
        "fetchedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "captureFormat": "pdf", "contentType": content_type,
        "rawFileIncluded": False, "captureStatus": "captured", "use": "calendar-facts-or-scope",
        "attribution": "Varde Kommune, council-approved municipal school calendar; published factual dates only; incomplete calendar-year coverage."
    }
    return plain, source

def verify_rows(texts):
    rows = []
    seen = set()
    for start, end, kind, label, dates, source in FACTS["rows"]:
        assert norm(label + " " + dates) in texts[source], (source, label, dates)
        a, b = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
        assert a <= b and (start, end, kind) not in seen
        assert start != "2028-06-24"
        seen.add((start, end, kind))
        names = dict(zip(("EN", "DE", "DA"), LABELS[kind]))
        rows.append({"country": "DK", "von": start, "bis": end, "name": names["EN"],
            "art": "school-holiday", "providerType": "School", "temporalScope": "FullDay",
            "nationwide": False, "regions": [SCOPE],
            "comment": "Published dates apply only to the selected municipal school calendar. Dates are inclusive; no complete calendar year is certified.",
            "names": names, "sourceIds": ["dk-varde-" + source + "-20261204"],
            "sourceFactId": "dk-varde-" + start + "-" + kind, "dateBasis": "published-inclusive"})
    assert len(rows) == 22
    return rows

def run():
    assert subprocess.check_output(["git", "hash-object", str(SOURCE)], text=True).strip() == BASE
    original = json.loads(SOURCE.read_text(encoding="utf-8"))
    before = original["countries"]["DK"]
    assert SCOPE not in before["regions"] and len(before["entries"]) == 131
    texts, sources = {}, []
    for key in ("2025", "2026", "2027"):
        texts[key], item = retrieve(key)
        sources.append(item)
    rows = verify_rows(texts)
    # Negative controls: deleting an exact date row must reject the source.
    for row in FACTS["rows"]:
        *_, label, dates, which = row
        altered = dict(texts)
        altered[which] = altered[which].replace(norm(label + " " + dates), "missing")
        try:
            verify_rows(altered)
        except AssertionError:
            pass
        else:
            raise AssertionError(("false positive", label, dates))
    out = deepcopy(original)
    dk = out["countries"]["DK"]
    dk["regions"].append(SCOPE)
    dk["regionNames"][SCOPE] = {"en": "Varde municipal schools", "de": "Kommunale Schulen in Varde", "da": "Varde Kommunes folkeskoler"}
    dk["publicParentRegions"][SCOPE] = [""]
    dk["scopeNoticeMaps"][SCOPE] = {k: v.replace("Aarhus", "Varde") for k,v in dk["scopeNoticeMaps"]["DK-AARHUS"].items()}
    dk["entries"].extend(rows)
    dk["sources"].extend(sources)
    assert dk["schoolCoverage"] == before["schoolCoverage"] and dk["publicCoverage"] == before["publicCoverage"]
    assert dk["entries"][:131] == before["entries"]
    assert all(v == original["countries"][k] for k,v in out["countries"].items() if k != "DK")
    (HERE / "evidence.json").write_text(json.dumps({"sources": sources, "rows": rows}, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    SOURCE.write_text(json.dumps(out, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print("VARDE_SOURCE_OK 22 exact source rows and 22 negative controls; 131 old DK entries unchanged")
    print(json.dumps({"sources": sources}, ensure_ascii=False))

if __name__ == "__main__":
    run()
