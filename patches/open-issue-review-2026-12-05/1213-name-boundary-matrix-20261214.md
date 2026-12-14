# #1213 – unabhängige Namensschlüssel-Grenzmatrix, 14.12.2026

Öffentlicher main 551e5f64c35245d341fbef74cc0d1a7e71abe2c5, Review 4fb74a1d8053a63bf736a0b2000324f769fbce86, unverändert. Kein neuer Produktpatch. GitHub-Releases/Tags zu Laufbeginn erneut gelesen: v2.0.34 @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b (Linux/Windows/KDE/Handbuch, Mac/Tablet 1.0.1 Beta); Notes 1.0.22 in v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a, notes-v1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c. Keine neue F-Droid-/Store-Kanalabnahme.

## Tatsächlicher neuer Test
[Reproduzierbarer Host-Harness](1213-name-boundary-matrix.js), [vollständige Messausgabe](1213-name-boundary-matrix.json). Derselbe Harness wurde in V8 als Modul ausgeführt; CLI dient der Wiederholung unter Node, nicht als behaupteter Node-Lauf. Vier vollständige Produktquellen gepinnt gelesen; die originalen Funktionen kanonischerText, dublettenSchluessel und findeDubletten direkt extrahiert und ausgeführt. Keine Mail/Telefon-Felder, beide Listen als leere Doubles. 40 Feldwerte einschließlich leerer Felder, Pipe, JSON-Punktuation, Quote, Backslash, NUL, Unicode/Kompatibilitätszeichen und absichtlich kanonisch gleicher Namen: 1.600 synthetische Karten pro Quelle, drei Einfügereihenfolgen (normal, rückwärts, umsortiert). Oracle nutzt verschachtelte Maps nach den beiden tatsächlichen normalisierten Feldern, nicht deren Serialisierung. Verglichen wird die komplette Gruppenmitgliedschaft, nicht nur deren Anzahl.

| Quelle | Erwartete Gruppen | Tatsächlich | Gemischte Namensgruppen | Karten darin | Reihenfolgen exakt |
|---|---:|---:|---:|---:|---:|
| Linux main | 274 | 269 | 13 | 79 | 0/3 |
| Windows main | 274 | 269 | 13 | 79 | 0/3 |
| Linux Review | 274 | 274 | 0 | 0 | 3/3 |
| Windows Review | 274 | 274 | 0 | 0 | 3/3 |

6/6 Kandidatenläufe stimmen vollständig überein, 6/6 historische Kontrollen reproduzieren falsche Gruppen. Keine Messung realer Benutzerhäufigkeit. Keine neue Änderung, keine GUI-/SaveACK-/Paket-/native Portabnahme. Frühere vollständige Modul-/Normalisierertests bleiben getrennt. Git-Blobs und Ergebnis pro Reihenfolge in JSON.

## Fremder Dialog-/Portnachweis und CI
[Kommentar 7684737107](https://github.com/maik3531/Magnolie-Organizer/issues/1213#issuecomment-7684737107): Linux/Windows-Dialogtests auf Review und vorbereiteten Quellen grün, Modell 28/28 Standard, 56/56 gemeinsam inkl. Mac/Tablet laut Kommentar. Private Commitabfragen 8f9691fb und 96320c0b lieferten HTTP 422; nicht unabhängig rückgelesen/ausgeführt. Öffentlicher Review-Commit mit vier Lieferblobs verifiziert. Windows-CI [49188614586](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49188614586): GUI-Vorprüfung erfolgreich, Build beim Standalone-Quellarchivtest noch laufend beim Abruf; kein Nachweis des vollständigen Gates. Kein paralleler Archivlauf. Standardintegration und installierte Abnahme offen.
