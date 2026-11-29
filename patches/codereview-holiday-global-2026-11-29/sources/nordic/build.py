#!/usr/bin/env python3
"""Refs #860. Finite DK/NO dates from captured statutes and municipal calendars.

Offline, standard-library only. The seven Easter offsets are prescribed by law;
the two Easter anchors are corroborated by the central banks' dated calendars.
No later public calendar year is inferred. School boundaries are inclusive.

Default mode requires the captured original bytes. The explicit
--without-captures mode only reproduces reviewed normalized facts; it does not
verify any source body. No HTML/PDF captures are distributed with this package.
"""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def build(*, without_captures=False, captures_root=ROOT):
    sources = json.loads((ROOT / "source-manifest.json").read_text())
    assert len(sources) == 8
    for source in sources:
        assert "error" not in source, source
        if not without_captures:
            payload = (captures_root / source["rawFile"]).read_bytes()
            assert len(payload) == source["bytes"], source["id"]
            assert hashlib.sha256(payload).hexdigest() == source["sha256"], source["id"]
    countries = {}
    region_names = {
        "DK": {"DK-VEJLE": {"en": "Vejle municipality schools", "da": "Vejle Kommunes skoler", "de": "Schulen der Kommune Vejle"}},
        "NO": {
            "NO-OSLO-GR": {"en": "Oslo public primary and lower-secondary schools", "nb": "Oslo offentlige grunnskoler", "de": "Öffentliche Grund- und Sekundarstufe-I-Schulen in Oslo"},
            "NO-OSLO-VGS": {"en": "Oslo public upper-secondary schools", "nb": "Oslo offentlige videregående skoler", "de": "Öffentliche Schulen der Sekundarstufe II in Oslo"},
        },
    }
    for country in ["DK", "NO"]:
        regions = list(region_names[country])
        countries[country] = {
            "displayName": "Denmark" if country == "DK" else "Norway",
            "sourceLabel": "Retsinformation / Danmarks Nationalbank / Vejle Kommune" if country == "DK" else "Lovdata / Arbeidstilsynet / Norges Bank / Oslo kommune",
            "regions": regions, "regionNames": region_names[country], "allowAllRegions": False,
            "publicYears": [2026, 2027], "schoolYears": [2026, 2027, 2028],
            # A school district is not evidence of a complete local public
            # calendar. Its positive national dates confer no regional deletion.
            "publicCoverage": {"": [2026, 2027]}, "schoolCoverage": {},
            "coverageStatus": "complete-national", "nationalOnly": False,
            "sources": [source for source in sources if source["id"].startswith(country.lower() + "-")],
            "entries": [], "workingDays": [],
        }
    def add(country, start, end, english, local, *, kind="public-holiday", provider="Public", scopes=(), comment="", ids=(), extra=None):
        row = {"country": country, "von": start, "bis": end, "name": english, "art": kind,
            "providerType": provider, "temporalScope": "FullDay", "nationwide": not scopes,
            "regions": list(scopes), "comment": comment,
            "names": {"EN": english, "DA" if country == "DK" else "NB": local}, "sourceIds": list(ids)}
        if extra: row.update(extra)
        assert dt.date.fromisoformat(start) <= dt.date.fromisoformat(end)
        countries[country]["entries"].append(row)

    holidays = [(-3, "Maundy Thursday", "Skærtorsdag", "Skjærtorsdag"),
        (-2, "Good Friday", "Langfredag", "Langfredag"), (0, "Easter Sunday", "Påskedag", "Første påskedag"),
        (1, "Easter Monday", "Anden påskedag", "Andre påskedag"),
        (39, "Ascension Day", "Kristi himmelfartsdag", "Kristi himmelfartsdag"),
        (49, "Whit Sunday", "Pinsedag", "Første pinsedag"), (50, "Whit Monday", "Anden pinsedag", "Andre pinsedag")]
    for year, easter in [(2026, dt.date(2026, 4, 5)), (2027, dt.date(2027, 3, 28))]:
        for country in ["DK", "NO"]:
            source_ids = [country.lower() + "-law", country.lower() + "-bank"]
            note = "National statutory date; no automatic substitute Monday for weekend holidays."
            for month, day, en, da, nb in [(1, 1, "New Year’s Day", "Nytårsdag", "Nyttårsdag"),
                    (12, 25, "Christmas Day", "Juledag", "Første juledag"),
                    (12, 26, "Second day of Christmas", "Anden juledag", "Andre juledag")]:
                date = dt.date(year, month, day).isoformat()
                add(country, date, date, en, da if country == "DK" else nb, comment=note, ids=source_ids)
            for offset, en, da, nb in holidays:
                date = (easter + dt.timedelta(days=offset)).isoformat()
                add(country, date, date, en, da if country == "DK" else nb, comment=note, ids=source_ids)
        for day, en, nb in [(1, "Labour Day", "Arbeidernes dag"), (17, "Constitution Day", "Grunnlovsdagen")]:
            date = f"{year}-05-{day:02d}"
            add("NO", date, date, en, nb, comment="National statutory date under the Act on 1 and 17 May; no automatic substitute Monday.", ids=["no-may-law", "no-bank"])
        for date, en, da in [((easter + dt.timedelta(days=40)).isoformat(), "Bank closing day after Ascension", "Banklukkedag efter Kristi himmelfartsdag"),
                (f"{year}-06-05", "Constitution Day — bank closing day", "Grundlovsdag — banklukkedag"),
                (f"{year}-12-24", "Christmas Eve — bank closing day", "Juleaftensdag — banklukkedag"),
                (f"{year}-12-31", "New Year’s Eve — bank closing day", "Nytårsaftensdag — banklukkedag")]:
            add("DK", date, date, en, da, provider="Bank", comment="Danmarks Nationalbank closing day; not a general statutory public holiday. Employment agreements may differ.", ids=["dk-bank"])
        add("NO", f"{year}-12-24", f"{year}-12-24", "Christmas Eve — bank closing day", "Julaften — bankstengt",
            provider="Bank", comment="Norges Bank settlement closing day; not a general full-day statutory public holiday.", ids=["no-bank"])

    dk_periods = [
        ("2026-06-27", "2026-08-10", "Summer holidays", "Sommerferie"),
        ("2026-10-10", "2026-10-18", "Autumn holidays", "Efterårsferie"),
        ("2026-12-19", "2027-01-03", "Christmas holidays", "Juleferie"),
        ("2027-02-13", "2027-02-21", "Winter holidays", "Vinterferie"),
        ("2027-03-20", "2027-03-29", "Easter holidays", "Påskeferie"),
        ("2027-05-06", "2027-05-09", "Ascension break", "Kristi himmelfartsferie"),
        ("2027-05-15", "2027-05-17", "Whitsun holidays", "Pinseferie"),
        ("2027-06-26", "2027-08-09", "Summer holidays", "Sommerferie"),
        ("2027-10-16", "2027-10-24", "Autumn holidays", "Efterårsferie"),
        ("2027-12-18", "2028-01-02", "Christmas holidays", "Juleferie"),
        ("2028-02-12", "2028-02-20", "Winter holidays", "Vinterferie"),
        ("2028-04-08", "2028-04-17", "Easter holidays", "Påskeferie"),
        ("2028-05-25", "2028-05-28", "Ascension break", "Kristi himmelfartsferie"),
        ("2028-06-03", "2028-06-05", "Whitsun holidays", "Pinseferie"),
    ]
    for start, end, en, da in dk_periods:
        add("DK", start, end, en, da, kind="school-holiday", provider="School", scopes=["DK-VEJLE"],
            comment="Vejle municipal school calendar; both published boundary dates are included. Other municipalities and individual schools may differ.", ids=["dk-vejle-school"])
    no_periods = [
        ("2026-09-28", "2026-10-02", "Autumn holidays", "Høstferie"),
        ("2026-12-21", "2027-01-01", "Christmas holidays", "Juleferie"),
        ("2027-02-22", "2027-02-26", "Winter holidays", "Vinterferie"),
        ("2027-03-22", "2027-03-30", "Easter holidays", "Påskeferie"),
        ("2027-05-06", "2027-05-07", "Ascension and school closing day", "Kristi himmelfartsdag og fridag"),
        ("2027-05-17", "2027-05-17", "Constitution Day / Whit Monday — school closing day", "Grunnlovsdag / andre pinsedag — fridag"),
        ("2027-10-04", "2027-10-08", "Autumn holidays", "Høstferie"),
        ("2027-12-20", "2028-01-03", "Christmas holidays", "Juleferie"),
        ("2028-02-21", "2028-02-25", "Winter holidays", "Vinterferie"),
        ("2028-04-10", "2028-04-18", "Easter holidays", "Påskeferie"),
        ("2028-05-01", "2028-05-01", "Labour Day — school closing day", "Offentlig høytidsdag — fridag"),
        ("2028-05-17", "2028-05-17", "Constitution Day — school closing day", "Grunnlovsdag — fridag"),
        ("2028-05-25", "2028-05-26", "Ascension and school closing day", "Kristi himmelfartsdag og inneklemt fridag"),
        ("2028-06-05", "2028-06-05", "Whit Monday — school closing day", "Andre pinsedag — fridag"),
    ]
    no_scopes = list(region_names["NO"])
    for start, end, en, nb in no_periods:
        add("NO", start, end, en, nb, kind="school-holiday", provider="School", scopes=no_scopes,
            comment="Oslo public school calendar; both published boundary dates are included. Does not apply to AKS after-school care.", ids=["no-oslo-school"])
    for last, first in [("2027-06-18", "2027-08-16"), ("2028-06-22", "2028-08-21")]:
        start = (dt.date.fromisoformat(last) + dt.timedelta(days=1)).isoformat()
        end = (dt.date.fromisoformat(first) - dt.timedelta(days=1)).isoformat()
        add("NO", start, end, "Summer holidays", "Sommerferie", kind="school-holiday", provider="School", scopes=no_scopes,
            comment=f"Oslo public schools only: interval after the officially published last school day {last}, ending before school resumes on {first}. AKS after-school care has a different calendar.", ids=["no-oslo-school"],
            extra={"derivation": {"lastSchoolDay": last, "firstSchoolDay": first, "boundaries": "exclusive school-day endpoints"}})
    add("NO", "2027-09-13", "2027-09-13", "Election day — compulsory schools closed", "Valgdag — grunnskoler stengt",
        kind="school-holiday", provider="School", scopes=["NO-OSLO-GR"],
        comment="Oslo public primary/lower-secondary schools are closed. Upper-secondary schools have normal lessons and choose another day individually.", ids=["no-oslo-school"])
    for date, provider, en, nb in [("2026-08-17", "BackToSchool", "School resumes", "Skolestart"),
            ("2027-06-18", "EndOfLessons", "Last school day", "Siste skoledag"),
            ("2027-08-16", "BackToSchool", "School resumes", "Skolestart"),
            ("2028-06-22", "EndOfLessons", "Last school day", "Siste skoledag"),
            ("2028-08-21", "BackToSchool", "School resumes", "Skolestart")]:
        add("NO", date, date, en, nb, kind="school-holiday", provider=provider, scopes=no_scopes,
            comment="School-calendar marker, not a school vacation day. Oslo public schools only.", ids=["no-oslo-school"])
    countries["DK"]["sourceNoticeMaps"] = {
        "en": "Denmark only; Greenland and the Faroe Islands are outside this calendar. Great Prayer Day has not been a statutory holiday since 2024. Constitution Day, Christmas Eve and other bank closing days are information only. School periods are verified only for Vejle municipality.",
        "de": "Kalender für Dänemark; Grönland und die Färöer sind nicht enthalten. Der Große Bettag ist seit 2024 kein gesetzlicher Feiertag. Verfassungstag, Heiligabend und weitere Bankschließtage werden nur als Hinweise angezeigt. Geprüfte Schulferien gelten nur für die Kommune Vejle.",
        "da": "Kalenderen gælder Danmark, ikke Grønland eller Færøerne. Store bededag er ikke helligdag fra 2024. Grundlovsdag, juleaftensdag og andre banklukkedage er kun oplysninger. Skoleferier er kun kontrolleret for Vejle Kommune."
    }
    countries["NO"]["sourceNoticeMaps"] = {
        "en": "National statutory dates; weekend dates are not automatically moved to Monday. In 2027 Constitution Day and Whit Monday coincide on 17 May. School periods apply only to the selected Oslo public-school level; AKS after-school care is excluded.",
        "de": "Landesweite gesetzliche Termine; Wochenendfeiertage werden nicht automatisch auf Montag verschoben. 2027 fallen Verfassungstag und Pfingstmontag beide auf den 17. Mai. Schulferien gelten nur für die gewählte öffentliche Schulstufe in Oslo; die Nachmittagsbetreuung AKS ist nicht enthalten.",
        "nb": "Nasjonale lovbestemte datoer; helgedager flyttes ikke automatisk til mandag. I 2027 faller grunnlovsdagen og andre pinsedag på 17. mai. Skoleferier gjelder bare valgt offentlig skolenivå i Oslo; AKS er ikke omfattet."
    }
    countries["NO"]["scopeNoticeMaps"] = {"NO-OSLO-VGS": {"en": "13 September 2027 is a normal school day in upper-secondary schools. Each school chooses a different closing day; that date must be imported locally.",
        "nb": "13. september 2027 er ordinær skoledag i videregående. Den enkelte skolen velger en annen fridag som må importeres lokalt.",
        "de": "Der 13. September 2027 ist in der Sekundarstufe II ein normaler Schultag. Den zusätzlichen freien Tag bestimmt jede Schule selbst; er muss aus ihrem Kalender importiert werden."}}
    for profile in countries.values():
        profile["entries"].sort(key=lambda row: (row["von"], row["name"], row["providerType"]))
        profile["limitations"] = ["Only named statutory dates are listed; ordinary weekly Sundays remain part of the user's working schedule.",
            "Published local school periods do not certify a complete national or calendar-year school calendar.",
            "No unannounced replacement holidays or unpublished vacation endpoints are inferred."]
    return {"schemaVersion": 2, "reviewedOn": "2026-11-29", "countries": countries}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--without-captures", action="store_true", help="Only rebuild normalized facts; do not verify source bytes")
    parser.add_argument("--captures-root", type=Path, default=ROOT, help="Local directory containing raw/ (not distributed)")
    parser.add_argument("--check", action="store_true", help="Compare deterministic bytes without writing the catalog")
    parser.add_argument("--output", type=Path, default=ROOT / "catalog-shard.json")
    args = parser.parse_args()
    try:
        catalog = build(without_captures=args.without_captures, captures_root=args.captures_root.resolve())
    except (OSError, AssertionError) as error:
        parser.exit(1, f"Source capture verification failed: {error}. Supply original files with --captures-root, or explicitly choose --without-captures for facts only.\n")
    payload = (json.dumps(catalog, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if args.check:
        if args.output.read_bytes() != payload:
            parser.exit(1, "Deterministic catalog comparison failed\n")
        print("Deterministic catalog bytes match")
    else:
        args.output.write_bytes(payload)
    print("source-byte verification not run (--without-captures)" if args.without_captures else "source-byte verification passed (all 8 captured originals)")
    print(json.dumps({code: len(value["entries"]) for code, value in catalog["countries"].items()}))
