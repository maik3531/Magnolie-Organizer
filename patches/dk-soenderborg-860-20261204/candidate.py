"""Refs #860: gated Sønderborg catalog candidate. Run only on a temporary checkout."""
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
SCOPE = "DK-SOENDERBORG"
BASE = "8cc2b34395bd5b57cbb66de9bf695a01008a7007"
LABELS = {
    "summer": ("Summer break", "Sommerferien", "Sommerferie"),
    "autumn": ("Autumn break", "Herbstferien", "Efterårsferie"),
    "christmas": ("Christmas break", "Weihnachtsferien", "Juleferie"),
    "winter": ("Winter break", "Winterferien", "Vinterferie"),
    "easter": ("Easter break", "Osterferien", "Påskeferie"),
    "ascension": ("Ascension break", "Ferien zu Christi Himmelfahrt", "Kristi Himmelfartsferie"),
    "pentecost": ("Pentecost — school closure", "Pfingsten – schulfrei", "Pinse"),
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
    for marker in ("Lukkedage og skoleferie i Sønderborg Kommune", "Skoleåret har 200 skoledage"):
        assert norm(marker) in plain, marker
    source = {
        "id": "dk-soenderborg-current-20261204", "url": url,
        "finalUrl": final_url, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
        "fetchedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "captureFormat": "html", "contentType": content_type,
        "rawFileIncluded": False, "captureStatus": "captured", "use": "calendar-facts-or-scope",
        "attribution": "Sønderborg Kommune, municipal folkeskole calendar; published factual dates and school starts only; incomplete calendar-year coverage."
    }
    return plain, source

MONTHS = "januar februar marts april maj juni juli august september oktober november december".split()
WEEKDAYS = "søndag mandag tirsdag onsdag torsdag fredag lørdag".split()
def sections(plain):
    found = list(re.finditer(r"hvornår holder skolerne lukket i skoleåret\s+(\d{4})\s*/\s*(\d{4})\s*\?", plain))
    out = {}
    for i, m in enumerate(found):
        y = int(m[1])
        assert int(m[2]) == y+1 and y not in out
        out[y] = plain[m.end():found[i+1].start() if i+1<len(found) else len(plain)]
    assert set(range(2025,2029)) <= out.keys(), sorted(out)
    return out

def date_pattern(d, weekday, section_year):
    assert (d.weekday()+1)%7 == weekday
    inferred = section_year if d.month >= 8 else section_year+1
    year = (r"(?:\s+"+str(d.year)+r")?" if inferred == d.year else r"\s+"+str(d.year))
    return WEEKDAYS[weekday]+r"\s+(?:den\s+)?"+str(d.day)+r"\.\s*"+MONTHS[d.month-1]+year+r"(?!\s+\d{4}|\d)"

def evidence_matches(plain):
    scopes = sections(plain)
    matches = []
    for schoolyear,start,end,kind,wa,wb,label in FACTS["rows"]:
        a,b = dt.date.fromisoformat(start),dt.date.fromisoformat(end)
        assert a<=b and (b.weekday()+1)%7 == wb
        first = date_pattern(a,wa,schoolyear)
        label_pattern = r"\s*"+re.escape(norm(label))+r"\b"
        if kind == "summer":
            assert a.month==6 and a.day>=24 and a.weekday()==5
            nextday=b+dt.timedelta(days=1)
            assert nextday.month==8 and nextday.year==schoolyear+1
            m = re.search(first+label_pattern, scopes[schoolyear])
            n = re.search(r"1\.\s+skoledag efter sommerferien\s*[-–—]\s*"+date_pattern(nextday,(wb+1)%7,schoolyear+1), scopes[schoolyear+1])
            assert m and n, (schoolyear,start,end,label,"summer")
            matches.extend([m.group(),n.group()])
        else:
            tail = "" if a==b else r"\s*[-–—]\s*"+date_pattern(b,wb,schoolyear)
            m = re.search(first+tail+label_pattern, scopes[schoolyear])
            assert m, (schoolyear,start,end,label)
            matches.append(m.group())
    return matches

def verify_rows(texts):
    evidence_matches(texts["current"])
    rows, seen = [], set()
    for schoolyear,start,end,kind,wa,wb,label in FACTS["rows"]:
        assert (start,end,kind) not in seen
        seen.add((start,end,kind))
        names = dict(zip(("EN","DE","DA"),LABELS[kind]))
        comment = "Published dates apply only to the selected municipal school calendar. Dates are inclusive; no complete calendar year is certified."
        if kind=="summer":
            comment = "Published summer start to the day before published school start. "+comment
        rows.append({"country":"DK","von":start,"bis":end,"name":names["EN"],
            "art":"school-holiday","providerType":"School","temporalScope":"FullDay",
            "nationwide":False,"regions":[SCOPE],"comment":comment,"names":names,
            "sourceIds":["dk-soenderborg-current-20261204"],"sourceFactId":"dk-soenderborg-"+start+"-"+kind,
            "dateBasis":"between-published-boundaries" if kind=="summer" else "published-inclusive"})
    assert len(rows)==23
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
    for phrase in evidence_matches(texts["current"]):
        altered = {"current": texts["current"].replace(phrase,"missing")}
        try:
            verify_rows(altered)
        except AssertionError:
            negative += 1
        else:
            raise AssertionError(("false positive",phrase))
    assert negative == 26
    out = deepcopy(original)
    dk = out["countries"]["DK"]
    dk["regions"].append(SCOPE)
    dk["regionNames"][SCOPE] = {"en": "Sønderborg municipal schools", "de": "Kommunale Schulen in Sønderborg", "da": "Sønderborg Kommunes folkeskoler"}
    dk["publicParentRegions"][SCOPE] = [""]
    dk["scopeNoticeMaps"][SCOPE] = {k: v.replace("Aarhus", "Sønderborg") for k,v in dk["scopeNoticeMaps"]["DK-AARHUS"].items()}
    dk["entries"].extend(rows)
    dk["sources"].extend(sources)
    assert dk["schoolCoverage"] == before["schoolCoverage"] and dk["publicCoverage"] == before["publicCoverage"]
    assert dk["entries"][:131] == before["entries"]
    assert all(v == original["countries"][k] for k,v in out["countries"].items() if k != "DK")
    (HERE / "evidence.json").write_text(json.dumps({"sources": sources, "rows": rows}, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    SOURCE.write_text(json.dumps(out, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print("SOENDERBORG_SOURCE_OK 23 verified intervals and 26 negative controls; 131 old DK entries unchanged")
    print(json.dumps({"sources": sources}, ensure_ascii=False))

if __name__ == "__main__":
    run()
