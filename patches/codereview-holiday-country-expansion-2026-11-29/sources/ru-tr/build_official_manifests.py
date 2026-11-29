#!/usr/bin/env python3
"""Build finite-year RU/TR evidence manifests from the captured official sources.

No live provider or calculated lunar dates are used. The two Russian scanned
decrees were read directly; their exact transfers are asserted below. The Turkish
religious dates and half-day rows are parsed from Diyanet's official annual table.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
import hashlib
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
SOURCES = {}
CHECKS = []


def check(label, condition):
    if not condition:
        raise AssertionError(label)
    CHECKS.append(label)


for filename in ("official-fetch-manifest.json", "official-additional-fetch-manifest.json", "ru-decrees-fetch-manifest.json"):
    manifest = json.loads((ROOT / filename).read_text())
    rows = manifest if isinstance(manifest, list) else manifest["results"]
    for row in rows:
        if row["status"] != 200:
            continue
        source_id = row.get("id", row.get("name"))
        content = (ROOT / row["file"]).read_bytes()
        check("source hash: " + source_id, hashlib.sha256(content).hexdigest() == row["sha256"])
        SOURCES[source_id] = {
            "id": source_id, "url": row["url"], "sha256": row["sha256"],
            "fetchedAt": row.get("fetchedAt", manifest.get("fetchedUTC") if isinstance(manifest, dict) else None),
            "file": row["file"], "httpStatus": 200,
        }


def plain(source_id):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", (ROOT / SOURCES[source_id]["file"]).read_text()))).strip()


def evidence(source_id, *anchors):
    content = plain(source_id)
    for anchor in anchors:
        check(source_id + " contains " + anchor, anchor in content)


def row(country, start, name, local, *, end=None, kind="public-holiday", ptype="Public", scope="FullDay", comment="", local_comment="", sources=(), role=None, observed_from=None):
    item = {
        "von": start, "bis": end or start, "name": name, "art": kind,
        "country": country, "providerType": ptype, "temporalScope": scope,
        "comment": comment, "nationwide": True, "regions": [],
        "names": {"EN": name, country: local}, "sourceIds": list(sources),
    }
    if local_comment:
        item["comments"] = {"EN": comment, country: local_comment}
    if role:
        item["holidayRole"] = role
    if observed_from:
        item["observedFrom"] = observed_from
    return item


RU_FIXED = [
    (1, 1, "New Year holidays", "Новогодние каникулы"),
    (1, 2, "New Year holidays", "Новогодние каникулы"),
    (1, 3, "New Year holidays", "Новогодние каникулы"),
    (1, 4, "New Year holidays", "Новогодние каникулы"),
    (1, 5, "New Year holidays", "Новогодние каникулы"),
    (1, 6, "New Year holidays", "Новогодние каникулы"),
    (1, 7, "Orthodox Christmas", "Рождество Христово"),
    (1, 8, "New Year holidays", "Новогодние каникулы"),
    (2, 23, "Defender of the Fatherland Day", "День защитника Отечества"),
    (3, 8, "International Women's Day", "Международный женский день"),
    (5, 1, "Spring and Labour Day", "Праздник Весны и Труда"),
    (5, 9, "Victory Day", "День Победы"),
    (6, 12, "Russia Day", "День России"),
    (11, 4, "National Unity Day", "День народного единства"),
]
# Source-image transcription, directly read from the signed official one-page
# decrees. The dates here are not inferred from a general holiday algorithm.
RU_DECREES = {
    2026: {"number": "1466", "signed": "2025-09-24", "transfers": [("2026-01-03", "2026-01-09"), ("2026-01-04", "2026-12-31")]},
    2027: {"number": "1187", "signed": "2026-09-17", "transfers": [("2027-01-02", "2027-11-05"), ("2027-01-03", "2027-12-31"), ("2027-02-20", "2027-02-22")]},
}
RU_ART112_OBSERVED = {
    2026: [("2026-03-08", "2026-03-09"), ("2026-05-09", "2026-05-11")],
    2027: [("2027-05-01", "2027-05-03"), ("2027-05-09", "2027-05-10"), ("2027-06-12", "2027-06-14")],
}


def russian(year):
    law = "ru-law-112-mintrud"
    evidence(law, "1, 2, 3, 4, 5, 6 и 8 января", "7 января", "23 февраля", "8 марта", "1 мая", "9 мая", "12 июня", "4 ноября", "выходной день переносится на следующий после праздничного рабочий день")
    sid = f"ru-decree-{year}-pdf"
    image_id = f"ru-decree-{year}-png"
    entries = [row("RU", f"{year}-{month:02}-{day:02}", en, ru, sources=(law,), role="actual") for month, day, en, ru in RU_FIXED]
    for source, target in RU_DECREES[year]["transfers"]:
        entries.append(row("RU", target, "Transferred day off", "Перенесённый выходной день",
            comment=f"Day off transferred from {source} by Russian Government Decree No. {RU_DECREES[year]['number']}; federal five-day working-week calendar.",
            local_comment=f"Выходной перенесён с {source} постановлением Правительства РФ № {RU_DECREES[year]['number']}; федеральный календарь пятидневной рабочей недели.",
            sources=(sid, image_id), role="transferred-day-off", observed_from=source))
    for source, target in RU_ART112_OBSERVED[year]:
        check("RU weekend holiday source " + source, date.fromisoformat(source).weekday() >= 5)
        check("RU observed Monday " + target, date.fromisoformat(target).weekday() == 0)
        entries.append(row("RU", target, "Substitute day off", "Выходной в связи с переносом праздничного дня",
            comment=f"Substitute day off for {source} under Article 112 of the Russian Labour Code; federal five-day working-week calendar.",
            local_comment=f"Выходной за {source} по статье 112 ТК РФ; федеральный календарь пятидневной рабочей недели.",
            sources=(law,), role="substitute-day-off", observed_from=source))
    sources = [SOURCES[law], SOURCES[sid], SOURCES[image_id]]
    if year == 2027:
        evidence("ru-transfers-2027-meteorf", "2 и 3 января выпадают на субботу и воскресенье", "на пятницу, 5 ноября, и пятницу, 31 декабря, соответственно", "с субботы 20 февраля на понедельник 22 февраля")
        sources.append(SOURCES["ru-transfers-2027-meteorf"])
    working = [] if year == 2026 else [{"date": "2027-02-20", "working": True, "transferredRestDay": "2027-02-22", "sourceIds": [sid, image_id], "comment": "A working Saturday in the federal five-day working-week calendar; this is not a holiday entry."}]
    check(f"RU{year} fixed holiday count", sum(x.get("holidayRole") == "actual" for x in entries) == 14)
    check(f"RU{year} January 8 present", any(x["von"] == f"{year}-01-08" for x in entries))
    check(f"RU{year} total public dates", len(entries) == (18 if year == 2026 else 20))
    check(f"RU{year} working Saturday not a holiday", all(x["von"] != "2027-02-20" for x in entries))
    return {
        "schemaVersion": 1, "country": "RU", "year": year, "sources": sources,
        "entries": entries, "workingDayOverrides": working,
        "coverage": {
            "public": {"complete": True, "von": f"{year}-01-01", "bis": f"{year}-12-31", "nationwide": True, "regions": [], "basis": "Federal statutory holidays plus substitute/transferred days off for the standard five-day working week; regional holidays and employer-specific schedules are outside this dataset."},
            "school": {"complete": False, "periods": [], "reason": "No binding nationwide school calendar; ministry recommendations are not imported as universally applicable holidays."},
        },
        "limitations": ["Working-day overrides are evidence metadata only. The existing organizer cannot turn a weekend into a working day.", "No regional or employer-specific additional days off are certified."],
    }


class Table(HTMLParser):
    def __init__(self):
        super().__init__(); self.rows = []; self.row = None; self.cell = None
    def handle_starttag(self, tag, attrs):
        if tag == "tr": self.row = []
        if tag in ("td", "th") and self.row is not None: self.cell = []
        if tag == "br" and self.cell is not None: self.cell.append(" ")
    def handle_data(self, data):
        if self.cell is not None: self.cell.append(data)
    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(re.sub(r"\s+", " ", "".join(self.cell)).strip()); self.cell = None
        if tag == "tr" and self.row is not None:
            self.rows.append(self.row); self.row = None


MONTHS = {"OCAK": 1, "MART": 3, "NİSAN": 4, "MAYIS": 5, "TEMMUZ": 7, "AĞUSTOS": 8, "EKİM": 10}
WEEKDAYS = {"PAZARTESİ": 0, "SALI": 1, "ÇARŞAMBA": 2, "PERŞEMBE": 3, "CUMA": 4, "CUMARTESİ": 5, "PAZAR": 6}
TR_NAMES = {
    "YILBAŞI": ("New Year's Day", "Yılbaşı"),
    "RAMAZAN BAYRAMI AREFESİ": ("Ramadan Feast Eve", "Ramazan Bayramı Arefesi"),
    "ULUSAL EGEMENLİK VE ÇOCUK BAYRAMI": ("National Sovereignty and Children's Day", "Ulusal Egemenlik ve Çocuk Bayramı"),
    "EMEK VE DAYANIŞMA GÜNÜ": ("Labour and Solidarity Day", "Emek ve Dayanışma Günü"),
    "ATATÜRK’Ü ANMA GENÇLİK VE SPOR BAYRAMI": ("Commemoration of Atatürk, Youth and Sports Day", "Atatürk'ü Anma, Gençlik ve Spor Bayramı"),
    "KURBAN BAYRAMI AREFESİ": ("Sacrifice Feast Eve", "Kurban Bayramı Arefesi"),
    "DEMOKRASİ VE MİLLİ BİRLİK GÜNÜ": ("Democracy and National Unity Day", "Demokrasi ve Millî Birlik Günü"),
    "ZAFER BAYRAMI": ("Victory Day", "Zafer Bayramı"),
}


def turkish_public(year):
    sid = f"tr-diyanet-public-{year}"
    content = (ROOT / SOURCES[sid]["file"]).read_text()
    check(f"Diyanet body year {year}", re.search(rf">\s*{year}\s+YILI", content) is not None)
    table = Table(); table.feed(content)
    rows = [r for r in table.rows if len(r) == 4 and re.search(r"\d+\s+(?:" + "|".join(MONTHS) + ")", r[2])]
    check(f"Diyanet{year} source table rows", len(rows) == 16)
    result = []
    for label, duration, dates, weekdays in rows:
        tokens = re.findall(r"(\d+)\s+(" + "|".join(MONTHS) + ")", dates)
        days = weekdays.split()
        check(f"Diyanet{year} weekday columns: " + label, len(tokens) == len(days))
        for index, (day, month) in enumerate(tokens):
            value = date(year, MONTHS[month], int(day))
            check("Diyanet weekday " + value.isoformat() + " " + label, value.weekday() == WEEKDAYS[days[index]])
            half = "AREFESİ" in label or ("CUMHURİYET" in label and int(day) == 28)
            if "CUMHURİYET" in label:
                en, tr = ("Republic Day Eve", "Cumhuriyet Bayramı Arifesi") if half else ("Republic Day", "Cumhuriyet Bayramı")
                check("Diyanet Republic duration", duration == "1,5 GÜN")
            elif label in ("RAMAZAN BAYRAMI", "KURBAN BAYRAMI"):
                number = re.search(r"([1-4])\. GÜN", duration)[1]
                en = ("Ramadan Feast" if label.startswith("RAMAZAN") else "Sacrifice Feast") + f" (day {number})"
                tr = ("Ramazan Bayramı" if label.startswith("RAMAZAN") else "Kurban Bayramı") + f" ({number}. gün)"
            else:
                normalized = label.replace("'", "’").replace("´", "’").rstrip("*")
                en, tr = TR_NAMES[normalized]
            check("Diyanet duration " + value.isoformat() + " " + label, duration == "1/2 GÜN" if half and "CUMHURİYET" not in label else duration in ("1 GÜN", "1. GÜN", "2. GÜN", "3. GÜN", "4. GÜN", "1,5 GÜN"))
            result.append(row("TR", value.isoformat(), en, tr, scope="HalfDay" if half else "FullDay",
                comment="Holiday begins at 13:00 under Law No. 2429." if half else "",
                local_comment="2429 sayılı Kanun uyarınca saat 13.00'ten itibaren tatildir." if half else "",
                sources=(sid, "tr-law-2429"), role="actual"))
    check(f"TR{year} public count", len(result) == 17)
    check(f"TR{year} three halfdays", Counter(x["temporalScope"] for x in result) == {"FullDay": 14, "HalfDay": 3})
    check(f"TR{year} Ramadan anchor", any(x["von"] == ("2026-03-20" if year == 2026 else "2027-03-09") and x["name"] == "Ramadan Feast (day 1)" for x in result))
    return result


def turkish(year):
    evidence("tr-law-2429", "28 Ekim günü saat 13:00´ten itibaren", "Arefe günü saat 13:00´ten itibaren 3,5 gündür", "Arefe gunu saat 13:00´ten itibaren 4,5 gündür")
    previous = "tr-meb-2025-2026"
    current = "tr-meb-2026-2027-www"
    evidence(previous, "19 Ocak 2026", "30 Ocak 2026", "16 Mart 2026", "20 Mart 2026", "26 Haziran 2026")
    evidence(current, "14 Eylül 2026", "7-11 Eylül 2026", "16 Kasım 2026", "20 Kasım 2026", "25 Ocak 2027", "5 Şubat 2027", "8 Mart 2027", "12 Mart 2027", "25 Haziran 2027")
    entries = turkish_public(year)
    school = [("2026-01-19", "2026-01-30", "Semester break", "Yarıyıl tatili", previous),
              ("2026-03-16", "2026-03-20", "Spring break", "İkinci dönem ara tatili", previous),
              ("2026-11-16", "2026-11-20", "Autumn break", "Birinci dönem ara tatili", current)] if year == 2026 else [
              ("2027-01-25", "2027-02-05", "Semester break", "Yarıyıl tatili", current),
              ("2027-03-08", "2027-03-12", "Spring break", "İkinci dönem ara tatili", current)]
    for start, end, en, tr, sid in school:
        entries.append(row("TR", start, en, tr, end=end, kind="school-holiday", ptype="School",
            comment="Ministry of National Education calendar; the published school-break boundaries are inclusive.",
            local_comment="Millî Eğitim Bakanlığı takvimi; yayımlanan tatil başlangıç ve bitiş günleri dahildir.", sources=(sid,)))
    if year == 2026:
        start = (date(2026, 6, 26) + timedelta(days=1)).isoformat()
        end = (date(2026, 9, 7) - timedelta(days=1)).isoformat()
        entries.append(row("TR", start, "Summer break (standard school calendar)", "Yaz tatili (genel okul takvimi)", end=end,
            kind="school-holiday", ptype="School",
            comment="Common summer interval derived from the published last lesson day (26 June) and earliest return for preschool/first-grade orientation (7 September). The later general term start (14 September) is not used to mark 7–13 September as a nationwide school holiday.",
            local_comment="Yayımlanan son ders günü (26 Haziran) ve okul öncesi/1. sınıf uyum eğitimlerinin en erken başlangıcından (7 Eylül) türetilen ortak yaz tatili aralığıdır. Genel dönem 14 Eylül'de başlasa da 7–13 Eylül ülke genelinde tatil sayılmamıştır.",
            sources=(previous, current)))
    # Preserve the official boundary as a marker, without inventing the unknown
    # end of summer 2027 or claiming that the boundary day is itself a vacation.
    if year == 2027:
        entries.append(row("TR", "2027-06-25", "End of lessons", "Eğitim öğretim yılının son günü", kind="school-holiday", ptype="EndOfLessons",
            comment="Official final lesson day. The following school-year start is not established by this source.",
            local_comment="Resmî son ders günüdür. Sonraki eğitim öğretim yılının başlangıcı bu kaynakta belirtilmemiştir.", sources=(current,)))
    return {
        "schemaVersion": 1, "country": "TR", "year": year,
        "sources": [SOURCES[f"tr-diyanet-public-{year}"], SOURCES["tr-law-2429"], SOURCES[previous], SOURCES[current]],
        "entries": entries, "workingDayOverrides": [],
        "coverage": {
            "public": {"complete": True, "von": f"{year}-01-01", "bis": f"{year}-12-31", "nationwide": True, "regions": [], "basis": "Diyanet annual public-holiday table and Law No. 2429, including the three 13:00 half-day starts."},
            "school": {"complete": False, "periods": [{"von": e["von"], "bis": e["bis"], "providerType": e["providerType"]} for e in entries if e["art"] == "school-holiday"], "reason": "Known MEB 2025/26 and 2026/27 dates only; no complete calendar-year coverage is certified across school types. The 2027/28 calendar has not been captured, so no summer end or autumn 2027 dates are invented."},
        },
        "limitations": ["The summer interval in 2026 ends on 6 September, before preschool/first-grade orientation starts on 7 September. The differing 7–13 September period is not imported as a nationwide vacation.", "No school-year coverage authorizes replacement of existing school data.", "Half-day holidays begin at 13:00 and must not be promoted to full-day leave."],
    }


def main():
    outputs = []
    for country, builder in (("RU", russian), ("TR", turkish)):
        for year in (2026, 2027):
            manifest = builder(year)
            manifest["entries"].sort(key=lambda e: (e["von"], e["bis"], e["art"], e["name"]))
            for entry in manifest["entries"]:
                check("date/order " + country + entry["von"] + entry["name"], date.fromisoformat(entry["von"]) <= date.fromisoformat(entry["bis"]))
                check("entry country/year " + country + entry["von"] + entry["name"], entry["country"] == country and int(entry["von"][:4]) == year)
                check("nonempty source evidence " + country + entry["von"] + entry["name"], bool(entry["sourceIds"]) and all(s in SOURCES for s in entry["sourceIds"]))
            if country == "TR" and year == 2027:
                check("TR2027 overlapping May19 identities retained", len([e for e in manifest["entries"] if e["von"] == "2027-05-19"]) == 2)
                check("TR2027 no guessed summer holiday", not any(e["art"] == "school-holiday" and e["providerType"] == "School" and e["von"] > "2027-03-12" for e in manifest["entries"]))
            name = f"official-{country}-{year}.json"
            (ROOT / name).write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
            outputs.append({"file": name, "sha256": hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), "entries": len(manifest["entries"]), "types": dict(Counter(e["providerType"] for e in manifest["entries"])), "publicCoverage": True, "schoolCoverage": False})
    (ROOT / "ru-decree-transcriptions.json").write_text(json.dumps({"method": "Visual inspection of the official signed one-page PDF images; no OCR inference.", "years": RU_DECREES}, ensure_ascii=False, indent=2) + "\n")
    report = {"status": "passed", "assertions": len(CHECKS), "outputs": outputs, "checks": CHECKS}
    (ROOT / "official-manifest-verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({key: report[key] for key in ("status", "assertions", "outputs")}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
