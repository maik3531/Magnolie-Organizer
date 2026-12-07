# Windows: Medienautomatik durch Bestandsereignisse anstoßen (#937)

## Umfang und Ausgangsbasis

Issue: <https://github.com/maik3531/Magnolie-Organizer/issues/937>

Ausgangsbasis: `e002438e3594f0102c76f7ca9370ab6602b55584`.
Arbeitszweig: `codex/issue-937-windows-media-events`.

Der Patch verbindet native Änderungen in bereits ausdrücklich gewählten
Windows-Quellordnern mit dem produktiven Dienst der Medienautomatik. Er betrifft
die bestehende private Originalmedien-Komposition für PC → Notes. Direct und
Store verwenden dieselben betroffenen C#-Quellen; eine native Quellprüfung ist
keine Abnahme beider installierter Pakete.

Die getrennte Notes-MediaStore-/Watch-ACK-Protokollanbindung ist in dieser
Standardbasis nicht enthalten. Ein neues Foto auf dem Telefon kann deshalb
noch nicht über einen neuen authentifizierten Watch-Hinweis an diesen
Windows-Pfad gemeldet werden. Der vorhandene Intervallweg für den Telefonimport
bleibt bestehen. #937 bleibt für diesen gemeinsamen Teil und die Paketabnahme
offen. Die bestehenden Produktschalter werden durch den Patch nicht freigegeben.

## Bestätigter Quellbefund

`NativeMediaAutomaticLoopAsync` wartete nach einer Runde stets 30 Sekunden.
Die vorhandene isolierte `PhotoSyncSchedule`-Hinweisfunktion hatte keinen
produktiven Windows-Aufrufer. Zudem wurde die bewusst freigegebene
`AutomaticExport`-Auswahl beim ersten Originaltransfer verbraucht. Damit konnte
ein Bestandsereignis allein keinen weiteren Originaltransfer starten.

Eine weitere Grenze lag in der Schlussinventur: Bereits hinzugekommene Dateien
führten nach dem Abschluss der eingefrorenen Originale zu HOLD. Im Mischlauf
konnte dadurch die noch ausstehende Videophase ausfallen. Bei einem neuen
Foto-Batch wurden außerdem nur vollständig unveränderte Gesamtbestände
ausgeschlossen; eine zusätzliche Datei hätte die alten Dateien erneut in den
Nutzdatenbestand aufgenommen.

## Verhalten des Patches

- Ein `FileSystemWatcher` beobachtet ausschließlich die vorhandene native
  Quellenauswahl. Registrierung und späterer Verbrauch prüfen deren echte
  Verzeichnisidentität, Erstellungskennung und Volumepfad.
- Erstellen, Schreiben, Umbenennen und Löschen einschließlich Unterordnern
  merken einen Scan vor. `Backup`, `.magnolie-*` und reine Zugriffszeitänderungen
  erzeugen keine Eigenaktivität. Ein Ereignispfad wird nie als Dateifreigabe
  übernommen.
- Eine begrenzte Wecksignalisierung unterbricht das Warten des vorhandenen
  Dienstes. Mehrere Meldungen werden über eine einsekündige Sammelfrist
  zusammengefasst. Die vorhandene Worker-Lane bleibt alleiniger Besitzer der
  Übertragung. Die Sammelfrist ist kein Nachweis einer fertig geschriebenen Datei.
- Die weiterhin gültige bewusste Auswahl bleibt für neue Arbeit erhalten.
  Settings-ACKs prüfen nur die Bereitschaft und erzeugen keinen Inhaltsbefund.
  Ein unveränderter Aufruf startet bei funktionierendem Beobachter keine weitere
  Runde. Bei Beobachterausfall bleibt die bestehende 30-Sekunden-Prüfung aktiv;
  sie versucht auch die native Beobachtung wiederherzustellen.
- Ein Hinweis während einer Runde wird erst nach deren tatsächlichem Ende
  verwendet. Im Mischlauf folgen zuerst die bereits zugelassenen Videos.
  Ein Video-HOLD bleibt vorrangig und wird durch einen vorgemerkten Fotohinweis
  nicht automatisch überdeckt.
- Die automatische Schlussprüfung kontrolliert sämtliche ursprünglichen
  Dateien erneut. Neue, auch noch offene oder leere Dateien werden nur anhand
  von Metadaten als Folgearbeit vermerkt. Der folgende reguläre Quellscan
  entscheidet weiterhin über ihre tatsächliche Lesbarkeit und Mediengültigkeit.
- Ein späterer Edit derselben nativen Datei darf erst nach ihrem nachgewiesenen
  Original-END als Folgearbeit gelten. Pfad, Datei- und Elternidentität sowie
  Erstellungskennung müssen erhalten bleiben. Nicht übertragene oder wegen des
  Medientyps ausgelassene Mitglieder erhalten kein solches Abschlussmerkmal.
- Automatische Foto-Batches übertragen nur neue oder inhaltlich geänderte
  Mitglieder. Die Prüfung verwendet vollständige SHA-256, Größe und die
  bestehende geschützte SAVED-/Readback-/END-Historie. Offene Vorgänger bleiben
  HOLD. Die vollständige geprüfte Auswahl wird vor Jobreservierung und READY
  nochmals validiert; auch ausgeschlossene Mitglieder bleiben dabei berücksichtigt.
- Eine normale Speicherung desselben nativen Buchs erlaubt der nächsten Runde
  einen frischen exakten Speicher-/Producer-Permit. Ein anderes Buch, eine neue
  Reader-/Auswahlgeneration, STOP und Widerruf übernehmen keine alten Hinweise.
- Dienststopp, Readerersatz und Coordinator-Dispose entfernen die Beobachter,
  auch wenn zuvor nur ein einzelner Automatikaufruf ohne Dienstschleife lief.

Die manuelle Schlussprüfung behält ihre ursprünglichen strikten Bedingungen.
Automatik, Richtung, Foto-/Videowahl und native Berechtigungen bleiben getrennte
Voraussetzungen. Der Patch erteilt keine Empfangs-, Schreib- oder Löschrechte.

## Wiederholbare Prüfung

Der gezielte Workflow `.github/workflows/windows-media-events-937.yml` baut den
bestehenden `tests/CoreTests.csproj` mit dem bereits dokumentierten SDK 8.0.408
und `MagnoliePrivateMediaSettings=true`. Er nutzt auf Ubuntu und Windows
dieselben Produktdateien und den bestehenden Konsolen-Testläufer.

```text
dotnet restore magnolie-organizer-windows/tests/CoreTests.csproj --locked-mode
dotnet build magnolie-organizer-windows/tests/CoreTests.csproj -c Release --no-restore -p:MagnoliePrivateMediaSettings=true
dotnet magnolie-organizer-windows/tests/bin/Release/net8.0/CoreTests.dll "Media events 937"
```

Unter Windows sind 19 neue Gruppen registriert: acht echte Reader-/Loopabläufe,
drei native Beobachtergruppen, fünf Schlussinventurgruppen, eine Batch-Historien-
Gegenprobe und zwei portable Signal-/Filtergruppen. Unter Ubuntu laufen nur die
beiden portablen Gruppen. Die Windows-Verfahren werden dort ausdrücklich nicht
als native Erfolge ausgegeben.

Die Ereignis-Integration beginnt ihre erste Runde im produktiven Loop und
verlangt den Folgeoffer innerhalb von 20 Sekunden. Die nächste reguläre
30-Sekunden-Frist liegt nach dem Ende dieser ersten Runde. Ein zufällig fälliger
Intervalllauf kann den Ereignisnachweis daher nicht ersetzen. Die Gegenstelle
prüft tatsächliche verschlüsselte Frames, Originalbytes, SAVED, unabhängigen
Readback und die gespeicherte END-Historie.

Der kontrollierte Overflow-Test ruft den produktiven Fehlereingang mit einer
modellierten Überlaufmeldung auf. Die isolierte Schlussinventur-Editprobe
modelliert die zuvor erreichte END-Grenze. Diese Teilproben sind zusätzlich zu
den vollständigen Reader-/Übertragungsprüfungen einzuordnen.

## Prüfergebnisse

Der gemeinsame lokale private Quelltesthost kompiliert ohne Warnungen und
Fehler. Die zwei portablen Ereignisgruppen und der vorhandene
Photo-Sync-Schedulertest bestanden. Native CI-Ergebnisse werden nach dem
abgeschlossenen exakten Lauf ergänzt.

## Quellen für die Beobachtergrenze

Microsoft dokumentiert Mehrfachmeldungen und mögliche Ereignisverluste bei
Pufferüberlauf. Deshalb liefert die Überwachung ausschließlich Scan-Hinweise;
native Inventur, Inhaltshashes und bestehender Intervallrückfall bleiben nötig.

- <https://learn.microsoft.com/en-us/dotnet/api/system.io.filesystemwatcher?view=net-8.0>
- <https://learn.microsoft.com/en-us/dotnet/api/system.io.filesystemwatcher.error?view=net-8.0>
