# Interaktive Windows-Paketabnahme – #884

`Invoke-PackageAcceptance.ps1` führt durch die Bedienabnahme der bereits
gebauten Windows-2.0.31-Pakete. Es prüft die konkreten Paketbytes, verwendet
die vorhandene native GUI-Vorprüfung und protokolliert automatische Prüfungen
und tatsächlich beobachtete Bedienergebnisse getrennt.

**Ein erfolgreicher Skriptlauf bedeutet `FUNCTIONAL_PASS` für den unten
definierten Umfang. Er ist keine vollständige Paket- oder Releasefreigabe.**
Der gezielt verzögerte Update-Rückruf aus #898, die vollständige
Authenticode-Abnahme und die Veröffentlichung bleiben eigene Prüfstufen.

## Festgelegter Kandidat

Die Vorgaben in `candidate-2.0.31.json` stammen aus dem
[Paketnachweis in #884](https://github.com/maik3531/Magnolie-Organizer/issues/884#issuecomment-7424114423).
Der Kandidat wird über Größe und SHA-256 identifiziert; ein gleicher Dateiname
oder eine gleiche Versionsanzeige genügt nicht.

| Datei | Bytes | SHA-256 |
| --- | ---: | --- |
| `Magnolie-Organizer-Windows-2.0.31-Setup-x64.exe` | 177242650 | `b14aa10f90f494fd4bd5ded133c5a5a75e116dd6535f9a31b0e3984b963c5e26` |
| `Magnolie-Organizer-Windows-2.0.31-x64.zip` | 257461492 | `82377ab9aa6db1581e9950b82fdc044fdcd1b144f858ccaf9b592741c82297d9` |

Der im Paketnachweis genannte Quellpin ist
`cd328a1d5432fe198c45d986f960d75ed5f74f7a`; das dort zugeordnete Quell-ZIP hat
SHA-256 `6382230a4572de1ccc91cbd6cac9abc769b7c711aac7cffbee3ff00ade724505`.
Das Skript baut die Pakete nicht neu und benötigt das Quell-ZIP nicht.
Die Quellzuordnung wird aus diesem bestehenden Nachweis übernommen; der
Skriptlauf erstellt keinen zusätzlichen Source-/Binärreproduktionsnachweis.

Für die genaue portable ZIP-Datei ist bereits ein separater
[nativer Packaging-Selbsttest](https://github.com/maik3531/Magnolie-Organizer/issues/884#issuecomment-7428533034)
dokumentiert. Das ersetzt keine Installation oder Bedienung. Dieses Skript
liefert bei einem späteren echten Windows-Lauf einen neuen, zusammenhängenden
Nachweis für beide Anwendungsformen.

## Vorbereitung

Benötigt werden Windows 10/11 x64, eine sichtbare 64-Bit-Konsole mit
Windows PowerShell 5.1 oder PowerShell 7 und ein **bereits vorhandenes frisches,
separates Standard-Testkonto**. Eine entsprechend eingerichtete Test-VM ist
ebenfalls geeignet. Nicht erhöht starten. Die interaktive Sitzung muss während
der Abnahme sichtbar und bedienbar bleiben; ein SSH-/Batchdesktop genügt nicht.

Die Arbeitsfläche muss die native Mindest-Clientfläche von 1200 × 700 zuzüglich
des tatsächlich gemessenen Fensterrahmens tragen. Das Skript ändert weder
Auflösung noch Skalierung. Bei `BLOCKED` in einer geeigneten Testumgebung
erneut beginnen; die Größenassertion im Produkt bleibt bestehen.

Das Testkonto darf noch keine Magnolie-Installation, Produktdaten,
Wiederherstellungsstände oder Installationsregistrierung besitzen. Der normale
Programmstart verwendet den Windows-Spezialordner `LocalApplicationData` dieses
Kontos. Eine Änderung der gleichnamigen Umgebungsvariable isoliert ihn nicht.
Das Skript legt keine Konten an und verschiebt oder löscht keine vorhandenen
Profile. Einen unterbrochenen Lauf in seinem Belegordner aufbewahren; für eine
vollständige Wiederholung einen frischen Testkontext und neuen Belegordner
verwenden. Vorherige Ergebnisse werden nicht automatisch als neue PASS übernommen.

Bereitlegen:

1. Die beiden oben genannten Paketdateien.
2. Dieses vollständige Verzeichnis einschließlich `fixtures/` und aller
   Hilfsdateien.
3. Den vorhandenen paketexternen `GuiPreflight.exe` samt seinen Laufzeitdateien.

Falls der Vorprüfer noch nicht bereitliegt, kann er auf dem Entwicklungsrechner
mit dem .NET-8-SDK separat erzeugt werden. Der folgende Aufruf baut nur dieses
vorhandene Prüfwerkzeug; die Magnolie-Pakete bleiben unverändert:

```powershell
dotnet publish .\magnolie-organizer-windows\tests\gui-preflight\GuiPreflight.csproj `
  -c Release -r win-x64 --self-contained true -o C:\Magnolie-Pruefung\gui-preflight
if ($LASTEXITCODE -ne 0) { throw 'Bau des GUI-Vorpruefers fehlgeschlagen.' }
```

Den gesamten Ausgabeordner zum Testkonto übertragen. Das Testkonto benötigt
bei dieser eigenständigen Ausgabe kein .NET-SDK. Bau und bisheriger nativer
Prüfstand des Vorprüfers sind im
[Vorprüfungsvertrag](../../../../contracts/windows-gui-preflight-884.md)
beschrieben. Die hier ergänzten Skripte ersetzen diesen Prüfer nicht.

## Start

Aus einer sichtbaren Konsole im Testkonto, mit den tatsächlichen lokalen Pfaden:

```powershell
& .\magnolie-organizer-windows\tests\package-acceptance\Invoke-PackageAcceptance.ps1 `
  -InstallerPath 'C:\Magnolie-Pruefung\Pakete\Magnolie-Organizer-Windows-2.0.31-Setup-x64.exe' `
  -PortableZipPath 'C:\Magnolie-Pruefung\Pakete\Magnolie-Organizer-Windows-2.0.31-x64.zip' `
  -GuiPreflightPath 'C:\Magnolie-Pruefung\gui-preflight\GuiPreflight.exe' `
  -EvidenceRoot 'C:\Magnolie-Pruefung\Belege\884-2026-12-05-01'
```

`EvidenceRoot` muss neu sein. Ohne diesen Parameter wird ein eindeutig benannter
Ordner auf dem Desktop angelegt. Der Assistent zeigt Profil, Installationsziel
und Belegordner an und verlangt einmal `TESTKONTO` als bewusste Bestätigung
des vorbereiteten Kontexts.

Bei Sichtprüfungen stehen **B** (bestanden), **F** (Fehler), **U** (ungeprüft)
und **A** (abbrechen) zur Verfügung. Eine leere Antwort bestätigt nichts.
Fehler und ausgelassene Schritte bleiben im Ergebnis sichtbar. Ein optionaler
Freitext erklärt den Befund; bei Fehlern bitte die tatsächlich beobachtete
Meldung oder Abweichung eintragen.

## Was der Ablauf prüft

| Phase | Prüfung und Ergebnisbindung |
| --- | --- |
| Kontext | Windows, x64, interaktive Session > 0, Standardkonto, frische Produktpfade und Registrierung, kein laufender Organizer in derselben Sitzung. |
| Paketidentität | Größe und SHA-256 beider Pakete; Hash des Kandidatenmanifests, der Skriptdateien und des Vorprüfers. |
| Desktop | Vorhandener `GuiPreflight`: tatsächliche HWND-/DPI-/Client-/Arbeitsflächenmessung. Fehlende, fehlerhafte oder widersprüchliche JSON-Belege stoppen den Ablauf. |
| READY-Gegenprobe | Über denselben Vorprüfer `cmd.exe /d /c "exit 17"` starten. Nur `READY`, `test-completed`, tatsächlicher Kindstart, Kindcode 17 und Prozesscode 17 bestehen diese Probe. |
| Portables ZIP | In einen neuen Unterordner entpacken; unsichere/doppelte Archivpfade ablehnen, 695 Nutzdateien inventarisieren, EXE/DLL/Web/Handbuch prüfen. |
| Portable Selbsttests | `--packaging-self-test`, `--self-test`, `--ui-self-test`; jeder Start durch den Vorprüfer, eigener Prozesscode und frische Originalprotokolle. |
| Installation | Sichtbares Setup, eigener Exitcode, bestätigte Auswahl und erwartetes HKCU-Installationsziel. |
| Installierte Dateien | Jede portable Nutzdatei muss mit gleicher Größe und SHA-256 installiert sein. Vier installer-eigene Dateien sind zusätzlich erforderlich. Keine allgemeine Ausnahme für weitere EXE/DLL-Dateien. |
| Installierte Selbsttests | Dieselben drei Selbsttests mit der installierten EXE und neuen Vorprüfungs-/Prozessbelegen. |
| Normale Bedienung | Neues Testbuch, Ansichtswechsel, Schriftgröße, Fensterwiederherstellung, Handbuchdarstellung, Handbuch schließen und erneut öffnen. |
| Dateiimport | Synthetische VCF/LDIF im sichtbaren Windows-Dateidialog wählen; Vorschau abbrechen und anschließend übernehmen; die festgelegten Felder und Geburtstagssemantik kontrollieren. |
| Schließen und Neustart | Auf das echte Ende des gestarteten Organizer-Prozesses warten; gespeicherte Testdaten unabhängig lesen; dieselbe installierte EXE normal neu starten und danach erneut lesen. |
| Abschlussintegrität | Paketdateien, entpackter Nutzdateibaum und installierter Nutzdateibaum müssen gegenüber ihren jeweiligen Ausgangsinventaren unverändert sein. |

Die vier erforderlichen Installerdateien sind `.magnolie-core.manifest`,
`.magnolie-handbook.manifest`, `.magnolie-installer` und
`Magnolie Organizer deinstallieren.exe`. Die Besitzmarkierung muss exakt
`MagnolieOrganizer.Windows.v1` enthalten. Ein vorhandener
`WINDOWS-RUNTIME-UNVERIFIED.txt`-Baumarker wird nicht entfernt oder umgeschrieben.

Der UI-Selbsttest benötigt mehrere Minuten; sein bestehender Erinnerungsfall
enthält bereits eine Wartezeit von 47 Sekunden. Standardfrist ist deshalb
600 Sekunden je Selbsttest, einstellbar über `SelfTestTimeoutSeconds`
(180–3600). Der anschließende tatsächliche Fensterschluss hat standardmäßig
180 Sekunden, einstellbar über `CloseTimeoutSeconds` (60–1800).
Für die menschliche Bedienung gibt es keine kurze automatische Frist.

Der Prozessstarter leert stdout und stderr gleichzeitig in getrennte Dateien.
Die Frist begrenzt sowohl das Prozessende als auch den Abschluss dieser Ausgabe.
Ein weiterlaufender Prozess oder eine durch Hilfsprozesse offen gehaltene
Ausgabeleitung ergeben keinen PASS. Das Skript beendet Prozesse nicht gewaltsam;
der Prozessbeleg hält PID, Exitcode soweit vorhanden, `timedOut` und
`outputComplete` fest. Nach einem solchen Fehler startet es keinen Folgetest.

### Auswahl im sichtbaren Installer

Vor dem Start zeigt der Assistent diese Auswahl an und verlangt `INSTALLIEREN`:

1. Standardziel im frischen Konto unverändert lassen.
2. **Benutzerhandbuch ausgewählt lassen.**
3. **„Telefon-Dateisystem über WLAN“ abwählen.** Diese standardmäßig gewählte
   Sektion kann eine erhöhte Systemkomponenteneinrichtung auslösen; auch ein
   stilles `/S` wäre kein neutraler Ersatz.
4. **„Magnolie Organizer jetzt starten“ auf der Fertigseite abwählen.**

Das Skript beginnt den normalen Programmstart selbst nach den vorgeschalteten
Prüfungen. Eine unerwartete Administratorabfrage im Setup abbrechen und als
Fehler erfassen. Der Assistent richtet keine Telefonkopplung oder Systemdienste ein.

### Synthetische Testkontakte und unabhängiges Rücklesen

| Datei | Erwarteter Kontakt | E-Mail | Geburtstag |
| --- | --- | --- | --- |
| `acceptance-884.vcf` | Jörg Prüfkontakt-884 | `vcf-884@example.test` | 29. Februar, **ohne bekanntes Jahr** (`--02-29`). |
| `acceptance-884.ldif` | Änne Prüf,fall-884 | `ldif-884@example.test` | 3. April **1984** (`1984-04-03`). |

Beide Dateien enthalten ausschließlich synthetische Angaben. Das Testbuch
bleibt unverschlüsselt, ohne echte Kontakte, Kontosynchronisierung oder
Telefonkopplung. Nach dem regulären Beenden liest `FixtureAssertions.ps1`
die tatsächliche `daten.json` ausschließlich lesend. Es prüft genau zwei
Kontakte, ihre Namen und normalisierten E-Mail-Felder, eindeutige lokale IDs,
korrekte Jahresflags sowie genau zwei verknüpfte Geburtstage. Normale Termine
müssen leer bleiben: Ein Geburtstag darf nicht zum Ganztagstermin werden.

Nach dem Neustart müssen auch die lokalen Kontakt-/Geburtstags-IDs und ihre
Zuordnungen gleich bleiben. Andere Buchfelder, beispielsweise der Zeitpunkt
einer Updateprüfung, dürfen sich verändern; deshalb wird keine pauschale
Bytegleichheit der ganzen Datendatei verlangt. Hash und geprüfte Felder stammen
jeweils aus denselben einmal gelesenen Bytes. Das Skript repariert oder
entschlüsselt nichts, akzeptiert keine verlinkte Datendatei und gibt keine
vollständigen Buchinhalte aus.

Das Rücklesen belegt Speicherung und Erhalt nach Neustart. Es ist kein
korrelierter SaveACK-Nachweis. Der normale Dateiimport ohne kontrolliert
verzögerten Update-Rückruf schließt #898 nicht ab.

## Bericht und Exitcodes

`report.json` wird nach jedem Prüfschritt atomar aktualisiert. Der frühere
Snapshot bleibt erhalten, falls das Schreiben des neuen Snapshots scheitert.
`bericht.md` zeigt den aktuellen Stand. Jeder Prozess erhält neue Dateien unter
`logs/`: stdout, stderr, Prozessmetadaten und bei Vorprüfungsaufrufen den
unveränderten Originalbericht. Eingabepakete und frühere Laufordner werden
nicht überschrieben.

| Exitcode | Bedeutung |
| --- | --- |
| 0 | Alle verpflichtenden Schritte dieses Bedienumfangs bestanden: `FUNCTIONAL_PASS`. |
| 1 | Produkt-, Identitäts-, Prüf- oder Protokollfehler; `FAIL`. |
| 2 | Ungeeigneter Kontext/Desktop oder ausgelassene Schritte; `BLOCKED` bzw. `INCOMPLETE`. |
| 3 | Bewusster Abbruch; `ABORTED`. |

Ein abgeschlossener Vorprüfer mit `READY` und **Kindcode 2** ist ein Fehler
des gestarteten Tests, kein Desktop-`BLOCKED`. Der absichtlich erwartete
Kindcode 17 besteht ausschließlich die READY-Gegenprobe. Eine angezeigte
Oberfläche oder verschwundenes Fenster allein genügt nicht zum Prozessnachweis.

Folgende Felder bleiben ausdrücklich `not-assessed`, auch bei Exit 0:

- `releaseApproval`;
- `authenticodeAcceptance` (die beobachteten Signaturzustände von Setup und
  EXE/DLL-Einstiegspunkten sind nur eine Teilinventur);
- `issue898ControlledRace`;
- `saveAckCorrelation` in den Datendateinachweisen.

Upgrade, Deinstallation, zusätzliche Telefonfunktionen und vollständige
Sprach-/Funktionsabnahme sind nicht Bestandteil dieses begrenzten Ablaufs.
Die Testinstallation und synthetischen Testdaten bleiben zur Diagnose stehen.
Das Skript enthält keinen automatischen Upload; Belege können lokale Pfade
und die Testkonto-SID enthalten und bleiben beim Prüfer.

## Gezielte Skriptprüfung

Die produktunabhängigen Verhaltensprüfungen benötigen nur PowerShell, kein
Magnolie-Paket und keinen Windows-Desktop:

```powershell
pwsh -NoLogo -NoProfile -File .\magnolie-organizer-windows\tests\package-acceptance\test-acceptance.ps1
```

Der separate Fixture-Harness ist im Gesamtaufruf enthalten und kann auch mit
`test-fixture-readback.ps1` einzeln ausgeführt werden. Die Prüfungen starten
eigene kleine Kindprozesse, prüfen Fehler-/Abbruchpfade, Paketidentität,
Archiv-/Inventarregeln und synthetische Datendateien. Sie behaupten keine native
Windows-, WinForms-, Installer- oder Paketabnahme. Der tatsächliche
Entwicklungsprüfstand ist in [VERIFICATION.md](VERIFICATION.md) festgehalten.
