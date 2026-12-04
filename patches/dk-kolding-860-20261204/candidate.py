"""Refs #860: gated Kolding catalog candidate. Run only on a temporary checkout."""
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
SCOPE = "DK-KOLDING"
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
    return " ".join(unicodedata.normalize("NFC", s).replace("\u00ad", "").split()).casefold()

class Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
    def handle_data(self, data):
        self.parts.append(data)
    def handle_starttag(self, tag, attrs):
        if tag in ("li", "p", "br", "h2", "h3", "h4", "div", "td"):
            self.parts.append(" ")
    def handle_endtag(self, tag):
        if tag in ("li", "p", "h2", "h3", "h4", "div", "td"):
            self.parts.append(" ")

def retrieve(which):
    url = FACTS[which]
    with urlopen(Request(url, headers={"User-Agent": "Magnolie calendar source verification/1.0"}), timeout=40) as r:
        raw = r.read(8_000_001)
        assert r.status == 200 and 0 < len(raw) <= 8_000_000
        final_url, content_type = r.geturl(), r.headers.get_content_type()
    assert final_url.startswith("https://")
    if which == "current":
        assert content_type == "text/html"
        parser = Text()
        parser.feed(raw.decode("utf-8-sig"))
        plain = norm("".join(parser.parts))
        assert norm("fælles for alle folkeskoler i Kolding") in plain
        assert norm("Ferieplan for skoleåret 2027/2028") in plain
    else:
        assert raw.startswith(b"%PDF-")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "old.pdf"
            path.write_bytes(raw)
            plain = norm(subprocess.check_output(["pdftotext", "-layout", str(path), "-"], text=True))
        assert norm("Kolding kommunale Skolevæsen") in plain
        assert norm("FERIER OG FRIDAGE I SKOLEÅRET 2025/2026") in plain
        # Both published copies say Saturday 27 March, but it was Friday.
        # This row is deliberately withheld pending a corrected final source.
        assert norm("Påskeferie lørdag d. 27. marts – mandag d. 6. april 2026") in plain
    assert norm("De anførte datoer er inkluderet i ferien.") in plain
    source = {
        "id": "dk-kolding-" + which + "-20261204", "url": url,
        "finalUrl": final_url, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
        "fetchedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "captureFormat": "html" if which == "current" else "pdf",
        "contentType": content_type, "rawFileIncluded": False, "captureStatus": "captured",
        "use": "calendar-facts-or-scope",
        "attribution": "Kolding Kommune, municipal school calendar; published factual dates only; incomplete coverage."
    }
    return plain, source

def verify_rows(texts):
    rows = []
    seen = set()
    for start, end, kind, label, dates, source in FACTS["rows"]:
        assert norm(label + " " + dates) in texts[source], (source, label, dates)
        a, b = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
        assert a <= b and (start, end, kind) not in seen
        assert start != "2028-06-24" and not (kind == "easter" and a.year == 2026)
        seen.add((start, end, kind))
        names = dict(zip(("EN", "DE", "DA"), LABELS[kind]))
        rows.append({"country": "DK", "von": start, "bis": end, "name": names["EN"],
            "art": "school-holiday", "providerType": "School", "temporalScope": "FullDay",
            "nationwide": False, "regions": [SCOPE],
            "comment": "Published dates apply only to the selected municipal school calendar. Dates are inclusive; no complete calendar year is certified.",
            "names": names, "sourceIds": ["dk-kolding-" + source + "-20261204"],
            "sourceFactId": "dk-kolding-" + start + "-" + kind, "dateBasis": "published-inclusive"})
    assert len(rows) == 19
    return rows

def run():
    assert subprocess.check_output(["git", "hash-object", str(SOURCE)], text=True).strip() == BASE
    original = json.loads(SOURCE.read_text(encoding="utf-8"))
    before = original["countries"]["DK"]
    assert SCOPE not in before["regions"] and len(before["entries"]) == 131
    texts, sources = {}, []
    for key in ("current", "historic"):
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
    dk["regionNames"][SCOPE] = {"en": "Kolding municipal schools", "de": "Kommunale Schulen in Kolding", "da": "Kolding Kommunes folkeskoler"}
    dk["publicParentRegions"][SCOPE] = [""]
    dk["scopeNoticeMaps"][SCOPE] = {k: v.replace("Aarhus", "Kolding") for k,v in dk["scopeNoticeMaps"]["DK-AARHUS"].items()}
    dk["entries"].extend(rows)
    dk["sources"].extend(sources)
    assert dk["schoolCoverage"] == before["schoolCoverage"] and dk["publicCoverage"] == before["publicCoverage"]
    assert dk["entries"][:131] == before["entries"]
    assert all(v == original["countries"][k] for k,v in out["countries"].items() if k != "DK")
    (HERE / "evidence.json").write_text(json.dumps({"sources": sources, "rows": rows}, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    SOURCE.write_text(json.dumps(out, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print("KOLDING_SOURCE_OK 19 exact source rows and 19 negative controls; 131 old DK entries unchanged")
    print(json.dumps({"sources": sources}, ensure_ascii=False))

if __name__ == "__main__":
    run()
