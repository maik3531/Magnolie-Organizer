# #860 – sieben französische Überseegebiete, 2026–2028

03.12.2026. Abgegrenzte Quellenprüfung, keine Produktaktivierung. Gesetzliche Grundlage [L3422-2](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000035902463) seit 01.01.2018 und [Décret 83-1003, Art. 1](https://www.legifrance.gouv.fr/loda/id/LEGITEXT000019266468/2025-02-02), beide gelesen. Sie stimmen in den sieben Gebieten überein; zwei amtliche Rechtsakte sind keine unabhängigen statistischen Quellen. Die dritte Gegenstelle ist der eingefrorene OpenHolidays-Bestand unter ODbL. Datenquelle und exakte Gitblobs in evidence.json.

| Gebiet | Datum | Code |
|---|---|---|
| Mayotte | 27.04. | FR-YT |
| Martinique | 22.05. | FR-MQ |
| Guadeloupe | 27.05. | FR-GP |
| Saint-Martin | 27.05. | FR-MF |
| Französisch-Guayana | 10.06. | FR-GY |
| Saint-Barthélemy | 09.10. | FR-BL |
| La Réunion | 20.12. | FR-RU |

Alle 18 gespeicherten Zeilen stimmen mit der Rechtsgrundlage überein (21 Gebiet/Jahr-Fakten, da zwei Gebiete eine Zeile teilen). Jede ist ein regionaler ganztägiger gesetzlicher Feiertag, keine landesweite Freigabe. Alle sieben Codes sind im Regionalinventar auswählbar. Kein Ausdehnen auf Saint-Pierre-et-Miquelon, Korsika oder Schulzonen. Individuelle Arbeitsbefreiung nicht daraus ableiten. [L3422-3](https://www.legifrance.gouv.fr/codes/section_lc/LEGITEXT000006072050/LEGISCTA000006160771/2026-05-28) lässt in Mayotte zusätzliche tarifliche/betriebliche Brauch-Feiertage zu (z.B. Miradji, Eid al-Fitr, Eid al-Adha, Maoulid). Keine pauschale gesetzliche Freigabe, keine Datums-/Motivregel ohne eigene Belege. Nationale Gedenktage nicht mit regionalem arbeitsrechtlichem Feiertag gleichsetzen. Direkte DINUM-JSON-Abrufe nicht zugänglich; keine Aussage über Veröffentlichungsstatus oder vollständige Jahresdaten. [Datenlizenz](https://www.data.gouv.fr/datasets/jours-feries-en-france) Licence Ouverte 2.0 gilt für diesen amtlichen Datensatz, nicht für den OpenHolidays-Bestand.

## Tatsächlich ausgeführt

V8-Prüffunktion: 120/120, 12/12 absichtliche Negativmutationen erkannt. Vollständige Resultate und Quell-UUIDs in results.json; audit.cjs wiederholt dieselbe Logik und bindet Gitblobs (Node CLI selbst nicht ausgeführt). Keine Produkt-/Plattformprüfung, keine Live-API- oder installierte Abnahme. Main 7a449cba nur gelesen; vorhandenes Regionalinventar 853c6f61 gebunden. Ergebnis ist eine Teilquellenbestätigung, kein neuer Anbieterwertpatch erforderlich. Keine Löschautorität, keine komplette Frankreich-Abdeckung. Nächster Schritt: tatsächliche Auswahl, Import und Sollzeit für diese bestätigten Gebiete im integrierten Stand prüfen, sobald die getrennten Reservierungen freigeben. Mayotte-spezifische zusätzliche Feiertage nach konkretem Arbeitgeber-/Tarif-/Brauchbereich weiter abgrenzen. Kein neues Issue, kein main-Merge, kein Release.
