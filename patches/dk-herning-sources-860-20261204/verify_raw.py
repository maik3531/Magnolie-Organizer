"""Verify Herning's exact published date rows, including split summer intervals."""
import datetime as dt
import hashlib
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

class Tables(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self.row = None
        self.cell = None
    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []
    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)
    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(" ".join(" ".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None

months = dict(zip("januar februar marts april maj juni juli august september oktober november december".split(), range(1,13)))
date_pattern = re.compile(r"\b(\d{1,2})\.?\s+(" + "|".join(months) + r")\s+(\d{4})\b", re.I)
def dates(s):
    return [dt.date(int(y), months[m.lower()], int(d)).isoformat() for d,m,y in date_pattern.findall(s)]
labels = {"sommerferie":"summer","efterårsferie":"autumn","juleferie":"christmas","vinterferie":"winter","påskeferie":"easter","kr. himmelfartsdag":"ascension","pinseferie":"pentecost","grundlovsdag":"constitution"}
def extract(html):
    parser = Tables()
    parser.feed(html)
    rows = []
    for row in parser.rows:
        if len(row) != 3:
            continue
        label = row[0].lower().split("(")[0].strip()
        if label not in labels:
            continue
        start, end = dates(row[1]), dates(row[2])
        if len(start)!=1 or len(end)!=1:
            raise ValueError(f"unrecognized date: {row}")
        starts_in_label = dates(row[0])
        if starts_in_label:
            if len(starts_in_label)!=1 or label!="sommerferie":
                raise ValueError(f"unexpected label date: {row}")
            if not rows:
                start = starts_in_label
            elif rows[-1][0]!="summer" or rows[-1][1]!=starts_in_label[0]:
                raise ValueError(f"summer boundary not paired: {row}")
        rows.append([labels[label], start[0], end[0]])
    return rows

def compare(rows, expected):
    if rows != expected:
        raise AssertionError(json.dumps({"expected":expected,"actual":rows},ensure_ascii=False))
if __name__ == "__main__":
    raw = Path(sys.argv[1]).read_bytes()
    facts = json.loads(Path(__file__).with_name("results.json").read_text())["facts"]
    expected = facts["municipalRows"] + facts["school2029Outside"]
    rows = extract(raw.decode("utf-8-sig"))
    compare(rows, expected)
    # Verify that exact-date checking rejects wrong dates and a missing row.
    for index in (0, 7, 16, 18):
        changed = [r[:] for r in rows]
        changed[index][2] = (dt.date.fromisoformat(changed[index][2])+dt.timedelta(days=1)).isoformat()
        try:
            compare(changed, expected)
        except AssertionError:
            pass
        else:
            raise AssertionError("mutation not detected")
    try:
        compare(rows[:-1], expected)
    except AssertionError:
        pass
    else:
        raise AssertionError("missing row not detected")
    print(json.dumps({"HER NING_RAW_OK".replace(" ",""):True, "bytes":len(raw), "sha256":hashlib.sha256(raw).hexdigest(),"rows":len(rows),"mutationsDetected":5,"scope":"municipal HTML only; first summer start conflict still open","activation":False}))
