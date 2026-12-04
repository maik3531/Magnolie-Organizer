import json, hashlib, sys, re, datetime
from html.parser import HTMLParser
from pathlib import Path
class Tables(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True); self.rows=[]; self.row=None; self.cell=None
    def handle_starttag(self, tag, attrs):
        if tag=="tr": self.row=[]
        if tag in ("td","th") and self.row is not None: self.cell=[]
    def handle_data(self,data):
        if self.cell is not None: self.cell.append(data)
    def handle_endtag(self,tag):
        if tag in ("td","th") and self.cell is not None and self.row is not None:
            self.row.append(" ".join(" ".join(self.cell).split())); self.cell=None
        if tag=="tr" and self.row is not None:
            self.rows.append(self.row); self.row=None
months="januar februar marts april maj juni juli august september oktober november december".split()
def iso(text):
    m=re.search(r"(\d{1,2})\.\s+("+ "|".join(months)+r")\s+(\d{4})",text.lower())
    if not m: return None
    return datetime.date(int(m[3]),months.index(m[2])+1,int(m[1])).isoformat()
raw=Path(sys.argv[1]).read_bytes()
facts=json.loads(Path(__file__).with_name("facts.json").read_text())
p=Tables(); p.feed(raw.decode("utf-8-sig"))
pairs=set()
labels={"sommerferie":"summer","efterårsferie":"autumn","juleferie":"christmas","vinterferie":"winter","påskeferie":"easter","kristi himmelfart":"ascension","pinseferie":"pentecost","grundlovsdag":"constitution"}
for row in p.rows:
    if len(row)!=3: continue
    a,b=iso(row[1]),iso(row[2])
    if a and not b and row[0].strip().lower()=="grundlovsdag": b=a
    label=row[0].strip().lower()
    kind=next((v for k,v in labels.items() if label.startswith(k)),None)
    if kind and a and b: pairs.add((kind,a,b))
missing=[(k,a,b) for k,a,b in facts["rows"] if (k,a,b) not in pairs]
assert not missing, missing
# The separate childcare tables have a different layout; only 3-column
# school-date rows were matched. Require the exact municipal scope text.
assert "Alle folkeskoler i Horsens Kommune" in raw.decode("utf-8-sig")
print(json.dumps({"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest(),"matched":len(facts["rows"]),"source":facts["source"],"capturedAt":datetime.datetime.now(datetime.timezone.utc).isoformat()}))
