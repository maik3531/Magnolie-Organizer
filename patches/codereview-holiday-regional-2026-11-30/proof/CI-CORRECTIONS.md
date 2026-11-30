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
