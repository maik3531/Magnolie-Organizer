#!/usr/bin/env python3
"""Build the research registry from saved, read-only source observations."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path


LANGUAGE_CONTEXTS = {
    "de": ("Deutsch", "DE AT CH LI LU BE IT"),
    "en": ("English", "GB US IE CA AU NZ ZA IN SG MT"),
    "fr": ("Français", "FR BE CH LU MC CA GF GP MQ RE YT BL MF PM PF NC WF DZ MA TN SN CI CM CD CG GA MG HT"),
    "es": ("Español", "ES MX AR BO CL CO CR CU DO EC SV GQ GT HN NI PA PY PE PR UY VE"),
    "it": ("Italiano", "IT CH SM VA"),
    "nl": ("Nederlands", "NL BE SR AW CW SX BQ"),
    "pt": ("Português", "PT BR AO CV GW MZ ST TL GQ MO"),
    "ru": ("Русский", "RU BY KZ KG"),
    "cs": ("Čeština", "CZ"),
    "pl": ("Polski", "PL"),
    "hsb": ("Hornjoserbsce", "DE"),
    "da": ("Dansk", "DK FO GL"),
    "nb": ("Norsk bokmål", "NO SJ"),
    "hi": ("हिन्दी", "IN"),
    "zh_CN": ("简体中文", "CN SG HK MO TW"),
    "ja": ("日本語", "JP"),
    "ar": ("العربية", "AE BH DZ DJ EG IQ JO KM KW LB LY MA MR OM PS QA SA SD SO SY TN YE"),
    "uk": ("Українська", "UA"),
    "be": ("Беларуская", "BY"),
    "tr": ("Türkçe", "TR CY"),
}

SOURCES = {
    "product_main": "https://github.com/maik3531/Magnolie-Organizer/tree/7c8267bd0ed2a3722dc13042b6ec7310baf432ae",
    "issue860": "https://github.com/maik3531/Magnolie-Organizer/issues/860",
    "codex_takeover": "https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7253602098",
    "existing_patch_integration": "https://github.com/maik3531/Magnolie-Organizer/commit/4c93c2fd9d12807fe896c8e3657570bf19dfece7",
    "separate_expansion": "https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7253658252",
    "openholidays_countries": "https://openholidaysapi.org/Countries",
    "openholidays_documentation": "https://www.openholidaysapi.org/en/",
    "openholidays_sources": "https://www.openholidaysapi.org/en/sources-europe/",
    "openholidays_license": "https://www.openholidaysapi.org/en/faq/",
    "nager_v4_countries": "https://nagerholidays.com/api/v4/Countries/Available",
    "nager_v4_schema": "https://nagerholidays.com/openapi/community-v4.json",
    "nager_v4_version": "https://nagerholidays.com/api/v4/Versions",
    "nager_website_catalog": "https://nagerholidays.com/country/coverage",
    "nager_readme": "https://github.com/nager/Nager.Date/blob/main/README.md",
    "nager_terms": "https://nagerholidays.com/legal/termsofservice",
    "uk_official_bank_holidays": "https://www.gov.uk/bank-holidays.json",
    "uk_official_bank_holiday_page": "https://www.gov.uk/bank-holidays",
    "uk_school_authority": "https://www.gov.uk/school-term-holiday-dates",
    "us_official_federal_holidays": "https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/",
    "russia_labour_inspectorate": "https://git24.rostrud.gov.ru/upload/iblock/153/pamyatki-dlya-rabotnika-_1_.pdf",
    "turkey_school_authority": "https://meb.gov.tr/2026-2027-egitim-ogretim-yili-takvimi-aciklandi/haber/41057/tr",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path(__file__).parent)
    args = parser.parse_args()
    root = args.directory.resolve()
    load = lambda name: json.loads((root / name).read_text(encoding="utf-8"))
    product = load("product-selection.json")
    current = {r["code"] for r in product["sources"][0]["countries"]}
    territories = product["french_territory_selection"]
    oh = load("openholidays36-availability.json")
    oh_by_code = {r["code"]: r for r in oh["data"]}
    nager_catalog = load("nager-country-catalog.json")
    nager_live = load("live-nager.json")
    nager_by_code = {}
    for row in nager_live["data"]:
        nager_by_code.setdefault(row["country"], {})[str(row["requested_year"])] = {
            "http_status": row.get("http_status"),
            "row_count": row.get("row_count", 0 if row.get("http_status") == 204 else None),
            "summary": row.get("years", {}).get(str(row["requested_year"])),
            "snapshot": row.get("file"), "snapshot_sha256": row.get("sha256"),
            "observed_at_utc": row["observed_at_utc"],
        }
    candidates = sorted(c for c, r in oh_by_code.items() if c not in current and all(r["years"][str(y)]["public_rows"] > 0 for y in (2026, 2027)))
    proposed_official = ["US", "GB", "RU", "TR"]
    rows = []
    for catalog in nager_catalog["countries"]:
        code = catalog["code"]
        selection = {"available": False, "kind": "not_selectable"}
        if code in current:
            selection = {"available": True, "kind": "country", "country": code}
        elif code in territories:
            selection = {"available": True, "kind": "french_subdivision", "country": "FR", "subdivision": territories[code]}
        notes = []
        if code == "BR":
            notes.append("OpenHolidays lists BR but returns no public or school rows for either 2026 or 2027; do not enable it from that directory entry.")
        if code == "RU":
            notes.append("A raw provider CSV does not make Russia an enabled OpenHolidays country. RU is absent from the live directory. Nager's 13-row responses omit 8 January and contain no explicit transferred working/rest-day model.")
        if code == "TR":
            notes.append("Nager returns 14 rows per year, but no half-day/eve field. Seven 2027 Eid rows carry Tentative Date in the name. A separate official calendar must retain half-days and confirmation state.")
        if code in ("US", "GB"):
            notes.append("Nager's v4 date field does not reproduce all official observed/substitute dates; see official-comparisons.json. State/nation scope and school authority must be selected explicitly.")
        if code == "CN":
            notes.append("Nager returns six single-date rows per year; the schema has no adjusted working days or ordered multi-day closures. This is not a complete Chinese work/school calendar.")
        if code == "UA":
            notes.append("Eleven named dates per year are returned. Actual non-working status and any extraordinary legislation need a separate current official check before work-time projection.")
        if code == "IN":
            notes.append("Absent from both supported-country APIs. National, state and school-specific sources need a separate integration.")
        if code in LANGUAGE_CONTEXTS["ar"][1].split():
            notes.append("An Arabic UI is not a shared national calendar. Islamic date confirmation, local observance and school periods require country-specific official sources.")
        if code in territories:
            notes.append("Already selectable under France; provider and ISO territory codes differ. The parent-country row count is not a territory completeness claim.")
        oh_entry = {"listed_country": code in oh_by_code, "provider_country": code if code in oh_by_code else ("FR" if code in territories else None),
                    "live_years": oh_by_code.get(code, {}).get("years"), "snapshots": oh_by_code.get(code, {}).get("snapshots")}
        if code in current or code in territories:
            planned = "existing_selection"
        elif code in candidates:
            planned = "candidate_existing_openholidays_adapter"
        elif code in proposed_official:
            planned = "candidate_separate_official_manifest"
        else:
            planned = "not_in_current_implementation_scope"
        rows.append({"code": code, "name": catalog["name"], "product": selection,
                     "ui_contexts": [lang for lang, (_, codes) in LANGUAGE_CONTEXTS.items() if code in codes.split()],
                     "openholidays": oh_entry,
                     "nager": {"api_v4_listed": catalog["api_available"], "website_listed": catalog["website_available"],
                               "live_years": nager_by_code.get(code), "school_period_source_verified": False},
                     "expansion_status": planned, "calendar_completeness_confirmed": False, "notes": notes})
    row_by_code = {r["code"]: r for r in rows}
    languages = []
    for lang in product["sources"][0]["ui_language_codes"]:
        name, codes = LANGUAGE_CONTEXTS[lang]
        selected = [c for c in codes.split() if row_by_code[c]["product"]["available"]]
        missing = [c for c in codes.split() if not row_by_code[c]["product"]["available"]]
        languages.append({"code": lang, "name": name, "calendar_context_examples": codes.split(),
                          "currently_selectable_contexts": selected, "missing_product_contexts": missing})
    result = {
        "schema": 1, "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "purpose": "Research registry for a proposed expansion; not runtime capability configuration and not an implementation claim.",
        "product_main_commit": product["product_main_commit"],
        "language_country_independence": True,
        "context_note": "Language rows are explicit candidate examples, not an exhaustive census, nationality inference or automatic country choice. The country inventory includes all 249 directory territories independently of UI language.",
        "counts": {"ui_languages": len(languages), "selectable_countries": len(current), "selected_regions": len(product["sources"][0]["region_codes"]),
                   "french_territory_scopes": len(territories), "openholidays_countries": len(oh_by_code),
                   "nager_api_v4_countries": sum(c["api_available"] for c in nager_catalog["countries"]),
                   "nager_website_countries": sum(c["website_available"] for c in nager_catalog["countries"]),
                   "all_country_territory_rows": len(rows), "nager_live_countries": len(nager_by_code), "nager_live_requests": len(nager_live["data"]),
                   "openholidays_live_requests": 72},
        "sources": SOURCES,
        "provider_contracts": {
            "openholidays": {"public_and_school_endpoints": True, "max_request_years": 3, "empty_response_confirms_completeness": False,
                             "license_source": "openholidays_license"},
            "nager": {"api": "v4", "runtime_version": "2.45.7", "v3_end_of_life": "2027-01-31", "name_language": "English",
                      "school_period_endpoint": False, "half_day_time_field": False, "working_day_override_field": False,
                      "lower_level_school_authority_selection": False, "terms_source": "nager_terms"},
        },
        "languages": languages, "countries": rows,
        "candidate_openholidays_countries": candidates,
        "candidate_official_manifest_countries": proposed_official,
        "proposed_country_count_after_expansion": len(current) + len(candidates) + len(proposed_official),
        "candidate_note": "Enabling a country still requires reviewed scope selection, UI capability text and per-year empty/partial-data handling. Positive data is not completeness. School coverage remains independent.",
        "nager_website_only_codes": [c["code"] for c in nager_catalog["countries"] if c["website_available"] and not c["api_available"]],
        "review_ownership": {"existing_77_file_patch": "Integrated by Codex in main commit 4c93c2fd9d12807fe896c8e3657570bf19dfece7 after this selector snapshot", "new_country_expansion": "separate follow-up announced in 7253658252", "product_code_changed_by_this_audit": False},
    }
    (root / "calendar-country-registry.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (root / "sources.json").write_text(json.dumps(SOURCES, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    lines = ["# Länder- und Sprachlücken: Kalenderinventur", "", "Stand: 29. November 2026. Die Registry beschreibt den erhobenen Ausgangsstand und Erweiterungskandidaten; sie schaltet keine Produktfunktion frei.", "", "## Ergebnis", "",
             "Im geprüften Produkt-main sind 12 Länder mit 69 Regionen/Gruppen auswählbar, unabhängig von 20 UI-Sprachen. Acht französische Überseegebiete erscheinen bereits als FR-Untergebiete. Die nun gewünschte Erweiterung betrifft zusätzlich 23 Länder mit positiven OpenHolidays-Feiertagsantworten 2026/2027 und vier gesondert amtlich zu belegende Länder US, GB, RU und TR: insgesamt 39 Länderauswahlen.", "",
             "Das echte OpenHolidays-Verzeichnis enthält 36 Länder. Das echte Nager-v4-Verzeichnis enthält 204; dessen Website nennt 210. Nur die Website listet zusätzlich UM, AQ, BV, TF, HM und GS. Die Registry führt alle 249 Länder-/Gebietszeilen und speichert diese Aussagen getrennt.", "",
             "72 OpenHolidays-Antworten (36 Länder × zwei Endpunkte, Zeitraum 2026–2027) und 94 Nager-v4-Antworten (47 Länder × zwei Jahre) sind als Rohdateien mit URL, Abrufzeit und SHA-256 gesichert. 72 OpenHolidays-Antworten waren HTTP 200. Bei Nager waren 72 Antworten HTTP 200 und 22 HTTP 204; eine leere Antwort wird nicht zu einer Bestätigung umgedeutet.", "",
             "## Alle 20 Oberflächensprachen", "", "Die Zuordnung nennt bewusst mehrere Kalenderkontexte. Sie ist eine Kandidatenauswahl und keine Behauptung über die Nationalität eines Nutzers oder eine vollständige Aufzählung aller Sprachgemeinschaften. Jede UI-Sprache darf jedes freigeschaltete Kalenderland verwenden.", "",
             "| UI | Bereits auswählbare Beispiele | Noch fehlende Beispiele |", "|---|---|---|"]
    for lang in languages:
        lines.append(f"| {lang['name']} ({lang['code']}) | {', '.join(lang['currently_selectable_contexts']) or '—'} | {', '.join(lang['missing_product_contexts']) or '—'} |")
    lines += ["", "## Bestehender OpenHolidays-Adapter", "", "Zusätzlich mit positiven Feiertagsdaten in beiden Jahren: " + ", ".join(candidates) + ". Die neue Auswahl benötigt dennoch einen passenden Länder-/Gebietsvertrag und getrennte Hinweise für Schulferien. Brasilien bleibt ausgeschlossen: BR steht zwar im Anbieterverzeichnis, liefert für beide Jahre aber weder Feiertage noch Schulferien.", "",
              "Unter den zusätzlichen Ländern gibt es 2027 echte School-Zeilen nur für AD, EE, LT, PT, SK und ZA. AD endet schon am 21.05., EE am 31.08. und LT am 04.04.2027; auch spätere Enddaten beweisen keine vollständige Ferienfolge. IE, BY, MX, MC, MT und viele weitere liefern 2027 keine Schulferien. Die vollständige 36-Länder-Tabelle steht in [openholidays36-availability.md](openholidays36-availability.md), genaue Typen und Scopes im zugehörigen JSON.", "",
              "## Zusätzlich untersuchte Nager-v4-Länder", "", "Zahlen zählen Antwortzeilen, keine vollständig bestätigten Feiertags- oder Ferienkalender. Der Typ School bezeichnet in dieser API einzelne markierte Schließtage, keine Schulferienperioden.", "",
              "| Land | In v4-Verzeichnis | Zeilen 2026 | Zeilen 2027 | Produkt-Ausgangsstand |", "|---|---|---:|---:|---|"]
    for code in sorted(nager_by_code):
        row = row_by_code[code]
        years = row["nager"]["live_years"]
        lines.append(f"| {row['name']} ({code}) | {'ja' if row['nager']['api_v4_listed'] else 'nein'} | {years['2026']['row_count']} | {years['2027']['row_count']} | {'vorhanden' if row['product']['available'] else 'fehlt'} |")
    lines += ["", "## Grenzen, die die Erweiterung erhalten muss", "",
              "- **USA:** Bundesbedienstete mit Montag-bis-Freitag-Woche benötigen die beobachteten OPM-Termine, etwa 03.07.2026 und 18.06./05.07./24.12.2027. Nager liefert hier die eigentlichen Festdaten. Staatliche und lokale Schulkalender sind ein eigener Umfang. US-FED bezeichnet deshalb einen fachlichen Kalender und keinen US-Bundesstaat.",
              "- **Vereinigtes Königreich:** England und Wales, Schottland und Nordirland besitzen getrennte amtliche Bank-Holiday-Kalender. Die API-Untergebiete GB-ENG, GB-WLS, GB-SCT und GB-NIR dürfen nicht zu einem Kalender vereinigt werden. Schulferien richten sich nach Schulträger beziehungsweise Schule; GOV.UK verweist ausdrücklich auf die zuständige örtliche Stelle.",
              "- **Russland:** RU fehlt im tatsächlichen OpenHolidays-Verzeichnis trotz vorhandener Rohdatei. Nager liefert nur 13 Zeilen pro Jahr und enthält keinen 8. Januar. Der amtliche Arbeitsinspektoratsnachweis nennt 1.–6. und 8. Januar sowie den 7. Januar ausdrücklich. Angeordnete Übertragungen und Ersatzarbeitstage brauchen einen gesonderten Kalendervertrag.",
              "- **Türkei:** Die aktuelle v4-Antwort enthält islamische Feiertage; die README-Aussage über deren generellen Ausschluss ist damit kein verlässlicher Fähigkeitsnachweis. Sieben Eid-Zeilen 2027 tragen ausdrücklich Tentative Date. Halbtage/Vorabende sind im Schema nicht abbildbar. Das MEB hat einen eigenen Schulkalender 2026/27 veröffentlicht; daraus folgt noch keine vorhandene Produktintegration.",
              "- **Dänemark, Norwegen, Japan, China und Ukraine:** Feiertagszeilen existieren beim zusätzlichen Anbieter, aber noch kein hier geprüfter vollständiger amtlicher Kalender und keine Schulferienintegration. China liefert nur sechs Einzeldaten pro Jahr; angeordnete Ferienblöcke und Ersatzarbeitstage sind damit nicht belegt. Bei Ukraine muss die aktuelle rechtliche Wirkung vor einer Arbeitszeitprojektion geprüft werden.",
              "- **Indien und arabische Kalender:** IN fehlt in beiden Länder-APIs. Unter den 22 einzeln erfassten arabischen Ländern fehlen AE, JO, KW, LB, OM, PS, QA und SA bei Nager; die übrigen 14 besitzen Antwortzeilen, aber keine damit bestätigte vollständige religiöse oder schulische Abdeckung. Die arabische UI ist kein gemeinsamer Länderkalender.",
              "- **Sprache:** Nager v4 liefert einen englischen Namen ohne frei wählbare Namenssprache. OpenHolidays hat mehrere gespeicherte Sprachen pro Datensatz; die globale Sprachliste garantiert keine Übersetzung jeder Zeile. UI-Übersetzung und Datenquellenübersetzung bleiben getrennt.", "",
              "## Quellen und Nutzungsrahmen", "",
              "OpenHolidays dokumentiert öffentliche Quelldaten und ODbL. Nager trennt öffentlichen REST-Zugang von lizenzpflichtigen Offline-Varianten; seine aktuellen Nutzungsbedingungen verlangen für kommerzielle Nutzung aktive Förderung. Ein neues Backend benötigt deshalb neben Fachprüfung auch eine zum Produkt passende Nutzungsgrundlage. Diese Inventur stellt keine pauschale Freigabe des Nager-Dienstes dar.", ""]
    for key, url in SOURCES.items():
        lines.append(f"- [{key}]({url})")
    lines += ["", "## Besitz und nächster Schritt", "",
              "Codex hat den vorigen 77-Dateien-Handoff nach dem hier gebundenen Auswahl-Snapshot in main 4c93c2fd9d12807fe896c8e3657570bf19dfece7 integriert; der aktuelle Branchstand wurde nochmals gelesen. Die hier inventarisierte Ländererweiterung ist ein getrennt angekündigter Folgeumfang. Bestehende Provider-/Cache-/Darstellungspatches und Mac-/Tablet-Fixture-Korrekturen werden durch diese Recherche nicht verändert.", "",
              "Der Registry-Prüfer kontrolliert Verzeichnisidentitäten, Rohdatei-Hashes, Jahreszahlen, die 20 UI-Sprachen, die 23 positiven OpenHolidays-Kandidaten und negative Kontrollen. Er bestätigt die Integrität dieser Inventur, keine amtliche Vollständigkeit aller Länder."]
    (root / "calendar-country-matrix.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(result["counts"], indent=2))


if __name__ == "__main__":
    main()
