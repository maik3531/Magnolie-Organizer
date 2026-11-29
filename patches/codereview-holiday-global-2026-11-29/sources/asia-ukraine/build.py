#!/usr/bin/env python3
"""Build the IN/CN/JP/UA catalog offline using only Python's standard library.

HTML/CSV dates are parsed from captured official responses. Scanned PDF tables
use visually reviewed, source-hash-pinned transcriptions (reviewed-pdfs.json).
No holiday web service, lunar approximation or unpublished annual extrapolation
is used. Updating source bytes requires a new human PDF/content review.
"""
from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
import hashlib
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
REVIEWED_ON = "2026-11-29"
YEARS = (2026, 2027)


def serialize(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def read_json(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


class PlainHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        if tag in ("p", "div", "tr", "br", "li", "h1", "h2", "h3", "h4"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip -= 1
        if tag in ("p", "div", "tr", "li"):
            self.parts.append("\n")

    def handle_data(self, value):
        if not self.skip:
            self.parts.append(value)


def plaintext(value):
    parser = PlainHTML()
    parser.feed(value)
    return "".join(parser.parts)


def normalized(value):
    return re.sub(r"\s+", " ", value).strip()


def load_sources():
    sources = read_json("sources.json")
    seen = set()
    for source in sources:
        assert "error" not in source, source
        assert source["id"] not in seen, source["id"]
        seen.add(source["id"])
        payload = (ROOT / source["rawFile"]).read_bytes()
        assert hashlib.sha256(payload).hexdigest() == source["sha256"], source["rawFile"]
        assert len(payload) == source["bytes"]
    return {source["id"]: source for source in sources}


SOURCES = load_sources()


def source_text(source_id):
    return plaintext((ROOT / SOURCES[source_id]["rawFile"]).read_text(encoding="utf-8"))


def pdf_records(section):
    records = read_json("reviewed-pdfs.json")[section]
    for record in records:
        assert SOURCES[record["sourceId"]]["sha256"] == record["sourceSha256"]
        assert record["reviewMethod"] == "visual-table-review"
    return records


def entry(country, start, name, names, source_ids, *, end=None, regions=(),
          provider="Public", comment="", comments=None, **metadata):
    return {
        "country": country, "von": start, "bis": end or start,
        "name": name, "names": {"EN": name, **names},
        "art": "public-holiday", "providerType": provider,
        "temporalScope": "FullDay", "comment": comment,
        "comments": {"EN": comment, **(comments or {})},
        "nationwide": not bool(regions), "regions": list(regions),
        "sourceIds": source_ids, **metadata,
    }


def profile(entries, *, regions=(), coverage=None, **metadata):
    entries.sort(key=lambda row: (row["von"], row["bis"], row["name"]))
    used = set(metadata.pop("extraSourceIds", []))
    for row in entries:
        used.update(row["sourceIds"])
    return {
        "regions": list(regions), "regionNames": {},
        "publicYears": sorted({int(row["von"][:4]) for row in entries}),
        "schoolYears": [], "publicCoverage": coverage or {},
        "schoolCoverage": {}, "allowAllRegions": False,
        "sources": [SOURCES[source_id] for source_id in sorted(used)],
        "entries": entries, **metadata,
    }


JP_NAMES = {
    "元日": "New Year's Day", "成人の日": "Coming of Age Day",
    "建国記念の日": "National Foundation Day", "天皇誕生日": "Emperor's Birthday",
    "春分の日": "Vernal Equinox Day", "昭和の日": "Showa Day",
    "憲法記念日": "Constitution Memorial Day", "みどりの日": "Greenery Day",
    "こどもの日": "Children's Day", "海の日": "Marine Day", "山の日": "Mountain Day",
    "敬老の日": "Respect for the Aged Day", "秋分の日": "Autumnal Equinox Day",
    "スポーツの日": "Sports Day", "文化の日": "Culture Day",
    "勤労感謝の日": "Labour Thanksgiving Day",
}


def japan():
    raw = (ROOT / SOURCES["jp-cabinet-csv"]["rawFile"]).read_bytes().decode("cp932")
    html_text = source_text("jp-cabinet-html")
    assert "2028" in html_text and re.search(r"2027年[）)]{2}の[2２]月", normalized(html_text))
    extra = {"2026-05-06": "substitute", "2026-09-22": "citizens-holiday", "2027-03-22": "substitute"}
    result = []
    for raw_date, japanese in list(csv.reader(io.StringIO(raw)))[1:]:
        year, month, day = map(int, raw_date.split("/"))
        if year not in YEARS:
            continue
        actual_date = date(year, month, day).isoformat()
        role = extra.get(actual_date, "national-holiday")
        if japanese == "休日":
            assert actual_date in extra
            name = "Citizens' Holiday" if role == "citizens-holiday" else "Substitute Holiday"
            local_name = "国民の休日" if role == "citizens-holiday" else "振替休日"
            basis = "Article 3(3)" if role == "citizens-holiday" else "Article 3(2)"
            note = f"Cabinet Office published holiday under {basis} of the National Holidays Act."
        else:
            name, local_name = JP_NAMES[japanese], japanese
            note = "Official Cabinet Office annual national holiday list."
        result.append(entry("JP", actual_date, name, {"JA": local_name},
                            ["jp-cabinet-csv", "jp-cabinet-html"], comment=note,
                            comments={"JA": "内閣府公表の国民の祝日・休日。"},
                            holidayRole=role, originalSourceName=japanese,
                            sourceScheduleYear=year))
    assert {year: sum(row["von"].startswith(str(year)) for row in result) for year in YEARS} == {2026: 18, 2027: 17}
    return profile(result, coverage={"": list(YEARS)}, extraSourceIds=["jp-license-html"],
                   coverageStatus="complete-national", scopeNameMaps={"en": "Japan: Cabinet Office national holidays", "ja": "日本：内閣府の国民の祝日・休日"},
                   limitations=["Only the Cabinet Office's published 2026 and 2027 dates are loaded. Its page schedules 2028 publication for February 2027.",
                                "School holidays are not nationally uniform and are not supplied by the national holiday list."])


CN_NAMES = {
    "元旦": "New Year holiday period", "春节": "Spring Festival holiday period",
    "清明节": "Qingming holiday period", "劳动节": "Labour Day holiday period",
    "端午节": "Dragon Boat Festival holiday period", "中秋节": "Mid-Autumn Festival holiday period",
    "国庆节": "National Day holiday period",
}


def china():
    result, work, manifests = [], [], []
    for year in YEARS:
        source_id = f"cn-{year}-html"
        text = source_text(source_id)
        beginning = text.index("一、元旦：")
        ending = text.index("鼓励", beginning)
        paragraphs = re.findall(r"^\s*[一二三四五六七]、([^：\n]+)：(.*?)(?=^\s*[一二三四五六七]、|\Z)", text[beginning:ending], re.S | re.M)
        assert len(paragraphs) == 7
        annual_work = []
        total_days = 0
        for chinese, paragraph in paragraphs:
            paragraph = normalized(paragraph)
            period, *tail = paragraph.split("。")
            period = re.sub(r"（[^）]*）", "", period)
            match = re.search(r"(\d+)月(\d+)日至(?:(\d+)月)?(\d+)日", period)
            if match:
                month, first, last_month, last = match.groups()
                start, end = date(year, int(month), int(first)), date(year, int(last_month or month), int(last))
            else:
                month, day = map(int, re.search(r"(\d+)月(\d+)日", period).groups())
                start = end = date(year, month, day)
            number_of_days = int(re.search(r"共(\d+)天", period)[1])
            assert (end - start).days + 1 == number_of_days
            total_days += number_of_days
            for sentence in tail:
                if "上班" in sentence:
                    annual_work.extend(date(year, int(m), int(d)).isoformat() for m, d in re.findall(r"(\d+)月(\d+)日", sentence))
            metadata = {"holidayRole": "official-adjusted-holiday-period", "sourceScheduleYear": year}
            sources = [source_id]
            if chinese == "春节":
                # 2026 source identifies 23 February as lunar day 7;
                # 2027 identifies 13 February as lunar day 8. These are dates
                # in the published plan, not an approximated lunar algorithm.
                assert ("正月初七" if year == 2026 else "正月初八") in paragraph
                festival = end - timedelta(days=6 if year == 2026 else 7)
                metadata["festivalDate"] = festival.isoformat()
                if year == 2026:
                    assert "2月17日（正月初一）" in source_text("cn-newyear2026-html")
                    sources.append("cn-newyear2026-html")
            note = ("State Council published mainland holiday/rest period including adjusted rest days and intervening weekends. "
                    "Additional working weekends are stored separately; this period is not a list of statutory premium-pay days.")
            result.append(entry("CN", start.isoformat(), CN_NAMES[chinese], {"ZH": chinese + "假期"}, sources,
                                end=end.isoformat(), comment=note,
                                comments={"ZH": "国务院公布的放假调休日期，含调休及周末；补班日期另列，不作为节假日。"}, **metadata))
        assert total_days == {2026: 33, 2027: 29}[year]
        assert len(annual_work) == {2026: 6, 2027: 5}[year]
        work.extend(annual_work)
        manifests.append({"year": year, "workingDays": sorted(annual_work), "sourceIds": [source_id],
                          "publishedHolidayPeriods": 7, "publishedRestDays": total_days})
    return profile(result, coverage={"": list(YEARS)}, workingDays=sorted(work), workingDaySources=manifests,
                   coverageStatus="complete-national-schedule", scopeNameMaps={"en": "Mainland China: State Council general holiday schedule", "zh": "中国大陆：国务院统一放假调休安排"},
                   limitations=["Mainland State Council general holiday/rest schedule only; excludes Hong Kong, Macao, Taiwan, ethnic-autonomous local additions and person-specific partial-day entitlements.",
                                "Working-day overrides are positive workdays, never holidays. Statutory premium-pay dates differ from adjusted rest-day periods.",
                                "No national school-holiday schedule is asserted. No unpublished 2028 plan is generated."])


IN_MOON_NAMES = {"Id-ul-Fitr", "Id-ul-Zuha (Bakrid)", "Muharram", "Milad-un-Nabi (Birthday of Prophet Mohammad)"}


def india():
    region = "IN-CG-DL"
    result = []
    confirmations = {"Id-ul-Fitr": "in-eid-confirmation2026-html", "Muharram": "in-muharram-confirmation2026-html",
                     "Milad-un-Nabi (Birthday of Prophet Mohammad)": "in-milad-confirmation2026-html"}
    for document in pdf_records("indiaAnnual"):
        year = document["year"]
        assert len(document["rows"]) == 17
        for row in document["rows"]:
            actual_date, name = row["date"], row["name"]
            sources = [document["sourceId"]]
            provider, role = "Public", "gazetted-central-delhi"
            note = "Central Government administrative offices in Delhi/New Delhi only; not state/UT offices, banks or general private-sector leave."
            original = actual_date
            if year == 2026 and name == "Id-ul-Zuha (Bakrid)":
                actual_date = "2026-05-28"
                sources += ["in-bakrid-amendment2026-pdf", "in-bakrid-amendment2026-html"]
                assert "28" in source_text("in-bakrid-amendment2026-html")
                note += " Official DoPT amendment of 22 May moves the holiday from 27 to 28 May 2026."
                role = "amended-gazetted-central-delhi"
            elif year == 2026 and name in confirmations:
                sources.append(confirmations[name])
            provisional = year == 2027 and name in IN_MOON_NAMES
            if provisional:
                provider, role = "Observance", "provisional-moon-date"
                note += " Published date remains subject to an official moon-sighting amendment under paragraph 5.1. Informational until confirmed; not applied as a free workday."
            note += " No substitute day is created when holidays coincide or fall on a weekly rest day (paragraph 3.2)."
            result.append(entry("IN", actual_date, name, {}, sources, regions=[region], provider=provider,
                                comment=note, calendarScope=region, sourceScheduleYear=year,
                                holidayRole=role, dateStatus="provisional" if provisional else "published-and-reviewed",
                                originalDate=original))
    for amendment in pdf_records("indiaAdditional"):
        result.append(entry("IN", amendment["date"], amendment["name"], {}, [amendment["sourceId"]],
                            regions=[region], comment=amendment["comment"], calendarScope=region,
                            sourceScheduleYear=2026, holidayRole="additional-central-office-closure"))
    return profile(result, regions=[region], coverage={region: [2026]},
                   regionNames={region: {"en": "Central Government administrative offices - Delhi/New Delhi", "de": "Zentralbehörden - Delhi/Neu-Delhi", "hi": "केंद्र सरकार के प्रशासनिक कार्यालय - दिल्ली/नई दिल्ली"}},
                   coverageStatus="scoped-partial", scopeNameMaps={"en": "India: Central Government administrative offices in Delhi/New Delhi", "hi": "भारत: दिल्ली/नई दिल्ली में केंद्र सरकार के प्रशासनिक कार्यालय"},
                   statusNoticeMaps={"en": "Select Central Government administrative offices in Delhi/New Delhi explicitly. The 2026 list includes reviewed amendments. Four 2027 moon-dependent dates are informational pending confirmation; 2027 is not complete for work projections.", "hi": "दिल्ली/नई दिल्ली के केंद्रीय प्रशासनिक कार्यालयों का क्षेत्र स्पष्ट रूप से चुनें। 2026 के संशोधन शामिल हैं। 2027 की चंद्र-दर्शन पर निर्भर चार तिथियाँ पुष्टि तक केवल जानकारी के लिए हैं।"},
                   limitations=["Explicit employment/location scope required. No claim to all Indian states, union territories, banks, schools or private employment.",
                                "Annexure II restricted holidays are choices for individuals, not common office closures, and are excluded.",
                                "2026 includes Ambedkar birthday (14 April), Bakrid moved to 28 May and the BRICS office closure (11 September).",
                                "2027 has 13 confirmed published Public entries and 4 provisional Observance entries; future official amendments must be reviewed.",
                                "No automatic substitute holiday is generated for weekends or overlapping holidays. No 2028 extrapolation or school coverage."])


UA_EN = {
    "Новий рік": "New Year's Day", "Міжнародний жіночий день": "International Women's Day",
    "День праці": "Labour Day",
    "День пам’яті та перемоги над нацизмом у Другій світовій війні 1939-1945 років": "Day of Remembrance and Victory over Nazism in the Second World War 1939-1945",
    "День Конституції України": "Constitution Day of Ukraine", "День Української Державності": "Ukrainian Statehood Day",
    "День незалежності України": "Independence Day of Ukraine", "День захисників і захисниць України": "Defenders Day of Ukraine",
    "Різдво Христове": "Christmas Day",
}


def ukraine():
    law = source_text("ua-labourcode-html")
    article = law[law.index("Стаття 73."):law.index("Стаття 74.")]
    assert "не застосовуються норми статті 73" in article
    labour_law = source_text("ua-law2136-html")
    assert "статей 71, 73, 78" in labour_law
    status = normalized(source_text("ua-status-html"))
    assert "31 жовтня 2026 року строком на 90 діб" in status
    assert date(2026, 10, 31) + timedelta(days=90) == date(2027, 1, 29)
    assert "29 січня 2027" in normalized(source_text("ua-approval-html"))
    months = {"січня": 1, "березня": 3, "травня": 5, "червня": 6, "липня": 7, "серпня": 8, "жовтня": 10, "грудня": 12}
    fixed = []
    for day, month, name in re.findall(r"(?m)^\s*(\d+) (січня|березня|травня|червня|липня|серпня|жовтня|грудня)\s*-\s*([^\n]+)", article):
        name = name.strip().rstrip(".")
        item = (months[month], int(day), name)
        if item not in fixed:
            fixed.append(item)
    assert len(fixed) == 9, fixed
    notice = ("Informational dates only. Labour Code Article 73 holiday leave and automatic substitute-day rules are suspended during martial law under Law 2136-IX Article 6(6). "
              "The reviewed extension ends at 05:30 local time on 29 January 2027. The legal position after that date must be checked; this calendar does not claim future non-working days.")
    local_notice = ("Лише інформаційні дати. Під час воєнного стану святкові й неробочі дні за статтею 73 КЗпП та автоматичне перенесення вихідних не застосовуються відповідно до частини шостої статті 6 Закону №2136-IX. "
                    "Перевірене продовження діє до 05:30 29 січня 2027 року. Після цієї дати правовий режим потрібно перевірити; календар не визначає майбутні неробочі дні.")
    legal_sources = ["ua-labourcode-html", "ua-law2136-html", "ua-status-html", "ua-approval-html"]
    result = []
    for year in YEARS:
        for month, day, local_name in fixed:
            result.append(entry("UA", date(year, month, day).isoformat(), UA_EN[local_name], {"UK": local_name}, legal_sources,
                                provider="Observance", comment=notice, comments={"UK": local_notice}, holidayRole="article-73-informational"))
    easter_documents = pdf_records("ukraineEaster")
    assert len(easter_documents) == 1
    document = easter_documents[0]
    for year, easter_date in document["dates"].items():
        if int(year) not in YEARS:
            continue
        easter = date.fromisoformat(easter_date)
        assert easter.weekday() == 6
        for actual_date, name, local_name, derivation in (
            (easter, "Orthodox Easter", "Пасха (Великдень)", "official-published-date"),
            (easter + timedelta(days=49), "Trinity Sunday", "Трійця", "published-easter-plus-seven-weeks"),
        ):
            sources = legal_sources + [document["sourceId"]]
            if derivation != "official-published-date":
                sources += ["ua-trinity-rule-html"]
                assert "п’ятдесятий день після Пасхи" in source_text("ua-trinity-rule-html")
            result.append(entry("UA", actual_date.isoformat(), name, {"UK": local_name}, sources,
                                provider="Observance", comment=notice, comments={"UK": local_notice},
                                holidayRole="article-73-informational", dateDerivation=derivation))
    return profile(result, coverage={}, coverageStatus="informational", statusValidUntil="2027-01-29",
                   statusValidUntilLocalTime="05:30", statusTimeZone="Europe/Kyiv",
                   statusNoticeMaps={"en": notice, "uk": local_notice},
                   scopeNameMaps={"en": "Ukraine: informational Article 73 dates", "uk": "Україна: інформаційні дати за статтею 73"},
                   limitations=["All rows are Observance; none changes workday projections or grants public-holiday coverage.",
                                "No claim that martial law lasts throughout 2027. Later work-free status is unverified.",
                                "Dates use the current Article 73: 8 May, 15 July, 1 October and 25 December; obsolete 9 May, 28 July, 14 October and 7 January variants are excluded.",
                                "Easter is transcribed from an official municipal 2026-2029 programme; Trinity is derived as seven weeks later and corroborated against the official 2026 calendar.",
                                "Schools decide local periods; national full-year school coverage is not supplied."])


def build():
    return {"schemaVersion": 2, "reviewedOn": REVIEWED_ON,
            "countries": {"CN": china(), "IN": india(), "JP": japan(), "UA": ukraine()}}


def main():
    payload = serialize(build())
    target = ROOT / "catalog-shard.json"
    if "--check" in sys.argv:
        assert target.read_text(encoding="utf-8") == payload, "catalog-shard.json differs; run build.py"
        print("PASS: catalog-shard.json reproduces exactly from captured sources and reviewed PDF transcriptions")
    else:
        target.write_text(payload, encoding="utf-8")
        print(f"Wrote {target.name}")


if __name__ == "__main__":
    main()
