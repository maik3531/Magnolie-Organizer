# Regionale Kalenderergänzung CA / AU / NZ / US — #860

Stand: 30. November 2026. Dieses Paket erweitert die geprüfte 71-Länder-Fassung mit konkreten, positiv belegten Schulkalenderdaten. Der vier Länder umfassende Shard enthält vollständige CA-/AU-/NZ-/US-Profile einschließlich ihrer unverändert erhaltenen Ausgangseinträge. Die gemeinsame Produktintegration gehört zum übergeordneten Review; dieses Quellenpaket allein führt keine Produktinstallation, Veröffentlichung oder native Anwendung aus.

## Ergebnis und belegter Umfang

| Land | Neue auswählbare Schulbereiche | Neue Fakten | Kompatible Kopien vorhandener Ferien | Inhalt |
| --- | ---: | ---: | ---: | --- |
| Kanada | 89 | 1.019 | 0 | Benannte Schulträger, Schulen und Klassenstufen aus allen 13 Provinzen/Territorien; darunter 46 einzelne Nunavut-Schulen und 20 getrennte Yukon-Bereiche |
| Australien | 5 | 84 | 12 | ACT neu eintretende/fortsetzende Schüler, eigener Gunbalanya-Kalender, Tasmanien K–10 Nord/Süd; veröffentlichte Standardferien bis 2028, Tasmanien bis 2027 |
| Neuseeland | 0 | 6 | 0 | Drei feste Ministeriumsferien und drei Unterrichtsbeginn-Marken für 2028 in den bestehenden Kalenderbereichen |
| USA | 8 | 123 | 0 | Vier NYCPS-Schulgruppen, Chicago K–12/Vorschule, regulärer HIDOE-Kalender Hawaiʻi und LAUSD |
| **Gesamt** | **102** | **1.232** | **12** | **51 zusätzliche amtliche Quellen; 1.244 zusätzliche Katalogzeilen** |

Die 1.232 neuen Fakten bestehen aus 1.029 Schulabwesenheiten, 113 Unterrichtsbeginn-Marken und 90 Unterrichtsende-Marken. 31 der Schulabwesenheiten sind ausdrücklich `PartDay`. Die zwölf Kopien übernehmen ausschließlich bereits belegte gemeinsame ACT-/Tasmanien-Schulferien in die ausdrücklich kompatiblen neuen Schülergruppen. Gunbalanya erhält keine Standard-NT-Ferien.

Die neuen kanadischen Daten beziehen sich auf 2026/27; Vancouver enthält zusätzlich das veröffentlichte 2027/28. Chicago und Hawaiʻi enthalten beide Schuljahre. NYCPS und LAUSD enthalten das tatsächlich geprüfte 2026/27. Ein nicht in diesem Paket geprüfter Folgejahrgang wird nicht als unveröffentlicht behauptet. Einzelne australische Sommerintervalle reichen aufgrund der veröffentlichten Rückkehrdaten bis Anfang 2029; das ist keine vollständige 2029-Abdeckung.

## Integration und Grenzen

`holiday-official-catalog.anglophone-regional.json` enthält Schema 2 und genau die Profile `CA`, `AU`, `NZ`, `US`. Diese Profile können die entsprechenden Profile der unveränderten globalen Ausgangsbasis ersetzen. Disjunkte, zwischenzeitliche Änderungen anderer Länder bleiben bei der Integration erhalten.

Die Ausgangsdatei ist mit SHA-256 `c34a78429f1fdd8747b5752642831d9921be05dc8f88f86ab52aef5c5e9464b2` gebunden. Der Builder verweigert andere Eingabebytes. Er enthält keine HTTP-Abfragen, extrapoliert keine Feiertage und erhöht keine Vollständigkeitszusage.

`scope-compatibility.json` dokumentiert jeden neuen Bereich, seine Namen und seine öffentliche Elternzuordnung. Neue Bereiche tragen EN-/DE-/FR-Namen; Englisch ist zugleich die örtliche Sprache der englischsprachigen Schulquellen, französische Träger behalten ihre Eigennamen. Orts- und Schulnamen aus indigenen Sprachen werden als Eigennamen erhalten. Eine vollständige Übersetzung aller Hinweise in sämtliche örtlichen Sprachen wird nicht behauptet.

Bei einer ausgewählten kanadischen Schule stammen öffentliche Datumszeilen ausschließlich aus der passenden Provinz/dem passenden Territorium; beim ACT, Gunbalanya und Tasmanien aus dem ausdrücklich benannten kompatiblen Verwaltungsbereich. Die Elternzuordnung gilt ausschließlich für passende öffentliche Datumszeilen. Im Quellen-Shard ist sie zunächst Metadatum: Der gemeinsame Integrationsschritt muss die explizit benannten Eltern in die Regionslisten der passenden öffentlichen Ausgangszeilen projizieren. Ein unveränderter Adapter mit exakter Regionsmitgliedschaft erledigt dies nicht selbst. Diese Projektion muss separat aus dem Shard rekonstruierbar geprüft werden. Sie überträgt keine Schulferien, Beschäftigungsansprüche oder Vollständigkeitsjahre. Québecs allgemeiner `CA-QC`-Elternbereich vereinigt nicht die alternativen arbeitsrechtlichen Karfreitag-/Ostermontag-Kalender.

Alle acht US-Schulbereiche haben `publicParentRegions=[]`. Die im jeweiligen Schulkalender veröffentlichten Schließungen an Feiertagen stehen dort als `School`. Sie behaupten keinen bundesweiten oder einzelstaatlichen Beschäftigungsanspruch und erben insbesondere keine `US-FED`-Zeilen. Der bestehende OPM-Kalender für Bundesbedienstete bleibt separat und unverändert.

**Alle neuen `schoolCoverage`- und `publicCoverage`-Werte sind leere Arrays.** Für bereits vorhandene Bereiche sind die Werte und `publicYears` unverändert. Dass die Dictionaries zusätzliche Schlüssel mit `[]` besitzen, ist keine neue Jahreszertifizierung. `schoolYears` bezeichnet nur Jahre mit dargestellten Fakten. `allowAllRegions=false` und die explizite gegenseitige Ausschließlichkeit verhindern die Vereinigung alternativer Schulgruppen.

### Ferien, Unterrichtsmarken und teilweise freie Tage

Ein ausdrücklich veröffentlichter Ferienzeitraum wird mit seinen veröffentlichten Grenzen übernommen. Wo zwei tatsächliche Schülertermingrenzen vorliegen, beginnt der abgeleitete Zeitraum am Folgetag des letzten Unterrichtstags und endet am Vortag des nächsten Unterrichtstags; dazwischenliegende Wochenenden gehören dazu. Personalbeginn, Leitungsbeginn und Prüfungszeiten werden nicht als Schülerferien behandelt. Nicht belegte Wochenenden außerhalb eines ausdrücklich publizierten Ferienfensters werden nicht automatisch ergänzt.

`BackToSchool` und `EndOfLessons` bleiben reine Datumsmarken. Die 31 `School`/`PartDay`-Zeilen behalten die konkrete Information über frühen Unterrichtsschluss oder teilweise unterrichtsfreie Fortbildungs-/Gesprächstage. Relative Angaben wie „drei Stunden früher“ oder „nur vormittags Unterricht“ begründen keine erfundene absolute `startTime`/`endTime`. Diese Datensätze haben genau ein Datum und einen erklärenden Kommentar. Die Produktintegration muss sie als Information ohne automatischen Abzug eines ganzen oder halben Solltags erhalten; eine Umdeutung in `FullDay` oder `HalfDay` wäre falsch. Die strikte Uhrzeitprüfung öffentlicher zeitgebundener Teilfeiertage bleibt davon getrennt.

## Quellen und Entscheidungen

`sources.json` enthält Quelle, Fundadresse, Abrufzeit, Antwortart, Dateigröße und SHA-256 der tatsächlich gesicherten Antwort. Originale fremde HTML-Seiten, PDFs und Suchantworten werden nicht verteilt. Die veröffentlichten Daten sind Datumsfakten, Zuordnungen, eigene Zusammenfassungen und Belegmetadaten.

49 der 51 neuen Quellen wurden direkt als amtliche HTML-/PDF-Antwort gesichert. Bei PE und NLSchools wurde eine unveränderte indexierte Antwort der amtlichen Seite gesichert: Der direkte PE-Abruf lieferte trotz HTTP 200 eine Browser-Verifikationsseite; NLSchools war direkt nicht abrufbar. Diese Antworten werden nicht als vollständiger Originalseitenabruf ausgewiesen. Die jeweilige Original-Abrufzeit ist unbekannt und bleibt `null`. Es wurde kein Zugangsschutz umgangen.

`SOURCE_REVIEW.md` erklärt die wesentlichen Zuordnungen und verlinkt alle 51 neuen Quellen. `regional-facts.json` enthält die nachprüfbaren positiven Fakten, Ferienableitungen, Bereichsdefinitionen und gezielten Quellenentscheidungen. Insbesondere bleiben folgende Punkte ungeklärt oder bewusst enger begrenzt:

- South Australia: Der 27. Januar 2027 ist zugleich Sommerferienende und Schuljahresbeginn in den amtlichen Angaben. Nur der unstrittige Zeitraum bis 26. Januar wurde ergänzt.
- Vancouver: Der verschiebbare 21. September 2026 ist keine allgemeine Bezirks-Schließzusage.
- Saskatoon: Zwei nur als CDM/Elterngespräch gekennzeichnete Sekundarschultage werden ohne eindeutige Bestätigung nicht zu ganztägigen Ferien.
- Yukon: Widersprüchliche Wochentag-/Datumsangaben werden für die betroffenen Einzeltermine nicht stillschweigend korrigiert.
- NYCPS: Der Wahltag 2026 bleibt Fernunterricht, Prüfungen bleiben schulische Tätigkeit; gruppenspezifische Tage und dreistündig früherer Schluss werden unterschieden.
- Hawaiʻi: Ein noch zuzuordnender Institute Day innerhalb eines Wochenfensters erzeugt keine ganze Ferienwoche. Lokale Planungstage, Holomua und Charter-Schulen bleiben gesondert zu prüfen.

## Wiederholbare Prüfung

Der unveränderte Prüfer importiert weder den Builder noch das private Extraktionsskript. `semantic-oracle.json` enthält 159 separat und ausdrücklich transkribierte positive/negative Quellenfälle. Dazu kommen Erhaltungs-, Auswahl-, Quellbindungs-, Intervall- und Teil­tagsprüfungen sowie zwölf gezielt verfälschte Kataloge, die der Prüfer zurückweisen muss.

```sh
python3 build_catalog.py --base-catalog /path/to/unmodified-global-catalog.json
python3 verify_catalog.py --base-catalog /path/to/unmodified-global-catalog.json --report verification-rerun.json
```

Mit den lokal verfügbaren Originalbelegen kann zusätzlich `--private-captures /path/to/private-captures` verwendet werden. Ohne diese Option prüft der öffentliche Lauf die Metadaten und semantischen Fälle, behauptet aber keine erneute lokale Prüfung der Originaldateibytes. Der öffentliche Lauf benötigt ausschließlich Python-Standardbibliothek und die unveränderte Ausgangsdatei.

Der gespeicherte Lauf in `verification.json` ist bestanden: 159 semantische Fälle, zwölf zurückgewiesene Mutationen, 265 Marker-/Bereichs-Datumskombinationen, 98 überprüfte Intervallableitungen einschließlich kompatibler vorhandener Kopien, 31 PartDay-Zeilen, 51 bestätigte Belegdatei-Prüfsummen und bytegleicher Neuaufbau. Das ist eine unabhängige Auswahlprüfung konkreter Quellenfakten plus umfassende Struktur-/Grenzprüfung, keine zweite vollständige Tatsachenrevision jeder einzelnen Quellenzelle. Der Prüfer stellt keine Live-HTTP-, GUI-, Geräte-, installierte Paket- oder native CI-Abnahme dar; deren Nachweise gehören zur übergeordneten Produktintegration.

## Fortlaufendes Monitoring

`monitoring-gaps.json` übergibt **103 offene Arbeitsdatensätze** an das bestehende #860-Monitoring. Die Bestandsliste umfasst alle 13 kanadischen Provinzen/Territorien, alle acht australischen Standard-Verwaltungsbereiche, die bestehenden neuseeländischen Kalenderwahlen sowie alle 50 US-Staaten, DC und fünf bewohnte Außengebiete. Weitere externe Gebiets-, indigene, religiöse, private und besondere Schulkalender sind ausdrücklich eigene offene Bereiche.

Die Datei unterscheidet konkret ausgewählte Schulen von einer vollständigen Schulträgerliste und benennt Folgejahre, lokale Schließtage, Quellenkonflikte, kulturelle Grenzen und ausstehende Quellenprüfungen. Eine Behörde mit einer ausgewählten Schule gilt dadurch nicht als vollständig abgedeckt. Ein erfolgreicher Generatorlauf schließt keinen dieser Punkte. Abschluss erfordert primär belegte zutreffende Bereiche/Jahre, aufgelöste Konflikte und mindestens zwei unabhängige erfolgreiche Prüfungen; unbekannte Veröffentlichungsstände bleiben offen. Diese Datei selbst aktiviert keine Automation: Sie ist die maschinenlesbare Übergabe an die bereits bestehende Überwachung.
