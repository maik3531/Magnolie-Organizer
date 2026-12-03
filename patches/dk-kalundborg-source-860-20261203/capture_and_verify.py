#!/usr/bin/env python3
"""#860: acquire a public municipal source, then test an isolated eight-row candidate.
Never publish the HTML or change coverage, routing or public holidays.
Run only in a disposable checkout, with a working network.
"""
import copy
import datetime as dt
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
import urllib.request

URL = "https://www.kalundborg.dk/service-and-selvbetjening/boern-unge-and-familie/skoler-sfo-og-uddannelser/skoleferier"
SID = "dk-kalundborg-school-20261203"
REGION = "DK-KALUNDBORG"
TARGETS = [
    ("2025-12-20", "2026-01-04", "christmas", "juleferie", "20.12.25", "04.01.26"),
    ("2026-02-07", "2026-02-15", "winter", "vinterferie", "07.02.26", "15.02.26"),
    ("2026-03-28", "2026-04-06", "easter", "påskeferie", "28.03.26", "06.04.26"),
    ("2026-05-14", "2026-05-17", "ascension", "kristi himmelfartsdag", "14.05.26", "17.05.26"),
    ("2026-05-23", "2026-05-25", "pentecost", "pinseferie", "23.05.26", "25.05.26"),
    ("2026-06-05", "2026-06-05", "constitution", "grundlovsdag", "05.06.26", "05.06.26"),
    ("2028-10-14", "2028-10-22", "autumn", "efterårsferie", "14. oktober", "22. oktober"),
    ("2028-12-21", "2029-01-02", "christmas", "juleferie", "21. december 2028", "2. januar 2029"),
]

class Blocks(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.blocks = []
    def handle_starttag(self, tag, attrs):
        if tag in {"li", "h2", "h3", "h4", "p"}:
            self.stack.append((tag, []))
    def handle_data(self, data):
        for _, chunks in self.stack:
            chunks.append(data)
    def handle_endtag(self, tag):
        if self.stack and self.stack[-1][0] == tag:
            _, chunks = self.stack.pop()
            self.blocks.append((tag, " ".join("".join(chunks).lower().split())))

def verify_page(html):
    parser = Blocks()
    parser.feed(html)
    headings = [v for tag, v in parser.blocks if tag in {"h2", "h3", "h4"}]
    assert any("2025/2026" in h for h in headings), headings
    assert any("2028/2029" in h for h in headings), headings
    # Match the relevant heading's own following list items, not a global bag
    # of dates. Fail closed if the publishing structure changes.
    section = None
    lists = {}
    for tag, v in parser.blocks:
        if tag in {"h2", "h3", "h4"}:
            section = next((yr for yr in ("2025/2026","2026/2027","2027/2028","2028/2029") if yr in v), None)
        elif tag == "li" and section:
            lists.setdefault(section, []).append(v)
    def matched(line, name, first, last):
        if not line.startswith(name + ":"):
            return False
        # The exact two expected date tokens must be in sequence, even if equal.
        return re.search(re.escape(first) + r"\s*[-–—]\s*(?:[^\d]*?)" + re.escape(last) + r"(?![\d.])", line) is not None
    for i, (_, _, _, name, first, last) in enumerate(TARGETS):
        scope = "2025/2026" if i < 6 else "2028/2029"
        hits = [line for line in lists.get(scope, []) if matched(line, name, first, last)]
        assert len(hits) == 1, (scope, name, first, last, len(hits))
    return len(TARGETS)

def self_test():
    sample = "<h2>2025/2026</h2><ul>"
    for _, _, _, name, first, last in TARGETS[:6]:
        sample += f"<li>{name}: Fredag {first} - Søndag {last}</li>"
    sample += "</ul><h2>2028/2029</h2><ul>"
    for _, _, _, name, first, last in TARGETS[6:]:
        sample += f"<li>{name}: {first} – {last}</li>"
    sample += "</ul>"
    assert verify_page(sample) == 8
    for old, new in [("04.01.26", "03.01.26"), ("22. oktober", "23. oktober"), ("2028/2029", "2027/2028")]:
        try:
            verify_page(sample.replace(old, new))
        except AssertionError:
            pass
        else:
            raise AssertionError("Undetected mutation: " + old)
    print("Source parser fixture: 8/8 positive, 3/3 negative", flush=True)

def main():
    self_test()
    path = Path("contracts/holiday-official-catalog.json")
    original = json.loads(path.read_text(encoding="utf-8"))
    dk = original["countries"]["DK"]
    before = copy.deepcopy(dk)
    assert dk["schoolYears"] == [2026, 2027, 2028]
    assert dk["schoolCoverage"] == {}
    assert not any(s["id"] == SID for s in dk["sources"])
    req = urllib.request.Request(URL, headers={"User-Agent":"Magnolie Organizer calendar source verification/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        assert resp.status == 200 and resp.geturl() == URL, (resp.status, resp.geturl())
        raw = resp.read(2_000_001)
        assert 0 < len(raw) <= 2_000_000
        ct = resp.headers.get("Content-Type","")
        assert "text/html" in ct.lower()
        charset = resp.headers.get_content_charset() or "utf-8"
    source = {"id": SID, "url": URL, "finalUrl": URL, "bytes": len(raw),
              "sha256": hashlib.sha256(raw).hexdigest(),
              "fetchedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
              "captureFormat": "html", "contentType": ct,
              "rawFile": SID + ".html", "rawFileIncluded": False,
              "captureStatus":"captured","use":"calendar-facts-or-scope",
              "attribution":"Kalundborg Kommune, Børn- og Familieudvalget, decisions 12.06.2024 and 07.05.2026; factual dates only"}
    print("SOURCE " + json.dumps(source, ensure_ascii=False), flush=True)
    assert verify_page(raw.decode(charset)) == 8
    print("LIVE source: 8/8 exact inclusive intervals, 2 correct school-year scopes", flush=True)
    existing = [r for r in dk["entries"] if REGION in r["regions"]]
    templates = {r["sourceFactId"].rsplit("-", 1)[-1]: r for r in existing}
    assert len(existing) == 15
    candidate = []
    for start, end, kind, *_ in TARGETS:
        assert not any(r["von"] == start and r["bis"] == end for r in existing)
        row = copy.deepcopy(templates[kind if kind != "constitution" else "pentecost"])
        if kind == "constitution":
            row["name"] = "Constitution Day — school closure"
            row["names"] = {"EN":row["name"],"DE":"Verfassungstag – schulfrei","DA":"Grundlovsdag"}
        row.update(von=start,bis=end,sourceIds=[SID],sourceFactId=f"dk-kalundborg-{start}-{kind}")
        assert row["regions"] == [REGION] and row["art"] == "school-holiday" and row["providerType"] == "School"
        candidate.append(row)
    dk["sources"].append(source)
    dk["entries"].extend(candidate)
    assert dk["entries"][:-8] == before["entries"]
    assert {k:v for k,v in dk.items() if k not in {"entries","sources"}} == {k:v for k,v in before.items() if k not in {"entries","sources"}}
    path.write_text(json.dumps(original, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print("CANDIDATE " + json.dumps(candidate,ensure_ascii=False), flush=True)
    subprocess.run(["python3","tools/generate_holiday_catalog.py"],check=True)
    subprocess.run(["python3","tools/generate_holiday_catalog.py","--check"],check=True)
    subprocess.run(["git","diff","--stat"],check=True)
    print("Generator candidate and regenerated constants: passed. No source changes committed.", flush=True)

if __name__ == "__main__":
    main()
