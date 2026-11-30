# Unabhängiges Schlussreview – regionale Kalender und Kulturregeln

**Stand:** 30. November 2026 · **Issue:** #860 · **Vergleichsbasis:** Produkt-HEAD `e61ba7fabb903bfbd41154133dc4516c6565988c` mit dem vorhandenen 71-Länder-Patch. Geprüft wurden die danach hinzugekommenen Änderungen im Arbeitsstand, nicht eine bereits erfolgte Übernahme nach `main`.

**Ergebnis:** Ein konkreter neuer Exportfehler wurde gefunden, reproduziert und durch die Integration behoben. Die abschließenden gezielten Desktop-/Python-ODS-Prüfungen bestanden. Im geprüften Umfang wurde danach kein weiterer neuer Produktblocker gefunden. Die C#-Erweiterung ist vorbereitet; ihre tatsächliche Ausführung und der vollständige abschließende CI-Stand bleiben im übergeordneten Nachweis zu dokumentieren.

## Tatsächlich durchgeführte Vergleiche

- Die **794 Providerbereiche** von ES, IT, PT, RO, SI und SK wurden unabhängig aus den tatsächlich erfassten originalen `Subdivisions`-Bäumen rekonstruiert. Alle 794 `regionParents`-Zuordnungen stimmen exakt mit diesen Bäumen überein, einschließlich der mehrstufigen Vorfahren. Die Originalhashes wurden dabei abgeglichen. Keine fremden Länder, falschen Elternrichtungen oder erfundenen Präfixverwandtschaften wurden gefunden.
- Im endgültig materialisierten amtlichen Katalog wurde jede deklarierte `publicParentRegions`-Beziehung gegen die positiven Public-Zeilen geprüft: **keine fehlende zulässige Kindzuordnung, kein unbekannter Eltern-/Kindcode**. Das ist eine Übertragung positiver Geltung, keine Übertragung von Jahresabdeckung.
- Gegenüber der Vergleichsbasis wurden die bisherigen Public-Zeilen nach Datum, Typ, Zeitumfang, Namen, Kommentaren und übrigen Datenfeldern verglichen; lediglich Regions-/Quellenzuordnungen wurden für diesen Vergleich gesondert behandelt. **Keine bisherigen Public-Datums-/Typ-/Kommentarwerte und keine ursprünglichen Regionscodes gingen verloren.**
- Die Werte von `publicCoverage` und `schoolCoverage` wurden getrennt verglichen. **Kein bisher nicht zertifiziertes Jahr wurde ergänzt.** Neue Schlüssel besitzen keine zusätzlichen zertifizierten Jahre. Eine neue Schule erbt weder eine vollständige Ferienabdeckung noch eine Löschbefugnis ihres übergeordneten Gebietes.
- Die relativen Schul-Teiltage bleiben `School/PartDay` mit den ursprünglichen Einschränkungen im Kommentar. Die Generatorausnahme erlaubt fehlende absolute Uhrzeiten ausschließlich für solche eintägigen Schul-Teilangaben. Die vorhandene FullDay-Prüfung verhindert ihre Behandlung als vollständige Ferien oder Public-Arbeitsbefreiung. Keine erfundene Umdeutung von „drei Stunden früher“ in einen halben Tag.
- Die relevanten Laufzeitgrenzen wurden gegen die tatsächlichen Daten geprüft: längster amtlicher Bereichscode **37 Zeichen**, höchstens **47 Regionscodes je Zeile**, größtes amtliches Länderprofil **1.280 Zeilen**. Die konkrete Erweiterung überschreitet damit die betrachteten bestehenden Code-/Regionsgrenzen nicht. Dies ist kein allgemeiner Last- oder Gerätebenchmark.

## Public-Elternzuordnung und behobener Exportfehler

### Positive Public-Geltung für neue Schulbereiche

Die im Team vor dem Schlussabgleich behandelte Integrationshürde war, dass eine deklarierte Public-Elternzuordnung allein im bisherigen Laufzeitkatalog nicht ausgewertet wird. Die endgültige Integration materialisiert deshalb ausschließlich die zutreffenden Kindcodes in bereits vorhandenen positiven Public-Zeilen. Der unabhängige Schlussabgleich bestätigte diese Umsetzung.

Beispiele: Walisische Kommunalschulen behalten die walisischen Bankfeiertage; die passenden kanadischen beziehungsweise australischen Schulbereiche behalten die belegten Public-Zeilen ihres Gebietes. US-Schulen erhalten dadurch **kein US-FED-Arbeitgeberrecht**. Québec-Schulen vereinigen die exklusiven Good-Friday-/Easter-Monday-Arbeitgeberalternativen nicht. Keine dieser Ergänzungen erweitert `publicCoverage` oder `schoolCoverage`.

### Neu gefundener Fehler im Arbeitszeit-/ODS-Weg

**Reproduktion vor der Korrektur:** Die tatsächlich erfasste ES-CT-Providerantwort enthält Ostermontag, **6. April 2026**, als regionalen Public-Tag. Mit gewähltem **ES-CT-BA** erkannte der neue Desktop-Elternvergleich die Geltung korrekt. `zeitKalenderProjektion()` nahm den Tag auf, übergab jedoch weiterhin nur die ursprünglichen Elterncodes, darunter ES-CT. Der native Python-ODS-Exporter verglich exakt mit ES-CT-BA und verwarf den Feiertag. Das tatsächlich erzeugte ODS hatte für den 6. April den Stil `date` statt `dateHoliday`; der Feiertagsname fehlte. Der C#-Exporter besitzt denselben exakten Scope-Filter in `DocumentExportService.Time.cs`.

**Korrektur durch die Integration:** Die Projektion behält die gespeicherten Quelldaten unverändert und ergänzt ausschließlich den tatsächlich ausgewählten, über die ausdrückliche Hierarchie belegten Nachfahren in der Exportprojektion. Sie erweitert weder Kind→Eltern noch Geschwister und wahrt die 64-Code-Grenze des Exportvertrags. Damit können die bestehenden exakten nativen Filter die richtige Geltung übernehmen.

**Unabhängig bestätigtes Ergebnis:** `holiday-regional-time.js` bestand **20/20 Desktopfälle** und **20/20 tatsächlich erzeugte Python-ODS-Archive**. Die zehn festen Erwartungsfälle wurden jeweils mit beiden vollständigen Desktop-Skripten ausgeführt. Sie umfassen Katalonien→Barcelona, unveränderte Elternauswahl, Madrid, fehlende Region, Florenz→Toskana/Geschwister, Schulferien ohne Public-Wirkung sowie eine ausdrücklich als synthetisch gekennzeichnete zweistufige Kanaren-Gegenprobe. Kalenderanzeige, Druckprojektion und native ODS-Zellstile stimmen überein; gespeicherte Providerzeilen bleiben unverändert.

## Kulturelle Trennung und tatsächliche Prüfgrenzen

Die Kulturregeln lesen keine Public-/Bank-/School-Einträge. Länder-/Regionswahl und belegtes Datum bestimmen das Motiv. Westliche und östliche Ostern behalten dieselbe `easter`-Identität. Die alten pauschalen Oster-Sonntags-/Montagsrückfälle sind entfernt; neue Regeln bleiben auf 2026–2028 begrenzt. Die bestehende DE-/AT-Adventshistorie bleibt erhalten. Die Weihnachtsregistry mit 98 Regeln ist bytegleich.

Die zuvor im selben Arbeitsgang ausgeführte vollständige Kultur-Suite bestand **36/36 Gruppen** für die beiden Desktop-Skripte und **zwei echte Generator-Gegenproben** für fehlenden Kulturbeleg beziehungsweise ungültigen Originalhash. Ihre festen Erwartungen werden nicht aus der erzeugten Kulturdatei abgeleitet. Geprüft wurden unter anderem:

- der unmittelbare Wechsel des bereits sichtbaren Motives von ES-CT über ES-CT-BA nach Madrid beziehungsweise ohne Regionswahl;
- positive Murcia-Sonntage/-Montage ohne Feiertagsdatensätze und keine pauschalen CH-/LI-/LU-Montagsmotive;
- DE-/RO-/UA-Ostertermine 2026–2028 mit identischer Festkennung und identischem SVG;
- die vier neuen Adventländer mit 1–4 Kerzen, Jahresgrenzen und fehlenden Providerdaten;
- **gleichzeitig vier Adventskerzen und Heiligabend am 24.12.2028**, einschließlich SaveACK und erneutem vollständigem Boot;
- alle 20 Oberflächensprachen, irreführende synthetische Providerbezeichnungen und unveränderte Arbeitszeit-/ODS-Nutzlasten.

Die zusätzliche reine Kultur-Datenprüfung bestand 827 Assertions mit 149 Osterfällen, 130 Adventfällen, 34 Originalhashes und 13 abgewiesenen Fehlmutationen. Die fehlerhafte westliche Angabe „28. April 2027“ in einer östlichen Primärquelle wird nicht übernommen; westliches Ostern 2027 bleibt am 28. März.

Die neuen Provider-Tests prüfen echte erfasste HTTP-Antworten durch die tatsächlichen Adapter. Ein erfolgreicher Test mit 16 ausgewählten Providerbereichen beweist **keine vollständigen Ferienkalender aller 794 Metadatenbereiche**. Die unabhängige Baumrekonstruktion belegt die Auswahlhierarchie, nicht sämtliche Jahresdaten jedes Kindes. Die zuvor fehlende Prüfung nach der JS-Arbeitszeitprojektion ist durch die neue ODS-Suite ergänzt worden.

## Übergabe an den vorhandenen C#-Testhost

Die Node-Suite kann über `MAGNOLIE_REGIONAL_TIME_SHEETS` genau die **20 tatsächlich erzeugten Desktop-Sheets** ausgeben: **8 positive und 12 negative Fälle**, mit festen Erwartungen und Quellhashbindung. Diese Ausgabe wurde lokal tatsächlich erzeugt und auf vollständige, eindeutige Fälle geprüft.

Der bestehende `TimeSheetExportTests.RunAsync()` liest dieselbe optionale Datei und rendert die Fälle mit `DocumentExportService.CreateTimeSpreadsheet`. Er prüft die tatsächlichen ODS-Datumszellen, `dateHoliday` gegen `date` und vorhandene beziehungsweise fehlende Feiertagsnamen. Kein zusätzlicher Testhost und keine neue Produktarchitektur sind erforderlich. Der Workflow-Verantwortliche erhielt die Reihenfolge: zuerst Node mit der Ausgabevariable, anschließend derselbe bestehende CoreTests-Host mit Filter **`Time sheet`** und derselben Variable.

**Zum Zeitpunkt dieses Reviews:** Node-Syntaxprüfung und Diff-Prüfung bestanden; lokal ist kein .NET verfügbar. Die C#-Erweiterung wurde hier deshalb vorbereitet und statisch gelesen, **nicht lokal ausgeführt**. Ein tatsächlicher C#-Erfolg darf erst aus dem nachfolgenden CI-Lauf übernommen werden.

## Abdeckungsinventur und Produktverträge

`coverage-inventory.json`, `contracts/holiday-country-sources.md` und `contracts/appearance-v1.md` wurden zusätzlich lesend auf Vollständigkeits- und Freigabeaussagen geprüft. Es ergab sich **keine neue überzogene Vollständigkeitsbehauptung**:

- Alle **71 Länder** und ihre Kulturabschnitte bleiben ausdrücklich `complete: false`; das vorhandene Monitoring bleibt offen und grüne CI schließt es nicht automatisch.
- Die Inventurzahlen stimmen mit den gelesenen Daten überein: **1.100 auswählbare Gebiets-/Kalenderbereiche**, darunter **36 amtliche Profile mit 237 Bereichen und 3.028 Zeilen**. Die Dokumentation unterscheidet Bereiche, Schulträger, einzelne Schulen, Kohorten und Arbeitgeberalternativen von vollständig abgedeckten Verwaltungsgebieten.
- Die vier Hashbindungen der Inventur stimmen mit den aktuellen Produktdateien überein. Veröffentlichte Jahrgänge, exakte Ersetzungsabdeckung und positive Einzeldaten werden getrennt ausgewiesen.
- **PT bleibt offen:** Die tatsächlich erfassten Sommerferien beginnen für unterschiedliche Klassenstufen am 6. Juni, 13. Juni beziehungsweise 1. Juli 2026. Die Klassenstufe steht bisher nur im Kommentar; eine Gemeindeauswahl wählt keine exklusive Kohorte. Diese Restlücke ist ausdrücklich im Inventar und im Produktvertrag enthalten.
- Die getrennten CZ-Aufgaben und die polnische Schulferien-Sperre 2026/2027 bleiben erhalten. Nicht erfasste oder blockierte Quellen werden nicht als Beweis fehlender Feiertage behandelt.
- Weitere Kulturgebiete, Gemeinschaftskalender und Jahrgänge bleiben offen; insbesondere ist fehlende Motivfreigabe keine Behauptung, dass dort niemand das Fest begeht.

## Revisionsbindung dieses Reviews

Die letzten 20+20 ODS-Prüfungen und die JSON-Übergabe banden die folgenden Dateien. Der anschließende Hashvergleich aller 17 im Ergebnisbericht gebundenen Dateien zeigte keine Veränderung seit diesem Lauf.

| Datei | SHA-256 |
| --- | --- |
| `magnolie-organizer/web/anwendung.js` | `10c09b96aec9915cbb35251411180cba90f4f9d81de75ee2be3d9689b34659d9` |
| `magnolie-organizer-windows/app/web/anwendung.js` | `287b2f47355c17c496df6aefc0b988469aa0768400897f4a0a4521b8464d72b1` |
| `magnolie-organizer-windows/tests/holiday-regional-time.js` | `3ae290f86cbb5a86fbbfb21341176e0a5f6ec84e0e5b5f8a95b454e957002450` |
| `magnolie-organizer-windows/tests/TimeSheetExportTests.cs` | `14ad33cc08b40078fee547afdc369ca8f4cec14b799ecdb33d91ffc8e2993724` |
| `contracts/holiday-cultural-calendar.json` | `5cdf2f58257aa9fc686d27c85ac2e9399ed95520fb932d7d3ac1a588b8c3edaf` |
| `contracts/holiday-festival-identities.json` | `5bbd8dbc910feaeecb8287877bbddfceade7e05299a1212c8da20010c1ee45aa` |
| `coverage-inventory.json` | `bd375500c90d37347c83a56a287d6f72b7065ee268c23c00aa7a16f9ac041ac8` |

Die Übernahme in das Produkt, vollständige finale CI und installierte Geräte-/GUI-Abnahmen bleiben getrennte Nachweise. Dieses Review bescheinigt weder einen `main`-Merge noch einen Paketrelease, eine installierte Windows-/Linux-GUI oder eine vollständige weltweite Länder-, Regions-, Schul- und Kulturabdeckung. Es wurden keine Remote-Schreibaktionen durchgeführt.
