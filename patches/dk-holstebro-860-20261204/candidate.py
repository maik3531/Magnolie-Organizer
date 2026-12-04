"""Refs #860: gated Holstebro catalog candidate. Run only on a temporary checkout."""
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
SCOPE = "DK-HOLSTEBRO"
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
LABELS["pentecost_constitution"] = ("Pentecost break incl. Constitution Day", "Pfingstferien einschließlich Verfassungstag", "Pinseferie inkl. Grundlovsdag")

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
    assert final_url == url and content_type == "text/html"
    parser = Text()
    parser.feed(raw.decode("utf-8-sig"))
    plain = norm("".join(parser.parts))
    for marker in ("Oversigt over folkeskolernes ferier og fridage",
                   "Ferieplan i skoleåret 2026-2027", "Ferieplan i skoleåret 2027-2028"):
        assert norm(marker) in plain, marker
    source = {
        "id": "dk-holstebro-current-20261204", "url": url,
        "finalUrl": final_url, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
        "fetchedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "captureFormat": "html", "contentType": content_type,
        "rawFileIncluded": False, "captureStatus": "captured", "use": "calendar-facts-or-scope",
        "attribution": "Holstebro Kommune, municipal folkeskole calendar; published factual dates and stated summer rule only; incomplete calendar-year coverage."
    }
    return plain, source

MONTHS = "januar februar marts april maj juni juli august september oktober november december".split()
def dates(text):
    return [dt.date(int(y), MONTHS.index(m)+1, int(d))
            for d,m,y in re.findall(r"(\d{1,2})\. ([a-z]+) (\d{4})", text)]

def verify_rows(texts):
    plain = texts["current"]
    rows, seen = [], set()
    for start, end, kind, *evidence in FACTS["rows"]:
        for phrase in evidence:
            assert norm(phrase) in plain, phrase
        a, b = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
        assert a <= b and (start, end, kind) not in seen
        assert start != "2028-06-24"
        seen.add((start, end, kind))
        bound = dates(" ".join(evidence))
        if kind == "summer":
            assert norm("sommerferie begynder den sidste lørdag i juni") in plain
            last = dt.date(a.year, 6, 30)
            while last.weekday() != 5:
                last -= dt.timedelta(days=1)
            assert a == last and b == bound[-1] - dt.timedelta(days=1)
            if len(bound) == 2:
                assert a == bound[0]
            else:
                assert len(bound) == 1 and a.year == 2026
        else:
            assert bound == [a,b]
        names = dict(zip(("EN", "DE", "DA"), LABELS[kind]))
        comment = "Published dates apply only to the selected municipal school calendar. Dates are inclusive; no complete calendar year is certified."
        if kind == "summer":
            comment = "Start is the published start or the last Saturday in June per municipal rule (§14a); end is the day before published school start. " + comment
        rows.append({"country": "DK", "von": start, "bis": end, "name": names["EN"],
            "art": "school-holiday", "providerType": "School", "temporalScope": "FullDay",
            "nationwide": False, "regions": [SCOPE], "comment": comment,
            "names": names, "sourceIds": ["dk-holstebro-current-20261204"],
            "sourceFactId": "dk-holstebro-" + start + "-" + kind,
            "dateBasis": "between-published-boundaries" if kind == "summer" else "published-inclusive"})
    assert len(rows) == 14
    return rows

def run():
    assert subprocess.check_output(["git", "hash-object", str(SOURCE)], text=True).strip() == BASE
    original = json.loads(SOURCE.read_text(encoding="utf-8"))
    before = original["countries"]["DK"]
    assert SCOPE not in before["regions"] and len(before["entries"]) == 131
    texts, sources = {}, []
    for key in ("current",):
        texts[key], item = retrieve(key)
        sources.append(item)
    rows = verify_rows(texts)
    # Negative controls: deleting an exact date row must reject the source.
    negative = 0
    for row in FACTS["rows"]:
        for phrase in row[3:]:
            altered = dict(texts)
            altered["current"] = altered["current"].replace(norm(phrase), "missing")
            try:
                verify_rows(altered)
            except AssertionError:
                negative += 1
            else:
                raise AssertionError(("false positive", phrase))
    assert negative == 16
    out = deepcopy(original)
    dk = out["countries"]["DK"]
    dk["regions"].append(SCOPE)
    dk["regionNames"][SCOPE] = {"en": "Holstebro municipal schools", "de": "Kommunale Schulen in Holstebro", "da": "Holstebro Kommunes folkeskoler"}
    dk["publicParentRegions"][SCOPE] = [""]
    dk["scopeNoticeMaps"][SCOPE] = {k: v.replace("Aarhus", "Holstebro") for k,v in dk["scopeNoticeMaps"]["DK-AARHUS"].items()}
    dk["entries"].extend(rows)
    dk["sources"].extend(sources)
    assert dk["schoolCoverage"] == before["schoolCoverage"] and dk["publicCoverage"] == before["publicCoverage"]
    assert dk["entries"][:131] == before["entries"]
    assert all(v == original["countries"][k] for k,v in out["countries"].items() if k != "DK")
    (HERE / "evidence.json").write_text(json.dumps({"sources": sources, "rows": rows}, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    SOURCE.write_text(json.dumps(out, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print("HOLSTEBRO_SOURCE_OK 14 verified intervals and 16 negative controls; 131 old DK entries unchanged")
    print(json.dumps({"sources": sources}, ensure_ascii=False))

if __name__ == "__main__":
    run()
