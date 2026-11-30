# Korrekturen nach dem ersten regionalen CI-Lauf

Der erste Lauf [46353453106](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46353453106)
auf `5bf5fa182b8c909f8af6a6fc2e187e480e876b97` prüft den Patch
`e8e5cb9591904ebadcad5230807bd754c845eca3b19a0d986d54629e69a46039`.
Die drei nativen Jobs bestanden; der Desktopjob meldete Fehler in bestehenden
Prüfungen und im gemeinsamen Kalenderprüfschritt. Dieser Lauf wird nicht als
endgültiger erfolgreicher Nachweis ausgegeben.

## Reproduzierte alte Regionsannahmen

Italien und Spanien besitzen nun tatsächlich auswählbare Gebiete. Ein leerer
Regionswert ist keine schulische Abruf-/Vollständigkeitszusage. Frühere Tests
behandelten die beiden Länder dagegen als ohne auswählbare Untergliederung.

- Cache, MCP und Abdeckungsvertrag verwenden für positive regionale Schulabrufe
  die wirklichen Codes `IT-TR-BZ` und `ES-MD`. Die ursprünglichen Warn-, Cache-,
  Lösch-, SaveACK- und verspäteten-Antwort-Prüfungen bleiben erhalten. Neue
  Gegenproben schützen die leere Auswahl ausdrücklich. Lokal: 188/188, 36/36
  und 44/44.
- Die Semantikprüfung erhält bereits gespeicherte regionale Zeilen als
  qualifizierte Information bei leerer Wahl. Anschließend prüft sie die
  tatsächliche Regionsauswahl und erneuten Abruf, Kalender, Minikalender,
  Agenda, Planer/HTML/ODS-Nutzlast, Arbeitszeit und erneutes Öffnen. Lokal 90/90.
- Der Einrichtungs-/Sprachtest schützt die bisherigen 51 DACH-Paare weiterhin
  ausdrücklich und vergleicht alle 794 neuen Gebiete zwischen Vertragsdaten,
  C# und Python. Der alte Parser für ein ausschließlich statisches 51er-Array
  wurde an die tatsächliche generierte Ergänzung angepasst. Fremde Länder,
  Beschäftigungskalender und fehlende ausdrückliche Ferienzustimmung bleiben
  Gegenproben. Lokal 99 Vorprüfungen; der vollständige Gettextlauf bleibt CI.

Diese Korrekturen verändern keine Produktlogik, Feiertagsdaten, regionalen
Geltungen oder Kulturregeln. Die zusätzlichen Gegenfälle schwächen keine
Erhaltungs-/Löschgrenze ab. Die abschließende neue Patchrevision benötigt
einen eigenen vollständig ausgeführten Vier-Job-Nachweis.

## Native Python-Exportvoraussetzung

Der neue ODS-Test lädt den tatsächlichen vollständigen Python-Organizer. Dessen
KDE-Modul benötigt bereits beim Import die bestehende Laufzeitabhängigkeit
`cryptography`. Der erste Workflow installierte sie erst im nachfolgenden
Handbuchschritt. Ein sauberer lokaler Python-Import ohne Drittanbieterpakete
reproduziert `ModuleNotFoundError: No module named 'cryptography'`.
Die Abhängigkeit wird im korrigierten Workflow vor dem neuen Exporttest
installiert; der vollständige Handbuchschritt bleibt erhalten. Das abgeschlossene CI-Protokoll bestätigt genau diesen Fehler im tatsächlichen
nativen Import. Der C#-ODS-Schritt wurde dadurch übersprungen und gilt im ersten
Lauf ausdrücklich als nicht ausgeführt; der zweite Lauf muss beide echten Exporte prüfen.

Der Desktopjob erhält 45 statt 30 Minuten Gesamtbudget für den erweiterten
Prüfumfang einschließlich echter nativer Exporte und unverändert vollständigem
Handbuch. Einzelne Schrittlimits und alle übrigen Joblimits bleiben erhalten.

## Japan: öffentliche Daten und Schulferien getrennt prüfen

Der tatsächliche C#-Host kompilierte ohne Fehler und bestand 134 von 135 Fällen.
Sein einziger Fehler war eine alte Leer-Erwartung für sämtliche Japan-Daten 2028.
Die neue Yokohama-Ergänzung enthält aber zwei belegte Schulintervalle.
Der bestehende Public-Test fragt jetzt ausdrücklich ohne Schuloptin ab und
muss weiter 0 Einträge, 0 Coverage und 0 HTTP ergeben. Ein separater neuer Fall
prüft die Länderinformation und den ausdrücklichen Yokohama-Schulbereich:
26.12.2027–06.01.2028 und 26.03.2028–31.03.2028, ausschließlich School/FullDay,
nicht landesweit, keine Public-/School-Jahresfreigabe. Der Optout bleibt leer.
Die echte Python-Gegenprobe bestand 4/4; C# umfasst dadurch 136 Fälle und muss
auf der endgültigen Revision tatsächlich ausgeführt werden.

## Erhaltene erfolgreiche Belege des ersten Laufs

Swift: 42 bestanden plus 1 optionaler Live-HTTP-Skip, Kotlin: 52/52 und Windows-Setup
bestanden. Desktop-Teilnachweise: Global 244, Provider 78, Kultur 36, Schule 56,
Python 97, C#-Schulgruppen 90/90; vollständiges Handbuch: 170 englische und 170 deutsche
Seiten in 20 UI-Sprachen/beiden Plattformen, neun Katalogtests und identischer
QR-Bauhash. Diese Teilbelege machen den fehlgeschlagenen Gesamtlauf nicht grün.
Die neue Revision wird vollständig erneut an ihren eigenen Patch-/Dateihashes
gemessen. Lauf 1: sieben fehlgeschlagene Desktopschritte, C#-ODS übersprungen.

## Zweiter Lauf: fehlende Generatorquelle im bestehenden C#-Testprojekt

Der zweite Lauf [46355605059](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46355605059)
prüft Reviewcommit `33740c1bdfe208fbb4d5de702e98c29e23dd1b6e` und Patch
`fc6cb4c7bf9e36f4e36923ba34165f9c76b0ca36f1dfb03d38c823b3b532125e`.
Er hat genau einen fehlgeschlagenen Schritt: den erstmals erreichten echten
C#-ODS-Test. Alle anderen Desktop-Schritte sowie Swift, Kotlin und Windows-Setup
bestanden. Das tatsächliche Protokoll meldet am 30.11.2026 um 04:57:58 UTC:

```text
FirstRunSetupState.cs(275,13): error CS0103: The name 'OfficialHolidayCatalogData' does not exist in the current context [.../tests/CoreTests.csproj]
The build failed.
```

`CoreTests.csproj` kompiliert den tatsächlichen `FirstRunSetupState.cs`, dessen
Regionsprüfung nun die generierten Providergebiete verwendet. Die zugehörige
Datei `OfficialHolidayCatalogData.Generated.cs` fehlte in diesem Testprojekt.
Der getrennte native Windows-Setup-Host hatte sie bereits korrekt eingebunden.
Die C#-ODS-Fälle wurden in diesem zweiten Lauf deshalb noch nicht ausgeführt.

Die Korrektur ergänzt genau eine `Compile Include`-Zeile direkt neben
`FirstRunSetupState.cs`. Drei getrennte statische Prüfungen bestätigen den
fehlenden Typbezug, die eigenständige Generatorquelle und unveränderte
Assertions. Der Test ruft weiterhin den ursprünglichen
`DocumentExportService.CreateTimeSpreadsheet` auf und prüft alle 20 tatsächlichen
Desktop-Projektionen als ODS-Archive. Ein erfolgreicher Compiler-/ODS-Lauf steht
für die korrigierte Fassung noch aus.

Neuer kumulativer Patch:
`8ba24948fc37f95989c742a4d43c7af5ac1074ceb72eaf411268488ea1fc8f2d`,
174 Produktdateien. Die bisherigen 173 Dateiinhalte sind gegenüber dem zweiten
Lauf bytegleich; hinzu kommt ausschließlich die Korrektur von `CoreTests.csproj`.
Vorwärts-/Rückwärtsanwendung und alle 174 Dateihashes sind in
[`local/patch-roundtrip-coretests.json`](local/patch-roundtrip-coretests.json)
gebunden. Die Belege beider älteren Läufe behalten jeweils ihre ursprüngliche
Commit-, Patch- und Dateibindung.


## Abschließender Nachweis der korrigierten Fassung

Kalenderlauf [46357786627](ci/46357786627/summary.json) führte erstmals alle vier
Jobs erfolgreich aus, einschließlich der 20 tatsächlichen C#-ODS-Archive und
136/136 C#-Providerfälle. Die getrennte Ablageprüfung wies jedoch die einzelne
8-MB-Patchdatei zurück. Die [Ablagekorrektur](STORAGE-CORRECTION.md) erhält sämtliche
Produktbytes und führt eine saubere Branchbasis, vollständige Teilpatches sowie
direkte Original-JSON-Dateien ein.

Auf der endgültigen Lieferfassung `ce1427f4264d6eb5e363526cfcf69b04c569cb6a`
bestanden [Kalenderlauf 46360249053](ci/46360249053/summary.json) und
[Repository-Prüfung 46360249036](storage/46360249036/summary.json) vollständig.
Alle vier Kalenderjobs rekonstruierten den identischen Gesamtpatch und
bestätigten alle 174 Dateihashes. Je 20 tatsächliche Python-/C#-ODS-Archive,
136 C#-Providerfälle und 90 C#-Schulgruppenfälle wurden erfolgreich geprüft.
Die vorher dokumentierten ausstehenden Compiler-/ODS-Prüfungen dieser konkreten
Fassung sind damit ausgeführt. Die gesamte Länder-/Regions-/Kulturabdeckung
bleibt gemäß Nutzerauftrag im Monitoring offen.
