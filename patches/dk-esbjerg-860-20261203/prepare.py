#!/usr/bin/env python3
"""#860: verify raw official Esbjerg data and build a temporary catalog candidate."""
import copy
import datetime as dt
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
import tempfile
import sys

ROOT=Path(__file__).resolve().parents[2]
FACTS=json.loads(Path(__file__).with_name("facts.json").read_text())
REG=FACTS["region"]
URL=FACTS["source"]
CAT=ROOT/"contracts/holiday-official-catalog.json"
SOURCE_ID="dk-esbjerg-school-20261203"
MONTHS="januar februar marts april maj juni juli august september oktober november december".split()
LABELS={
"summer":("Sommerferie", "Summer break", "Sommerferien", "Sommerferie"),
"autumn":("Efterårsferie","Autumn break","Herbstferien","Efterårsferie"),
"christmas":("Juleferie","Christmas break","Weihnachtsferien","Juleferie"),
"winter":("Vinterferie","Winter break","Winterferien","Vinterferie"),
"easter":("Påskeferie","Easter break","Osterferien","Påskeferie"),
"ascension":("Kr. Himmelfartsferie","Ascension break","Ferien zu Christi Himmelfahrt","Kristi Himmelfartsferie"),
"pentecost":("Pinseferie","Pentecost break","Pfingstferien","Pinseferie")
}
class Plain(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip=0
        self.parts=[]
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style"): self.skip+=1
    def handle_endtag(self,tag):
        if tag in ("script","style"): self.skip=max(0,self.skip-1)
    def handle_data(self,data):
        if not self.skip: self.parts.append(data)
def normalize(raw):
    p=Plain();p.feed(raw.decode("utf-8-sig"))
    return re.sub(r"\s+"," "," ".join(p.parts)).strip()
def date_text(iso):
    d=dt.date.fromisoformat(iso)
    return f"{d.day}. {MONTHS[d.month-1]} {d.year}"
def verify(text):
    assert re.search(r"Alle folkeskoler i Esbjerg Kommune har en fælles plan",text,re.I),"scope"
    heads=list(re.finditer(r"Skoleåret\s+(202[567])\s*[-–—]\s*(202[678])",text,re.I))
    sections={}
    for i,m in enumerate(heads):
        section=text[m.end():heads[i+1].start() if i+1<len(heads) else len(text)]
        k=m[1]+"-"+m[2]
        if len(section)>len(sections.get(k,"")): sections[k]=section
    assert set(sections)>={"2025-2026","2026-2027","2027-2028"}, "school years"
    for a,b,kind,sy in FACTS["periods"]:
        label=re.escape(LABELS[kind][0])
        pattern=label+r"\s*(?:20\d\d)?\s*:?\s*"+re.escape(date_text(a))+r"\s*[-–—]\s*"+re.escape(date_text(b))
        assert re.search(pattern,sections[sy],re.I),(a,b,kind,sy)
    assert re.search(r"Grundlovsdag\s*:?\s*"+re.escape(date_text(FACTS["partial"][0]))+r"\s*\(undervisning slutter kl\.\s*12\.00\)",sections["2025-2026"],re.I),"partial day"
    assert re.search(re.escape(date_text(FACTS["unknownSummerStart"]))+r"\s*[-–—]\s*slutdato er endnu ikke fastlagt",sections["2027-2028"],re.I),"open summer endpoint"
    assert all("Alle datoer er inklusiv" in sections[sy] for sy in ("2025-2026","2026-2027","2027-2028")), "inclusive dates"
def make_rows():
    rows=[]
    for a,b,kind,sy in FACTS["periods"]:
        _,en,de,da=LABELS[kind]
        rows.append(dict(country="DK",von=a,bis=b,name=en,art="school-holiday",providerType="School",temporalScope="FullDay",nationwide=False,regions=[REG],comment="Common municipal public-school calendar; inclusive dates. Not a childcare schedule or a completeness certificate.",names={"EN":en,"DE":de,"DA":da},sourceIds=[SOURCE_ID],sourceFactId=f"dk-esbjerg-{a}-{kind}",dateBasis="published-inclusive"))
    a=FACTS["partial"][0]
    rows.append(dict(country="DK",von=a,bis=a,name="Constitution Day — lessons end at noon",art="school-holiday",providerType="School",temporalScope="PartDay",nationwide=False,regions=[REG],comment="Municipal school lessons end at 12:00; not a full school closure. No unreported end time inferred.",names={"EN":"Constitution Day — lessons end at noon","DE":"Verfassungstag – Unterricht endet um 12 Uhr","DA":"Grundlovsdag – undervisning slutter kl. 12"},sourceIds=[SOURCE_ID],sourceFactId=f"dk-esbjerg-{a}-constitution-part",dateBasis="published-inclusive"))
    return rows
def main():
    before=CAT.read_text(encoding="utf-8")
    sha=subprocess.check_output(["git","hash-object",str(CAT)],text=True).strip()
    assert sha==FACTS["catalogBlob"],(sha,FACTS["catalogBlob"])
    with tempfile.TemporaryDirectory() as d:
        file=Path(d)/"raw.html"
        meta=subprocess.check_output(["curl","--fail","--silent","--show-error","--location","--max-time","60","--retry","2","--output",str(file),"--write-out","%{url_effective}\n%{content_type}",URL],text=True).splitlines()
        raw=file.read_bytes()
    assert meta[0].startswith("https://skoler.esbjerg.dk/") and "html" in meta[1].lower()
    text=normalize(raw);verify(text)
    mutations=0
    for old,new in (("Alle folkeskoler i Esbjerg Kommune har en fælles plan","En skole har en plan"),("12.00)","13.00)"),("24. juni 2028","25. juni 2028")):
        bad=text.replace(old,new)
        assert bad!=text
        try: verify(bad)
        except AssertionError: mutations+=1
        else: raise AssertionError("mutation escaped")
    evidence=dict(id=SOURCE_ID,url=URL,finalUrl=meta[0],bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),fetchedAt=dt.datetime.now(dt.timezone.utc).isoformat(),captureFormat="html",contentType=meta[1],rawFile="dk-esbjerg-school-20261203.html",rawFileIncluded=False,captureStatus="captured",use="calendar-facts-or-scope",attribution="Esbjerg Kommune, municipal public-school calendar; factual dates only")
    print("ESBJERG_SOURCE "+json.dumps(evidence,ensure_ascii=False),flush=True)
    print(f"ESBJERG_SOURCE_OK {len(FACTS['periods'])} exact intervals, 1 part-day, 1 open endpoint, {mutations}/3 negative mutations",flush=True)
    catalog=json.loads(before);old=copy.deepcopy(catalog);dk=catalog["countries"]["DK"]
    assert REG not in dk["regions"]
    dk["regions"].append(REG)
    dk["regionNames"][REG]={"en":"Esbjerg municipal schools","de":"Kommunale Schulen in Esbjerg","da":"Esbjerg Kommunes folkeskoler"}
    dk["publicParentRegions"][REG]=[""]
    dk["scopeNoticeMaps"][REG]={"en":"Common municipal school lesson calendar in Esbjerg only; independent schools, upper-secondary schools, SFO/childcare and school-specific changes are excluded. Published dates do not certify a complete calendar year.","de":"Gemeinsamer Unterrichtskalender der kommunalen Schulen in Esbjerg; freie Schulen, Sekundarstufe II, SFO/Betreuung und schulindividuelle Änderungen sind nicht erfasst. Keine bestätigte vollständige Kalenderjahresabdeckung.","da":"Fælles undervisningskalender for Esbjerg Kommunes folkeskoler; ikke frie skoler, ungdomsuddannelser, SFO/pasning eller lokale ændringer. Ikke en fuldstændig kalenderårsoversigt."}
    dk["sources"].append(evidence);rows=make_rows();dk["entries"].extend(rows)
    assert dk["schoolCoverage"]==old["countries"]["DK"]["schoolCoverage"]=={}
    assert dk["publicCoverage"]==old["countries"]["DK"]["publicCoverage"]
    assert dk["schoolYears"]==old["countries"]["DK"]["schoolYears"]
    assert [r for r in dk["entries"] if REG not in r["regions"]]==old["countries"]["DK"]["entries"]
    assert len(rows)==20 and len({r["sourceFactId"] for r in rows})==20
    assert sum(r["temporalScope"]=="PartDay" for r in rows)==1
    assert all(r["art"]=="school-holiday" and not r["nationwide"] and r["regions"]==[REG] for r in rows)
    restored=copy.deepcopy(catalog);restore=restored["countries"]["DK"]
    restore["regions"].pop();del restore["regionNames"][REG];del restore["publicParentRegions"][REG];del restore["scopeNoticeMaps"][REG];restore["sources"].pop();del restore["entries"][-len(rows):]
    assert restored==old
    canonical=json.dumps(old,ensure_ascii=False,indent=2)+"\n"
    assert canonical==before,"source formatting changed"
    CAT.write_text(json.dumps(catalog,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("ESBJERG_CANDIDATE_OK 20 rows; other entries, years and authority unchanged",flush=True)
if __name__=="__main__": main()
