"""Refs #860: gated Hjørring catalog candidate. Run only on a temporary checkout."""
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
SCOPE = "DK-HJOERRING"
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
    assert final_url == url, final_url
    if which == "current":
        assert content_type == "text/html"
        parser = Text()
        parser.feed(raw.decode("utf-8-sig"))
        plain = norm("".join(parser.parts))
        assert "hj ørring" in plain or "hjørring kommunes folkeskoler" in plain
    else:
        assert raw.startswith(b"%PDF-") and content_type in ("application/pdf", "application/octet-stream")
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "source.pdf"
            pdf.write_bytes(raw)
            plain = norm(subprocess.check_output(["pdftotext","-layout",str(pdf),"-"], text=True))
        assert "hjørring kommunes folkeskoler" in plain and "alle dage incl." in plain
        assert ("2025/2026" if which == "archive" else "2026/2027") in plain
    source = {
        "id": "dk-hjoerring-"+which+"-20261205", "url": url,
        "finalUrl": final_url, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
        "fetchedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "captureFormat": "html" if which == "current" else "pdf", "contentType": content_type,
        "rawFileIncluded": False, "captureStatus": "captured", "use": "calendar-facts-or-scope",
        "attribution": "Hjørring Kommune, municipal folkeskole calendar; factual dates only; incomplete calendar-year coverage."
    }
    return plain, source

MONTHS = "januar februar marts april maj juni juli august september oktober november december".split()
WEEKDAYS = "søndag mandag tirsdag onsdag torsdag fredag lørdag".split()

def sections(plain):
    found = list(re.finditer(r"skoleåret\s+(2026|2027)\s*/\s*(2027|2028)\b", plain))
    out = {}
    for i, m in enumerate(found):
        y = int(m[1])
        assert int(m[2]) == y+1
        block = plain[m.end():found[i+1].start() if i+1<len(found) else len(plain)]
        if "skolestart" in block:
            assert y not in out
            out[y] = block
    assert set(out) == {2026,2027}, sorted(out)
    return out

def date_pattern(d, weekday):
    assert (d.weekday()+1)%7 == weekday
    return WEEKDAYS[weekday]+r"\s+(?:den\s+)?"+str(d.day)+r"\.\s*"+MONTHS[d.month-1]+r"\b"

def match_row(block,label,a,wa,b=None,wb=None):
    pat = re.escape(norm(label))+r"\s*:\s*"+date_pattern(a,wa)
    if b is not None and b != a:
        pat += r"\s*[-–—]\s*"+date_pattern(b,wb)
    m = re.search(pat, block)
    assert m, (label,a,b)
    return m.group()

def evidence_matches(texts):
    scopes = {2025:texts["archive"], **sections(texts["current"])}
    matches = []
    for schoolyear,start,end,kind,wa,wb,label in FACTS["rows"]:
        a,b = dt.date.fromisoformat(start),dt.date.fromisoformat(end)
        assert a<=b and (b.weekday()+1)%7 == wb
        key = "archive" if schoolyear == 2025 else "current"
        if kind == "summer":
            assert a.month==6 and a.day>=24 and a.weekday()==5
            nextday=b+dt.timedelta(days=1)
            assert nextday.month==8 and nextday.year==schoolyear+1
            matches.append((key,match_row(scopes[schoolyear],label,a,wa)))
            matches.append(("current",match_row(scopes[schoolyear+1],"Skolestart",nextday,(wb+1)%7)))
        else:
            matches.append((key,match_row(scopes[schoolyear],label,a,wa,b,wb)))
        if schoolyear == 2026:
            matches.append(("mirror",match_row(texts["mirror"],label,a,wa,None if kind=="summer" else b,wb)))
    # Additional school-start crosscheck against the dated 2026/27 municipal PDF.
    matches.append(("mirror",match_row(texts["mirror"],"Skolestart",dt.date(2026,8,11),2)))
    return matches

def verify_rows(texts):
    evidence_matches(texts)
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
            "sourceIds":(["dk-hjoerring-archive-20261205","dk-hjoerring-current-20261205"] if schoolyear==2025 and kind=="summer" else ["dk-hjoerring-archive-20261205"] if schoolyear==2025 else ["dk-hjoerring-current-20261205","dk-hjoerring-mirror-20261205"] if schoolyear==2026 else ["dk-hjoerring-current-20261205"]),"sourceFactId":"dk-hjoerring-"+start+"-"+kind,
            "dateBasis":"between-published-boundaries" if kind=="summer" else "published-inclusive"})
    assert len(rows)==20
    return rows

def run():
    assert subprocess.check_output(["git", "hash-object", str(SOURCE)], text=True).strip() == BASE
    original = json.loads(SOURCE.read_text(encoding="utf-8"))
    before = original["countries"]["DK"]
    assert SCOPE not in before["regions"] and len(before["entries"]) == 131
    texts, sources = {}, []
    for key in ("current","archive","mirror"):
        texts[key], item = retrieve(key)
        sources.append(item)
    rows = verify_rows(texts)
    # Negative controls: deleting an exact date row must reject the source.
    negative = 0
    for key, phrase in evidence_matches(texts):
        altered = dict(texts)
        altered[key] = texts[key].replace(phrase,"missing")
        try:
            verify_rows(altered)
        except AssertionError:
            negative += 1
        else:
            raise AssertionError(("false positive",phrase))
    assert negative == 30
    out = deepcopy(original)
    dk = out["countries"]["DK"]
    dk["regions"].append(SCOPE)
    dk["regionNames"][SCOPE] = {"en": "Hjørring municipal schools", "de": "Kommunale Schulen in Hjørring", "da": "Hjørring Kommunes folkeskoler"}
    dk["publicParentRegions"][SCOPE] = [""]
    dk["scopeNoticeMaps"][SCOPE] = {k: v.replace("Aarhus", "Hjørring") for k,v in dk["scopeNoticeMaps"]["DK-AARHUS"].items()}
    dk["entries"].extend(rows)
    dk["sources"].extend(sources)
    assert dk["schoolCoverage"] == before["schoolCoverage"] and dk["publicCoverage"] == before["publicCoverage"]
    assert dk["entries"][:131] == before["entries"]
    assert all(v == original["countries"][k] for k,v in out["countries"].items() if k != "DK")
    (HERE / "evidence.json").write_text(json.dumps({"sources": sources, "rows": rows}, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    SOURCE.write_text(json.dumps(out, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print("HJOERRING_SOURCE_OK 20 verified intervals and 30 negative controls; 131 old DK entries unchanged")
    print(json.dumps({"sources": sources}, ensure_ascii=False))

if __name__ == "__main__":
    run()
