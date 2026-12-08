# #161 – Quellenidentität für Ferienalarme, 08.12.2026

Basis main `e002438e3594f0102c76f7ca9370ab6602b55584`; Release v2.0.34 `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b`. GitHub-Release-Liste frisch gelesen: v2.0.34 vom 05.12.2026 10:18:36 UTC, Linux/Windows/KDE/Handbuch 2.0.34, Mac/Tablet 1.0.1 Beta. Notes-Direktrelease 1.0.22 unter v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a; Quelltag notes-v1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c. F-Droid 1.0.21/21 am 04.11.2026 live bestätigt. Store/Play und genaue Binärquellenbindung nicht neu bestätigt.

## Tatsächliche Quelle

Originalfixture `magnolie-organizer/pruefungen/fixtures/openholidays-schulferien-bw-2026.ics`, Blob `5c6cbcef34efd07b094645355923593518fe8762` auf Release/main identisch; QUELLEN.md dokumentiert Abruf am 29.07.2026 von OpenHolidays SchoolHolidays DE-BW. Sie enthält 7 VEVENTs, jeweils CATEGORIES:School und eigene UID; darunter Reformationsfest, nicht nur Titel mit „Ferien“. Kein X-WR-CALNAME, keine expliziten VALARM. Die Fixture ist ein historischer Strukturbeleg, keine aktuelle amtliche Datumsfreigabe. PRODID und CATEGORIES sind vom Absender frei setzbar und allein keine bestätigte Quelle.

Linux-Parser `ics_lesen` / `_ics_komponente` (main Z. 3310–3450, 3638–3725): importiert solche VEVENTs als gewöhnliche Termine mit UID, Kategorie, inklusivem Enddatum (DTEND exklusiv), Standarderinnerung standardmäßig true. `_ics_quelle_setzen` (Z. 3468–3485) setzt Anzeige-/Hashidentität aus übergebenem Quellenpfad bzw. ID und Kalendername, keinen verifizierten Schulferienquellentyp. Tablet/Mac ICalendarImport behalten CATEGORIES und Quellidentität, aber die gelesenen Importabschnitte weisen keinen schulferienspezifischen Vertrauensvertrag auf. Die bestehende allgemeine explizite Gruppen-/Kalenderausschlussregel ist für einen bewusst gewählten reinen Kalender eine Teilhilfe, kein automatisches Typmerkmal.

## Ausgeführte Probe

Vier originale vollständige Desktopquellblobs gelesen, exakt begrenzte Kalenderfunktionen daraus im V8-Host ausgeführt. Echter Fixture-Inhalt, schmaler unabhängiger Feldadapter (kein Produkt-ICS-Parser), synthetische sync-Zustände, DE-BW/DE-SN-Alias- und Übersetzungsdoubles. 9 erwartete Ist-Bedingungen je Quellpin = **36/36**. Erster Versuch scheiterte am in Release noch fehlenden nachfolgenden Funktionsmarker; Extraktionsgrenze korrigiert und alle vier Pins erfolgreich ausgeführt. Wiederholung zur Belegsicherung zählt nicht als neue Abdeckung.

- Synchronisiert: 6/7 Fixturezeilen als Ferienanzeige erkannt, Reformationsfest nicht.
- Ohne sync: 0/7 erkannt.
- Synthetischer privater synchronisierter Ganztagstermin mit identischem Titel, anderer UID/Kalender und Kategorie Personal wird als Ferienanzeige erkannt. Mit Uhrzeit nicht; mit Kategorie School ebenso erkannt.
- Verschiedene Quellen/Regionen bei gleichem Intervall und gleicher Ferienart erzeugen denselben vorhandenen Anzeige-Deduplizierungsschlüssel.
- Das ist bewusst ein Nachweis der Eignungsgrenze der Anzeigeheuristik, **kein Nachweis, dass der Scheduler diesen privaten Termin unterdrückt**.

[Probe](161-source-identity-probe.cjs), [Ergebnisse](161-source-identity-results.json).

## Korrekturvertrag und offene Lieferung

Die vorhandene Anzeigeheuristik NICHT als Alarmfilter übernehmen. Die bestätigte Quellen-/Datenartbindung muss vom echten Abruf-/Einrichtungsweg kommen und nach Persistenz/Sync erhalten bleiben. Native Ferienobjekte standardmäßig stumm lassen; importierte, nachweislich schulferienspezifisch gebundene Termine in den normalen und Kennwort-Hintergrundprojektionen konsistent behandeln. Nicht klassifizierbare/gemischte Kalender und gleichnamige private Termine unverändert lassen. Keine pauschale Kategorie-, Titel-, PRODID- oder Ganztagserkennung; keine neuen Pflichtdialoge oder Rechte. Ein optionaler einmaliger Zeitraumalarm benötigt stabile Quell-/Gebiets-/Gruppen-/Periodenidentität (ggf. ausdrücklich belegte äquivalente Quellen) und dauerhaften Zustellbeleg über Neustart/Korrektur/DST; Anzeige-Deduplizierungsschlüssel ist ungeeignet. Individuelle bewusst gesetzte Erinnerungen getrennt behandeln, keine Daten löschen. Positive/negative echte Import- und Schedulerprüfungen in Linux/Windows/Mac/Tablet, inklusive verschlossenem Buch, sind weiterhin nötig.

Kein vollständiger Produktpatch; keine native Abnahme oder Git-Checkout (DNS blockiert); kein neuer Codex- oder Providerumfang berührt. #928 und #860 bleiben getrennt. Eigene eng begrenzte Prüfung abgeschlossen, Produktrest offen. Nächste unabhängige Einzelprüfung #146; #161 benötigt Quellenvertrag und gezielte plattformübergreifende Produktimplementierung.
