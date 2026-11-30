# Prüfstand – regionaler Folgepatch #860

Stand: **30. November 2026**. **Die vier Kalenderjobs und beide Jobs der getrennten Repository-Prüfung sind erfolgreich abgeschlossen.** Die vollständige regionale und kulturelle Abdeckung bleibt im Monitoring offen.

## Genau geprüfte Fassung

| Bindung | Wert |
| --- | --- |
| Produktbasis | `8b319a8fa90a59f3124554b5275a3b340b1cdc62` |
| Geprüfter Reviewcommit | `ce1427f4264d6eb5e363526cfcf69b04c569cb6a` |
| Kumulativer Produktpatch | `product-regional-expansion-860.patch` |
| SHA-256 | `8ba24948fc37f95989c742a4d43c7af5ac1074ceb72eaf411268488ea1fc8f2d` |
| Angewendete Produktdateien | 174, einzeln an `product-source-manifest.json` gebunden |
| Integrierter Lauf | [46360249053](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46360249053) |
| Workflow-SHA-256 | `381439dd8105ef2f75462ee8448858479ae71febb399c727f9f73349120b5cb0` |

Der spätere Dokumentationscommit ergänzt die Berichte dieses Laufs. Er ändert
weder den geprüften Produktpatch noch dessen Manifest oder den Workflow.
Der Patch ersetzt den globalen Folgepatch vom 29. November; beide Patches dürfen
nicht nacheinander angewendet werden. Dieser Reviewzweig ist die Patch- und
Nachweisübergabe. Eine Übernahme in Produkt-main oder ein Release erfolgte nicht.

## Tatsächlicher Verlauf mit erhaltenen Fehlerbelegen

| Lauf | Getesteter Commit / Patchanfang | Tatsächliches Ergebnis |
| --- | --- | --- |
| [46353453106](ci/46353453106/summary.json) | `5bf5fa18` / `e8e5cb95` | Desktop fehlgeschlagen: sieben Schritte. Alte Regionsannahmen, fehlende Python-Importabhängigkeit und die alte Japan-Leererwartung; C#-ODS übersprungen. Drei andere Jobs bestanden. |
| [46355605059](ci/46355605059/summary.json) | `33740c1b` / `fc6cb4c7` | Genau ein fehlgeschlagener Schritt: `CoreTests.csproj` fehlte die originale Generatorquelle. Compilerfehler CS0103; 0 ausgeführte C#-ODS-Fälle. Alle übrigen Schritte und drei anderen Jobs bestanden. |
| [46357786627](ci/46357786627/summary.json) | `4e9c7d4d` / `8ba24948` | Vier Kalenderjobs bestanden, einschließlich 20 tatsächlicher C#-ODS-Exporte. Die getrennte Ablageprüfung wies die einzelne Patchdatei wegen ihrer Größe zurück. |
| [46360249053](ci/46360249053/summary.json) | `ce1427f4` / `8ba24948` | Vier Kalenderjobs bestanden, einschließlich der tatsächlich aus allen drei Teilen rekonstruierten Fassung. Getrennte Repository-Prüfung 46360249036 ebenfalls vollständig bestanden. |

Die [Korrekturdokumentation](CI-CORRECTIONS.md) bindet jede Änderung an den
tatsächlichen Fehler. Zwischen dem zweiten und dritten Kandidaten änderte sich
einzig `CoreTests.csproj`: eine zusätzliche Compile-Include-Zeile. Alle vorherigen
173 Dateiinhalte blieben bytegleich. Die 20 ODS-Assertions wurden beibehalten.
Die früheren fehlgeschlagenen Läufe werden weiterhin als fehlgeschlagen geführt.

## Zulässige und erneut geprüfte Lieferung

Der letzte Kandidat liefert denselben Produktpatch als drei vollständige,
geordnete Teilpatches unter 4 MiB. Ihre Verkettung und alle 174 Resultatdateien
bleiben bytegleich. Die 142 ursprünglichen Providerantworten liegen direkt als
unveränderte JSON-Dateien vor. Alle bisherigen Tests und die Repository-Regeln
bleiben erhalten. [Ablagekorrektur und Herkunft](STORAGE-CORRECTION.md) sowie die
[Prüfung des Materialisierers](local/patch-transport-materializer.json) und die
[Anwendungsprüfung](local/patch-transport-application.json) dokumentieren dies.

Die neue Lieferung beginnt auf der sauber geprüften früheren Reviewbasis
`4c011edc`; die problematischen regionalen Zwischencommits sind keine Vorfahren.
Der [Release-storage-Guard 46360249036](storage/46360249036/summary.json) prüft den
vollständigen neu eingeführten Bereich ab Produkt-main. Beide Jobs und alle Schritte bestanden: sechs neu eingeführte Commits, 541 Einträge, keine Verletzung; 66 Unittest-Fälle, 336 Pytest-Fälle und die Windows-Update-Gruppe (1/1) wurden tatsächlich ausgeführt.
Die älteren Prüfzweige bleiben zur Nachvollziehbarkeit erhalten. Ein Guardlauf
ist weder eine Releasefreigabe noch eine Veröffentlichung installierbarer Pakete.

## Automatisierte Ergebnisse der endgültigen Fassung

| Prüfumfang | Ergebnis |
| --- | --- |
| Python-Feiertagsadapter | 97/97 bestanden |
| Tatsächlicher C#-Feiertagshost | 136/136 bestanden |
| C#-Schulgruppenhost | 90/90 bestanden |
| Swift/XCTest auf macOS | 42 bestanden; 1 ausdrücklich optionaler Live-HTTP-Test übersprungen; 0 Fehler |
| Kotlin/JVM | 52/52 bestanden; keine Fehler oder übersprungenen Fälle |
| Windows-Setup und echter Provider | Kompilierte Zustands-/Zustimmungs-/Neustartpfade sowie 20 native Sprachkataloge bestanden; der Host meldet keinen skalaren Gesamtfallzähler |
| Länder- und Regionskataloge | 351/351 Katalogfälle; 182/182 Länderfälle; 110 Setup-Fälle in 20 Sprachen |
| Globaler Kalenderumfang | 244/244 Fälle mit 546 tatsächlichen nativen Antworten und 237 ausdrücklichen amtlichen Bereichen |
| Neue Providerregionen | 78/78 Fälle; 32 Originalantworten für 16 gezielte Bereichswahlen |
| Neue Schulbereiche | 56/56 Fälle; 32 tatsächliche Python-Antworten; kein Live-HTTP in diesem Host |
| Kultur und regionale Trennung | 36 Kultur-/Regionsfälle, 110 bestehende Motivfälle sowie 16 DE-Regionsfälle bestanden |
| Cache, Semantik, MCP und Abdeckung | 188 Cache-, 90 Semantik-, 36 MCP- und 44 Abdeckungsfälle bestanden |
| Tatsächliche ODS-Exporte | 20 Desktop-Projektionen, 20 Python-ODS-Archive und 20 C#-ODS-Archive erfolgreich geprüft; C#-CoreTests-Gruppe 1/1 |
| Vollständiges Handbuch | 170 englische und 170 deutsche Seiten; 20 UI-Sprachen und beide Plattformen; 9 Python-Prüfungen; QR-Bauhash unverändert |

Die Testzahlen bezeichnen jeweils den angegebenen Prüfumfang. Sie werden nicht
zu einer vermeintlichen Zahl vollständig geprüfter Länder oder einer Zahl
unabhängiger Quellen zusammengerechnet. Die C#-Providerhosts laufen mit den
echten Produktmethoden unter .NET auf Linux; die zusätzliche Windows-Setup-Prüfung
läuft auf Windows. Kotlin/JVM ist keine Android-Geräteprüfung. Swift/XCTest ist
keine Abnahme eines installierten macOS-Bündels.

### Regionaler Export und unabhängige Festtagsregeln

Der neue Exportnachweis erzeugt 20 Nutzlasten aus den beiden vollständigen
Desktop-Oberflächen: acht positive und zwölf negative Fälle. Die Matrix kombiniert belegte Kalenderfälle mit benannten synthetischen Gegenproben für die Gebietshierarchie. Er prüft belegte
Elternzuordnungen, lokale Abgrenzungen, eine leere Regionswahl und die Trennung
von Schulferien und gesetzlichen Feiertagen. Dieselben Nutzlasten werden in den
ursprünglichen Python- und C#-Exportern zu echten ODS-Archiven verarbeitet.
Geprüft werden Datum, Feiertags-Zellenstil und das korrekte Vorhandensein oder
Fehlen des Feiertagsnamens. Die gespeicherten Ursprungszeilen werden durch die
Projektion nicht verändert.

Die Kulturprüfungen benutzen die vollständigen Desktop-Skripte mit tatsächlichen
Einstellungsereignissen und dem vorhandenen Kalenderrenderer im Testhost.
Advent ohne Feiertagsdatensatz, ein Kalenderdatensatz ohne Motivfreigabe,
abweichende Ostertermine, regionale Positiv-/Negativfälle und gleichzeitige
berechtigte Motive bleiben getrennte Prüfungen. Festmotive und Schulferien
erzeugen keinen gesetzlichen Sollzeitabzug. Diese Prüfungen belegen die
ausdrücklich enthaltenen Regeln; sie bescheinigen keine weltweit vollständige
Liste von Bräuchen.

## Quellen, Identität und unabhängige Gegenprüfung

Der öffentliche Quellenprüfer rekonstruiert den globalen Ausgangskatalog aus
der erhaltenen Vorgängerfassung, integriert die drei getrennten Quellshards
und materialisiert ausschließlich ausdrücklich belegte Public-Elternzuordnungen.
Schulferien und vollständige Coveragejahre werden nicht dadurch vererbt.
Sechs öffentliche Unterprüfungen kontrollieren Fakten, Zuordnungen, negative
Mutationen und Neuaufbau. Alle 142 unter ODbL erhaltenen ursprünglichen
Providerantworten werden erneut anhand ihrer Bytes und Prüfsummen geprüft.

Die lokalen Primärquellenprüfungen einschließlich ursprünglicher amtlicher und
kirchlicher HTML-/PDF-/Kalenderdateien stehen in den jeweiligen Quellberichten.
Diese fremden Originaldateien werden hier nicht vollständig veröffentlicht.
Die öffentliche CI unterscheidet daher die erneute Prüfung der normalisierten
Fakten und Quellenmetadaten von der lokalen Prüfung dieser Originalbytes.
Die [unabhängige Vorprüfung](INDEPENDENT-REVIEW.md) dokumentiert ihre damaligen
Ergebnisse und Grenzen; der neuere CI-Bericht ergänzt den tatsächlichen
nativen Nachweis.

Die [Vorwärts-/Rückwärtsprüfung](local/patch-roundtrip-coretests.json) wendet den
endgültigen Patch in einem separaten Git-Index an, vergleicht alle 174 erzeugten
Dateihashes und stellt anschließend den exakten Basistree wieder her.
Jeder der vier CI-Jobs vergleicht seinen angewendeten Dateisatz erneut mit dem
Manifest des unveränderlichen Reviewcommits. Die vier ursprünglichen
Artefakt-ZIP-Prüfsummen und ihre extrahierten Dateien werden unabhängig
abgeglichen. Eine weitere unabhängige Leseprüfung bestätigte alle vier Original-ZIPs, sämtliche 99 entpackten Dateien, alle vier 174er-Quellenmaps, die vier tatsächlich ausgeführten Materialisierungen und die konkreten Testzahlen gegen die Originalprotokolle. Der getrennte grüne Guard wurde zusätzlich gegen seinen vollständigen Basisbericht und beide Originalprotokolle geprüft.

Der kompakte [abschließende CI-Bericht](ci/46360249053/summary.json) enthält die
genauen Job-/Artefaktlinks, Prüfsummen, tatsächlichen Ergebnisse und Grenzen.
Die API nennt auch Ablaufdaten für die vollständigen GitHub-Artefakte; deren
Verfügbarkeit wird nicht als unbegrenzt zugesagt. Die kompakten Nachweise aller
vier Läufe bleiben im Reviewzweig erhalten.

## Offene Abdeckung und fortlaufendes Monitoring

Die [Abdeckungsinventur](../coverage-inventory.json) umfasst 71 auswählbare
Länder, 1.100 ausdrückliche Regions-/Kalenderbereiche und 20 UI-Sprachen.
**Alle 71 Länder und ihre kulturelle Abdeckung bleiben für den erweiterten
Vollständigkeitsauftrag offen.** Verwaltungsgebiete, einzelne Schulen,
Schulträger, Klassenstufen und Beschäftigungskalender sind unterschiedliche
Geltungsbereiche. Ihre Anzahl bescheinigt keine vollständige Landesabdeckung.

Die vorhandene stündliche Automation **„Magnolie-Code weiter prüfen“** führt
die beauftragten Lücken weiter, bis sie belegt umgesetzt und mehrfach geprüft
sind. Ein grüner endlicher CI-Lauf schließt die Inventur nicht und aktiviert
keine vorzeitige Pausenregel. Konkrete offene Punkte sind insbesondere:

- Portugal: exklusive Klassenstufenwahl für die unterschiedlichen belegten
  Sommerferienanfänge; eine reine Ortswahl löst diese Zuordnung nicht.
- Polen: die bestehende Sperre für Schulabrufe 2026/2027 beibehalten und die
  gesonderte Providerkorrektur mit dem zuständigen Arbeitslauf abstimmen.
- Tschechien: ausdrückliche Distriktwahl und die bereits gemeldeten abweichenden
  Herbstferiendaten im getrennten Providerumfang weiterverfolgen.
- Weitere nicht belegte Regionen, Träger, Schultypen, Veröffentlichungsjahre
  und kulturelle Regeln mit Quelle, Status und konkretem nächstem Schritt führen.
- Installierte GUI-/Geräteabnahme und spätere Produktübernahme gesondert abnehmen.

Fehlende Daten bedeuten nicht „keine Ferien“; eine fehlende Kulturregel sagt
nichts darüber aus, was einzelne Menschen feiern. Der nächste Arbeitslauf liest
vor Änderungen den frischen main-Stand, den letzten #860-Handoff, die vorhandene
Codex-Koordination und die genaue Patchbasis. Der Lieferweg bleibt das bestehende
Issue #860; kein neuer Vorgang, kein eigener Produkt-main-Merge und kein Release.
