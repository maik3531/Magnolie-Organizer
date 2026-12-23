# #1386 – Windows-Jahrestage: gleiche Nachholfrist wie Linux (23.12.2026)

Basis `main a4a251c755c5932cd89ffca81baa2ba1d8c39ee0`: Scheduler-Blob b349a0f303ff999500a3ce98dd75c798b80be5a3, Test-Blob 643ad7d2daea2503293e7206f352ca973e8a170f, vom Reviewzweig und main abgeglichen. [Patch](https://github.com/maik3531/Magnolie-Organizer/blob/34522fc1499d5308ad8b4bdbda6a901f5fa34259/patches/open-issue-review-2026-12-05/magnolie-1386-windows-jahrestag-14h.patch), SHA-256 b89a72ab13d4dbace96c8876782c11a6b1714792741da49233122a67f45fedee.

## Befund und Korrektur

Linux `faellige_jahrestage` prüft den jeweiligen lokalen Zeitpunkt, einschließlich genau 14h. Windows `DueAnniversaries` nutzte `AddDue`: vor Fälligkeit keine Anzeige, danach bis 72h nach dem Anlass selbst, auch für Vorlauf. Eigener lokaler Alterscheck für Jahrestage; kein Eingriff in `AddDue`, absolute Alarme, Termin-, Aufgaben-, Dispatch-, Projektions- oder Beleglogik. Vorlauf und Anlasstag getrennt, gleicher bisheriger Schlüssel `jahrestag:<id>@yyyyMMddHHmm:<mode>`; Jahr-1/Jahr/Jahr+1 unverändert. Linux verwendet lokale Wanduhr; deshalb dieselbe Semantik auch an Zeitumstellungstagen (nicht 14h UTC-Dauer). Die Linux-interne stille Quittung abgelaufener Alarme wird nicht als neue Windows-Quittung eingeführt.

## Ausgeführte Nachweise

- 2016 synthetische Fälle (3 Anlasstage inkl. 31.12. und 01.01., 24 Stunden, 4 Vorläufe, 7 Grenzoffsets). Tatsächliche Python-Linux-Auswahl aus main mit drei Auswahländerungen aus #1383, Parser-/Gruppen-/Text-Doubles; Windows-C#-Zeitbedingungen als Python-Modell mit aus Quellcode ausgelesenen 72/14h. Vorher 1152/2016 Übereinstimmungen, nachher 2016/2016. Eine Mikrosekunde nach 14h ist abgelaufen (C#-Regression verlangt 100ns-Grenze). Jahreswechsel separat vom Linux-Auswahlbug #1383 beurteilt.
- Sommer-/Winterzeit 4/4, gleichzeitig aktivierter Vorlauf/Anlasstag 1/1 (Quellmodell und Linux-Auswahl).
- Original `AddDue`, Termin-/Aufgabenauswahl unverändert; identisches Quittungsformat überprüft. Kein nativer Dispatch ausgeführt.
- Zwei vollständige, SHA-identifizierte Main-Blobs in isolierter Git-Kopie: git apply --check, Anwendung, Rücknahme-Check, diff --check; #1384-Patch (9fd622f5) zusammen in beiden Reihenfolgen anwendbar, Ergebnisbaum in beiden Fällen 9f4e09cbb54748d3872d1c3313339caad6dad7c0 (isolierter Zweidateienbaum).
- C#-Regression im bestehenden AnniversaryReminderTests-Einstieg ergänzt: 2016 Matrixfälle + Schlüssel/Koordinaten, beide Alarmmodi, 4 DST-Fälle, reguläre Termine und Aufgaben bei 15/48/72 Stunden und danach. Keine C#-Kompilierung/Ausführung: .NET-SDK lokal nicht vorhanden; kein vollständiger Checkout oder nativer Windows-/Pakettest. Modellnachweis ist kein C#-Testlauf.

## Codex-Fortsetzung

#1382/#1383 Linux, #1384 Windows-Text separat, #928 Deduplizierung nicht anfassen. Auf aktueller Standardbasis Patch prüfen/anwenden, reguläre Windows CoreTests samt bestehenden Reminder-/Jahrestagsgruppen laufen lassen, danach native Zustellung und vorhandene Belege verifizieren. Issue bis Abnahme offen. Keine Produktänderung auf main, kein Release. Eigene Teilreservierung beendet. Ergänzung zur bisherigen Fortsetzung, nicht Ersatz anderer laufender Reservierungen.
