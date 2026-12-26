# Windows: Backup-Wartung im Leerlauf – #392

## Problem und Quellbasis

Issue: <https://github.com/maik3531/Magnolie-Organizer/issues/392>

Basis: `e002438e3594f0102c76f7ca9370ab6602b55584` (`main`, geprüft am
07.12.2026). Arbeitszweig: `work/windows-392-backup-maintenance-20261207`.

`DeviceFileBackupMaintenance.cs` enthielt bereits native Ressourcenbeobachtung,
Alters-/Ersparnisregeln und einen dauerhaft widerrufbaren Permit. Es gab aber
keinen Aufrufer im Anwendungs-Lifecycle und ausschließlich Rohdarstellungen im
geschützten Windows-Backup-Katalog. Ein Timer allein hätte keine verlustfreie
Wartung durchführen können.

## Verhalten des Patches

`TelefonCoordinator.ResumeAsync()` startet in der vorhandenen Windows-
Medienkomposition genau einen eigenen Thread. Der lokale Lauf hängt nicht von
einem eingeschalteten Telefontransport oder einer gerade verbundenen Gegenstelle
ab. Er beginnt erst nach ausdrücklichem Anwendungs-Resume; Konstruktoren starten
keine neue Wartung. Shutdown widerruft und wartet auf den tatsächlichen Thread.

Der Thread läuft mit `THREAD_MODE_BACKGROUND_BEGIN`. Die CPU-Abrechnung zieht
ausschließlich seine eigene per `GetThreadTimes` erfasste Arbeit ab. Alle 30
Sekunden prüft er die vorhandene native Leerlaufbeobachtung. Unbeobachtbare
Dienst-/SSH-Sitzungen, fehlende Erst-/Folgeprobe, weniger als zehn Minuten
Leerlauf, mehr als 15 Prozent externe CPU-Last oder weniger als 2 GiB freier
Arbeitsspeicher lassen keine Wartung zu.

Zusätzlich wird der tatsächliche gespeicherte Buchstand festgehalten und vor
weiterer E/A wieder geprüft. Ein Lauf untersucht höchstens 16 Quellen und
verbraucht höchstens **einen** Objektversuch, auch bei einer Exception. Die
kooperative Frist beträgt zehn Sekunden: Guards prüfen sie zwischen Schritten;
sie ist keine Zusicherung einer harten Zeitgrenze für einzelne blockierte
Windows-Dateisystem- oder SQLite-Aufrufe.

Authentifizierte frühere Backup-Eltern und native Zielgenerationen bleiben
berücksichtigt. Fotos und Videos verwenden ihre tatsächlichen getrennten
Medienkennungen. Nicht erreichbare oder beschädigte Kataloge werden gehalten.
Die Quellenabfrage legt keinen Backupordner an und übernimmt keine fremden
Verzeichnisse. Eine fehlende Telefonverbindung allein blockiert lokale Wartung
und Wiederherstellung nicht.

## Gemeinsame Zulassung

Die bestehende Coordinator-Sperre bleibt erhalten. Zusätzlich verwenden
Medienläufe, native Empfangsjobs und Katalogbesitzer eine gemeinsame Zulassung.
Wartung benötigt exklusiven Besitz. Die Betriebssystemgrenze ist eine einzige,
auf die Windows-Benutzer-SID beschränkte benannte Pipe-Instanz. Sie wird nur als
Prozesshalter verwendet: kein Verbindungsaufbau, kein Lesen und kein Schreiben.
Die .NET-8-Implementierung verwendet bei maximal einer Instanz
`FILE_FLAG_FIRST_PIPE_INSTANCE`; konkurrierende Prozesse erhalten keinen
erfolgreichen Warte-/Beobachterhandle. Es gibt keinen Semaphore-Zähler, der nach
einem Besitzerabsturz auf null stehen bleiben könnte.

Ein neuer Vordergrundlauf widerruft laufende Wartung. Die automatische
Mediensteuerung prüft ihren Pausenzustand bereits davor, damit eine pausierte
Automatik die Wartung nicht wiederholt ohne anschließenden Medienlauf beendet.
Die Zulassung erteilt keine Datei-, Synchronisations- oder Löschrechte.

## Verlustfreie Darstellung und Katalogwechsel

Formatkennung: `magnolie-br-blocks-v1`. Der Container beginnt mit `MGBR0001`,
Originalgröße und Original-SHA-256 (48 Byte). Jeder folgende Block enthält eine
vier Byte lange little-endian-Länge und einen unabhängigen Brotli-Stream mit
höchstens 64 KiB Originaldaten, Qualität 4 und Fenster 16. Es werden keine
Medien neu codiert und keine neuen Bibliotheken oder externen Programme benötigt.

Vor Decoderanlage wird das Fenster begrenzt. Jeder Block verlangt ein exaktes
Streamende, vollständig konsumierte Eingabebytes und exakt die erwartete
Ausgabegröße. Zusätzliche/verkettete, abgeschnittene, übergroße oder beschädigte
Daten werden abgewiesen. Vollständige SHA-Prüfungen binden sowohl den Container
als auch die rekonstruierten Originalbytes.

Nur vollständige Objekte mit ausschließlich ausreichend alten Referenzen
(strikt älter als 30 Tage) kommen infrage. Zulässig sind Aufbewahrung 90/365 Tage
oder 0/Nie. Bereits insgesamt abgelaufene Referenzen führen nicht zu einer
Komprimierung als Ersatz für die noch separate GC. Ausstehende Saved-Referenzen
und PC-Quellreferenzen sperren gemeinsam genutzte Rohdaten.

Die neue Kandidatendatei erhält eine eigene native Identität. Der geschützte
Katalog registriert diese **vor den ersten Nutzbytes**. Nach dauerhaftem
Schreibabschluss folgen vollständiges Rücklesen, Dekompression und SHA-Prüfung.
Erst der dauerhaft geschriebene und zurückgelesene Katalogwechsel macht die
komprimierte Darstellung führend. Danach dürfen die Bytes des weiterhin exakt
gehaltenen Roh-FID zurückgenommen werden. Der leere registrierte Roh-FID bleibt
als Wiederaufnahmemarke erhalten; es wird kein beliebiger Pfad gelöscht.

Die Zehn-Prozent-Entscheidung verwendet tatsächliche Datei-Allokation,
Volumen-Allokationseinheiten, neue Katalogdateien einschließlich nach Abbruch
verwaister Snapshots sowie Reserven für noch folgende Metadaten. Wenig freier
Speicher hält den Versuch an. Unrentable Ergebnisse werden dauerhaft markiert.
Der Rückwechsel von einer veröffentlichten, inzwischen unrentablen Darstellung
macht zuerst die vollständig geprüften Rohbytes dauerhaft führend, bevor der
Komprimierungskandidat gekürzt wird (`discarding` → `unprofitable`).

Abbrüche vor/nach Veröffentlichung oder Roh-Rücknahme behalten einen eindeutigen
Wiederaufnahmepfad. Lokale Wiederherstellung erzeugt weiterhin eine neue Datei
ohne Überschreiben; vorhandene, registrierte Teilpräfixe müssen bytegleich sein.
Ein späterer PC-Quellverweis auf bereits komprimierte identische Inhalte stellt
den ursprünglichen Roh-FID wieder her, bevor dessen Referenz abgeschlossen wird.
Bestehende PC-Quellprüfungen behalten damit ihren Originaldateihalter.

Vorhandene Rohkataloge werden ohne Migration gelesen. Ältere Programmstände,
die das neue Komprimierungsfeld noch nicht kennen, können damit erweiterte
Kataloge nicht lesen; ihre strikte Prüfung hält sie an. Zur Wiederherstellung
solcher Kataloge ist der aktualisierte Leser erforderlich.

## Prüfungen

Geprüfter Quellstand: `f03bd8fafefb63d2684d6e6cd5501d90b965f218`.
Die vorhandene SDK-Pin ist 8.0.408. Der gezielte
[Windows-2022-Lauf vom 07.12.2026](https://github.com/maik3531/Magnolie-Organizer/actions/runs/47826193316)
ist vollständig erfolgreich:

| Prüfung | Ergebnis |
| --- | --- |
| Gesperrte CoreTests-Abhängigkeiten und vollständiger Testbuild | Erfolgreich, 0 Warnungen / 0 Fehler |
| `CoreTests.dll 'Media backup'` unter Windows | **57/57 Gruppen bestanden** |
| Tatsächliche Windows-App mit `MagnoliePhotoSync=true` und `MagnoliePrivateMediaSettings=true` | Erfolgreich, 0 Warnungen / 0 Fehler |

Die Auswahl enthält 16 portable und 41 Windows-Gruppen. Zuvor bestanden die
16 portablen Gruppen auch auf dem Linux-Entwicklungshost; dort kompilierten
sowohl die Standard- als auch die private Windows-Medienkomposition ohne
Warnungen/Fehler. Diese Quellbuilds werden vom nativen Windows-Nachweis getrennt.

Die erfolgreichen nativen Windows-Fälle prüfen:

- gehaltene Dateiidentitäten, tatsächliche Allokation, Volumenquotas und
  Metadatenkosten einschließlich verwaister Katalogdateien;
- geteilte Objekte, Altersgrenzen, ausstehende Referenzen und unrentable Inhalte;
- Unterbrechungen bei Kandidat, Katalogveröffentlichung, Roh-Rücknahme und
  unrentablem Rückwechsel;
- beschädigte komprimierte Bytes, ersetzte Dateiidentitäten und exaktes
  Wiederherstellungspräfix;
- später hinzukommende PC-Quellreferenzen auf komprimierte identische Inhalte;
- gegenseitigen Ausschluss zwischen Prozessen und Aufnahme nach hartem
  Beenden des vorherigen Besitzers;
- echte Offline-Quellen mit Videoziel, früheren Backup-Eltern und historischen
  Zielzulassungen;
- den tatsächlichen gespeicherten Buchstand im Coordinator bis zur
  Komprimierung und bytegleichen lokalen Wiederherstellung.

```powershell
dotnet restore tests/CoreTests.csproj --locked-mode
dotnet build tests/CoreTests.csproj -c Release --no-restore
dotnet tests/bin/Release/net8.0/CoreTests.dll 'Media backup'
```

`.github/workflows/windows-backup-maintenance.yml` führt diesen Filter unter
Windows 2022 aus und kompiliert anschließend die tatsächliche Medienkomposition.
Er veröffentlicht ausschließlich Prüfprotokolle. Das vollständige Jobprotokoll
und das Log-Artefakt des oben verlinkten Laufs binden den Nachweis an den
ausgecheckten Quellcommit. Der korrigierte Test für eine später hinzukommende
PC-Quelle durchläuft vor dem Empfang den tatsächlichen gemeinsamen
Einstellungsabgleich; erst nach der Komprimierung wechselt er auf den separat
abgeglichenen PC-Versand. Der Roh-FID und dessen Originalbytes bleiben dabei
erhalten. Der Patch und seine Prüfnachweise stehen in
[PR #952](https://github.com/maik3531/Magnolie-Organizer/pull/952) und Issue #392.

## Verbleibende Grenzen

Der Patch ist eine Quelländerung zu #392. Er schaltet keine bisher gesperrte
Auslieferungskomposition frei und enthält keine Installer-/Release-/Geräteaktion.
Physische Desktop-Leerlauf-/Bedienabnahme und Abnahme installierbarer Pakete sind
separate Schritte. Automatische Versionsablauf-/GC-Bereinigung und die übrigen
offenen PC→Telefon-/Gesamtintegrationspunkte des Issues bleiben getrennt.

Technische Referenzen:

- [Microsoft: NtQueryVolumeInformationFile](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/ntifs/nf-ntifs-ntqueryvolumeinformationfile)
- [Microsoft: CreateNamedPipeW](https://learn.microsoft.com/en-us/windows/win32/api/namedpipeapi/nf-namedpipeapi-createnamedpipew)
- [.NET 8: NamedPipeServerStream unter Windows](https://github.com/dotnet/runtime/blob/v8.0.15/src/libraries/System.IO.Pipes/src/System/IO/Pipes/NamedPipeServerStream.Windows.cs)
- [RFC 7932: Brotli](https://www.rfc-editor.org/rfc/rfc7932#section-9.1)
