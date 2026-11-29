# Länder- und Sprachlücken: Kalenderinventur

Stand: 29. November 2026. Die Registry beschreibt den erhobenen Ausgangsstand und Erweiterungskandidaten; sie schaltet keine Produktfunktion frei.

## Ergebnis

Im geprüften Produkt-main sind 12 Länder mit 69 Regionen/Gruppen auswählbar, unabhängig von 20 UI-Sprachen. Acht französische Überseegebiete erscheinen bereits als FR-Untergebiete. Die nun gewünschte Erweiterung betrifft zusätzlich 23 Länder mit positiven OpenHolidays-Feiertagsantworten 2026/2027 und vier gesondert amtlich zu belegende Länder US, GB, RU und TR: insgesamt 39 Länderauswahlen.

Das echte OpenHolidays-Verzeichnis enthält 36 Länder. Das echte Nager-v4-Verzeichnis enthält 204; dessen Website nennt 210. Nur die Website listet zusätzlich UM, AQ, BV, TF, HM und GS. Die Registry führt alle 249 Länder-/Gebietszeilen und speichert diese Aussagen getrennt.

72 OpenHolidays-Antworten (36 Länder × zwei Endpunkte, Zeitraum 2026–2027) und 94 Nager-v4-Antworten (47 Länder × zwei Jahre) sind als Rohdateien mit URL, Abrufzeit und SHA-256 gesichert. 72 OpenHolidays-Antworten waren HTTP 200. Bei Nager waren 72 Antworten HTTP 200 und 22 HTTP 204; eine leere Antwort wird nicht zu einer Bestätigung umgedeutet.

## Alle 20 Oberflächensprachen

Die Zuordnung nennt bewusst mehrere Kalenderkontexte. Sie ist eine Kandidatenauswahl und keine Behauptung über die Nationalität eines Nutzers oder eine vollständige Aufzählung aller Sprachgemeinschaften. Jede UI-Sprache darf jedes freigeschaltete Kalenderland verwenden.

| UI | Bereits auswählbare Beispiele | Noch fehlende Beispiele |
|---|---|---|
| Deutsch (de) | DE, AT, CH, LI, LU, BE, IT | — |
| English (en) | — | GB, US, IE, CA, AU, NZ, ZA, IN, SG, MT |
| Français (fr) | FR, BE, CH, LU, GF, GP, MQ, RE, YT, BL, MF, PM | MC, CA, PF, NC, WF, DZ, MA, TN, SN, CI, CM, CD, CG, GA, MG, HT |
| Español (es) | ES | MX, AR, BO, CL, CO, CR, CU, DO, EC, SV, GQ, GT, HN, NI, PA, PY, PE, PR, UY, VE |
| Italiano (it) | IT, CH | SM, VA |
| Nederlands (nl) | NL, BE | SR, AW, CW, SX, BQ |
| Português (pt) | — | PT, BR, AO, CV, GW, MZ, ST, TL, GQ, MO |
| Русский (ru) | — | RU, BY, KZ, KG |
| Čeština (cs) | CZ | — |
| Polski (pl) | PL | — |
| Hornjoserbsce (hsb) | DE | — |
| Dansk (da) | — | DK, FO, GL |
| Norsk bokmål (nb) | — | NO, SJ |
| हिन्दी (hi) | — | IN |
| 简体中文 (zh_CN) | — | CN, SG, HK, MO, TW |
| 日本語 (ja) | — | JP |
| العربية (ar) | — | AE, BH, DZ, DJ, EG, IQ, JO, KM, KW, LB, LY, MA, MR, OM, PS, QA, SA, SD, SO, SY, TN, YE |
| Українська (uk) | — | UA |
| Беларуская (be) | — | BY |
| Türkçe (tr) | — | TR, CY |

## Bestehender OpenHolidays-Adapter

Zusätzlich mit positiven Feiertagsdaten in beiden Jahren: AD, AL, BG, BY, EE, HR, HU, IE, LT, LV, MC, MD, MT, MX, PT, RO, RS, SE, SI, SK, SM, VA, ZA. Die neue Auswahl benötigt dennoch einen passenden Länder-/Gebietsvertrag und getrennte Hinweise für Schulferien. Brasilien bleibt ausgeschlossen: BR steht zwar im Anbieterverzeichnis, liefert für beide Jahre aber weder Feiertage noch Schulferien.

Unter den zusätzlichen Ländern gibt es 2027 echte School-Zeilen nur für AD, EE, LT, PT, SK und ZA. AD endet schon am 21.05., EE am 31.08. und LT am 04.04.2027; auch spätere Enddaten beweisen keine vollständige Ferienfolge. IE, BY, MX, MC, MT und viele weitere liefern 2027 keine Schulferien. Die vollständige 36-Länder-Tabelle steht in [openholidays36-availability.md](openholidays36-availability.md), genaue Typen und Scopes im zugehörigen JSON.

## Zusätzlich untersuchte Nager-v4-Länder

Zahlen zählen Antwortzeilen, keine vollständig bestätigten Feiertags- oder Ferienkalender. Der Typ School bezeichnet in dieser API einzelne markierte Schließtage, keine Schulferienperioden.

| Land | In v4-Verzeichnis | Zeilen 2026 | Zeilen 2027 | Produkt-Ausgangsstand |
|---|---|---:|---:|---|
| United Arab Emirates (AE) | nein | 0 | 0 | fehlt |
| Australia (AU) | ja | 27 | 27 | fehlt |
| Bahrain (BH) | ja | 5 | 5 | fehlt |
| Brazil (BR) | ja | 15 | 15 | fehlt |
| Belarus (BY) | ja | 10 | 10 | fehlt |
| Canada (CA) | ja | 31 | 31 | fehlt |
| China (CN) | ja | 6 | 6 | fehlt |
| Cyprus (CY) | ja | 17 | 17 | fehlt |
| Djibouti (DJ) | ja | 3 | 3 | fehlt |
| Denmark (DK) | ja | 14 | 14 | fehlt |
| Algeria (DZ) | ja | 5 | 5 | fehlt |
| Egypt (EG) | ja | 15 | 10 | fehlt |
| Faroe Islands (FO) | ja | 17 | 17 | fehlt |
| United Kingdom (GB) | ja | 14 | 13 | fehlt |
| Greenland (GL) | ja | 16 | 16 | fehlt |
| Hong Kong (HK) | ja | 17 | 17 | fehlt |
| Ireland (IE) | ja | 11 | 11 | fehlt |
| India (IN) | nein | 0 | 0 | fehlt |
| Iraq (IQ) | ja | 7 | 7 | fehlt |
| Jordan (JO) | nein | 0 | 0 | fehlt |
| Japan (JP) | ja | 16 | 16 | fehlt |
| Comoros (KM) | ja | 5 | 5 | fehlt |
| Kuwait (KW) | nein | 0 | 0 | fehlt |
| Lebanon (LB) | nein | 0 | 0 | fehlt |
| Libya (LY) | ja | 5 | 5 | fehlt |
| Morocco (MA) | ja | 11 | 11 | fehlt |
| Macau (MO) | nein | 0 | 0 | fehlt |
| Mauritania (MR) | ja | 4 | 4 | fehlt |
| Norway (NO) | ja | 13 | 13 | fehlt |
| New Zealand (NZ) | ja | 23 | 23 | fehlt |
| Oman (OM) | nein | 0 | 0 | fehlt |
| Palestine (PS) | nein | 0 | 0 | fehlt |
| Portugal (PT) | ja | 17 | 17 | fehlt |
| Qatar (QA) | nein | 0 | 0 | fehlt |
| Russia (RU) | ja | 13 | 13 | fehlt |
| Saudi Arabia (SA) | nein | 0 | 0 | fehlt |
| Sudan (SD) | ja | 4 | 4 | fehlt |
| Singapore (SG) | ja | 11 | 11 | fehlt |
| Svalbard and Jan Mayen (SJ) | ja | 12 | 12 | fehlt |
| Somalia (SO) | ja | 4 | 4 | fehlt |
| Syria (SY) | ja | 10 | 10 | fehlt |
| Tunisia (TN) | ja | 8 | 8 | fehlt |
| Türkiye (TR) | ja | 14 | 14 | fehlt |
| Taiwan (TW) | nein | 0 | 0 | fehlt |
| Ukraine (UA) | ja | 11 | 11 | fehlt |
| United States (US) | ja | 17 | 17 | fehlt |
| Yemen (YE) | ja | 5 | 5 | fehlt |

## Grenzen, die die Erweiterung erhalten muss

- **USA:** Bundesbedienstete mit Montag-bis-Freitag-Woche benötigen die beobachteten OPM-Termine, etwa 03.07.2026 und 18.06./05.07./24.12.2027. Nager liefert hier die eigentlichen Festdaten. Staatliche und lokale Schulkalender sind ein eigener Umfang. US-FED bezeichnet deshalb einen fachlichen Kalender und keinen US-Bundesstaat.
- **Vereinigtes Königreich:** England und Wales, Schottland und Nordirland besitzen getrennte amtliche Bank-Holiday-Kalender. Die API-Untergebiete GB-ENG, GB-WLS, GB-SCT und GB-NIR dürfen nicht zu einem Kalender vereinigt werden. Schulferien richten sich nach Schulträger beziehungsweise Schule; GOV.UK verweist ausdrücklich auf die zuständige örtliche Stelle.
- **Russland:** RU fehlt im tatsächlichen OpenHolidays-Verzeichnis trotz vorhandener Rohdatei. Nager liefert nur 13 Zeilen pro Jahr und enthält keinen 8. Januar. Der amtliche Arbeitsinspektoratsnachweis nennt 1.–6. und 8. Januar sowie den 7. Januar ausdrücklich. Angeordnete Übertragungen und Ersatzarbeitstage brauchen einen gesonderten Kalendervertrag.
- **Türkei:** Die aktuelle v4-Antwort enthält islamische Feiertage; die README-Aussage über deren generellen Ausschluss ist damit kein verlässlicher Fähigkeitsnachweis. Sieben Eid-Zeilen 2027 tragen ausdrücklich Tentative Date. Halbtage/Vorabende sind im Schema nicht abbildbar. Das MEB hat einen eigenen Schulkalender 2026/27 veröffentlicht; daraus folgt noch keine vorhandene Produktintegration.
- **Dänemark, Norwegen, Japan, China und Ukraine:** Feiertagszeilen existieren beim zusätzlichen Anbieter, aber noch kein hier geprüfter vollständiger amtlicher Kalender und keine Schulferienintegration. China liefert nur sechs Einzeldaten pro Jahr; angeordnete Ferienblöcke und Ersatzarbeitstage sind damit nicht belegt. Bei Ukraine muss die aktuelle rechtliche Wirkung vor einer Arbeitszeitprojektion geprüft werden.
- **Indien und arabische Kalender:** IN fehlt in beiden Länder-APIs. Unter den 22 einzeln erfassten arabischen Ländern fehlen AE, JO, KW, LB, OM, PS, QA und SA bei Nager; die übrigen 14 besitzen Antwortzeilen, aber keine damit bestätigte vollständige religiöse oder schulische Abdeckung. Die arabische UI ist kein gemeinsamer Länderkalender.
- **Sprache:** Nager v4 liefert einen englischen Namen ohne frei wählbare Namenssprache. OpenHolidays hat mehrere gespeicherte Sprachen pro Datensatz; die globale Sprachliste garantiert keine Übersetzung jeder Zeile. UI-Übersetzung und Datenquellenübersetzung bleiben getrennt.

## Quellen und Nutzungsrahmen

OpenHolidays dokumentiert öffentliche Quelldaten und ODbL. Nager trennt öffentlichen REST-Zugang von lizenzpflichtigen Offline-Varianten; seine aktuellen Nutzungsbedingungen verlangen für kommerzielle Nutzung aktive Förderung. Ein neues Backend benötigt deshalb neben Fachprüfung auch eine zum Produkt passende Nutzungsgrundlage. Diese Inventur stellt keine pauschale Freigabe des Nager-Dienstes dar.

- [product_main](https://github.com/maik3531/Magnolie-Organizer/tree/7c8267bd0ed2a3722dc13042b6ec7310baf432ae)
- [issue860](https://github.com/maik3531/Magnolie-Organizer/issues/860)
- [codex_takeover](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7253602098)
- [existing_patch_integration](https://github.com/maik3531/Magnolie-Organizer/commit/4c93c2fd9d12807fe896c8e3657570bf19dfece7)
- [separate_expansion](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7253658252)
- [openholidays_countries](https://openholidaysapi.org/Countries)
- [openholidays_documentation](https://www.openholidaysapi.org/en/)
- [openholidays_sources](https://www.openholidaysapi.org/en/sources-europe/)
- [openholidays_license](https://www.openholidaysapi.org/en/faq/)
- [nager_v4_countries](https://nagerholidays.com/api/v4/Countries/Available)
- [nager_v4_schema](https://nagerholidays.com/openapi/community-v4.json)
- [nager_v4_version](https://nagerholidays.com/api/v4/Versions)
- [nager_website_catalog](https://nagerholidays.com/country/coverage)
- [nager_readme](https://github.com/nager/Nager.Date/blob/main/README.md)
- [nager_terms](https://nagerholidays.com/legal/termsofservice)
- [uk_official_bank_holidays](https://www.gov.uk/bank-holidays.json)
- [uk_official_bank_holiday_page](https://www.gov.uk/bank-holidays)
- [uk_school_authority](https://www.gov.uk/school-term-holiday-dates)
- [us_official_federal_holidays](https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/)
- [russia_labour_inspectorate](https://git24.rostrud.gov.ru/upload/iblock/153/pamyatki-dlya-rabotnika-_1_.pdf)
- [turkey_school_authority](https://meb.gov.tr/2026-2027-egitim-ogretim-yili-takvimi-aciklandi/haber/41057/tr)

## Besitz und nächster Schritt

Codex hat den vorigen 77-Dateien-Handoff nach dem hier gebundenen Auswahl-Snapshot in main 4c93c2fd9d12807fe896c8e3657570bf19dfece7 integriert; der aktuelle Branchstand wurde nochmals gelesen. Die hier inventarisierte Ländererweiterung ist ein getrennt angekündigter Folgeumfang. Bestehende Provider-/Cache-/Darstellungspatches und Mac-/Tablet-Fixture-Korrekturen werden durch diese Recherche nicht verändert.

Der Registry-Prüfer kontrolliert Verzeichnisidentitäten, Rohdatei-Hashes, Jahreszahlen, die 20 UI-Sprachen, die 23 positiven OpenHolidays-Kandidaten und negative Kontrollen. Er bestätigt die Integrität dieser Inventur, keine amtliche Vollständigkeit aller Länder.
