# Windows: Wiederherstellung unterbrochener Komponentenupdates – #272

Stand: 8. Dezember 2026. **Recoverypatch veröffentlicht und auf Windows nativ
geprüft. Der gezielte CI-Lauf ist erfolgreich abgeschlossen.**

## Ausgangsstand und Umfang

Basis ist `70a604472e15420cc06be216391fb8e9c52ca368` aus dem maßgeblichen
Repository `maik3531/Magnolie-Organizer`. Der Patch übernimmt den vorhandenen
kumulativen Recoverykandidaten `4881a3677019e9e7df7c1f6660846d2987293eca`
(veröffentlichter Patchblob `f660eca222721a33e32b249d8d9ffd89de392622`) und
ergänzt die echte Prozessabbruchprüfung sowie den Schutz gegen gleichzeitig
vorbereitete beziehungsweise bereits verwendete Profile. Die ältere reine
Manifestvorprüfung ist ebenfalls enthalten. **Die alten Einzelpatches nicht
zusätzlich anwenden.**

Produktcode: `magnolie-organizer-windows/ManagedInternetAccounts.cs`.
Der veröffentlichte Prüfzweig heißt
[`review/272-component-recovery-20261208`](https://github.com/maik3531/Magnolie-Organizer/tree/review/272-component-recovery-20261208).
Der nativ geprüfte Commit ist
[`8113d531d2a804047c99547df81809d467b4588d`](https://github.com/maik3531/Magnolie-Organizer/commit/8113d531d2a804047c99547df81809d467b4588d),
sein vollständiger Git-Baum `776e77c637aa3442028fd83efdc73e3dd78cca25`.
Der gesonderte Reviewworkflow gehört nicht zum kumulativen Produktpatch.
Der abschließende Dokumentationscommit ändert weder Produktcode noch Tests
oder Workflow; deren Blobs bleiben mit dem nativ geprüften Commit identisch.

## Verhalten des Patches

1. Alle drei Erweiterungsquellen werden vor einer Ersetzung auf Manifestidentität
   und Version geprüft. Für jedes geänderte Mitglied werden neue Bytes und die
   vollständigen bisherigen Bytes getrennt vorbereitet. Hashes und tatsächliche
   Dateizeitstempel binden den alten und den neuen Stand.
2. Vor der ersten Ersetzung wird ein begrenztes Recoveryjournal atomar
   veröffentlicht. Die einzelnen Dateiersetzungen sind kein atomarer Austausch
   des ganzen Sets; das Journal macht den unvollständigen Austausch rücksetzbar.
3. Ein I/O-Fehler löst sofort den Rückweg aus. Falls auch der Rückweg blockiert
   ist, bleiben Journal und Sicherungen erhalten. Der nächste Aufruf stellt den
   alten Satz vor Prüfung neuer Quellen beziehungsweise vor Runtimebeschaffung
   wieder her. Auch ein weiterer Prozessabbruch während dieses Rückwegs ist
   wiederaufnehmbar.
4. Beschädigte Sicherungen, unerwartete Zielbytes, unpassende Identitäten und
   unzulässige Dateitypen werden abgelehnt. Alle Sicherungen und Zielidentitäten
   werden geprüft, bevor der Rückweg das erste Mitglied beschreibt.
5. Jede Profilmutation besitzt zwei exklusive Dateisperren: das Magnolie-Gate
   und die tatsächliche Thunderbird-Datei `parent.lock`. Die native Sperre wird
   mit `OpenOrCreate` geöffnet, nicht geleert. Dadurch bleibt auch der Übergang
   zu einer verspätet startenden Laufzeit gegen gleichzeitige Profilmutation
   geschützt. Das Magnolie-Gate bleibt während der normalen Startübergabe bis
   zur Readiness beziehungsweise Fehlerbehandlung bestehen.
6. Ein neues Profil wird mit bereits vorhandenem Besitzmarker als Verzeichnis
   veröffentlicht. Ein Abbruch davor hinterlässt kein unmarkiertes Zielprofil,
   das jeden erneuten Versuch blockieren würde. Ein konkurrierender Gewinner
   muss dieselben Besitz- und Linkprüfungen bestehen. Abschließende
   Verzeichnistrenner werden normalisiert; fremde vorhandene Profile bleiben
   ausgeschlossen.

Die normale Kontentestgruppe enthält die neuen Regressionen. Der vollständige
Einstieg `--managed-components` führt auch die zwei Startup-Transportfälle aus.
Der ausdrücklich benannte Teilumfang `--managed-components-files` schließt nur
diese beiden Fälle aus; bestehende Profil-, RuntimePolicy-, Cache-, Scope- und
Kontenoperationstests bleiben darin enthalten. Die Windows-spezifischen
Sperrpositionsfälle werden wie im vorherigen Test nur unter Windows ausgeführt.

## Native Windowsprüfung

Der [gezielte Windowslauf 48105635623](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48105635623)
ist auf dem oben gebundenen Commit mit **success** abgeschlossen; Abschluss
am 8. Dezember 2026 um 17:28 Uhr MEZ. Das
[Originalprotokoll des Jobs](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48105635623/job/147616491725)
belegt die tatsächlichen Ausgaben. Runner: Windows Server 2022,
`Microsoft Windows 10.0.20348`; installierter SDK `8.0.408`, tatsächlich
ausgeführte Runtime laut beiden Proben **.NET 8.0.34**. Es wurden synthetische
Erweiterungen und eigene Testprofile verwendet.

| Prüfung | Tatsächliches Ergebnis unter Windows |
| --- | --- |
| Identische Profilsperrprobe am vorherigen Recoveryprodukt | `detectedLocked=true`, `rejected=false`; 3/3 XPI-Hashes und 3/3 Zeitstempel ändern sich. Erwarteter Schutzfehler mit Exit 2 reproduziert. Alter Produktblob: `394ac8b722b005f86a090213a8ed68cb09b12a15`. |
| Profilsperrprobe am neuen Produkt | `detectedLocked=true`, `rejected=true` mit `IOException`; 0/3 Hash- und 0/3 Stempeländerungen. Konto-, Marker-, Prefs- und Lockbytes erhalten; kein Recoveryjournal angelegt. Exit 0. |
| Drei Manifest-/Setfälle | Ungültiger Provider und ungültige Bridge verändern das alte Set nicht; gültiges Set und unveränderter Retry bestehen. |
| Fünf Recoveryfälle | Erstsetup-Abbruch, jede der drei gesperrten Zielpositionen sowie ein zunächst blockierter Rückweg bestehen. Beschädigte Sicherungen und unerwartete Zielbytes werden vor Rückschreibungen abgewiesen. |
| Zehn Prozessfälle | Alle bestanden, einschließlich Kill nach jeder Ersetzung, wiederholtem Kill während Recovery, Profilsperre, Erstsetup und den beiden Startupfällen. |
| Tatsächlicher Startpfad mit Konkurrenz | `EnsureStartedAsync` hält das Gate gegen einen konkurrierenden Vorbereitungsprozess; nach dem Kill ist der nächste Versuch möglich. |
| Tatsächlicher Startpfad ohne Runtime | Ein frischer Prozess führt die Recovery aus, bevor die fehlende Runtime zum Startfehler führt. |
| Bestehende ManagedInternetAccountsTests-Gruppe | Vollständiger Einstieg `--managed-components` endet mit `272 MANAGED ACCOUNTS PASS`; keine Teilgruppe als vollständiger Erfolg ausgegeben. |
| CoreTests des alten und neuen Stands | Beide Builds erfolgreich, jeweils 0 Warnungen und 0 Fehler. |
| Tatsächliches Windows-Hauptprojekt | Nativer Release-Build für `net8.0-windows10.0.19041.0/win-x64` erfolgreich, 0 Warnungen und 0 Fehler. |

Die beiden Startupfälle prüfen die echten Produktpfade mit Testtransport und
Kindprozessen. Sie ersetzen keine Abnahme einer installierten Thunderbird-
Laufzeit oder einer echten Provideranmeldung. Test- und Produktbuild haben
keine nachverfolgten Quelldateien verändert. Eine unabhängige Auswertung des
Originalprotokolls bestätigt Fallzahlen, Vorher-/Nachherbefund und Buildresultate.

Der zusätzlich ausgelöste
[Repositoryguard](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48105635567)
ist erfolgreich. Der separate allgemeine
[Windows-x64-Lauf](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48105635174)
lief beim Abschluss dieses Recovery-Nachweises noch; seine GUI-Vorprüfung war
bereits erfolgreich. Für ihn wird hier kein abgeschlossener Gesamterfolg behauptet.

## Ergänzende lokale Vorprüfung

Umgebung: Debian 13, .NET SDK 8.0.408, .NET Runtime 8.0.15. Synthetische
Erweiterungen und ausschließlich eigens erzeugte Testprofile; keine realen
Konten und keine gestartete Thunderbird-Laufzeit.

| Prüfung | Beobachtung |
| --- | --- |
| Vorheriger Recoveryproduktcode mit gehaltenem `parent.lock` | Das Produkt erkennt die Sperre, lehnt die Vorbereitung aber nicht ab. 3/3 XPI-Hashes und 3/3 Zeitstempel ändern sich. Fachliches Soll rot, Exit 2. |
| Identische Probe mit neuem Produktcode | Zugriff abgelehnt, 0/3 Hash- und 0/3 Stempeländerungen. Konto-, Marker-, Prefs- und Lockbytes erhalten. Grün, Exit 0. |
| Drei Manifest-/Setfälle | Ungültiger Provider und ungültige Bridge verändern das alte Set nicht; gültiges Set und unveränderter Retry bestehen. |
| Acht Prozessfälle | Alle bestanden; Einzelheiten in der folgenden Liste. |
| Simulierter Erstsetup-Abbruch | Teilweise veröffentlichte XPIs entfernt, Besitzmarker erhalten, Retry vollständig. |
| Bestehende ManagedInternetAccountsTests im Dateiteilumfang | Bestanden, einschließlich RuntimePolicy, Profil-/Cacheverhalten, Kontenscope und Kontenoperationen. Keine zusätzliche Gesamtfallzahl erfunden. |
| Tatsächliches CoreTests.csproj | Kompiliert, 0 Warnungen und 0 Fehler. |
| Tatsächliches Windows-Hauptprojekt | Für `net8.0-windows10.0.19041.0/win-x64` kompiliert, 0 Warnungen und 0 Fehler. Cross-Compilation, kein nativer Windowsstart. |

Die acht ausgeführten Prozessfälle:

- Kill nach erster, zweiter und dritter XPI-Ersetzung; ein frischer Prozess
  stellt bei fehlenden Runtime-/Bridgequellen alle alten Hashes und UTC-Stempel
  wieder her. Danach gelingt jeweils das vollständige Update. Im ersten Fall
  wird zusätzlich ein konkurrierender Schreiber unverändert abgewiesen.
- Kill mit nachfolgend ungültigem Quellmanifest: erst Recovery, dann Ablehnung
  des neuen Updates; vollständiger Retry mit reparierter Quelle.
- Erneuter Kill während des Rollbacks und anschließende Recovery in einem
  weiteren Prozess.
- Ein anderer Prozess hält `parent.lock`: Vorbereitung bleibt unverändert
  gesperrt; nach Beenden des Sperrhalters gelingt der Retry.
- Kill vor der atomaren Profilveröffentlichung, erneuter Erstaufbau,
  gleichwertiger Pfad mit abschließendem Separator und unveränderte Ablehnung
  eines vorhandenen fremden Profils.
- Kill während des ersten XPI-Setups, Offline-Rollback ohne Teilinstallation und
  vollständiger erneuter Aufbau.

Die Ergebnisse sind Ausführungsnachweise für die tatsächlichen C#-Produktpfade
auf dem genannten Host. Sie werden nicht als native Windowsabnahme ausgegeben.

## Einordnung des lokalen Transportfehlers

Der vollständige lokale Testlauf erreicht die Startup-Transportfälle auf diesem
Host nicht: die Umgebung verweigert bereits das Anlegen des Named-Pipe-Sockets
mit `SocketException (13)`. Dieser Befund wird nicht als Produktfehler oder als
bestandener Startup-Test gewertet. Die beiden Fälle bleiben im regulären
Testlauf aktiv und verwenden ausschließlich zufällige Test-Pipenamen. Der
anschließend ausdrücklich freigegebene native Windowslauf hat beide Fälle
erfolgreich ausgeführt. Damit steht der vollständige Quelltestnachweis jetzt
zur Verfügung; das lokale Fehlerprotokoll bleibt als ursprünglicher Befund
im Begleitarchiv erhalten.

## Grenzen und verbleibender Issueumfang

- Prozesskills sind kein Nachweis für Stromausfallsicherheit oder
  Datenträgerbeschädigung. Das Journal wird geflusht; für sämtliche
  Dateisystem-Metadaten wird keine weitergehende Zusicherung gemacht.
- Ein Kill vor Journalveröffentlichung oder nach abgeschlossenem Commit kann
  einen nicht mehr aktiven Arbeitsordner hinterlassen. Solche Ordner werden
  nicht durch einen ungebundenen rekursiven Löschlauf entfernt. Der nächste
  Update-/Recoveryversuch bleibt möglich; ein separater Cleanupvertrag ist
  nicht Bestandteil dieses Patches. Der bei der Erstinitialisierung geprüfte
  Rest enthält nur den kleinen Besitzmarker.
- Es fehlt die Abnahme eines installierten Windowspakets mit tatsächlicher
  Runtime-/Provider-Readiness und realer Anmeldung.
- Der weitergehende gemeinsame, authentifizierte Updatevertrag für Runtime,
  TbSync, EAS und Bridge sowie deren Soll-/Ist-Versionsabgleich bleibt in #272
  offen. Dieser Patch ändert keine Runtime-/Providerpins und erklärt diesen
  Gesamtumfang nicht für erledigt.

## Reproduktion

Auf dem oben genannten Ausgangsstand zuerst `git apply --check` mit dem
kumulativen Patch ausführen und ihn anschließend anwenden. Bei abweichendem
Quellstand die Präimages beziehungsweise Konflikte prüfen; die alten
Manifest-/Recoverypatches nicht zusätzlich einspielen.

```text
dotnet build magnolie-organizer-windows/tests/CoreTests.csproj -c Release -p:RestoreLockedMode=true
dotnet run --no-build --project magnolie-organizer-windows/tests/CoreTests.csproj -c Release -- --parent-lock-recovery-272
dotnet run --no-build --project magnolie-organizer-windows/tests/CoreTests.csproj -c Release -- --managed-components
dotnet build magnolie-organizer-windows/MagnolieOrganizer.Windows.csproj -c Release -p:RestoreLockedMode=true
```

Für Hosts ohne zulässigen Named-Pipe-Transport ist statt der vollständigen
Gruppe nur `--managed-components-files` als ausdrücklich begrenzter Test nutzbar.

## Quellbelege

- [Veröffentlichter und nativ geprüfter Quellenstand](https://github.com/maik3531/Magnolie-Organizer/commit/8113d531d2a804047c99547df81809d467b4588d).
- [Erfolgreicher nativer Recoverylauf](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48105635623).
- [Aktualisierter Arbeits- und Prüfnachweis in #272](https://github.com/maik3531/Magnolie-Organizer/issues/272#issuecomment-7522592970).
- [Issue #272 und bisheriger Recovery-Prüfstand](https://github.com/maik3531/Magnolie-Organizer/issues/272#issuecomment-7516534881).
- [Bisheriger kumulativer Patch](https://github.com/maik3531/Magnolie-Organizer/blob/18288780549dcfc1ea9e6061ff41f9f72f345e7d/patches/codereview-272-locked-target-2026-12-08/272-extension-recovery.patch).
- [Mozilla-Profillockimplementierung](https://github.com/mozilla/gecko-dev/blob/master/toolkit/profile/nsProfileLock.cpp), am 8. Dezember 2026 gelesener Blob
  `0ea403e89b3a75c4416071efd36d91298fb3817d`: Windows öffnet `parent.lock`
  über `CreateFileW` mit Sharingmodus 0.
