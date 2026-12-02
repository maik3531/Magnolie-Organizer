# #380 – einzelne manuelle Mülltermine auslassen oder ersetzen

Basis `f3159761264638267c1fb98733254139e47e9f87`; Linux-Blob `2dc3a835b7d66c386749ac9a0d3235b4b4333061`, Windows-Blob `cf12f596f374e490885b517191538cc6bf504b61`. Kein allgemeiner Feiertagsfehler aus dem Nutzerbericht ableitbar. Der separate manuelle Müllkalender rechnet bisher nur das Intervall; gespeicherte Ausnahmen werden nicht übernommen, es gibt keine Einzelbedienung. Die kontrollierte Originalprojektion zeigt daher auch einen regulär berechneten Neujahrstag an; es wird kein kommunaler Ersatztermin geraten.

## Änderung

Je manueller Definition optional `muellAusnahmen` (höchstens 1024 explizite Paare `{datum, ersatz}`); leerer Ersatz bedeutet ausdrücklich Auslassen, ein ungültiger oder fehlender Ersatz ist keine implizite Auslassung. Alte Bücher erhalten kein neues leeres Feld. Nur die ausgewählte Instanz ändert sich, nicht der Serienanker, andere Mülltypen oder normale Termine. Ein bewusst früherer Ersatz ist möglich. Doppelte/ungültige/neue Ersatzdaten auf einem regulären Tag werden abgewiesen. Ausnahmen bleiben bei späterer Intervalländerung erhalten; ein Ersatz wirkt nur, solange sein Ursprungstag tatsächlich ein reguläres Vorkommen ist. Bedienung unmittelbar unter jeder manuellen Definition: Datum, optionaler Ersatz, Speichern, Wiederherstellen. Prüft aktuelle Objektidentität vor Änderungen und verwendet bestehende Save-/Redraw-Wege. Importierte ICS-/CSV-Definitionen behalten ihren bisherigen Daten- und Projektionsweg und bekommen keine manuelle Ausnahmebedienung. Keine pauschale Feiertagsverschiebung.

## Tatsächlich ausgeführt

Je Desktop 5/20 auf Original, 20/20 auf Kandidat in kontrolliertem V8-Host: tatsächliche extrahierte Produktfunktionen für Datumsprüfung, Intervall, Projektion, manuelle Mutationen und UI-Callbacks sowie Original-Normalisierungsblock. Importabfrage, übrige Normalisierungshelfer, DOM und Speicherung sind Doubles. Erster Prüfer hatte einen falschen Objekt-Schlüsselreihenfolgevergleich und einen versehentlich regulären Zieldatum-Test; korrigierte Erwartung, keine Schönung der Originalfehler. Vollständige Kandidaten-JS-Dateien syntaktisch kompiliert, je drei Text-Hunks exakt vorwärts/rückwärts geprüft, kein Git-CLI-Lauf. Reproduktion: `node audit_waste_exceptions_380.cjs /pfad/anwendung.js`. Die ursprünglichen sechs echten dualen Importfälle aus f90f23d4 wurden nicht erneut ausgeführt.

## Grenzen

Noch keine echte DOM-/WebView-/SaveACK-/Buchwiederöffnung, Druck-, Sprachkatalog-, Handbuch- oder Mac-/Tablet-Abnahme. Bestehende Übersetzungsschlüssel wiederverwendet; Wortwahl im Kontext aller Sprachen und tatsächlicher Layout-/Tastaturfokus sind zu prüfen. Bei Übernahme zusätzlich die vorhandenen kommunalen ICS-/CSV-Fälle und die echte Speicherung/Projektion nach Wiederöffnung prüfen. Der ursprüngliche konkrete Kommune-/Jahr-/Datei-Fall bleibt unbekannt. Enger Desktop-Quellkandidat, kein Merge oder Release, kein neues Issue.
