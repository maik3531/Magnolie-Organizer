# Ferien-/Feiertagsabdeckung – Sprach- und Ländermatrix

Produktbasis `e7175d169afd62c094214363602397866f769608`, Issue #860. 20 UI-Sprachen, 12 auswählbare Länder, 69 Regionen/Gruppen. 48 öffentliche Leseabfragen für 2026/2027: alle HTTP 200. **HTTP 200 und vorhandene Randtermine belegen keine amtliche Vollständigkeit.**

## Auswählbare Länder

| Land | Regionen | Feiertagszeilen 2026 / 2027 | Schulkalenderzeilen 2026 / 2027 | Befund |
|---|---:|---:|---:|---|
| Germany (DE) | 16 | 20 / 20 | 121 / 122 | 16 Länder auswählbar. DE-MV hat zusätzliche Schulgruppen; keine Wahl zwischen allgemeinbildenden und beruflichen Schulen. |
| Austria (AT) | 9 | 13 / 13 | 13 / 16 | 9 ISO-Bundesländer werden auf Anbieterkennungen abgebildet, z. B. AT-9 -> AT-WI. |
| Switzerland (CH) | 26 | 39 / 39 | 193 / 113 | 26 Kantone auswählbar; Anbieter enthält zusätzlich kommunale Teilgebiete und Schultypgruppen. Kanton ist nicht stets ein einheitlicher Schulferienkalender. |
| Liechtenstein (LI) | 0 | 13 / 13 | 9 / 1 | 2027 liefert nur noch die am 06.01.2027 endende Weihnachtsperiode. |
| Luxembourg (LU) | 0 | 12 / 12 | 7 / 5 | 2027 endet der gelieferte Schulferienbestand am 14.09.2027. Öffentliche Antwort enthält auch den gesonderten Typ Bank. |
| Belgium (BE) | 3 | 12 / 12 | 16 / 10 | Drei Gemeinschaftsgruppen auswählbar. BE-DE fehlt in der Schulantwort 2027, obwohl BE-FR/BE-NL Daten liefern. |
| Netherlands (NL) | 3 | 11 / 11 | 10 / 10 | Drei Feriengruppen. Die Anbieterantwort enthält zugleich Gruppen und administrative Untergebiete. |
| France (FR) | 12 | 19 / 19 | 42 / 13 | Zwölf Schulgebiete auswählbar. Übersee-/Korsika-Bestand lückenhaft; bestehende Gebietspatches in #860. Neue Randprüfung ersetzt keine amtliche Vollständigkeitsprüfung. |
| Italy (IT) | 0 | 23 / 23 | 20 / 0 | Keine Regionswahl im Produkt. Schulferien 2026 enden am 16.06.; 2027 liefert null. Anbieter besitzt regionale Schulkalender. |
| Poland (PL) | 0 | 14 / 14 | 5 / 3 | Schulferien 2026/2027 sind im Produkt wegen belegter Anbieterfehler gehalten (#864/#865); gesetzliche Feiertage bleiben aktiv. |
| Czechia (CZ) | 0 | 14 / 14 | 14 / 14 | Produkt-Landesauswahl zeigt nur ausdrücklich landesweite Ferien. Schulbezirke noch nicht auswählbar; gehostete Gruppenliste leer, Anbieter-PRs #85/#207 offen. |
| Spain (ES) | 0 | 54 / 0 | 121 / 0 | Keine Regionswahl im Produkt. Schulferien 2026 enden am 23.07.; 2027 liefern beide Endpunkte null. Anbieter besitzt regionale/provinzabhängige Schulkalender. |

Zeilenzahlen sind Rohantworten, keine Zahl allgemein arbeits- oder schulfreier Tage: getrennte Anbieter-Typen und halbe Tage sind ausdrücklich zu beachten. 138 Kombinationen aus Region und Jahr stehen maschinenlesbar in coverage-matrix.json.

## Alle 20 UI-Sprachen

| Sprache | Anbieter liefert diese Namenssprache | Auswählbare Anbieter-Länder mit dieser Amtssprache | Weitere Anbieter-Länder mit dieser Amtssprache |
|---|---|---|---|
| Deutsch (de) | Ja, abhängig vom einzelnen Datensatz | AT, BE, CH, DE, LI, LU | — |
| English (en) | Ja, abhängig vom einzelnen Datensatz | — | IE, MT, ZA |
| Français (fr) | Ja, abhängig vom einzelnen Datensatz | BE, CH, FR, LU | MC |
| Español (es) | Ja, abhängig vom einzelnen Datensatz | ES | MX |
| Italiano (it) | Ja, abhängig vom einzelnen Datensatz | CH, IT | SM, VA |
| Nederlands (nl) | Ja, abhängig vom einzelnen Datensatz | BE, NL | — |
| Português (pt) | Ja, abhängig vom einzelnen Datensatz | — | BR, PT |
| Русский (ru) | Ja, abhängig vom einzelnen Datensatz | — | BY |
| Čeština (cs) | Ja, abhängig vom einzelnen Datensatz | CZ | — |
| Polski (pl) | Ja, abhängig vom einzelnen Datensatz | PL | — |
| Hornjoserbsce (hsb) | Nein; ehrlicher Namensfallback nötig | — | — |
| Dansk (da) | Nein; ehrlicher Namensfallback nötig | — | — |
| Norsk bokmål (nb) | Nein; ehrlicher Namensfallback nötig | — | — |
| हिन्दी (hi) | Nein; ehrlicher Namensfallback nötig | — | — |
| 简体中文 (zh_CN) | Nein; ehrlicher Namensfallback nötig | — | — |
| 日本語 (ja) | Nein; ehrlicher Namensfallback nötig | — | — |
| العربية (ar) | Nein; ehrlicher Namensfallback nötig | — | — |
| Українська (uk) | Nein; ehrlicher Namensfallback nötig | — | — |
| Беларуская (be) | Ja, abhängig vom einzelnen Datensatz | — | BY |
| Türkçe (tr) | Nein; ehrlicher Namensfallback nötig | — | — |

Die Amtssprachenfelder stammen unmittelbar aus dem Anbieter-Countries-Verzeichnis. Sie sind keine vollständige weltweite Sprachgeografie. Sorbisch gehört zu regionaler Nutzung in Deutschland und begründet kein zusätzliches Kalenderland. Englisch bedeutet weder Großbritannien noch USA: beide fehlen im gegenwärtigen OpenHolidays-Verzeichnis; ebenso etwa DK, NO, RU, UA, TR, IN, CN und JP. Keine erfundenen Ferienkalender.

## Zusätzliche Anbieter-Länder (noch nicht in der Produktauswahl)

AD (Andorra), AL (Albania), BG (Bulgaria), BR (Brazil), BY (Belarus), EE (Estonia), HR (Croatia), HU (Hungary), IE (Ireland), LT (Lithuania), LV (Latvia), MC (Monaco), MD (Moldova), MT (Malta), MX (Mexico), PT (Portugal), RO (Romania), RS (Serbia), SE (Sweden), SI (Slovenia), SK (Slovakia), SM (San Marino), VA (Vatican City), ZA (South Africa).

Jeweilige Quellhöchstdaten, Rohzahlen und Schulferienverfügbarkeit stehen in der JSON-Matrix. Die bloße Nennung im Anbieterlandverzeichnis ist keine Integrationsfreigabe.

## Übersetzungsnachweis

42 bestehende Feiertags-Einstellungs-/Statusschlüssel in allen 19 übersetzten PO-Katalogen geprüft: keine fehlenden/leeren/fuzzy Einträge; Linux und Windows identisch. Englisch ist die Quellsprache. Der neue Hinweis auf unbestätigte gesetzliche Feiertage wurde zusätzlich über beide PO-Bäume, Platzhalter und alle 19 Windows-Webkataloge geprüft. Ein eigener Terminname wird nur in Sprachen ausgegeben, die der Anbieter für diesen Datensatz tatsächlich liefert.

## Quellen und Ausführung

* Gebundener Produktcode: https://github.com/maik3531/Magnolie-Organizer/tree/e7175d169afd62c094214363602397866f769608
* OpenHolidays Countries/Languages und 48 Abfrage-URLs mit Zeitstempel/Hash: live/manifest.json.
* Anbieterquellbasis: https://github.com/openpotato/openholidaysapi.data/tree/a42b397470b265d3f588fe4d8ec59db04e1e9678
* Dokumentierte amtliche Anbieterquellen: https://www.openholidaysapi.org/en/sources-europe/
* Lizenz der aufgezeichneten Anbieterdaten: ODbL 1.0, https://github.com/openpotato/openholidaysapi.data/blob/a42b397470b265d3f588fe4d8ec59db04e1e9678/LICENSE.

Keine native Geräteabnahme oder amtliche Einzelbestätigung sämtlicher Ländertermine aus dieser technischen Matrix ableiten.

## Präzisiertes konservatives Abdeckungskriterium

Der integrierte Cache-Schutz verlangt mindestens eine echte ganztägige Schulferienzeile. Für den Anfang und das Ende des angefragten Kalenderjahrs dürfen entweder echte ganztägige Schulferien oder ein tatsächlich ganzer gesetzlicher Feiertag aus derselben Antwort und demselben Länder-/Gebietsscope als Nachweis dienen. So zählt der 1. Januar für DE-SL und CH-AG, wenn er getrennt als gesetzlicher Feiertag geliefert wird. Bankfeiertage, optionale Feiertage, halbe Tage, Schulanfang und Unterrichtsende zählen nicht.

Dies ist ein konservatives Kriterium für den Cacheersatz, **kein Vollständigkeitsbeweis**. Fehlende Randbelege bedeuten „unbestätigt“, nicht automatisch einen falschen oder fehlenden amtlichen Termin. Umgekehrt beweisen zwei vorhandene Randtermine weder alle Ferienperioden noch eine vollständige kommunale oder schulartspezifische Abdeckung. Die JSON-Matrix unterscheidet rohe Endpunktzeilen von diesem präzisierten Kriterium.

Für Graubünden (CH-GR) fehlt die Auswahl des konkreten kommunalen Schulgebiets. Anbieterzeilen für einzelne Gemeinden beziehungsweise Schulgruppen dürfen deshalb nicht stillschweigend der Gemeinde des Nutzers zugerechnet werden. Daraus wird **kein bestätigter Datumsfehler** abgeleitet.

Elf der zwanzig UI-Sprachen sind im Namenssprachenverzeichnis des Anbieters enthalten. Das bedeutet ausdrücklich **nicht**, dass alle Länder oder alle zurückgelieferten Termine in diesen elf Sprachen übersetzt sind. Die Datenquelle muss den gewünschten Namen bei jeder einzelnen Zeile tatsächlich anbieten; sonst ist ein nachvollziehbarer Fallback erforderlich. Vollständige UI-Kataloge ersetzen diesen Nachweis nicht.

## Ergänzte Gebietsbedeutung in der Produktanzeige

Bei Auswahl nur des Landes sind nicht landesweite IT-/ES-Termine ohne ausgewähltes Schul-/Feiertagsgebiet keine belegten persönlichen freien Tage. Der Produktpatch erhält diese Zeilen mit sichtbaren Gebietscodes, verwendet sie jedoch nicht für ganztägige Feiertags-/Ferienhinterlegung, Arbeitszeitprojektion oder Schulferien-Cacheautorität. Die fehlende regionale Produktauswahl bleibt als Integrationsgrenze dokumentiert. Echte landesweite Feiertage bleiben wirksam.
