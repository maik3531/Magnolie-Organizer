# Testabdeckung

Die portablen CoreTests verwenden einen kleinen eigenen Gruppen-Runner ohne zusätzliches Testframework. Er prüft AtomicStore einschließlich Abbruch/Recovery, Verschlüsselungs-Goldens und Manipulation, Gesamtarchive, ICS/VCF/LDIF/Claws/Lotus einschließlich Thunderbird-Fixtures, ODS, Windows Contacts, Graph/OAuth/Token, Reminder einschließlich Neustart/Kennwort/DST, Tray und Magnolienbaum einschließlich echtem Loopback-Netzwerk.

## Normal

```powershell
dotnet restore --locked-mode
dotnet run --project tests/CoreTests.csproj -c Release --no-restore
bun install --frozen-lockfile
bun run test
dotnet build MagnolieOrganizer.Windows.csproj -c Release --no-restore
```

`tests/run.js` liest die kanonische Version einmal aus `Directory.Build.props`
und übergibt Version und daraus gebildeten Installernamen an Handbuch- und
Release-Audit. Der Audit führt mit PowerShell echte Abbruch-, Rollback- und
XML-Duplikatprüfungen aus; ohne PowerShell prüft er dieselben Invarianten statisch.

## Gezielter Wiederanlauf

```powershell
bun run test --only recurrence-worker.js
dotnet run --project tests/CoreTests.csproj -c Release --no-restore -- --only "Windows-Update / Manifest / Download / Installation"
```

Nach `--only` einen oder mehrere vollständige Programmpfade aus der Web-Testliste
oder CoreTests-Gruppennamen aus dem Protokoll angeben, jeweils als eigenes
Argument. Groß-/Kleinschreibung und Leerzeichen zählen. Die Ausführung folgt
der Registrierungsreihenfolge. Leere, unbekannte, doppelte, mehrdeutige oder
auf diesem Host nicht verfügbare Auswahlen scheitern vor dem ersten Test.
Auch die Webprogramme müssen vorhanden sein; je nach Programm sind Linux-Quellen
oder PowerShell 7 erforderlich.

`TARGETED` am Start und in der Summenzeile kennzeichnet die Teilprüfung.
Exitcode 0 gilt nur für die Auswahl. Für einen vollständigen Lauf die Befehle
unter „Normal“ verwenden. Ohne `--only` bleibt der CoreTests-Teilstringfilter
erhalten; separate Hostmodi lassen sich damit nicht auswählen.

## Release-Audit: Funktion und Integration

Die 37 funktionalen CoreTests-Gruppen sind von bereits veröffentlichten Dateien
unabhängig. Die Gruppe `Release-Audit` prüft denselben strikten Validator mit
temporären synthetischen Installerdaten, Manifest, Buildrecord und beiden
Prüfsummenlisten. Positive und gezielt beschädigte Fixtures prüfen Versionen,
URLs, Hashes, Byteanzahl, Pflichtfelder, Duplikate und fehlende Dateien/Einträge.
Die Variablen `MAGNOLIE_SOURCE_ARCHIVE_TEST` und `MAGNOLIE_RELEASE_BUILD_TEST`
überspringen diese Gruppe nicht.

Die Prüfung der tatsächlichen Veröffentlichungswurzel bleibt ein separater,
verpflichtender Release-Integration-Gate, nicht Teil des Vorab-Unit-Gates:

```powershell
dotnet run --project tests/CoreTests.csproj -c Release --no-restore -- --published-release-audit
dotnet run --project tests/CoreTests.csproj -c Release --no-restore -- --published-release-audit "C:\release-candidate"
```

Ohne Pfad wird die Wurzel mit `update.xml` über `MAGNOLIE_TEST_SOURCE_ROOT`,
sonst CWD und Build-Ausgabepfad gefunden. Ein expliziter Pfad bezeichnet exakt
die zu prüfende Wurzel. Erfolg liefert Exitcode 0, jeder Auditfehler Exitcode 1,
ungültige CLI-Argumentanzahl Exitcode 2. Der Audit liest nur, führt keinen
Installer aus und verändert keine Manifeste, Prüfsummen oder Artefakte.

Dieser Integrationscheck ist zusätzlich zum bestehenden Produktionsprozess
`release_gate` mit Hashbindung und Benutzerfreigabe auszuführen, sobald eine
konsistente Kandidatenwurzel vorliegt, und an der veröffentlichten Wurzel zu
wiederholen. Ein grüner funktionaler Lauf ersetzt weder diesen Audit noch die
Benutzerfreigabe oder einen echten Windows-Lauf. Produktions-Releaseskripte
werden durch diese Testtrennung nicht geändert.

Bekannter historischer Integrationsblocker: Die veröffentlichte Fassung 2.0.17
nennt in `update.xml` den Windows-SHA `5f28cdfdd557ba5071a9b76c0cf53958dcc2b14779d79e5e19642aa5d67700d5`,
während Root-Installer, Buildrecord und Windows-Prüfsummenliste
`ffd4a770a78b403edeb16c89674079e27d5ba155b4a4f716062e439293a35640` bestätigen.
Der explizite Audit muss dies weiterhin ablehnen. Alte Benutzerartefakte und
`update.xml` bleiben unverändert; eine neue Fassung benötigt Benutzerfreigabe.

## Windows UI

Der UI-Test benötigt Windows, eine interaktive Desktop-Sitzung und WebView2. Auf Linux wird das Windows-Ziel nur gebaut; ausgeführt wird der Test dort nicht. `vm/StartTest.ps1` schreibt zusätzlich `ReminderTestCodes`, `RecoveryTestCodes` und die zugehörigen Bestanden-Felder in `vm-result.json`.

Vor einem Oberflächenlauf prüft der paketexterne Prüfer aus #884 die
Interaktivität und die tatsächlich erreichbare WinForms-Clientfläche. Er läuft
unter Windows x64 mit dem .NET-8-SDK und im selben Konto, derselben Sitzung und
demselben Desktop wie der anschließende Test. Ein vorheriger Lauf in einer
anderen SSH-, Administrator- oder RDP-Sitzung gilt dafür nicht als Nachweis.
Der Prüfer wird separat aus der Quelle gebaut; er verändert weder den
Installer noch die installierte Anwendung.

Nur die Umgebung prüfen; der Zielordner muss bereits existieren, die
Berichtsdatei muss für jeden Lauf neu sein. Vorhandene Berichte werden nicht
überschrieben:

```powershell
dotnet run --project tests/gui-preflight/GuiPreflight.csproj -c Release -- --report C:\Magnolie-Test\gui-preflight-environment.json
```

Eine bereits gebaute oder installierte Anwendung nach erfolgreicher Vorprüfung
im selben Kontext starten:

```powershell
dotnet run --project tests/gui-preflight/GuiPreflight.csproj -c Release -- --report C:\Magnolie-Test\gui-preflight-ui.json --run "C:\Magnolie-Test\Magnolie Organizer.exe" --ui-self-test
```

Für einen vorhandenen paketexternen Organizer-/Handbuchprüfer wird nach
`--run` dessen vollständiger EXE-Pfad mit seinen Argumenten angegeben. Alle
Argumente nach `--run` gehören zum gestarteten Prozess; sie werden ohne Shell
weitergereicht. Die Vorprüfung wechselt keine Sitzung, erhöht keine Rechte und
ändert keine Anzeige- oder Profileinstellungen.

| Befund | Exitcode ohne gestarteten Test | Bedeutung |
| --- | ---: | --- |
| `READY` | 0 | Die geprüften GUI-Voraussetzungen sind erfüllt. |
| `BLOCKED` | 2 | Der Kontext ist für den GUI-Lauf ungeeignet; der Test wird nicht gestartet. |
| `ERROR` | 1 | Die Vorprüfung konnte keinen verlässlichen Befund liefern. |

Bei `--run` wird nach `READY` der Exitcode des gestarteten Tests weitergegeben.
Kann der Vorprüfbericht nicht geschrieben werden, lautet der Wrapper-Exitcode
stattdessen 1; ein bereits gestarteter Prozess wird trotzdem abgewartet.
Der JSON-Bericht hält Phase und Testergebnis auseinander; ein
Exitcode allein unterscheidet einen blockierten Start deshalb nicht von einem
gleichlautenden Testfehler. `guiAcceptance` bleibt in jedem Vorprüfbericht
`not-assessed`: Weder `READY` noch ein reiner Geometrienachweis ersetzt
WebView2-, Handbuch-, Fensterschluss- oder installierte Paketprüfungen. Auch bei
einem blockierten Lauf bleiben diese Abnahmen offen. Die vorhandene
Größenanforderung von mindestens 1200 × 700 Clientpixeln bleibt bestehen. Sie
muss nach der HWND-Erzeugung erreicht werden und mit dem gemessenen
Fensterrahmen in die Arbeitsfläche des ausgewählten Monitors passen. Eine
virtuelle Gesamtfläche mehrerer kleiner Monitore reicht dafür nicht.

Die Messform wird nicht angezeigt. Die Vorprüfung belegt weder einen entsperrten Desktop
noch eine über den gesamten Test verbundene RDP-Sitzung. Nach Änderungen des
Desktopkontexts ist sie im tatsächlichen Testkontext erneut auszuführen.
Jeder Befund steht zusätzlich als `MAGNOLIE_GUI_PREFLIGHT`-JSON-Zeile in der
Konsolenausgabe; damit bleibt er auch nach dem Aufräumen des Baustagings im
Bauprotokoll erhalten.

Die plattformneutralen Entscheidungs- und Startpfade lassen sich ohne Windows,
WebView2 oder Produktprofil prüfen:

```powershell
dotnet run --project tests/gui-preflight/policy-tests/GuiPreflightPolicyTests.csproj -c Release
```

Diese Tests verwenden synthetische Desktopmessungen und ersetzen keinen
nativen HWND-Nachweis. Der getrennte CI-Job `gui-preflight` führt zusätzlich
die echte WinForms-Messung unter Windows aus. Ein dort erwarteter
`BLOCKED`-Befund bestätigt die Vorprüfung, nicht die Eignung des CI-Desktops
für eine Paketabnahme. Betriebssystem, .NET-/WinForms-Version und Architektur
stehen im nativen Bericht; die anschließende Anwendung prüft weiterhin ihre
eigenen tatsächlichen Fenstergrößen.

`build/Build.ps1` führt im regulären Windows-Bau aus dem entpackten ZIP
`--self-test` und `--ui-self-test` aus, im offiziellen Bau zusätzlich
`--packaging-self-test`. Der Bau wartet auf den tatsächlichen Prozess-Exitcode.
Den UI-Test startet die paketexterne Vorprüfung; ein blockierter oder
fehlerhafter Vorlauf stoppt den regulären Windows-Bau ohne GUI-PASS. Der
UI-Test verwendet ein temporäres `%LOCALAPPDATA%`, startet im Tray verborgen,
hält das MainForm-HWND über wiederholtes Hide/Restore stabil, rauchtestet DWM
und bereitet eine native NotifyIcon-Benachrichtigung ohne eigene Popup-Form vor.

Die Windows-CI führt auf dem Baurechner zuerst
`tests/dictionary-preflight/Invoke-Preflight.ps1` aus. Die Probe verwendet
dieselbe Windows-Rechtschreibprüfung wie der Organizer und prüft das Wort
„Haus“. `READY` (0) protokolliert das gewählte deutsche Wörterbuch.
`BLOCKED` (2) bedeutet, dass Windows für keine der geprüften deutschen
Sprachkennungen ein Wörterbuch anbietet. Nur der unsignierte Transportbau
darf dann mit einer Warnung fortfahren. `ERROR` (1), etwa bei einem
Providerfehler oder abgelehntem Testwort, stoppt auch den Transportbau.
Beim allgemeinen Selbsttest stehen der ZIP-Hash, der Aufruf und der
tatsächliche Prozess-Exitcode im Bauprotokoll. Die VM schreibt den
Exitcode in `vm-result.json` und meldet bei einem Fehlschlag einen Fehler.

Der gehostete CI-Aufruf `-HostedTransport` prüft das Quellarchiv, die Kern-
und Webtests und den Paketinhalt, führt aber keine Anwendungsselbsttests aus.
Er erzeugt nur ein unsigniertes, nicht hochgeladenes ZIP. Das ZIP enthält wie
der Linux-Cross-Bau `WINDOWS-RUNTIME-UNVERIFIED.txt` mit `artifactTrust=UNSIGNED`;
seine Laufzeitprüfung steht aus. `-HostedTransport` kann weder signieren noch
einen Installer erzeugen. Der Installer heißt im offiziellen und Cross-Modus
stets `Magnolie-Organizer-Windows-<version>-Setup-x64.exe`; der Audit schließt
einen `-UNSIGNED`-Ausgabenamen aus. Authenticode, Zeitstempel und native Abnahme
bleiben für offizielle Ausgaben erforderlich.

## Last

Ohne Variable läuft eine kleine CI-Menge von 500 Datensätzen. Die vollständige Freigabeprüfung verwendet 30.000 Datensätze und harte Laufzeitgrenzen für Lotus-Import sowie Gesamtarchiv-Erzeugen/-Lesen.

```powershell
$env:MAGNOLIE_STRESS_COUNT=30000
dotnet run --project tests/CoreTests.csproj -c Release --no-restore
```
