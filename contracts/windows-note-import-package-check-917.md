# Windows-Paketprüfung des Notizenimports – #917

## Zweck und Prüfgrenze

Die Prüfung nimmt den Lotus-CSV-Notizenimport im **konkret installierten
Windows-Kandidaten** ab. Sie verlangt den nativen Dateidialog, die echte
Parserantwort, den natürlichen dauerhaften Speicher-ACK, den regulären
Fensterschluss und das Rücklesen in einem neuen Betriebssystemprozess.

Der vorhandene [Importpatch zu #912](https://github.com/maik3531/Magnolie-Organizer/blob/b48504de5f2dde3c70c37d3afd46eecabe60ea97/patches/note-import-field-boundaries-912-20261205/note-import-field-boundaries.patch)
bleibt Voraussetzung des korrigierten Pakets. Diese Änderung implementiert
ihn nicht erneut und verändert weder `mergeNotizen` noch andere Importpfade.
Die öffentliche Produktquelle der Prüfbasis `fe9827cfaf7e5edfe629505f1cfa7df4c051f169`
enthält den separaten Importpatch weiterhin nicht. Ein Paket mit dieser
unveränderten Importmethode muss an der erwarteten Zweiermenge scheitern.
Die früheren Linux-, Methoden- und Web-Brückennachweise werden nicht wiederholt.

**Ein grüner Hosttest, Quellbau oder Prozessprüflauf ist keine erfolgreiche
Paketabnahme.** #917 bleibt bis zum vollständigen tatsächlichen Windows-Lauf
offen. Native Anhänge bleiben bei #449, die abweichenden Mac-/Tablet-Importer
außerhalb dieses Windows-Prüfpfads. Authenticode, vollständige Installations-/
Updateabnahme und allgemeine Veröffentlichungsfreigabe sind eigene Gates.

## Die vier Testbücher

`L` steht für Titel `A|B`, Text `C`; `R` für Titel `A`, Text `B|C`.
Die CSV verwendet UTF-8 ohne BOM, CRLF und den Header `Titel;Text`.

| Fall | Anfangsbestand | CSV-Reihenfolge | Erforderliches Ergebnis |
| --- | --- | --- | --- |
| `empty-forward` | leer | L, R, L | Genau L und R, zwei verschiedene IDs |
| `empty-reverse` | leer | R, L, R | Genau R und L, zwei verschiedene IDs |
| `existing-left` | L mit protokollierter ID | R, L, R | Genau L und R, ursprüngliche L-ID erhalten |
| `existing-right` | R mit protokollierter ID | L, R, L | Genau L und R, ursprüngliche R-ID erhalten |

Jeder Fall erhält ein neues isoliertes Buch. Die Alt-ID lautet
`note-import-917-<Lauf-UUID>-<Fall>`. Für jeden Fall laufen zwei eigene Prozesse:
Import und Wiederöffnung. Titel und Text werden als getrennte Felder geprüft,
nicht durch Verkettung und nicht lediglich über die Anzahl.

## Bindung an den vorgesehenen Kandidaten

Der externe Python-Prüfer benötigt den vorhandenen, unabhängig dokumentierten
SHA-256 des `magnolie-windows-candidate-v1`-Provenance-Records aus dem normalen
Windows-Bau. Derselbe Ordner muss dessen vier benannte Originalartefakte
enthalten: Source-ZIP, x64-ZIP, Setup-EXE und Setup-Buildrecord.

Alle vier Hashes und der Installer-Buildrecord werden geprüft. Die tatsächlich
installierte Core-Payload muss bytegenau zum gebundenen x64-ZIP gehören.
Registry-Installationspfad und Version, NSIS-Marker und Besitzlisten müssen
ebenfalls passen. PDB-Dateien und das optionale Handbuch folgen dem bestehenden
NSIS-Vertrag; ein installiertes Handbuch wird vollständig mitgeprüft.
Der normale Bau erstellt die Provenance nach seinem bestehenden Installer-Audit.
Diese Prüfung führt diesen NSIS-Audit und die Signaturprüfung nicht nochmals aus.

Vor jedem Start müssen die gebundenen DLL-Bytes den neuen Capability-String,
den CLI-Schalter und den Typnamen des Prüfmodus enthalten. Alte Pakete werden
dadurch vor einem Start zurückgehalten: Deren unbekannter CLI-Schalter könnte
sonst den regulären Benutzerprofilstart auslösen. Dies verhindert versehentliche
Alt-/Mischpaketstarts; es authentifiziert keinen absichtlich gefälschten,
ausdrücklich als vertrauenswürdig gepinnten Kandidaten.

Um jeden Kindprozess herum werden die Paketdateien erneut gelesen. Der native
Prüfmodus bestätigt außerdem die tatsächlich gestartete EXE, Assembly und
geladene Webdatei. Nach dem Gesamtlauf müssen alle Kandidaten- und
Installationsidentitäten noch unverändert sein. Kein Prüfcode wird nachträglich
in die installierten Paketdateien kopiert.

## Native Ausführung

Die Produkt-EXE enthält den expliziten Modus:

```text
Magnolie Organizer.exe --note-import-package-check <absolute request.json>
```

Der externe Owner erzeugt die Anfragen selbst. Er darf ausschließlich in der
vorgesehenen Windows-Cloud-VM mit dem bereits freigegebenen, installierten
Kandidaten laufen. Das Werkzeug installiert nichts, schaltet keinen Desktop um
und öffnet keine vorhandenen Benutzerbücher. Das Ergebnisverzeichnis muss neu
sein und einen bereits vorhandenen Elternordner haben. Reparse-/Linkpfade und
eine Ablage innerhalb der installierten Payload werden abgewiesen.

Die normale `MainForm` lädt ein synthetisches Profil über `WindowsPaths` und
den nativen Initialisierungspfad. Der Prüfer injiziert keine `App.init`-Daten.
Die echte Fenstergröße nach HWND-Erzeugung und die Arbeitsfläche müssen
mindestens 1200 × 700 Clientpixel einschließlich gemessenem Rahmen erlauben.
Eine nicht interaktive oder unzureichende Desktopumgebung ist `BLOCKED`.
Die Produktgröße und bestehende UI-Assertions werden nicht abgesenkt.

Der Prüfer klickt Einstellungen → Import → Lotus Organizer. Seine Win32-
Dateidialogsteuerung verlangt eigene Prozess-ID, eigene Fensterbesitzkette,
einen aktiven Dialog und die tatsächlich vorgefundenen Dateiname-/Öffnen-
Steuerelemente. Unbekannte Dialogstrukturen ergeben keinen Erfolg. Es gibt
keinen Import-Shortcut mit `requestId`/`pfad` und keine Einspeisung in
`App.importErgebnis` oder `mergeNotizen`.

Passive Beobachter reichen die originalen App-Callbacks unverändert weiter.
Die tatsächliche Parserantwort muss die ausgewählte Datei und alle drei
erwarteten Zeilen in Sollreihenfolge enthalten, ohne ausgelassene Zeilen oder
andere importierte Datensätze. Die laufende Oberfläche muss anschließend die
beiden richtigen Notizen mit ihren unverwechselten IDs zeigen.

Der natürliche Import-Speicherauftrag wird auf der echten WebView2-Brücke
beobachtet. Erst ein nach dem Import empfangener ACK mit gleicher positiver
Speicher-ID, `ok=true`, `committed=true` und `repairPending=false` zählt.
Die SHA-256-Werte von Speicherrequest, ACK und tatsächlich rückgelesenen
Buchbytes müssen gleich sein. Diese Bytes werden unverändert als
`import-ack-book.json` gesichert und vom Owner nochmals unabhängig geprüft.
Ein zusätzlich erzwungenes Speichern würde einen fehlenden Import-Autosave
verdecken und ist deshalb nicht Teil dieser Prüfung.

Der Erfolgspfad beendet die App über `MainForm.Close()` → `App.vorBeenden()` →
`beenden_bereit` → regulären Fensterschluss. `Dispose` und Abbruch dienen nur
der Fehlerbereinigung. Nach bestätigtem Prozessende startet dieselbe EXE für
die Wiederöffnung; diese muss die unveränderte gespeicherte Datei und dieselben
Titel-/Textpaare samt IDs nativ laden. Auch dieser Prozess endet regulär.

Der externe Owner erstellt den Kindprozess suspendiert und weist ihn vor dem
ersten Programmbefehl einem eigenen Windows-Job zu. Nur Protokoll und `NUL`
werden als Handles vererbt. PID und native Erstellungszeit werden über echte
Prozesshandles gebunden. Bei Ende oder Zeitüberschreitung werden ausschließlich
die eigenen Jobprozesse beendet; Aufräumfehler verhindern `PASS`.

Der tatsächliche Hauptprozessabschluss wird am Prozesshandle abgewartet. Die
Jobsteuerung verlangt anschließend `ActiveProcesses == 0`; dieser Zähler ist
keine zusätzliche Synchronisationsbarriere für jedes einzelne Nachkommenhandle.
Die native Prozessprobe bindet ihr bekanntes Kind deshalb separat an PID und
Erstellungszeit und wartet begrenzt auf dessen signalisiertes Handle.

Die Native-Phase ist standardmäßig auf 90 Sekunden begrenzt, konfigurierbar
zwischen 30 und 180 Sekunden. Der Owner gewährt zusätzlich 20 Sekunden für
Prozessabschluss; die eigene Jobbereinigung ist ebenfalls begrenzt. Das
Prüfprofil lädt keine bestehenden Partner oder Kontofreigaben. Der normale
Produktstart kann dennoch seine isolierte KDE-Discovery starten; eine bereits
isolierte/offline betriebene Test-VM bleibt die passende Prüfumgebung.

## Aufruf in der vorgesehenen Windows-Cloud-VM

Python 3.10 oder neuer und der aktuelle Repository-Prüfer genügen für den
Owner. Die App verwendet ihre ausgelieferte .NET-Laufzeit und WebView2.
Beispiel mit Platzhaltern für die vorher festgelegte Kandidatenidentität:

```powershell
python tools/windows_note_import_package_check.py `
  --candidate "C:\Magnolie-Test\Kandidat\Magnolie-Organizer-Windows-<Version>-provenance.json" `
  --candidate-sha256 "<vorher dokumentierter SHA-256 des Provenance-Records>" `
  --installed-exe "$env:LOCALAPPDATA\Programs\Magnolie Organizer\Magnolie Organizer.exe" `
  --output "C:\Magnolie-Test\notizen-917-neuer-lauf"
```

| Gesamtergebnis | Exitcode | Aussage |
| --- | ---: | --- |
| `PASS` | 0 | Alle acht tatsächlichen nativen Phasen und die unabhängigen Dateiprüfungen bestehen. |
| `FAIL` | 1 | Paketbindung, Ausführung, Inhalt, Quittung, Prozessabschluss oder Belege sind fehlerhaft/unvollständig. |
| `BLOCKED` | 2 | Erforderliche Windows-/Desktopvoraussetzungen fehlen; keine bestandene Paketabnahme. |

`result.json` bindet alle Phasen an Kandidat und Lauf-UUID. Pro Fall bleiben
CSV, Anfragen, native Berichte, Prozessbelege, Protokolle, ACK-Buchschnappschuss,
geschlossenes Buch und Wiederöffnungsbuch erhalten. Es werden ausschließlich
synthetische Daten erzeugt; diese Laufbelege werden privat aufbewahrt und nicht
als Repository-Produktdateien eingecheckt.

## Prüfung des Prüfprogramms

88 gezielte Hostfälle bestehen: 37 Phasen-/Fixturefälle, 25 Paketidentitätsfälle,
zehn Ownerfälle und 16 Prozesslebenszyklusfälle. Sie prüfen insbesondere falsche
Duplikate, verlorene Feldgrenzen, ausgetauschte IDs, ungebundene ACKs, fremde
Prozessidentitäten, alte Pakete, gemischte ZIP-/Installationsdateien, Timeout
und vorhandene Ergebnisverzeichnisse. Alle verwenden synthetische Belege.

Der Windows-Zielbau mit .NET SDK 8.0.428 besteht unter Linux mit null Warnungen
und null Fehlern. Er ist ein Kompiliernachweis, kein Windows-GUI-Nachweis.
Die drei Win32-Prozessprüfungen benötigen Windows und sind auf Linux ausdrücklich
übersprungen.

Am 12.12.2026 bestand der separate
[CI-Lauf 49015353809](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49015353809)
auf PR-Head `d77a6f8937313129c0eb8aaaa4685dc0ca439fbc`, geprüft als
GitHub-Merge `f86e313f4a146fb2664a615e85c9280b708e9110`:

- 88/88 Hostfälle ohne Skips im Ubuntu-Job.
- Windows-Produktquellen und eigenständiges Probeprogramm gebaut, jeweils
  null Warnungen und null Fehler.
- 3/3 echte Windows-Prozessfälle ohne Skips in 9,910 Sekunden:
  Exitcode/Unicode/PID/Startzeit, Timeout und eigenes Kind.

Der Windows-Job startet nur das kleine eigene Konsolenprogramm. Er startet und
installiert den Organizer nicht. `scope.json`, die Quellprüfsummen und die drei
strukturierten Prozessbelege nennen den begrenzten Umfang ausdrücklich als
`source-build-and-native-process-owner-only` beziehungsweise
`process-owner-smoke-only`; die Paketabnahme bleibt `not-assessed`.

### Korrektur der nativen Abschlussprüfung

Der nachfolgende [Lauf 49015753322](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49015753322)
bestand beide Builds sowie die Hostfälle und die Fälle `exit17`/`timeout`.
Im Kindfall pollte die Assertion das exakt gebundene Handle nur einmal mit
null Millisekunden. Ihr sofortiger zweiter `TerminateProcess`-Aufruf lieferte
Fehler 5. Dies passt zu einem asynchronen Beendigungsnachlauf; die interne
Kernelreihenfolge wurde nicht mitgemessen.

Die korrigierte Assertion wartet nach unveränderter Identitätsbindung bis zu
fünf Sekunden auf das Handle. Nur dessen Signalisierung ist Erfolg. Das
synthetische Kind wartet ohne vorzeitigen Erfolgspfad fünf Minuten; ein
fehlender Jobkill kann die kurze Prüffrist daher nicht durch natürliches Ende
erfüllen. Bei Fristablauf bleibt die Prüfung fehlgeschlagen, selbst wenn eine
nachfolgende Fehlerbereinigung gelingt. Bereinigungsfehler werden an die
Deadline-Diagnose angehängt. Drei gezielte Host-Gegenproben prüfen diesen
Unterschied; die übrigen Import-/Paketprüfungen und der Owner bleiben unverändert.

Microsoft dokumentiert die asynchrone Semantik und den möglichen Fehler 5 bei
erneutem Beenden unter
[TerminateProcess](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-terminateprocess).
[TerminateJobObject](https://learn.microsoft.com/en-us/windows/win32/api/jobapi2/nf-jobapi2-terminatejobobject)
wirkt entsprechend auf die eigenen Jobmitglieder. Der aktuelle korrigierte
CI-Nachweis wird in [PR #1132](https://github.com/maik3531/Magnolie-Organizer/pull/1132)
geführt.

Die tatsächliche native Paketmatrix aus Dateidialog, SaveACK, regulärem Schluss
und Wiederöffnung bleibt bis zu ihrem vollständigen Lauf im vorgesehenen
Windows-Paket unter [#917](https://github.com/maik3531/Magnolie-Organizer/issues/917)
offen. Die ursprüngliche Importkorrektur wird dabei vorausgesetzt, nicht durch
den Prüfer in ein Paket hineingeschrieben.
