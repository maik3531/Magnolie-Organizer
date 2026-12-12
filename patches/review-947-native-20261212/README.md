# ICS #947 – Run 10: native Dateiprüfung bestanden

## Ergebnis und ausdrückliche Statusgrenze

Der reguläre [Workflowlauf 48975549340, Versuch 1](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48975549340), Workflow #146, Job `150636060868`, ist **erfolgreich**. Der Audit bestätigt 449 JVM-Fälle, vier echte kalte native Stufen und die vollständige Dateikette mit **drei Imports, zwei Exports und anschließendem Wiederöffnen des nativen Buchs**. Alle drei neuen Phasen haben abgeschlossene, quell- und laufgebundene Receipts mit Originalrestauration und Provider-Cleanup.

**Die allgemeine Statusanzeige der Oberfläche ist damit nicht pauschal als fehlerfrei abgenommen.** In allen drei Importbeobachtungen lautet sie bereits vor dem Öffnen des Pickers `Failed` und bleibt nach dem erfolgreichen Import so stehen. Gleichzeitig erscheinen die passenden Import-Erfolgshinweise; Live-Daten, native gespeicherte Daten, Quelle und endgültige native Freigabe sind korrekt. Der Ursprung dieses schon vorher vorhandenen allgemeinen Status ist aus dem aufgezeichneten Logcat nicht bestimmbar. Der Befund wird in [Issue #1075](https://github.com/maik3531/Magnolie-Organizer/issues/1075) getrennt weiterverfolgt. Es wurde dafür kein weiterer Lauf begonnen.

Die Gesamtfreigabe der Tablet-App und eine Produktionsveröffentlichung sind ebenfalls nicht Gegenstand dieses Komponentenlaufs: `sources.json` bleibt `nativeAcceptance: false`, `productionRelease: false`; der Candidate bleibt `emulatorTested: false`, der Prüfumfang ist `componentOnly: true`, `componentSuite: files`.

## Dauerhafter Belegbestand und Gültigkeit

Dieser Ordner erhält die Run-10-Belege mit ihren ursprünglichen relativen Pfaden. [curated-files.json](curated-files.json) führt für jede Kopie ursprünglichen Pfad, Bytezahl, SHA-256 und Belegart auf. **135 Dateien sind bytegetreue Kopien:** 124 Textdateien aus dem Actions-Artefakt, sechs GitHub-Metadatendateien, der vollständige Originaljoblog und vier abgeleitete Audit-/Bestandsdateien. Diese README ist aus dem ursprünglichen `REPORT.md` für die dauerhafte Ablage angepasst; sie ist als abgeleiteter Bericht gekennzeichnet. Zusammen mit README und Bestandsmanifest umfasst dieser Run-10-Bestand 137 Dateien. Die separat gepflegten Integrations- und Desktopbelege sind darin nicht mitgezählt.

Die Prüfung gilt für Commit [`b6e3f5addac7287e513f1d3b3602e7e1ab06796e`](https://github.com/maik3531/Magnolie-Organizer/commit/b6e3f5addac7287e513f1d3b3602e7e1ab06796e), der Main [`721f8915e4d7a1b129694dba5cd081fdfed4d9e8`](https://github.com/maik3531/Magnolie-Organizer/commit/721f8915e4d7a1b129694dba5cd081fdfed4d9e8) bereits enthält. Die [Integrationbindung](integration-binding.json) dokumentiert die unveränderten geprüften Quellen bei der abschließenden Dokumentations- und Belegübernahme: alle 639 Eingaben sowie 25 Produkt-, Test- und Vertragspfade stimmen mit dem nativ geprüften Stand überein; fremde Main-Änderungen bleiben erhalten. Ein späterer Dokumentationscommit ist kein neuer Testlauf. Die Gültigkeit bleibt an diese unveränderten Quellblobs gebunden.

Die [früheren Desktop- und Helper-Belege](prior-desktop/README.md) erhalten ihre eigenen ursprünglichen Lauf- und Quellenbindungen. Die [unabhängige zweite Run-10-Auswertung](independent-roundtrip-review.json) bestätigt die tatsächlichen Dateien, die Hashkette, die Receipts und die Restore-Vergleiche.

## Verlauf der letzten drei Prüfkandidaten

| Lauf | Quellstand | Belegtes Ergebnis |
| --- | --- | --- |
| [Run 8 / Workflow #144](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48971561167) | `9e4ea88751be7fda735ac6c5a5e999ba30989dec` | 449 JVM-Fälle, Boot, bisherige Dateistufe und neue Phase 1 bestanden. In Phase 2 lief die interne Wartebedingung auf den registrierten EX1-Import ab (`Timeout: detached ICS source merged by the native file result`). Die konkrete Ursache bleibt ungeklärt; der spätere Erfolg wird nicht als nachträgliche Ursachenklärung ausgegeben. |
| [Run 9 / Workflow #145](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48974713377) | `4fad69dd13a671e0c9fd94afe69c25491c8d76ab` | JVM-/Hostprüfungen und App-Bau bestanden; die ergänzte Instrumentierungsdiagnose hatte eine fehlende schließende Klammer. Der Instrumentierungsbau scheiterte, bevor ein nativer Lauf begann. Dieser Compilefehler wurde für Run 10 korrigiert. |
| [Run 10 / Workflow #146](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48975549340) | `b6e3f5addac7287e513f1d3b3602e7e1ab06796e` | 449 JVM-Fälle, beide Boot-Barrieren und alle vier kalten nativen Stufen bestanden. Drei Imports, zwei Exports, Wiederöffnen, drei Originalrestaurationen und Provider-Cleanup sind vollständig belegt. Der vorbestehende allgemeine Status `Failed` bleibt separat in [#1075](https://github.com/maik3531/Magnolie-Organizer/issues/1075) offen. |

Die Rohdaten dieses Ordners gehören zu Run 10. Run 8 und Run 9 sind in dieser Historie über ihre Original-Actions-Läufe referenziert; ihre Rohartefakte sind hier nicht enthalten.

## Exakte geprüfte Quellen

- Commit: `b6e3f5addac7287e513f1d3b3602e7e1ab06796e`.
- Git-Tree: `a2f0f9d9d17889990463bf7063814dcc59b3ed3b`.
- Parents: `4fad69dd13a671e0c9fd94afe69c25491c8d76ab` und `721f8915e4d7a1b129694dba5cd081fdfed4d9e8`.
- Einheitlicher Projektionshash: `2622e2f79756ed9a855c446e46342543a7a059ae1e5dc1d3119f4bedfa74a879`.
- Einheitlicher Lauftoken: `8f62b87cbdd841762eea4d1fe580c6bd`.

Alle **639 Quellmanifest-Blobs** wurden direkt mittels `git cat-file --batch` gegen diesen Commit geprüft. Git-Blob-ID, SHA-256 und Bytezahl stimmen jeweils überein. Das tatsächliche Projektionsmanifest enthält **606 Inputs**: 587 sind direkt mit dem Quellmanifest abgeglichen; 19 sind generierte Sprachkataloge, deren Generierung der vorhandene CI-Quellbeleg bestätigt. Die Kataloge wurden bei dieser Artefaktauswertung nicht erneut erzeugt.

Inputset-Hash, Projektionshash und die Prüfsummen von Projektions- und Candidate-Manifest wurden unabhängig nachgerechnet. Die Projektionsdatei im App-APK stimmt mit der Artefaktprojektion überein. Alle vier generischen Stufenbelege sowie die drei Receipts, Restore-Vergleiche und Importbeobachtungen tragen denselben Projektionshash. Der frische 32-Hex-Token stimmt in Owner und sämtlichen Belegen der drei neuen Phasen überein.

## JVM-, Host- und native Ergebnisse

51 Original-XML-Suiten enthalten nach unabhängiger Attributsumme und Zählung tatsächlicher `testcase`-Elemente exakt **449 Fälle**, mit 0 Fehlern, 0 Fehlschlägen und 0 übersprungenen Fällen. Davon sind 10 Fixture- und 5 Checkpoint-Fälle; 434 sind die bestehenden Fälle. Der Originaljob bestätigt außerdem 24 Quellbelegtests, 77 Runnertests und 219 Webprüfungen.

Alle vier generischen nativen Proofs enthalten `passed: true` und `error: null`. Insgesamt sind 13 Fachchecks protokolliert.

| Stufe | Tatsächliche Hostdauer | Fachchecks | Native PID |
| --- | ---: | ---: | ---: |
| `calendar-files` | 91.606 s | 4 | 4600 |
| `calendar-detached-files` | 97.608 s | 3 | 6160 |
| `calendar-detached-files-repeat` | 70.892 s | 3 | 7098 |
| `calendar-detached-files-reimport` | 81.623 s | 3 | 7366 |

Alle vier Stufen haben leere Zielprozesslisten vor und nach dem jeweiligen force-stop. Die Instrumentierungs-PIDs unterscheiden sich. Der erste Dateitest prüft weiterhin Abbruch ohne Buchänderung, echten Dreisammlungsimport mit Quelle, atomare Zurückweisung einer ungültigen späteren ICS-Komponente und echten Export über ACTION_CREATE_DOCUMENT.

Die drei neuen Phasen verwenden jedes Mal eine auf Disk und nach kaltem Start bestätigte leere Kalenderbaseline. Phase 1 importiert die ursprüngliche Fixture und erzeugt EX1. Phase 2 importiert die unveränderten EX1-Dateibytes und erzeugt EX2. Phase 3 importiert die unveränderten EX2-Dateibytes und bestätigt nach erneutem Laden stabile Instanzidentitäten, Ausnahmen und das vollständige native Buch. Vor einer späteren Phasenmutation wird die gesamte fertige Vorgängerkette validiert; die nativen Receipts und tatsächlichen Dateihashes stimmen mit diesem Vertrag überein.

## Receipts und Originalrestauration

Alle drei Receipts haben `schemaVersion: 2`, die korrekte Phase und `emptyCalendarBaselineConfirmed: true`. Sie enthalten keinen Cleanup-Fehler.

| Phase | Native Dauer einschließlich Cleanup | completed | Originalbuch wiederhergestellt | Frische Sync-Autorität | Provider-Dokumente entfernt |
| --- | ---: | --- | --- | --- | --- |
| 1 | 94.001 s | true | true | true | true |
| 2 | 68.210 s | true | true | true | true |
| 3 | 79.505 s | true | true | true | true |

Alle drei Restore-Vergleiche enthalten die tatsächlichen `original`, `expected` und `actual`-Sammlungen. Ein unabhängiger rekursiver Typ-/Wertevergleich bestätigt:

- **Phase 1:** genau 13 fehlende Task- und 2 fehlende Jahrestagsdefaults ergänzt. Keine Änderung oder Entfernung eines bestehenden Werts, keine weitere Feld- oder Zeilenänderung. Die fehlenden Felder bleiben im erfassten `original` abwesend; `actual` entspricht exakt `expected`.
- **Phasen 2 und 3:** jeweils `original == expected == actual`, ohne weitere Ergänzungen oder Änderungen.
- Zusätzlich entspricht Phase-1-`actual` exakt Phase-2-`original`, und Phase-2-`actual` exakt Phase-3-`original`.

Die ergänzten Felder von Phase 1:

| JSON-Pfad | Wert |
| --- | --- |
| `/aufgaben/0/angelegt` | `1797079908525` |
| `/aufgaben/0/delegiertAn` | `""` |
| `/aufgaben/0/erinnerungsMinute` | `0` |
| `/aufgaben/0/fremdId` | `""` |
| `/aufgaben/0/herkunft` | `""` |
| `/aufgaben/0/icsZusatzTermine` | `[]` |
| `/aufgaben/0/kontaktId` | `""` |
| `/aufgaben/0/personalGeaendert` | `1797079908525` |
| `/aufgaben/0/personen` | `[]` |
| `/aufgaben/0/ursprungApp` | `""` |
| `/aufgaben/0/vonTermin` | `""` |
| `/aufgaben/0/vonZweig` | `""` |
| `/aufgaben/0/vorlaufTage` | `0` |
| `/jahrestage/0/akzentFarbe` | `""` |
| `/jahrestage/0/kontaktId` | `""` |

`angelegt` und `personalGeaendert` entsprechen dabei exakt dem ursprünglichen `geaendert`; es wird kein neuer Prüfzeitpunkt eingesetzt.

## Tatsächliche ICS-Dateien und vollständige Hashkette

Alle drei Dateien wurden ohne Textumwandlung extrahiert, sind UTF-8-dekodierbar, enthalten ausschließlich CRLF-Zeilenenden und enden mit CRLF.

| Datei | Bytes | CRLF-Paare | SHA-256 |
| --- | ---: | ---: | --- |
| [947-16b79c0f-round-1.ics](extracted/artifacts/native-evidence/20261212T124914/native-evidence/legacy/947-16b79c0f-round-1.ics) | 7271 | 275 | `9e8b196d0cd22c14d691246a2106fe60025f38239e41276af18af728669da9b4` |
| [947-16b79c0f-round-2.ics](extracted/artifacts/native-evidence/20261212T124914/native-evidence/legacy/947-16b79c0f-round-2.ics) | 7271 | 275 | `769e59af0fadafffde27c48db414ee61f2ba5dd0cea4a9d92fe575330d10e1b2` |
| [native-947-16b79c0f.ics](extracted/artifacts/native-evidence/20261212T124914/native-evidence/legacy/native-947-16b79c0f.ics) | 7014 | 255 | `995ecb1f7c70461a71dcba51c00452dd40c8075309088d4282514f5c94793540` |

Die Dateien liegen unter `extracted/artifacts/native-evidence/20261212T124914/native-evidence/legacy/`.

Die ursprüngliche Fixture enthält sechs Varianten mit je drei Ereignissen und eine unabhängige Jahreskontrolle, insgesamt 19 VEVENTs. Beide tatsächlichen Exporte enthalten jeweils **18 VEVENTs in 6 Serien, 12 RECURRENCE-IDs, 6 Master-RRULEs und 12 EXDATE-Zeilen**. Kein Detached-Ereignis enthält eine RRULE. Diese Zahlen wurden unabhängig aus den gesicherten Bytes nachgezählt.

Die Fixture-Prüfsumme stimmt mit Phase-1-Eingang und dem gemeinsamen `sourceSHA256` der Receipts überein. EX1 stimmt mit Phase-1-Ausgang, Phase-2-Vorgängerprüfung, Phase-2-Eingang und der dazugehörigen Importbeobachtung überein. Entsprechend stimmt EX2 mit Phase-2-Ausgang, Phase-3-Vorgängerprüfung, Phase-3-Eingang und deren Importbeobachtung überein. Die beiden Exporte unterscheiden sich ausschließlich in 18 `DTSTAMP`-Zeilen; alle anderen Zeilen sind bytegleich.

## Importbeobachtungen und Statusgrenze

Alle drei Beobachtungen sind `completed: true`, ohne Diagnosefehler oder verworfene Zustandsänderungen. Die aktiven Requests tragen Format ICS sowie passende Generation, Session-ID und Revision. Nach Dateiauswahl kehrt die App zurück; schließlich erscheint genau der erwartete SHA als einzige Quelle. Am Ende ist die native Dateiverarbeitung frei (`documentBusy: false`, `activeRequest: null`), mit 18 Terminen und der nur in Phase 1 erwarteten Jahreskontrolle.

| Phase | Quelle erstmals beobachtet | Gespeicherter Endzustand beobachtet | Wait-Polls | Allgemeiner Status vor/nach Import |
| --- | ---: | ---: | ---: | --- |
| 1 | 13.889 s | 20.751 s | 32 | `Failed` → `Failed` |
| 2 | 9.897 s | 16.852 s | 6 | `Failed` → `Failed` |
| 3 | 8.155 s | 14.611 s | 5 | `Failed` → `Failed` |

Die Zeitwerte sind relativ zum Beginn der jeweiligen Importbeobachtung. Die passenden sichtbaren Hinweise lauten `Imported: 18 appointments, 1 anniversary.` beziehungsweise `Imported: 18 appointments.`. Danach sind die korrekten Live-Daten und nativen gespeicherten Daten nachgewiesen. Der allgemeine Text `Failed` war bereits vor jedem Picker vorhanden und blieb in allen erfassten Zuständen unverändert.

Der aufgezeichnete Logcat enthält keine ANR- oder FATAL-EXCEPTION-Zeilen. Chromium meldet in Phase 2 und 3 vor NATIVE_READY fehlende Code-Cache-Dateien; Phase 1 hat denselben Statusbefund ohne diese Cache-Meldungen. Eine kausale Zuordnung des allgemeinen Status zu diesen Meldungen ist daher nicht belegt. Es wird weder dessen Ursprung behauptet noch allgemeine GUI-Fehlerfreiheit aus den bestandenen Dateiprüfungen abgeleitet.

## Boot, Budgets und Prozessbereinigung

Beide API-34-Boot-Barrieren bestehen mit dem exakten abschließenden Broadcast-Marker `All broadcast queues are idle!` und einem aktiven, nicht eingefrorenen InputDispatcher auf Display 0. Tatsächliches HOME-Fenster und erfolgreicher FocusRequest stimmen überein:

```text
2e4e9ab com.google.android.apps.nexuslauncher/com.google.android.apps.nexuslauncher.NexusLauncherActivity
```

Die erste Barriere benötigt 33,217 s und endet mit 111,179 s ursprünglichem Restbudget; die zweite benötigt 10,141 s und endet mit 96,664 s Restbudget. Beide sind an dieselbe ursprüngliche Boot-Deadline bei Owner-elapsed 182,564 s gebunden. Der erste Eintrag liegt außerhalb des begrenzten Owner-Ereignispuffers; vollständiger Originaljoblog und Restbudgetdifferenz sichern ihn. Für die erste Barriere ist der auf Millisekunden angegebene Endwert 71,385 s aus dieser gemeinsamen Deadline und dem erfassten Restbudget abgeleitet; der Joblog gibt ihn gerundet als 71,4 s aus.

Die ursprünglichen Grenzen sind unverändert: **180 s Boot, 120 s je Stufe, 600 s Owner**. Jede tatsächliche Hoststufe bleibt darunter. Der native Owner endet einschließlich Bereinigung nach **435,465 s mit Exit 0**. Alle **84 Kindprozesse** haben erfasste Exits; Emulator 0, isolierter ADB-Server −15/SIGTERM. Es gibt keinen Owner-Cleanup-Fehler. Auch der getrennte Bau-Owner endet erfolgreich.

## APK- und Artefaktintegrität

| APK | Bytes | SHA-256 |
| --- | ---: | --- |
| `Magnolie-Organizer-Android-Tablet-Beta-2.0.30Beta-debug.apk` | 13047564 | `f97a77d58dc0765399bfbaeae3454c131d286f20d1705545d1ade9e7126f4dea` |
| `Magnolie-Organizer-Android-Tablet-Beta-2.0.30Beta-instrumentation.apk` | 347185 | `7e4a11aea3a7403ff34f6768b05bd15909fd422ec529d3f45909c17f1a90f201` |

Beide APK-Prüfsummen stimmen mit [Candidate](extracted/artifacts/candidate.json) und [Quellmanifest](extracted/artifacts/sources.json) überein. Die APKs wurden bei der ursprünglichen Artefaktauswertung geprüft; sie sind nicht in diesem Git-Belegordner enthalten. Die unveränderten Prüfsummendateien und die APK-Prüfausgabe sind hier erhalten, die Binärdateien bleiben Bestandteil des Original-Actions-Artefakts.

[Original-Actions-Artefakt **16618046531**](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48975549340/artifacts/16618046531), **15.736.385 Byte**, SHA-256:

```text
4fcdaf2691e54ff896afd62d05d57715f40fd601e75a11d475c7f97f835b73eb
```

Größe und SHA-256 stimmen mit den [GitHub-Metadaten](artifact-metadata.json). Bei der ursprünglichen Artefaktauswertung wurden alle **132 extrahierten Dateien** zusätzlich byteweise gegen ihren jeweiligen ZIP-Eintrag geprüft. [extracted-files-sha256.json](extracted-files-sha256.json) bleibt der unveränderte vollständige Index dieses Originalartefakts. **Er ist kein Verzeichnis der ausschließlich hier gespeicherten Dateien.** Dieser Git-Ordner enthält daraus 124 Textdateien; zwei APKs, vier PNG-Aufnahmen und zwei JUnit-Binärdateien sowie das ZIP selbst wurden ausgelassen. Ihre Originalpfade, Größen und Prüfsummen bleiben im Bestandsmanifest ausdrücklich als ausgelassen gekennzeichnet. Der Download unterliegt der im GitHub-Metadatensatz angegebenen Actions-Aufbewahrung.

[evidence-summary.json](evidence-summary.json) enthält unverändert alle Zahlen, Quellen- und Laufbindungen, Pfade, Restore-Diffs und die ausdrücklich offene allgemeine Statusfrage. Referenzen auf APKs/ZIP in dieser Auswertung beziehen sich auf das Originalartefakt, nicht auf hier vorhandene Dateien. Absolute Arbeitsverzeichnisse in unverändert übernommenen Rohdaten und im unabhängigen Review sind historische Lauf-/Auswertungsorte. Für die Dateien dieses Ordners gelten die erhaltenen relativen Pfade; der damalige native Belegordner entspricht hier `extracted/artifacts/native-evidence/20261212T124914/native-evidence/legacy/`.


## Enthaltene Belege

- [curated-files.json](curated-files.json): maßgeblicher Bestand dieser Kuration mit ursprünglichem Pfad, SHA-256 und Bytezahl jeder Kopie; Rohdaten und abgeleitete Berichte sind getrennt aufgeführt.
- [job-150636060868.log](job-150636060868.log): vollständiger Originaljoblog, 421.660 Byte; [Originaljob](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48975549340/job/150636060868).
- [run-metadata-final.json](run-metadata-final.json), [jobs-final.json](jobs-final.json), [commit-metadata.json](commit-metadata.json), [artifact-metadata.json](artifact-metadata.json): originale GitHub-Metadaten. Die anfänglichen Run-/Jobmetadaten und der abgeleitete Monitoringverlauf sind ebenfalls erhalten.
- [source-checkout.json](extracted/artifacts/source-checkout.json), [sources.json](extracted/artifacts/sources.json), [projection.json](extracted/artifacts/projection.json), [candidate.json](extracted/artifacts/candidate.json): Quellen-, Projektions- und Candidate-Bindungen.
- [debug-build.json](extracted/artifacts/debug-build.json), [web-test-proof.json](extracted/artifacts/web-test-proof.json), [apk-verification.txt](extracted/artifacts/apk-verification.txt): Bau-, Web- und APK-Prüfbelege.
- [JVM-XML-Verzeichnis](extracted/app/build/test-results/testDebugUnitTest/): sämtliche 51 originalen XML-Suiten mit den tatsächlichen 449 Fällen.
- [android-test-log.txt](extracted/artifacts/native-evidence/20261212T124914/android-test-log.txt): vollständiger gesicherter Logcat; [owner-final.json](extracted/artifacts/native-evidence/20261212T124914/owner-final.json): finaler nativer Owner.
- Sechs Bootbelege: [vor Entsperrung: Broadcast](extracted/artifacts/native-evidence/20261212T124914/boot-before-unlock-broadcast.txt), [HOME](extracted/artifacts/native-evidence/20261212T124914/boot-before-unlock-home.txt), [Input](extracted/artifacts/native-evidence/20261212T124914/boot-before-unlock-input.txt); [vor nativen Tests: Broadcast](extracted/artifacts/native-evidence/20261212T124914/boot-before-native-tests-broadcast.txt), [HOME](extracted/artifacts/native-evidence/20261212T124914/boot-before-native-tests-home.txt), [Input](extracted/artifacts/native-evidence/20261212T124914/boot-before-native-tests-input.txt).

| Stufe | Generischer Proof | Receipt | Restorevergleich | Importbeobachtung |
| --- | --- | --- | --- | --- |
| calendar-files | [Proof](extracted/artifacts/native-evidence/20261212T124914/native-evidence/legacy/calendar-files.json) | – | – | – |
| calendar-detached-files | [Proof](extracted/artifacts/native-evidence/20261212T124914/native-evidence/legacy/calendar-detached-files.json) | [Receipt](extracted/artifacts/native-evidence/20261212T124914/native-evidence/legacy/calendar-detached-files-receipt.json) | [Vergleich](extracted/artifacts/native-evidence/20261212T124914/native-evidence/legacy/calendar-detached-files-restore-comparison.json) | [Beobachtung](extracted/artifacts/native-evidence/20261212T124914/native-evidence/legacy/calendar-detached-files-import-observation.json) |
| calendar-detached-files-repeat | [Proof](extracted/artifacts/native-evidence/20261212T124914/native-evidence/legacy/calendar-detached-files-repeat.json) | [Receipt](extracted/artifacts/native-evidence/20261212T124914/native-evidence/legacy/calendar-detached-files-repeat-receipt.json) | [Vergleich](extracted/artifacts/native-evidence/20261212T124914/native-evidence/legacy/calendar-detached-files-repeat-restore-comparison.json) | [Beobachtung](extracted/artifacts/native-evidence/20261212T124914/native-evidence/legacy/calendar-detached-files-repeat-import-observation.json) |
| calendar-detached-files-reimport | [Proof](extracted/artifacts/native-evidence/20261212T124914/native-evidence/legacy/calendar-detached-files-reimport.json) | [Receipt](extracted/artifacts/native-evidence/20261212T124914/native-evidence/legacy/calendar-detached-files-reimport-receipt.json) | [Vergleich](extracted/artifacts/native-evidence/20261212T124914/native-evidence/legacy/calendar-detached-files-reimport-restore-comparison.json) | [Beobachtung](extracted/artifacts/native-evidence/20261212T124914/native-evidence/legacy/calendar-detached-files-reimport-import-observation.json) |

Weitere textuelle Laufzeit- und Diagnosedateien aus dem Originalartefakt bleiben in ihren ursprünglichen Unterverzeichnissen erhalten und sind im Bestandsmanifest einzeln aufgeführt. Die ICS-Dateien sind oben direkt verlinkt; ihre CRLF-Bytes wurden unverändert kopiert.

Für die Kuration wurden vorhandene Belege gelesen, kopiert und anhand ihrer Bytes und Prüfsummen abgeglichen. Es wurden keine funktionalen Prüfungen wiederholt und kein weiterer Workflow gestartet. [integration-binding.json](integration-binding.json) und [prior-desktop/](prior-desktop/README.md) werden separat gepflegt; sie sind nicht Teil des Run-10-Kopiermanifests.
