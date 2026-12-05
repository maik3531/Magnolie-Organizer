# Entwicklungsprüfung des Abnahmeskripts #884

Stand: **05.12.2026**. Öffentliche Quellbasis:
`3f6d93004754bde12389d088ba1ca17c1a8c43c3`.
Geprüft wurde der paketexterne Skriptstand, nicht ein neuer Produktbau.

## Tatsächlich ausgeführt

Auf Linux x64 mit **PowerShell 7.7.0** bestand der abschließende Aufruf:

```powershell
pwsh -NoLogo -NoProfile -File .\magnolie-organizer-windows\tests\package-acceptance\test-acceptance.ps1
```

**78 von 78 Prüfgruppen, 262 Prüfaussagen, null Fehler, Exitcode 0.**
Der Hauptlauf startet zusätzlich den eigenständigen Fixture-Harness als echten
Kindprozess: **24 von 24 synthetischen Fällen bestanden**. Diese 24 Fälle
sind im Ergebnis als `supplementaryFixtureCases` getrennt ausgewiesen.

Dieser öffentliche Bericht fasst die ausgeführten Prüfungen zusammen.
Die vollständigen Laufprotokolle, erzeugten JSON-Nachweise und ihre lokalen
Quellhashlisten bleiben privat und sind nicht Bestandteil des Patches.
Die acht ausführungsrelevanten Skript-/Kandidaten-/Fixturedateien wurden nach
dem abschließenden Lauf anhand ihrer SHA-256-Werte unverändert bestätigt.
Die beigefügten Testskripte ermöglichen die Wiederholung der beschriebenen
Prüfungen; das Ergebnis gehört jeweils zum ausgeführten Quellstand.

| Prüfgebiet | Tatsächlicher Nachweis |
| --- | --- |
| Syntax | PowerShell-Parser für alle fünf PS1-Dateien ohne Fehler. |
| Prozessende | Echte eigene Kindprozesse mit Exit 0, 17 und 2; jeweils eigener Exitcode, stdout/stderr und Abschlussbeleg. |
| Argumente | Leerzeichen im Pfad, leere Argumente, Anführungszeichen, abschließende Backslashes, Umlaute und Shell-Sonderzeichen bleiben unverändert. |
| Zeitlimit | Noch laufender eigener Testprozess bleibt erhalten; Timeout erhält keinen Erfolgsstatus. |
| Vererbte Ausgabe | Eigenes Kind beendet sich, ein Hintergrundprozess hält stdout/stderr offen. Auch diese Wartephase wird innerhalb der Frist abgebrochen. |
| Dateiidentität | Exakte Größe/SHA-256 akzeptiert; abweichende oder ungültige Vorgaben abgewiesen. |
| Archive/Inventar | Traversal, absolute Pfade, Datenstromsyntax, doppelte/kollidierende Namen und Symlinks abgewiesen; fehlende oder manipulierte Nutzdateien scheitern. |
| Vorprüfung | Synthetische READY-/BLOCKED-Berichte einschließlich Exit-17-Probe, Kindcode 2, falscher Sitzung, falscher Geometrie, fehlender Felder und widersprüchlicher Exitcodes. |
| Bedienantworten | Enter/ungültige Antwort bestätigt nichts; B/F/U/A und beendetem Eingabekanal entspricht der festgelegte Status. |
| Ergebnis | `NOT_RUN`, `NOT_TESTED`, `RUNNING`, `BLOCKED`, `ABORTED` und unbekannte Zustände liefern kein vollständiges PASS. |
| Berichte | Mehrfaches atomisches JSON-Ersetzen, aktuelle Markdown-Übersicht und Erhalt der offenen Freigabegrenzen. |
| Testbuch | Exakte Umlaute/Komma, E-Mail-Felder, bekannte/jahreslose Geburtstage, echte Boolean-Werte, eindeutige IDs und korrekte Verknüpfungen. |
| Neustartvergleich | Erhaltene IDs/Fachdaten akzeptiert, neu erzeugte IDs oder geänderte Geburtstagssemantik abgewiesen; andere Metadaten dürfen sich ändern. |
| Ungeeigneter Host | Tatsächlicher Start des vollständigen Einstiegsskripts unter Linux endet mit Exit 2 und `BLOCKED`; kein PASS-Schritt und keine gestarteten Folgeprozesse. |

Die Fixture-Prüfungen belegen außerdem unveränderte gelesene Eingabebytes,
keine Ausgabe beliebiger Buchinhalte, Ablehnung beschädigten UTF-8/JSONs,
Verschlüsselungshüllen und verlinkter Datenpfade.

## Während der Prüfung behobene Skriptfehler

- Ein `$null`-Argument für den Backup-Pfad von `File.Replace` wurde durch
  PowerShell als leere Zeichenfolge gebunden. Der echte zweite Snapshot schlug
  deshalb fehl. Die Verwendung von `NullString` besteht die Schreibgegenprobe.
- Ein parameterloses `WaitForExit()` nach der zeitlich begrenzten Prozesswartezeit
  konnte auf vererbte offene Ausgabeleitungen weiter warten. Ein echter
  synthetischer Reproducer wartete trotz einer Sekunde Frist etwa 2,956 Sekunden.
  Der aktuelle Prozessstarter kopiert beide Ausgabeströme parallel und begrenzt
  deren Abschluss durch die verbleibende Frist; die Gegenprobe besteht.
- Das unabhängige Review ergänzte die Pflicht der vier Installer-eigenen
  Dateien, den genauen Besitzmarker, den ID-Vergleich nach Neustart und das
  Warten auf einen bestätigten GUI-Kindstart vor manuellen Fragen.

Der abschließende erfolgreiche Lauf enthält auch die letzte Änderung auf
asynchrone Dateiströme mit Puffergröße 1 für fortlaufende Ausgabebelege.

## Klare Grenzen

**Kein nativer Windows-, PowerShell-5.1-, WinForms-, WebView2-, Installer- oder
Paketlauf wurde in dieser Skriptentwicklung ausgeführt.** Der Windows-Codepfad
wurde anhand der vorhandenen Quellen und der verwendeten APIs geprüft;
der Hosttest ersetzt seine tatsächliche Ausführung nicht.

Die Kandidatenwerte stammen aus dem bestehenden
[Paketnachweis in #884](https://github.com/maik3531/Magnolie-Organizer/issues/884#issuecomment-7424114423).
Der dort genannte private Quellpin ist über die öffentliche Repository-API
nicht auflösbar. Die vorhandenen UI-Erfolgsmarker und Speicherfeldregeln wurden
am oben genannten öffentlichen Quellstand abgeglichen. Dieser Nachweis
behauptet keinen unabhängigen Binär-/Quellvergleich des privaten Kandidaten;
fehlende Erfolgsmarker scheitern bei dessen späterer Prüfung geschlossen.

Die native READY-Gegenprobe, die konkrete Installation und Bedienabnahme sind
weiterhin auf dem vorbereiteten interaktiven Windows-Testdesktop auszuführen.
Der kontrollierte Update-Zeitkonflikt aus #898 und der dazugehörige SaveACK
werden durch die manuelle VCF-/LDIF-Prüfung nicht bestätigt. Vollständiges
Authenticode und Releasefreigabe bleiben ebenfalls `not-assessed`.

Issue #884 bleibt für diese native Abnahme offen. Der Patch führt keine neue
Paketveröffentlichung aus und erzeugt keinen erneuten Paketbau.
