# #860 – Portugal: Madeira/Azoren, Schuljahr 2026/27

Produkt-main 4b139a66d82735490633e4b33c1fc87cc4e0d76f; ausschließlich neuer Quellvergleich, keine Produktänderung. Neuer main-Commit betrifft #875 Paketquellprojektion. CZ-Handoff 7277889389 auf Reviewcommit 5dd4674bd4b56e0d605509fe6599d3e82b791e1c enthält bereits Generator-Schutz; nicht erneut anwenden.

## Beleg

Die eingefrorene PT-Antwort (Blob 668dd271983e44ffd760d0dd5c7715c3b5a67f0d) enthält 18 national markierte Zeilen, ohne regionale Unterteilungen. Das gebundene Regionalinventar enthält dagegen PT-MA, PT-MA-FU, PT-AC und PT-AC-PV. Verglichen wurden tatsächlich diese JSON-Daten, keine erfundenen API-Antworten.

- Madeira: amtlicher Despacho 198/2026, Annex II (PDF-Sichtkontrolle), Weihnachtsferien 17.–31.12.2026 statt 16.–31.12.; Ostern 22.03.–01.04.2027 statt bis 02.04.; Karneval 08.–10.02. gleich. Annex I: Unterrichtsende Klassen 5–8 und 10 am 09.06., nicht 11.06. wie Festland. Daraus kein Sommerferienintervall ableiten. Öffentliche Regelschulen, eigene Semesterkalender möglich; Kita/Vorschule/Sonder-/Privatschulen nicht pauschal gleichsetzen. Änderungsbeschluss 355/2026 ist gefunden, vollständige Prüfung seiner Wirkung bleibt vor Freigabe nötig.
- Azoren: Portaria 937/2025, Referenzkalender; Weihnachten 21.–31.12., Karneval 08.–10.02., Ostern 22.03.–02.04.; im Semesterkalender zusätzlich 25.–26.01.2027. Die Schule Praia da Vitória bestätigt die drei regulären Pausen für ihren eigenen Schulkalender. Referenzdaten sind keine Geltungsfreigabe für sämtliche Schulen; tatsächlicher Schulträger/Schule und Semesterwahl nötig. Direkter erneuter Abruf der Primärdatei/Schulseite lieferte 403; indexierte amtliche Anlage und Schulveröffentlichung verfügbar. Späteren Azoren-Änderungsakt noch nicht vollständig geprüft.
- Festland: amtlicher Despacho 8368/2024 und Nachträge 9989/2025, 10430/2026 beachten; keine Ableitung für Inseln.

Quellen-URLs und manuell normalisierte Fakten: source-facts.json. Keine Originaldokumente oder Webseitentexte übernommen; keine pauschale Lizenzfreigabe für Rohfeeds. Vor Produktintegration Wiederverwendungsbedingungen der konkreten Quelle prüfen.

## Ausgeführt

18/18 erwartete Quellen-/Gebietsprüfungen in V8 bestätigt, 6/6 gezielte Negativmutationen erkannt. Die erwarteten Abweichungen sind Teil der geprüften Aussage, nicht bestandene Kalenderdaten. Der Node-CLI-Wrapper wurde nicht separat ausgeführt. Keine Live-API, Produktpfad-, Compiler-, CI-, GUI- oder Geräteprüfung in diesem Paket. Keine Schuljahresvollständigkeit, kein Löschnachweis. Keine OpenHolidays-Wertkorrektur.

## Nächster Schritt

Regionale Policy statt landesweiter Umschaltung und ausdrückliche Schulträger-/Schultyp-/Kohorten-/Semesterwahl im gemeinsamen Quellenvertrag; die nachgewiesenen Inselabweichungen und Sachsen-Regelferien als abgegrenzte Integrationsfälle. Alternative Ferienkalender nicht vereinigen. Geeignete Quellen freigeben, alte Daten nicht ungeprüft löschen, getrennte Feiertags-/Festtagslogik unverändert. Gesamtauftrag #860 offen.
